"""A foreign commit inside one phase, after this run's own advance, and ``consolidate --abort`` (#8029, #8030).

The documented A2/A3 residual of ADR ``2026-09-19-1`` and of the ``rollback.py`` docstring:
the phase recorder (``rollback._phase_exit_tips``) records a moved branch's live tip at phase
exit without checking the advance-intent chain that would prove this run wrote it. A commit
another actor lands on a run-movable branch AFTER this run's compare-and-swap advance of that
branch and BEFORE the phase's recorder runs is therefore recorded as this run's own post tip,
and a later rollback restores over it.

This fixture is independent of the triage reproduction. It drives the REAL ``spec-kitty`` CLI in
a subprocess on a LANES mission (target ``develop``) and patches only two things:

* right after the run's own compare-and-swap advance of the target (inside
  ``_phase_mission_to_target``, once ``advance_branch_ref`` resynced the checkout), a teammate
  commits one file of their own on the target in the repository root checkout;
* right after that phase's recorder ran, the process dies with ``os._exit(137)`` (a SIGKILL), so
  no in-process rollback door runs.

Then the operator runs the real ``spec-kitty consolidate --abort``.

Evidence (``main`` ``02df9a69``, recorded on #8029):

* the teammate commit is overwritten: ``--abort`` exits 0, reports the target ``restored`` and
  the commit is no longer reachable from the target;
* it is still in ``git reflog <target>``, so ``git branch <name> <sha>`` (or a cherry-pick) gets
  it back. :func:`test_the_overwritten_commit_stays_in_the_target_reflog` pins that recovery step,
  which the recovery guide documents.

:func:`test_abort_keeps_a_foreign_commit_landed_inside_the_phase` is the red-first test of the
#8030 Mission (the recorder fails closed on a move it cannot prove). It is a strict ``xfail``
until that Mission lands; then it passes, the strict marker turns the XPASS red, and the marker
comes off together with the guide's in-phase limit.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from specify_cli.consolidation.state import get_state_path
from tests.terminus.conftest import _SRC, CoordMission, _bootstrapped_home_template, run_terminus
from tests.terminus.lanes_fixture import build_lanes_mission
from tests.terminus.rollback_harness import flat, reflog_shas

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_KILLED = 137

# The REAL CLI. ``argv[1]`` is the target branch. After the run's own compare-and-swap advance of
# the target and its checkout resync, a teammate commits one file in the repository root checkout
# (the target's checkout). The phase recorder then runs as usual; the process dies right after it,
# at the next step, before any rollback door.
_RUNNER = """
import os, subprocess, sys
import specify_cli
from specify_cli.consolidation import executor
from specify_cli.git import ref_advance

target = sys.argv[1]
_real_resync = ref_advance._resync_checkouts
_done = []

def _resync_then_teammate_commits(checkouts, branch, env, *, context):
    _real_resync(checkouts, branch, env, context=context)
    if branch == target and context.startswith("Advanced") and not _done:
        _done.append(True)
        with open("teammate-in-phase.txt", "w", encoding="utf-8") as handle:
            handle.write("teammate work\\n")
        subprocess.run(["git", "add", "--", "teammate-in-phase.txt"], check=True)
        subprocess.run(["git", "commit", "-qm", "teammate: in-phase commit", "--only", "--", "teammate-in-phase.txt"], check=True)

def _killed_after_the_recorder(*_args, **_kwargs):
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(137)

