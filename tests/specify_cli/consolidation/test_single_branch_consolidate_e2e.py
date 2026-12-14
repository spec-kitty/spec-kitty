"""End-to-end consolidate of a protected single_branch mission (WP08 review cycle 1, blocker 4).

Drives the REAL executor entry point (``_run_lane_based_consolidation``, what
``spec-kitty consolidate`` calls) -- phases, reconciliation gate (with the
``authorship_window`` blob source), switch-back and retention are all decided by
production code, not by the test. Mission built through create -> finalize ->
implement -> commit -> approve.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specify_cli.consolidation.config import MergeStrategy
from specify_cli.consolidation.executor import _run_lane_based_consolidation
from specify_cli.status.emit import emit_status_transition
from specify_cli.status import ReviewResult
from typer.testing import CliRunner

from specify_cli import app as root_app
from tests.core.test_mission_create_protected_single_branch import _finalized_protected_mission
from tests._meta_write_support import record_fixture_acceptance

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

runner = CliRunner()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _branch_exists(repo: Path, branch: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", f"refs/heads/{branch}"], capture_output=True).returncode == 0


def _approved_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, **create_overrides: object) -> tuple[Path, str, str]:
    repo, slug, minted, feature_dir = _finalized_protected_mission(tmp_path, monkeypatch, name, **create_overrides)
    # Pass --actor so the implementing claim records a real implementer identity (not the generic
    # `implement-command` placeholder): the #5939 strict independence axis then confirms the review
    # is independent (implementer `wp08-impl` != approver `wp08-e2e`), as real `--agent` usage does.
    implement = runner.invoke(root_app, ["implement", "WP01", "--mission", slug, "--actor", "wp08-impl", "--json"])
    assert implement.exit_code == 0, implement.output
    (repo / "src" / "wp01.py").write_text("VALUE = 100\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "feat(WP01): deliverable")
    # #7283: a minted single_branch Mission's approved claim is bounded by the approval stamp, so the
    # seed records a real review approval (unforced review claim + approved review_result), which the
    # status pipeline stamps with the Mission branch head. A forced seed carries no stamp and is
    # refused (APPROVAL_STAMP_MISSING), which is the replaced behaviour this fixture used to rely on.
    emit_status_transition(feature_dir=feature_dir, mission_slug=slug, wp_id="WP01", to_lane="for_review", actor="wp08-e2e", force=True, reason="e2e seed")
    emit_status_transition(feature_dir=feature_dir, mission_slug=slug, wp_id="WP01", to_lane="in_review", actor="wp08-e2e", reason="e2e review claim")
    review = {"reviewer": "wp08-e2e", "verdict": "approved", "reference": "review-WP01"}
    emit_status_transition(
        feature_dir=feature_dir,
        mission_slug=slug,
        wp_id="WP01",
        to_lane="approved",
        actor="wp08-e2e",
        evidence={"review": review},
        review_result=ReviewResult(**review),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "chore: approve WP01")
    record_fixture_acceptance(repo, slug)  # #8241: consolidate refuses an unaccepted Mission
    assert _git(repo, "branch", "--show-current") == minted
    return repo, slug, minted


def _consolidate(repo: Path, slug: str, *, delete_branch: bool | None = None) -> None:
    _run_lane_based_consolidation(
        repo,
        slug,
        push=False,
        delete_branch=delete_branch,
        remove_worktree=None,
        strategy=MergeStrategy.SQUASH,
        assume_yes=True,
        skip_review_artifact_check=True,
        skip_note="wp08 e2e",
    )


def test_protected_single_branch_consolidate_lands_and_cleans_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, slug, minted = _approved_mission(tmp_path, monkeypatch, "cons-e2e")
    main_before = _git(repo, "rev-parse", "main")

    _consolidate(repo, slug)  # a reconciliation refusal (no authored content) would raise typer.Exit

    assert _git(repo, "rev-parse", "main") != main_before, "the target must have advanced"
    assert "VALUE = 100" in _git(repo, "show", "main:src/wp01.py"), "the target contains the work"
    assert _git(repo, "branch", "--show-current") == "main", "write checkout switched back to the target"
    assert not _branch_exists(repo, minted), "mission_branch deleted"
    assert (repo / ".git").is_dir() and (repo / "README.md").exists(), "repo root checkout intact"


def test_protected_single_branch_consolidate_honours_retain_branches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """meta.json retain_branches: true (decided by resolve_merge_retention, not the test)."""
    repo, slug, minted = _approved_mission(tmp_path, monkeypatch, "cons-retain", retain_branches=True)

    _consolidate(repo, slug)

    assert "VALUE = 100" in _git(repo, "show", "main:src/wp01.py")
    assert _git(repo, "branch", "--show-current") == "main"
    assert _branch_exists(repo, minted), "retain_branches keeps the mission branch"
    _assert_landed_mission_branch_cleared(repo, slug)


def _assert_landed_mission_branch_cleared(repo: Path, slug: str) -> None:
    """The branch is landed: post-merge writes target ``target_branch``, the tree is clean."""
    import json

    meta = json.loads((repo / "kitty-specs" / slug / "meta.json").read_text(encoding="utf-8"))
    assert "mission_branch" not in meta, "a landed (even if retained) mission branch must not stay the write target"
    assert _git(repo, "status", "--porcelain") == "", "no post-merge write may be left uncommitted"


def test_protected_single_branch_consolidate_keep_branch_clears_write_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``--keep-branch`` (delete_branch=False): landed branch kept, but meta stops routing writes to it."""
    repo, slug, minted = _approved_mission(tmp_path, monkeypatch, "cons-keep")

    _consolidate(repo, slug, delete_branch=False)

    assert "VALUE = 100" in _git(repo, "show", "main:src/wp01.py")
    assert _git(repo, "branch", "--show-current") == "main"
    assert _branch_exists(repo, minted), "--keep-branch keeps the mission branch"
    _assert_landed_mission_branch_cleared(repo, slug)


