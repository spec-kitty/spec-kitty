"""#8097: a consolidate killed with SIGKILL never blocks the next one; a live one still excludes.

Real ``spec-kitty`` runs against a real LANES Mission; the kill is a ``reference-transaction``
hook (:mod:`tests.terminus.kill_point_support`), the same as a crash or OOM kill: no ``finally``
runs, so the old exclusive-create lock file and the ``kitty-merge-*`` scratch worktree stayed.
Every remedy the CLI prints is run as printed.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import pytest

from specify_cli.consolidation._constants import GLOBAL_MERGE_LOCK_ID
from specify_cli.consolidation.state import acquire_merge_lock, release_merge_lock
from tests.terminus.conftest import CoordMission, git_rev, run_terminus
from tests.terminus.kill_point_support import install_kill_hook, run_killed_at
from tests.terminus.lanes_fixture import build_lanes_mission

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_STALE_LOCK_ADVICE = "remove the lock file manually"


def _mission(tmp_path: Path) -> CoordMission:
    mission = build_lanes_mission(tmp_path, wps=("WP01", "WP02"), mid8="01M8097L")
    install_kill_hook(mission.repo)
    return mission


def _out(result: subprocess.CompletedProcess[str]) -> str:
    return " ".join((result.stdout + result.stderr).split())


def _scratch_worktrees(repo: Path) -> list[str]:
    listed = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    return [line for line in listed.splitlines() if line.startswith("worktree ") and "/kitty-merge-" in line]


def test_resume_after_a_kill_is_not_blocked_by_the_killed_runs_lock(tmp_path: Path) -> None:
    mission = _mission(tmp_path)
    before = git_rev(mission.repo, mission.target_branch)
    killed = run_killed_at(mission, ["consolidate", "--mission", mission.slug], f"refs/heads/{mission.coord_branch}")
    assert killed.returncode == -9, _out(killed)
    assert _scratch_worktrees(mission.repo), "fixture: the killed run leaves its scratch worktree"

    resumed = run_terminus(mission, ["consolidate", "--resume", "--mission", mission.slug])

    text = _out(resumed)
    assert "Traceback" not in text and "MergeLockError" not in text and _STALE_LOCK_ADVICE not in text, text[-3000:]
    assert resumed.returncode == 0, text[-3000:]
    assert git_rev(mission.repo, mission.target_branch) != before, "the resume lands the Mission"
    assert not _scratch_worktrees(mission.repo), "the killed run's scratch worktree is gone"


def test_a_live_consolidation_still_excludes_another_run_with_a_rendered_refusal(tmp_path: Path) -> None:
    mission = _mission(tmp_path)
    before = git_rev(mission.repo, mission.target_branch)
    assert acquire_merge_lock(GLOBAL_MERGE_LOCK_ID, mission.repo, owner_token="01LIVEHOLDER0000000000000")
    try:
        refused = run_terminus(mission, ["consolidate", "--mission", mission.slug])
    finally:
        release_merge_lock(GLOBAL_MERGE_LOCK_ID, mission.repo)

    text = _out(refused)
    assert refused.returncode == 1, text[-3000:]
    assert "MERGE_LOCK_HELD" in text and "01LIVEHOLDER" in text, text[-3000:]
    assert "Traceback" not in text and _STALE_LOCK_ADVICE not in text, text[-3000:]
    assert git_rev(mission.repo, mission.target_branch) == before


def test_abort_refuses_while_a_live_run_of_the_same_mission_holds_the_lock(tmp_path: Path) -> None:
    mission = _mission(tmp_path)
    killed = run_killed_at(mission, ["consolidate", "--mission", mission.slug], f"refs/heads/{mission.coord_branch}")
    assert killed.returncode == -9, _out(killed)
    moved = git_rev(mission.repo, mission.coord_branch)
    assert acquire_merge_lock(GLOBAL_MERGE_LOCK_ID, mission.repo, owner_token=mission.mission_id)
    try:
        refused = run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])
    finally:
        release_merge_lock(GLOBAL_MERGE_LOCK_ID, mission.repo)

    text = _out(refused)
    assert refused.returncode == 1, text[-3000:]
    assert "refusing to abort while it runs" in text, text[-3000:]
    assert git_rev(mission.repo, mission.coord_branch) == moved, "nothing was restored under a live run"


def test_abort_after_a_kill_keeps_the_scratch_commit_and_its_printed_restore_runs(tmp_path: Path) -> None:
    mission = _mission(tmp_path)
    killed = run_killed_at(mission, ["consolidate", "--mission", mission.slug], f"refs/heads/{mission.target_branch}")
    assert killed.returncode == -9, _out(killed)
    squash = git_rev(mission.repo, mission.target_branch)

    aborted = run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])

    text = _out(aborted)
    assert aborted.returncode == 0, text[-3000:]
    assert not _scratch_worktrees(mission.repo), text[-3000:]
    restore = re.search(r"restore it with `(git branch \S+ \S+)`", text)
    assert restore is not None, f"the squash only the scratch held must be kept with a restore command:\n{text[-3000:]}"
    subprocess.run(shlex.split(restore.group(1)), cwd=mission.repo, check=True, capture_output=True)
    assert git_rev(mission.repo, shlex.split(restore.group(1))[2]) == squash
