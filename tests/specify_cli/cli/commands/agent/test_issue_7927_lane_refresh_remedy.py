"""#7927: the pre-review "behind its base" refusal names the lane sync point, never ``git rebase``.

A code lane of a coordination Mission holds the merge commits its claim made from its dependency lanes.
``git rebase <base>`` linearises them and gives every dependency commit a new SHA, so a
later lane that merges this lane and the original dependency lanes meets two copies of
the same change. The refusal printed by ``move-task --to for_review`` used to prescribe
exactly that rebase. It now prints the re-entry command, and this test follows it: the
printed command refreshes the lane by a merge, and ``move-task`` then succeeds.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from specify_cli import app as root_app
from tests.specify_cli.cli.commands.agent.test_issue_4905_coord_staging import (
    _build_two_lane_coord_mission,
    _commit_wp01_implementation,
    _run_implement,
    runner,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


def _checkout_of(repo_root: Path, branch: str) -> Path:
    """The worktree that has *branch* checked out."""
    current: Path | None = None
    for line in _git(repo_root, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            current = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}" and current is not None:
            return current
    raise AssertionError(f"no checkout holds {branch}")


def _move_to_review(mission: str) -> tuple[int, str]:
    result = runner.invoke(root_app, ["agent", "tasks", "move-task", "WP01", "--to", "for_review", "--mission", mission])
    return result.exit_code, result.output


def test_behind_lane_refusal_prints_the_lane_sync_command_and_it_works(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo_root, mission, coord_branch = _build_two_lane_coord_mission(tmp_path, monkeypatch, mission_slug="lane-refresh-7927")
    claim = _run_implement(mission, "WP01")
    assert claim.exit_code == 0, claim.output
    _commit_wp01_implementation(repo_root, mission)
    lane = repo_root / ".worktrees" / f"{mission}-lane-a"

    # The coordination branch gains a source commit the lane does not have.
    coord = _checkout_of(repo_root, coord_branch)
    (coord / "src").mkdir(exist_ok=True)
    (coord / "src" / "upstream.py").write_text("UPSTREAM = 1\n", encoding="utf-8")
    _git(coord, "add", "src/upstream.py")
    _git(coord, "commit", "-q", "-m", "upstream source change")

    exit_code, output = _move_to_review(mission)
    assert exit_code != 0, output
    assert "git rebase" not in output, output
    printed = f"spec-kitty agent action implement WP01 --mission {mission} --agent <agent>"
    assert printed in output, output

    # Follow the printed command (naming the agent): the lane sync point merges the base in.
    lane_tip_before = _git(lane, "rev-parse", "HEAD")
    resume = _run_implement(mission, "WP01")
    assert resume.exit_code == 0, resume.output
    assert (lane / "src" / "upstream.py").is_file()
    # A merge, not a rebase: the reviewed commit keeps its SHA and stays on the lane.
    _git(lane, "merge-base", "--is-ancestor", lane_tip_before, "HEAD")

    exit_code, output = _move_to_review(mission)
    assert exit_code == 0, output


def test_without_a_sync_point_the_remedy_says_why_it_is_a_merge(tmp_path: Path) -> None:
    """A lane with no coordination branch to sync from has no CLI route: a merge, never a rebase, with the reason."""
    from specify_cli.cli.commands.agent.tasks_parsing_validation import _lane_refresh_lines

    lines = _lane_refresh_lines(tmp_path, "kitty/mission-m", "m", "WP01", "for_review", syncs_from_check_branch=False)

    assert "  git merge --no-edit kitty/mission-m" in lines
    assert any(line.startswith("No spec-kitty command refreshes this lane from kitty/mission-m") for line in lines)
    assert not any("git rebase" in line or "spec-kitty agent action implement" in line for line in lines)
    assert lines[-1] == "Then retry: spec-kitty agent tasks move-task WP01 --to for_review --mission m"


@pytest.mark.parametrize("target", ["approved", "done"])
@pytest.mark.parametrize("syncs", [True, False])
def test_an_approval_move_reopens_the_wp_before_the_refresh(tmp_path: Path, target: str, syncs: bool) -> None:
    """A commit after the approval is refused at consolidate, so the route reopens the WP and costs a re-review."""
    from specify_cli.cli.commands.agent.tasks_parsing_validation import _lane_refresh_lines

    lines = _lane_refresh_lines(tmp_path, "kitty/mission-m", "m", "WP01", target, syncs_from_check_branch=syncs)

    reopen = "  spec-kitty agent tasks move-task WP01 --to planned --review-feedback-file <file> --mission m"
    reclaim = "  spec-kitty agent action implement WP01 --mission m --agent <agent>"
    hand_back = "  spec-kitty agent tasks move-task WP01 --to for_review --mission m"
    assert lines.index(reopen) < lines.index(reclaim) < lines.index(hand_back)
    assert "re-review" in lines[0]
    assert ("  git merge --no-edit kitty/mission-m" in lines) is (not syncs)
    assert lines[-1].endswith(f"retry: spec-kitty agent tasks move-task WP01 --to {target} --mission m")
    assert not any("git rebase" in line for line in lines)


def test_only_the_coordination_branch_is_synced_by_reentry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-entry merges the coordination branch only: a lane checked against another base has no CLI route."""
    from specify_cli.cli.commands.agent.tasks_parsing_validation import _lane_syncs_from

    repo_root, mission, coord_branch = _build_two_lane_coord_mission(tmp_path, monkeypatch, mission_slug="lane-refresh-scope-7927")

    assert _lane_syncs_from(repo_root, mission, coord_branch) is True
    assert _lane_syncs_from(repo_root, mission, "refs/remotes/origin/some-lane") is False


def _lane_workspaces(tmp_path: Path) -> tuple[MagicMock, MagicMock]:
    from specify_cli.workspace.context import ResolvedWorkspace

    current = MagicMock(spec=ResolvedWorkspace, resolution_kind="lane_workspace", branch_name="kitty/lane-a", worktree_path=tmp_path / "a")
    dep = MagicMock(spec=ResolvedWorkspace, resolution_kind="lane_workspace", branch_name="kitty/lane-b", worktree_path=tmp_path / "b")
    return dep, current


@pytest.mark.parametrize("state", ["approved", "done"])
def test_an_approved_or_done_dependent_gets_the_reopen_route(tmp_path: Path, state: str) -> None:
    """The Dependency Alert follows the refusal's rule: a reviewed dependent is reopened, never merged into."""
    from specify_cli.cli.commands.agent.tasks_dependency_graph import _dependent_rebase_lines

    dep, current = _lane_workspaces(tmp_path)
    text = "\n".join(_dependent_rebase_lines("WP02", dep, current, mission_slug="m", dep_lane=state, has_coordination=True))

    assert "spec-kitty agent tasks move-task WP02 --to planned --review-feedback-file <file> --mission m" in text
    assert "git merge" not in text
    assert "git rebase" not in text


def test_an_in_review_dependent_gets_a_merge_not_a_reentry(tmp_path: Path) -> None:
    """Re-entering an in-review dependent would send it back, so it is told to merge."""
    from specify_cli.cli.commands.agent.tasks_dependency_graph import _dependent_rebase_lines

    dep, current = _lane_workspaces(tmp_path)
    text = "\n".join(_dependent_rebase_lines("WP02", dep, current, mission_slug="m", dep_lane="in_review", has_coordination=True))

    assert "git merge --no-edit kitty/lane-a" in text
    assert "action implement" not in text
