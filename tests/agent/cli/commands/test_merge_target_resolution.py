"""Command-level regression tests for merge target resolution."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from typer.testing import CliRunner

from specify_cli import app as cli_app
from specify_cli.core.context_validation import ExecutionContext
from tests.lane_test_utils import write_single_lane_manifest


import pytest

pytestmark = [pytest.mark.unit, pytest.mark.fast]

runner = CliRunner()


def _extract_json(output: str) -> dict[str, object]:
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    raise AssertionError(f"No JSON payload found in output:\n{output}")


def _write_feature_config(feature_dir: Path, target_branch: str, *, with_meta: bool = True) -> None:
    feature_dir.mkdir(parents=True, exist_ok=True)
    write_single_lane_manifest(feature_dir, target_branch=target_branch)
    if with_meta:
        (feature_dir / "meta.json").write_text(
            json.dumps(
                {
                    "feature_number": "049",
                    "slug": feature_dir.name,
                    "target_branch": target_branch,
                }
            ),
            encoding="utf-8",
        )


def _force_main_repo(monkeypatch, repo_root: Path) -> None:
    monkeypatch.setattr(
        "specify_cli.core.context_validation.get_current_context",
        lambda: SimpleNamespace(
            location=ExecutionContext.MAIN_REPO,
            worktree_name=None,
            repo_root=repo_root,
        ),
    )


def _patch_merge_environment(
    monkeypatch,
    repo_root: Path,
    *,
    current_branch: str,
    existing_branches: set[str],
) -> None:
    _force_main_repo(monkeypatch, repo_root)
    # Target resolution is under test, not acceptance: these fixture Missions never accept (#8241).
    monkeypatch.setattr("specify_cli.consolidation.forecast.acceptance_not_recorded_refusal", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("specify_cli.consolidation.executor._refuse_unaccepted_mission_or_continue", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        "specify_cli.cli.commands.consolidate.find_repo_root",
        lambda: repo_root,
    )
    monkeypatch.setattr(
        "specify_cli.cli.commands.consolidate._enforce_git_preflight",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        "specify_cli.core.paths.get_main_repo_root",
        lambda _repo_root: repo_root,
    )
    monkeypatch.setattr(
        "specify_cli.core.git_ops.resolve_primary_branch",
        lambda _repo_root: "main",
    )

    def fake_run_command(cmd, capture=False, check_return=True, cwd=None, **kwargs):
        if cmd[:3] == ["git", "rev-parse", "--abbrev-ref"]:
            return 0, current_branch, ""
        if cmd[:3] == ["git", "rev-parse", "--verify"]:
            ref = cmd[3]
            branch = ref.removeprefix("refs/heads/").removeprefix("refs/remotes/origin/")
            if branch in existing_branches:
                return 0, branch, ""
            return 1, "", "fatal: not a valid object name"
        return 0, "", ""

    # WP10 (#2057): the merge flow's git probes are now split across seams —
    # target validation reads ``run_command`` from ``merge.preflight`` /
    # ``merge.resolve`` and the lane executor from every split executor
    # module that calls it (#2026). Patch all
    # the surfaces this flow traverses so the fake git stays in effect.
    #
    # Each module binds ``run_command`` locally via ``from ...git_ops import
    # run_command``, so it must be patched per importer (patching the single
    # ``git_ops`` attribute would not reach these local bindings), and ONLY on
    # modules that still import it — ``monkeypatch.setattr`` defaults to
    # ``raising=True``. ``resume_recovery`` stopped importing ``run_command`` in
    # f43599bf (#5965/#5966, routed through the destructive guard); it is kept
    # out of this list deliberately (#6036). ``phase_claim`` stopped importing it when the
    # status-surface read moved to ``status_surface`` (pre-PR fold M7), which takes its place.
    # The fake repository has no Mission branch; the dry run now refuses that like the
    # real run (#7267, MISSION_BRANCH_MISSING). This test is not about that refusal,
    # so model the branch as present.
    monkeypatch.setattr("specify_cli.consolidation.forecast._check_mission_branch", lambda *_a, **_k: (True, None))
    # The fake repository's checkout holds no recorded target, so a retarget now forecasts
    # TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE like the real run (#5783, pinned through real
    # git in tests/terminus/test_target_override_recorded_target_unwritable.py). These tests
    # are about target RESOLUTION, so model the recorded target as writable (patched where
    # the one override verdict, ``preflight_retarget.target_override_verdict``, looks it up; #7692).
    monkeypatch.setattr("specify_cli.consolidation.preflight_retarget.refuse_unwritable_recorded_target", lambda *_a, **_k: None)
    for _target in (
        "specify_cli.consolidation.run_state.run_command",
        "specify_cli.consolidation.status_surface.run_command",
        "specify_cli.consolidation.phase_advance.run_command",
        "specify_cli.consolidation.phase_teardown.run_command",
        "specify_cli.consolidation.phase_finalize.run_command",
        "specify_cli.consolidation.preflight.run_command",
        "specify_cli.consolidation.resolve.run_command",
    ):
        monkeypatch.setattr(_target, fake_run_command)


def test_merge_without_feature_on_feature_branch_reads_meta_target(monkeypatch, tmp_path: Path) -> None:
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "2.x")
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch=slug,
        existing_branches={"2.x"},
    )

    result = runner.invoke(cli_app, ["consolidate", "--dry-run", "--json"])

    assert result.exit_code == 0
    payload = _extract_json(result.stdout)
    assert payload["mission_slug"] == slug
    assert payload["target_branch"] == "2.x"


def test_merge_without_feature_on_lane_branch_validates_inferred_target(monkeypatch, tmp_path: Path) -> None:
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "does-not-exist")
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch=f"kitty/mission-{slug}-lane-a",
        existing_branches=set(),
    )

    result = runner.invoke(cli_app, ["consolidate", "--dry-run", "--json"])

    assert result.exit_code == 1
    payload = _extract_json(result.stdout)
    assert payload["error"] == (
        "Target branch 'does-not-exist' (from meta.json) does not exist locally "
        f"or on origin. Check kitty-specs/{slug}/meta.json."
    )


def test_explicit_target_overrides_meta_json(monkeypatch, tmp_path: Path) -> None:
    """An explicit ``--target`` wins over ``meta.json`` in TARGET RESOLUTION.

    The override names an unprotected branch on purpose: #6464 makes an override onto a
    protected branch (``main`` here) a refusal, pinned by
    ``tests/terminus/test_protected_target_preflight.py``, so using ``main`` as the
    resolution example would assert the behaviour that guard forbids.
    """
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "2.x")
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch=slug,
        existing_branches={"develop"},
    )

    result = runner.invoke(
        cli_app,
        ["consolidate", "--dry-run", "--json", "--target", "develop"],
    )

    assert result.exit_code == 0
    payload = _extract_json(result.stdout)
    assert payload["target_branch"] == "develop"


def test_explicit_feature_flag_reads_meta_target(monkeypatch, tmp_path: Path) -> None:
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "2.x")
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch="main",
        existing_branches={"2.x", "main"},
    )

    result = runner.invoke(
        cli_app,
        ["consolidate", "--dry-run", "--json", "--mission", slug],
    )

    assert result.exit_code == 0
    payload = _extract_json(result.stdout)
    assert payload["mission_slug"] == slug
    assert payload["target_branch"] == "2.x"


def test_explicit_feature_flag_missing_meta_falls_back_to_primary(monkeypatch, tmp_path: Path) -> None:
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "main", with_meta=False)
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch="main",
        existing_branches={"main"},
    )

    result = runner.invoke(
        cli_app,
        ["consolidate", "--dry-run", "--json", "--mission", slug],
    )

    assert result.exit_code == 0
    payload = _extract_json(result.stdout)
    assert payload["mission_slug"] == slug
    assert payload["target_branch"] == "main"


def test_no_feature_no_feature_branch_requires_explicit_feature(monkeypatch, tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch="some-unrelated-branch",
        existing_branches={"main"},
    )

    result = runner.invoke(cli_app, ["consolidate", "--dry-run", "--json"])

    assert result.exit_code == 1
    payload = _extract_json(result.stdout)
    assert payload["error"] == "Mission slug could not be resolved. Use --mission <slug>."


def test_feature_explicitly_targeting_main(monkeypatch, tmp_path: Path) -> None:
    slug = "049-fix-merge-target-resolution"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()
    _write_feature_config(repo_root / "kitty-specs" / slug, "main")
    _patch_merge_environment(
        monkeypatch,
        repo_root,
        current_branch=slug,
        existing_branches={"main"},
    )

    result = runner.invoke(cli_app, ["consolidate", "--dry-run", "--json"])

    assert result.exit_code == 0
    payload = _extract_json(result.stdout)
    assert payload["mission_slug"] == slug
    assert payload["target_branch"] == "main"


def test_merge_template_has_no_agent_feature_merge_references() -> None:
    """WP10: command-templates directories were deleted; shims replace them.

    Verifies no command-templates/merge.md files exist in the source tree.
    """
    src_root = Path(__file__).resolve().parents[4] / "src"
    merge_templates = list(src_root.glob("**/command-templates/merge.md"))

    # WP10: All command-templates were deleted; shim generation replaces them
    assert len(merge_templates) == 0, (
        f"command-templates/merge.md still present (WP10 deletion incomplete): {merge_templates}"
    )
