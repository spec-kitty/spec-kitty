"""#8030 WP04: the pre-claim step windows fail closed (FR-005, FR-006, SC-002; squad S9, S10).

The operator attestations run inside a step-scoped advance-intent collector
(``executor._chains_from_reports``), and ``executor._own_moves_after_step`` adopts a branch's
move as this process's own only when the step's chain proves it
(``rollback.intent_chain_proves``). The coordination heal is never folded into the own moves:
a heal that cleared its marker settles the branch, a partial heal leaves it unsettled.

This file holds the positive controls (an honest attestation per topology is still adopted and
the run lands; an honest heal still settles and the run lands), the negative LANES case (the
coordination case is ``test_step_window_foreign_commit_8030.py``), the S9 partial-heal refusal,
the S10 assertion that every attestation-window move was reported, and unit coverage of the new
helpers. Not built, by cost: a retarget onto a coordination-less status surface
(``tests/terminus/retarget_support.py`` drives subprocess runs); the ``undo`` flag it uses is
covered by the ``_own_moves_after_step`` unit test below.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import typer

from specify_cli.consolidation import executor, phase_advance, phase_claim, rollback
from specify_cli.consolidation.run_state import _MergeRunState
from specify_cli.consolidation.reconciliation import Divergence, MergeOutcomeVerifier, VerifyResult
from specify_cli.consolidation.state import ConsolidationState, load_state, save_state
from tests.consolidation.test_executor_rollback_wiring import _run_for
from tests.consolidation.test_rollback_authority import _MISSION_BRANCH, _TARGET, _commit_on, _rev, make_env
from tests.terminus import ref_transaction_log as rtl
from tests.terminus.conftest import CoordMission, blob_present_at, build_coord_mission
from tests.terminus.foreign_commit_injection import branch_tip, git, land_foreign_commit
from tests.terminus.post_approval_support import WP01_PATH, build_post_approval_mission, strip_approval_stamps

_CODE_LINE = "Error code: UNEXPLAINED_BRANCH_MOVE."
_REFUSAL_HEAD = "Refusing to continue this consolidation"
_REASON = "read every line of lane-a; it is the reviewed work"
_FIRST_ATTEMPT = "planted: the first attempt dies after the lane merge"
_TOPOLOGIES = ("lanes", "coord")

pytestmark = [pytest.mark.git_repo]


# =========================================================================== unit: _chains_from_reports


@pytest.mark.fast
@pytest.mark.parametrize(
    ("reports", "expected"),
    [
        pytest.param([], {}, id="no_report_no_chain"),
        pytest.param([("t", "a", "b")], {"t": ["a", "b"]}, id="one_advance"),
        pytest.param([("t", "a", "b"), ("t", "b", "c")], {"t": ["a", "b", "c"]}, id="a_continuing_advance_extends"),
        pytest.param([("t", "a", "b"), ("t", "x", "y")], {"t": ["x", "y"]}, id="a_disjoint_advance_restarts"),
        pytest.param([("refs/heads/t", "a", "b"), ("t", "b", "c")], {"t": ["a", "b", "c"]}, id="long_spelling_is_the_same_branch"),
        pytest.param([("t", "a", "b"), ("o", "p", "q")], {"t": ["a", "b"], "o": ["p", "q"]}, id="per_branch_chains"),
    ],
)
def test_chains_from_reports(reports: list[tuple[str, str, str]], expected: dict[str, list[str]]) -> None:
    assert executor._chains_from_reports(reports) == expected


# =========================================================================== unit: _own_moves_after_step


@pytest.mark.fast
def test_a_move_the_step_chain_proves_is_an_own_move(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    start = _rev(env.repo, _TARGET)
    attested = _commit_on(env.repo, _TARGET, "attestation")

    own = executor._own_moves_after_step(env.repo, {}, {_TARGET: start}, writes=(_TARGET,), chains={_TARGET: [start, attested]})

    assert own == {_TARGET: rollback.OwnMove(start, attested)}


@pytest.mark.fast
def test_an_undoable_step_marks_its_proven_move_undo(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    start = _rev(env.repo, _TARGET)
    attested = _commit_on(env.repo, _TARGET, "attestation")

    own = executor._own_moves_after_step(env.repo, {}, {_TARGET: start}, writes=(_TARGET,), chains={_TARGET: [start, attested]}, undo=True)

    assert own == {_TARGET: rollback.OwnMove(start, attested, undo=True)}


@pytest.mark.fast
@pytest.mark.parametrize("chain_kind", ["none", "foreign_on_top", "other_base"])
def test_an_unproven_move_is_never_an_own_move(tmp_path: Path, chain_kind: str) -> None:
    """No intent, a commit on top of the step's own one, or a chain from another base: nothing is adopted."""
    env = make_env(tmp_path)
    start = _rev(env.repo, _TARGET)
    attested = _commit_on(env.repo, _TARGET, "attestation")
    chains: dict[str, list[str]] = {}
    if chain_kind == "foreign_on_top":
        _commit_on(env.repo, _TARGET, "teammate")
        chains = {_TARGET: [start, attested]}
    elif chain_kind == "other_base":
        chains = {_TARGET: ["c" * 40, attested]}
    prior = {_MISSION_BRANCH: rollback.OwnMove("a" * 40, "b" * 40)}

    own = executor._own_moves_after_step(env.repo, prior, {_TARGET: start}, writes=(_TARGET,), chains=chains)

    assert own == prior, f"an unproven move must leave the own moves unchanged: {own}"


