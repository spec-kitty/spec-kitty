"""#7940: ``orchestrator-api consolidate-mission`` must not delete a commit made on the mission branch during the run.

The cleanup deleted the mission branch with a compare-and-swap at a tip it read AT THAT MOMENT, after
``integrate_mission_into_target`` and the done-marking had run. A commit another writer landed on the
mission branch in between was therefore deleted with the branch, never judged, and the envelope reported
success: #7300 on the API path. The fix records this call's own branch advances and refuses the delete,
branch kept, with ``COORD_MOVED_AFTER_LANDING`` when any other commit is on the mission branch.

Driven through the REAL CLI. The only seam wraps ``lanes.consolidation.integrate_mission_into_target`` so
that, right after the REAL integration returns, a real commit lands on the mission branch with git plumbing
(another writer). The Mission is a LANES Mission (no coordination worktree holds the branch), the exposed
shape the issue names; a coordination Mission's re-materialized worktree makes git refuse the delete anyway.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, build_coord_mission
from tests.terminus.post_approval_support import build_post_approval_lanes_mission
from tests.terminus.conftest import _cli_env as cli_env

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.usefixtures("orchestrator_experimental_opt_in")]

_INJECTED_SHA_FILE = "injected-commit-sha.txt"
_COORD_MOVED_CODE = "COORD_MOVED_AFTER_LANDING"

_DRIVER = """
import os
import subprocess
import tempfile
import sys
from pathlib import Path

import specify_cli.lanes.consolidation as lane_consolidation

real_integrate = lane_consolidation.integrate_mission_into_target


def git(cwd, *args, env=None, stdin=None):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env, input=stdin).stdout.strip()


def inject():
    repo = Path(os.environ["REPO"])
    branch = "refs/heads/" + os.environ["MISSION_BRANCH"]
    rel = os.environ["INJECT_PATH"]
    old_tip = git(repo, "rev-parse", branch)
    blob = git(repo, "hash-object", "-w", "--stdin", stdin=os.environ["INJECT_CONTENT"])
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git(repo, "read-tree", old_tip, env=env)
        git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{rel}", env=env)
        tree = git(repo, "write-tree", env=env)
    author = ["-c", "user.name=Concurrent Writer", "-c", "user.email=writer@example.com"]
    sha = git(repo, *author, "commit-tree", tree, "-p", old_tip, "-m", "concurrent mission-branch commit")
    git(repo, "update-ref", branch, sha, old_tip)
    Path(os.environ["INJECTED_SHA_FILE"]).write_text(sha, encoding="utf-8")


real_consolidate_lane = lane_consolidation.consolidate_lane_into_mission
state = {"done": False}


def integrate_then_concurrent_commit(*args, **kwargs):
    result = real_integrate(*args, **kwargs)
    if os.environ.get("INJECT_PATH") and os.environ.get("INJECT_WHEN", "after_integration") == "after_integration":
        inject()
    return result


def concurrent_commit_then_consolidate_lane(*args, **kwargs):
    if os.environ.get("INJECT_PATH") and os.environ.get("INJECT_WHEN") == "before_lanes" and not state["done"]:
        state["done"] = True
        inject()
    return real_consolidate_lane(*args, **kwargs)


import specify_cli.consolidation.entry_preflight as entry_preflight

real_preflight = entry_preflight.pre_mutation_safety_preflight


def preflight_then_concurrent_commit(*args, **kwargs):
    result = real_preflight(*args, **kwargs)
    if os.environ.get("INJECT_PATH") and os.environ.get("INJECT_WHEN") == "in_preflight":
        inject()
    return result


entry_preflight.pre_mutation_safety_preflight = preflight_then_concurrent_commit
lane_consolidation.integrate_mission_into_target = integrate_then_concurrent_commit
lane_consolidation.consolidate_lane_into_mission = concurrent_commit_then_consolidate_lane

from specify_cli import main

sys.argv = ["spec-kitty", "orchestrator-api", "consolidate-mission", "--mission", os.environ["MISSION_SLUG"], "--strategy", "squash", "--origin-check", "off"]
main()
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _mission(tmp_path: Path, mid8: str) -> CoordMission:
    """A LANES Mission (no coordination branch): nothing holds the mission branch, so the cleanup's delete runs."""
    return build_post_approval_lanes_mission(tmp_path, mid8=mid8, target_branch="develop")


def _run(mission: CoordMission, *, rel: str | None, content: str = "", when: str = "after_integration") -> subprocess.CompletedProcess[str]:
    env = cli_env(mission.home)
    env.update(
        REPO=str(mission.repo),
        MISSION_BRANCH=mission.coord_branch,
        INJECT_CONTENT=content,
        INJECTED_SHA_FILE=str(mission.repo / _INJECTED_SHA_FILE),
        MISSION_SLUG=mission.slug,
    )
    if rel:
        env["INJECT_PATH"] = rel
        env["INJECT_WHEN"] = when
    return subprocess.run([sys.executable, "-c", _DRIVER], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=240)


