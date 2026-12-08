"""#8030 in-span intent gate: every in-span move of a run-movable branch was first reported (FR-003, FR-004, SC-003).

Inside the consolidation rollback span (``executor._run_lane_based_consolidation_locked``,
``with reporting_advance_intents(functools.partial(_note_advance_intent, run))``) every advance
of a run-movable branch (``rollback.run_movable_branches``: the target, the Mission branch or the
coordination branch, never a lane branch) must report ``(branch, old, new)`` to the span's sink
before its compare-and-swap. A writer that moves such a branch without reporting (a porcelain
``git commit``, a raw ``update-ref``) leaves a move the record cannot prove, so a rollback can
restore over a commit that is not the run's own.

The gate runs REAL consolidations and compares two independent records of each attempt
(``tests/terminus/ref_transaction_log.py``): a git ``reference-transaction`` hook logs every
committed branch update from every git process in the fixture repository, and the wrapped sink
logs every reported intent. It fails on:

* an in-span update of a run-movable branch with no matching reported intent;
* an in-span update of a run-movable branch outside every recorded phase
  (``run_state._records_post_mutation_tips``), so a move in an undecorated step is caught too
  (squad S2: a phase-exit observer alone would see it only as a taint);
* any branch update inside the nested recorder ``coord_strand._restore_and_guard_coord_coherence``
  (research R-3: it restores bytes and moves no ref).

Research R-1 found no intent-less in-span mover on ``02df9a69``, so the gate is a ratchet with an
empty allowlist: green on the base. Its non-vacuity (charter Standing Order #5) is the literal
per-kind floors below and the two self-mutation tests, which plant a real intent-less move
(a production bookkeeping commit forced down the porcelain route, and a raw commit in an
undecorated step) and pass only when the gate names it.

Matrix: LANES and coordination topologies, squash and merge; a second attempt after a gate-FAIL
rollback; a ``--retarget`` run per topology (its record commit is the span's first mutation); the
attestation re-run after a hard kill, per topology (T011, which is also the second attempt after an
interrupt). Not covered, by cost (S3): the planning-only Mission and ``single_branch`` (no existing
in-process builder reaches a planning-only or single-branch landing cheaply; each would need its
own fixture).
"""

from __future__ import annotations

import functools
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import typer

from specify_cli.consolidation import coord_strand, executor, phase_bookkeeping
from specify_cli.consolidation.config import MergeStrategy
from specify_cli.consolidation.reconciliation import Divergence, MergeOutcomeVerifier, VerifyResult
from specify_cli.git import commit_helpers, ref_advance
from tests.terminus import ref_transaction_log as rtl
from tests.terminus.conftest import CoordMission, blob_present_at, build_coord_mission
from tests.terminus.lanes_fixture import build_lanes_mission
from tests.terminus.post_approval_support import build_post_approval_mission, strip_approval_stamps
from tests.terminus.test_target_override_recorded_target_unwritable import _check_out_override, _coord, _lanes

pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow,
    pytest.mark.git_repo,
    pytest.mark.skipif(sys.platform == "win32", reason="the reference-transaction hook is a /bin/sh script"),
]

_TOPOLOGIES = ("lanes", "coord")
_STRATEGIES = (MergeStrategy.SQUASH, MergeStrategy.MERGE)
_REASON = "read every line of lane-a; it is the reviewed work"
_FIRST_ATTEMPT = "planted: the first attempt dies after the lane merge"

# Per-kind floors of PROVEN in-span moves (logged by git AND reported to the sink), per scenario.
# "target" is the target branch; "mission" is the Mission branch of a LANES Mission and the
# coordination branch of a coordination Mission (a coordination fixture has no separate Mission
# branch: the coordination branch is the Mission branch, so run_movable_branches holds two).
# measured on 02df9a69
_FLOORS: dict[str, dict[str, int]] = {
    "lanes-squash": {"target": 4, "mission": 3},
    "lanes-merge": {"target": 4, "mission": 3},
    "coord-squash": {"target": 2, "mission": 6},
    "coord-merge": {"target": 2, "mission": 6},
    "lanes-rerun-after-rollback": {"target": 4, "mission": 3},
    "lanes-retarget": {"target": 5, "mission": 4},
    "coord-retarget": {"target": 3, "mission": 7},
}
# Attestation window on a re-run (T011): moves of the status-surface branch per recorded
# attestation. measured on 02df9a69
_ATTESTATION_MOVES = {"lanes": 1, "coord": 1}