@pytest.mark.fast
def test_a_branch_outside_before_or_writes_is_never_folded(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    start = _rev(env.repo, _TARGET)
    attested = _commit_on(env.repo, _TARGET, "attestation")
    chains = {_TARGET: [start, attested]}

    assert executor._own_moves_after_step(env.repo, {}, {}, writes=(_TARGET,), chains=chains) == {}, "a fresh run has no before tips"
    assert executor._own_moves_after_step(env.repo, {}, {_TARGET: start}, writes=(None,), chains=chains) == {}, "no status surface"


# =========================================================================== unit: _settle_healed_coordination_branch


@pytest.mark.fast
def test_a_cleared_heal_settles_its_branch_and_drops_an_attestation_own_move(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    phase_claim._capture_snapshot_and_begin_attempt(_run_for(env))  # every run-movable branch is unsettled
    assert {_TARGET, _MISSION_BRANCH} <= set(env.state.unsettled_refs), "fixture"
    run = _run_for(env, is_resume=True)
    run.own_pre_claim_moves = {_TARGET: rollback.OwnMove("a" * 40, "b" * 40)}
    env.state.pending_coord_reconcile = None

    executor._settle_healed_coordination_branch(run, {"coord_ref": _TARGET})

    assert _TARGET not in run.own_pre_claim_moves and _TARGET not in env.state.unsettled_refs
    assert _MISSION_BRANCH in env.state.unsettled_refs


@pytest.mark.fast
@pytest.mark.parametrize("cleared", [False, True], ids=["partial_heal", "no_marker"])
def test_a_partial_heal_or_no_heal_settles_nothing(tmp_path: Path, cleared: bool) -> None:
    env = make_env(tmp_path)
    run = _run_for(env, is_resume=True)
    env.state.unsettled_refs = [_TARGET]
    own = {_TARGET: rollback.OwnMove("a" * 40, "b" * 40)}
    run.own_pre_claim_moves = dict(own)
    marker: dict[str, Any] | None = {"coord_ref": _TARGET}
    if cleared:
        marker = None
    else:
        env.state.pending_coord_reconcile = marker

    executor._settle_healed_coordination_branch(run, marker)

    assert run.own_pre_claim_moves == own and env.state.unsettled_refs == [_TARGET]


# =========================================================================== integration harness


@dataclass
class _Observed:
    own_moves: dict[str, rollback.OwnMove] = field(default_factory=dict)
    calls: int = 0


def _consolidate(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, **flags: Any) -> None:
    monkeypatch.setenv("HOME", str(mission.home))
    monkeypatch.chdir(mission.repo)
    executor._run_lane_based_consolidation(mission.repo, mission.slug, push=False, delete_branch=None, remove_worktree=None, assume_yes=True, **flags)


def _attest_flags() -> dict[str, Any]:
    return {"attest_approved_reviewed": ("WP01",), "attest_reason": _REASON}


def _first_attempt_dies(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, **flags: Any) -> None:
    """A hard kill after ``_phase_merge_lanes``: no rollback door runs, the record stays."""
    with monkeypatch.context() as patch:
        original = phase_advance._phase_merge_lanes  # the executor calls this same function

        def merge_then_die(run: _MergeRunState) -> None:
            original(run)
            raise RuntimeError(_FIRST_ATTEMPT)

        patch.setattr(executor, "_phase_merge_lanes", merge_then_die)
        patch.setattr(executor, "_report_rollback", lambda *_args, **_kwargs: None)
        with pytest.raises(RuntimeError, match=_FIRST_ATTEMPT):
            _consolidate(mission, patch, **flags)
    assert load_state(mission.repo, mission.mission_id) is not None, "fixture: the dead attempt leaves its record"


def _observe_claim(monkeypatch: pytest.MonkeyPatch) -> _Observed:
    observed = _Observed()
    original = rollback.begin_attempt

    def observing(repo_root: Path, state: ConsolidationState, *, own_moves: Mapping[str, rollback.OwnMove] | None = None) -> list[str]:
        observed.calls += 1
        observed.own_moves = dict(own_moves or {})
        unexplained: list[str] = original(repo_root, state, own_moves=own_moves)
        return unexplained

    monkeypatch.setattr(rollback, "begin_attempt", observing)
    return observed


def _surface(mission: CoordMission, topology: str) -> str:
    """LANES: the attestation status commit lands on the target; coordination topology: on the coordination branch."""
    return mission.target_branch if topology == "lanes" else mission.coord_branch


def _wrap_attestation(monkeypatch: pytest.MonkeyPatch, mission: CoordMission, surface: str, *, land: bool) -> dict[str, str]:
    seen: dict[str, str] = {}
    original = executor._record_operator_attestations

    def attest(*args: Any, **kwargs: Any) -> tuple[str, ...]:
        seen["before"] = branch_tip(mission.repo, surface) or ""
        recorded: tuple[str, ...] = original(*args, **kwargs)
        seen["step_tip"] = branch_tip(mission.repo, surface) or ""
        assert recorded and seen["step_tip"] != seen["before"], "fixture: the attestation commits on the status surface"
        if land:
            seen["foreign"] = land_foreign_commit(mission.repo, surface, seen["step_tip"], "foreign-attestation-window")
        return recorded

    monkeypatch.setattr(executor, "_record_operator_attestations", attest)
    return seen


def _refusal_block(output: str) -> str:
    end = output.rfind(_CODE_LINE)
    start = output.rfind(_REFUSAL_HEAD, 0, end) if end >= 0 else -1
    return output[start : end + len(_CODE_LINE)] if start >= 0 else ""


def _assert_refusal_text(output: str, excinfo: pytest.ExceptionInfo[typer.Exit], branch: str, live: str) -> None:
    """S10: a refusal before the claim prints the named refusal (heading, branch row, code line), never a traceback."""
    block = _refusal_block(output)
    assert excinfo.value.exit_code == 1, output
    assert block and re.search(rf"(^| ){re.escape(branch)}: restore target [0-9a-f]+, live {live}", block), f"refusal must name {branch} at {live}: {output}"
    assert "Traceback" not in output and "Reconciliation FAILED" not in output, output


# =========================================================================== attestation step


@pytest.mark.integration
@pytest.mark.parametrize("topology", _TOPOLOGIES)
@pytest.mark.skipif(sys.platform == "win32", reason="the reference-transaction hook is a /bin/sh script")
def test_honest_attestation_rerun_is_proven_reported_and_lands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, topology: str) -> None:
    """Positive control per topology: the attestation is recorded, its move is a proven own move, and the run lands."""
    mission = build_post_approval_mission(tmp_path, "coord" if topology == "coord" else "lanes")
    strip_approval_stamps(mission, "WP01")
    log = tmp_path / "ref-transactions.log"
    rtl.install_ref_transaction_log(mission.repo, log)
    _first_attempt_dies(mission, monkeypatch, **_attest_flags())
    surface = _surface(mission, topology)
    seen = _wrap_attestation(monkeypatch, mission, surface, land=False)
    window = rtl.observe_attestations(monkeypatch, log)
    observed = _observe_claim(monkeypatch)

    _consolidate(mission, monkeypatch, **_attest_flags())

    assert observed.own_moves.get(surface) == rollback.OwnMove(seen["before"], seen["step_tip"]), f"the attestation is a proven own move: {observed.own_moves}"
    moves = rtl.attestation_window_moves(log, window, [mission.target_branch, mission.coord_branch])
    assert moves, "vacuity: the attestation moved the status surface"
    assert rtl.unreported_moves(moves, window.reported, window.reported_marks) == [], f"S10: every attestation-window move is intent-reported: {moves}"
    assert blob_present_at(mission.repo, mission.target_branch, WP01_PATH), "the re-run consolidates as today"


@pytest.mark.integration
def test_foreign_commit_inside_a_lanes_attestation_refuses_the_claim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Negative, LANES (status surface = the target): F on top of the attestation is not adopted; the claim refuses and keeps F."""
    mission = build_post_approval_mission(tmp_path, "lanes")
    strip_approval_stamps(mission, "WP01")
    _first_attempt_dies(mission, monkeypatch, **_attest_flags())
    capsys.readouterr()
    seen = _wrap_attestation(monkeypatch, mission, mission.target_branch, land=True)
    observed = _observe_claim(monkeypatch)

    with pytest.raises(typer.Exit) as excinfo:
        _consolidate(mission, monkeypatch, **_attest_flags())

    output = " ".join(capsys.readouterr().out.split())
    foreign = seen["foreign"]
    assert mission.target_branch not in observed.own_moves, f"F is never this process's own move: {observed.own_moves}"
    assert branch_tip(mission.repo, mission.target_branch) == foreign, "F stays the tip"
    _assert_refusal_text(output, excinfo, mission.target_branch, foreign)


# =========================================================================== coordination heal (S9)


def _heal_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mid8: str) -> tuple[CoordMission, str]:
    mission = build_coord_mission(tmp_path, wps=("WP01", "WP02"), mid8=mid8)
    _first_attempt_dies(mission, monkeypatch)
    state = load_state(mission.repo, mission.mission_id)
    assert state is not None
    post = state.post_mutation_refs[mission.coord_branch]
    state.pending_coord_reconcile = {
        "coord_ref": mission.coord_branch,
        "coord_worktree": str(mission.repo / ".worktrees" / f"{mission.slug}-coord"),
        "captured_sha": post,
        "stranded_wp_ids": ["WP01"],
    }
    save_state(state, mission.repo)
    return mission, post


def _heal_stand_in(monkeypatch: pytest.MonkeyPatch, mission: CoordMission, *, clears_marker: bool) -> dict[str, str]:
    """One revert-shaped commit on the coordination branch; ``clears_marker`` False is a partial heal."""
    seen: dict[str, str] = {}

    def heal(run: _MergeRunState) -> None:
        tip = branch_tip(mission.repo, mission.coord_branch)
        assert tip is not None
        tree = git(mission.repo, "rev-parse", f"{tip}^{{tree}}")
        healed = git(mission.repo, "commit-tree", tree, "-p", tip, "-m", "Revert stranded done (heal stand-in)")
        git(mission.repo, "update-ref", f"refs/heads/{mission.coord_branch}", healed, tip)
        seen["step_tip"] = healed
        if clears_marker:
            run.state.pending_coord_reconcile = None
            save_state(run.state, run.main_repo)

    monkeypatch.setattr(executor, "_heal_pending_coord_reconcile", heal)
    return seen


@pytest.mark.integration
def test_honest_completed_heal_settles_and_the_run_lands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Positive control: a heal that cleared its marker is settled (never an own move) and the resumed run lands."""
    mission, _post = _heal_mission(tmp_path, monkeypatch, "01M8032A")
    seen = _heal_stand_in(monkeypatch, mission, clears_marker=True)
    observed = _observe_claim(monkeypatch)

    _consolidate(mission, monkeypatch)

    output = " ".join(capsys.readouterr().out.split())
    assert _CODE_LINE not in output, output
    assert observed.calls >= 1 and mission.coord_branch not in observed.own_moves, f"a heal is never an own move: {observed.own_moves}"
    assert seen["step_tip"], "fixture: the heal committed"
    assert blob_present_at(mission.repo, mission.target_branch, "src/pkg/wp01.py"), f"the resumed run lands. output={output}"


@pytest.mark.integration
def test_partial_heal_refuses_the_claim_without_a_foreign_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """S9 (intended): a heal that kept its marker leaves the branch unsettled, so its own revert refuses the claim."""
    mission, _post = _heal_mission(tmp_path, monkeypatch, "01M8032B")
    capsys.readouterr()
    seen = _heal_stand_in(monkeypatch, mission, clears_marker=False)
    failed = VerifyResult.failed(Divergence(missing_approved=(("WP01", "a" * 40),)))
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: failed)

    with pytest.raises(typer.Exit) as excinfo:
        _consolidate(mission, monkeypatch)

    output = " ".join(capsys.readouterr().out.split())
    assert branch_tip(mission.repo, mission.coord_branch) == seen["step_tip"], "the partial heal's tip is kept"
    _assert_refusal_text(output, excinfo, mission.coord_branch, seen["step_tip"])
    # Squad G: the refusal explains the tool's own partial revert and names the heal remedy first.
    assert "partial coordination-strand revert, not another actor's" in output, output
    assert f"spec-kitty doctor coordination --mission {mission.slug} --fix" in output, output
    assert "--release-branch" in output, "the release remedy stays offered"