def _legacy_repo(tmp_path: Path, meta: dict[str, object]) -> tuple[Path, object]:
    """Real repo + legacy planning-only mission whose manifest carries a derived ``mission_branch``."""
    import json
    from types import SimpleNamespace

    slug = "legacy-plan-only-01ABCDEF"
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "T")
    feature_dir = tmp_path / "kitty-specs" / slug
    feature_dir.mkdir(parents=True)
    (feature_dir / "meta.json").write_text(json.dumps({"mission_slug": slug, "target_branch": "main", **meta}), encoding="utf-8")
    (tmp_path / "README.md").write_text("x\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    manifest = SimpleNamespace(
        mission_slug=slug,
        target_branch="main",
        mission_branch=f"kitty/mission-{slug}",
        lanes=[SimpleNamespace(lane_id="lane-planning", wp_ids=["WP01"])],
    )
    return tmp_path, manifest


@pytest.mark.parametrize(
    "meta",
    [
        {},  # unstamped legacy planning-only: topology would only be DERIVED
        {"mission_branch": "kitty/mission-legacy-plan-only-01ABCDEF"},  # marker without a stored topology
        {"topology": "single_branch"},  # stored topology without the create-time mint marker
        {"topology": "lanes", "mission_branch": "kitty/mission-legacy-plan-only-01ABCDEF"},
    ],
)
def test_legacy_planning_only_mission_is_never_landed(tmp_path: Path, meta: dict[str, object]) -> None:
    """LEGACY CONTROL: only STORED single_branch + a minted ``mission_branch`` lands.

    A legacy manifest always has ``mission_branch != target_branch``; that must not
    flip planning_artifact_only, the preflight checkout, done-ordering or coord teardown.
    """
    from specify_cli.lanes.single_branch_landing import authorship_window, expected_consolidate_checkout, lands_mission_branch

    repo, manifest = _legacy_repo(tmp_path, meta)
    assert lands_mission_branch(repo, manifest) is False
    assert expected_consolidate_checkout(repo, manifest, "main") == "main"
    assert authorship_window(repo, manifest.mission_slug, manifest.mission_branch, "main") is None


def test_protected_meta_is_landed_positive_control(tmp_path: Path) -> None:
    from specify_cli.lanes.single_branch_landing import lands_mission_branch

    repo, manifest = _legacy_repo(tmp_path, {"topology": "single_branch", "mission_branch": "kitty/mission-legacy-plan-only-01ABCDEF"})
    assert lands_mission_branch(repo, manifest) is True


