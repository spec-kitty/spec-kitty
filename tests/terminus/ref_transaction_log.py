"""Observe every branch update a real consolidation makes, and every advance intent it reports (#8030).

The in-span intent gate (``tests/consolidation/test_in_span_intent_gate_8030.py``) needs two
independent records of one run:

* what git actually did: a ``reference-transaction`` hook (git >= 2.28) installed in the fixture
  repository's shared hooks directory appends one line per ``committed`` ``refs/heads/*`` update,
  from every git process in every worktree of the repository;
* what the run said it would do: the rollback span's advance-intent sink
  (``executor._note_advance_intent``), wrapped before the run so the ``functools.partial`` the
  executor installs captures the wrapper.

Both streams share one clock: the hook's log length. A *mark* is the number of logged updates at a
point of the run, so a window ``(start, end)`` holds exactly the updates ``log[start:end]``. The
span window, each recorded phase's window (``run_state._records_post_mutation_tips``), the nested
recorder's window and the attestation window are all such pairs. Each reported intent carries the
mark at which it was reported (``reported_marks``), so the gate requires a report to PRECEDE the
update it explains (mark <= the update's ``seq``): a report made after the ref already moved is
what a writer that reports late would do, and it proves nothing.

A same-value write (``old == new``: a checkout or ``reset --hard`` rewriting the tip a branch
already holds) is logged by git but moves nothing, so it is never counted as a move.

Nothing here changes production behaviour: every wrapper calls the original and only reads.
"""

from __future__ import annotations

import functools
import shlex
import stat
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from specify_cli.consolidation import coord_strand, executor, phase_advance, phase_bookkeeping, rollback
from specify_cli.git import bookkeeping_commit
from specify_cli.git import ref_advance

ZERO_OID = "0" * 40
_HEADS = "refs/heads/"

#: Phases decorated with ``run_state._records_post_mutation_tips``, called by name from the executor span.
RECORDED_PHASES: tuple[str, ...] = (
    "_phase_retarget_record",
    "_phase_merge_lanes",
    "_phase_bake_and_pre_target_done",
    "_phase_mission_to_target",
    "_phase_record_done_and_project",
    "_phase_commit_and_assert",
)

# ``$1`` is the transaction state; stdin carries ``<old> <new> <ref>`` per update. A missing
# ``$1`` (never sent by git) must not abort the hook, hence the default expansion.
_HOOK = """#!/bin/sh
[ "${1:-}" = "committed" ] || exit 0
while read -r old new ref; do
  case "$ref" in
    refs/heads/*) printf '%s %s %s\\n' "$old" "$new" "$ref" >> {log} ;;
  esac
done
exit 0
"""


@dataclass(frozen=True)
class RefUpdate:
    """One committed branch update the hook saw, at position ``seq`` of the log."""

    seq: int
    branch: str
    old: str
    new: str

    @property
    def triple(self) -> tuple[str, str, str]:
        return (self.branch, self.old, self.new)

    @property
    def moves(self) -> bool:
        """False for a same-value write (a checkout or ``reset`` rewriting the tip it already holds)."""
        return self.old != self.new


def _hooks_dir(repo: Path) -> Path:
    out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"], capture_output=True, text=True, check=True).stdout.strip()
    path = Path(out)
    return path if path.is_absolute() else (repo / path)


