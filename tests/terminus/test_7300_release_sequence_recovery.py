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
_BANNER = "Reconciliation verified"


def _flat(proc: subprocess.CompletedProcess[str]) -> str:
    return " ".join((proc.stdout + proc.stderr).split())


def _steps(text: str) -> dict[int, list[str]]:
    """The backticked commands of each numbered step ``(N)`` of the printed sequence."""
    start = text.index("To clear it, run these steps in order.")
    body = text[start:]
    parts = re.split(r"\((\d)\) ", body)
    steps: dict[int, list[str]] = {}
    for number, chunk in zip(parts[1::2], parts[2::2]):
        steps[int(number)] = re.findall(r"`([^`]+)`", chunk)
    return steps


def _holder(repo: Path, branch: str) -> Path:
    """The checkout that holds *branch*, read from ``git worktree list`` as the printed step says."""
    listing = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    for block in listing.split("\n\n"):
        if f"branch refs/heads/{branch}" in block:
            return Path(block.split("\n")[0].removeprefix("worktree "))
    raise AssertionError(f"no checkout holds {branch}:\n{listing}")


def _exec(mission: CoordMission, command: str, cwd: Path) -> subprocess.CompletedProcess[str]:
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
    assert proc.returncode == 0, f"printed step failed: {command}\nrc={proc.returncode}\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}"
    return proc


def _on_target(mission: CoordMission, rel: str, marker: str) -> bool:
    shown = subprocess.run(["git", "-C", str(mission.repo), "show", f"{mission.target_branch}:{rel}"], capture_output=True, text=True, check=False)
    return shown.returncode == 0 and marker in shown.stdout


_CASES = [
    # (id, path template, payload, keep the change?)
    ("mission-dir-record-kept", "kitty-specs/{slug}/notes/concurrent-7300.md", "concurrent note 7300\n", True),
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
    assert "--resume` alone refuses again with UNEXPLAINED_BRANCH_MOVE" in text, text[-4000:]

    steps = _steps(text)
    assert sorted(steps) == [1, 2, 3, 4], steps
    assert steps[2] == ["git worktree list", f"git revert --no-edit {injected[:12]}"], steps[2]
    if keep:
        for command in steps[1]:
            _exec(mission, command, _holder(mission.repo, mission.target_branch))
    _exec(mission, steps[2][1], _holder(mission.repo, mission.coord_branch))
    (abort,) = steps[3]
    _exec(mission, abort, mission.repo)
    (rerun,) = steps[4]
    landed = _exec(mission, rerun, mission.repo)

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
    resumed = subprocess.run([*_CLI, "consolidate", "--resume", "--mission", mission.slug], cwd=mission.repo, env=cli_env(mission.home), capture_output=True, text=True, timeout=300)
    assert "UNEXPLAINED_BRANCH_MOVE" in _flat(resumed), _flat(resumed)[-3000:]
