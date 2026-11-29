"""Repro #7300 — a first ``consolidate`` must not lose a coordination commit made during the merge.

The first run's late-teardown window started at ``coord_tip_after_projection``, the LIVE
coordination tip read at the end of the bookkeeping phase with no check. A commit landing on
the coordination branch between the claim's checkpoint and that read therefore fell BEFORE the
window's base: it was never judged, the teardown approved the tip that carried it, and the
branch was deleted over it at exit 0. A ``--resume`` judges the same commit (its base is the
persisted ``pre_mutation_coord_sha``) and refuses.

Driven through the REAL ``spec-kitty consolidate`` CLI in a subprocess. The only seam is a
concurrency injection: the driver wraps ``phase_bookkeeping._project_status_bookkeeping_to_target``
so that, on its first call, a real commit lands on the coordination branch immediately before the
REAL projection runs. ``other_checkout`` commits it with git plumbing straight onto the branch (a
writer in another checkout: the coordination worktree's files do not change); otherwise it is
committed from inside the coordination worktree. No other product code is replaced.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, build_coord_mission
from tests.terminus.conftest import _cli_env as cli_env

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_INJECTED_SHA_FILE = "injected-commit-sha.txt"

_INJECTION_DRIVER = """
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import specify_cli.consolidation.phase_bookkeeping as phase_bookkeeping

real_project = phase_bookkeeping._project_status_bookkeeping_to_target
state = {"done": False}


