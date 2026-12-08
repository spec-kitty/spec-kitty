"""#8030 WP03: the phase recorder records only a tip this run's intent chain proves.

``rollback.intent_chain_proves`` is the ONE proof that a run-movable tip is this run's
own: the persisted advance-intent chain ``[base, new1, new2, ...]`` starts at the tip the
record expects and names the live tip as one of this run's writes. The phase recorder
(``rollback.record_post_mutation_tips`` from ``run_state._records_post_mutation_tips``)
requires it on top of the FR-011 taint check, and the kill-window adoption
(``rollback._effective_post``) uses the same predicate.

Unit cases use a real temp git repo (``tests.consolidation.test_rollback_authority.make_env``);
the end-to-end cases drive the real executor on the terminus fixtures and open the gate-FAIL
rollback door after a foreign commit landed inside a recorded phase that never moves the
branch (an empty chain proves nothing, so the foreign tip is not recorded).
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import typer

from specify_cli.consolidation import executor, rollback, run_state
from specify_cli.consolidation.reconciliation import Divergence, MergeOutcomeVerifier, VerifyResult
from specify_cli.consolidation.state import ConsolidationState, load_state
from specify_cli.git.ref_advance import RefResyncError
from tests.consolidation.test_executor_rollback_wiring import _begin, _run_commit_on
from tests.consolidation.test_rollback_authority import _MISSION_BRANCH, _TARGET, _commit_on, _rev, make_env
from tests.terminus.conftest import CoordMission, build_coord_mission
from tests.terminus.foreign_commit_injection import _recording_phase, assert_record_kept, branch_tip, git, land_foreign_commit, not_restored_moved_pattern
from tests.terminus.lanes_fixture import build_lanes_mission

pytestmark = [pytest.mark.git_repo]

_SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
_BASE, _A, _B, _F = "b" * 40, "a" * 40, "c" * 40, "f" * 40


# ------------------------------------------------------------------ the predicate


@pytest.mark.parametrize(
    ("chain", "base", "live", "proves"),
    [
        (None, _BASE, _A, False),
        ([], _BASE, _A, False),
        ([_BASE, _A], _F, _A, False),  # base mismatch: the chain does not start at the expected tip
        ([_BASE, _A], _BASE, _BASE, False),  # live == base is not a write of this run
        ([_BASE, _A, _B], _BASE, _A, True),  # an intermediate write (a partial advance)
        ([_BASE, _A, _B], _BASE, _B, True),
        ([_BASE, _A], _BASE, _F, False),  # live not in the chain: a foreign tip
        ([_BASE, _A], None, _A, False),
        ([_BASE, _A], _BASE, None, False),
    ],
    ids=["none", "empty", "base-mismatch", "live-is-base", "intermediate", "last", "foreign-live", "no-base", "no-live"],
)
@pytest.mark.fast
def test_intent_chain_proves_truth_table(chain: list[str] | None, base: str | None, live: str | None, proves: bool) -> None:
    assert rollback.intent_chain_proves(chain, base, live) is proves


@pytest.mark.fast
def test_intent_chain_proves_is_exported_for_the_step_window() -> None:
    assert "intent_chain_proves" in rollback.__all__


# ------------------------------------------------------------------ the one chain-building rule


_C, _D = "d" * 40, "e" * 40


@pytest.mark.parametrize(
    ("chain", "old", "new", "expected"),
    [
        (None, _BASE, _A, [_BASE, _A]),  # no chain: a new one starts
        ([], _BASE, _A, [_BASE, _A]),
        ([_BASE, _A], _A, _B, [_BASE, _A, _B]),  # from the last entry: extend
        ([_BASE, _A, _B], _A, _C, [_BASE, _A, _C]),  # from an earlier entry: drop the phantom tail _B
        ([_BASE, _A, _B], _BASE, _C, [_BASE, _C]),  # from the base: the whole tail was phantom
        ([_BASE, _A], _F, _C, [_F, _C]),  # from a SHA the chain never named: restart (a foreign tip)
        ([_BASE, _A, _BASE, _B], _BASE, _D, [_BASE, _A, _BASE, _D]),  # the LAST matching entry wins
    ],
    ids=["none", "empty", "extend", "drop-phantom-tail", "drop-whole-tail", "restart", "last-match"],
)
@pytest.mark.fast
def test_extend_intent_chain_truth_table(chain: list[str] | None, old: str, new: str, expected: list[str]) -> None:
    before = list(chain) if chain is not None else None
    assert rollback.extend_intent_chain(chain, old, new) == expected
    assert chain == before, "the helper is pure: it never mutates its input"


@pytest.mark.fast
@pytest.mark.parametrize(("spelling", "name"), [("refs/heads/main", "main"), ("main", "main"), ("kitty/mission-x", "kitty/mission-x")])
def test_intent_branch_name_normalises_the_long_spelling(spelling: str, name: str) -> None:
    assert rollback.intent_branch_name(spelling) == name


@pytest.mark.fast
def test_step_chains_use_the_same_rule_as_the_persisted_intents() -> None:
    """The step-scoped chains (``executor._chains_from_reports``) drop a phantom tail like the persisted ones."""
    reports = [(f"refs/heads/{_TARGET}", _BASE, _A), (_TARGET, _A, _B), (_TARGET, _A, _C)]
    assert executor._chains_from_reports(reports) == {_TARGET: [_BASE, _A, _C]}


@pytest.mark.fast
def test_a_failed_cas_between_two_honest_advances_is_still_proven_and_restored(tmp_path: Path) -> None:
    """A best-effort write noted its intent but its compare-and-swap never landed (error swallowed).

    The next honest advance starts from the real tip, an earlier chain entry, so the phantom tail is
    dropped and the chain still starts at the expected tip: the phase records the move and a
    rollback restores it.
    """
    env = make_env(tmp_path)
    run = _begin(env)
    pre = _rev(env.repo, _TARGET)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        ours = _run_commit_on(env, _TARGET, "own-1")
        rollback.note_advance_intent(env.repo, env.state, _TARGET, ours, _B)  # its update-ref failed; ref not moved
        assert _rev(env.repo, _TARGET) == ours, "fixture: the phantom intent never moved the ref"
        _run_commit_on(env, _TARGET, "own-2")
        assert env.state.advance_intents[_TARGET][0] == pre, "the chain still starts at the expected tip"

    phase(run)

    assert env.state.post_mutation_refs.get(_TARGET) == _rev(env.repo, _TARGET), "the honest advance is proven and recorded"
    report = rollback.rollback_to_snapshot(env.repo, env.state, target_branch=_TARGET)
    target = next(o for o in report.outcomes if o.branch == _TARGET)
    assert target.kind is rollback.BranchOutcomeKind.RESTORED and _rev(env.repo, _TARGET) == pre


# ------------------------------------------------------------------ the recorder


@pytest.mark.fast
def test_proven_move_is_recorded_and_its_chain_spent(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        _run_commit_on(env, _TARGET, "own")

    phase(run)

    assert env.state.post_mutation_refs == {_TARGET: _rev(env.repo, _TARGET)}
    assert _TARGET not in env.state.advance_intents


@pytest.mark.fast
def test_unproven_move_is_not_recorded_and_its_chain_is_cleared(tmp_path: Path) -> None:
    """A foreign commit after this run's last advance, inside the phase: the live tip is not in the chain."""
    env = make_env(tmp_path)
    _begin(env)
    entry, expected = rollback.movable_branch_tips(env.repo, env.state), rollback.expected_tips(env.state)
    ours = _run_commit_on(env, _TARGET, "own")
    foreign = _commit_on(env.repo, _TARGET, "foreign-after-our-advance")

    unproven = rollback.record_post_mutation_tips(env.repo, env.state, entry_tips=entry, expected_tips=expected)

    assert unproven == (_TARGET,), "the unproven moved branch is reported to the caller"
    assert _TARGET not in env.state.post_mutation_refs, f"the foreign tip {foreign} must never be recorded (ours {ours})"
    persisted = load_state(env.repo, "M1")
    assert persisted is not None and _TARGET not in persisted.advance_intents, "the chain is spent, recorded or not"
    report = rollback.rollback_to_snapshot(env.repo, env.state, target_branch=_TARGET)
    target = next(o for o in report.outcomes if o.branch == _TARGET)
    assert target.kind is rollback.BranchOutcomeKind.NOT_RESTORED and _rev(env.repo, _TARGET) == foreign


