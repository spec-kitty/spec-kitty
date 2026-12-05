"""#7980: an explicit ``lanes_with_coord`` Mission's PRIMARY partition follows its planning branch.

ADR 2026-11-06-3 Amendment 2026-12-03 (operator ruling 2026-12-03, accepted 2026-12-04): PRIMARY
reads and writes of an explicit ``lanes_with_coord`` Mission that has not landed resolve to the
checkout holding its ``target_branch``; when no checkout holds it, the lookup and the read refuse
with ``PLANNING_CHECKOUT_MISSING``, never "no tasks directory" or "No mission found".

Driven end to end through the CLI (the source tree, via ``run_cli``) in a real repository whose
repository root checkout is moved back to ``main`` after planning.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(900)]

_TARGET = "mission/example"
_FORBIDDEN = ("has no tasks directory", "No mission found")
RunCli = Callable[..., subprocess.CompletedProcess[str]]


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check)


def _ok(result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert result.returncode == 0, f"{result.args}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    return result


def _json(result: subprocess.CompletedProcess[str]) -> dict[str, object]:
    text = result.stdout
    return cast("dict[str, object]", json.loads(text[text.index("{") :]))


def _error_code(payload: dict[str, object]) -> object:
    """The refusal code of either JSON error shape (``error_code``, or the ``{ok, error: {code}}`` contract)."""
    error = payload.get("error")
    return payload.get("error_code") or (error.get("code") if isinstance(error, dict) else None)


_READY_ANALYSIS = """---
schema: analysis-findings/v1
findings: []
counts: {critical: 0, high: 0, medium: 0, low: 0, info: 0}
---

## Specification Analysis Report

No findings (test fixture).
"""


@dataclass(frozen=True)
class ExplicitMission:
    repo: Path
    slug: str
    mid8: str

    @property
    def rel_dir(self) -> str:
        return f"kitty-specs/{self.slug}"


_SPEC = "# Spec: example\n\n## Functional Requirements\n\n| ID | Requirement |\n|----|-------------|\n| FR-001 | The tool prints hello. |\n"
_TASKS = "# Tasks\n\n## WP01: Hello\n\n- [ ] T001 write hello.py\n\nRequirements: FR-001\nDependencies: none\n"
_WP = (
    "---\nwork_package_id: WP01\ntitle: Hello\ndependencies: []\nrequirement_refs: [FR-001]\nsubtasks: [T001]\n"
    "owned_files: [src/hello.py]\ncreate_intent: [src/hello.py]\n---\n# WP01 Hello\n\n- [ ] T001 write src/hello.py\n"
)


def _build(tmp_path: Path, run_cli: RunCli) -> ExplicitMission:
    """A kittified repository with a finalized explicit ``lanes_with_coord`` Mission; the root back on ``main``."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    _ok(run_cli(repo, "init", "--ai", "claude", "--non-interactive"))
    _git(repo, "branch", _TARGET)
    created = _json(
        _ok(
            run_cli(
                repo,
                "agent",
                "mission",
                "create",
                "example",
                "--mission-type",
                "software-dev",
                "--topology",
                "lanes_with_coord",
                "--target-branch",
                _TARGET,
                "--friendly-name",
                "Example",
                "--purpose-tldr",
                "Deliver the example cleanly for the team.",
                "--purpose-context",
                "This mission delivers the example so the team can move forward with a clear outcome.",
                "--json",
            )
        )
    )
    slug = str(created["mission_slug"])
    mission = ExplicitMission(repo=repo, slug=slug, mid8=str(created["mission_id"])[:8])
    assert _git(repo, "branch", "--show-current").stdout.strip() == _TARGET  # #7979: create switched to the target
    mission_dir = repo / mission.rel_dir
    (mission_dir / "spec.md").write_text(_SPEC, encoding="utf-8")
    (mission_dir / "plan.md").write_text("# Plan: example\n\nWrite hello.py.\n", encoding="utf-8")
    (mission_dir / "tasks.md").write_text(_TASKS, encoding="utf-8")
    (mission_dir / "tasks" / "WP01-hello.md").write_text(_WP, encoding="utf-8")
    _git(repo, "add", "-A", mission.rel_dir)
    _git(repo, "commit", "-q", "-m", "plan")
    _ok(run_cli(repo, "agent", "mission", "finalize-tasks", "--mission", slug, "--json"))
    report = tmp_path / "analysis-report.md"
    report.write_text(_READY_ANALYSIS, encoding="utf-8")
    _ok(run_cli(repo, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(report), "--json"))
    _git(repo, "switch", "-q", "main")
    assert not (mission_dir / "meta.json").exists()
    return mission


def _assert_refused(result: subprocess.CompletedProcess[str]) -> str:
    out = result.stdout + result.stderr
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert f"git switch {_TARGET}" in " ".join(out.split()), out
    for forbidden in _FORBIDDEN:
        assert forbidden not in out, out
    return out


def test_root_less_held_elsewhere_is_found_by_mid8_and_read_from_the_holder(tmp_path: Path, run_cli: RunCli) -> None:
    mission = _build(tmp_path, run_cli)
    holder = tmp_path / "holder"
    _git(mission.repo, "worktree", "add", "-q", str(holder), _TARGET)

    status = _ok(run_cli(mission.repo, "agent", "tasks", "status", "--mission", mission.mid8, "--json"))
    assert "WP01" in status.stdout

    implement = run_cli(mission.repo, "agent", "action", "implement", "WP01", "--mission", mission.mid8, "--agent", "claude")
    out = implement.stdout + implement.stderr
    for forbidden in _FORBIDDEN:
        assert forbidden not in out, out
    assert implement.returncode == 0, out