ref_advance._resync_checkouts = _resync_then_teammate_commits
executor._switch_write_checkout_after_single_branch_landing = _killed_after_the_recorder
sys.argv = ["spec-kitty", *sys.argv[2:]]
specify_cli.main()
"""


@dataclass(frozen=True)
class _Evidence:
    mission: CoordMission
    pre_run_target: str
    teammate: str
    recorded_post: str
    abort: subprocess.CompletedProcess[str]


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def _rev(repo: Path, ref: str) -> str:
    return _git(repo, "rev-parse", ref).stdout.strip()


def _is_ancestor(repo: Path, commit: str, branch: str) -> bool:
    return _git(repo, "merge-base", "--is-ancestor", commit, f"refs/heads/{branch}").returncode == 0


def _run_script(mission: CoordMission, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_SRC)
    env["HOME"] = str(mission.home)
    env["SPEC_KITTY_NO_UPGRADE_CHECK"] = "1"
    env.pop("VIRTUAL_ENV", None)
    return subprocess.run([sys.executable, "-c", _RUNNER, *args], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=180)


def _remove_the_dead_runs_lock(mission: CoordMission) -> None:
    """The killed run never released the global merge lock; the operator removes it, as ``MergeLockError`` says."""
    lock = mission.repo / ".kittify" / "runtime" / "merge" / "__global_merge__" / "lock"
    if lock.is_file():
        lock.unlink()


def _in_phase_foreign_commit_then_abort(tmp_path: Path, mid8: str) -> _Evidence:
    mission = build_lanes_mission(tmp_path, wps=("WP01",), target_branch="develop", mid8=mid8)
    shutil.copytree(_bootstrapped_home_template(), mission.home, dirs_exist_ok=True)
    target = mission.target_branch
    pre_run_target = _rev(mission.repo, f"refs/heads/{target}")

    killed = _run_script(mission, [target, "consolidate", "--mission", mission.slug, "--yes"])

    assert killed.returncode == _KILLED, f"fixture precondition: the run is killed after the phase recorder. output={flat(killed)}"
    teammate = _rev(mission.repo, f"refs/heads/{target}")
    repo = mission.repo
    subject = _git(repo, "log", "-1", "--format=%s", teammate).stdout.strip()
    assert subject == "teammate: in-phase commit", "precondition: the teammate commit is the target tip"
    landing = _rev(repo, f"{teammate}^")
    assert landing != pre_run_target and _is_ancestor(repo, pre_run_target, target), "precondition: the teammate committed on top of this run's own advance"
    state_text = get_state_path(repo, mission.mission_id).read_text(encoding="utf-8")
    match = re.search(rf'"post_mutation_refs":\s*\{{[^}}]*"{re.escape(target)}":\s*"([0-9a-f]{{40}})"', state_text)
    assert match is not None, f"precondition: the phase recorder ran and recorded a post tip for {target}. record={state_text}"
    _remove_the_dead_runs_lock(mission)

    abort = run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])
    return _Evidence(mission, pre_run_target, teammate, match.group(1), abort)


def test_the_recorder_attributes_the_in_phase_commit_to_this_run(tmp_path: Path) -> None:
    """Today's behaviour (the A2/A3 residual): the recorder adopts the teammate commit as this run's post tip."""
    evidence = _in_phase_foreign_commit_then_abort(tmp_path, "01M8029R")

    assert evidence.recorded_post == evidence.teammate, "the phase recorder records the live tip, the teammate commit included"


def test_the_overwritten_commit_stays_in_the_target_reflog(tmp_path: Path) -> None:
    """The recovery step the guide documents: whatever ``--abort`` restores over stays in ``git reflog <branch>``."""
    evidence = _in_phase_foreign_commit_then_abort(tmp_path, "01M8029G")
    target = evidence.mission.target_branch

    assert evidence.teammate in reflog_shas(evidence.mission, target), f"the teammate commit is in `git reflog {target}`"
    assert _git(evidence.mission.repo, "cat-file", "-e", f"{evidence.teammate}^{{commit}}").returncode == 0, "the commit object is still there"


@pytest.mark.xfail(
    strict=True,
    reason="#8030: the phase recorder records a branch's live tip without proving this run wrote it, so --abort restores over an in-phase foreign commit",
)
def test_abort_keeps_a_foreign_commit_landed_inside_the_phase(tmp_path: Path) -> None:
    """#8030 red-first: ``--abort`` never restores over a commit this run did not make, even inside one phase."""
    evidence = _in_phase_foreign_commit_then_abort(tmp_path, "01M8029X")
    target = evidence.mission.target_branch
    output = flat(evidence.abort)

    assert _is_ancestor(evidence.mission.repo, evidence.teammate, target), f"the teammate commit stays reachable from {target}. output={output}"
    assert evidence.abort.returncode == 1 and re.search(rf"NOT restored {re.escape(target)}\b", output), f"--abort reports {target} NOT restored. output={output}"
