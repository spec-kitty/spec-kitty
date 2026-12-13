"""Readiness-gating coverage for the ``tasks_dependency_graph`` seam (WP05, #2058).

Fills the research-flagged readiness coverage gap (FR-003, FR-004):

- A WP whose dependent is still ``in_progress`` is surfaced as incomplete, so a
  for_review transition cannot silently proceed without the dependency alert.
- ``get_dependents`` surfaces direct dependents correctly through the seam.
- The planning-artifact-only behind-commit path returns True when upstream
  commits only touch planning/status files (so lane transitions are not blocked
  by metadata churn), and False when any source file changed.

These exercise the moved helpers directly, without driving the full
``move_task`` command flow.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from specify_cli.cli.commands.agent.tasks_dependency_graph import (
    _behind_commits_touch_only_planning_artifacts,
    _check_dependent_warnings,
    _count_behind_commits_outside_planning_artifacts,
    compute_incomplete_dependents,
)
from specify_cli.core.dependency_graph import get_dependents
from specify_cli.status import Lane, StatusEvent
from tests._support.status_seed import seed_status_event

pytestmark = [pytest.mark.unit, pytest.mark.fast]

MISSION_SLUG = "010-readiness-mission"


def _event(wp_id: str, from_lane: str, to_lane: str, event_id: str) -> StatusEvent:
    return StatusEvent(
        event_id=event_id,
        mission_slug=MISSION_SLUG,
        wp_id=wp_id,
        from_lane=Lane(from_lane),
        to_lane=Lane(to_lane),
        at="2026-01-01T12:00:00+00:00",
        actor="test-agent",
        force=False,
        execution_mode="worktree",
    )


def _seed(feature_dir: Path, *events: StatusEvent) -> None:
    for ev in events:
        seed_status_event(feature_dir, ev)


# ---------------------------------------------------------------------------
# compute_incomplete_dependents — readiness gating (FR-003 / FR-004)
# ---------------------------------------------------------------------------


def test_dependent_in_progress_is_incomplete(tmp_path: Path) -> None:
    """WP02 depends on WP01; WP02 is in_progress → surfaced as incomplete.

    This is the readiness gate: moving WP01 to for_review must report that a
    dependent is still mid-flight rather than treat it as complete.
    """
    graph = {"WP01": [], "WP02": ["WP01"]}
    _seed(
        tmp_path,
        _event("WP02", "planned", "claimed", "01HZCLAIM00000000000000001"),
        _event("WP02", "claimed", "in_progress", "01HZPROG000000000000000001"),
    )

    incomplete = compute_incomplete_dependents("WP01", tmp_path, graph)

    assert incomplete == ["WP02"]


def test_dependent_done_is_not_incomplete(tmp_path: Path) -> None:
    """A dependent that reached an advanced lane is not flagged as incomplete."""
    graph = {"WP01": [], "WP02": ["WP01"]}
    _seed(
        tmp_path,
        _event("WP02", "planned", "claimed", "01HZCLAIM00000000000000002"),
        _event("WP02", "claimed", "in_progress", "01HZPROG000000000000000002"),
        _event("WP02", "in_progress", "for_review", "01HZREVIEW0000000000000002"),
        _event("WP02", "for_review", "approved", "01HZAPPRV00000000000000002"),
    )

    incomplete = compute_incomplete_dependents("WP01", tmp_path, graph)

    assert incomplete == []


def test_dependent_under_review_is_incomplete(tmp_path: Path) -> None:
    """A dependent waiting for review was built on the older base too: it is still warned about."""
    graph = {"WP01": [], "WP02": ["WP01"]}
    _seed(
        tmp_path,
        _event("WP02", "planned", "claimed", "01HZCLAIM00000000000000003"),
        _event("WP02", "claimed", "in_progress", "01HZPROG000000000000000003"),
        _event("WP02", "in_progress", "for_review", "01HZREVIEW0000000000000003"),
    )

    assert compute_incomplete_dependents("WP01", tmp_path, graph) == ["WP02"]


def test_canceled_dependent_is_not_incomplete(tmp_path: Path) -> None:
    graph = {"WP01": [], "WP02": ["WP01"]}
    _seed(tmp_path, _event("WP02", "planned", "canceled", "01HZCANCEL0000000000000004"))

    assert compute_incomplete_dependents("WP01", tmp_path, graph) == []


def test_no_dependents_returns_empty(tmp_path: Path) -> None:
    """A WP nobody depends on yields no incomplete dependents (and no event read)."""
    graph = {"WP01": [], "WP02": ["WP01"]}

    assert compute_incomplete_dependents("WP02", tmp_path, graph) == []


def test_missing_event_log_treats_dependents_as_planned(tmp_path: Path) -> None:
    """With no event log, dependents default to PLANNED → incomplete.

    Exercises the graceful-fallback branch where ``read_events`` finds nothing,
    so the lane map is empty and every dependent is treated as not-yet-done.
    """
    graph = {"WP01": [], "WP02": ["WP01"], "WP03": ["WP01"]}

    incomplete = compute_incomplete_dependents("WP01", tmp_path, graph)

    assert sorted(incomplete) == ["WP02", "WP03"]


def test_get_dependents_surfaces_direct_dependents() -> None:
    """``get_dependents`` (re-imported by the seam) returns direct dependents."""
    graph = {"WP01": [], "WP02": ["WP01"], "WP03": ["WP01"], "WP04": ["WP02"]}

    assert sorted(get_dependents("WP01", graph)) == ["WP02", "WP03"]
    assert get_dependents("WP02", graph) == ["WP04"]
    assert get_dependents("WP04", graph) == []


# ---------------------------------------------------------------------------
# _check_dependent_warnings — composition over the pure core
# ---------------------------------------------------------------------------


def test_check_dependent_warnings_skips_non_for_review() -> None:
    """No graph build, no resolution when the target lane is not for_review."""
    with patch(
        "specify_cli.cli.commands.agent.tasks_dependency_graph.build_dependency_graph"
    ) as build_mock:
        _check_dependent_warnings(Path("/repo"), MISSION_SLUG, "WP01", Lane.IN_PROGRESS, json_mode=False)
    build_mock.assert_not_called()


def test_check_dependent_warnings_skips_json_mode() -> None:
    """JSON mode suppresses the warning path entirely."""
    with patch(
        "specify_cli.cli.commands.agent.tasks_dependency_graph.build_dependency_graph"
    ) as build_mock:
        _check_dependent_warnings(Path("/repo"), MISSION_SLUG, "WP01", Lane.FOR_REVIEW, json_mode=True)
    build_mock.assert_not_called()


def test_check_dependent_warnings_emits_alert_for_incomplete_dependent(tmp_path: Path) -> None:
    """for_review with an in_progress dependent prints the dependency alert."""
    feature_dir = tmp_path / "kitty-specs" / MISSION_SLUG
    feature_dir.mkdir(parents=True)
    _seed(
        feature_dir,
        _event("WP02", "planned", "claimed", "01HZCLAIM00000000000000003"),
        _event("WP02", "claimed", "in_progress", "01HZPROG000000000000000003"),
    )

    dep_ws = MagicMock()
    dep_ws.branch_name = None  # planning-lane workspace branch
    seam = "specify_cli.cli.commands.agent.tasks_dependency_graph"
    # read-surface-ssot-closeout WP08 / FR-001: the STATUS leg now routes
    # through the late-imported ``mission_runtime.placement_seam(...)
    # .read_dir(STATUS_STATE)`` seam — stub the seam, not the retired
    # ``resolve_feature_dir_for_mission`` name.
    mock_seam = MagicMock()
    mock_seam.read_dir.return_value = feature_dir
    with (
        patch(f"{seam}.get_main_repo_root", return_value=tmp_path),
        patch("mission_runtime.placement_seam", return_value=mock_seam),
        patch(f"{seam}.build_dependency_graph", return_value={"WP01": [], "WP02": ["WP01"]}),
        patch(f"{seam}.resolve_workspace_for_wp", return_value=dep_ws),
        patch(f"{seam}.console") as console_mock,
    ):
        _check_dependent_warnings(tmp_path, MISSION_SLUG, "WP01", Lane.FOR_REVIEW, json_mode=False)

    printed = " ".join(str(call.args[0]) for call in console_mock.print.call_args_list if call.args)
    assert "Dependency Alert" in printed
    assert "WP02" in printed


def _lane_ws(wp: str, branch: str | None, worktree: str, kind: str = "lane_workspace") -> MagicMock:
    ws = MagicMock()
    ws.wp_id = wp
    ws.branch_name = branch
    ws.worktree_path = Path(worktree)
    ws.resolution_kind = kind
    return ws


def _alert_lines(tmp_path: Path, feature_dir: Path, workspaces: dict[str, MagicMock]) -> list[str]:
    seam = "specify_cli.cli.commands.agent.tasks_dependency_graph"
    mock_seam = MagicMock()
    mock_seam.read_dir.return_value = feature_dir
    graph = {wp: ([] if wp == "WP01" else ["WP01"]) for wp in workspaces}
    with (
        patch(f"{seam}.get_main_repo_root", return_value=tmp_path),
        patch("mission_runtime.placement_seam", return_value=mock_seam),
        patch(f"{seam}.build_dependency_graph", return_value=graph),
        patch(f"{seam}.resolve_workspace_for_wp", side_effect=lambda _r, _s, wp: workspaces[wp]),
        patch(f"{seam}.console") as console_mock,
    ):
        _check_dependent_warnings(tmp_path, MISSION_SLUG, "WP01", Lane.FOR_REVIEW, json_mode=False)
    return [str(call.args[0]) for call in console_mock.print.call_args_list if call.args]


def test_check_dependent_warnings_emits_a_line_per_lane(tmp_path: Path) -> None:
    """Same-lane dependents get a 'shares branch' note; others are told to check their status first (#7332)."""
    feature_dir = tmp_path / "kitty-specs" / MISSION_SLUG
    feature_dir.mkdir(parents=True)
    _seed(
        feature_dir,
        _event("WP02", "planned", "in_progress", "01HZPROG000000000000000004"),
        _event("WP03", "planned", "in_progress", "01HZPROG000000000000000005"),
    )
    workspaces = {
        "WP01": _lane_ws("WP01", "lane-current", "/wt/current"),
        "WP02": _lane_ws("WP02", "lane-current", "/wt/current"),  # shares the WP01 branch
        "WP03": _lane_ws("WP03", "lane-other", "/wt/other"),
    }

    lines = _alert_lines(tmp_path, feature_dir, workspaces)

    assert "     WP02: shares lane-current (same lane, no separate rebase command)" in lines
    assert "     WP03: on lane-other — after WP01 is approved, check WP03's current status before taking the changes in" in lines
    printed = " ".join(lines)
    assert "git rebase" not in printed
    assert "cd /wt/" not in printed


@pytest.mark.parametrize(
    "events",
    [
        pytest.param([("planned", "claimed")], id="claimed"),
        pytest.param([("planned", "in_progress")], id="in_progress"),
        pytest.param([("planned", "in_progress"), ("in_progress", "for_review")], id="for_review"),
        pytest.param([("planned", "in_progress"), ("in_progress", "for_review"), ("for_review", "in_review")], id="in_review"),
        pytest.param([("planned", "in_progress"), ("in_progress", "blocked")], id="blocked"),
        pytest.param([], id="planned-no-events"),
    ],
)
def test_an_other_lane_dependent_gets_no_command_whatever_its_status(tmp_path: Path, events: list[tuple[str, str]]) -> None:
    """#7332: implement refuses some statuses and the status can change before the moved WP is
    approved, so the alert never prints a command for another lane's dependent."""
    feature_dir = tmp_path / "kitty-specs" / MISSION_SLUG
    feature_dir.mkdir(parents=True)
    _seed(feature_dir, *(_event("WP03", src, dst, f"01HZSTATUS{i:016d}") for i, (src, dst) in enumerate(events)))
    # The moved WP sits on the planning lane: no lane branch (the `git rebase None` shape).
    workspaces = {
        "WP01": _lane_ws("WP01", None, str(tmp_path), kind="repo_root"),
        "WP03": _lane_ws("WP03", "lane-other", "/wt/other"),
    }

    lines = _alert_lines(tmp_path, feature_dir, workspaces)

    dep_lines = [line for line in lines if line.strip().startswith("WP03:")]
    assert dep_lines == ["     WP03: on lane-other — after WP01 is approved, check WP03's current status before taking the changes in"]
    printed = " ".join(lines)
    assert "None" not in printed
    assert "spec-kitty" not in printed
    assert "git rebase" not in printed


def test_check_dependent_warnings_silent_on_graph_build_failure(tmp_path: Path) -> None:
    """A graph-build failure is swallowed and produces no alert (graceful)."""
    seam = "specify_cli.cli.commands.agent.tasks_dependency_graph"
    mock_seam = MagicMock()
    mock_seam.read_dir.return_value = tmp_path
    with (
        patch(f"{seam}.get_main_repo_root", return_value=tmp_path),
        patch("mission_runtime.placement_seam", return_value=mock_seam),
        patch(f"{seam}.build_dependency_graph", side_effect=RuntimeError("boom")),
        patch(f"{seam}.console") as console_mock,
    ):
        _check_dependent_warnings(tmp_path, MISSION_SLUG, "WP01", Lane.FOR_REVIEW, json_mode=False)

    console_mock.print.assert_not_called()


# ---------------------------------------------------------------------------
# _behind_commits_touch_only_planning_artifacts — planning-only fast path
# ---------------------------------------------------------------------------


def _subproc(returncode: int = 0, stdout: str = "") -> MagicMock:
    m = MagicMock()
    m.returncode = returncode
    m.stdout = stdout
    return m


def _diff_z(*paths: str) -> MagicMock:
    """A ``git diff --name-only -z`` result; ``kernel.git`` reads bytes."""
    m = _subproc(returncode=0)
    m.stdout = b"".join(path.encode() + b"\0" for path in paths)
    m.stderr = b""
    return m


def test_behind_commits_planning_only_returns_true(tmp_path: Path) -> None:
    """Upstream commits touching only kitty-specs/<mission>/ are non-blocking."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),  # merge-base
        _diff_z(f"kitty-specs/{MISSION_SLUG}/tasks.md", f"kitty-specs/{MISSION_SLUG}/status.events.jsonl"),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is True


def test_behind_commits_source_change_returns_false(tmp_path: Path) -> None:
    """Any non-planning file in the behind set blocks the transition."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),
        _diff_z(f"kitty-specs/{MISSION_SLUG}/tasks.md", "src/specify_cli/foo.py"),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is False


def test_behind_commits_detached_head_merge_base_failure(tmp_path: Path) -> None:
    """Detached HEAD / missing ref → merge-base fails → graceful False."""
    with patch("subprocess.run", return_value=_subproc(returncode=128, stdout="")):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "missing-ref", MISSION_SLUG)
    assert result is False


