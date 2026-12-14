"""Seam test for ``specify_cli.consolidation.done_bookkeeping`` (mission #2057, WP08).

Exercises the decomposed helpers of the CC22 ``_mark_wp_merged_done`` (PLANNED
fallback, force-done, approved replay, dedup) and the CC16
``_assert_merged_wps_done_on_target`` split (in-branch path resolution + event
parsing). The re-export-identity and one-way-import guards (FR-003, FR-005,
FR-006, INV-2) live in the consolidated
``tests/merge/test_merge_compat_surface.py`` (WP04,
dev-assist-retire-path-hardening-01KXAVR0 / #2565) — this file keeps only the
functional coverage.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
import typer

from specify_cli.consolidation import done_bookkeeping as db
from tests._meta_write_support import ACCEPTED_META_FIELDS
from specify_cli.consolidation import phase_claim
from specify_cli.status import (
    CurrentWpState,
    EventStream,
    InnerStateChanged,
    Lane,
    ReviewOverride,
    WPInnerStateDelta,
)

if TYPE_CHECKING:
    from tests._factories.coord_mission import CoordMission
    from tests.terminus.conftest import CoordMission as TerminusMission

pytestmark = pytest.mark.fast


# --- _resolve_merge_actor ---------------------------------------------------


def test_resolve_merge_actor_prefers_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPEC_KITTY_AGENT", "claude")
    assert db._resolve_merge_actor(Path("/r")) == "claude"


def test_resolve_merge_actor_falls_back_to_git_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SPEC_KITTY_AGENT", raising=False)
    with patch.object(db, "run_command", return_value=(0, "Jane Dev", "")):
        assert db._resolve_merge_actor(Path("/r")) == "Jane Dev"


def test_resolve_merge_actor_unknown_when_all_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("SPEC_KITTY_AGENT", "GIT_AUTHOR_NAME", "USER", "USERNAME"):
        monkeypatch.delenv(var, raising=False)
    with patch.object(db, "run_command", return_value=(1, "", "")):
        assert db._resolve_merge_actor(Path("/r")) == "<unknown>"


# --- _resolve_lane_with_planned_fallback (split branch) ---------------------


def test_planned_fallback_returns_coord_lane_when_not_planned() -> None:
    lane, force = db._resolve_lane_with_planned_fallback(coord_lane=Lane.APPROVED, primary_feature_dir=Path("/r"), wp_id="WP01")
    assert lane == Lane.APPROVED
    assert force is False


def test_planned_fallback_reads_primary_and_forces_done() -> None:
    with patch("specify_cli.status.get_wp_lane", return_value="approved"):
        lane, force = db._resolve_lane_with_planned_fallback(coord_lane=Lane.PLANNED, primary_feature_dir=Path("/r"), wp_id="WP01")
    assert lane == Lane.APPROVED
    assert force is True


def test_planned_fallback_unparseable_primary_keeps_planned() -> None:
    with patch("specify_cli.status.get_wp_lane", return_value="uninitialized"):
        lane, force = db._resolve_lane_with_planned_fallback(coord_lane=Lane.PLANNED, primary_feature_dir=Path("/r"), wp_id="WP01")
    assert lane == Lane.PLANNED
    assert force is False


# --- _target_lane_per_wp (canonical-reducer split helper, #1772/#5354) ------


def _full_event(
    wp_id: str,
    *,
    from_lane: str,
    to_lane: str,
    at: str,
    event_id: str,
    actor: str = "merge",
) -> str:
    import json

    return json.dumps(
        {
            "actor": actor,
            "at": at,
            "event_id": event_id,
            "evidence": None,
            "execution_mode": "worktree",
            "feature_slug": "m",
            "force": False,
            "from_lane": from_lane,
            "reason": None,
            "review_ref": f"review-{wp_id}" if to_lane == "approved" else None,
            "to_lane": to_lane,
            "wp_id": wp_id,
        }
    )


def test_target_lane_per_wp_keeps_latest(tmp_path: Path) -> None:
    """A WP folded ``approved -> done`` resolves to ``done``; an unrelated WP keeps its lane."""
    text = "\n".join(
        [
            _full_event("WP01", from_lane="in_review", to_lane="approved", at="2026-10-10T10:00:01+00:00", event_id="01HXYZ0000000000000000WP1A"),
            _full_event("WP01", from_lane="approved", to_lane="done", at="2026-10-10T10:00:02+00:00", event_id="01HXYZ0000000000000000WP1D"),
            _full_event("WP02", from_lane="in_progress", to_lane="claimed", at="2026-10-10T10:00:03+00:00", event_id="01HXYZ0000000000000000WP2C"),
            "",
        ]
    )
    result = db._target_lane_per_wp(text, tmp_path, ["WP01", "WP02"])
    assert result == {"WP01": "done", "WP02": "claimed"}


def test_target_lane_per_wp_causal_order_not_wall_clock(tmp_path: Path) -> None:
    """#1772: a causally-``done`` WP resolves to ``done`` even when its ``done`` event
    carries an EARLIER wall-clock ``at`` than its ``approved`` event.

    The approval and the merge-done are emitted moments apart, so the ``done``
    event can legitimately carry an earlier ``at`` than the ``approved`` event.
    A wall-clock ``(at, event_id)`` fold reorders them to ``[done, approved]``
    and spuriously resolves ``approved``; the canonical (Lamport, causal)
    reducer honours ``approved -> done`` and resolves ``done``.
    """
    text = "\n".join(
        [
            _full_event("WP01", from_lane="in_review", to_lane="approved", at="2026-10-10T10:00:05+00:00", event_id="01HXYZAPPR0000000000000001"),
            _full_event("WP01", from_lane="approved", to_lane="done", at="2026-10-10T10:00:01+00:00", event_id="01HXYZDONE0000000000000001"),
        ]
    )
    assert db._target_lane_per_wp(text, tmp_path, ["WP01"]) == {"WP01": "done"}


def test_target_lane_per_wp_migration_seed_does_not_unadvance_done(tmp_path: Path) -> None:
    """#5354: a terminal ``done`` wins over a later-written older-``at`` migration seed.

    A migrated/completed mission's target log can carry a newer terminal
    ``done`` event PHYSICALLY BEFORE an older-timestamp ``migration:*`` backfill
    seed. The canonical reducer never lets the stale seed un-advance a WP that
    IS done, so the post-merge check does not spuriously fail it.
    """
    text = "\n".join(
        [
            _full_event("WP01", from_lane="approved", to_lane="done", at="2026-09-29T04:02:00+00:00", event_id="01HZZZDONE0000000000000001", actor="merge"),
            _full_event(
                "WP01",
                from_lane="planned",
                to_lane="claimed",
                at="2026-09-24T02:47:00+00:00",
                event_id="01HAAASEED0000000000000001",
                actor="migration:backfill_runtime_state",
            ),
        ]
    )
    assert db._target_lane_per_wp(text, tmp_path, ["WP01"]) == {"WP01": "done"}


# --- _assert_merged_wps_done_on_target (split) ------------------------------


def test_assert_done_on_target_noop_without_mission_id(tmp_path: Path) -> None:
    # mission_id None -> early return, no git invoked.
    db._assert_merged_wps_done_on_target(tmp_path, "m", "main", ["WP01"], feature_dir=tmp_path, mission_id=None)


def test_assert_done_on_target_raises_when_git_show_fails(tmp_path: Path) -> None:
    with (
        patch.object(db, "run_command", return_value=(1, "", "no such path")),
        pytest.raises(typer.Exit) as exc,
    ):
        db._assert_merged_wps_done_on_target(tmp_path, "m", "main", ["WP01"], feature_dir=tmp_path / "kitty-specs" / "m", mission_id="01ID")
    assert exc.value.exit_code == 1


def test_assert_done_on_target_raises_when_wp_not_done(tmp_path: Path) -> None:
    events = _full_event("WP01", from_lane="in_review", to_lane="approved", at="2026-10-10T10:00:01+00:00", event_id="01HXYZ0000000000000000WP1A")
    with (
        patch.object(db, "run_command", return_value=(0, events, "")),
        pytest.raises(typer.Exit) as exc,
    ):
        db._assert_merged_wps_done_on_target(tmp_path, "m", "main", ["WP01"], feature_dir=tmp_path / "kitty-specs" / "m", mission_id="01ID")
    assert exc.value.exit_code == 1


def test_assert_done_on_target_passes_when_all_done(tmp_path: Path) -> None:
    events = "\n".join(
        [
            _full_event("WP01", from_lane="in_review", to_lane="approved", at="2026-10-10T10:00:01+00:00", event_id="01HXYZ0000000000000000WP1A"),
            _full_event("WP01", from_lane="approved", to_lane="done", at="2026-10-10T10:00:02+00:00", event_id="01HXYZ0000000000000000WP1D"),
        ]
    )
    with patch.object(db, "run_command", return_value=(0, events, "")):
        db._assert_merged_wps_done_on_target(tmp_path, "m", "main", ["WP01"], feature_dir=tmp_path / "kitty-specs" / "m", mission_id="01ID")


def test_assert_done_on_target_fail_closes_on_malformed_target_log(tmp_path: Path) -> None:
    """A malformed target-branch status log fail-closes (exit 1 + "could not parse"),
    never a silent skip.

    Routing the done-check through the canonical parser (``read_events_from_text``)
    makes an unparseable target log raise ``StoreError``; the check then refuses,
    matching the sibling ``_assert_merged_wps_reached_done`` fail-closed handling.
    A corrupt target log must never read as a clean merge (#6107 landing: the old
    wall-clock fold silently skipped the bad line).
    """
    malformed = '{"actor": "merge", this-is-not-valid-json'
    with (
        patch.object(db, "run_command", return_value=(0, malformed, "")),
        patch.object(db.console, "print") as mock_print,
        pytest.raises(typer.Exit) as exc,
    ):
        db._assert_merged_wps_done_on_target(tmp_path, "m", "main", ["WP01"], feature_dir=tmp_path / "kitty-specs" / "m", mission_id="01ID")
    assert exc.value.exit_code == 1
    assert any("could not parse" in str(call.args[0]) for call in mock_print.call_args_list)


# --- _reconcile_completed_wps_for_resume ------------------------------------


def test_reconcile_drops_stale_completions(tmp_path: Path) -> None:
    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(mission_id="01ID", mission_slug="m", target_branch="main", wp_order=["WP01", "WP02"])
    state.completed_wps = ["WP01", "WP02"]
    saved: list[ConsolidationState] = []
    # WP01 has on-disk done evidence, WP02 does not.
    with (
        patch.object(db, "_has_transition_to", side_effect=lambda *a, **k: a[2] == "WP01"),
        patch.object(db, "save_state", side_effect=lambda s, _r: saved.append(s)),
    ):
        confirmed = db._reconcile_completed_wps_for_resume(feature_dir=tmp_path, mission_slug="m", merge_state=state, repo_root=tmp_path)
    assert confirmed == {"WP01"}
    assert state.completed_wps == ["WP01"]
    assert saved == [state]


def test_reconcile_empty_when_no_completions(tmp_path: Path) -> None:
    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(mission_id="01ID", mission_slug="m", target_branch="main", wp_order=["WP01"])
    assert db._reconcile_completed_wps_for_resume(feature_dir=tmp_path, mission_slug="m", merge_state=state, repo_root=tmp_path) == set()


# --- _durable_done_wps_on_coordination_ref (#2711 FR-007) -------------------


def test_durable_done_empty_when_placement_unresolvable(tmp_path: Path) -> None:
    # An unresolvable placement (non-coord / legacy) yields no durable-done set,
    # so the caller falls back to the transactional on-disk check.
    with patch("specify_cli.status.resolve_committed_status_read", side_effect=RuntimeError("no mission")):
        assert db._durable_done_wps_on_coordination_ref(repo_root=tmp_path, mission_slug="m", candidate_wps=["WP01"]) == set()


def test_durable_done_reduces_committed_coordination_ref(tmp_path: Path) -> None:
    from types import SimpleNamespace

    lanes = {"WP01": Lane.DONE, "WP02": Lane.APPROVED}
    # The ref read is mocked, so the declared ref-missing arm is pinned "present";
    # otherwise the non-git tmp_path takes that arm before the read (FR-004).
    with (
        patch("specify_cli.status.resolve_committed_status_read", return_value=SimpleNamespace(ref="refs/heads/kitty/mission-m")),
        patch("specify_cli.status.read_status_events", return_value=[object()]),
        patch(
            "specify_cli.coordination.status_service.wp_lane_actor_from_events",
            side_effect=lambda _events, wp_id: CurrentWpState(lanes[wp_id], None, None),
        ),
    ):
        assert db._durable_done_wps_on_coordination_ref(repo_root=tmp_path, mission_slug="m", candidate_wps=["WP01", "WP02"]) == {"WP01"}


def test_durable_done_empty_when_committed_log_empty(tmp_path: Path) -> None:
    from types import SimpleNamespace

    with (
        patch("specify_cli.status.resolve_committed_status_read", return_value=SimpleNamespace(ref="refs/heads/kitty/mission-m")),
        patch("specify_cli.status.read_status_events", return_value=[]),
    ):
        assert db._durable_done_wps_on_coordination_ref(repo_root=tmp_path, mission_slug="m", candidate_wps=["WP01"]) == set()


def test_reconcile_confirms_via_durable_log_when_on_disk_absent(tmp_path: Path) -> None:
    # FR-007: the committed coordination ref is authoritative — a WP confirmed
    # there survives even when the transactional on-disk check would drop it.
    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(mission_id="01ID", mission_slug="m", target_branch="main", wp_order=["WP01", "WP02"])
    state.completed_wps = ["WP01", "WP02"]
    saved: list[ConsolidationState] = []
    with (
        patch.object(db, "_durable_coordination_lanes", return_value={"WP01": Lane.DONE, "WP02": ""}),
        patch.object(db, "_has_transition_to", return_value=False),
        patch.object(db, "save_state", side_effect=lambda s, _r: saved.append(s)),
    ):
        confirmed = db._reconcile_completed_wps_for_resume(feature_dir=tmp_path, mission_slug="m", merge_state=state, repo_root=tmp_path)
    assert confirmed == {"WP01"}
    assert state.completed_wps == ["WP01"]
    assert saved == [state]


def test_reconcile_drops_wp_reopened_after_done_even_with_done_in_history(tmp_path: Path) -> None:
    # #5046 landing (FR-011 recovery): a WP recorded ``done`` by a consolidation
    # whose gate then FAILed, and reopened for rework, is no longer done on the
    # durable ref — its historical ``done`` event must NOT confirm it, or the
    # re-merge skips its done record and post-merge validation fails forever.
    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(mission_id="01ID", mission_slug="m", target_branch="main", wp_order=["WP01"])
    state.completed_wps = ["WP01"]
    with (
        patch.object(db, "_durable_coordination_lanes", return_value={"WP01": Lane.APPROVED}),
        patch.object(db, "_has_transition_to", return_value=True),
        patch.object(db, "save_state"),
    ):
        confirmed = db._reconcile_completed_wps_for_resume(feature_dir=tmp_path, mission_slug="m", merge_state=state, repo_root=tmp_path)
    assert confirmed == set()
    assert state.completed_wps == []


def test_reconcile_falls_back_to_on_disk_check_when_durable_ref_unreadable(tmp_path: Path) -> None:
    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(mission_id="01ID", mission_slug="m", target_branch="main", wp_order=["WP01", "WP02"])
    state.completed_wps = ["WP01", "WP02"]
    with (
        patch.object(db, "_durable_coordination_lanes", return_value=None),
        patch.object(db, "_has_transition_to", side_effect=lambda _f, _m, wp, _l, _r: wp == "WP02"),
        patch.object(db, "save_state"),
    ):
        confirmed = db._reconcile_completed_wps_for_resume(feature_dir=tmp_path, mission_slug="m", merge_state=state, repo_root=tmp_path)
    assert confirmed == {"WP02"}


# --- _resolve_wp_path -------------------------------------------------------


def test_resolve_wp_path_finds_first_match(tmp_path: Path) -> None:
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "WP01-foo.md").write_text("x", encoding="utf-8")
    assert db._resolve_wp_path(tmp_path, "WP01") == tasks / "WP01-foo.md"


def test_resolve_wp_path_returns_none_when_absent(tmp_path: Path) -> None:
    (tmp_path / "tasks").mkdir()
    assert db._resolve_wp_path(tmp_path, "WP99") is None


# --- _resolve_snapshot_done_evidence ---------------------------------------


def _review_stream(actor: str = "reviewer-renata") -> EventStream:
    review = ReviewOverride(
        at="2026-07-21T00:00:00+00:00",
        actor=actor,
        wp_id="WP01",
        reason="approved",
    )
    annotation = InnerStateChanged(
        event_id="01H11111111111111111111111",
        wp_id="WP01",
        at=review.at,
        actor=actor,
        delta=WPInnerStateDelta(review=review),
    )
    return EventStream(annotations=[annotation])


def test_resolve_snapshot_done_evidence_approved() -> None:
    evidence = db._resolve_snapshot_done_evidence(_review_stream(), "WP01")
    assert evidence is not None
    assert evidence.review.reviewer == "reviewer-renata"


def test_resolve_snapshot_done_evidence_none_when_review_absent_or_actor_empty() -> None:
    assert db._resolve_snapshot_done_evidence(EventStream(), "WP01") is None
    assert db._resolve_snapshot_done_evidence(_review_stream(actor=""), "WP01") is None


# --- _resolve_lane_with_planned_fallback: status-not-found branch -----------


def test_planned_fallback_status_not_found_keeps_planned() -> None:
    from specify_cli.status import CanonicalStatusNotFoundError

    with patch(
        "specify_cli.status.get_wp_lane",
        side_effect=CanonicalStatusNotFoundError("no log"),
    ):
        lane, force = db._resolve_lane_with_planned_fallback(coord_lane=Lane.PLANNED, primary_feature_dir=Path("/r"), wp_id="WP01")
    # "uninitialized" sentinel is unparseable -> keeps coord PLANNED, no force.
    assert lane == Lane.PLANNED
    assert force is False


# --- _emit_approved_replay_if_needed ----------------------------------------


def _evidence() -> object:
    from specify_cli.status import DoneEvidence, ReviewApproval

    return DoneEvidence(review=ReviewApproval(reviewer="r", verdict="approved", reference="x"))


def test_approved_replay_skipped_when_not_pre_approved() -> None:
    # An in_review lane is neither pre-approved nor a planned->approved replay.
    result = db._emit_approved_replay_if_needed(
        feature_dir=Path("/r"),
        mission_slug="m",
        wp_id="WP01",
        target_branch="main",
        repo_root=Path("/r"),
        lane=Lane.IN_REVIEW,
        coord_lane=Lane.IN_REVIEW,
        force_done=False,
        evidence=_evidence(),
    )
    assert result == (Lane.IN_REVIEW, False)


def test_approved_replay_dedup_skips_emit() -> None:
    with patch.object(db, "_has_transition_to", return_value=True):
        result = db._emit_approved_replay_if_needed(
            feature_dir=Path("/r"),
            mission_slug="m",
            wp_id="WP01",
            target_branch="main",
            repo_root=Path("/r"),
            lane=Lane.FOR_REVIEW,
            coord_lane=Lane.FOR_REVIEW,
            force_done=False,
            evidence=_evidence(),
        )
    assert result == (Lane.APPROVED, False)


def test_approved_replay_emits_transition() -> None:
    with (
        patch.object(db, "_has_transition_to", return_value=False),
        patch("specify_cli.coordination.status_transition.emit_status_transition_transactional") as emit_mock,
    ):
        result = db._emit_approved_replay_if_needed(
            feature_dir=Path("/r"),
            mission_slug="m",
            wp_id="WP01",
            target_branch="main",
            repo_root=Path("/r"),
            lane=Lane.FOR_REVIEW,
            coord_lane=Lane.FOR_REVIEW,
            force_done=False,
            evidence=_evidence(),
        )
    emit_mock.assert_called_once()
    assert result == (Lane.APPROVED, False)


def test_approved_replay_returns_none_on_transition_error() -> None:
    from specify_cli.status import TransitionError

    with (
        patch.object(db, "_has_transition_to", return_value=False),
        patch(
            "specify_cli.coordination.status_transition.emit_status_transition_transactional",
            side_effect=TransitionError("rejected"),
        ),
    ):
        result = db._emit_approved_replay_if_needed(
            feature_dir=Path("/r"),
            mission_slug="m",
            wp_id="WP01",
            target_branch="main",
            repo_root=Path("/r"),
            lane=Lane.FOR_REVIEW,
            coord_lane=Lane.FOR_REVIEW,
            force_done=False,
            evidence=_evidence(),
        )
    assert result is None


# --- _mark_wp_merged_done: early-exit branches ------------------------------
#
# The WP-file lookup goes through ``placement_seam(...).read_dir(
# MissionArtifactKind.WORK_PACKAGE_TASK)``, so these tests patch that seam entry
# point. Each early exit is pinned by its observable effect: the done transition
# is never emitted, and the operator sees the exit's own warning (or none).

_EMIT_TRANSACTIONAL = "specify_cli.coordination.status_transition.emit_status_transition_transactional"
_READ_STREAM_TRANSACTIONAL = "specify_cli.coordination.status_transition.read_event_stream_transactional"
_READ_STATE_TRANSACTIONAL = "specify_cli.coordination.status_transition.read_current_wp_state_transactional"


def _primary_seam(tmp_path: Path) -> MagicMock:
    return MagicMock(read_dir=MagicMock(return_value=tmp_path))


def test_mark_wp_merged_done_warns_when_wp_file_missing(tmp_path: Path) -> None:
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=None),
        patch(_READ_STREAM_TRANSACTIONAL) as read_stream_mock,
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
        db.console.capture() as captured,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    assert "Could not locate WP file for WP01" in captured.get()
    read_stream_mock.assert_not_called()
    emit_mock.assert_not_called()


def test_mark_wp_merged_done_noop_when_already_done(tmp_path: Path) -> None:
    """Retry idempotence: a WP already ``done`` is skipped silently.

    Without the dedup the flow still emits nothing here (no approval evidence),
    so the silence is the oracle: a fall-through prints a spurious warning.
    """
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=EventStream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.DONE, "merge", None)),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
        db.console.capture() as captured,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    assert "Warning" not in captured.get()
    emit_mock.assert_not_called()


def test_mark_wp_merged_done_re_records_done_for_a_wp_reopened_after_done(tmp_path: Path) -> None:
    """#5046 landing (FR-011 recovery; Refs #4967 (partial)): the dedup keys on the
    CURRENT lane. A WP whose history carries an earlier ``done`` (a FAILed run's
    bookkeeping) but which was reopened and is ``approved`` again is re-recorded."""
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=_review_stream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.APPROVED, "merge", None)),
        patch.object(db, "_has_transition_to", return_value=True),  # a done exists in history
        patch.object(db, "_resolve_lane_with_planned_fallback", return_value=(Lane.APPROVED, False)),
        patch.object(db, "_emit_approved_replay_if_needed", return_value=(Lane.APPROVED, False)),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    emit_mock.assert_called_once()
    assert emit_mock.call_args.args[0].to_lane == Lane.DONE


def test_mark_wp_merged_done_warns_on_final_transition_error(tmp_path: Path) -> None:
    """A rejected final done emit is reported as a warning and leaves the WP approved.

    Drives the real mission dir and event log; only the git-transactional write
    (the boundary) is replaced, so it can reject the done move.
    """
    import json

    from specify_cli.status import StatusEvent, TransitionError, get_wp_lane
    from tests._support.status_seed import seed_status_event

    mission_slug = "080-test-feature"
    feature_dir = tmp_path / "kitty-specs" / mission_slug
    (feature_dir / "tasks").mkdir(parents=True)
    (feature_dir / "meta.json").write_text(
        json.dumps({"mission_id": "01TEST00000000000000000000", "mission_slug": mission_slug}),
        encoding="utf-8",
    )
    (feature_dir / "tasks" / "WP01-test.md").write_text(
        '---\nwork_package_id: "WP01"\ntitle: "Test WP"\ndependencies: []\n---\n# WP01\n',
        encoding="utf-8",
    )
    seed_status_event(
        feature_dir,
        StatusEvent(
            event_id="01TESTWP01APPROVED00000000",
            mission_slug=mission_slug,
            wp_id="WP01",
            from_lane=Lane.FOR_REVIEW,
            to_lane=Lane.APPROVED,
            at="2026-04-09T12:00:00+00:00",
            actor="reviewer",
            force=True,
            execution_mode="direct_repo",
        ),
    )

    with (
        patch(_EMIT_TRANSACTIONAL, side_effect=TransitionError("rejected done jump")) as emit_mock,
        db.console.capture() as captured,
    ):
        db._mark_wp_merged_done(tmp_path, mission_slug, "WP01", "main")

    assert emit_mock.call_args.args[0].to_lane == "done"
    assert "Failed to mark WP01 done after merge: rejected done jump" in captured.get()
    assert get_wp_lane(feature_dir, "WP01") == Lane.APPROVED.value


def test_mark_wp_merged_done_warns_when_lane_not_approved(tmp_path: Path) -> None:
    """A non-approved post-replay lane skips the done move with a warning."""
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=_review_stream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.IN_REVIEW, "merge", None)),
        patch.object(db, "_has_transition_to", return_value=False),
        patch.object(db, "_resolve_lane_with_planned_fallback", return_value=(Lane.IN_REVIEW, False)),
        patch.object(db, "_emit_approved_replay_if_needed", return_value=(Lane.IN_REVIEW, False)),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
        db.console.capture() as captured,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    assert "WP01 is in lane 'in_review', not approved" in captured.get()
    emit_mock.assert_not_called()


def test_mark_wp_merged_done_aborts_when_replay_returns_none(tmp_path: Path) -> None:
    """A failed approved-replay (None) aborts the done emission.

    The resolved lane is APPROVED, so the not-approved guard downstream cannot
    stop the emit: only the abort-on-None does.
    """
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=_review_stream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.FOR_REVIEW, "merge", None)),
        patch.object(db, "_has_transition_to", return_value=False),
        patch.object(db, "_resolve_lane_with_planned_fallback", return_value=(Lane.APPROVED, False)),
        patch.object(db, "_emit_approved_replay_if_needed", return_value=None),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    emit_mock.assert_not_called()


def test_mark_wp_merged_done_direct_repo_for_single_branch(tmp_path: Path) -> None:
    """#7354: a single_branch Mission's done record states what actually happened.

    Nothing was lane-integrated on a direct_repo ``single_branch`` Mission (the
    WPs ran on the write checkout), so the done event must carry
    ``execution_mode="direct_repo"`` and a ``merge_phase`` that does not claim a
    two-stage lane integration — the previous ``merge_phase: lane_integrated``
    + ``execution_mode: worktree`` pair was a false audit record.
    """
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=_review_stream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.APPROVED, "merge", None)),
        patch.object(db, "_resolve_lane_with_planned_fallback", return_value=(Lane.APPROVED, False)),
        patch.object(db, "_emit_approved_replay_if_needed", return_value=(Lane.APPROVED, False)),
        patch.object(db, "stored_mission_meta", return_value={"topology": "single_branch"}),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    emit_mock.assert_called_once()
    request = emit_mock.call_args.args[0]
    assert request.execution_mode == "direct_repo"
    assert request.policy_metadata["merge_phase"] == "direct_repo"
    assert request.reason is not None and "Merged" not in request.reason
    assert "no lane consolidation" in request.reason


def test_mark_wp_merged_done_lane_integrated_for_lane_topologies(tmp_path: Path) -> None:
    """#7354 control: lane topologies keep the honest ``lane_integrated`` record."""
    wp_file = tmp_path / "WP01.md"
    with (
        patch.object(db, "placement_seam", return_value=_primary_seam(tmp_path)),
        patch.object(db, "_resolve_wp_path", return_value=wp_file),
        patch(_READ_STREAM_TRANSACTIONAL, return_value=_review_stream()),
        patch(_READ_STATE_TRANSACTIONAL, return_value=CurrentWpState(Lane.APPROVED, "merge", None)),
        patch.object(db, "_resolve_lane_with_planned_fallback", return_value=(Lane.APPROVED, False)),
        patch.object(db, "_emit_approved_replay_if_needed", return_value=(Lane.APPROVED, False)),
        patch.object(db, "stored_mission_meta", return_value={"topology": "lanes_with_coord"}),
        patch(_EMIT_TRANSACTIONAL) as emit_mock,
    ):
        db._mark_wp_merged_done(tmp_path, "m", "WP01", "main")
    emit_mock.assert_called_once()
    request = emit_mock.call_args.args[0]
    assert request.execution_mode == "worktree"
    assert request.policy_metadata["merge_phase"] == "lane_integrated"


