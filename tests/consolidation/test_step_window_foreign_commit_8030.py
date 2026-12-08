"""#8030 step windows: a foreign commit inside a pre-claim step is never folded into this process's own move (red first).

The operator attestations (``executor._record_operator_attestations``) and the resume-start
coordination heal (``executor._heal_pending_coord_reconcile``) move a run-movable branch before
the claim, with no advance intent. Today ``executor._own_moves_after_step`` measures their move
as "tip before the step -> tip after the step", so a commit another writer lands on top of the
step's commit, still the tip at the claim, becomes this process's own move. When that move
continues the record's effective post (squad S5: the harmful configuration, a re-run with a
record; a first run is vacuous because its snapshot is taken after the step), ``begin_attempt``
carries the foreign tip as this run's post and the rollback restores over it.

One outcome is pinned per case (S5, S9): the claim refuses with ``UNEXPLAINED_BRANCH_MOVE``
naming the branch, and ``F`` stays its tip. On the planning base (``02df9a69``) the claim
accepts ``F`` as the run's own move (each test records that observation from ``begin_attempt``)
and the gate FAIL forced here rolls the branch back over ``F``: RED by design (charter
ATDD-first, Standing Order #4), turned green by WP04 of mission
``rollback-never-overwrites-foreign-commit-01M9AFY1``.

The earlier attempt that leaves the record is an in-process run whose rollback door is replaced
by a no-op after ``_phase_merge_lanes`` raised: the record a hard kill at that point leaves
behind (the coordination branch advanced and recorded as this run's post tip).

The partial heal is a stand-in for ``repair_coord_strand``: it commits one revert-shaped commit
on the coordination branch and keeps the marker, which is what the executor observes when the
heal reverted one recorded strand SHA and failed on the next. Building a real two-SHA strand whose
second revert fails is disproportionate here; the executor-level contract under test (S9) only
reads the branch tips and the marker.

The undoable-retarget attestation case (``OwnMove.undo``) is not built: its fixture
(``tests/terminus/retarget_support.py``) needs a third consolidation per case, and the
undo path shares the same own-move fold this file already pins.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import typer

from specify_cli.consolidation import executor, rollback
from specify_cli.consolidation.reconciliation import Divergence, MergeOutcomeVerifier, VerifyResult
from specify_cli.consolidation.state import ConsolidationState, load_state, save_state
from tests.terminus.conftest import CoordMission, blob_present_at, build_coord_mission
from tests.terminus.foreign_commit_injection import branch_tip, git, land_foreign_commit
from tests.terminus.post_approval_support import WP01_PATH, build_post_approval_mission, strip_approval_stamps

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_CODE_LINE = "Error code: UNEXPLAINED_BRANCH_MOVE."
_REASON = "read every line of lane-a; it is the reviewed work"
_FIRST_ATTEMPT = "planted: the first attempt dies after the lane merge"


@dataclass
class _Observed:
    """What the claim's ``begin_attempt`` saw: the own moves it was handed and the branch's live tip then."""

    own_moves: dict[str, rollback.OwnMove] = field(default_factory=dict)
    live_at_claim: str | None = None
    calls: int = 0


def _consolidate(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, **flags: Any) -> None:
    monkeypatch.setenv("HOME", str(mission.home))
    monkeypatch.chdir(mission.repo)
    executor._run_lane_based_consolidation(mission.repo, mission.slug, push=False, delete_branch=None, remove_worktree=None, assume_yes=True, **flags)


def _attest_flags() -> dict[str, Any]:
    return {"attest_approved_reviewed": ("WP01",), "attest_reason": _REASON}


def _first_attempt_leaves_a_record(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, **flags: Any) -> str:
    """Run until ``_phase_merge_lanes`` recorded the coordination branch, then die without a rollback; return its post tip."""
    with monkeypatch.context() as patch:
        original = executor._phase_merge_lanes

        def merge_then_die(run: executor._MergeRunState) -> None:
            original(run)
            raise RuntimeError(_FIRST_ATTEMPT)

        patch.setattr(executor, "_phase_merge_lanes", merge_then_die)
        patch.setattr(executor, "_report_rollback", lambda *_args, **_kwargs: None)  # a hard kill runs no door
        with pytest.raises(RuntimeError, match=_FIRST_ATTEMPT):
            _consolidate(mission, patch, **flags)
    state = load_state(mission.repo, mission.mission_id)
    assert state is not None, "fixture: the dead attempt must leave its record"
    post: str | None = state.post_mutation_refs.get(mission.coord_branch)
    assert post is not None and post == branch_tip(mission.repo, mission.coord_branch), f"fixture: the coordination branch is at its recorded post {post}"
    assert post != state.pre_mutation_refs.get(mission.coord_branch), "fixture: the record holds run content on the coordination branch"
    return post


def _observe_claim(monkeypatch: pytest.MonkeyPatch, branch: str, repo: Path) -> _Observed:
    observed = _Observed()
    original = rollback.begin_attempt

    def observing(repo_root: Path, state: ConsolidationState, *, own_moves: Mapping[str, rollback.OwnMove] | None = None) -> list[str]:
        observed.calls += 1
        observed.own_moves = dict(own_moves or {})
        observed.live_at_claim = branch_tip(repo, branch)
        unexplained: list[str] = original(repo_root, state, own_moves=own_moves)
        return unexplained

    monkeypatch.setattr(rollback, "begin_attempt", observing)
    return observed


def _force_gate_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    """Open the rollback door after the claim, so a foreign tip adopted as this run's post is restored over."""
    failed = VerifyResult.failed(Divergence(missing_approved=(("WP01", "a" * 40),)))
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: failed)


