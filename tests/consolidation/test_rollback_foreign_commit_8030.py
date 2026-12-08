"""#8030: a foreign commit inside a recorded phase survives every rollback door (red first).

A commit another writer lands on a run-movable branch after this run's LAST compare-and-swap
advance of it inside a phase, and before that phase's recorder, is recorded as this run's own
post tip (``rollback._phase_exit_tips`` never consults the persisted intent chain), so the single
rollback door (``rollback_to_snapshot``) restores over it. The injection
(:mod:`tests.terminus.foreign_commit_injection`) wraps the recorder and asserts its own
precondition (squad S4) before it lands ``F``.

Every door (gate FAIL, gate REFUSE, squash-projection refusal, exception, interrupt, and
``--abort`` after a kill in the next phase) is driven for the target and for the coordination
branch; the gate FAIL door also for the LANES Mission branch. Each door has a positive control
on the same fixture with the injection in no-op mode: the door restores the branch, and the
recorded post tip was the run's own tip.

These defect cases are RED on the planning base (``02df9a69``) by design (charter ATDD-first,
Standing Order #4): WP03 of mission ``rollback-never-overwrites-foreign-commit-01M9AFY1`` turns
them green. Real git throughout; the only patches are the injection, the forced verdict or
failure that opens the door, and (for ``--abort``) the kill.

The in-process doors are not asserted to offer ``--release-branch``: on the base, the door's
``NOT restored`` next step (``rollback._not_restored_step``) names it only for ``--abort``, and
the plan adds no operator surface. The ``--abort`` case asserts it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
import typer

from specify_cli.consolidation import executor, phase_gate
from specify_cli.consolidation.bookkeeping_projection import ProjectedPathReason
from specify_cli.consolidation.reconciliation import Divergence, MergeOutcomeVerifier, VerifyResult
from specify_cli.consolidation.state import get_state_path
from tests.terminus.conftest import _SRC, CoordMission, build_coord_mission, run_terminus
from tests.terminus.foreign_commit_injection import (
    ForeignCommitInjection,
    assert_foreign_kept,
    assert_record_kept,
    assert_restored_to,
    branch_tip,
    install_foreign_commit,
)
from tests.terminus.lanes_fixture import build_lanes_mission
from tests.terminus.rollback_harness import flat

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_REPORT_HEADER = "Rollback to the pre-consolidation snapshot"
_GATE = "_phase_reconcile_before_teardown"
_KILLED = 137
_LANE_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class _Kind:
    """One injection point: the topology, the branch kind and the last recorded phase that moves that branch."""

    topology: str
    branch: str  # "target" or "coord" (the coordination branch, or the LANES Mission branch)
    phase: str

    @property
    def id(self) -> str:
        return f"{self.topology}-{self.branch}"


_LANES_TARGET = _Kind("lanes", "target", "_phase_commit_and_assert")
_COORD_TARGET = _Kind("coord", "target", "_phase_commit_and_assert")
_COORD_COORD = _Kind("coord", "coord", "_phase_record_done_and_project")
_LANES_MISSION = _Kind("lanes", "coord", "_phase_bake_and_pre_target_done")

_DOOR_KINDS = (_LANES_TARGET, _COORD_COORD)


def _build(topology: str, tmp_path: Path, mid8: str) -> CoordMission:
    if topology == "lanes":
        return build_lanes_mission(tmp_path, wps=("WP01", "WP02"), target_branch="develop", mid8=mid8)
    return build_coord_mission(tmp_path, wps=("WP01", "WP02"), mid8=mid8)


def _branch(mission: CoordMission, kind: _Kind) -> str:
    return mission.target_branch if kind.branch == "target" else mission.coord_branch


def _consolidate(mission: CoordMission, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(mission.home))
    monkeypatch.chdir(mission.repo)
    executor._run_lane_based_consolidation(mission.repo, mission.slug, push=False, delete_branch=None, remove_worktree=None, assume_yes=True)


def _setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: _Kind, mid8: str, *, land: bool) -> tuple[CoordMission, str, str, ForeignCommitInjection]:
    mission = _build(kind.topology, tmp_path, mid8)
    branch = _branch(mission, kind)
    pre = branch_tip(mission.repo, branch)
    assert pre is not None, f"fixture: {branch} must exist"
    handle = install_foreign_commit(monkeypatch, mission.repo, branch=branch, phase=kind.phase, land=land)
    return mission, branch, pre, handle


# ------------------------------------------------------------------ door openers


def _force_gate_fail(monkeypatch: pytest.MonkeyPatch) -> str:
    failed = VerifyResult.failed(Divergence(missing_approved=(("WP01", "a" * 40),)))
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: failed)
    return "Reconciliation FAILED"


def _force_gate_refuse(monkeypatch: pytest.MonkeyPatch) -> str:
    refused = VerifyResult.refused("planted refusal: #8030 door fixture")
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: refused)
    return "planted refusal: #8030 door fixture"


def _force_projection_refusal(monkeypatch: pytest.MonkeyPatch) -> str:
    """The gate PASSes, then the real squash-projection refusal renders for one projected path that did not land."""
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: VerifyResult.passed())
    path = "kitty-specs/planted/issue-matrix.json"
    monkeypatch.setattr(phase_gate, "_squash_projected_paths_or_refuse", lambda run, checkpoint_sha, coord_ref: (path,))
    monkeypatch.setattr(phase_gate, "unlanded_projected_paths", lambda **_kwargs: [(path, ProjectedPathReason.CONTENT_DIFFERS)])
    return "SQUASH_PROJECTION_NOT_LANDED"


_GATE_DOORS: dict[str, Callable[[pytest.MonkeyPatch], str]] = {
    "gate-fail": _force_gate_fail,
    "gate-refuse": _force_gate_refuse,
    "projection-refusal": _force_projection_refusal,
}


def _raise_at_gate(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    """A later step (the gate phase, inside the door span) raises before it does anything."""

    def failing(run: object) -> None:
        raise error

    monkeypatch.setattr(executor, _GATE, failing)


def _drive_door(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], expected: type[BaseException]) -> str:
    with pytest.raises(expected) as excinfo:
        _consolidate(mission, monkeypatch)
    if isinstance(excinfo.value, typer.Exit):
        assert excinfo.value.exit_code == 1, "the door must re-raise the non-zero exit"
    output = " ".join(capsys.readouterr().out.split())
    assert _REPORT_HEADER in output, f"precondition: the single rollback door must have run. output={output}"
    return output


def _assert_kept(mission: CoordMission, branch: str, handle: ForeignCommitInjection, output: str) -> None:
    handle.assert_precondition()
    assert_foreign_kept(mission.repo, branch, handle, output)
    assert_record_kept(mission.repo, mission.mission_id, branch, handle.foreign)


def _assert_control(mission: CoordMission, branch: str, pre: str, handle: ForeignCommitInjection, output: str) -> None:
    handle.assert_precondition()
    assert handle.recorded_post == handle.run_tip, f"the recorder must record the run's own tip {handle.run_tip}, got {handle.recorded_post}"
    assert_restored_to(mission.repo, branch, pre, output)


# ------------------------------------------------------------------ gate FAIL / REFUSE / projection refusal

_GATE_CASES = [
    ("gate-fail", _LANES_TARGET, "01M8030A"),
    ("gate-fail", _COORD_TARGET, "01M8030B"),
    ("gate-fail", _COORD_COORD, "01M8030C"),
    ("gate-fail", _LANES_MISSION, "01M8030D"),
    ("gate-refuse", _LANES_TARGET, "01M8030E"),
    ("gate-refuse", _COORD_COORD, "01M8030F"),
    ("projection-refusal", _COORD_TARGET, "01M8030G"),
    ("projection-refusal", _COORD_COORD, "01M8030H"),
]


@pytest.mark.parametrize(("door", "kind", "mid8"), _GATE_CASES, ids=[f"{door}-{kind.id}" for door, kind, _ in _GATE_CASES])
def test_gate_door_keeps_a_foreign_commit_landed_after_the_runs_last_advance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], door: str, kind: _Kind, mid8: str
) -> None:
    mission, branch, _pre, handle = _setup(tmp_path, monkeypatch, kind, mid8, land=True)
    marker = _GATE_DOORS[door](monkeypatch)

    output = _drive_door(mission, monkeypatch, capsys, typer.Exit)

    assert marker in output, f"precondition: the {door} door must have opened. output={output}"
    _assert_kept(mission, branch, handle, output)


_GATE_CONTROLS = [
    ("gate-fail", _LANES_TARGET, "01M8030J"),
    ("gate-fail", _COORD_COORD, "01M8030K"),
    ("gate-refuse", _LANES_TARGET, "01M8030M"),
    ("projection-refusal", _COORD_TARGET, "01M8030N"),
]


@pytest.mark.parametrize(("door", "kind", "mid8"), _GATE_CONTROLS, ids=[f"{door}-{kind.id}" for door, kind, _ in _GATE_CONTROLS])
def test_gate_door_positive_control_restores_the_runs_own_move(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], door: str, kind: _Kind, mid8: str
) -> None:
    mission, branch, pre, handle = _setup(tmp_path, monkeypatch, kind, mid8, land=False)
    marker = _GATE_DOORS[door](monkeypatch)

    output = _drive_door(mission, monkeypatch, capsys, typer.Exit)

    assert marker in output, f"precondition: the {door} door must have opened. output={output}"
    _assert_control(mission, branch, pre, handle, output)


# ------------------------------------------------------------------ exception / interrupt

_RAISES: dict[str, Callable[[], BaseException]] = {"exception": lambda: RuntimeError("planted"), "interrupt": KeyboardInterrupt}
_RAISE_CASES = [
    ("exception", _LANES_TARGET, "01M8030P"),
    ("exception", _COORD_COORD, "01M8030Q"),
    ("interrupt", _LANES_TARGET, "01M8030R"),
    ("interrupt", _COORD_COORD, "01M8030S"),
]


@pytest.mark.parametrize(("door", "kind", "mid8"), _RAISE_CASES, ids=[f"{door}-{kind.id}" for door, kind, _ in _RAISE_CASES])
def test_exception_or_interrupt_door_keeps_a_foreign_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], door: str, kind: _Kind, mid8: str
) -> None:
    mission, branch, _pre, handle = _setup(tmp_path, monkeypatch, kind, mid8, land=True)
    error = _RAISES[door]()
    _raise_at_gate(monkeypatch, error)

    output = _drive_door(mission, monkeypatch, capsys, type(error))

    _assert_kept(mission, branch, handle, output)


@pytest.mark.parametrize("door", list(_RAISES))
def test_exception_or_interrupt_door_positive_control(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], door: str) -> None:
    mission, branch, pre, handle = _setup(tmp_path, monkeypatch, _LANES_TARGET, "01M8030T" if door == "exception" else "01M8030V", land=False)
    error = _RAISES[door]()
    _raise_at_gate(monkeypatch, error)

    output = _drive_door(mission, monkeypatch, capsys, type(error))

    _assert_control(mission, branch, pre, handle, output)


# ------------------------------------------------------------------ --abort after a kill in the next phase

# The REAL CLI in a subprocess: F lands at the exit of ``phase`` (its recorder records it on the
# base), then the process dies with ``os._exit(137)`` at the start of the NEXT phase, before any
# rollback door runs. The injection handle is printed first so the test can check its precondition.
_KILL_RUNNER = """
import os, sys
from pathlib import Path

