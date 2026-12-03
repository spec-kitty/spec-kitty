"""#7981: an inner SIGINT timeout lets pytest write its xunit before the step cap kills it.

The nightly integration-next shards hit their step ``timeout-minutes`` (a hard kill), so pytest
never reached ``pytest_sessionfinish`` and the escalation could name no test. The shards now run
``timeout --foreground --signal=INT --kill-after=60s <N>m uv run --frozen pytest ...``. This test
runs that exact wrapper shape around a tiny xdist suite whose last tests outlast the budget, and
asserts the contract the workflow relies on: exit 124, and an xunit that lists the finished tests
and keeps the real failure. It goes through ``uv run`` as the workflow does, because
``--foreground`` matters: without it ``timeout`` signals the whole process group, pytest receives a second SIGINT from ``uv run``'s forwarding and dies mid-teardown
with no report (observed while fixing #7981).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration]

_SUITE = """
import time

import pytest


@pytest.mark.parametrize("i", range(6))
def test_finishes(i):
    pass


def test_real_failure():
    assert False


@pytest.mark.parametrize("i", range(2))
def test_outlasts_the_budget(i):
    time.sleep(120)
"""

_BUDGET_SECONDS = "15s"
_REPO_ROOT = Path(__file__).resolve().parents[2]
_TIMEOUT_EXIT = 124


@pytest.mark.skipif(
    shutil.which("timeout") is None or shutil.which("uv") is None or sys.platform == "win32",
    reason="coreutils timeout and uv (the nightly runs on ubuntu with uv)",
)
def test_inner_sigint_timeout_keeps_a_partial_xunit(tmp_path: Path) -> None:
    (tmp_path / "test_suite.py").write_text(_SUITE, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    report = tmp_path / "xunit.xml"
    command = [
        "timeout", "--foreground", "--signal=INT", "--kill-after=60s", _BUDGET_SECONDS,
        "uv", "run", "--frozen", "--no-sync", "--project", str(_REPO_ROOT), "python", "-m", "pytest", str(tmp_path / "test_suite.py"),
        "-q", "-n", "2", "--dist", "loadfile", "-p", "no:cacheprovider",
        "--rootdir", str(tmp_path), "-c", str(tmp_path / "pytest.ini"), f"--junitxml={report}",
    ]  # fmt: skip

    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False)

    assert result.returncode == _TIMEOUT_EXIT, result.stdout + result.stderr
    assert report.is_file(), "the inner timeout must leave pytest time to write its xunit"
    root = ElementTree.parse(report).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    assert suite is not None
    assert int(suite.attrib["tests"]) == 7
    assert int(suite.attrib["failures"]) == 1
    failed = [case.attrib["name"] for case in suite.iter("testcase") if case.find("failure") is not None]
    assert failed == ["test_real_failure"]
