"""Pin the per-PR home of the pip-audit gate (#8022).

``scripts/ci/pip_audit_gate.sh`` audits the locked dependency set against an ignore list. It used to run
only in the nightly ``security-scans`` job, so a PR that changed ``uv.lock`` merged unaudited and the 30
``filelock`` advisories of #7999 reached ``main``. The router's NON-src ``dependency_audit`` group now gates
one job, ``pip-audit``, that runs the same script on every PR that changes one of the gate's inputs, and
``router-gate`` blocks on it.

Every assertion reads the parsed router (``scripts/ci/gate_selection.py``, the one routing authority), the
on-disk workflows and scrub, or the gate script itself; none restates the routing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.ci.gate_selection import load_router, select_gates
from scripts.ci.router_gate import ADVISORY_JOB_NAMES
from tests.ci._gh_if import eval_gh_if

pytestmark = pytest.mark.fast

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / ".github" / "workflows" / "ci-router.yml"
NIGHTLY = ROOT / ".github" / "workflows" / "ci-nightly.yml"
SCRUB = ROOT / "tests" / "release" / "ci_retirement_scrub.json"
GATE = ROOT / "scripts" / "ci" / "pip_audit_gate.sh"
GATE_REL = GATE.relative_to(ROOT).as_posix()

GROUP = "dependency_audit"
JOB = "pip-audit"
NIGHTLY_JOB = "security-scans"

#: The manifests ``uv export --frozen`` reads to produce the audited requirement set.
MANIFESTS: tuple[str, ...] = ("uv.lock", "pyproject.toml")

#: Real, mapped paths that cannot change the audit verdict: they must NOT select the job.
NEGATIVE_PATHS: tuple[str, ...] = (
    "src/specify_cli/status/store.py",
    "docs/index.md",
    "scripts/ci/gate_selection.py",
    "kitty-specs/some-mission-01ABCDEF/spec.md",
    "tests/ci/test_dependency_audit_routing.py",
    ".github/workflows/ci-nightly.yml",
)


def _jobs(path: Path) -> dict[str, Any]:
    return dict(yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"])


def _gate_inputs() -> tuple[str, ...]:
    """Every file the gate script reads: the manifests it exports and the sibling files it opens via ``$here``."""
    siblings = re.findall(r'"\$here/([\w.-]+)"', GATE.read_text(encoding="utf-8"))
    assert siblings, "the gate still reads its ignore list next to itself"
    return (*MANIFESTS, GATE_REL, *(f"scripts/ci/{name}" for name in siblings))


def _gate_runs(job: dict[str, Any]) -> list[dict[str, Any]]:
    return [step for step in job.get("steps", []) if GATE_REL in str(step.get("run", ""))]


def test_the_gate_reads_what_the_inputs_name() -> None:
    """Non-vacuity floor: the derived input set has the manifests, the script and its ignore list."""
    inputs = _gate_inputs()

    assert "scripts/ci/pip-audit-ignore.txt" in inputs
    assert "uv export --frozen" in GATE.read_text(encoding="utf-8"), "the gate audits the locked export"


@pytest.mark.parametrize("path", _gate_inputs())
def test_each_gate_input_alone_selects_the_job(path: str) -> None:
    router = load_router()

    selection = select_gates([path], router=router)

    assert GROUP in selection.matched_groups
    assert JOB in selection.selected_jobs
    assert not selection.unmatched_src


def test_a_change_to_the_job_definition_selects_the_job() -> None:
    assert JOB in select_gates([ROUTER.relative_to(ROOT).as_posix()], router=load_router()).selected_jobs


@pytest.mark.parametrize("path", NEGATIVE_PATHS)
def test_an_unrelated_change_does_not_select_the_job(path: str) -> None:
    selection = select_gates([path], router=load_router())

    assert GROUP not in selection.matched_groups
    assert JOB not in selection.selected_jobs


def test_the_group_is_non_src_and_not_in_the_fail_closed_unmatched_union() -> None:
    """A non-src group can never mask an unmapped src change, and selects no code shard of its own."""
    router = load_router()
    (unmatched,) = [step for step in _jobs(ROUTER)["changes"]["steps"] if step.get("id") == "unmatched"]

    assert GROUP not in router.src_backed_groups
    assert f"steps.filter.outputs.{GROUP}" not in unmatched["run"]
    assert router.job_gates[JOB] == frozenset({GROUP}), "the job is gated on the group alone"


def test_the_job_is_gated_on_the_group_and_blocks_the_merge() -> None:
    jobs = _jobs(ROUTER)
    job = jobs[JOB]

    assert JOB in jobs["router-gate"]["needs"], "router-gate.needs is what makes the job blocking"
    assert job["name"] not in ADVISORY_JOB_NAMES
    assert "continue-on-error" not in job
    assert not any(step.get("continue-on-error") for step in job["steps"])
    assert eval_gh_if(job["if"], {f"changes.{GROUP}": True}) is True
    assert eval_gh_if(job["if"], {f"changes.{GROUP}": False}) is False


def test_the_job_runs_the_nightly_gate_unchanged() -> None:
    """One gate, two homes: the per-PR step runs and installs exactly what the nightly pip-audit step does."""
    pr_job = _jobs(ROUTER)[JOB]
    nightly_job = _jobs(NIGHTLY)[NIGHTLY_JOB]

    (pr_step,) = _gate_runs(pr_job)
    (nightly_step,) = _gate_runs(nightly_job)
    assert pr_step["run"].strip() == nightly_step["run"].strip()
    assert pr_step["timeout-minutes"] == nightly_step["timeout-minutes"]
    assert pr_step["timeout-minutes"] < pr_job["timeout-minutes"]

    def installs(job: dict[str, Any]) -> list[str]:
        return [str(step["run"]).strip() for step in job["steps"] if "uv sync" in str(step.get("run", ""))]

    assert installs(pr_job) == installs(nightly_job)


def test_the_job_checks_out_without_persisted_credentials() -> None:
    (checkout,) = [step for step in _jobs(ROUTER)[JOB]["steps"] if str(step.get("uses", "")).startswith("actions/checkout@")]

    assert checkout["with"]["persist-credentials"] is False


def test_scrub_documentation_copy_equals_the_router_group() -> None:
    scrub = json.loads(SCRUB.read_text(encoding="utf-8"))
    (row,) = [row for row in scrub["non_src_router_groups"] if row["group"] == GROUP]

    assert sorted(row["roots"]) == sorted(load_router().filters[GROUP])