# --- _assert_merged_wps_reached_done ----------------------------------------

_DOOR = "specify_cli.status"  # #7276: callers import the read door from the package


def _door_patches(tmp_path: Path, *, text: str | None = "log", not_done: list[str] | Exception | None = None) -> tuple[Any, ...]:
    """Pin the read door to a path surface; ``not_done`` is the helper's result or an exception."""
    from types import SimpleNamespace

    surface = SimpleNamespace(path=tmp_path / "kitty-specs" / "m", ref=None, mission_dir_name="m")
    if isinstance(not_done, Exception):
        helper = patch.object(db, "_not_done_wps", side_effect=not_done)
    else:
        helper = patch.object(db, "_not_done_wps", return_value=not_done or [])
    return (
        patch(f"{_DOOR}.resolve_status_read", return_value=surface),
        patch(f"{_DOOR}.read_status_text", return_value=text),
        helper,
    )


def test_assert_reached_done_passes_when_all_done(tmp_path: Path) -> None:
    door, text, helper = _door_patches(tmp_path)
    with door, text, helper:
        db._assert_merged_wps_reached_done(tmp_path, "m", ["WP01"])


@pytest.mark.parametrize("lane", ["approved", "uninitialized"])
def test_assert_reached_done_raises_when_wp_not_done(tmp_path: Path, lane: str) -> None:
    door, text, helper = _door_patches(tmp_path, not_done=[f"WP01={lane}"])
    with door, text, helper, pytest.raises(typer.Exit) as exc:
        db._assert_merged_wps_reached_done(tmp_path, "m", ["WP01"])
    assert exc.value.exit_code == 1