# --------------------------------------------------------------------------- harness


def _consolidate(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, **flags: Any) -> None:
    monkeypatch.setenv("HOME", str(mission.home))
    monkeypatch.chdir(mission.repo)
    executor._run_lane_based_consolidation(mission.repo, mission.slug, push=False, delete_branch=None, remove_worktree=None, assume_yes=True, **flags)


def _build(topology: str, tmp_path: Path, mid8: str) -> CoordMission:
    if topology == "lanes":
        return build_lanes_mission(tmp_path, wps=("WP01", "WP02"), target_branch="develop", mid8=mid8)
    return build_coord_mission(tmp_path, wps=("WP01", "WP02"), mid8=mid8)


def _hooked(mission: CoordMission, tmp_path: Path) -> Path:
    log = tmp_path / "ref-transactions.log"
    rtl.install_ref_transaction_log(mission.repo, log)
    return log


def _proven_counts(obs: rtl.SpanObservation, mission: CoordMission) -> dict[str, int]:
    """Per kind, the in-span moves that are both logged and reported."""
    reported = set(obs.reported)
    kinds = {"target": mission.target_branch, "mission": mission.coord_branch}
    assert sorted(obs.movable) == sorted(kinds.values()), f"run-movable branches drifted: {obs.movable}"
    return {kind: sum(1 for u in obs.span_updates([branch]) if u.triple in reported) for kind, branch in kinds.items()}


def _assert_gate_with_floors(obs: rtl.SpanObservation, mission: CoordMission, scenario: str) -> None:
    rtl.assert_gate(obs)
    counts = _proven_counts(obs, mission)
    floors = _FLOORS[scenario]
    assert all(counts[kind] >= floor for kind, floor in floors.items()), f"{scenario}: proven moves {counts} under the floors {floors}"
    assert all(floor >= 1 for floor in floors.values()), "every kind needs a floor of at least one proven move"


def _force_gate_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = VerifyResult.failed(Divergence(missing_approved=(("WP01", "a" * 40),)))
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: failed)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


# --------------------------------------------------------------------------- T008 / T009: the matrix


@pytest.mark.parametrize("strategy", _STRATEGIES, ids=lambda s: s.value)
@pytest.mark.parametrize("topology", _TOPOLOGIES)
def test_every_in_span_move_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str, strategy: MergeStrategy) -> None:
    mission = _build(topology, tmp_path, f"01M8030{topology[0].upper()}")
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))

    _consolidate(mission, monkeypatch, strategy=strategy)

    assert blob_present_at(mission.repo, mission.target_branch, "src/pkg/wp01.py"), "precondition: the run landed"
    _assert_gate_with_floors(obs, mission, f"{topology}-{strategy.value}")
    # Orchestrator addendum: the bookkeeping commit path (commit_merge_bookkeeping -> safe_commit with no
    # expected parent) commits on the target inside the span, and that commit is logged AND reported.
    bookkeeping_commits_reported = len(rtl.reported_bookkeeping_commits(obs))
    assert bookkeeping_commits_reported >= 1, f"no in-span bookkeeping commit was both logged and reported: {obs.bookkeeping_commits}"


def test_second_attempt_after_a_gate_fail_rollback_reports_every_move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _build("lanes", tmp_path, "01M8030R")
    log = _hooked(mission, tmp_path)
    with monkeypatch.context() as patch:
        first = rtl.observe_run(patch, log)
        _force_gate_fail(patch)
        with pytest.raises(typer.Exit):
            _consolidate(mission, patch)
    assert first.span_updates(first.movable), "vacuity: the failed attempt moved a run-movable branch in its span"
    rtl.assert_gate(first)  # the failed attempt's span is held to the same rule; its rollback runs after the span closed

    obs = rtl.observe_run(monkeypatch, log)
    _consolidate(mission, monkeypatch)

    assert blob_present_at(mission.repo, mission.target_branch, "src/pkg/wp01.py"), "precondition: the re-run landed"
    _assert_gate_with_floors(obs, mission, "lanes-rerun-after-rollback")


