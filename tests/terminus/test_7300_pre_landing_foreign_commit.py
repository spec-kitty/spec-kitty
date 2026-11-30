"""#7300 containment (#7935): a commit another writer makes BEFORE the landing is judged too.

A first run's late window starts at the landing tip, so a commit landed on the coordination branch
between the claim checkpoint and the landing is carried only by the integration. The integration can
resolve such content away -- a target-authoritative ``meta.json`` field under the two-way meta driver,
or a planning file whose committer-date tiebreak the target wins -- and the branch was then deleted at
exit 0. The containment refuses teardown, branch kept, when a commit this run did not make changed a
Mission-directory path whose landing-tip content is not on the target.

Driven through the REAL ``spec-kitty consolidate`` CLI. The only seam wraps
``lanes.consolidation.consolidate_lane_into_mission`` so that, on its first call, a real commit lands
in the coordination worktree immediately before the REAL lane merge.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, build_coord_mission, run_terminus
from tests.terminus.conftest import _cli_env as cli_env

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_INJECTED_SHA_FILE = "injected-commit-sha.txt"

_INJECTION_DRIVER = """
import os
import subprocess
import sys
from pathlib import Path

import specify_cli.lanes.consolidation as lane_consolidation

real_consolidate = lane_consolidation.consolidate_lane_into_mission
state = {"done": False}


def git(cwd, *args, env=None, stdin=None):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env, input=stdin).stdout.strip()


def inject():
    # A writer committing in the coordination worktree (where `agent status emit` and the operator
    # commit), so the worktree stays clean and the run reaches the landing with the commit in it.
    worktree = Path(os.environ["COORD_WORKTREE"])
    rel = os.environ["INJECT_PATH"]
    path = worktree / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(os.environ["INJECT_CONTENT"], encoding="utf-8")
    commit_env = {**os.environ, "GIT_AUTHOR_NAME": "Concurrent Writer", "GIT_AUTHOR_EMAIL": "writer@example.com",
                  "GIT_COMMITTER_NAME": "Concurrent Writer", "GIT_COMMITTER_EMAIL": "writer@example.com"}
    if os.environ.get("INJECT_DATE"):
        commit_env["GIT_AUTHOR_DATE"] = commit_env["GIT_COMMITTER_DATE"] = os.environ["INJECT_DATE"]
    git(worktree, "add", rel)
    git(worktree, "commit", "-q", "-m", "concurrent coordination commit", env=commit_env)
    Path(os.environ["INJECTED_SHA_FILE"]).write_text(git(worktree, "rev-parse", "HEAD"), encoding="utf-8")


def consolidate_after_concurrent_commit(*args, **kwargs):
    if not state["done"] and not os.environ.get("RESUME"):
        state["done"] = True
        inject()
    return real_consolidate(*args, **kwargs)


lane_consolidation.consolidate_lane_into_mission = consolidate_after_concurrent_commit

from specify_cli import main

resume_args = ["--resume"] if os.environ.get("RESUME") else []
sys.argv = ["spec-kitty", "consolidate", *resume_args, "--mission", os.environ["MISSION_SLUG"], "--yes", *os.environ.get("EXTRA_ARGS", "").split()]
main()
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _show(mission: CoordMission, ref: str, rel: str) -> str | None:
    shown = subprocess.run(["git", "-C", str(mission.repo), "show", f"{ref}:{rel}"], capture_output=True, text=True, check=False)
    return shown.stdout if shown.returncode == 0 else None