def test_assert_reached_done_raises_on_missing_event_log(tmp_path: Path) -> None:
    door, text, helper = _door_patches(tmp_path, text=None)
    with door, text, helper, db.console.capture() as captured, pytest.raises(typer.Exit) as exc:
        db._assert_merged_wps_reached_done(tmp_path, "m", ["WP01"])
    assert exc.value.exit_code == 1
    assert "no canonical event log" in captured.get()


def test_assert_reached_done_raises_on_store_error(tmp_path: Path) -> None:
    from specify_cli.status import StoreError

    door, text, helper = _door_patches(tmp_path, not_done=StoreError("corrupt"))
    with door, text, helper, pytest.raises(typer.Exit) as exc:
        db._assert_merged_wps_reached_done(tmp_path, "m", ["WP01"])
    assert exc.value.exit_code == 1


# --- _resolve_in_branch_status_events_path ----------------------------------


def test_resolve_in_branch_path_under_repo(tmp_path: Path) -> None:
    feature_dir = tmp_path / "kitty-specs" / "m"
    rel = db._resolve_in_branch_status_events_path(repo_root=tmp_path, feature_dir=feature_dir, mission_slug="m")
    assert rel == Path("kitty-specs") / "m" / "status.events.jsonl"


def test_resolve_in_branch_path_outside_repo_falls_back(tmp_path: Path) -> None:
    # feature_dir not under repo_root -> ValueError branch -> canonical fallback.
    rel = db._resolve_in_branch_status_events_path(repo_root=tmp_path, feature_dir=Path("/somewhere/else/m"), mission_slug="m")
    assert rel == Path("kitty-specs") / "m" / "status.events.jsonl"


