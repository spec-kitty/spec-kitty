"""#7887 G4: the ``OTHER_MISSION_STATUS_CHANGED`` recovery that ``consolidate`` prints works when executed as printed.

The gate (#7930) refuses a landing that changes another Mission's ``status.json`` or
``status.events.jsonl``. Its recovery used to read "restore '<path>' on the mission branch from
the target branch (git checkout <target> -- <path>) and commit". That fails twice over:

* ``git checkout <target> -- <path>`` errors for a file the target does not have (the change
  added it), and
* a change an approved lane carries comes back with the lane on every re-run, so restoring it on
  the Mission branch never clears the refusal.

The recovery now depends on where the change sits and whether the target has the path. Each case
below drives the REAL CLI in an isolated HOME on a real git repository, makes ``consolidate``
refuse, parses the commands out of the printed recovery, runs them in order (the only stand-ins
are ``<agent>`` and the independent reviewer's approval, which a person performs), and checks
that the next ``consolidate`` lands with nothing lost:

* :func:`test_lane_carried_change_recovers_as_printed` -- an approved lane modified (or added)
  another Mission's status file: the recovery reopens the work package, undoes the change on the
  lane, and has it reviewed again.
* :func:`test_mission_branch_change_recovers_as_printed` -- a commit on the Mission branch
  outside every lane added (or modified) another Mission's status file: the recovery undoes it on
  the Mission branch.

``tests/integration`` runs in the nightly lane; the rendered text is also pinned in
``tests/consolidation/test_other_mission_status_guard.py``.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import (
    _BANNER,
    _CLI,
    _Mission,
    _commit_specs,
    _env,
    _git,
    _sk,
    _workspace_for,
    lanes_of,
    on_target,
)
from tests.integration.test_accept_consolidate_canceled_lane_7881 import _wp_file

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_OTHER_DIR = "kitty-specs/other-mission"
_OTHER_EVENTS = f"{_OTHER_DIR}/status.events.jsonl"
_OTHER_STATUS_JSON = f"{_OTHER_DIR}/status.json"
_OTHER_BYTES = '{"event_id": "01OTHERMISSIONEVENT"}\n'
_CODE = "OTHER_MISSION_STATUS_CHANGED"


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read the refusal at a wide terminal: Rich wraps at the width, which could split a token inside a command."""
    monkeypatch.setenv("COLUMNS", "2000")


