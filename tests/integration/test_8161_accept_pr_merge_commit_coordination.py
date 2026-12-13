"""#8161: ``accept --mode pr --merge-commit`` on a coordination-topology Mission, through the real CLI.

The #8149 residual: ``accept`` records the landing in the middle of its own run (birth-cutover
stamp, then the PR-merge record, then the residual commit), so once the Mission reads as landed the
residual commit could route its coordination-side files somewhere nothing integrates, or refuse and
leave them dirty. This pins what actually happens on the supported journey:

* a default Mission targeting ``main`` settles to ``lanes_with_coord`` (three work packages), so its
  coordination branch is the Mission branch, held by the coordination worktree;
* its lanes are merged into the Mission branch and the Mission branch into ``main`` by a pull
  request merge commit, with no ``consolidate``;
* ``accept --mode pr --merge-commit <sha>`` exits 0, leaves every checkout clean, commits its records
  (``meta.json`` with the landing) on the Mission branch and none on ``main``, and names
  ``spec-kitty consolidate`` as the route;
* that ``consolidate`` lands them: ``main`` then carries the acceptance and the landing record.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import _CLI, _commit_specs, _env, _git, _Mission, _sk, _wp_file, drive

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1500)]

_WPS = ("WP01", "WP02", "WP03")


def _setup(tmp_path: Path) -> _Mission:
    env = _env(tmp_path)
    env.pop("SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS", None)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.name", "QA"), ("user.email", "qa@example.invalid"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _sk((repo, env), "init", "--ai", "claude", "--non-interactive", check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "shared.py").write_text("A = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", "--branch-strategy", "already-confirmed"),
        *("--target-branch", "main", "--friendly-name", "fx", "--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    slug = json.loads(created.stdout)["mission_slug"]
    feature_dir = repo / "kitty-specs" / slug
    (feature_dir / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n", encoding="utf-8")
    (feature_dir / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (feature_dir / "tasks").mkdir(exist_ok=True)
    tasks = "# Tasks\n\n"
    for index, wp in enumerate(_WPS, start=1):
        tasks += f"## Work Package {wp}: {wp}\n\n**Dependencies**: None\n\nRequirement refs: FR-001\n\n- [ ] T{index} do\n\n"
        (feature_dir / "tasks" / f"{wp}-m{index}.md").write_text(_wp_file(wp, f"T{index}", f"src/m{index}/**"), encoding="utf-8")
    (feature_dir / "tasks.md").write_text(tasks, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "planning")
    _sk(_Mission(repo, env, slug, feature_dir), "agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    (tmp_path / "analysis.md").write_text("# Analysis\n\nNo blocking findings.\n", encoding="utf-8")
    _sk(_Mission(repo, env, slug, feature_dir), "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(tmp_path / "analysis.md"))
    _commit_specs(repo)
    coordination_dir = repo / ".worktrees" / f"{slug}-coord" / "kitty-specs" / slug
    assert json.loads((coordination_dir / "meta.json").read_text(encoding="utf-8"))["topology"] == "lanes_with_coord"
    return _Mission(repo, env, slug, coordination_dir)


def _meta_on(repo: Path, ref: str, slug: str) -> dict[str, object]:
    shown = subprocess.run(["git", "show", f"{ref}:kitty-specs/{slug}/meta.json"], cwd=repo, capture_output=True, text=True)
    return json.loads(shown.stdout) if shown.returncode == 0 else {}


def test_accept_pr_merge_commit_on_a_coordination_mission_commits_where_consolidate_lands_it(tmp_path: Path) -> None:
    mission = _setup(tmp_path)
    for index, wp in enumerate(_WPS, start=1):
        drive(mission, wp, f"T{index}", implementer="alice", reviewer="bob", owned_path=f"src/m{index}/real.py")
    _sk(
        mission,
        *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass"),
        *("--actor", "operator", "--evidence", "qa"),
        check=True,
    )
    _commit_specs(mission.repo)

    coordination = mission.repo / ".worktrees" / f"{mission.slug}-coord"
    mission_branch = _git(coordination, "rev-parse", "--abbrev-ref", "HEAD")
    for lane in ("lane-a", "lane-b", "lane-c"):
        _git(coordination, "merge", "-q", "--no-ff", f"{mission_branch}-{lane}", "-m", f"merge {lane}")
    _git(mission.repo, "merge", "-q", "--no-ff", mission_branch, "-m", "Merge pull request: mission")
    landing = _git(mission.repo, "rev-parse", "HEAD")

    accepted = subprocess.run(
        [*_CLI, "accept", "--mission", mission.slug, "--mode", "pr", "--merge-commit", landing, "--attest-first-landing-commit", "--lenient", "--json"],
        cwd=mission.repo,
        env=mission.env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert accepted.returncode == 0, accepted.stdout[-3000:] + accepted.stderr[-3000:]
    payload = json.loads(accepted.stdout)
    assert any("PR merge recorded" in note for note in payload["notes"]), payload["notes"]
    assert any(f"spec-kitty consolidate --mission {mission.slug}" in line for line in payload["instructions"]), payload["instructions"]
    assert _git(mission.repo, "status", "--porcelain") == ""
    assert _git(coordination, "status", "--porcelain") == ""
    assert _git(mission.repo, "rev-parse", "main") == landing, "accept commits nothing on main"
    on_mission_branch = _meta_on(mission.repo, mission_branch, mission.slug)
    assert on_mission_branch.get("baseline_merge_commit") and on_mission_branch.get("accepted_at"), on_mission_branch

    consolidated = _sk(mission, "consolidate", "--mission", mission.slug)
    assert consolidated.returncode == 0, (consolidated.stdout + consolidated.stderr)[-3000:]
    on_main = _meta_on(mission.repo, "main", mission.slug)
    assert on_main.get("accepted_at") == on_mission_branch["accepted_at"], on_main
    assert on_main.get("baseline_merge_commit") and on_main.get("merged_at"), on_main
    assert _git(mission.repo, "status", "--porcelain") == ""
