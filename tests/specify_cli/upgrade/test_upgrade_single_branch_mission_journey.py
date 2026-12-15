"""A default ``single_branch`` Mission is not stranded by a stale project, through the real CLI (R-3).

A default Mission on a protected target checks out ``kitty/mission-<slug>-<mid8>`` in the
repository root checkout. A stale project blocks every Mission command at the compatibility
gate (exit 4, "run upgrade"), and the gate reads ``.kittify/metadata.yaml`` from the
*current* checkout. During planning no work package is claimed, so no review window covers an
upgrade commit and ``upgrade`` refuses on the Mission branch (the ``write_branch_bound`` window
guarantee). That refusal is only safe if its printed recovery gets the operator through the gate
and on to claiming a work package, which itself needs a Mission command past the gate.

This runs that journey with every step a real process, executing the printed recovery as printed:

1. ``init`` and commit a project; ``agent mission create`` a default Mission;
   a newer CLI then finds the schema stale (``main`` stamped, merged into the Mission branch);
2. a Mission command is blocked by the gate (exit 4);
3. ``upgrade`` on the Mission branch refuses (``UPGRADE_ON_MISSION_BRANCH``) and prints the recovery;
4. the recovery runs; the Mission command passes the gate;
5. the Mission continues: spec, plan, tasks, ``finalize-tasks``, ``record-analysis``, then
   ``implement WP01`` claims the work package on the Mission branch;
6. WP01 is implemented, moved to review, approved by a different identity, and a real
   ``consolidate`` lands the Mission on ``main``: the ``git merge main`` of the recovery
   is not refused as unreviewed content (no ``LANE_MOVED_AFTER_APPROVAL``, closed-world
   or window refusal).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests._meta_write_support import record_fixture_acceptance

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SRC = Path(__file__).resolve().parents[3] / "src"
_GATE_BLOCKED = 4


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        PYTHONPATH=str(_SRC),
        SPEC_KITTY_TEST_MODE="1",
        SPEC_KITTY_NO_NAG="1",
        SPEC_KITTY_NO_UPGRADE_CHECK="1",
        SPEC_KITTY_NON_INTERACTIVE="1",
        NO_COLOR="1",
    )
    env.pop("FORCE_COLOR", None)
    return env


def _cli(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "specify_cli", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=_env(),
        timeout=180,
        check=False,
    )


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _set_schema(root: Path, schema_version: int) -> None:
    path = root / ".kittify" / "metadata.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["spec_kitty"]["schema_version"] = schema_version
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _schema(root: Path) -> int:
    return int(yaml.safe_load((root / ".kittify" / "metadata.yaml").read_text(encoding="utf-8"))["spec_kitty"]["schema_version"])


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """A committed, current project on ``main``."""
    init = _cli(tmp_path, "init", "proj", "--ai", "claude", "--non-interactive")
    assert init.returncode == 0, init.stdout + init.stderr
    root = tmp_path / "proj"
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "T")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "project")
    return root


def _make_stale(root: Path) -> None:
    """Stamp the schema stale on ``main``, as a newer CLI finds it, and bring that into the checked-out branch."""
    branch = _git(root, "branch", "--show-current")
    _git(root, "switch", "-q", "main")
    _set_schema(root, 2)
    _git(root, "commit", "-q", "-am", "stale schema stamp")
    _git(root, "switch", "-q", branch)
    _git(root, "merge", "-q", "--no-edit", "main")


def _create_default_mission(root: Path) -> str:
    created = _cli(root, "agent", "mission", "create", "demo", "--json")
    assert created.returncode == 0, created.stdout + created.stderr
    payload = json.loads(created.stdout[created.stdout.index("{") :])
    assert payload["topology"] == "single_branch"
    assert _git(root, "branch", "--show-current") == payload["mission_branch"]
    return str(payload["mission_slug"])


def _mission_command(root: Path, slug: str) -> subprocess.CompletedProcess[str]:
    return _cli(root, "next", "--mission", slug, "--agent", "claude")


def _printed_recovery(output: str) -> list[str]:
    """The indented command lines of a refusal, in order."""
    return [line.strip() for line in output.splitlines() if line.startswith("  ") and line.strip()]


def _run_printed(root: Path, command: str) -> None:
    if command.startswith("git "):
        _git(root, *command.split()[1:])
    else:
        assert command == "spec-kitty upgrade", command
        ran = _cli(root, "upgrade", "--yes")
        assert ran.returncode == 0, ran.stdout + ran.stderr


_SPEC = (
    "# Spec\n\n## Functional Requirements\n\n| ID | Requirement | Status |\n|----|-------------|--------|\n| FR-001 | A greeting module returns hello. | Active |\n"
)
_WP = (
    "---\nwork_package_id: WP01\ntitle: Greeting\ndependencies: []\nrequirement_refs:\n- FR-001\n"
    "subtasks:\n- T001\nowned_files:\n- src/greeting/**\nauthoritative_surface: src/greeting/\n"
    "execution_mode: code_change\n---\n# WP01 Greeting\n"
)


def _ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_printed_recovery_gets_a_planning_phase_mission_through_the_gate_to_claiming_a_work_package(project: Path) -> None:
    slug = _create_default_mission(project)
    _make_stale(project)
    branch = _git(project, "branch", "--show-current")
    blocked = _mission_command(project, slug)
    assert blocked.returncode == _GATE_BLOCKED, blocked.stdout + blocked.stderr

    refused = _cli(project, "upgrade", "--yes")

    assert refused.returncode == 1, refused.stdout + refused.stderr
    assert "UPGRADE_ON_MISSION_BRANCH" in refused.stdout + refused.stderr
    recovery = _printed_recovery(refused.stdout + refused.stderr)
    assert recovery, refused.stdout + refused.stderr
    for command in recovery:
        _run_printed(project, command)
    assert _git(project, "branch", "--show-current") == branch, "the recovery ends on the Mission branch"
    assert _schema(project) == 3
    _ok(_mission_command(project, slug))

    mission_dir = project / "kitty-specs" / slug
    (mission_dir / "spec.md").write_text(_SPEC, encoding="utf-8")
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", "spec")
    _ok(_cli(project, "agent", "mission", "setup-plan", "--mission", slug, "--json"))
    (mission_dir / "tasks.md").write_text("# Tasks\n\n## WP01 Greeting\n\n- [ ] T001 Add the greeting module (FR-001)\n", encoding="utf-8")
    (mission_dir / "tasks" / "WP01-greeting.md").write_text(_WP, encoding="utf-8")
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", "plan and tasks")
    _ok(_cli(project, "agent", "mission", "finalize-tasks", "--mission", slug, "--json"))
    analysis = subprocess.run(
        [sys.executable, "-m", "specify_cli", "agent", "mission", "record-analysis", "--mission", slug, "--input-file", "-", "--agent", "claude"],
        cwd=project,
        input="# Analysis\n\nNo findings. FR-001 is covered by WP01.\n",
        capture_output=True,
        text=True,
        env=_env(),
        timeout=180,
        check=False,
    )
    _ok(analysis)

    claimed = _cli(project, "agent", "action", "implement", "WP01", "--mission", slug, "--agent", "claude")

    _ok(claimed)
    assert _git(project, "branch", "--show-current") == branch
    assert '"to_lane": "claimed"' in (mission_dir / "status.events.jsonl").read_text(encoding="utf-8")

    (project / "src" / "greeting").mkdir(parents=True)
    (project / "src" / "greeting" / "hello.py").write_text('def hello() -> str:\n    return "hello"\n', encoding="utf-8")
    _ok(_cli(project, "safe-commit", "src/greeting/hello.py", "-m", "feat(WP01): greeting", "--to-branch", branch))
    _ok(_cli(project, "agent", "tasks", "mark-status", "T001", "--wp", "WP01", "--status", "done", "--mission", slug))
    _ok(_cli(project, "agent", "tasks", "move-task", "WP01", "--to", "for_review", "--mission", slug, "--agent", "claude", "--note", "ready"))
    _ok(_cli(project, "agent", "action", "review", "WP01", "--mission", slug, "--agent", "codex"))
    _ok(_cli(project, "agent", "tasks", "move-task", "WP01", "--to", "approved", "--mission", slug, "--agent", "codex", "--note", "Review passed"))
    record_fixture_acceptance(project, slug)

    landed = _cli(project, "consolidate", "--mission", slug)

    output = landed.stdout + landed.stderr
    assert landed.returncode == 0, output
    for refusal in ("LANE_MOVED_AFTER_APPROVAL", "RESOLUTION_MERGE_UNREVIEWED", "APPROVED_CONTENT_MISSING"):
        assert refusal not in output
    assert "Reconciliation verified" in output
    assert _git(project, "show", "main:src/greeting/hello.py").strip().endswith('return "hello"')