import pytest
import specify_cli
from specify_cli.consolidation import executor
from tests.terminus.foreign_commit_injection import install_foreign_commit

repo, branch, phase, kill_phase, land = sys.argv[1:6]
handle = install_foreign_commit(pytest.MonkeyPatch(), Path(repo), branch=branch, phase=phase, land=land == "1")

def _die(*_args, **_kwargs):
    print("INJECTION " + handle.as_json(), flush=True)
    os._exit(137)

setattr(executor, kill_phase, _die)
sys.argv = ["spec-kitty", *sys.argv[6:]]
specify_cli.main()
"""

#: (injection kind, the phase whose recorder records F, the next phase the kill lands in)
_ABORT_CASES = [
    (_Kind("lanes", "target", "_phase_mission_to_target"), "_phase_capture_and_baseline", "01M8030W"),
    (_Kind("coord", "coord", "_phase_bake_and_pre_target_done"), "_phase_mission_to_target", "01M8030X"),
]


def _killed_run(mission: CoordMission, branch: str, kind: _Kind, kill_phase: str, *, land: bool) -> ForeignCommitInjection:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join((str(_SRC), str(_LANE_ROOT)))
    env["HOME"] = str(mission.home)
    env["SPEC_KITTY_NO_UPGRADE_CHECK"] = "1"
    env.pop("VIRTUAL_ENV", None)
    args = [str(mission.repo), branch, kind.phase, kill_phase, "1" if land else "0", "consolidate", "--mission", mission.slug, "--yes"]
    result = subprocess.run([sys.executable, "-c", _KILL_RUNNER, *args], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=300)
    assert result.returncode == _KILLED, f"fixture: the run must be killed at {kill_phase}. output={flat(result)}"
    lock = mission.repo / ".kittify" / "runtime" / "merge" / "__global_merge__" / "lock"
    assert lock.is_file(), "fixture: the killed run left its lock behind"
    lock.unlink()  # the operator removes a dead run's lock, as MergeLockError says
    return ForeignCommitInjection.from_output(result.stdout)


def _abort(mission: CoordMission) -> subprocess.CompletedProcess[str]:
    return run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])


@pytest.mark.parametrize(("kind", "kill_phase", "mid8"), _ABORT_CASES, ids=[kind.id for kind, _, _ in _ABORT_CASES])
def test_abort_after_a_kill_keeps_a_foreign_commit_recorded_in_the_previous_phase(tmp_path: Path, kind: _Kind, kill_phase: str, mid8: str) -> None:
    mission = _build(kind.topology, tmp_path, mid8)
    branch = _branch(mission, kind)
    handle = _killed_run(mission, branch, kind, kill_phase, land=True)
    handle.assert_precondition()
    assert branch_tip(mission.repo, branch) == handle.foreign, "fixture: F is the branch tip when the run dies"

    result = _abort(mission)

    output = flat(result)
    assert_foreign_kept(mission.repo, branch, handle, output)
    assert result.returncode == 1, f"--abort must not succeed over a foreign commit. output={output}"
    assert f"--release-branch {branch}" in output, f"--abort must offer the release route. output={output}"
    assert_record_kept(mission.repo, mission.mission_id, branch, handle.foreign)


def test_abort_after_a_kill_positive_control_restores_the_runs_own_move(tmp_path: Path) -> None:
    kind, kill_phase, _ = _ABORT_CASES[0]
    mission = _build(kind.topology, tmp_path, "01M8030Y")
    branch = _branch(mission, kind)
    pre = branch_tip(mission.repo, branch)
    assert pre is not None
    handle = _killed_run(mission, branch, kind, kill_phase, land=False)
    handle.assert_precondition()
    assert handle.recorded_post == handle.run_tip, f"the recorder must record the run's own tip {handle.run_tip}, got {handle.recorded_post}"

    result = _abort(mission)

    output = flat(result)
    assert result.returncode == 0, f"--abort must restore the run's own move. output={output}"
    assert_restored_to(mission.repo, branch, pre, output)
    assert not get_state_path(mission.repo, mission.mission_id).exists(), "a full restore clears the record"