# =========================================================================== unit: the partial-heal refusal text (squad G)


_HEAL_NOTE = "partial coordination-strand revert, not another actor's"


def _refusal_output(capsys: pytest.CaptureFixture[str], rows: list[tuple[str, str, str]], **kwargs: Any) -> str:
    with pytest.raises(typer.Exit) as excinfo:
        phase_claim._exit_unexplained_branch_move(rows, **kwargs)
    assert excinfo.value.exit_code == 1, "the verdict is unchanged: exit 1"
    return " ".join(capsys.readouterr().out.split())


@pytest.mark.fast
def test_partial_heal_refusal_explains_the_tools_own_revert(capsys: pytest.CaptureFixture[str]) -> None:
    rows = [("kitty/mission-m-coord", "a" * 7, "b" * 7)]
    output = _refusal_output(capsys, rows, heal_branch="kitty/mission-m-coord", mission_slug="m-01ABCDEF")
    assert _HEAL_NOTE in output and "pending_coord_reconcile marker is still set" in output and "could not finish" in output, output
    assert "spec-kitty doctor coordination --mission m-01ABCDEF --fix" in output, output
    assert output.index("doctor coordination") < output.index("--release-branch"), "the heal remedy comes first"
    assert _CODE_LINE in output


@pytest.mark.fast
@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({}, id="no_marker"),
        pytest.param({"heal_branch": "kitty/other-coord", "mission_slug": "m"}, id="marker_names_another_branch"),
        pytest.param({"heal_branch": "kitty/mission-m-coord", "mission_slug": None}, id="no_slug"),
    ],
)
def test_refusal_without_a_pending_heal_on_a_listed_branch_has_no_heal_note(capsys: pytest.CaptureFixture[str], kwargs: dict[str, Any]) -> None:
    output = _refusal_output(capsys, [("kitty/mission-m-coord", "a" * 7, "b" * 7)], **kwargs)
    assert _HEAL_NOTE not in output and "doctor coordination" not in output, output
    assert "--release-branch" in output and _CODE_LINE in output


@pytest.mark.fast
@pytest.mark.parametrize(
    ("marker", "expected"),
    [
        pytest.param(None, None, id="no_marker"),
        pytest.param({}, None, id="empty_marker"),
        pytest.param({"coord_ref": "kitty/mission-m-coord"}, "kitty/mission-m-coord", id="marker"),
    ],
)
def test_pending_heal_branch(tmp_path: Path, marker: dict[str, str] | None, expected: str | None) -> None:
    state = ConsolidationState(mission_id="M1", mission_slug="m", target_branch="main", wp_order=[], strategy="merge")
    state.pending_coord_reconcile = marker
    assert phase_claim._pending_heal_branch(state) == expected