def _setup(tmp_path: Path) -> _Mission:
    """A coord Mission with one work package (WP01 owns ``src/m1/**``); another Mission's event log is on ``main``."""
    env = _env(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _sk((repo, env), "init", "--ai", "claude", "--non-interactive", check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "shared.py").write_text("A = 1\n", encoding="utf-8")
    (repo / _OTHER_DIR).mkdir(parents=True)
    (repo / _OTHER_EVENTS).write_text(_OTHER_BYTES, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", "--topology", "coord"),
        *("--branch-strategy", "already-confirmed", "--target-branch", "main", "--friendly-name", "fx"),
        *("--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    slug = json.loads(created.stdout)["mission_slug"]
    fd = repo / "kitty-specs" / slug
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (fd / "tasks").mkdir(exist_ok=True)
    (fd / "tasks.md").write_text("# Tasks\n\n## Work Package WP01: WP01\n\n**Dependencies**: None\n\nRequirement refs: FR-001\n\n- [ ] T1 do\n\n", encoding="utf-8")
    (fd / "tasks" / "WP01-m1.md").write_text(_wp_file("WP01", "T1", "src/m1/**", []), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "planning")
    mission = _Mission(repo, env, slug, fd)
    _sk(mission, "agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    (tmp_path / "analysis.md").write_text("# Analysis\n\nNo blocking findings.\n", encoding="utf-8")
    _sk(mission, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(tmp_path / "analysis.md"))
    _commit_specs(repo)
    return mission


def _implement(mission: _Mission, *, stray: dict[str, str]) -> None:
    """Claim WP01 and commit its owned file plus *stray* (path -> content) on its lane."""
    _sk(mission, "agent", "action", "implement", "WP01", "--agent", "alice", "--mission", mission.slug, check=True)
    checkout = _workspace_for(mission, "WP01")
    (checkout / "src" / "m1").mkdir(parents=True, exist_ok=True)
    (checkout / "src" / "m1" / "real.py").write_text("X = 1\n", encoding="utf-8")
    for relpath, content in stray.items():
        (checkout / relpath).parent.mkdir(parents=True, exist_ok=True)
        (checkout / relpath).write_text(content, encoding="utf-8")
    _git(checkout, "add", "--", "src", *stray)
    _git(checkout, "commit", "-qm", "feat(WP01): implement")


def _review(mission: _Mission, *, implementer: str = "alice", reviewer: str = "bob") -> None:
    """Submit WP01 for review and have an independent reviewer claim and approve it (the human step)."""
    slug = mission.slug
    _sk(mission, "agent", "tasks", "mark-status", "T1", "--status", "done", "--mission", slug)
    _sk(mission, "agent", "tasks", "move-task", "WP01", "--to", "for_review", "--agent", implementer, "--note", "done", "--force", "--mission", slug, check=True)
    _approve(mission, reviewer)


def _approve(mission: _Mission, reviewer: str = "bob") -> None:
    _sk(mission, "agent", "action", "review", "WP01", "--agent", reviewer, "--mission", mission.slug, check=True)
    _sk(mission, "agent", "tasks", "move-task", "WP01", "--to", "approved", "--agent", reviewer, "--note", "lgtm", "--force", "--mission", mission.slug, check=True)
    _commit_specs(mission.repo)


def _consolidate(mission: _Mission) -> tuple[int, str]:
    proc = _sk(mission, "consolidate", "--mission", mission.slug)
    return proc.returncode, proc.stdout + proc.stderr


def _recovery_commands(output: str, path: str) -> list[str]:
    """The commands (backticked) of the printed recovery for *path*, in order.

    The clause is ``OTHER_MISSION_STATUS_CHANGED: file '<path>' ...; <recovery>``; the recovery
    runs to the next clause (``; OTHER_...``/``; file ...``) or the end of the reconciliation line.
    Rich may wrap the line, so the output is unwrapped first.
    """
    flat = re.sub(r"\s*\n\s*", " ", output)
    start = flat.find(f"{_CODE}: file '{path}'")
    assert start != -1, f"no {_CODE} clause names {path}:\n{output[-4000:]}"
    clause = flat[start:]
    recovery = clause[clause.index("; ") + 2 :]
    end = recovery.find(". Every branch this consolidation moved")
    recovery = recovery[: end if end != -1 else None]
    commands = re.findall(r"`([^`]+)`", recovery)
    assert commands, f"the recovery for {path} prints no command: {recovery}"
    return commands


def _run(mission: _Mission, command: str, cwd: Path, agent: str) -> subprocess.CompletedProcess[str]:
    """Run one printed command exactly as printed, with ``<agent>`` filled in; ``spec-kitty`` is the real CLI."""
    assert "<" not in command.replace("<agent>", ""), f"unfilled placeholder in printed command: {command}"
    argv = shlex.split(command.replace("<agent>", agent))
    if argv[0] == "spec-kitty":
        argv = [*_CLI, *argv[1:]]
    proc = subprocess.run(argv, cwd=cwd, env=mission.env, capture_output=True, text=True, timeout=400)
    assert proc.returncode == 0, f"printed recovery step failed: {command}\nrc={proc.returncode}\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}"
    return proc


def _checkout_named_in(output: str) -> Path:
    """The lane checkout ``implement`` printed on its ``Workspace:`` line (the step the recovery names)."""
    match = re.search(r"Workspace: cd (\S+)", output)
    assert match, f"implement printed no Workspace line:\n{output[-3000:]}"
    return Path(match.group(1))


def _blob(mission: _Mission, ref: str, path: str) -> str | None:
    probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}:{path}"], cwd=mission.repo, capture_output=True, text=True)
    return probe.stdout.strip() if probe.returncode == 0 else None


@pytest.mark.parametrize(("stray_path", "undo"), [(_OTHER_EVENTS, "git checkout main -- "), (_OTHER_STATUS_JSON, "git rm -q -- ")], ids=["modified", "added"])
def test_lane_carried_change_recovers_as_printed(tmp_path: Path, stray_path: str, undo: str) -> None:
    mission = _setup(tmp_path)
    before = _blob(mission, "main", stray_path)
    _implement(mission, stray={stray_path: '{"rewritten": true}\n'})
    _review(mission)

    rc, output = _consolidate(mission)
    assert rc != 0 and _CODE in output and _BANNER not in output, output[-4000:]
    commands = _recovery_commands(output, stray_path)
    assert f"{undo}{stray_path}" in commands, commands
    assert len(commands) == 7, commands  # move back, implement, undo, commit, submit, clear the record, re-run

    move_back, implement, undo_cmd, commit, submit, clear, rerun = commands
    _run(mission, move_back, mission.repo, "operator")
    lane_checkout = _checkout_named_in(_run(mission, implement, mission.repo, "alice").stdout)
    assert lane_checkout.is_dir() and lane_checkout.name.endswith("-lane-a"), lane_checkout
    _run(mission, undo_cmd, lane_checkout, "alice")
    _run(mission, commit, lane_checkout, "alice")
    _commit_specs(mission.repo)
    _run(mission, submit, mission.repo, "alice")
    _approve(mission)  # the independent reviewer approves again (a person's step, not a printed command)
    _run(mission, clear, mission.repo, "alice")

    landed = _run(mission, rerun, mission.repo, "alice")
    assert _BANNER in landed.stdout + landed.stderr, (landed.stdout + landed.stderr)[-4000:]
    assert lanes_of(mission) == {"WP01": "done"}
    assert on_target(mission, "src/m1/real.py"), "the approved work must land"
    assert _blob(mission, "main", stray_path) == before, "the other Mission's status file must be as it was"


@pytest.mark.parametrize(("stray_path", "undo"), [(_OTHER_STATUS_JSON, "git rm -q -- "), (_OTHER_EVENTS, "git checkout main -- ")], ids=["added", "modified"])
def test_mission_branch_change_recovers_as_printed(tmp_path: Path, stray_path: str, undo: str) -> None:
    mission = _setup(tmp_path)
    before = _blob(mission, "main", stray_path)
    _implement(mission, stray={})
    _review(mission)
    # A commit on the Mission branch outside every lane, in the checkout that holds it.
    worktrees = _git(mission.repo, "worktree", "list", "--porcelain")
    mission_branch = json.loads((mission.feature_dir / "lanes.json").read_text(encoding="utf-8"))["mission_branch"]
    holder = next(Path(block.split("\n")[0].removeprefix("worktree ")) for block in worktrees.split("\n\n") if f"branch refs/heads/{mission_branch}" in block)
    (holder / stray_path).parent.mkdir(parents=True, exist_ok=True)
    (holder / stray_path).write_text('{"rewritten": true}\n', encoding="utf-8")
    _git(holder, "add", "--", stray_path)
    _git(holder, "commit", "-qm", "stray change to another Mission's status")

    rc, output = _consolidate(mission)
    assert rc != 0 and _CODE in output and _BANNER not in output, output[-4000:]
    commands = _recovery_commands(output, stray_path)
    assert commands[0] == "git worktree list" and f"{undo}{stray_path}" in commands, commands
    listed, undo_cmd, commit, clear, rerun = commands
    shown = _run(mission, listed, mission.repo, "alice").stdout
    assert f"[{mission_branch}]" in shown, shown
    _run(mission, undo_cmd, holder, "alice")
    _run(mission, commit, holder, "alice")
    _run(mission, clear, mission.repo, "alice")

    landed = _run(mission, rerun, mission.repo, "alice")
    assert _BANNER in landed.stdout + landed.stderr, (landed.stdout + landed.stderr)[-4000:]
    assert lanes_of(mission) == {"WP01": "done"}
    assert on_target(mission, "src/m1/real.py")
    assert _blob(mission, "main", stray_path) == before
