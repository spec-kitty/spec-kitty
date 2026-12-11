"""#7300 containment (D1): the recovery printed for a late coordination commit the teardown cannot land runs as printed.

A commit lands on the coordination branch while ``consolidate`` runs (the #7300 injection seam). The
landing verifies, and the teardown then refuses: the commit changes a file the target owns
(``COORD_LATE_PROJECTION_REFUSED``) or a file outside the Mission directory. The refusal used to say
"land it on the target yourself, then run ``spec-kitty consolidate --resume``", but ``--resume``
refuses with ``UNEXPLAINED_BRANCH_MOVE``: the late commit moved the coordination branch after the
merge recorded it. It now prints a numbered sequence.

Each case drives the REAL CLI (the only seam is the #7300 concurrency injection), parses the
commands out of the printed refusal and runs them in order in the checkouts the text names. The only
stand-in is the release reason (``"<why>"``). It then checks the next ``consolidate`` exits 0 with the
landing verified and that nothing is lost: the late change is on the target when step 1 is run, and
absent when the operator skips step 1 to drop it.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, build_coord_mission
from tests.terminus.conftest import _cli_env as cli_env
from tests.terminus.test_7300_first_run_projection_window import _INJECTED_SHA_FILE, _run

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(900)]

_CLI = [sys.executable, "-m", "specify_cli"]


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read the refusal at a wide terminal: Rich wraps at the width, which would split a long path inside a command."""
    monkeypatch.setenv("COLUMNS", "2000")


_BANNER = "Reconciliation verified"


def _flat(proc: subprocess.CompletedProcess[str]) -> str:
    return " ".join((proc.stdout + proc.stderr).split())


def _steps(text: str) -> dict[int, list[str]]:
    """The backticked commands of each numbered step ``(N)`` of the printed sequence."""
    start = text.index("To clear it, run these steps in order.")
    body = text[start:]
    parts = re.split(r"\((\d)\) ", body)
    steps: dict[int, list[str]] = {}
    for number, chunk in zip(parts[1::2], parts[2::2], strict=True):
        steps[int(number)] = re.findall(r"`([^`]+)`", chunk)
    return steps


def _holder(repo: Path, branch: str) -> Path:
    """The checkout that holds *branch*, read from ``git worktree list`` as the printed step says."""
    listing = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    for block in listing.split("\n\n"):
        if f"branch refs/heads/{branch}" in block:
            return Path(block.split("\n")[0].removeprefix("worktree "))
    raise AssertionError(f"no checkout holds {branch}:\n{listing}")


def _exec(mission: CoordMission, command: str, cwd: Path, *, expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    """Run one printed command as printed (``"<why>"`` filled in); a pipeline runs in a shell."""
    command = command.replace('"<why>"', '"landed the late change by hand"')
    assert "<" not in command, f"unfilled placeholder in printed command: {command}"
    env = cli_env(mission.home)
    if "|" in command:
        proc = subprocess.run(["bash", "-c", command], cwd=cwd, env=env, capture_output=True, text=True, check=False, timeout=300)
    else:
        argv = shlex.split(command)
        if argv[0] == "spec-kitty":
            argv = [*_CLI, *argv[1:]]
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, check=False, timeout=300)
    if not expect_ok:
        return proc
    assert proc.returncode == 0, f"printed step failed: {command}\nrc={proc.returncode}\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}"
    return proc


def _on_target(mission: CoordMission, rel: str, marker: str) -> bool:
    shown = subprocess.run(["git", "-C", str(mission.repo), "show", f"{mission.target_branch}:{rel}"], capture_output=True, text=True, check=False)
    return shown.returncode == 0 and marker in shown.stdout


_CASES = [
    # (id, path template, payload, keep the change?)
    ("mission-dir-record-kept", "kitty-specs/{slug}/notes/concurrent 7300.md", "concurrent note 7300\n", True),
    ("outside-mission-dir-kept", "docs/concurrent-7300.md", "concurrent outside 7300\n", True),
    ("mission-dir-record-dropped", "kitty-specs/{slug}/notes/concurrent-7300.md", "concurrent note 7300\n", False),
]