def test_behind_commits_empty_merge_base_returns_false(tmp_path: Path) -> None:
    """Empty merge-base output (no common ancestor) → graceful False."""
    with patch("subprocess.run", return_value=_subproc(returncode=0, stdout="\n")):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is False


def test_behind_commits_diff_subprocess_failure_returns_false(tmp_path: Path) -> None:
    """A failing diff subprocess → graceful False."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),  # merge-base ok
        _subproc(returncode=129, stdout=""),  # diff fails
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is False


def test_behind_commits_no_changed_files_returns_true(tmp_path: Path) -> None:
    """Empty diff (already up to date) → True (non-blocking)."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),
        _diff_z(),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is True


def test_behind_commits_diffs_check_branch_not_head(tmp_path: Path) -> None:
    """Regression (F1, mission merge-base-diff-ssot-01KX44SD): the diff TARGET
    is ``check_branch``, not HEAD.

    ``_behind_commits_touch_only_planning_artifacts`` must compute its
    merge-base via the canonical two-ref ``git_merge_base`` primitive — never
    the HEAD-relative ``merge_base_changed_files`` convenience — and must diff
    ``merge_base..check_branch``, never ``merge_base..HEAD``, which would
    silently invert which commits are inspected.
    """
    recorded_cmds: list[list[str]] = []

    def _record(cmd: list[str], **_kwargs: object) -> MagicMock:
        recorded_cmds.append(list(cmd))
        if cmd[:2] == ["git", "merge-base"]:
            return _subproc(returncode=0, stdout="abc123\n")
        return _diff_z()

    with patch("subprocess.run", side_effect=_record):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "release/upstream", MISSION_SLUG)

    assert result is True  # empty diff → non-blocking

    diff_cmds = [cmd for cmd in recorded_cmds if "diff" in cmd]
    assert len(diff_cmds) == 1, f"expected exactly one diff invocation, got {recorded_cmds!r}"
    # The consolidated site now routes through core.vcs.git.git_diff_names_checked,
    # which uses the two-arg <base> <head> form (equivalent to base..head for
    # --name-only). The diff TARGET must still be check_branch, never HEAD (F1).
    revisions = diff_cmds[0][: diff_cmds[0].index("--")]
    diff_base, diff_head = revisions[-2], revisions[-1]
    assert (diff_base, diff_head) == ("abc123", "release/upstream"), (
        f"diff must target merge_base..check_branch, not merge_base..HEAD (F1 regression): {diff_cmds[0]!r}"
    )
    assert "HEAD" not in diff_cmds[0], f"diff must not reference HEAD (F1): {diff_cmds[0]!r}"