@pytest.mark.fast
def test_foreign_move_of_a_branch_the_phase_never_advances_is_not_recorded(tmp_path: Path) -> None:
    """The phase moves the Mission branch only; a foreign commit on the target has an empty chain."""
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        _run_commit_on(env, _MISSION_BRANCH, "own-mission-advance")
        _commit_on(env.repo, _TARGET, "foreign-on-the-target")

    phase(run)

    assert set(env.state.post_mutation_refs) == {_MISSION_BRANCH}, "only the proven Mission-branch move is recorded"


@pytest.mark.fast
def test_tainted_entry_is_not_recorded_even_when_the_chain_proves_the_tip(tmp_path: Path) -> None:
    """S13: the FR-011 taint check stays an independent conjunct of the proof."""
    env = make_env(tmp_path)
    _begin(env)
    entry = rollback.movable_branch_tips(env.repo, env.state)
    _run_commit_on(env, _TARGET, "own")
    tainted_expected = {**rollback.expected_tips(env.state), _TARGET: _F}  # the record expected another entry tip

    unproven = rollback.record_post_mutation_tips(env.repo, env.state, entry_tips=entry, expected_tips=tainted_expected)

    assert unproven == (_TARGET,) and _TARGET not in env.state.post_mutation_refs


@pytest.mark.fast
def test_resync_failure_after_a_proven_advance_is_recorded(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        _run_commit_on(env, _TARGET, "own")
        raise RefResyncError("advanced but failed to resync the checkout")

    with pytest.raises(RefResyncError):
        phase(run)

    assert env.state.post_mutation_refs.get(_TARGET) == _rev(env.repo, _TARGET)


@pytest.mark.fast
def test_an_advance_on_top_of_a_foreign_tip_restarts_the_chain_and_is_not_recorded(tmp_path: Path) -> None:
    """Our next advance on top of a foreign commit starts ``[F, x]``: unproven, so restoring would discard F."""
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        _run_commit_on(env, _TARGET, "own-1")
        foreign = _commit_on(env.repo, _TARGET, "foreign-in-between")
        _run_commit_on(env, _TARGET, "own-2")
        assert env.state.advance_intents[_TARGET][0] == foreign, "fixture: the chain restarted at the foreign tip"

    phase(run)

    assert _TARGET not in env.state.post_mutation_refs


@pytest.mark.fast
def test_partial_advance_then_raise_records_the_proven_intermediate_tip(tmp_path: Path) -> None:
    """An intent persisted for a second advance that never happened still proves the first advance's tip."""
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def phase(r: Any) -> None:
        ours = _run_commit_on(env, _TARGET, "own")
        rollback.note_advance_intent(env.repo, env.state, _TARGET, ours, _B)  # killed before its compare-and-swap
        raise RuntimeError("phase failed between the intent and the advance")

    with pytest.raises(RuntimeError):
        phase(run)

    assert env.state.post_mutation_refs.get(_TARGET) == _rev(env.repo, _TARGET)


@pytest.mark.fast
def test_outer_phase_advance_after_a_nested_recorded_move_is_proven(tmp_path: Path) -> None:
    """S1: the outer recorder proves against the record's expected tip at its EXIT (the inner's recorded tip)."""
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def inner(r: Any) -> None:
        _run_commit_on(env, _TARGET, "inner")

    @run_state._records_post_mutation_tips
    def outer(r: Any) -> None:
        inner(r)
        _run_commit_on(env, _TARGET, "outer")

    outer(run)

    assert env.state.post_mutation_refs[_TARGET] == _rev(env.repo, _TARGET)


@pytest.mark.fast
def test_nested_recorder_moving_a_branch_the_outer_phase_advanced_fails_closed(tmp_path: Path) -> None:
    """Pin the residual: outer advance, nested recorder moves the same branch, outer advance again.

    The nested recorder enters at a tip the record did not expect (tainted), so it records nothing
    and spends the chain; the outer phase's later advance then starts a chain at a tip that is not
    the record's expected one. Nothing is recorded and a rollback reports the branch NOT restored,
    keeping it where the run left it: fail closed, never restored over.
    """
    env = make_env(tmp_path)
    run = _begin(env)

    @run_state._records_post_mutation_tips
    def inner(r: Any) -> None:
        _run_commit_on(env, _TARGET, "inner")

    @run_state._records_post_mutation_tips
    def outer(r: Any) -> None:
        _run_commit_on(env, _TARGET, "outer-1")
        inner(r)
        _run_commit_on(env, _TARGET, "outer-2")

    outer(run)

    live = _rev(env.repo, _TARGET)
    assert _TARGET not in env.state.post_mutation_refs, "neither recorder can prove the outer phase's last tip"
    assert _TARGET not in env.state.advance_intents
    report = rollback.rollback_to_snapshot(env.repo, env.state, target_branch=_TARGET)
    target = next(o for o in report.outcomes if o.branch == _TARGET)
    assert target.kind is rollback.BranchOutcomeKind.NOT_RESTORED and _rev(env.repo, _TARGET) == live


@pytest.mark.fast
def test_entry_tips_without_expected_tips_is_refused(tmp_path: Path) -> None:
    """S7: no unchecked recording path for a phase recorder."""
    env = make_env(tmp_path)
    _begin(env)
    with pytest.raises(ValueError, match="expected_tips"):
        rollback.record_post_mutation_tips(env.repo, env.state, entry_tips=rollback.movable_branch_tips(env.repo, env.state))


@pytest.mark.fast
def test_note_advance_intent_normalises_a_long_branch_spelling(tmp_path: Path) -> None:
    """S8: ``refs/heads/<b>`` is the same run-movable branch, never silently dropped."""
    env = make_env(tmp_path)
    _begin(env)
    old = _rev(env.repo, _TARGET)

    rollback.note_advance_intent(env.repo, env.state, f"refs/heads/{_TARGET}", old, _A)

    persisted = load_state(env.repo, "M1")
    assert persisted is not None and persisted.advance_intents == {_TARGET: [old, _A]}


@pytest.mark.fast
def test_note_advance_intent_still_ignores_a_lane_branch(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    _begin(env)
    lane = env.lane_branches[0]

    rollback.note_advance_intent(env.repo, env.state, f"refs/heads/{lane}", _rev(env.repo, lane), _A)

    assert env.state.advance_intents == {}


@pytest.mark.fast
def test_kill_window_adoption_is_unchanged(tmp_path: Path) -> None:
    """``_effective_post`` adopts a tip a chain ``[expected, n]`` proves (an advance killed before its recorder)."""
    env = make_env(tmp_path)
    _begin(env)
    expected = rollback.expected_tips(env.state)[_TARGET]
    landed = _run_commit_on(env, _TARGET, "killed-before-the-recorder")

    assert rollback._effective_post(env.state, _TARGET, landed) == landed
    assert rollback.rollback_would_restore(env.state, _TARGET, landed)
    assert env.state.advance_intents[_TARGET] == [expected, landed]
    assert rollback._effective_post(env.state, _TARGET, _F) is None, "an unproven tip is never adopted"


# ------------------------------------------------------------------ S7: no unchecked production path


def _recorder_calls(tree: ast.AST) -> list[ast.Call]:
    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
        if name == "record_post_mutation_tips":
            calls.append(node)
    return calls


#: Production call sites allowed to use the unchecked whole-record path. Empty by design.
_ALLOWLIST: frozenset[str] = frozenset()


@pytest.mark.fast
def test_every_production_recorder_call_passes_entry_and_expected_tips() -> None:
    offenders: list[str] = []
    seen = 0
    for path in sorted(_SRC_ROOT.rglob("*.py")):
        for call in _recorder_calls(ast.parse(path.read_text(encoding="utf-8"))):
            seen += 1
            site = f"{path.relative_to(_SRC_ROOT)}:{call.lineno}"
            if not _passes_both_tips(call) and site not in _ALLOWLIST:
                offenders.append(site)
    assert seen >= 2, f"floor: the phase recorder's call sites must be found (saw {seen})"
    assert not offenders, f"record_post_mutation_tips without non-None entry_tips= and expected_tips= records unproven tips: {offenders}"


def _passes_both_tips(call: ast.Call) -> bool:
    """Both keywords are passed, and neither is the literal ``None`` (which would select the unchecked path)."""
    values = {kw.arg: kw.value for kw in call.keywords}
    required = ("entry_tips", "expected_tips")
    return all(name in values and not (isinstance(values[name], ast.Constant) and values[name].value is None) for name in required)


@pytest.mark.fast
@pytest.mark.parametrize(
    ("source", "passes"),
    [
        ("record_post_mutation_tips(r, s, entry_tips=e, expected_tips=x)", True),
        ("rollback.record_post_mutation_tips(r, s, entry_tips=e, expected_tips=x)", True),
        ("record_post_mutation_tips(r, s)", False),
        ("record_post_mutation_tips(r, s, entry_tips=e)", False),
        ("record_post_mutation_tips(r, s, entry_tips=None, expected_tips=x)", False),
        ("record_post_mutation_tips(r, s, entry_tips=e, expected_tips=None)", False),
    ],
    ids=["both", "attribute", "neither", "entry-only", "entry-none", "expected-none"],
)
def test_recorder_call_pin_rejects_missing_and_none_tips(source: str, passes: bool) -> None:
    calls = _recorder_calls(ast.parse(source))
    assert len(calls) == 1 and _passes_both_tips(calls[0]) is passes


# ------------------------------------------------------------------ end to end: a phase that never moves the branch


@dataclass
class _UnmovedInjection:
    """Land ``F`` on ``branch`` at the exit of ``phase``, a recorded phase that never moved it."""

    branch: str
    phase: str
    land: bool
    fired: bool = False
    run_tip: str | None = None
    foreign: str | None = None
    failures: list[str] = field(default_factory=list)

    def assert_precondition(self) -> None:
        assert self.fired, f"fixture: the recorder of {self.phase} never ran"
        assert not self.failures, f"fixture: injection precondition failed: {self.failures}"


def _install_unmoved(monkeypatch: pytest.MonkeyPatch, repo: Path, *, branch: str, phase: str, land: bool) -> _UnmovedInjection:
    handle = _UnmovedInjection(branch=branch, phase=phase, land=land)
    original = rollback.record_post_mutation_tips

    def recorder(
        repo_root: Path, state: ConsolidationState, *, entry_tips: Mapping[str, str | None] | None = None, expected_tips: Mapping[str, str] | None = None
    ) -> tuple[str, ...]:
        if not handle.fired and entry_tips is not None and _recording_phase(sys._getframe(1)) == phase:
            handle.fired = True
            live = branch_tip(repo_root, branch)
            handle.run_tip = live
            if live is None or live != entry_tips.get(branch):
                handle.failures.append(f"{branch} moved during {phase} ({entry_tips.get(branch)} -> {live}); this case needs an unmoved branch")
            if state.advance_intents.get(branch):
                handle.failures.append(f"{branch} has an intent chain {state.advance_intents.get(branch)}")
            if land and live is not None and not handle.failures:
                handle.foreign = land_foreign_commit(repo_root, branch, live, "foreign-unmoved")
        return original(repo_root, state, entry_tips=entry_tips, expected_tips=expected_tips)

    monkeypatch.setattr(rollback, "record_post_mutation_tips", recorder)
    return handle


def _consolidate_with_gate_fail(mission: CoordMission, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> str:
    failed = VerifyResult.failed(Divergence(missing_approved=(("WP01", "a" * 40),)))
    monkeypatch.setattr(MergeOutcomeVerifier, "verify", lambda self, target_ref, claim: failed)
    monkeypatch.setenv("HOME", str(mission.home))
    monkeypatch.chdir(mission.repo)
    with pytest.raises(typer.Exit) as excinfo:
        executor._run_lane_based_consolidation(mission.repo, mission.slug, push=False, delete_branch=None, remove_worktree=None, assume_yes=True)
    output = " ".join(capsys.readouterr().out.split())
    assert excinfo.value.exit_code == 1 and "Rollback to the pre-consolidation snapshot" in output, f"precondition: the gate-FAIL door ran. output={output}"
    assert "Reconciliation FAILED" in output, f"precondition: the gate-FAIL door opened. output={output}"
    return output


@dataclass(frozen=True)
class _UnmovedCase:
    topology: str
    branch: str  # "target" or "coord" (coordination branch, or the LANES Mission branch)
    phase: str
    mid8: str


#: ``_phase_commit_and_assert`` is the last recorded phase before the gate and never moves the
#: coordination branch / LANES Mission branch; ``_phase_merge_lanes`` never moves the target.
_UNMOVED_CASES = [
    _UnmovedCase("lanes", "coord", "_phase_commit_and_assert", "01M8031A"),
    _UnmovedCase("coord", "coord", "_phase_commit_and_assert", "01M8031B"),
    _UnmovedCase("lanes", "target", "_phase_merge_lanes", "01M8031C"),
]


def _mission_for(case: _UnmovedCase, tmp_path: Path, mid8: str) -> tuple[CoordMission, str]:
    if case.topology == "lanes":
        mission = build_lanes_mission(tmp_path, wps=("WP01", "WP02"), target_branch="develop", mid8=mid8)
    else:
        mission = build_coord_mission(tmp_path, wps=("WP01", "WP02"), mid8=mid8)
    return mission, mission.target_branch if case.branch == "target" else mission.coord_branch


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    """``git merge-base --is-ancestor`` as a boolean (exit 0 yes, 1 no); any other exit is a fixture error."""
    probe = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, descendant], capture_output=True, text=True, check=False)
    assert probe.returncode in (0, 1), f"fixture: git merge-base failed: {probe.stderr}"
    return probe.returncode == 0


@pytest.mark.integration
@pytest.mark.parametrize("case", _UNMOVED_CASES, ids=[f"{c.topology}-{c.branch}-{c.phase}" for c in _UNMOVED_CASES])
def test_gate_fail_keeps_a_foreign_commit_landed_in_a_phase_that_never_moves_the_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: _UnmovedCase
) -> None:
    mission, branch = _mission_for(case, tmp_path, case.mid8)
    handle = _install_unmoved(monkeypatch, mission.repo, branch=branch, phase=case.phase, land=True)

    output = _consolidate_with_gate_fail(mission, monkeypatch, capsys)

    handle.assert_precondition()
    assert handle.foreign is not None
    live = branch_tip(mission.repo, branch)
    # A later phase may advance on top of F (the landing onto the target), so F must stay in the
    # branch's history; a non-raising probe keeps the failure message (git exits 1 when it is not).
    assert live is not None and _is_ancestor(mission.repo, handle.foreign, live), (
        f"#8030: the rollback restored {branch} over the foreign commit {handle.foreign} (tip is now {live}). output={output}"
    )
    assert git(mission.repo, "rev-parse", f"{handle.foreign}^") == handle.run_tip, "F's parent is the tip the phase left"
    assert re.search(not_restored_moved_pattern(branch), output), f"{branch} must be reported NOT restored. output={output}"
    assert_record_kept(mission.repo, mission.mission_id, branch, handle.foreign)


@pytest.mark.integration
def test_gate_fail_positive_control_for_a_phase_that_never_moves_the_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    case = _UNMOVED_CASES[0]
    mission, branch = _mission_for(case, tmp_path, "01M8031D")
    pre = branch_tip(mission.repo, branch)
    handle = _install_unmoved(monkeypatch, mission.repo, branch=branch, phase=case.phase, land=False)

    output = _consolidate_with_gate_fail(mission, monkeypatch, capsys)

    handle.assert_precondition()
    assert branch_tip(mission.repo, branch) == pre, f"the run's own moves of {branch} are restored. output={output}"
    assert f"NOT restored {branch} " not in output, output