@pytest.mark.parametrize(("case_id", "rel_template", "payload", "keep"), _CASES, ids=[case[0] for case in _CASES])
def test_printed_release_sequence_recovers_a_late_coordination_commit(tmp_path: Path, case_id: str, rel_template: str, payload: str, keep: bool) -> None:
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7300D")
    rel = rel_template.format(slug=mission.slug)
    lane_tip = mission.rev(mission.lane_branch("WP01"))
    refused = _run(mission, rel=rel, payload=payload, mode="worktree")
    text = _flat(refused)
    injected = (mission.repo / _INJECTED_SHA_FILE).read_text(encoding="utf-8").strip()
    assert refused.returncode != 0 and "NOT deleted" in text, f"fixture: the teardown must refuse\n{text[-4000:]}"
    assert "While the late commit stands, `spec-kitty consolidate --resume` refuses with UNEXPLAINED_BRANCH_MOVE" in text, text[-4000:]
    # Operator ruling 2026-12-11: the printed commit is an operator step, not a licence to bypass protection.
    assert "does not authorise bypassing branch protection" in text, text[-4000:]

    steps = _steps(text)
    assert sorted(steps) == [1, 2, 3, 4], steps
    assert steps[2][:3] == [
        "git worktree list",
        f"git worktree add {mission.repo / '.worktrees' / f'{mission.slug}-coord'} {mission.coord_branch}",
        f"git revert --no-edit {injected[:12]}",
    ], steps[2]
    if keep:
        for command in steps[1]:
            _exec(mission, command, _holder(mission.repo, mission.target_branch))
    _exec(mission, steps[2][2], _holder(mission.repo, mission.coord_branch))
    rerun, resume = steps[4]
    if keep:
        (abort,) = steps[3]
        _exec(mission, abort, mission.repo)
        landed = _exec(mission, rerun, mission.repo)
    else:  # the target never moved: the printed drop route finishes the verified landing
        assert resume == f"spec-kitty consolidate --resume --mission {mission.slug}", steps[4]
        landed = _exec(mission, resume, mission.repo)

    assert _BANNER in _flat(landed), _flat(landed)[-4000:]
    assert _on_target(mission, rel, payload.strip()) is keep, f"{case_id}: the late change must be on the target exactly when step 1 ran"
    approved_drift = subprocess.run(
        ["git", "-C", str(mission.repo), "diff", "--stat", lane_tip, mission.target_branch, "--", "src"], capture_output=True, text=True, check=True
    ).stdout
    assert not approved_drift, f"the approved lane's work must be on the target:\n{approved_drift}"