def test_resolve_in_branch_path_under_worktrees_falls_back(tmp_path: Path) -> None:
    feature_dir = tmp_path / ".worktrees" / "m-coord" / "kitty-specs" / "m"
    rel = db._resolve_in_branch_status_events_path(repo_root=tmp_path, feature_dir=feature_dir, mission_slug="m")
    assert rel == Path("kitty-specs") / "m" / "status.events.jsonl"


# --- _record_merged_wps_done_for_merge --------------------------------------


def test_record_merged_wps_skips_completed_and_marks_rest(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from specify_cli.consolidation.state import ConsolidationState

    state = ConsolidationState(
        mission_id="01ID",
        mission_slug="m",
        target_branch="main",
        wp_order=["WP01", "WP02"],
    )
    lanes_manifest = SimpleNamespace(lanes=[SimpleNamespace(wp_ids=["WP01", "WP02"])])
    marked: list[str] = []
    with (
        patch.object(db, "_reconcile_completed_wps_for_resume", return_value={"WP01"}),
        patch.object(db, "save_state"),
        patch.object(db, "_mark_wp_merged_done", side_effect=lambda *a: marked.append(a[2])),
        patch.object(db, "_assert_merged_wps_reached_done") as assert_mock,
    ):
        db._record_merged_wps_done_for_merge(
            main_repo=tmp_path,
            feature_dir=tmp_path,
            mission_slug="m",
            lanes_manifest=lanes_manifest,
            target_branch="main",
            merge_state=state,
            all_wp_ids=["WP01", "WP02"],
        )
    # WP01 was already completed -> skipped; WP02 marked done.
    assert marked == ["WP02"]
    assert_mock.assert_called_once()


# --- R22: a pre-fix EMPTY coordination Mission records ``done`` on the coordination surface ---


def _git_text(repo: Path, *args: str) -> str:
    import subprocess

    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _build_approved_prefix_coord_mission(tmp_path: Path) -> tuple[CoordMission, TerminusMission]:
    """A pre-fix EMPTY coordination Mission made merge-ready with one approved WP.

    ``make_prefix_coord_mission`` (production create path, rewritten into the
    pre-fix shape): the creation status events are committed in the repository
    root checkout's log, the coordination branch was cut before the Mission dir
    existed, and the coordination worktree is EMPTY. On top of that this adds
    ``lanes.json``, one WP file, the approve chain and one lane branch carrying
    real code, all on the root checkout / lane branch -- never on the
    coordination branch, so the surface stays EMPTY.
    """
    import json

    from mission_runtime import MissionTopology
    from tests._factories.coord_mission import make_prefix_coord_mission
    from tests.terminus.conftest import (
        CoordMission as TerminusMission,
    )
    from tests.terminus.conftest import (
        _approve_events,
        _commit_planning_artifacts,
        _cut_lane_branch,
        _git,
        _write_manifest,
        _write_wp_file,
    )

    coord = make_prefix_coord_mission(tmp_path, MissionTopology.COORD, worktree="empty")
    meta = json.loads((coord.root_mission_dir / "meta.json").read_text(encoding="utf-8"))
    mission = TerminusMission(
        repo=coord.repo_root,
        home=tmp_path / "home",
        feature_dir=coord.root_mission_dir,
        slug=coord.mission_dir_name,
        mission_id=meta["mission_id"],
        mid8=coord.mid8,
        coord_branch=coord.coordination_branch,
        target_branch=coord.target_branch,
    )
    mission.home.mkdir(exist_ok=True)
    (mission.feature_dir / "tasks").mkdir(exist_ok=True)
    _write_manifest(mission, ("WP01",))
    _write_wp_file(mission, "WP01")
    meta_path = mission.feature_dir / "meta.json"
    meta_path.write_text(
        json.dumps({**json.loads(meta_path.read_text(encoding="utf-8")), **ACCEPTED_META_FIELDS}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    with (mission.feature_dir / "status.events.jsonl").open("a", encoding="utf-8") as log:
        for event in _approve_events(mission, "WP01"):
            log.write(json.dumps(event, sort_keys=True) + "\n")
    _commit_planning_artifacts(mission, f"chore({mission.slug}): approve WP01")

    def _plant_code(repo: Path) -> None:
        code = repo / "src" / "pkg" / "wp01.py"
        code.parent.mkdir(parents=True, exist_ok=True)
        code.write_text("def wp01() -> int:\n    return 0\n", encoding="utf-8")
        _git(repo, "add", str(code))
        _git(repo, "commit", "-qm", f"feat({mission.slug}): WP01 approved code")

    mission.lane_branches["WP01"] = _cut_lane_branch(mission, "lane-a", [_plant_code])
    from tests.consolidation.approval_stamps import restamp_log_at_lane_tips

    restamp_log_at_lane_tips(mission.repo, mission.feature_dir)
    return coord, mission


@pytest.mark.slow  # a real in-process lane consolidation on a real pre-fix coordination Mission
@pytest.mark.integration
@pytest.mark.git_repo
def test_pre_fix_empty_coord_mission_records_done_on_coordination_surface(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R22 / US2.9: ``done`` for a pre-fix EMPTY coordination Mission lands on the coordination log.

    Before the fix the executor derived ``run.feature_dir`` from the READ
    resolver, which answers PRIMARY for an EMPTY surface, so the done
    bookkeeping landed in the repository root checkout's log and the
    coordination branch never received the Mission dir. After the fix the
    unlocked pre-phase seeds the surface once (before the merge lock and both
    pre-mutation captures) and the done events land in the coordination log.
    """
    from specify_cli.consolidation import executor as ex
    from specify_cli.consolidation.config import MergeStrategy
    from specify_cli.consolidation.state import ConsolidationState
    from specify_cli.coordination.coord_seed import COORD_SEED_TRAILER

    coord, mission = _build_approved_prefix_coord_mission(tmp_path)
    slug = coord.mission_dir_name
    relpath = f"kitty-specs/{slug}/status.events.jsonl"
    monkeypatch.chdir(coord.repo_root)
    monkeypatch.setenv("HOME", str(mission.home))

    captured: list[str | None] = []
    real_resolve = phase_claim._resolve_pre_mutation_coord_sha

    def _recording_resolve(state: ConsolidationState, run: ex._MergeRunState) -> str | None:
        sha = real_resolve(state, run)
        captured.append(sha)
        return sha

    monkeypatch.setattr(phase_claim, "_resolve_pre_mutation_coord_sha", _recording_resolve)

    ex._run_lane_based_consolidation(
        repo_root=coord.repo_root,
        mission_slug=slug,
        push=False,
        delete_branch=False,
        remove_worktree=False,
        strategy=MergeStrategy.SQUASH,
        assume_yes=True,
    )

    coord_log = _git_text(coord.repo_root, "show", f"{coord.coordination_branch}:{relpath}")
    assert '"to_lane": "done"' in coord_log, "the done events must land in the COORDINATION log"

    subjects = _git_text(coord.repo_root, "log", "--reverse", "--format=%s", coord.coordination_branch).splitlines()
    seeds = [s for s in subjects if s == f"chore({slug}): seed coordination surface"]
    assert len(seeds) == 1, subjects
    seed_sha = _git_text(coord.repo_root, "log", "--format=%H", f"--grep={COORD_SEED_TRAILER}", coord.coordination_branch).split()
    assert len(seed_sha) == 1
    # The seed is part of the pre-mutation state: the checkpoint IS the seed commit,
    # so a later FAIL/REFUSE rollback never undoes it.
    assert set(captured) == {seed_sha[0]}

    porcelain = _git_text(coord.repo_root, "status", "--porcelain", "--", relpath)
    assert porcelain.strip() == "", "the repository root checkout's log must be restored to its committed state"