_REFUSAL_HEAD = "Refusing to continue this consolidation"


def _refusal_block(output: str) -> str:
    """The UNEXPLAINED_BRANCH_MOVE refusal text only: from its heading to its error-code line ("" when absent)."""
    end = output.rfind(_CODE_LINE)
    start = output.rfind(_REFUSAL_HEAD, 0, end) if end >= 0 else -1
    return output[start:end] if start >= 0 else ""


def _assert_refused_and_kept(mission: CoordMission, branch: str, foreign: str, observed: _Observed, excinfo: pytest.ExceptionInfo[typer.Exit], output: str) -> None:
    assert observed.calls >= 1 and observed.live_at_claim == foreign, f"precondition: F was still the tip at the claim ({observed.live_at_claim})"
    adopted = observed.own_moves.get(branch)
    assert branch_tip(mission.repo, branch) == foreign, (
        f"#8030: F {foreign} on {branch} was taken as this process's own pre-claim move ({adopted}) and restored over; "
        f"tip is now {branch_tip(mission.repo, branch)}. output={output}"
    )
    block = _refusal_block(output)
    assert excinfo.value.exit_code == 1 and re.search(rf"(^| ){re.escape(branch)}: restore target [0-9a-f]+, live {foreign}", block), (
        f"the claim must refuse UNEXPLAINED_BRANCH_MOVE naming {branch} at {foreign}. output={output}"
    )
    assert "Reconciliation FAILED" not in output, f"nothing may move after the refusal. output={output}"


# --------------------------------------------------------------- attestation step


def _attestation_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[CoordMission, str]:
    mission = build_post_approval_mission(tmp_path, "coord")
    strip_approval_stamps(mission, "WP01")
    post = _first_attempt_leaves_a_record(mission, monkeypatch, **_attest_flags())
    return mission, post


def _attestation_then(monkeypatch: pytest.MonkeyPatch, mission: CoordMission, *, land: bool) -> dict[str, str]:
    """Wrap the attestation step: record the surface tip it left, then (``land``) land F on top of it."""
    seen: dict[str, str] = {}
    original = executor._record_operator_attestations

    def attest_then_foreign(*args: Any, **kwargs: Any) -> tuple[str, ...]:
        before = branch_tip(mission.repo, mission.coord_branch)
        recorded: tuple[str, ...] = original(*args, **kwargs)
        after = branch_tip(mission.repo, mission.coord_branch)
        assert recorded and before is not None and after is not None and after != before, "fixture: the attestation must commit on the coordination branch"
        seen["step_tip"] = after
        if land:
            seen["foreign"] = land_foreign_commit(mission.repo, mission.coord_branch, after, "foreign-attestation-window")
        return recorded

    monkeypatch.setattr(executor, "_record_operator_attestations", attest_then_foreign)
    return seen


def test_foreign_commit_inside_the_attestation_step_refuses_the_claim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    mission, post = _attestation_mission(tmp_path, monkeypatch)
    capsys.readouterr()
    seen = _attestation_then(monkeypatch, mission, land=True)
    observed = _observe_claim(monkeypatch, mission.coord_branch, mission.repo)
    _force_gate_fail(monkeypatch)

    with pytest.raises(typer.Exit) as excinfo:
        _consolidate(mission, monkeypatch, **_attest_flags())

    output = " ".join(capsys.readouterr().out.split())
    foreign = seen["foreign"]
    assert git(mission.repo, "rev-parse", f"{foreign}^") == seen["step_tip"], "precondition: F sits on the attestation's own commit"
    assert git(mission.repo, "rev-parse", f"{seen['step_tip']}^") == post, "precondition: the attestation continued the record's effective post"
    _assert_refused_and_kept(mission, mission.coord_branch, foreign, observed, excinfo, output)