# ---------------------------------------------------------------------------
# _behind_commits_touch_only_planning_artifacts — #3940 whole-tree ledger roots
# ---------------------------------------------------------------------------


def test_behind_commits_other_mission_ledger_is_non_blocking(tmp_path: Path) -> None:
    """#3940: ledger commits for OTHER missions on the target branch are
    planning-only — a missions-family branch carries the orchestrator's
    ledger for every mission on it, and none of it is source divergence."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),  # merge-base
        _diff_z(
            f"kitty-specs/{MISSION_SLUG}/tasks.md",
            "kitty-specs/some-other-mission/status.events.jsonl",
            "kitty-specs/third-mission/plan.md",
        ),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is True


def test_behind_commits_kittify_subtree_is_non_blocking(tmp_path: Path) -> None:
    """#3940: the whole ``.kittify/`` tree is ledger state, not just the
    previously-allowed ``workspaces/``/config subset."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),  # merge-base
        _diff_z(".kittify/workspaces/wp01.json", ".kittify/missions/state.json", ".kittify/config.yml"),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is True


def test_behind_commits_mixed_ledger_and_source_still_blocks(tmp_path: Path) -> None:
    """#3940 guard: broadening the ledger roots must not let real source
    divergence through."""
    responses = [
        _subproc(returncode=0, stdout="abc123\n"),  # merge-base
        _diff_z("kitty-specs/other-mission/tasks.md", "src/specify_cli/foo.py"),
    ]
    with patch("subprocess.run", side_effect=responses):
        result = _behind_commits_touch_only_planning_artifacts(tmp_path, "main", MISSION_SLUG)
    assert result is False


