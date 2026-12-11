"""#5334 (part 3): ``consolidate --resume`` finishes a landing the killed run already made.

A real LANES Mission, the default squash strategy, two approved work packages and a target that
moved on after the Mission branch was cut (the common case: the squash result's tree is not the
Mission branch's). The consolidate is SIGKILLed when it advances the target
(:mod:`tests.terminus.kill_point_support`):

* at the advance itself, before the repository root checkout is refreshed: the checkout sits
  behind its own HEAD, which lane ancestry never proves under squash;
* after the refresh, before the done bookkeeping: the resume's squash is a no-op, which it refused
  and then rolled the landing back.

Either way ``--resume`` now lands the Mission: the killed run's squash stays on the target, the
gate judges it and the bookkeeping completes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, git_rev, run_terminus
from tests.terminus.kill_point_support import install_kill_hook, run_killed_at
from tests.terminus.lanes_fixture import build_lanes_mission

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_UNRELATED = "UNRELATED.md"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _mission(tmp_path: Path) -> CoordMission:
    mission = build_lanes_mission(tmp_path, wps=("WP01", "WP02"), mid8="01M5334L")
    (mission.repo / _UNRELATED).write_text("the target moved on\n", encoding="utf-8")
    _git(mission.repo, "add", _UNRELATED)
    _git(mission.repo, "commit", "-qm", "an unrelated commit on the target")
    install_kill_hook(mission.repo)
    return mission


def _out(result: subprocess.CompletedProcess[str]) -> str:
    return " ".join((result.stdout + result.stderr).split())


def _is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", older, newer], check=False).returncode == 0


@pytest.mark.parametrize(
    "nth",
    [1, 3],
    ids=["killed-before-the-checkout-refresh", "killed-before-the-done-bookkeeping"],
)
def test_resume_lands_what_the_killed_run_already_squashed(tmp_path: Path, nth: int) -> None:
    mission = _mission(tmp_path)
    before = git_rev(mission.repo, mission.target_branch)
    killed = run_killed_at(mission, ["consolidate", "--mission", mission.slug], f"refs/heads/{mission.target_branch}", nth=nth)
    assert killed.returncode == -9, _out(killed)
    landed = git_rev(mission.repo, mission.target_branch)
    assert landed != before, "fixture: the kill comes after the squash reached the target"

    resumed = run_terminus(mission, ["consolidate", "--resume", "--mission", mission.slug])

    text = _out(resumed)
    assert resumed.returncode == 0, text[-4000:]
    assert "produced no changes" not in text and "Rollback to the pre-consolidation snapshot" not in text, text[-4000:]
    final = git_rev(mission.repo, mission.target_branch)
    assert _is_ancestor(mission.repo, landed, final), "the killed run's landing stays; the resume only adds bookkeeping"
    for path in ("src/pkg/wp01.py", "src/pkg/wp02.py", _UNRELATED):
        assert _git(mission.repo, "cat-file", "-t", f"{final}:{path}") == "blob", path
    assert _git(mission.repo, "status", "--porcelain", "--untracked-files=no") == "", "the checkout matches the target"
    status = run_terminus(mission, ["agent", "tasks", "status", "--mission", mission.slug])
    assert status.returncode == 0, _out(status)
    assert "Completed: 2 (100.0%)" in _out(status), _out(status)[-2000:]
