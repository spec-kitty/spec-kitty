"""#8260: a planning-only default Mission is accepted on its own Mission branch.

Since #7860 a default Mission's planning lane writes to its Mission branch until it lands, and
``mission create`` checks that branch out. The acceptance branch gate admitted the Mission branch
only for a Mission with code, so a planning-only default Mission was refused in the checkout its
own ``meta.json`` and ``lanes.json`` name, and no other route recorded its acceptance (the target
branch refuses ``PLANNING_CHECKOUT_MISSING``; after consolidation ``CONSOLIDATION_ALREADY_CLOSED``).

The gate now also admits the Mission branch when it is the planning lane's write branch
(``mission_runtime.planning_write_ref``, the one #7860 rule). Drives the REAL CLI end to end in an
isolated HOME:

* :func:`test_planning_only_default_mission_accepts_then_consolidates` -- the reproduction: host
  ``accept`` on the Mission branch records acceptance, then ``consolidate`` lands the Mission.
* :func:`test_orchestrator_api_accepts_the_same_mission` -- ``orchestrator-api accept-mission``
  shares the gate and accepts it too.
* :func:`test_an_explicit_topology_mission_still_refuses_on_a_foreign_branch` -- negative: an
  explicit-topology planning-only Mission whose planning lane writes to the target is still
  refused on a branch that is not its write branch.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

# Each case drives a dozen real CLI calls on a fresh repository (pytest.ini: mark, never raise the default).
pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(900)]

_CLI = [sys.executable, "-m", "specify_cli"]
_OWNED = "docs/design/note.md"
_BRANCH_REFUSAL = "Acceptance must run on mission or target branch"


@dataclass(frozen=True)
class _Mission:
    repo: Path
    env: dict[str, str]
    slug: str

    @property
    def feature_dir(self) -> Path:
        return self.repo / "kitty-specs" / self.slug

    def meta(self) -> dict[str, object]:
        loaded: dict[str, object] = json.loads((self.feature_dir / "meta.json").read_text(encoding="utf-8"))
        return loaded


def _env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        HOME=str(home / "home"),
        XDG_CONFIG_HOME=str(home / "xc"),
        XDG_CACHE_HOME=str(home / "xcache"),
        XDG_DATA_HOME=str(home / "xd"),
        SPEC_KITTY_NO_UPGRADE_CHECK="1",
        SPEC_KITTY_WORKTREE_REMOVAL_DELAY="0",
        COLUMNS="500",
    )
    for key in ("home", "xc", "xcache", "xd"):
        (home / key).mkdir(parents=True, exist_ok=True)
    return env


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _sk(repo: Path, env: dict[str, str], *args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run([*_CLI, *args], cwd=repo, env=env, capture_output=True, text=True, timeout=400)
    if check and proc.returncode != 0:
        raise AssertionError(f"fixture step failed: spec-kitty {' '.join(args)}\nrc={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
    return proc


def _flat(proc: subprocess.CompletedProcess[str]) -> str:
    return " ".join((proc.stdout + proc.stderr).split())


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    if _git(repo, "diff", "--cached", "--name-only"):
        _git(repo, "commit", "-qm", message)


def _approved_planning_only_mission(tmp_path: Path, *, topology: str | None = None) -> _Mission:
    """One planning-artifact WP, implemented by ``alice`` and approved by ``bob``.

    Without *topology* it is a default Mission (one topic branch, settled ``single_branch``); with
    *topology* it is an explicit-topology Mission.
    """
    env = _env(tmp_path)
    if topology is not None:
        env["SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS"] = "1"
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _sk(repo, env, "init", "--ai", "claude", "--non-interactive", check=True)
    # The software-dev path conventions (src/, tests/) exist before the Mission starts.
    for keep in ("README.md", "src/.gitkeep", "tests/.gitkeep"):
        (repo / keep).parent.mkdir(parents=True, exist_ok=True)
        (repo / keep).write_text("# fixture\n" if keep == "README.md" else "", encoding="utf-8")
    _commit_all(repo, "init")
    explicit = ("--topology", topology) if topology is not None else ()
    created = _sk(
        repo,
        env,
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", *explicit),
        *("--branch-strategy", "already-confirmed", "--target-branch", "main", "--friendly-name", "fx"),
        *("--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    mission = _Mission(repo, env, json.loads(created.stdout)["mission_slug"])
    fd = mission.feature_dir
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: a design note exists.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nOne design note, no code.\n", encoding="utf-8")
    (fd / "contracts").mkdir(exist_ok=True)
    (fd / "contracts" / ".gitkeep").write_text("", encoding="utf-8")
    (fd / "tasks").mkdir(exist_ok=True)
    (fd / "tasks.md").write_text(
        "# Tasks\n\n## Work Package WP01: note\n\n**Dependencies**: None\n\nRequirement refs: FR-001\n\n- [ ] T1 write\n", encoding="utf-8"
    )
    (fd / "tasks" / "WP01-note.md").write_text(
        "---\nwork_package_id: WP01\ntitle: note\ndependencies: []\nrequirement_refs: [FR-001]\n"
        "execution_mode: planning_artifact\nauthoritative_surface: docs/design/\n"
        f"owned_files:\n  - docs/design/**\ncreate_intent:\n  - {_OWNED}\nsubtasks:\n  - T1\n---\n# WP01\n\n- [ ] T1 write\n",
        encoding="utf-8",
    )
    _commit_all(repo, "planning")
    _sk(repo, env, "agent", "mission", "finalize-tasks", "--mission", mission.slug, "--json", check=True)
    report = tmp_path / "analysis.md"
    report.write_text(
        "---\nschema: analysis-findings/v1\nfindings: []\ncounts: {critical: 0, high: 0, medium: 0, low: 0, info: 0}\n---\n\n"
        "## Specification Analysis Report\n\nNo findings.\n",
        encoding="utf-8",
    )
    _sk(repo, env, "agent", "mission", "record-analysis", "--mission", mission.slug, "--input-file", str(report), check=True)
    _commit_all(repo, "analysis")
    _sk(repo, env, "agent", "action", "implement", "WP01", "--agent", "alice", "--mission", mission.slug, check=True)
    (repo / _OWNED).parent.mkdir(parents=True, exist_ok=True)
    (repo / _OWNED).write_text("# Design note\n", encoding="utf-8")
    _git(repo, "add", "--", _OWNED)
    _git(repo, "commit", "-qm", "feat(WP01): design note")
    _sk(repo, env, "agent", "tasks", "mark-status", "T1", "--wp", "WP01", "--status", "done", "--mission", mission.slug, check=True)
    _commit_all(repo, "status residue")
    _sk(repo, env, "agent", "tasks", "move-task", "WP01", "--to", "for_review", "--agent", "alice", "--note", "done", "--mission", mission.slug, check=True)
    _sk(repo, env, "agent", "action", "review", "WP01", "--agent", "bob", "--mission", mission.slug, check=True)
    _sk(repo, env, "agent", "tasks", "move-task", "WP01", "--to", "approved", "--agent", "bob", "--note", "ok", "--mission", mission.slug, check=True)
    assert _git(repo, "status", "--porcelain") == "", "fixture: the checkout is clean before accept"
    return mission


def _assert_default_on_mission_branch(mission: _Mission) -> str:
    meta = mission.meta()
    assert meta.get("topology_source") == "default", f"fixture: a Mission created without --topology; meta={meta}"
    lanes = json.loads((mission.feature_dir / "lanes.json").read_text(encoding="utf-8"))
    assert lanes["planning_artifact_wps"] == ["WP01"] and [lane["lane_id"] for lane in lanes["lanes"]] == ["lane-planning"], (
        f"fixture: planning-only; lanes={lanes}"
    )
    branch = _git(mission.repo, "rev-parse", "--abbrev-ref", "HEAD")
    assert branch == meta.get("mission_branch") and branch != "main", f"fixture: the checkout is on the Mission branch; branch={branch} meta={meta}"
    assert subprocess.run(["git", "cat-file", "-e", f"main:{_OWNED}"], cwd=mission.repo, capture_output=True).returncode != 0, (
        "fixture: the planning work is not on the target yet"
    )
    return branch


def test_planning_only_default_mission_accepts_then_consolidates(tmp_path: Path) -> None:
    mission = _approved_planning_only_mission(tmp_path)
    _assert_default_on_mission_branch(mission)

    accepted = _sk(mission.repo, mission.env, "accept", "--mission", mission.slug, "--json")

    assert _BRANCH_REFUSAL not in _flat(accepted), f"#8260: the Mission branch is the planning lane's write branch. output:\n{_flat(accepted)[-3000:]}"
    assert accepted.returncode == 0, f"accept must succeed on the Mission branch. output:\n{_flat(accepted)[-3000:]}"
    assert mission.meta().get("accepted_at"), "accept must record the acceptance in meta.json"

    consolidated = _sk(mission.repo, mission.env, "consolidate", "--mission", mission.slug)

    assert consolidated.returncode == 0, f"an accepted planning-only Mission consolidates. output:\n{_flat(consolidated)[-3000:]}"
    assert _git(mission.repo, "show", f"main:{_OWNED}") == "# Design note", "the planning work lands on the target"


def test_orchestrator_api_accepts_the_same_mission(tmp_path: Path) -> None:
    mission = _approved_planning_only_mission(tmp_path)
    _assert_default_on_mission_branch(mission)

    accepted = _sk(mission.repo, mission.env, "orchestrator-api", "accept-mission", "--mission", mission.slug, "--actor", "carol")
    envelope = json.loads(accepted.stdout)

    assert envelope.get("success") is True, f"#8260: orchestrator-api shares the branch gate. envelope={envelope} stderr={accepted.stderr[-2000:]}"
    assert mission.meta().get("accepted_at"), "accept-mission must record the acceptance in meta.json"


def test_an_explicit_topology_mission_still_refuses_on_a_foreign_branch(tmp_path: Path) -> None:
    """Negative: where the planning lane writes to the target, a branch that is neither is still refused."""
    mission = _approved_planning_only_mission(tmp_path, topology="single_branch")
    meta = mission.meta()
    assert meta.get("topology_source") != "default", f"fixture: an explicit-topology Mission; meta={meta}"
    _git(mission.repo, "switch", "-q", "-c", "kitty/mission-foreign")

    refused = _sk(mission.repo, mission.env, "accept", "--mission", mission.slug, "--json")

    assert refused.returncode != 0, f"accept must refuse on a foreign branch. output:\n{_flat(refused)[-3000:]}"
    assert _BRANCH_REFUSAL in _flat(refused), f"output:\n{_flat(refused)[-3000:]}"
    assert not mission.meta().get("accepted_at"), "nothing is recorded"