@pytest.mark.parametrize("topology", _TOPOLOGIES)
def test_retarget_record_commit_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str) -> None:
    """``--retarget`` commits the new record on the new target as the span's first mutation (#7692)."""
    build: Callable[..., CoordMission] = _lanes if topology == "lanes" else _coord
    mission = build(tmp_path, f"01M8030{'TU'[_TOPOLOGIES.index(topology)]}")
    _check_out_override(mission)
    log = _hooked(mission, tmp_path)
    obs = rtl.observe_run(monkeypatch, log)

    _consolidate(mission, monkeypatch, target_override="develop", retarget=True, retarget_reason="e2e")

    mission.target_branch = "develop"
    assert blob_present_at(mission.repo, "develop", "src/pkg/wp01.py"), "precondition: the retargeted run landed on develop"
    (record_start, record_end) = obs.phase_windows["_phase_retarget_record"][0]
    assert any(u.branch == "develop" and u.moves for u in rtl.read_log(log)[record_start:record_end]), "precondition: the record commit moved develop"
    _assert_gate_with_floors(obs, mission, f"{topology}-retarget")


def test_nested_recorder_moves_no_ref(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R-3: the porcelain invariant trips on a dirty target checkout and calls the nested recorder, which moves nothing."""
    mission = _build("lanes", tmp_path, "01M8030N")
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))
    original = executor._phase_capture_and_baseline

    def dirty_after(run: executor._MergeRunState) -> None:
        original(run)
        (mission.repo / "README.md").write_text("operator edit\n", encoding="utf-8")

    monkeypatch.setattr(executor, "_phase_capture_and_baseline", dirty_after)

    with pytest.raises(typer.Exit):
        _consolidate(mission, monkeypatch)

    assert len(obs.nested_windows) >= 1, "vacuity: the nested recorder must have run"
    assert obs.span_updates(obs.movable), "vacuity: the span moved a run-movable branch"
    rtl.assert_gate(obs)


def test_gate_detects_a_commit_made_inside_the_nested_recorder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Negative control (WP02 review): a ref move inside the nested recorder's window is named by the gate."""
    mission = _build("lanes", tmp_path, "01M8030O")
    planted: list[str] = []
    nested = coord_strand._restore_and_guard_coord_coherence

    def commit_inside(*args: Any, **kwargs: Any) -> Any:
        if not planted:
            _git(mission.repo, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "planted: move inside the nested recorder")
            planted.append(_git(mission.repo, "rev-parse", "HEAD"))
        return nested(*args, **kwargs)

    # Installed BEFORE ``observe_run`` so the observer's nested window wraps the planted commit.
    monkeypatch.setattr(coord_strand, "_restore_and_guard_coord_coherence", commit_inside)
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))
    original = executor._phase_capture_and_baseline

    def dirty_after(run: executor._MergeRunState) -> None:
        original(run)
        (mission.repo / "README.md").write_text("operator edit\n", encoding="utf-8")

    monkeypatch.setattr(executor, "_phase_capture_and_baseline", dirty_after)

    _run_to_any_end(mission, monkeypatch)

    assert planted and obs.nested_windows, "vacuity: the nested recorder ran and the planted commit was made"
    nested_moves = rtl.gate_violations(obs).get("nested_recorder_moves", [])
    assert any(u.branch == mission.target_branch and u.new == planted[0] for u in nested_moves), f"the gate missed the nested move: {nested_moves}"
    with pytest.raises(AssertionError, match="nested_recorder_moves"):
        rtl.assert_gate(obs)


# --------------------------------------------------------------------------- T010: self-mutation


