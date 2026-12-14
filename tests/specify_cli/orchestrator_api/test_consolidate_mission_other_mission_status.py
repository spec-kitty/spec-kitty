"""``consolidate-mission`` refuses to land another Mission's status files (#7930 containment).

The orchestrator code-lane path lands with no reconciliation gate, so it cannot rely on the
``OTHER_MISSION_STATUS_CHANGED`` gate verdict of ``spec-kitty consolidate``. It refuses before
its first mutation instead (operator ruling 2026-11-29): when the Mission branch or a lane
changes another Mission's ``status.json`` / ``status.events.jsonl`` relative to the target, the
call fails ``PREFLIGHT_FAILED`` with ``data.preflight_error_code = OTHER_MISSION_STATUS_CHANGED``.
"""

from __future__ import annotations

import subprocess
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from specify_cli.orchestrator_api import consolidation as orchestrator_consolidation
from specify_cli.orchestrator_api.consolidation import CodedPreflightRefused, _refuse_other_mission_status_changes

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

OWN = "own-mission-01AAAAAA"
OTHER = "other-landed-01BBBBBB"
MISSION_BRANCH = f"kitty/mission-{OWN}"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "commit.gpgsign", "false")
    _commit(root, {f"kitty-specs/{OTHER}/status.json": '{"mission_number": ""}\n', f"kitty-specs/{OWN}/spec.md": "# own\n"}, "base")
    _git(root, "branch", MISSION_BRANCH)
    return root


def _manifest() -> MagicMock:
    manifest = MagicMock()
    manifest.target_branch = "main"
    manifest.mission_branch = MISSION_BRANCH
    return manifest


def _mission_tip(repo: Path) -> str:
    """The call's one Mission-branch read (``start_tip``), which the check takes instead of reading again."""
    return _git(repo, "rev-parse", f"refs/heads/{MISSION_BRANCH}")


def _on_mission_branch(repo: Path, files: dict[str, str]) -> str:
    _git(repo, "checkout", "-q", MISSION_BRANCH)
    sha = _commit(repo, files, "mission work")
    _git(repo, "checkout", "-q", "main")
    return sha


def test_mission_branch_changing_another_missions_status_is_refused(repo: Path) -> None:
    rel = f"kitty-specs/{OTHER}/status.json"
    _on_mission_branch(repo, {"feature.py": "v1\n", rel: '{"mission_number": "263"}\n'})

    with pytest.raises(CodedPreflightRefused) as refused:
        _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, _manifest(), lane_tips={}, mission_tip=_mission_tip(repo))

    assert refused.value.error_code == "OTHER_MISSION_STATUS_CHANGED"
    assert refused.value.error_codes == ("OTHER_MISSION_STATUS_CHANGED",)
    assert rel in str(refused.value)
    assert "no lane was merged" in str(refused.value)


def test_a_lane_changing_another_missions_event_log_is_refused(repo: Path) -> None:
    rel = f"kitty-specs/{OTHER}/status.events.jsonl"
    _git(repo, "checkout", "-q", "-b", "lane-a", MISSION_BRANCH)
    lane_tip = _commit(repo, {rel: "{}\n"}, "lane rewrites another Mission's log")
    _git(repo, "checkout", "-q", "main")

    with pytest.raises(CodedPreflightRefused) as refused:
        _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, _manifest(), lane_tips={"lane-a": lane_tip}, mission_tip=_mission_tip(repo))

    assert rel in str(refused.value)


def test_own_status_and_another_missions_planning_files_are_not_refused(repo: Path) -> None:
    _on_mission_branch(repo, {f"kitty-specs/{OWN}/status.json": "{}\n", f"kitty-specs/{OTHER}/spec.md": "# renamed term\n"})

    _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, _manifest(), lane_tips={}, mission_tip=_mission_tip(repo))


def test_another_mission_advancing_on_the_target_is_not_this_missions_change(repo: Path) -> None:
    _on_mission_branch(repo, {"feature.py": "v1\n"})
    _commit(repo, {f"kitty-specs/{OTHER}/status.json": '{"event_count": 9}\n'}, "the other Mission advances on the target")

    _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, _manifest(), lane_tips={}, mission_tip=_mission_tip(repo))


def test_unreadable_refs_refuse(repo: Path) -> None:
    with pytest.raises(RuntimeError, match="another Mission's status files"):
        _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, _manifest(), lane_tips={"lane-a": "0" * 40}, mission_tip=_mission_tip(repo))


