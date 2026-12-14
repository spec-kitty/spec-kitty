"""#7971 / #7990: ``agent issue-verdict`` never prints ``OK`` for a verdict that did not reach its destination.

* #7971 -- the write cannot commit from the checkout the operator is in, so the command used to
  print ``OK #108 -> fixed (error, surface=develop)`` and leave ``issue-matrix.json`` modified and
  uncommitted. It now prints ``Not recorded``, leaves no modified file, and the printed route
  records the verdict. Since #8149 a closed Mission's verdict lands on the invoking checkout's
  branch, so the refusing shape is a protected ``main`` (route: a topic branch); on an unprotected
  ``main`` that carries the landing the verdict commits there and is reported ``OK``, not
  ``Not landed``.
* #7990 -- after ``consolidate --keep-branch --keep-worktree`` the verdict used to commit on the
  retained coordination branch, print ``OK`` and exit 0 while the target kept the old row. Since
  #8149 a closed Mission's verdict commits on the invoking checkout's branch, so it reaches the
  target and the retained branch never moves.

Each case drives the REAL CLI in an isolated HOME on a real git repository; a printed recovery is
executed as printed (in the checkout the text names).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import _Mission, _commit_specs, _env, _git, _sk, drive
from tests.integration.test_accept_consolidate_canceled_lane_7881 import _wp_file

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_ISSUE = "#108"


def _setup(tmp_path: Path, *, target: str) -> _Mission:
    """A coord Mission (one WP owning ``src/m1/**``) targeting *target*, with an ``in-mission`` row for #108."""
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
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    if target != "main":
        _git(repo, "checkout", "-q", "-b", target)
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", "--topology", "coord"),
        *("--branch-strategy", "already-confirmed", "--target-branch", target, "--friendly-name", "fx"),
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
    _sk(mission, *_verdict_args(mission, "in-mission"), check=True)
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    return mission


def _verdict_args(mission: _Mission, verdict: str) -> tuple[str, ...]:
    return (
        *("agent", "issue-verdict", "--mission", mission.slug, "--issue", _ISSUE, "--verdict", verdict),
        *("--actor", "core", "--wp", "WP01", "--evidence-ref", "PR #1"),
    )


def _verdict_on(mission: _Mission, ref: str) -> str:
    shown = subprocess.run(["git", "show", f"{ref}:kitty-specs/{mission.slug}/issue-matrix.json"], cwd=mission.repo, capture_output=True, text=True, check=True)
    assert _ISSUE in shown.stdout, shown.stdout
    match = re.search(r'"' + re.escape(_ISSUE) + r'"\s*:\s*\{[^}]*?"verdict"\s*:\s*"([^"]+)"', shown.stdout, flags=re.S)
    assert match, shown.stdout
    return match.group(1)


def _run(mission: _Mission, command: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run one printed git command exactly as printed (a pipeline runs in a shell)."""
    argv = ["bash", "-c", command] if "|" in command else shlex.split(command)
    proc = subprocess.run(argv, cwd=cwd, env=mission.env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"printed step failed: {command}\n{proc.stdout}\n{proc.stderr}"
    return proc


def test_7971_refused_write_is_not_reported_ok_and_leaves_no_modified_file(tmp_path: Path) -> None:
    mission = _setup(tmp_path, target="develop")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    # The operator publishes the target into a protected ``main`` and works from there. A closed
    # Mission's verdict lands on the invoking checkout's branch (#8149), and ``main`` is protected,
    # so the write refuses (the fixture's protected-branch bypass is dropped for these calls).
    _git(mission.repo, "checkout", "-q", "main")
    _git(mission.repo, "merge", "-q", "--no-edit", "develop")
    config = mission.repo / ".kittify" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "\nprotection:\n  protected_branches:\n    - main\n", encoding="utf-8")
    _git(mission.repo, "commit", "-qam", "protect main")
    guarded = replace(mission, env={k: v for k, v in mission.env.items() if k != "SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS"})

    refused = _sk(guarded, *_verdict_args(guarded, "fixed"))
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output
    assert "OK" not in refused.stdout, f"#7971: a write that was not committed must not print OK:\n{output}"
    assert "Not recorded" in output and "PROTECTED_BRANCH_REFUSED" in output, output
    assert _git(mission.repo, "status", "--porcelain") == "", f"#7971: the refused write left a modified file:\n{output}"
    assert _verdict_on(mission, "main") == "in-mission"

    # The printed route: a topic branch made here, then the same command again.
    route = f"git -C {mission.repo} switch -c <topic>"
    assert f"`{route}`".replace(" ", "") in "".join(output.split()), output
    _run(mission, route.replace("<topic>", "verdict/108"), mission.repo)
    recorded = _sk(guarded, *_verdict_args(guarded, "fixed"))
    assert recorded.returncode == 0 and "OK" in recorded.stdout, recorded.stdout + recorded.stderr
    assert _verdict_on(mission, "verdict/108") == "fixed"


def test_7971_verdict_on_the_primary_branch_a_published_mission_landed_on_is_reported_ok(tmp_path: Path) -> None:
    """#8149: a verdict committed on the branch the Mission was published to has landed.

    The target (``develop``) was merged into ``main`` and kept, and the operator works from
    ``main``. ``main`` carries the landing, so the verdict commits there; that is not a
    stranded commit, and the command must say ``OK`` and exit 0, not ``Not landed``.
    """
    mission = _setup(tmp_path, target="develop")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    _git(mission.repo, "checkout", "-q", "main")
    _git(mission.repo, "merge", "-q", "--no-edit", "develop")

    recorded = _sk(mission, *_verdict_args(mission, "fixed"))
    output = recorded.stdout + recorded.stderr
    assert recorded.returncode == 0, output
    assert "OK" in recorded.stdout and "Not landed" not in output, output
    assert _verdict_on(mission, "main") == "fixed"
    assert _git(mission.repo, "status", "--porcelain") == "", output


def test_7990_verdict_after_consolidation_with_a_retained_branch_lands_on_the_target(tmp_path: Path) -> None:
    """#7990 under #8149: the retained coordination branch is no longer the write surface.

    After ``consolidate --keep-branch --keep-worktree`` the verdict used to commit on the retained
    coordination branch, which nothing integrates. Since #8149 a closed Mission's verdict commits
    on the invoking checkout's branch, here ``main`` (the target, which carries the landing): it
    reaches the target directly, and the retained branch does not move.
    """
    mission = _setup(tmp_path, target="main")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--keep-branch", "--keep-worktree", "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    assert _verdict_on(mission, "main") == "in-mission"
    mission_branch = f"kitty/mission-{mission.slug}"
    retained_tip = _git(mission.repo, "rev-parse", mission_branch)

    recorded = _sk(mission, *_verdict_args(mission, "fixed"))
    output = recorded.stdout + recorded.stderr
    assert recorded.returncode == 0, output
    assert "OK" in recorded.stdout and "Not landed" not in output, output
    assert _verdict_on(mission, "main") == "fixed", "#7990: the verdict must reach the target"
    assert _git(mission.repo, "rev-parse", mission_branch) == retained_tip, "no commit is stranded on the retained branch"
    assert _git(mission.repo, "status", "--porcelain") == "", output


def _retained_checkout(mission: _Mission, branch: str) -> Path:
    """The retained worktree that holds *branch* (``consolidate --keep-worktree``)."""
    listing = _git(mission.repo, "worktree", "list", "--porcelain")
    paths = [block.split("\n")[0].removeprefix("worktree ") for block in listing.split("\n\n") if f"branch refs/heads/{branch}" in block]
    assert paths, f"no retained checkout holds {branch}:\n{listing}"
    return Path(paths[0])


def _stranded_verdict(mission: _Mission, branch: str) -> str:
    """Run the verdict inside the retained checkout of *branch*; assert it is reported ``Not landed``.

    #8149 refuses a checkout whose branch does not carry the landing, so the operator first brings
    the target into the retained branch (the only shape in which a verdict commits there).
    """
    checkout = _retained_checkout(mission, branch)
    merged = subprocess.run(["git", "merge", "-q", "--no-edit", "-X", "theirs", "main"], cwd=checkout, capture_output=True, text=True, check=False)
    assert merged.returncode == 0, merged.stdout + merged.stderr
    stranded = _sk((checkout, mission.env), *_verdict_args(mission, "fixed"))
    output = stranded.stdout + stranded.stderr
    assert stranded.returncode == 1, f"a verdict that never reaches the target must exit 1:\n{output}"
    assert "OK" not in stranded.stdout and "Not landed" in output, output
    assert _verdict_on(mission, branch) == "fixed", "the commit itself is kept on the retained branch"
    assert _verdict_on(mission, "main") == "in-mission"
    return output


def test_7990_verdict_run_in_the_retained_coordination_worktree_is_not_landed_and_the_printed_commands_land_it(tmp_path: Path) -> None:
    mission = _setup(tmp_path, target="main")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--keep-branch", "--keep-worktree", "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]

    output = _stranded_verdict(mission, f"kitty/mission-{mission.slug}")
    lines = output.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("To land it"))
    commands = [line.strip() for line in lines[start + 1 :] if line.strip().startswith("git ")]
    assert commands[0].startswith("git diff ") and commands[1].startswith("git commit "), commands
    # Operator ruling 2026-12-11: the printed commit is an operator step, not a licence to bypass protection.
    assert "does not authorise bypassing branch protection" in " ".join(output.split()), output
    for command in commands:
        _run(mission, command, mission.repo)  # the repository root checkout holds main

    assert _verdict_on(mission, "main") == "fixed", "the printed commands must land the verdict on the target"
    assert _git(mission.repo, "status", "--porcelain") == ""


def test_7990_verdict_run_in_a_retained_lane_worktree_is_not_landed(tmp_path: Path) -> None:
    mission = _setup(tmp_path, target="main")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--keep-branch", "--keep-worktree", "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    branches = _git(mission.repo, "branch", "--format=%(refname:short)").split()
    lane_branches = [b for b in branches if b.startswith(f"kitty/mission-{mission.slug}") and "-lane-" in b]
    assert lane_branches, _git(mission.repo, "branch")

    _stranded_verdict(mission, lane_branches[0])