def _force_porcelain_bookkeeping(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force ``_in_span_parent`` to ``None`` only inside ``phase_bookkeeping.commit_merge_bookkeeping``.

    That production commit (``_phase_commit_and_assert``'s housekeeping commit on the target) then
    takes ``safe_commit``'s porcelain ``git commit`` route, which moves the target and reports no
    intent. Call AFTER ``observe_run`` so the observer's bookkeeping wrapper sits inside this one.
    """
    inside = [False]
    in_span_parent = commit_helpers._in_span_parent
    bookkeeping = phase_bookkeeping.commit_merge_bookkeeping

    def forced(worktree_root: Path, destination_ref: str) -> str | None:
        return None if inside[0] else in_span_parent(worktree_root, destination_ref)

    @functools.wraps(bookkeeping)
    def flagged(**kwargs: Any) -> Any:
        inside[0] = True
        try:
            return bookkeeping(**kwargs)
        finally:
            inside[0] = False

    monkeypatch.setattr(phase_bookkeeping, "commit_merge_bookkeeping", flagged)
    monkeypatch.setattr(commit_helpers, "_in_span_parent", forced)


def _run_to_any_end(mission: CoordMission, monkeypatch: pytest.MonkeyPatch) -> BaseException | None:
    """Run the consolidation; a planted move may make it fail later, which the gate does not care about."""
    try:
        _consolidate(mission, monkeypatch)
    except (typer.Exit, RuntimeError) as exc:
        return exc
    return None


def test_gate_detects_a_bookkeeping_commit_forced_down_the_porcelain_route(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _build("lanes", tmp_path, "01M8030P")
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))
    _force_porcelain_bookkeeping(monkeypatch)

    _run_to_any_end(mission, monkeypatch)

    assert obs.span is not None and obs.span[1] >= 0, "precondition: the span ran to its end"
    start, end = obs.span
    planted = [sha for dest, sha, (w_start, _w_end) in obs.bookkeeping_commits if dest == mission.target_branch and start <= w_start < end]
    assert planted, f"vacuity: the porcelain bookkeeping commit must have landed on the target in the span: {obs.bookkeeping_commits}"
    assert not set(planted) & {new for _b, _o, new in obs.reported}, "precondition: the porcelain route reported no intent"
    unreported = rtl.gate_violations(obs).get("unreported", [])
    assert any(u.branch == mission.target_branch and u.new in planted for u in unreported), f"the gate missed the porcelain commit: {unreported}"
    with pytest.raises(AssertionError, match="unreported"):
        rtl.assert_gate(obs)


def test_gate_detects_a_raw_commit_in_an_undecorated_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _build("lanes", tmp_path, "01M8030Q")
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))
    original = executor._phase_capture_and_baseline
    planted: list[str] = []

    def raw_commit_then_capture(run: executor._MergeRunState) -> None:
        assert _git(mission.repo, "symbolic-ref", "--short", "HEAD") == mission.target_branch, "precondition: the root checkout holds the target"
        _git(mission.repo, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "planted: intent-less move")
        planted.append(_git(mission.repo, "rev-parse", "HEAD"))
        original(run)

    monkeypatch.setattr(executor, "_phase_capture_and_baseline", raw_commit_then_capture)

    _run_to_any_end(mission, monkeypatch)

    assert planted, "vacuity: the planted commit must have been made"
    violations = rtl.gate_violations(obs)
    for kind in ("unreported", "outside_recorded_phase"):
        assert any(u.branch == mission.target_branch and u.new == planted[0] for u in violations.get(kind, [])), f"{kind} missed the raw commit: {violations}"
    with pytest.raises(AssertionError, match="outside_recorded_phase"):
        rtl.assert_gate(obs)


def test_unreported_moves_requires_the_report_to_precede_the_move() -> None:
    """Squad C (unit): a report logged at a mark after the update's position does not explain it."""
    move = rtl.RefUpdate(seq=3, branch="develop", old="a" * 40, new="b" * 40)
    triple = [move.triple]

    assert rtl.unreported_moves([move], triple, [3]) == [], "a report at the move's own mark precedes it"
    assert rtl.unreported_moves([move], triple, [0]) == []
    assert rtl.unreported_moves([move], triple, [4]) == [move], "a report after the move is flagged"
    assert rtl.unreported_moves([move], triple) == [], "without marks the order is not judged (legacy callers)"
    with pytest.raises(AssertionError, match="marks"):
        rtl.unreported_moves([move], triple, [])


def test_gate_detects_a_report_made_after_the_move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Squad C (negative control): a raw move inside a recorded phase, reported only AFTER git committed it, is named."""
    mission = _build("lanes", tmp_path, "01M8030T")
    original = executor._phase_merge_lanes
    planted: list[tuple[str, str]] = []

    @functools.wraps(original)
    def merge_then_late_report(run: executor._MergeRunState) -> None:
        original(run)
        assert _git(mission.repo, "symbolic-ref", "--short", "HEAD") == mission.target_branch, "precondition: the root checkout holds the target"
        old = _git(mission.repo, "rev-parse", "HEAD")
        _git(mission.repo, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "planted: reported late")
        new = _git(mission.repo, "rev-parse", "HEAD")
        planted.append((old, new))
        ref_advance._report_advance_intent(mission.target_branch, old, new)  # the report comes after the ref moved

    # Installed BEFORE ``observe_run`` so the planted move lies inside the recorded phase's window.
    monkeypatch.setattr(executor, "_phase_merge_lanes", merge_then_late_report)
    obs = rtl.observe_run(monkeypatch, _hooked(mission, tmp_path))

    _run_to_any_end(mission, monkeypatch)

    assert planted, "vacuity: the planted commit must have been made"
    old, new = planted[0]
    assert (mission.target_branch, old, new) in obs.reported, "precondition: the late report reached the span's sink"
    violations = rtl.gate_violations(obs)
    assert not violations.get("outside_recorded_phase"), f"precondition: the move lies inside a recorded phase: {violations}"
    assert any(u.branch == mission.target_branch and u.new == new for u in violations.get("unreported", [])), f"the gate missed the late report: {violations}"
    with pytest.raises(AssertionError, match="unreported"):
        rtl.assert_gate(obs)


# --------------------------------------------------------------------------- T011: attestation window (S10)


def _attest_flags() -> dict[str, Any]:
    return {"attest_approved_reviewed": ("WP01",), "attest_reason": _REASON}


def _first_attempt_dies_after_the_lane_merge(mission: CoordMission, monkeypatch: pytest.MonkeyPatch) -> None:
    """A hard kill after ``_phase_merge_lanes``: no rollback door runs, the record stays."""
    with monkeypatch.context() as patch:
        original = executor._phase_merge_lanes

        def merge_then_die(run: executor._MergeRunState) -> None:
            original(run)
            raise RuntimeError(_FIRST_ATTEMPT)

        patch.setattr(executor, "_phase_merge_lanes", merge_then_die)
        patch.setattr(executor, "_report_rollback", lambda *_args, **_kwargs: None)
        with pytest.raises(RuntimeError, match=_FIRST_ATTEMPT):
            _consolidate(mission, patch, **_attest_flags())


def _attestation_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str) -> tuple[CoordMission, Path, rtl.AttestationWindow, rtl.SpanObservation]:
    mission = build_post_approval_mission(tmp_path, "coord" if topology == "coord" else "lanes")
    strip_approval_stamps(mission, "WP01")
    log = _hooked(mission, tmp_path)
    _first_attempt_dies_after_the_lane_merge(mission, monkeypatch)
    seen = rtl.observe_attestations(monkeypatch, log)
    obs = rtl.observe_run(monkeypatch, log)

    _consolidate(mission, monkeypatch, **_attest_flags())

    assert blob_present_at(mission.repo, mission.target_branch, "src/pkg/wp01.py"), "precondition: the re-run landed"
    return mission, log, seen, obs


@pytest.mark.parametrize("topology", _TOPOLOGIES)
def test_attestation_window_on_a_rerun_moves_the_status_surface_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str) -> None:
    """Floor only on the base: the attestation step commits once on the status-surface branch (data for WP04)."""
    mission, log, seen, obs = _attestation_rerun(tmp_path, monkeypatch, topology)

    moves = rtl.attestation_window_moves(log, seen, [mission.target_branch, mission.coord_branch])
    assert len(moves) == _ATTESTATION_MOVES[topology], f"attestation-window moves drifted: {moves}"
    # The resumed attempt's span is held to the in-span rule (the second attempt after an interrupt).
    assert obs.span_updates(obs.movable), "vacuity: the resumed attempt moved a run-movable branch in its span"
    rtl.assert_gate(obs)


@pytest.mark.parametrize("topology", _TOPOLOGIES)
def test_attestation_window_moves_are_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str) -> None:
    mission, log, seen, _obs = _attestation_rerun(tmp_path, monkeypatch, topology)

    moves = rtl.attestation_window_moves(log, seen, [mission.target_branch, mission.coord_branch])
    assert moves, "vacuity: the attestation moved the status surface"
    assert rtl.unreported_moves(moves, seen.reported, seen.reported_marks) == [], f"attestation-window moves with no intent: {moves}"
