"""#8011: a lost canceled dependency lane is restored with the command ``consolidate`` prints, run as printed.

WP01 (lane-a) is claimed and canceled with no commit. WP02 (lane-b) depends on it and is approved.
The lane-a branch is then lost (a hand-run ``git branch -D``). ``consolidate`` refuses: it cannot
read the canceled dependency lane, and it names the lane-tip ref as the one exact restore source.

Before #8011's fix, the cancel hook cleared that ref as soon as lane-a was fully canceled, so the
printed ``git branch <b> refs/spec-kitty/lane-tip/<b>`` had nothing to restore from. The hook now
keeps the ref while a live lane depends on the canceled one. This drives the REAL CLI on a real
repository, runs the printed restore as printed, and checks the next ``consolidate`` lands WP02.
"""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import _BANNER, _git, _sk, drive, lanes_of, on_target
from tests.integration.test_accept_consolidate_canceled_lane_7881 import _branch_of, _claim_then_cancel, _lane_branch, _ref_value, _setup

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read the refusal at a wide terminal: Rich wraps at the width, which could split a branch name."""
    monkeypatch.setenv("COLUMNS", "2000")


def test_printed_lane_tip_restore_recovers_a_lost_canceled_dependency_lane(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=True)
    canceled_lane, _ = _lane_branch(mission, "WP01")
    _claim_then_cancel(mission, "WP01")
    canceled_branch = _branch_of(mission, canceled_lane)
    drive(mission, "WP02", "T2", implementer="alice", reviewer="bob", owned_path="src/m2/real.py")
    assert lanes_of(mission) == {"WP01": "canceled", "WP02": "approved"}
    tip_ref = f"refs/spec-kitty/lane-tip/{canceled_branch}"
    tip = _ref_value(mission.repo, tip_ref)
    assert tip is not None, "#8011: the canceled lane a live lane depends on must keep its lane-tip ref"

    worktree = mission.repo / ".worktrees" / f"{mission.slug}-{canceled_lane}"
    if worktree.is_dir():
        _git(mission.repo, "worktree", "remove", "--force", str(worktree))
    _git(mission.repo, "branch", "-D", canceled_branch)

    refused = _sk(mission, "consolidate", "--mission", mission.slug)
    text = " ".join((refused.stdout + refused.stderr).split())
    assert refused.returncode != 0 and _BANNER not in text, text[-3000:]
    restore = f"git branch {canceled_branch} {tip_ref}"
    assert f"`{restore}`" in text or restore in text, f"the refusal must name the exact restore:\n{text[-3000:]}"

    ran = subprocess.run(shlex.split(restore), cwd=mission.repo, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert _ref_value(mission.repo, f"refs/heads/{canceled_branch}") == tip

    landed = _sk(mission, "consolidate", "--mission", mission.slug)
    output = landed.stdout + landed.stderr
    assert landed.returncode == 0 and _BANNER in output, output[-3000:]
    assert lanes_of(mission) == {"WP01": "canceled", "WP02": "done"}
    assert on_target(mission, "src/m2/real.py")
