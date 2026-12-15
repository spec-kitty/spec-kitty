"""#5744: move-task's lane auto-commit leaves the lane's own kitty-specs writes out.

The commit guard refuses a lane's ``kitty-specs/`` write at commit time. If the
``for_review`` auto-commit swept such a file in, the hook would refuse the whole
commit and the code deliverables would stay uncommitted too. The file is held
back, kept on disk, and named with its home instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.specify_cli.cli.commands.agent.test_mt_lane_coord_residue_2549 import (
    _DELIVERABLE_REL,
    _LANE_BRANCH,
    _MISSION_SLUG,
    _git,
    _make_lane_worktree,
)

from tests._support.wp_ownership import work_package_owning

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_NOTES_REL = f"kitty-specs/{_MISSION_SLUG}/tasks/WP01-notes.md"


def test_lane_auto_commit_keeps_code_and_leaves_lane_specs_write_on_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.cli.commands.agent import tasks as _tasks
    from specify_cli.cli.commands.agent.tasks_move_task import _MoveTaskState, _mt_commit_lane_deliverables
    from specify_cli.workspace.context import ResolvedWorkspace

    repo, lane_wt = _make_lane_worktree(tmp_path)
    (lane_wt / _NOTES_REL).parent.mkdir(parents=True, exist_ok=True)
    (lane_wt / _NOTES_REL).write_text("evidence the review needs\n", encoding="utf-8")
    resolved = ResolvedWorkspace(
        mission_slug=_MISSION_SLUG,
        wp_id="WP01",
        execution_mode="worktree",
        mode_source="test",
        resolution_kind="lane_workspace",
        workspace_name=f"{_MISSION_SLUG}-lane-a",
        worktree_path=lane_wt,
        branch_name=_LANE_BRANCH,
        lane_id="lane-a",
        lane_wp_ids=["WP01"],
    )
    monkeypatch.setattr(_tasks, "resolve_workspace_for_wp", lambda *a, **k: resolved)
    st = _MoveTaskState(
        task_id="WP01",
        to="for_review",
        mission=_MISSION_SLUG,
        agent=None,
        assignee=None,
        shell_pid=None,
        note=None,
        review_feedback_file=None,
        approval_ref=None,
        reviewer=None,
        self_review_fallback=False,
        intended_reviewer=None,
        reviewer_failure_reason=None,
        done_override_reason=None,
        force=True,
        tracker_ref=None,
        skip_review_artifact_check=False,
        auto_commit=True,
        json_output=True,
    )
    st.main_repo_root = repo
    st.mission_slug = _MISSION_SLUG
    st.wp = work_package_owning(tmp_path / "tasks", "WP01", "src/**")

    _mt_commit_lane_deliverables(st)

    committed = set(_git(lane_wt, "show", "--name-only", "--pretty=format:", "HEAD").splitlines())
    assert _DELIVERABLE_REL in committed
    assert _NOTES_REL not in committed
    assert (lane_wt / _NOTES_REL).read_text(encoding="utf-8") == "evidence the review needs\n"
