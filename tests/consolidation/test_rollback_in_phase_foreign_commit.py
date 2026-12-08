"""A foreign commit inside one run step, then ``consolidate --abort`` keeps it (#8029, #8030).

The #8029 fixture, kept as the end-to-end guard of the #8030 guarantee for the one window the
rollback-door tests do not drive: a commit another actor lands on a run-movable branch while a
run step is running, including a step that never moves that branch.

It drives the REAL ``spec-kitty`` CLI in a subprocess on a LANES mission (target ``develop``)
and patches only two things:

* right after the run's compare-and-swap advance of the branch that opens the window (once
  ``advance_branch_ref`` resynced the checkout), a teammate commits one file of their own on the
  target in the repository root checkout;
* right after that step's recorder ran, the process dies with ``os._exit(137)`` (a SIGKILL), so
  no in-process rollback door runs.

Then the operator runs the real ``spec-kitty consolidate --abort``. The teammate commit stays
reachable from the target, the target is reported ``NOT restored``, and the record is kept.
"""

from __future__ import annotations

import json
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
from tests.terminus.rollback_harness import flat

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_KILLED = 137
_TEAMMATE_SUBJECT = "teammate: in-phase commit"

# The REAL CLI. ``argv[1]`` is the branch whose advance opens the window, ``argv[2]`` the executor
# step at which the process dies (``os._exit(137)``, a SIGKILL), ``argv[3:]`` the CLI arguments.
# Right after the run's own compare-and-swap advance of ``argv[1]`` and its checkout resync, a
# teammate commits one file of their own in the repository root checkout, which holds the target.
# The step's recorder then runs as usual, and the process dies at the next step, before any
# rollback door runs.
_RUNNER = """
import os, subprocess, sys
import specify_cli
from specify_cli.consolidation import executor
from specify_cli.git import ref_advance

trigger_branch, kill_at = sys.argv[1], sys.argv[2]
_real_resync = ref_advance._resync_checkouts
_done = []

def _resync_then_teammate_commits(checkouts, branch, env, *, context):
    _real_resync(checkouts, branch, env, context=context)
    if branch == trigger_branch and context.startswith("Advanced") and not _done:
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
setattr(executor, kill_at, _killed_after_the_recorder)
sys.argv = ["spec-kitty", *sys.argv[3:]]
specify_cli.main()
"""


@dataclass(frozen=True)
class _Window:
    """Where, inside one run step, the teammate commits on the target."""

    name: str
    trigger: str  # "target" or "mission": whose compare-and-swap advance opens the window
    kill_at: str  # the executor step that runs right after the recording step
    run_moved_target: bool  # whether the recording step itself moved the target


# The documented A2/A3 residual: after this run's own advance of the target, before the recorder.
_AFTER_OWN_ADVANCE = _Window("after_own_target_advance", "target", "_switch_write_checkout_after_single_branch_landing", True)
# The wider case: the step (``_phase_merge_lanes``) never moves the target; the commit lands on it anyway.
_STEP_NOT_MOVING_IT = _Window("step_that_does_not_move_the_target", "mission", "_phase_baseline_and_surface", False)
_WINDOWS = [pytest.param(w, id=w.name) for w in (_AFTER_OWN_ADVANCE, _STEP_NOT_MOVING_IT)]


@dataclass(frozen=True)
class _Evidence:
    mission: CoordMission
    pre_run_target: str
    teammate: str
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


def _precondition(ok: bool, message: str) -> None:
    """A broken fixture is a real failure (``pytest.fail``), never the strict ``xfail``'s expected ``AssertionError``."""
    if not ok:
        pytest.fail(f"fixture precondition: {message}")


def _in_phase_foreign_commit_then_abort(tmp_path: Path, mid8: str, window: _Window) -> _Evidence:
    mission = build_lanes_mission(tmp_path, wps=("WP01",), target_branch="develop", mid8=mid8)
    shutil.copytree(_bootstrapped_home_template(), mission.home, dirs_exist_ok=True)
    repo, target = mission.repo, mission.target_branch
    pre_run_target = _rev(repo, f"refs/heads/{target}")
    trigger = target if window.trigger == "target" else mission.coord_branch

    killed = _run_script(mission, [trigger, window.kill_at, "consolidate", "--mission", mission.slug, "--yes"])

    _precondition(killed.returncode == _KILLED, f"the run is killed after the recording step. output={flat(killed)}")
    teammate = _rev(repo, f"refs/heads/{target}")
    subject = _git(repo, "log", "-1", "--format=%s", teammate).stdout.strip()
    _precondition(subject == _TEAMMATE_SUBJECT, f"the teammate commit is the tip of {target}, got {subject!r}")
    parent = _rev(repo, f"{teammate}^")
    if window.run_moved_target:
        _precondition(parent != pre_run_target, "the teammate committed on top of this run's own advance of the target")
    else:
        _precondition(parent == pre_run_target, "the recording step did not move the target; the teammate committed on its pre-run tip")
    recorded = json.loads(get_state_path(repo, mission.mission_id).read_text(encoding="utf-8")).get("post_mutation_refs", {})
    _precondition(recorded.get(target) != teammate, "the step recorder did not adopt the teammate commit as this run's post tip")
    _remove_the_dead_runs_lock(mission)

    abort = run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])
    return _Evidence(mission, pre_run_target, teammate, abort)


@pytest.mark.parametrize("window", _WINDOWS)
def test_abort_keeps_a_foreign_commit_landed_inside_a_step(tmp_path: Path, window: _Window) -> None:
    """``--abort`` never restores over a commit this run did not make, even inside one step (#8030).

    The commit stays on the branch, the branch is reported ``NOT restored`` and the record is kept.
    """
    evidence = _in_phase_foreign_commit_then_abort(tmp_path, "01M8029X" if window.run_moved_target else "01M8029Y", window)
    target = evidence.mission.target_branch
    output = flat(evidence.abort)

    assert _is_ancestor(evidence.mission.repo, evidence.teammate, target), f"the teammate commit stays reachable from {target}. output={output}"
    assert evidence.abort.returncode == 1 and re.search(rf"NOT restored {re.escape(target)}\b", output), f"--abort reports {target} NOT restored. output={output}"