def install_ref_transaction_log(repo: Path, log: Path) -> Path:
    """Install the recording ``reference-transaction`` hook in *repo*'s hooks dir; returns the hook path.

    The hooks dir is the one git itself resolves (``rev-parse --git-path hooks``), so a fixture's
    ``core.hooksPath`` is honoured and every linked worktree shares the hook. An existing hook of
    that name is refused rather than overwritten.
    """
    hooks = _hooks_dir(repo)
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "reference-transaction"
    if hook.exists():
        raise AssertionError(f"fixture repo already has a reference-transaction hook: {hook}")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.touch()
    hook.write_text(_HOOK.replace("{log}", shlex.quote(str(log))), encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return hook


def read_log(log: Path) -> list[RefUpdate]:
    """The logged updates in order; ``seq`` is the 0-based line index."""
    updates: list[RefUpdate] = []
    for seq, line in enumerate(log.read_text(encoding="utf-8").splitlines()):
        old, new, ref = line.split(" ", 2)
        updates.append(RefUpdate(seq=seq, branch=ref.removeprefix(_HEADS), old=old, new=new))
    return updates


def _mark(log: Path) -> int:
    with log.open("rb") as handle:
        return sum(1 for _ in handle)


Window = tuple[int, int]


@dataclass
class SpanObservation:
    """Everything one observed consolidation attempt reported and did."""

    log: Path
    reported: list[tuple[str, str, str]] = field(default_factory=list)
    #: The log mark at which each ``reported`` entry was reported (same index).
    reported_marks: list[int] = field(default_factory=list)
    span: Window | None = None
    phase_windows: dict[str, list[Window]] = field(default_factory=dict)
    nested_windows: list[Window] = field(default_factory=list)
    bookkeeping_commits: list[tuple[str, str, Window]] = field(default_factory=list)
    movable: list[str] = field(default_factory=list)

    def updates(self) -> list[RefUpdate]:
        return read_log(self.log)

    def span_updates(self, branches: Sequence[str]) -> list[RefUpdate]:
        """Committed updates of *branches* inside the span window."""
        if self.span is None:
            raise AssertionError("the rollback span never started: the scenario did not reach the door")
        start, end = self.span
        wanted = set(branches)
        return [u for u in self.updates() if start <= u.seq < end and u.branch in wanted and u.moves]


def unreported_moves(
    updates: Sequence[RefUpdate],
    reported: Sequence[tuple[str, str, str]],
    marks: Sequence[int] | None = None,
) -> list[RefUpdate]:
    """Every update with no matching reported ``(branch, old, new)``; a creation or deletion never matches.

    Each report is consumed once, so two identical moves need two reports. With ``marks`` (the log
    mark of each report, same index), a report matches only an update it PRECEDED (``mark <=
    update.seq``): a report made after the move is not a proof of it.
    """
    if marks is not None and len(marks) != len(reported):
        raise AssertionError(f"fixture: {len(reported)} reports but {len(marks)} marks")
    pool = [(triple, marks[index] if marks is not None else -1) for index, triple in enumerate(reported)]
    missing: list[RefUpdate] = []
    for update in updates:
        hit = next((entry for entry in pool if entry[0] == update.triple and entry[1] <= update.seq), None)
        if ZERO_OID not in (update.old, update.new) and hit is not None:
            pool.remove(hit)
            continue
        missing.append(update)
    return missing


def outside_windows(updates: Sequence[RefUpdate], windows: Sequence[Window]) -> list[RefUpdate]:
    """Updates whose position lies in no ``[start, end)`` window."""
    return [u for u in updates if not any(start <= u.seq < end for start, end in windows)]


def in_windows(updates: Sequence[RefUpdate], windows: Sequence[Window]) -> list[RefUpdate]:
    """Updates whose position lies in some ``[start, end)`` window."""
    return [u for u in updates if any(start <= u.seq < end for start, end in windows)]


def _windowed(log: Path, sink: list[Window], original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = _mark(log)
        try:
            return original(*args, **kwargs)
        finally:
            sink.append((start, _mark(log)))

    return wrapper


def _observe_span(monkeypatch: pytest.MonkeyPatch, obs: SpanObservation) -> None:
    """Mark the span: it opens at the first in-span step and closes when the gate step returns or raises."""
    last = executor._phase_reconcile_before_teardown
    resumed_skip = executor._resume_reconciliation_already_passed

    def open_span(run: executor._MergeRunState) -> bool:
        obs.span = (_mark(obs.log), -1)
        return bool(resumed_skip(run))

    def close_span(run: executor._MergeRunState) -> None:
        try:
            last(run)
        finally:
            assert obs.span is not None
            obs.span = (obs.span[0], _mark(obs.log))
            obs.movable = rollback.run_movable_branches(run.state)

    def close_on_error(run: executor._MergeRunState, **kwargs: Any) -> None:
        if obs.span is not None and obs.span[1] == -1:
            obs.span = (obs.span[0], _mark(obs.log))
            obs.movable = rollback.run_movable_branches(run.state)
        report_rollback(run, **kwargs)

    report_rollback = executor._report_rollback
    # The span's first statement is the PASS-anchor test, so it opens the span before any step.
    monkeypatch.setattr(executor, "_resume_reconciliation_already_passed", open_span)
    monkeypatch.setattr(executor, "_phase_reconcile_before_teardown", close_span)
    # The door's rollback runs inside the span's ``with``; close the window before it moves anything.
    monkeypatch.setattr(executor, "_report_rollback", close_on_error)


def observe_run(monkeypatch: pytest.MonkeyPatch, log: Path) -> SpanObservation:
    """Wrap the span's sink, span edges, recorded phases, nested recorder and bookkeeping commits.

    Call before the consolidation runs; read the returned observation after it.
    """
    obs = SpanObservation(log=log)
    note = executor._note_advance_intent

    def observed_note(run: executor._MergeRunState, branch: str, old_sha: str, new_sha: str) -> None:
        obs.reported.append((branch, old_sha, new_sha))
        obs.reported_marks.append(_mark(log))
        note(run, branch, old_sha, new_sha)

    monkeypatch.setattr(executor, "_note_advance_intent", observed_note)
    _observe_span(monkeypatch, obs)
    for phase in RECORDED_PHASES:
        # A window is a recorder's window only when the phase really is a decorated recorded phase.
        assert hasattr(getattr(executor, phase), "__wrapped__"), f"{phase} is no longer wrapped by run_state._records_post_mutation_tips"
        monkeypatch.setattr(executor, phase, _windowed(log, obs.phase_windows.setdefault(phase, []), getattr(executor, phase)))
    nested = _windowed(log, obs.nested_windows, coord_strand._restore_and_guard_coord_coherence)
    # The phase modules bind the nested recorder by name at import, so each binding is wrapped.
    for module in (coord_strand, phase_advance, phase_bookkeeping):
        monkeypatch.setattr(module, "_restore_and_guard_coord_coherence", nested)
    _observe_bookkeeping_commits(monkeypatch, obs)
    return obs


def _observe_bookkeeping_commits(monkeypatch: pytest.MonkeyPatch, obs: SpanObservation) -> None:
    """Record ``(destination, sha, window)`` of every ``commit_merge_bookkeeping`` the run makes."""
    original = bookkeeping_commit.commit_merge_bookkeeping

    @functools.wraps(original)
    def observed(**kwargs: Any) -> Any:
        start = _mark(obs.log)
        result = original(**kwargs)
        obs.bookkeeping_commits.append((result.destination_ref, result.sha, (start, _mark(obs.log))))
        return result

    monkeypatch.setattr(bookkeeping_commit, "commit_merge_bookkeeping", observed)
    monkeypatch.setattr(phase_bookkeeping, "commit_merge_bookkeeping", observed)


def recorded_windows(obs: SpanObservation) -> list[Window]:
    """Every recorded phase window of the observed attempt."""
    return [window for windows in obs.phase_windows.values() for window in windows]


def gate_violations(obs: SpanObservation) -> dict[str, list[RefUpdate]]:
    """The gate's verdict: an empty mapping means every in-span move of a run-movable branch is proven.

    * ``unreported``: a committed update in the span with no matching intent reported BEFORE it;
    * ``outside_recorded_phase``: an in-span update of a run-movable branch outside every recorded phase;
    * ``nested_recorder_moves``: any committed branch update inside the nested recorder's window.
    """
    moves = obs.span_updates(obs.movable)
    nested = in_windows([u for u in obs.updates() if u.moves], obs.nested_windows)
    verdict = {
        "unreported": unreported_moves(moves, obs.reported, obs.reported_marks),
        "outside_recorded_phase": outside_windows(moves, recorded_windows(obs)),
        "nested_recorder_moves": nested,
    }
    return {key: value for key, value in verdict.items() if value}


def assert_gate(obs: SpanObservation) -> None:
    """Fail with every violation named (branch, old, new, log position)."""
    violations = gate_violations(obs)
    assert not violations, "in-span moves without a proven advance intent: " + "; ".join(
        f"{kind}: " + ", ".join(f"{u.branch} {u.old[:8]}->{u.new[:8]} @{u.seq}" for u in found) for kind, found in violations.items()
    )


def reported_bookkeeping_commits(obs: SpanObservation) -> list[str]:
    """SHAs of in-span ``commit_merge_bookkeeping`` commits on a run-movable branch, both logged and reported."""
    if obs.span is None:
        return []
    start, end = obs.span
    logged = {u.triple for u in obs.updates()}
    reported = set(obs.reported)
    found: list[str] = []
    for destination, sha, (w_start, w_end) in obs.bookkeeping_commits:
        if destination not in obs.movable or not (start <= w_start and w_end <= end):
            continue
        hits = [t for t in logged if t[0] == destination and t[2] == sha]
        if hits and all(t in reported for t in hits):
            found.append(sha)
    return found


@dataclass
class AttestationWindow:
    """The attestation step's window and the advance intents reported to any installed sink inside it."""

    window: Window | None = None
    reported: list[tuple[str, str, str]] = field(default_factory=list)
    #: The log mark at which each ``reported`` entry was reported (same index).
    reported_marks: list[int] = field(default_factory=list)


def observe_attestations(monkeypatch: pytest.MonkeyPatch, log: Path) -> AttestationWindow:
    """Mark ``executor._record_operator_attestations`` and collect the intents reported inside it.

    Nothing is installed: the collector wraps ``ref_advance._report_advance_intent`` and keeps a
    report only while some sink is installed, so the step's routing (porcelain without a sink,
    the expected-parent route with one) is exactly production's. On ``02df9a69`` no sink is
    installed around this pre-claim step, so ``reported`` stays empty; WP04 installs one.
    """
    seen = AttestationWindow()
    original = executor._record_operator_attestations
    report = ref_advance._report_advance_intent
    inside = [False]

    def observed_report(branch: str, old_sha: str, new_sha: str) -> None:
        if inside[0] and ref_advance.advance_intents_reported():
            seen.reported.append((branch, old_sha, new_sha))
            seen.reported_marks.append(_mark(log))
        report(branch, old_sha, new_sha)

    def observed(*args: Any, **kwargs: Any) -> tuple[str, ...]:
        start = _mark(log)
        inside[0] = True
        try:
            recorded: tuple[str, ...] = original(*args, **kwargs)
            return recorded
        finally:
            inside[0] = False
            seen.window = (start, _mark(log))

    monkeypatch.setattr(ref_advance, "_report_advance_intent", observed_report)
    monkeypatch.setattr(executor, "_record_operator_attestations", observed)
    return seen


def attestation_window_moves(log: Path, seen: AttestationWindow, branches: Sequence[str] | None = None) -> list[RefUpdate]:
    """Committed branch updates inside the attestation window (optionally only *branches*).

    WP04 asserts ``unreported_moves(attestation_window_moves(...), seen.reported, seen.reported_marks) == []``.
    """
    if seen.window is None:
        raise AssertionError("the attestation step never ran")
    start, end = seen.window
    wanted = None if branches is None else set(branches)
    return [u for u in read_log(log) if start <= u.seq < end and u.moves and (wanted is None or u.branch in wanted)]