def test_refusal_precedes_the_first_lane_merge(repo: Path) -> None:
    """``_execute_lane_merge`` runs the refusal before it consolidates any lane."""
    _on_mission_branch(repo, {f"kitty-specs/{OTHER}/status.json": '{"mission_number": "263"}\n'})
    lane = MagicMock()
    lane.lane_id = "lane-a"
    lane.wp_ids = ["WP01"]
    manifest = _manifest()
    manifest.lanes = [lane]
    retention = MagicMock(remove_worktree=False)
    gates = MagicMock(overall_pass=True, gates=[])
    with (
        patch("specify_cli.lanes.persistence.require_lanes_json", return_value=manifest),
        patch.object(orchestrator_consolidation, "_planning_read_dir", return_value=repo),
        patch.object(orchestrator_consolidation, "_refuse_unaccepted_mission"),
        patch.object(orchestrator_consolidation, "_refuse_persisted_retarget"),
        patch.object(orchestrator_consolidation, "_refuse_skip_worktree_landing"),
        patch.object(orchestrator_consolidation, "_refuse_protected_status_target"),
        patch.object(orchestrator_consolidation, "_refuse_protected_target_override"),
        patch.object(orchestrator_consolidation, "_refuse_hollow_or_self_reviewed_content"),
        patch("specify_cli.lanes.compute.is_planning_artifact_only", return_value=False),
        patch.object(orchestrator_consolidation, "_resolve_lane_merge_retention", return_value=(retention, True)),
        patch("specify_cli.policy.config.load_policy_config", return_value=MagicMock()),
        patch("specify_cli.policy.merge_gates.evaluate_merge_gates", return_value=gates),
        patch("specify_cli.consolidation.done_bookkeeping.acceptably_canceled_wp_ids", return_value=frozenset()),
        patch.object(orchestrator_consolidation, "_refuse_post_approval_lane_content"),
        patch.object(orchestrator_consolidation, "_lane_tips", return_value={}),
        patch("specify_cli.lanes.consolidation.consolidate_lane_into_mission") as lane_merge,
        pytest.raises(CodedPreflightRefused),
    ):
        orchestrator_consolidation._execute_lane_merge(
            repo,
            repo / "kitty-specs" / OWN,
            OWN,
            "main",
            strategy="squash",
            push=False,
            delete_branch=None,
            remove_worktree=None,
        )

    lane_merge.assert_not_called()


def test_a_missing_target_refuses_with_the_check_message(repo: Path) -> None:
    """A target that does not resolve gets this check's refusal, not a bare probe error."""
    manifest = _manifest()
    manifest.target_branch = "no-such-target"

    with pytest.raises(RuntimeError, match="could not be checked for another Mission's status files.*no lane was merged"):
        _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, manifest, lane_tips={}, mission_tip=_mission_tip(repo))


def _lane_merge_patches(repo: Path, manifest: MagicMock, *, planning_only: bool, lane_tips: dict[str, str], canceled: frozenset[str]) -> list:
    retention = MagicMock(remove_worktree=False)
    gates = MagicMock(overall_pass=True, gates=[])
    return [
        patch("specify_cli.lanes.persistence.require_lanes_json", return_value=manifest),
        patch.object(orchestrator_consolidation, "_planning_read_dir", return_value=repo),
        patch.object(orchestrator_consolidation, "_refuse_unaccepted_mission"),
        patch.object(orchestrator_consolidation, "_refuse_persisted_retarget"),
        patch.object(orchestrator_consolidation, "_refuse_skip_worktree_landing"),
        patch.object(orchestrator_consolidation, "_refuse_protected_status_target"),
        patch.object(orchestrator_consolidation, "_refuse_protected_target_override"),
        patch.object(orchestrator_consolidation, "_refuse_hollow_or_self_reviewed_content"),
        patch("specify_cli.lanes.compute.is_planning_artifact_only", return_value=planning_only),
        patch.object(orchestrator_consolidation, "_resolve_lane_merge_retention", return_value=(retention, True)),
        patch("specify_cli.policy.config.load_policy_config", return_value=MagicMock()),
        patch("specify_cli.policy.merge_gates.evaluate_merge_gates", return_value=gates),
        patch("specify_cli.consolidation.done_bookkeeping.acceptably_canceled_wp_ids", return_value=canceled),
        patch.object(orchestrator_consolidation, "_refuse_post_approval_lane_content"),
        patch.object(orchestrator_consolidation, "_lane_tips", return_value=lane_tips),
        patch("specify_cli.lanes.compute.lane_created_branch", side_effect=lambda _m, lane_id: lane_id),
    ]