# ---------------------------------------------------------------------------
# _count_behind_commits_outside_planning_artifacts — #3940 source-divergence count
# ---------------------------------------------------------------------------


def test_count_behind_commits_outside_ledger(tmp_path: Path) -> None:
    """Reports the pathspec-excluded count when it can be determined."""
    with patch("subprocess.run", return_value=_subproc(returncode=0, stdout="2\n")):
        result = _count_behind_commits_outside_planning_artifacts(tmp_path, "main", 88)
    assert result == 2


def test_count_behind_commits_failure_falls_back_to_raw_count(tmp_path: Path) -> None:
    """Fail-open fallback: an undeterminable count keeps the conservative raw
    behind count (the transition already blocks in that state)."""
    with patch("subprocess.run", return_value=_subproc(returncode=128, stdout="")):
        result = _count_behind_commits_outside_planning_artifacts(tmp_path, "main", 88)
    assert result == 88


def test_count_behind_commits_uses_ledger_excludes(tmp_path: Path) -> None:
    """The count pathspec excludes exactly the ledger roots, so the two
    #3940 helpers can never drift apart on what a ledger path is."""
    with patch("subprocess.run", return_value=_subproc(returncode=0, stdout="0\n")) as mock_run:
        _count_behind_commits_outside_planning_artifacts(tmp_path, "release/upstream", 7)
    cmd = mock_run.call_args.args[0]
    assert cmd[:3] == ["git", "rev-list", "--count"]
    assert "HEAD..release/upstream" in cmd
    assert cmd[-4:] == ["--", ".", ":(exclude)kitty-specs", ":(exclude).kittify"]