def git(cwd, *args, env=None):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def inject():
    repo = Path(os.environ["REPO"])
    branch = "refs/heads/" + os.environ["COORD_BRANCH"]
    rel = os.environ["INJECT_PATH"]
    mode = os.environ["INJECT_MODE"]
    payload = os.environ["INJECT_PAYLOAD"]
    author = ["-c", "user.name=Concurrent Writer", "-c", "user.email=writer@example.com"]
    if mode == "worktree":
        worktree = Path(os.environ["COORD_WORKTREE"])
        target = worktree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        old = target.read_text(encoding="utf-8") if target.exists() else ""
        target.write_text(old + payload, encoding="utf-8")
        git(worktree, "add", rel)
        git(worktree, *author, "commit", "-q", "-m", "concurrent coordination commit")
        sha = git(worktree, "rev-parse", "HEAD")
    else:
        old_tip = git(repo, "rev-parse", branch)
        old = ""
        if mode == "other_checkout":
            try:
                old = git(repo, "show", f"{old_tip}:{rel}") + "\\n"
            except subprocess.CalledProcessError:
                old = ""
        blob = subprocess.run(
            ["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=old + payload, check=True, capture_output=True, text=True
        ).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
            git(repo, "read-tree", old_tip, env=env)
            git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{rel}", env=env)
            tree = git(repo, "write-tree", env=env)
        sha = git(repo, *author, "commit-tree", tree, "-p", old_tip, "-m", "concurrent coordination commit")
        git(repo, "update-ref", branch, sha, old_tip)
    Path(os.environ["INJECTED_SHA_FILE"]).write_text(sha, encoding="utf-8")


def project_after_concurrent_commit(*args, **kwargs):
    if not state["done"]:
        state["done"] = True
        inject()
    return real_project(*args, **kwargs)


phase_bookkeeping._project_status_bookkeeping_to_target = project_after_concurrent_commit

from specify_cli import main

argv = ["spec-kitty", "consolidate"]
if os.environ.get("RESUME"):
    argv.append("--resume")
sys.argv = [*argv, "--mission", os.environ["MISSION_SLUG"], "--yes"]
main()
"""


def _late_event(mission: CoordMission) -> str:
    """A well-formed status event another writer appends for WP01 during the merge."""
    event = {
        "actor": "concurrent-writer",
        "at": "2000-01-01T00:00:00+00:00",  # sorts before the merge's own done event, so WP01 still reaches done
        "event_id": "01HXYZ7300CONCURRENTWRITER1",
        "evidence": None,
        "execution_mode": "worktree",
        "feature_slug": mission.slug,
        "force": True,
        "from_lane": "approved",
        "reason": "concurrent note from another checkout",
        "review_ref": None,
        "to_lane": "approved",
        "wp_id": "WP01",
    }
    return json.dumps(event, sort_keys=True) + "\n"


def _run(mission: CoordMission, *, rel: str, payload: str, mode: str, resume: bool = False) -> subprocess.CompletedProcess[str]:
    env = cli_env(mission.home)
    env.update(
        REPO=str(mission.repo),
        COORD_BRANCH=mission.coord_branch,
        COORD_WORKTREE=str(mission.repo / ".worktrees" / f"{mission.slug}-coord"),
        INJECT_PATH=rel,
        INJECT_MODE=mode,
        INJECT_PAYLOAD=payload,
        INJECTED_SHA_FILE=str(mission.repo / _INJECTED_SHA_FILE),
        MISSION_SLUG=mission.slug,
    )
    if resume:
        env["RESUME"] = "1"
    return subprocess.run([sys.executable, "-c", _INJECTION_DRIVER], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=240)


def _branch_holds(mission: CoordMission, sha: str) -> bool:
    ref = f"refs/heads/{mission.coord_branch}"
    return subprocess.run(["git", "-C", str(mission.repo), "merge-base", "--is-ancestor", sha, ref], capture_output=True, check=False).returncode == 0


def _target_holds(mission: CoordMission, rel: str, payload: str) -> bool:
    shown = subprocess.run(["git", "-C", str(mission.repo), "show", f"{mission.target_branch}:{rel}"], capture_output=True, text=True, check=False)
    return shown.returncode == 0 and payload.strip() in shown.stdout


# (case id, path relative to the repo root with {slug} for the Mission directory, payload, mode)
_LOST_CASES = [
    ("status-event-other-checkout", "kitty-specs/{slug}/status.events.jsonl", None, "other_checkout"),
    ("meta-json-edit", "kitty-specs/{slug}/meta.json", None, "replace"),
    ("tasks-edit", "kitty-specs/{slug}/tasks/WP01-work.md", "\nconcurrent tasks edit 7300\n", "worktree"),
    ("notes-file", "kitty-specs/{slug}/notes/concurrent-7300.md", "concurrent note 7300\n", "worktree"),
    ("retrospective", "kitty-specs/{slug}/retrospective.yaml", "concurrent: retrospective-7300\n", "worktree"),
    ("outside-mission-dir", "docs/concurrent-7300.md", "concurrent outside 7300\n", "worktree"),
]


def _payload_for(case_id: str, payload: str | None, mission: CoordMission) -> str:
    if payload is not None:
        return payload
    if case_id == "status-event-other-checkout":
        return _late_event(mission)
    raise AssertionError(case_id)


def _meta_with_edit(mission: CoordMission) -> str:
    meta = json.loads((mission.feature_dir / "meta.json").read_text(encoding="utf-8"))
    meta["purpose_context"] = "concurrent meta edit 7300"
    return json.dumps(meta, indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize(("case_id", "rel_template", "payload", "mode"), _LOST_CASES, ids=[c[0] for c in _LOST_CASES])
def test_7300_first_run_never_deletes_a_commit_made_during_the_merge(tmp_path: Path, case_id: str, rel_template: str, payload: str | None, mode: str) -> None:
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7300A")
    rel = rel_template.format(slug=mission.slug)
    if case_id == "meta-json-edit":
        rel_payload = _meta_with_edit(mission)
        marker = "concurrent meta edit 7300"
    else:
        rel_payload = _payload_for(case_id, payload, mission)
        marker = rel_payload
    result = _run(mission, rel=rel, payload=rel_payload, mode=mode)

    output = f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    sha_file = mission.repo / _INJECTED_SHA_FILE
    assert sha_file.exists(), f"fixture invalid: the injection seam never ran\n{output}"
    injected = sha_file.read_text(encoding="utf-8").strip()

    landed = _target_holds(mission, rel, marker)
    kept = _branch_holds(mission, injected)
    assert landed or kept, f"#7300: the commit made during the merge ({injected[:12]}) is on neither the target nor the coordination branch\n{output}"
    if result.returncode == 0:
        assert landed, f"#7300: exit 0 while the concurrent change is not on the target\n{output}"
    else:
        assert kept, f"#7300: a refusal must keep the coordination branch with the concurrent commit\n{output}"
        flat = " ".join((result.stdout + result.stderr).split())
        # The refusal must be the TEARDOWN's (the landing completed and the branch was kept), never an
        # unrelated earlier failure that rolled the run back and kept the branch for another reason.
        assert "Rollback to the pre-consolidation snapshot" not in flat, f"fixture invalid: the run rolled back before teardown\n{output}"
        assert "NOT deleted" in flat, f"#7300: the teardown must say it kept the coordination branch\n{output}"


def test_7300_a_status_event_committed_in_the_coordination_worktree_still_lands_at_exit_0(tmp_path: Path) -> None:
    """Control: the wider first-run window must not refuse what the union already lands (no false refusal)."""
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7300B")
    rel = f"kitty-specs/{mission.slug}/status.events.jsonl"
    event = _late_event(mission)

    result = _run(mission, rel=rel, payload=event, mode="worktree")

    output = f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert (mission.repo / _INJECTED_SHA_FILE).exists(), f"fixture invalid: the injection seam never ran\n{output}"
    assert result.returncode == 0, f"#7300: a status event the union lands must not be refused\n{output}"
    assert _target_holds(mission, rel, json.loads(event)["event_id"]), f"the event must be on the target\n{output}"


_INTERRUPT_DRIVER = """
import os
import sys

import specify_cli.consolidation.phase_teardown as phase_teardown

real_land = phase_teardown._land_late_coordination_commits


def land_or_die(run):
    if os.environ.get("INTERRUPT_AT_TEARDOWN"):
        raise KeyboardInterrupt  # an interrupt after the reconciliation PASS was persisted, before teardown
    return real_land(run)


phase_teardown._land_late_coordination_commits = land_or_die

from specify_cli import main

argv = ["spec-kitty", "consolidate"]
if os.environ.get("RESUME"):
    argv.append("--resume")
sys.argv = [*argv, "--mission", os.environ["MISSION_SLUG"], "--yes"]
main()
"""


def _run_interruptible(mission: CoordMission, *, interrupt: bool, resume: bool) -> subprocess.CompletedProcess[str]:
    env = cli_env(mission.home)
    env["MISSION_SLUG"] = mission.slug
    if interrupt:
        env["INTERRUPT_AT_TEARDOWN"] = "1"
    if resume:
        env["RESUME"] = "1"
    return subprocess.run([sys.executable, "-c", _INTERRUPT_DRIVER], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=240)


def test_7300_resume_after_a_teardown_interrupted_past_the_pass_is_a_clean_exit_0(tmp_path: Path) -> None:
    """m3: the PASS now persists the landing tip; a resume re-walks the merge's own writes and must not refuse them."""
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7300C")
    coord_ref = f"refs/heads/{mission.coord_branch}"

    first = _run_interruptible(mission, interrupt=True, resume=False)
    first_out = f"exit {first.returncode}\nstdout:\n{first.stdout}\nstderr:\n{first.stderr}"
    assert first.returncode == 130 and "Reconciliation verified" in first.stdout, f"fixture invalid: the run did not reach teardown\n{first_out}"
    tip_before_resume = subprocess.run(["git", "-C", str(mission.repo), "rev-parse", coord_ref], capture_output=True, text=True, check=True).stdout.strip()

    resumed = _run_interruptible(mission, interrupt=False, resume=True)

    output = f"exit {resumed.returncode}\nstdout:\n{resumed.stdout}\nstderr:\n{resumed.stderr}"
    assert resumed.returncode == 0, f"#7300: a clean resume after an interrupted teardown must exit 0\n{output}"
    # Nothing the coordination branch held is lost: every commit on it is on the target.
    on_target = (
        subprocess.run(
            ["git", "-C", str(mission.repo), "merge-base", "--is-ancestor", tip_before_resume, mission.target_branch], capture_output=True, check=False
        ).returncode
        == 0
    )
    landed_events = subprocess.run(
        ["git", "-C", str(mission.repo), "show", f"{tip_before_resume}:kitty-specs/{mission.slug}/status.events.jsonl"], capture_output=True, text=True, check=True
    ).stdout
    for line in landed_events.splitlines():
        if line.strip():
            assert _target_holds(mission, f"kitty-specs/{mission.slug}/status.events.jsonl", json.loads(line)["event_id"]) or on_target, output