def _run_lane_merge(repo: Path) -> None:
    orchestrator_consolidation._execute_lane_merge(
        repo, repo / "kitty-specs" / OWN, OWN, "main", strategy="squash", push=False, delete_branch=None, remove_worktree=None
    )


def test_planning_only_mission_branch_changing_another_missions_status_is_refused(repo: Path) -> None:
    """MAJOR-1: a single_branch / planning-only landing is judged before it closes out."""
    rel = f"kitty-specs/{OTHER}/status.json"
    _on_mission_branch(repo, {"feature.py": "v1\n", rel: '{"mission_number": "263"}\n'})
    manifest = _manifest()
    manifest.lanes = []

    with ExitStack() as stack:
        for p in _lane_merge_patches(repo, manifest, planning_only=True, lane_tips={}, canceled=frozenset()):
            stack.enter_context(p)
        closeout = stack.enter_context(patch.object(orchestrator_consolidation, "_execute_planning_only_merge"))
        with pytest.raises(CodedPreflightRefused) as refused:
            _run_lane_merge(repo)

    assert refused.value.error_code == "OTHER_MISSION_STATUS_CHANGED"
    assert rel in str(refused.value)
    closeout.assert_not_called()


def test_a_fully_canceled_lane_is_not_judged(repo: Path) -> None:
    """MAJOR-2: a fully-canceled lane is never merged (#5814), so its stale rewrite does not refuse."""
    rel = f"kitty-specs/{OTHER}/status.json"
    _on_mission_branch(repo, {"feature.py": "v1\n"})
    _git(repo, "checkout", "-q", "-b", "lane-b", MISSION_BRANCH)
    canceled_tip = _commit(repo, {rel: '{"mission_number": "263"}\n'}, "canceled lane rewrites another Mission's status")
    _git(repo, "checkout", "-q", "main")
    canceled_lane = MagicMock(lane_id="lane-b", wp_ids=["WP02"])
    manifest = _manifest()
    manifest.lanes = [canceled_lane]

    class _Reached(Exception):
        pass

    with ExitStack() as stack:
        for p in _lane_merge_patches(repo, manifest, planning_only=False, lane_tips={"lane-b": canceled_tip}, canceled=frozenset({"WP02"})):
            stack.enter_context(p)
        stack.enter_context(patch("specify_cli.consolidation.entry_preflight.pre_mutation_safety_preflight", side_effect=_Reached))
        stack.enter_context(patch("mission_runtime.placement_seam"))
        with pytest.raises(_Reached):
            _run_lane_merge(repo)


def test_consolidated_lane_tips_drops_only_fully_canceled_lanes() -> None:
    manifest = MagicMock()
    manifest.lanes = [MagicMock(lane_id="lane-a", wp_ids=["WP01"]), MagicMock(lane_id="lane-b", wp_ids=["WP02"])]
    with patch("specify_cli.lanes.compute.lane_created_branch", side_effect=lambda _m, lane_id: lane_id):
        kept = orchestrator_consolidation._consolidated_lane_tips(manifest, {"lane-a": "a" * 40, "lane-b": "b" * 40}, frozenset({"WP02"}))

    assert kept == {"lane-a": "a" * 40}


def test_recovery_names_the_approved_work_package_of_a_multi_wp_lane(repo: Path) -> None:
    """A lane holding an approved and a canceled work package: the printed recovery targets the approved one.

    Moving the canceled WP02 back to ``in_progress`` would need ``--force`` and would rework the wrong package.
    """
    rel = f"kitty-specs/{OTHER}/status.events.jsonl"
    _git(repo, "checkout", "-q", "-b", "lane-a", MISSION_BRANCH)
    lane_tip = _commit(repo, {rel: "{}\n"}, "lane rewrites another Mission's log")
    _git(repo, "checkout", "-q", "main")
    manifest = _manifest()
    manifest.lanes = [MagicMock(lane_id="lane-a", wp_ids=["WP01", "WP02"])]
    snapshot = MagicMock(work_packages={"WP01": {"lane": "approved"}, "WP02": {"lane": "canceled"}})

    with patch("specify_cli.status.materialize_snapshot", return_value=snapshot), pytest.raises(CodedPreflightRefused) as refused:
        _refuse_other_mission_status_changes(repo, repo / "kitty-specs" / OWN, OWN, manifest, lane_tips={"lane-a": lane_tip}, mission_tip=_mission_tip(repo))

    text = str(refused.value)
    assert "move-task WP01 --to in_progress" in text
    assert "WP02" not in text
