"""#7971 / #7990: ``agent issue-verdict`` never prints ``OK`` for a verdict that did not reach its destination.

* #7971 -- the write resolves to the Mission's target branch, which is not the branch checked out
  here (the operator is on ``main`` after the target was published), so the commit refuses. The
  command used to print ``OK #108 -> fixed (error, surface=develop)`` and leave
  ``issue-matrix.json`` modified and uncommitted on ``main``. It now prints ``Not recorded``,
  puts the file back, names the branch to check out, and the printed route records the verdict.
* #7990 -- after ``consolidate --keep-branch --keep-worktree`` the retained coordination branch is
  still the write surface, so the verdict commits there and never reaches the target. The command
  used to print ``OK ... (committed, surface=kitty/mission-<slug>)`` and exit 0. It now exits 1
  with ``Not landed``, names the commit, and prints the commands that land it on the target.

Each case drives the REAL CLI in an isolated HOME on a real git repository, and executes the
printed recovery as printed (in the checkout the text names).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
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
    # The operator publishes the target into main and works from main (the #7971 shape).
    _git(mission.repo, "checkout", "-q", "main")
    _git(mission.repo, "merge", "-q", "--no-edit", "develop")

    refused = _sk(mission, *_verdict_args(mission, "fixed"))
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output
    assert "OK" not in refused.stdout, f"#7971: a write that was not committed must not print OK:\n{output}"
    assert "Not recorded" in output and "surface=develop" in output, output
    assert _git(mission.repo, "status", "--porcelain") == "", f"#7971: the refused write left a modified file:\n{output}"
    assert "was put back to its previous content" in output, output

    # The printed route: switch to the named branch, run the same command again.
    (checkout,) = re.findall(r"`(git checkout [^`]+)`", " ".join(output.split()))
    _run(mission, checkout, mission.repo)
    recorded = _sk(mission, *_verdict_args(mission, "fixed"))
    assert recorded.returncode == 0 and "OK" in recorded.stdout, recorded.stdout + recorded.stderr
    assert _verdict_on(mission, "develop") == "fixed"


def test_7990_verdict_on_a_retained_branch_is_reported_not_landed_and_the_printed_commands_land_it(tmp_path: Path) -> None:
    mission = _setup(tmp_path, target="main")
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, "--keep-branch", "--keep-worktree", "--yes")
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    assert _verdict_on(mission, "main") == "in-mission"

    stranded = _sk(mission, *_verdict_args(mission, "fixed"))
    output = stranded.stdout + stranded.stderr
    assert stranded.returncode != 0, f"#7990: a verdict that never reaches the target must not exit 0:\n{output}"
    assert "OK" not in stranded.stdout, output
    assert "Not landed" in output, output
    mission_branch = f"kitty/mission-{mission.slug}"
    assert _verdict_on(mission, mission_branch) == "fixed", "the commit itself is kept on the retained branch"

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