def _amend_on_target(mission: CoordMission, rel: str, content: str, *, date: str) -> None:
    """A planning amendment on the target made BEFORE the run (the #7491 shape), dated *date*."""
    current = _git(mission.repo, "rev-parse", "--abbrev-ref", "HEAD")
    _git(mission.repo, "checkout", "-q", mission.target_branch)
    path = mission.repo / rel
    path.write_text(content, encoding="utf-8")
    _git(mission.repo, "add", rel)
    subprocess.run(
        ["git", "-C", str(mission.repo), "commit", "-qm", f"amend {rel} on the target"],
        check=True,
        capture_output=True,
        env={**cli_env(mission.home), "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
    )
    _git(mission.repo, "checkout", "-q", current)


def _run(mission: CoordMission, *, rel: str, content: str, date: str | None = None, resume: bool = False, extra_args: str = "") -> subprocess.CompletedProcess[str]:
    env = cli_env(mission.home)
    env.update(
        REPO=str(mission.repo),
        COORD_BRANCH=mission.coord_branch,
        COORD_WORKTREE=str(mission.repo / ".worktrees" / f"{mission.slug}-coord"),
        INJECT_PATH=rel,
        INJECT_CONTENT=content,
        INJECTED_SHA_FILE=str(mission.repo / _INJECTED_SHA_FILE),
        MISSION_SLUG=mission.slug,
    )
    if date:
        env["INJECT_DATE"] = date
    if resume:
        env["RESUME"] = "1"
    if extra_args:
        env["EXTRA_ARGS"] = extra_args
    return subprocess.run([sys.executable, "-c", _INJECTION_DRIVER], cwd=str(mission.repo), env=env, capture_output=True, text=True, check=False, timeout=240)


def _branch_holds(mission: CoordMission, sha: str) -> bool:
    ref = f"refs/heads/{mission.coord_branch}"
    return subprocess.run(["git", "-C", str(mission.repo), "merge-base", "--is-ancestor", sha, ref], capture_output=True, check=False).returncode == 0


def _assert_not_lost(mission: CoordMission, result: subprocess.CompletedProcess[str], *, landed: bool) -> str:
    """The guarantee: at exit 0 the change is on the target; otherwise teardown kept the branch with the commit."""
    output = f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    sha_file = mission.repo / _INJECTED_SHA_FILE
    assert sha_file.exists(), f"fixture invalid: the injection seam never ran\n{output}"
    injected = sha_file.read_text(encoding="utf-8").strip()
    flat = " ".join((result.stdout + result.stderr).split())
    assert "Rollback to the pre-consolidation snapshot" not in flat, f"fixture invalid: the run rolled back before teardown\n{output}"
    if result.returncode == 0:
        assert landed, f"#7300/#7935: exit 0 while the pre-landing change ({injected[:12]}) is not on the target\n{output}"
    else:
        assert _branch_holds(mission, injected), f"a refusal must keep the coordination branch with the commit\n{output}"
        assert "NOT deleted" in flat, f"the refusal must be the teardown's\n{output}"
    return output


def test_control_a_target_authoritative_meta_field_set_before_the_landing_is_not_lost(tmp_path: Path) -> None:
    """Control cell: a foreign ``meta.json`` change before the landing is never lost, landed or refused.

    It passes with the containment removed too (the integration carries this field), so it guards the
    invariant, not the refusal; ``_judge_meta`` is pinned by the unit cells in ``test_pre_landing_window.py``.
    """
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7935A")
    rel = f"kitty-specs/{mission.slug}/meta.json"
    meta = json.loads(_show(mission, mission.coord_branch, rel) or "{}")
    _amend_on_target(
        mission, rel, json.dumps({**meta, "purpose_context": "amended on the target"}, indent=2, sort_keys=True) + "\n", date="2026-01-01T00:00:00+00:00"
    )
    foreign = json.dumps({**meta, "status": "set-by-another-checkout-7935"}, indent=2, sort_keys=True) + "\n"

    result = _run(mission, rel=rel, content=foreign)

    target_meta = json.loads(_show(mission, mission.target_branch, rel) or "{}")
    _assert_not_lost(mission, result, landed=target_meta.get("status") == "set-by-another-checkout-7935")


def test_a_planning_edit_whose_tiebreak_the_target_wins_is_not_lost(tmp_path: Path) -> None:
    """A planning file both sides changed: a skewed (older) committer date hands the tiebreak to the target."""
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7935B")
    rel = f"kitty-specs/{mission.slug}/tasks/WP01-work.md"
    original = _show(mission, mission.coord_branch, rel) or ""
    _amend_on_target(mission, rel, original + "\namended on the target\n", date="2026-06-01T00:00:00+00:00")
    foreign = original + "\nfrom another checkout 7935\n"

    result = _run(mission, rel=rel, content=foreign, date="2001-01-01T00:00:00+00:00")

    output = _assert_not_lost(mission, result, landed="from another checkout 7935" in (_show(mission, mission.target_branch, rel) or ""))
    # The target won the tiebreak, so the landing dropped the change: only the containment keeps it.
    assert result.returncode == 1, f"#7935: the containment must refuse the teardown\n{output}"
    flat = " ".join((result.stdout + result.stderr).split())
    assert rel in flat and "before the landing" in flat, f"the refusal names the path and why\n{output}"
    assert "spec-kitty consolidate --resume" in flat
    # #7956 review: the refusal keeps the triple, so it must not leave a landed ref a later reclaim would delete by.
    assert _landed_ref_tip(mission) is None, f"a refused teardown must clear the landed-coordination ref\n{output}"


def test_a_resume_after_the_containment_refusal_still_refuses_with_the_branch_kept(tmp_path: Path) -> None:
    """A verified resume skips the gate, so the persisted foreign-commit list must still be judged.

    The remedy for a planning file is to merge the change into the target's copy by hand (the late window
    refuses a revert on the coordination branch for the same reason: a primary file is the target's own).
    """
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7935D")
    rel = f"kitty-specs/{mission.slug}/tasks/WP01-work.md"
    original = _show(mission, mission.coord_branch, rel) or ""
    _amend_on_target(mission, rel, original + "\namended on the target\n", date="2026-06-01T00:00:00+00:00")
    first = _run(mission, rel=rel, content=original + "\nfrom another checkout 7935\n", date="2001-01-01T00:00:00+00:00")
    assert first.returncode == 1, f"fixture invalid: the first run must refuse\n{first.stdout}\n{first.stderr}"
    injected = (mission.repo / _INJECTED_SHA_FILE).read_text(encoding="utf-8").strip()

    again = _run(mission, rel=rel, content="", resume=True)

    assert again.returncode == 1, f"#7935: a resume must not delete the branch over the unlanded change\n{again.stdout}\n{again.stderr}"
    assert _branch_holds(mission, injected)
    flat = " ".join((again.stdout + again.stderr).split())
    assert "before the landing" in flat, f"the resume refuses for the same reason\n{again.stdout}\n{again.stderr}"


def _landed_ref_tip(mission: CoordMission) -> str | None:
    probe = subprocess.run(
        ["git", "-C", str(mission.repo), "rev-parse", "--verify", "--quiet", f"refs/spec-kitty/landed-coordination/{mission.coord_branch}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return probe.stdout.strip() if probe.returncode == 0 else None


def test_a_kept_branch_with_an_unlanded_pre_landing_change_cannot_be_reclaimed(tmp_path: Path) -> None:
    """#7956 review: a RETAINED triple runs the containment too, so ``archive reclaim`` never deletes the change.

    The PASS records the landed ref at the landing tip, which already covers the foreign commit; the
    retained path clears it while the change is not on the target, so reclaim refuses with the branch kept.
    """
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7956R")
    rel = f"kitty-specs/{mission.slug}/tasks/WP01-work.md"
    original = _show(mission, mission.coord_branch, rel) or ""
    _amend_on_target(mission, rel, original + "\namended on the target\n", date="2026-06-01T00:00:00+00:00")

    result = _run(
        mission, rel=rel, content=original + "\nfrom another checkout 7956\n", date="2001-01-01T00:00:00+00:00", extra_args="--keep-branch --keep-worktree"
    )

    output = f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert result.returncode == 0, f"a retained consolidation is not failed by the containment\n{output}"
    injected = (mission.repo / _INJECTED_SHA_FILE).read_text(encoding="utf-8").strip()
    assert "from another checkout 7956" not in (_show(mission, mission.target_branch, rel) or ""), f"fixture invalid: the target must win the tiebreak\n{output}"
    assert _landed_ref_tip(mission) is None, f"the landed ref must be cleared while the change is not on the target\n{output}"
    assert "before the landing" in " ".join(result.stdout.split()), f"the run says why reclaim will refuse\n{output}"

    archived = run_terminus(mission, ["archive", "create", mission.slug, "--by", "t", "--reason", "done"])
    assert archived.returncode == 0, f"fixture invalid: archive create failed\n{archived.stdout}\n{archived.stderr}"
    reclaimed = run_terminus(mission, ["archive", "reclaim", mission.slug])

    assert reclaimed.returncode == 1, f"reclaim must refuse while the change is only on the branch\n{reclaimed.stdout}\n{reclaimed.stderr}"
    assert _branch_holds(mission, injected)