def test_resume_alone_still_refuses(tmp_path: Path) -> None:
    """The step the old text printed: ``--resume`` after landing the change by hand refuses (why the sequence exists)."""
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M7300E")
    rel = f"kitty-specs/{mission.slug}/notes/concurrent-7300.md"
    refused = _run(mission, rel=rel, payload="concurrent note 7300\n", mode="worktree")
    assert refused.returncode != 0, _flat(refused)[-3000:]
    for command in _steps(_flat(refused))[1]:
        _exec(mission, command, _holder(mission.repo, mission.target_branch))
    resumed = subprocess.run(
        [*_CLI, "consolidate", "--resume", "--mission", mission.slug], cwd=mission.repo, env=cli_env(mission.home), capture_output=True, text=True, timeout=300
    )
    assert "UNEXPLAINED_BRANCH_MOVE" in _flat(resumed), _flat(resumed)[-3000:]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def test_8028_foreign_commits_after_the_refusal_survive_abort_and_land(tmp_path: Path) -> None:
    """#8028 on the containment refusal: a foreign commit on the coordination branch and an unrelated one on the target.

    Order: containment refusal, then a foreign commit F on the coordination branch, then an unrelated
    commit U on the target, then a plain ``--abort``. The abort must restore over neither: it names F
    and prints a release step per branch. Executing those steps as printed clears the record with F
    still on a named ref; the containment sequence (with its "commits made after this refusal" step)
    then lands the Mission with the late change, F and U all on the target.
    """
    mission = build_coord_mission(tmp_path, wps=("WP01",), mid8="01M8028B")
    rel = f"kitty-specs/{mission.slug}/notes/concurrent-7300.md"
    refused = _run(mission, rel=rel, payload="concurrent note 7300\n", mode="worktree")
    text = _flat(refused)
    assert refused.returncode != 0 and "COORD_LATE_PROJECTION_REFUSED" in text, text[-3000:]
    late = (mission.repo / _INJECTED_SHA_FILE).read_text(encoding="utf-8").strip()

    coord_checkout = _holder(mission.repo, mission.coord_branch)
    (coord_checkout / "docs").mkdir(exist_ok=True)
    (coord_checkout / "docs" / "foreign.md").write_text("foreign 8028\n", encoding="utf-8")
    _git(coord_checkout, "add", "docs/foreign.md")
    _git(coord_checkout, "-c", "user.name=Foreign", "-c", "user.email=foreign@example.com", "commit", "-qm", "foreign commit")
    foreign = _git(coord_checkout, "rev-parse", "HEAD")
    target_checkout = _holder(mission.repo, mission.target_branch)
    (target_checkout / "unrelated.txt").write_text("teammate 8028\n", encoding="utf-8")
    _git(target_checkout, "add", "unrelated.txt")
    _git(target_checkout, "-c", "user.name=Teammate", "-c", "user.email=t@example.com", "commit", "-qm", "unrelated commit")
    unrelated = _git(target_checkout, "rev-parse", "HEAD")

    env = cli_env(mission.home)
    aborted = subprocess.run([*_CLI, "consolidate", "--abort", "--mission", mission.slug], cwd=mission.repo, env=env, capture_output=True, text=True, timeout=300)
    abort_text = _flat(aborted)
    assert aborted.returncode != 0, abort_text
    assert f"observed {foreign[:7]}" in abort_text and f"observed {unrelated[:7]}" in abort_text, abort_text
    releases = re.findall(r"`(spec-kitty consolidate --abort --release-branch [^`]+)`", abort_text)
    assert len(releases) == 2, abort_text
    for index, command in enumerate(releases):
        # Until the last branch is released the abort keeps the record and exits 1 (it names the next step).
        _exec(mission, command, mission.repo, expect_ok=index == len(releases) - 1)
    for sha, branch in ((foreign, mission.coord_branch), (unrelated, mission.target_branch)):
        assert sha in _git(mission.repo, "rev-list", f"refs/heads/{branch}"), f"{sha[:12]} must stay on {branch}"

    steps = _steps(text)
    for command in steps[1]:
        _exec(mission, command, _holder(mission.repo, mission.target_branch))
    log_cmd = next(command for command in steps[2] if command.startswith("git log --oneline"))
    after = _exec(mission, log_cmd, mission.repo).stdout
    assert foreign[:7] in after, after
    # Land F the way step 2 says, then revert it and the late commit on the coordination branch.
    _exec(mission, f"git show {foreign} | git apply --3way", _holder(mission.repo, mission.target_branch))
    _exec(mission, 'git commit -qm "Land the foreign commit by hand"', _holder(mission.repo, mission.target_branch))
    holders = _git(mission.repo, "worktree", "list", "--porcelain")
    if f"branch refs/heads/{mission.coord_branch}" not in holders:  # the abort removed it: the printed step recreates it
        _exec(mission, steps[2][1], mission.repo)
    _exec(mission, f"git revert --no-edit {foreign[:12]} {late[:12]}", _holder(mission.repo, mission.coord_branch))
    landed = _exec(mission, steps[4][0], mission.repo)

    assert _BANNER in _flat(landed), _flat(landed)[-4000:]
    for path, marker in ((rel, "concurrent note 7300"), ("docs/foreign.md", "foreign 8028"), ("unrelated.txt", "teammate 8028")):
        assert _on_target(mission, path, marker), f"{path} must be on the target"
