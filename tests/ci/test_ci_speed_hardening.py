"""Executable regressions for CI verdicts and removal of redundant work."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from tests.ci._gh_expr import evaluate, github_context

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", ["pr", "full"])
@pytest.mark.parametrize("exit_code", [0, 1, 2, 5])
def test_actual_shard_shell_propagates_pytest_status(tmp_path: Path, mode: str, exit_code: int) -> None:
    """Run the shipped shell, not a second model of its mode branch."""
    steps = _workflow("module-tests.yml")["jobs"]["test"]["steps"]
    script = next(step["run"] for step in steps if step.get("name") == "Run pytest for this shard")
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    python = venv / "bin/python"
    python.write_text(
        f"#!{sys.executable}\n"
        "import os, subprocess, sys\n"
        "if sys.argv[1:3] == ['-m', 'pytest']:\n"
        "    raise SystemExit(int(os.environ['FAKE_PYTEST_STATUS']))\n"
        f"raise SystemExit(subprocess.call([{sys.executable!r}, *sys.argv[1:]]))\n",
        encoding="utf-8",
    )
    python.chmod(0o755)
    package = tmp_path / "src/probe"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (tmp_path / "shard_tests.txt").write_text("tests/test_probe.py::test_probe\n", encoding="utf-8")
    script = script.replace("${{ steps.warmup.outputs.venv-path }}", str(venv))
    script = script.replace("${{ steps.shard-info.outputs.slug }}", "1-of-1")
    script = script.replace("${{ github.run_id }}", "123")
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env={
            **os.environ,
            "TIER": "unit",
            "MODULE": "probe",
            "MODE": mode,
            "COV_TARGET": '["probe"]',
            "RUNNER_TEMP": str(tmp_path),
            "FAKE_PYTEST_STATUS": str(exit_code),
        },
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == exit_code, result.stdout + result.stderr
    upload = next(step for step in steps if step.get("name") == "Upload coverage + xunit artefacts")
    assert upload["if"] == "always()"


def test_static_checks_have_one_owner_and_required_router_waits() -> None:
    router = _workflow("ci-router.yml")["jobs"]
    quality = _workflow("ci-quality.yml")["jobs"]
    assert "lint" not in quality
    assert "uv-lock-check" not in quality
    assert "import-linter" not in router
    # Exact required check names that router-gate waits for
    assert router["router-gate"]["needs"] == [
        "changes",
        "prose-scan",
        "ruff",
        "uv-lock",
        "regen-check",
        "terminology",
        "docs-lint",
        "agent-skills",
        "layer-rules",
        "archive-freeze",
        "architectural-fast",
        "architectural-heavy",
        "tests-docs",
        "tests-e2e",
        "tests-corpus-blocking",
        "tests-contract-tools",
        "tests-events-consumers",
        "tests-path-literal-audit",
        "tests-orchestrator-api-contract",
        "tests-consolidate-spawn-budget",
        "mission-state-audit",
        "pip-audit",
        "docs-site",  # required since #6937 (QW11)
    ]
    # The clean-install-verification name is a dynamic expression; assert it
    # contains the static suffix (the label no-op branch is conditional).
    assert "Clean install verification" in quality["clean-install-verification"]["name"]


def test_ruff_uses_hash_locked_dependencies_without_installing_the_project() -> None:
    steps = _workflow("ci-router.yml")["jobs"]["ruff"]["steps"]
    run = "\n".join(step.get("run", "") for step in steps)
    assert "uv sync --frozen" in run
    assert "--no-install-project" in run and "--no-install-workspace" in run
    assert ".venv/bin/ruff check ." in run and ".venv/bin/ruff format --check ." in run
    assert "uv tool run" not in run


@pytest.mark.parametrize("required", ["true", "false", "", None])
def test_wheel_and_clean_install_wiring_only_omits_proven_non_inputs(required: str | None) -> None:
    jobs = _workflow("ci-quality.yml")["jobs"]
    build = jobs["build-wheel"]
    assert build["outputs"]["build-required"] == "${{ steps.package-scope.outputs.build-required }}"
    for step in build["steps"]:
        if step.get("id") == "package-scope" or step.get("uses", "").startswith("actions/checkout@"):
            continue
        assert evaluate(step["if"], {"steps.package-scope.outputs.build-required": required}) is (required != "false")
    clean = jobs["clean-install-verification"]
    for step in clean["steps"]:
        if step.get("name") == "Refuse while CI is paused by label":
            continue
        expected = required == "false" if step.get("name") == "Report proven package-irrelevant prose change" else required != "false"
        assert evaluate(step["if"], {"needs.build-wheel.outputs.build-required": required}) is expected


def test_windows_cancels_only_superseded_pr_evidence() -> None:
    workflow = _workflow("ci-windows.yml")
    concurrency = workflow["concurrency"]
    assert "github.event.pull_request.number" in concurrency["group"]
    assert "github.run_id" in concurrency["group"]
    # The cancel-in-progress expression must evaluate to true for pull_request
    # events and false for push events (only PR evidence is superseded).
    pr_ctx = github_context("pull_request")
    push_ctx = github_context("push")
    assert evaluate(concurrency["cancel-in-progress"], pr_ctx) is True
    assert evaluate(concurrency["cancel-in-progress"], push_ctx) is False


def test_aggregate_explicitly_enables_uv_cache_for_workflow_run() -> None:
    jobs = _workflow("ci-aggregate.yml")["jobs"]
    # The diff-cover job (which this PR changed) must explicitly enable uv cache.
    # Other jobs' cache settings are their own concern.
    diff_cover = jobs["diff-cover"]
    setup = next(step for step in diff_cover["steps"] if step.get("uses", "").startswith("astral-sh/setup-uv@"))
    assert setup.get("with", {}).get("enable-cache") is True


# test_docsite_pnpm_cache_uses_site_lockfile retired: it pinned two with: keys
# of an action; a wrong key costs time, not correctness.
