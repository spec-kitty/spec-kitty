"""The consolidate git-spawn budget test runs on the pull request that can break it (#7689, #8003).

``tests/integration/test_7689_consolidate_git_spawn_ceiling.py`` counts the git processes one
``spec-kitty consolidate`` run starts and holds the count under an engineering budget. Only the
nightly ran ``tests/integration``, so a change that added a repeated read passed its pull request
and was found a day later (#7954, #8003). The router job ``tests (consolidate git-spawn budget)``
now runs that one file when a path in the ``consolidate_spawn_budget`` group changes.
The job reports and does not block the merge; the nightly stays the enforcing run.

Every assertion reads the parsed router (``scripts/ci/gate_selection.py``), the workflow on disk
or the scrub artefact; none restates the routing.
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.ci.gate_selection import load_router, select_gates
from scripts.ci.router_gate import ADVISORY_JOB_NAMES
from tests.ci._gh_if import BASE_CONTEXT_ALL_FALSE, eval_gh_if

pytestmark = pytest.mark.fast

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / ".github" / "workflows" / "ci-router.yml"
SCRUB = ROOT / "tests" / "release" / "ci_retirement_scrub.json"

GROUP = "consolidate_spawn_budget"
JOB = "tests-consolidate-spawn-budget"
BUDGET_TEST = "tests/integration/test_7689_consolidate_git_spawn_ceiling.py"

#: Changes that can add a git read to a consolidate run, each alone, and the test with its inputs.
SELECTING_PATHS: tuple[str, ...] = (
    "src/specify_cli/consolidation/executor.py",
    "src/specify_cli/lanes/consolidation.py",
    "src/specify_cli/coordination/teardown.py",
    "src/specify_cli/git/ref_advance.py",
    "src/specify_cli/status/lane_head.py",
    "src/specify_cli/workspace/context.py",
    "src/specify_cli/cli/commands/consolidate.py",
    "src/kernel/git/read_cache.py",
    "src/mission_runtime/context.py",
    "src/specify_cli/missions/planning_branch_holder.py",
    "src/specify_cli/core/worktree_topology.py",
    "src/kernel/git_topology.py",
    BUDGET_TEST,
    "tests/_support/git_env.py",
    "pytest.ini",
    "pyproject.toml",
    "tests/conftest.py",
    "uv.lock",
    ".github/workflows/ci-router.yml",
)

#: Real, mapped paths that must not select the lane.
OTHER_PATHS: tuple[str, ...] = (
    "src/specify_cli/release/__init__.py",
    "src/charter/offering/artifact_kinds.py",
    "docs/development/how-to/pr-landing.md",
    "tests/integration/test_7689_git_read_cache_call_sites.py",
)


def _jobs() -> dict[str, Any]:
    return dict(yaml.safe_load(ROUTER.read_text(encoding="utf-8"))["jobs"])


@pytest.mark.parametrize("path", SELECTING_PATHS)
def test_a_path_that_can_change_the_spawn_count_selects_the_lane(path: str) -> None:
    assert (ROOT / path).exists(), f"{path} no longer exists; name a live file of the same package"

    selection = select_gates([path], router=load_router())

    assert GROUP in selection.matched_groups, f"{path} misses the {GROUP} group"
    assert JOB in selection.selected_jobs, f"{path} selects {GROUP} but not the job gated on it"


@pytest.mark.parametrize("path", OTHER_PATHS)
def test_an_unrelated_diff_does_not_select_the_lane(path: str) -> None:
    selection = select_gates([path], router=load_router())

    assert GROUP not in selection.matched_groups
    assert JOB not in selection.selected_jobs


def test_the_lane_runs_exactly_the_budget_test_and_only_reports() -> None:
    jobs = _jobs()
    job = jobs[JOB]
    logical = "\n".join(str(step.get("run", "")) for step in job["steps"]).replace("\\\n", " ")
    commands = [line for line in logical.splitlines() if re.search(r"(?<![\w-])pytest(?![\w-])", line)]
    assert len(commands) == 1, commands
    words = shlex.split(commands[0])
    arguments = words[words.index("pytest") + 1 :]

    assert [argument for argument in arguments if not argument.startswith("-")] == [BUDGET_TEST]
    narrowing = ("-m", "-k", "--markexpr", "--keyword", "--ignore", "--deselect")
    assert not [argument for argument in arguments if argument.startswith(narrowing)], arguments
    assert job["needs"] == ["changes"]
    context = dict(BASE_CONTEXT_ALL_FALSE)
    context[f"changes.{GROUP}"] = True
    assert eval_gh_if(job["if"], context) is True
    assert eval_gh_if(job["if"], {**context, f"changes.{GROUP}": False}) is False
    # Report only (operator ruling 2026-12-10): a breach shows on the PR, the nightly enforces it.
    assert job["continue-on-error"] is True
    assert JOB not in jobs["router-gate"]["needs"]
    assert job["name"] in ADVISORY_JOB_NAMES, "the gate reads every row; only a named advisory row is skipped"


def test_the_group_is_a_lane_trigger_and_not_a_code_shard_group() -> None:
    """A ``src/``-spelled glob would make the group src-backed and change the fail-closed catch-all."""
    router = load_router()

    assert GROUP not in router.src_backed_groups
    assert not [glob for glob in router.filters[GROUP] if glob.startswith("src/")]
    (unmatched,) = [step for step in _jobs()["changes"]["steps"] if step.get("id") == "unmatched"]
    assert f"steps.filter.outputs.{GROUP}" not in unmatched["run"]


def test_the_scrub_row_matches_the_router_group() -> None:
    scrub = json.loads(SCRUB.read_text(encoding="utf-8"))
    rows = [row for row in scrub["non_src_router_groups"] if row["group"] == GROUP]

    assert len(rows) == 1
    assert tuple(rows[0]["roots"]) == tuple(load_router().filters[GROUP])