def test_root_less_unheld_refuses_planning_checkout_missing(tmp_path: Path, run_cli: RunCli) -> None:
    mission = _build(tmp_path, run_cli)

    _assert_refused(run_cli(mission.repo, "agent", "action", "implement", "WP01", "--mission", mission.slug, "--agent", "claude"))
    _assert_refused(run_cli(mission.repo, "agent", "action", "implement", "WP01", "--mission", mission.mid8, "--agent", "claude"))
    status = run_cli(mission.repo, "agent", "tasks", "status", "--mission", mission.mid8, "--json")
    assert status.returncode != 0
    assert _error_code(_json(status)) == "PLANNING_CHECKOUT_MISSING", status.stdout
    # `next --json` reports through the global error envelope (`error`/`kind`/`path`), which
    # names the refusal by its message and kind -- never MISSION_NOT_FOUND or MISSION_META_READ_ERROR.
    nxt = run_cli(mission.repo, "next", "--agent", "claude", "--mission", mission.slug, "--json")
    assert nxt.returncode != 0
    envelope = _json(nxt)
    assert str(envelope.get("error", "")).startswith("PLANNING_CHECKOUT_MISSING:"), nxt.stdout
    assert envelope.get("kind") == "PlanningMetaNotCheckedOutError", nxt.stdout
    assert "MISSION_NOT_FOUND" not in nxt.stdout and "MISSION_META_READ_ERROR" not in nxt.stdout


def test_stale_untracked_root_copy_unheld_refuses_with_move_first_remedy(tmp_path: Path, run_cli: RunCli) -> None:
    """The reporter's layout: a stale untracked Mission directory in the root on main (#7980)."""
    mission = _build(tmp_path, run_cli)
    stale = mission.repo / mission.rel_dir
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "meta.json").write_text(_git(mission.repo, "show", f"{_TARGET}:{mission.rel_dir}/meta.json").stdout, encoding="utf-8")
    (stale / "decisions").mkdir()

    out = _assert_refused(run_cli(mission.repo, "agent", "action", "implement", "WP01", "--mission", mission.slug, "--agent", "claude"))
    assert "move the stale, untracked copy" in " ".join(out.split()), out

    # Following the printed remedy works: move the copy, then switch.
    shutil.rmtree(stale)
    _git(mission.repo, "switch", "-q", _TARGET)
    status = _ok(run_cli(mission.repo, "agent", "tasks", "status", "--mission", mission.slug, "--json"))
    assert "WP01" in status.stdout


def test_primary_write_from_the_root_lands_in_the_holder(tmp_path: Path, run_cli: RunCli) -> None:
    """A PRIMARY write (the decision ledger) follows the holder, never the root on main (US3-6)."""
    mission = _build(tmp_path, run_cli)
    holder = tmp_path / "holder"
    _git(mission.repo, "worktree", "add", "-q", str(holder), _TARGET)

    opened = _json(
        _ok(
            run_cli(
                mission.repo,
                "agent",
                "decision",
                "open",
                "--mission",
                mission.slug,
                "--flow",
                "plan",
                "--slot-key",
                "plan.example.q",
                "--input-key",
                "example_q",
                "--question",
                "Which?",
                "--json",
            )
        )
    )
    decision_id = str(opened["decision_id"])
    root_copy = mission.repo / mission.rel_dir
    assert not (root_copy / "meta.json").exists(), "nothing is written into the root checkout on main"
    assert not list(root_copy.glob("decisions/*")), "nothing is written into the root checkout on main"
    assert list((holder / mission.rel_dir / "decisions").glob(f"*{decision_id}*")), "the decision is recorded in the holder"


def test_landed_explicit_mission_is_read_where_the_root_has_it(tmp_path: Path, run_cli: RunCli) -> None:
    """A landed explicit Mission is not covered: a copy merged into main is read in place (R-3)."""
    mission = _build(tmp_path, run_cli)
    meta_path = mission.repo / mission.rel_dir / "meta.json"
    _git(mission.repo, "merge", "-q", "--no-ff", "-m", "land", _TARGET)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["merged_at"] = "2026-12-04T00:00:00+00:00"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    _git(mission.repo, "commit", "-qam", "record landing")

    status = _ok(run_cli(mission.repo, "agent", "tasks", "status", "--mission", mission.slug, "--json"))
    assert "WP01" in status.stdout


def test_spec_commit_from_the_root_commits_on_the_planning_branch_in_the_holder(tmp_path: Path, run_cli: RunCli) -> None:
    """US3-6: a PRIMARY write commits from the holder onto the planning branch; the root on main is untouched."""
    mission = _build(tmp_path, run_cli)
    holder = tmp_path / "holder"
    _git(mission.repo, "worktree", "add", "-q", str(holder), _TARGET)
    plan = holder / mission.rel_dir / "plan.md"
    plan.write_text("# Plan: example\n\nWrite hello.py, then say so.\n", encoding="utf-8")
    main_before = _git(mission.repo, "rev-parse", "main").stdout

    _ok(run_cli(mission.repo, "spec-commit", "--mission", mission.slug, "--message", "Refine the plan", str(plan)))

    assert "Write hello.py, then say so." in _git(mission.repo, "show", f"{_TARGET}:{mission.rel_dir}/plan.md").stdout
    assert _git(mission.repo, "rev-parse", "main").stdout == main_before
    assert _git(holder, "status", "--porcelain", "--", mission.rel_dir).stdout == ""