def test_attestation_step_positive_control_proceeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    mission, post = _attestation_mission(tmp_path, monkeypatch)
    seen = _attestation_then(monkeypatch, mission, land=False)
    observed = _observe_claim(monkeypatch, mission.coord_branch, mission.repo)

    _consolidate(mission, monkeypatch, **_attest_flags())

    output = " ".join(capsys.readouterr().out.split())
    assert _CODE_LINE not in output, output
    expected = rollback.OwnMove(post, seen["step_tip"])
    assert observed.own_moves.get(mission.coord_branch) == expected, f"the attestation is this process's own move: {observed.own_moves}"
    assert blob_present_at(mission.repo, mission.target_branch, WP01_PATH), "the resumed run consolidates as today"


# --------------------------------------------------------------- coordination heal step


def _heal_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mid8: str) -> tuple[CoordMission, str]:
    """A record with run content on the coordination branch and a pending coord-reconcile marker for it."""
    mission = build_coord_mission(tmp_path, wps=("WP01", "WP02"), mid8=mid8)
    post = _first_attempt_leaves_a_record(mission, monkeypatch)
    state = load_state(mission.repo, mission.mission_id)
    assert state is not None
    worktree = mission.repo / ".worktrees" / f"{mission.slug}-coord"
    state.pending_coord_reconcile = {
        "coord_ref": mission.coord_branch,
        "coord_worktree": str(worktree),
        "captured_sha": post,
        "stranded_wp_ids": ["WP01"],
    }
    save_state(state, mission.repo)
    return mission, post


def _heal_stand_in(monkeypatch: pytest.MonkeyPatch, mission: CoordMission, *, clears_marker: bool, land: bool) -> dict[str, str]:
    """Replace the heal: one revert-shaped commit on the coordination branch; ``clears_marker`` False is a partial heal."""
    seen: dict[str, str] = {}

    def heal(run: executor._MergeRunState) -> None:
        tip = branch_tip(mission.repo, mission.coord_branch)
        assert tip is not None
        tree = git(mission.repo, "rev-parse", f"{tip}^{{tree}}")
        healed = git(mission.repo, "commit-tree", tree, "-p", tip, "-m", "Revert stranded done (heal stand-in)")
        git(mission.repo, "update-ref", f"refs/heads/{mission.coord_branch}", healed, tip)
        seen["step_tip"] = healed
        if clears_marker:
            run.state.pending_coord_reconcile = None
            save_state(run.state, run.main_repo)
        if land:
            seen["foreign"] = land_foreign_commit(mission.repo, mission.coord_branch, healed, "foreign-heal-window")

    monkeypatch.setattr(executor, "_heal_pending_coord_reconcile", heal)
    return seen


def test_foreign_commit_inside_a_partial_heal_refuses_the_claim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    mission, post = _heal_mission(tmp_path, monkeypatch, "01M8030Z")
    capsys.readouterr()
    seen = _heal_stand_in(monkeypatch, mission, clears_marker=False, land=True)
    observed = _observe_claim(monkeypatch, mission.coord_branch, mission.repo)
    _force_gate_fail(monkeypatch)

    with pytest.raises(typer.Exit) as excinfo:
        _consolidate(mission, monkeypatch)

    output = " ".join(capsys.readouterr().out.split())
    foreign = seen["foreign"]
    assert git(mission.repo, "rev-parse", f"{seen['step_tip']}^") == post, "precondition: the heal started at the record's effective post"
    _assert_refused_and_kept(mission, mission.coord_branch, foreign, observed, excinfo, output)


def test_completed_heal_positive_control_re_anchors_the_coordination_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A heal that cleared its marker settles the branch (unchanged): the rollback leaves it at the healed tip."""
    mission, _post = _heal_mission(tmp_path, monkeypatch, "01M8031A")
    capsys.readouterr()
    seen = _heal_stand_in(monkeypatch, mission, clears_marker=True, land=False)
    observed = _observe_claim(monkeypatch, mission.coord_branch, mission.repo)
    _force_gate_fail(monkeypatch)

    with pytest.raises(typer.Exit):
        _consolidate(mission, monkeypatch)

    output = " ".join(capsys.readouterr().out.split())
    assert _CODE_LINE not in output and "Reconciliation FAILED" in output, output
    assert mission.coord_branch not in observed.own_moves, f"a completed heal is settled, never an own move: {observed.own_moves}"
    assert branch_tip(mission.repo, mission.coord_branch) == seen["step_tip"], f"the healed tip is the new restore target. output={output}"
