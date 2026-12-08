"""Land a foreign commit on a run-movable branch inside a recorded phase, after the run's last advance (#8030).

The defect: the phase recorder (``rollback.record_post_mutation_tips``, called from
``run_state._records_post_mutation_tips`` at a ref-moving phase's exit) records the live tip of
every run-movable branch that moved during the phase. A commit another writer lands after this
run's LAST compare-and-swap advance of that branch and before the recorder is recorded as this
run's own post tip, so the single rollback door restores over it.

:func:`install_foreign_commit` wraps the recorder's single write point. For the configured phase
and branch, and only once, it first checks its own precondition (squad S4): the branch moved
during the phase, the persisted advance-intent chain starts at the tip the record expected and
ends at the live tip (this run's own, proven last advance), and the record does not already hold
that tip. Only then does it land ``F`` (``land=True``) on top of the run's tip, with the run's
own author and committer environment, through plumbing and a compare-and-swap ``update-ref``.
A checkout that holds the branch is fast-forwarded to ``F`` (``read-tree -m -u``), exactly what a
teammate committing in that checkout leaves behind: the checkout stays clean, so a rollback that
keeps ``F`` keeps it because of the ref, never because its dirty-checkout gate refused a resync.

``land=False`` is the positive-control mode: the same precondition runs and nothing is landed.
Either way the handle records the post tip the original recorder wrote.

The precondition is recorded on the handle, never raised inside the recorder: on the raising
path the recorder runs under ``contextlib.suppress(Exception)``, which would swallow it. Every
test calls :meth:`ForeignCommitInjection.assert_precondition` before its verdict assertions, so
a red verdict always means the foreign commit was mishandled, never that the fixture misfired.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from specify_cli.consolidation import rollback
from specify_cli.consolidation.state import ConsolidationState, get_state_path

#: The name of the closure ``run_state._records_post_mutation_tips`` wraps every recorded phase in.
_RECORDER_FRAME = "recorded"


def git(repo: Path, *args: str, env: Mapping[str, str] | None = None) -> str:
    """Run git in *repo* and return its stripped stdout (raises on a non-zero exit)."""
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=None if env is None else dict(env))
    return proc.stdout.strip()


def branch_tip(repo: Path, branch: str) -> str | None:
    """The live tip of ``refs/heads/<branch>``, or ``None`` when it does not resolve."""
    proc = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], capture_output=True, text=True, check=False)
    return proc.stdout.strip() or None


@dataclass
class ForeignCommitInjection:
    """One injection point: ``branch`` at the exit of the recorded phase ``phase``."""

    repo: Path
    branch: str
    phase: str
    land: bool = True
    name: str = "foreign"
    fired: bool = False
    run_tip: str | None = None
    foreign: str | None = None
    recorded_post: str | None = None
    precondition_failures: list[str] = field(default_factory=list)

    def assert_precondition(self) -> None:
        """The hook fired once, at this run's own proven last advance, and (when landing) ``F`` sits on the run's tip."""
        assert self.fired, f"fixture: the recorder of {self.phase} never saw {self.branch} move; nothing was injected"
        assert not self.precondition_failures, f"fixture: injection precondition failed: {self.precondition_failures}"
        if self.land:
            assert self.foreign is not None and self.run_tip is not None, "fixture: no foreign commit was landed"

    def as_json(self) -> str:
        """The handle as one JSON line (a subprocess runner prints it before it is killed)."""
        payload = asdict(self)
        payload["repo"] = str(self.repo)
        return json.dumps(payload)

    @classmethod
    def from_output(cls, output: str) -> ForeignCommitInjection:
        """Parse the ``INJECTION {json}`` line a subprocess runner printed."""
        match = re.search(r"^INJECTION (\{.*\})$", output, flags=re.MULTILINE)
        assert match is not None, f"fixture: the runner printed no injection record. output={output}"
        payload: dict[str, Any] = json.loads(match.group(1))
        payload["repo"] = Path(payload["repo"])
        return cls(**payload)


def _recording_phase(frame: FrameType | None) -> str | None:
    """The name of the recorded phase whose recorder is running (the nearest ``recorded`` closure)."""
    while frame is not None:
        if frame.f_code.co_name == _RECORDER_FRAME and "phase" in frame.f_locals:
            return str(getattr(frame.f_locals["phase"], "__name__", ""))
        frame = frame.f_back
    return None


def _check_precondition(handle: ForeignCommitInjection, state: ConsolidationState, live: str, expected: Mapping[str, str] | None) -> None:
    """S4: the branch's last move in this phase is this run's own, proven by its persisted intent chain."""
    chain = state.advance_intents.get(handle.branch) or []
    expected_tip = (expected or {}).get(handle.branch)
    if not chain or chain[-1] != live:
        handle.precondition_failures.append(f"live tip {live} is not the last advance intent {chain}")
    if not chain or chain[0] != expected_tip:
        handle.precondition_failures.append(f"intent chain {chain} does not start at the expected tip {expected_tip}")
    if state.post_mutation_refs.get(handle.branch) == live:
        handle.precondition_failures.append(f"the record already holds {live} as the post tip")


def _checkouts_of(repo: Path, branch: str) -> list[Path]:
    """Every worktree (the repository root checkout included) that has ``branch`` checked out."""
    checkouts: list[Path] = []
    current: Path | None = None
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            current = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}" and current is not None:
            checkouts.append(current)
    return checkouts


def land_foreign_commit(repo: Path, branch: str, parent: str, name: str) -> str:
    """Commit a new file on top of ``parent`` and compare-and-swap ``branch`` onto it; return the new SHA.

    Plumbing with the process's own author and committer environment (the run's), in a
    temporary index; every checkout of ``branch`` is then fast-forwarded to the commit.
    """
    with tempfile.TemporaryDirectory(prefix="foreign-index-") as scratch:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
        git(repo, "read-tree", parent, env=env)
        blob = subprocess.run(
            ["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=f"{name}: another writer's work\n", capture_output=True, text=True, check=True
        ).stdout.strip()
        git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}.txt", env=env)
        tree = git(repo, "write-tree", env=env)
    foreign = git(repo, "commit-tree", tree, "-p", parent, "-m", f"foreign: {name}")
    git(repo, "update-ref", f"refs/heads/{branch}", foreign, parent)
    for checkout in _checkouts_of(repo, branch):
        git(checkout, "read-tree", "-m", "-u", parent, foreign)
    return foreign


def install_foreign_commit(
    monkeypatch: pytest.MonkeyPatch, repo: Path, *, branch: str, phase: str, land: bool = True, name: str = "foreign"
) -> ForeignCommitInjection:
    """Wrap the phase recorder so ``F`` lands on ``branch`` at the exit of ``phase`` (``land=False``: precondition only)."""
    handle = ForeignCommitInjection(repo=repo, branch=branch, phase=phase, land=land, name=name)
    original = rollback.record_post_mutation_tips

    def recorder(
        repo_root: Path,
        state: ConsolidationState,
        *,
        entry_tips: Mapping[str, str | None] | None = None,
        expected_tips: Mapping[str, str] | None = None,
    ) -> None:
        targeted = not handle.fired and entry_tips is not None and _recording_phase(sys._getframe(1)) == phase
        live = branch_tip(repo_root, branch) if targeted else None
        if targeted and live is not None and entry_tips is not None and live != entry_tips.get(branch):
            handle.fired = True
            handle.run_tip = live
            _check_precondition(handle, state, live, expected_tips)
            if land and not handle.precondition_failures:
                handle.foreign = land_foreign_commit(repo_root, branch, live, name)
        original(repo_root, state, entry_tips=entry_tips, expected_tips=expected_tips)
        if targeted and handle.fired:
            handle.recorded_post = state.post_mutation_refs.get(branch)

    monkeypatch.setattr(rollback, "record_post_mutation_tips", recorder)
    return handle


def not_restored_moved_pattern(branch: str) -> str:
    """One ``NOT restored`` report entry for ``branch`` (bounded to that entry) whose reason is a move the run cannot own.

    ``moved by another actor`` when the record holds a post tip for the branch; ``moved since the
    snapshot`` when it holds none (the foreign commit landed in the branch's first recorded phase,
    so the recorder, which refuses an unproven tip, recorded nothing for it).
    """
    return rf"NOT restored {re.escape(branch)} +observed [0-9a-f]{{7}}(?:, expected [0-9a-f]{{7}})? -- moved (?:by another actor|since the snapshot)"


def assert_foreign_kept(repo: Path, branch: str, handle: ForeignCommitInjection, output: str) -> None:
    """``F`` is still the branch tip, on top of the run's own tip, and the door reported the branch NOT restored."""
    live = branch_tip(repo, branch)
    assert live == handle.foreign, (
        f"#8030: the rollback restored over the foreign commit {handle.foreign} on {branch} (tip is now {live}; "
        f"the recorder took it for this run's post tip {handle.recorded_post}). output={output}"
    )
    assert git(repo, "rev-parse", f"{handle.foreign}^") == handle.run_tip, "F's parent must be the run's own tip"
    assert re.search(not_restored_moved_pattern(branch), output), f"{branch} must be reported NOT restored. output={output}"


def assert_record_kept(repo: Path, mission_id: str, branch: str, foreign: str | None) -> None:
    """The record survives the partial rollback and never names ``F`` as this run's post tip."""
    path = get_state_path(repo, mission_id)
    assert path.is_file(), "a rollback that kept a foreign commit must keep the record"
    payload = json.loads(path.read_text(encoding="utf-8"))
    post = (payload.get("post_mutation_refs") or {}).get(branch)
    assert post != foreign, f"the record must not name the foreign commit {foreign} as this run's post tip on {branch}"


def assert_restored_to(repo: Path, branch: str, pre: str, output: str) -> None:
    """Positive control: the door restored ``branch`` to its pre-run tip and printed the ``restored`` line."""
    assert branch_tip(repo, branch) == pre, f"{branch} must be back at its pre-run tip {pre}. output={output}"
    assert re.search(rf"restored {re.escape(branch)} [0-9a-f]{{7}} -> {pre[:7]}", output), f"the door must report restoring {branch}. output={output}"
