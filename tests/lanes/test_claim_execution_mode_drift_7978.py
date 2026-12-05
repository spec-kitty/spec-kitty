"""#7978: a claim names execution-mode drift instead of a misleading ancestry error.

Scenario from the report, on real git: after ``finalize-tasks`` placed WP02 in
code lane ``lane-b`` (depending on approved ``lane-a``), WP02's frontmatter was
changed by hand to ``execution_mode: planning_artifact``. Workspace resolution
then picks the planning workspace (the repository root checkout), the code lane
has no worktree, and the claim used to refuse with "ancestry could not be
established after self-heal for: approved dependency lane lane-a", which names
the wrong cause and gives no route out.
"""

from __future__ import annotations

import pytest

from pathlib import Path

import specify_cli.lanes.implement_support as implement_support
from specify_cli.lanes.implement_support import (
    EXECUTION_MODE_DRIFT,
    ExecutionModeDriftError,
    resolve_claim_ancestry_gate,
)
from specify_cli.lanes.persistence import read_lanes_json
from specify_cli.status.models import Lane
from specify_cli.workspace.context import clear_workspace_resolution_caches, resolve_workspace_for_wp
from tests.specify_cli.cli.commands.agent.test_claim_ancestry_gate import (
    _MISSION_SLUG,
    _WP_DEP,
    _WP_SELF,
    _create_lane_a_branch,
    _feature_dir,
    _git,
    _init_repo,
    _seed_wp_lane,
    _write_meta_and_lanes,
)

pytestmark = [pytest.mark.fast, pytest.mark.git_repo]


def _write_wp(repo: Path, wp_id: str, execution_mode: str) -> None:
    tasks = _feature_dir(repo) / "tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / f"{wp_id}-task.md").write_text(
        f"---\nwork_package_id: {wp_id}\ntitle: {wp_id} task\ndependencies: []\n"
        "requirement_refs: []\nsubtasks: []\n"
        f"owned_files:\n- kitty-specs/{_MISSION_SLUG}/notes-{wp_id}.md\n"
        f"authoritative_surface: kitty-specs/{_MISSION_SLUG}/\nexecution_mode: {execution_mode}\n---\n\n# Task\n",
        encoding="utf-8",
    )


@pytest.fixture(autouse=True)
def _fresh_resolution_caches() -> None:
    clear_workspace_resolution_caches()


def _drifted_repo(tmp_path: Path, wp_self_mode: str) -> Path:
    """Finalized lanes (WP02 in code lane-b after approved lane-a), WP02's mode then edited by hand."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    _write_meta_and_lanes(repo)
    _write_wp(repo, _WP_DEP, "code_change")
    _write_wp(repo, _WP_SELF, wp_self_mode)
    _git(repo, "add", "kitty-specs")
    _git(repo, "commit", "-qm", "analysis remediation: WP02 mode edited after finalize")
    _create_lane_a_branch(repo)
    _seed_wp_lane(repo, _WP_DEP, Lane.APPROVED)
    _git(repo, "add", "kitty-specs")
    _git(repo, "commit", "-qm", "approved dependency")
    return repo


@pytest.mark.parametrize("heal_raises", [False, True])
def test_planning_artifact_wp_in_code_lane_refuses_with_named_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, heal_raises: bool) -> None:
    repo = _drifted_repo(tmp_path, "planning_artifact")
    if heal_raises:

        def _failing_heal(main_repo_root: Path, mission_slug: str, wp_id: str) -> None:
            raise RuntimeError("self-heal cannot run")

        monkeypatch.setattr(implement_support, "reenter_lane_self_heal", _failing_heal)
    # The claim resolves the planning workspace (the repository root checkout), not lane-b.
    workspace = resolve_workspace_for_wp(repo, _MISSION_SLUG, _WP_SELF)
    assert workspace.execution_mode == "planning_artifact"
    assert not (repo / ".worktrees" / f"{_MISSION_SLUG}-lane-b").exists()
    head_before = _git(repo, "rev-parse", "HEAD")

    with pytest.raises(ExecutionModeDriftError) as caught:
        resolve_claim_ancestry_gate(repo, _MISSION_SLUG, _feature_dir(repo), _WP_SELF, workspace.worktree_path)

    err = caught.value
    assert err.error_code == EXECUTION_MODE_DRIFT
    if heal_raises:
        assert isinstance(err.__cause__, RuntimeError)
    message = str(err)
    # Names the WP, both values, and the recovery route.
    assert _WP_SELF in message
    assert "lane-b" in message
    assert "finalize-tasks" in message
    # Not the misleading ancestry diagnostic.
    assert "ancestry could not be established" not in message
    payload = err.to_dict()
    assert payload["error_code"] == EXECUTION_MODE_DRIFT
    assert payload["wp_id"] == _WP_SELF
    assert payload["execution_mode"] == "planning_artifact"
    assert payload["lane_id"] == "lane-b"
    assert payload["next_step"]
    assert payload["missing_refs"] and "lane-a" in payload["missing_refs"][0]
    # The code-lane self-heal touched nothing: nothing merged into the root checkout, no lane worktree.
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert not (repo / ".worktrees" / f"{_MISSION_SLUG}-lane-b").exists()
    # The finalized manifest is untouched.
    manifest = read_lanes_json(_feature_dir(repo))
    assert manifest is not None
    lane = manifest.lane_for_wp(_WP_SELF)
    assert lane is not None and lane.lane_id == "lane-b"


def test_code_change_wp_in_code_lane_keeps_the_ancestry_route(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No drift: the claim gate behaves as before (self-heal, then the ancestry verdict)."""
    repo = _drifted_repo(tmp_path, "code_change")
    healed: list[str] = []
    real_heal = implement_support.reenter_lane_self_heal

    def _spy_heal(main_repo_root: Path, mission_slug: str, wp_id: str) -> None:
        healed.append(wp_id)
        real_heal(main_repo_root, mission_slug, wp_id)

    monkeypatch.setattr(implement_support, "reenter_lane_self_heal", _spy_heal)
    root = repo  # deliberately the wrong checkout: lane-a is not an ancestor of it
    result = resolve_claim_ancestry_gate(repo, _MISSION_SLUG, _feature_dir(repo), _WP_SELF, root)
    assert healed == [_WP_SELF]
    assert result.ok is False
    assert any("lane-a" in ref for ref in result.missing_refs)


def test_drifted_wp_whose_self_heal_restores_ancestry_still_claims(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A drifted WP whose recheck passes is not refused: only the refusal changes, never a pass."""
    repo = _drifted_repo(tmp_path, "planning_artifact")

    def _merging_heal(main_repo_root: Path, mission_slug: str, wp_id: str) -> None:
        branch = _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/kitty/*lane-a*")
        _git(repo, "merge", "-q", "--no-edit", branch)

    monkeypatch.setattr(implement_support, "reenter_lane_self_heal", _merging_heal)
    result = resolve_claim_ancestry_gate(repo, _MISSION_SLUG, _feature_dir(repo), _WP_SELF, repo)
    assert result.ok is True