_MINTED = "kitty/mission-legacy-plan-only-01ABCDEF"
_PROTECTED_META = {"topology": "single_branch", "mission_branch": _MINTED}


def _current(repo: Path) -> str:
    return _git(repo, "rev-parse", "--abbrev-ref", "HEAD")


def test_expected_checkout_is_the_mission_branch_from_a_third_branch(tmp_path: Path) -> None:
    """Off both the target and the minted branch, the remedy must name the branch the mission lives on."""
    from specify_cli.lanes.single_branch_landing import expected_consolidate_checkout

    repo, manifest = _legacy_repo(tmp_path, _PROTECTED_META)
    _git(repo, "branch", _MINTED)
    _git(repo, "checkout", "-q", "-b", "scratch")

    assert expected_consolidate_checkout(repo, manifest, "main") == _MINTED


def test_expected_checkout_tolerates_the_target_and_the_minted_branch(tmp_path: Path) -> None:
    """Unchanged: on the target (a ``--resume`` after switch-back) the target is expected; on the minted branch, that one."""
    from specify_cli.lanes.single_branch_landing import expected_consolidate_checkout

    repo, manifest = _legacy_repo(tmp_path, _PROTECTED_META)
    _git(repo, "branch", _MINTED)
    assert expected_consolidate_checkout(repo, manifest, "main") == "main"
    _git(repo, "checkout", "-q", _MINTED)
    assert expected_consolidate_checkout(repo, manifest, "main") == _MINTED


def test_expected_checkout_falls_back_to_target_when_the_mission_branch_is_gone(tmp_path: Path) -> None:
    from specify_cli.lanes.single_branch_landing import expected_consolidate_checkout

    repo, manifest = _legacy_repo(tmp_path, _PROTECTED_META)
    _git(repo, "checkout", "-q", "-b", "scratch")

    assert expected_consolidate_checkout(repo, manifest, "main") == "main"


def test_branch_holding_mission_files_finds_the_minted_branch(tmp_path: Path) -> None:
    """A consolidate from ``main`` cannot read ``lanes.json``; the error must say where the mission is."""
    from specify_cli.lanes.single_branch_landing import branch_holding_path

    repo, _manifest = _legacy_repo(tmp_path, _PROTECTED_META)
    rel = "kitty-specs/legacy-plan-only-01ABCDEF/lanes.json"
    _git(repo, "checkout", "-q", "-b", _MINTED)
    (repo / rel).write_text("{}\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "lanes on the mission branch")
    _git(repo, "checkout", "-q", "main")

    assert branch_holding_path(repo, rel) == _MINTED
    assert branch_holding_path(repo, "kitty-specs/other/lanes.json") is None


def test_consolidate_from_target_names_the_mission_branch_when_lanes_json_is_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Real entry point: on ``main`` (files only on the minted branch) the refusal names the branch, not ``finalize-tasks``.

    Since #8176 the placement seam refuses first (``PLANNING_CHECKOUT_MISSING``, through the
    origin gate), before the lanes manifest is looked for.
    """
    import typer

    repo, slug, minted = _approved_mission(tmp_path, monkeypatch, "cons-from-main")
    _git(repo, "checkout", "-q", "main")
    refs_before = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)")

    with pytest.raises(typer.Exit) as excinfo:
        _consolidate(repo, slug)

    assert excinfo.value.exit_code == 1
    out = " ".join(capsys.readouterr().out.split())
    assert f"git switch {minted}" in out
    assert "finalize-tasks" not in out
    # #8241: the Mission is accepted on its branch; the absent meta.json on main is not read as a
    # missing acceptance, and this refusal moves nothing and leaves no merge record behind.
    assert "ACCEPTANCE_NOT_RECORDED" not in out
    assert _git(repo, "for-each-ref", "--format=%(refname) %(objectname)") == refs_before, "no ref may move"
    assert not list((repo / ".kittify" / "runtime" / "merge").glob("*/state.json")), "no merge record"
    assert _git(repo, "status", "--porcelain") == "", "the checkout is unchanged"