def _envelope(result: subprocess.CompletedProcess[str]) -> dict[str, object]:
    lines = [line for line in result.stdout.splitlines() if line.strip().startswith("{")]
    assert lines, f"no envelope\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    parsed: dict[str, object] = json.loads(lines[-1])
    return parsed


def _reachable(repo: Path, sha: str, ref: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, ref], capture_output=True, check=False).returncode == 0


def _branch_exists(repo: Path, branch: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], capture_output=True, check=False).returncode == 0


@pytest.mark.parametrize(
    "rel_template",
    ["kitty-specs/{slug}/notes/concurrent-7940.md", "docs/concurrent-7940.md"],
    ids=["mission-dir", "outside-mission-dir"],
)
def test_7940_a_commit_made_on_the_mission_branch_during_the_run_is_never_deleted_at_success(tmp_path: Path, rel_template: str) -> None:
    mission = _mission(tmp_path, "01M7940A")
    rel = rel_template.format(slug=mission.slug)

    result = _run(mission, rel=rel, content="concurrent 7940\n")

    output = f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    sha_file = mission.repo / _INJECTED_SHA_FILE
    assert sha_file.exists(), f"fixture invalid: the injection seam never ran\n{output}"
    injected = sha_file.read_text(encoding="utf-8").strip()
    envelope = _envelope(result)
    kept = _branch_exists(mission.repo, mission.coord_branch) and _reachable(mission.repo, injected, f"refs/heads/{mission.coord_branch}")
    landed = _reachable(mission.repo, injected, mission.target_branch)
    assert kept or landed, f"#7940: the commit made during the run ({injected[:12]}) was deleted\n{output}"
    if not landed:
        assert envelope.get("success") is False, f"#7940: success reported while the commit survives only on a kept branch\n{output}"
        data = envelope.get("data")
        assert isinstance(data, dict) and data.get("teardown_error_code") == _COORD_MOVED_CODE, f"the refusal carries the code\n{envelope}"
        assert injected[:12] in json.dumps(envelope), "the refusal names the commit"


def test_7940_control_a_clean_run_still_deletes_the_mission_branch(tmp_path: Path) -> None:
    """The run's own advances (lane consolidation, integration, done marking) are never refused."""
    mission = _mission(tmp_path, "01M7940B")

    result = _run(mission, rel=None)

    envelope = _envelope(result)
    output = f"exit {result.returncode}\n{envelope}\nstderr:\n{result.stderr}"
    assert envelope.get("success") is True, output
    assert not _branch_exists(mission.repo, mission.coord_branch), f"a clean run deletes the mission branch\n{output}"


def test_7940_a_commit_made_before_the_landing_is_refused_and_named_as_carried_unreviewed(tmp_path: Path) -> None:
    """A commit landing before the first lane consolidation rides into the landing unjudged: refuse and say so."""
    mission = _mission(tmp_path, "01M7940C")
    rel = "docs/before-landing-7940.md"

    result = _run(mission, rel=rel, content="before the landing 7940\n", when="before_lanes")

    envelope = _envelope(result)
    output = f"exit {result.returncode}\n{envelope}\nstderr:\n{result.stderr}"
    injected = (mission.repo / _INJECTED_SHA_FILE).read_text(encoding="utf-8").strip()
    assert envelope.get("success") is False, output
    data = envelope.get("data")
    assert isinstance(data, dict) and data.get("teardown_error_code") == _COORD_MOVED_CODE, output
    text = json.dumps(data.get("errors"))
    assert injected[:12] in text and "without review" in text, f"the refusal says the commit rode into the landing\n{output}"
    assert _branch_exists(mission.repo, mission.coord_branch), output


def test_7940_a_commit_made_while_the_preflight_checks_run_is_refused(tmp_path: Path) -> None:
    """The window starts before the first check: a commit made during the checks rode into the landing unjudged."""
    mission = _mission(tmp_path, "01M7940E")

    result = _run(mission, rel="docs/during-checks-7940.md", content="during the checks 7940\n", when="in_preflight")

    envelope = _envelope(result)
    output = f"exit {result.returncode}\n{envelope}\nstderr:\n{result.stderr}"
    sha_file = mission.repo / _INJECTED_SHA_FILE
    assert sha_file.exists(), f"fixture invalid: the injection seam never ran\n{output}"
    injected = sha_file.read_text(encoding="utf-8").strip()
    assert envelope.get("success") is False, output
    data = envelope.get("data")
    assert isinstance(data, dict) and data.get("teardown_error_code") == _COORD_MOVED_CODE, output
    text = json.dumps(data.get("errors"))
    assert injected[:12] in text and "without review" in text, output
    assert _branch_exists(mission.repo, mission.coord_branch), output


def test_7940_control_a_clean_coordination_mission_is_not_refused(tmp_path: Path) -> None:
    """Coordination topology: the done marking advances the mission branch itself, and that is the call's own move."""
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7940D")

    result = _run(mission, rel=None)

    envelope = _envelope(result)
    output = f"exit {result.returncode}\n{envelope}\nstderr:\n{result.stderr}"
    assert envelope.get("success") is True, output
    assert "teardown_error_code" not in json.dumps(envelope.get("data")), output
