"""``run_when_imported`` and the root seams that use it in the lower-layer suites.

The helper is tested directly on throwaway modules. The reason it exists is
tested once through the real harness: a kernel test, run alone, must finish
without the application modules that the root seams patch ever being imported.
"""

from __future__ import annotations

import importlib
import importlib.machinery
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from tests._support import on_import
from tests._support.on_import import run_when_imported

pytestmark = pytest.mark.fast

_REPO_ROOT = Path(__file__).resolve().parents[2]

#: The modules the three root seams patch (``tests/conftest.py``).
_SEAM_MODULES = (
    "specify_cli.cli.console",
    "specify_cli.core.context_validation",
    "charter.activation._io",
)


@pytest.fixture
def make_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str, str], None]:
    """Write an importable throwaway module that is forgotten after the test."""
    monkeypatch.syspath_prepend(str(tmp_path))

    def make(name: str, source: str) -> None:
        (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
        # Recorded up front so monkeypatch's undo drops whatever the test imports under this name.
        monkeypatch.setitem(sys.modules, name, None)
        monkeypatch.delitem(sys.modules, name)

    return make


def test_callback_runs_at_once_for_a_module_that_is_already_imported() -> None:
    seen: list[ModuleType] = []

    cancel = run_when_imported("json", seen.append)

    assert seen == [sys.modules["json"]]
    cancel()  # nothing to withdraw; must not raise


def test_callback_runs_after_the_module_body_when_the_import_comes_later(make_module: Callable[[str, str], None]) -> None:
    make_module("late_seam_target", "FIRST = 1\nLAST = 2\n")
    seen: list[int] = []

    run_when_imported("late_seam_target", lambda module: seen.append(module.LAST))
    assert seen == [], "nothing may run before the import"

    module = importlib.import_module("late_seam_target")

    assert seen == [2], "the callback must see the fully executed module, exactly once"
    assert module.FIRST == 1
    assert "late_seam_target" not in on_import._finder.pending
    # The module ends up with its real loader, and that loader was not modified.
    loader = module.__spec__.loader
    assert isinstance(loader, importlib.machinery.SourceFileLoader)
    assert module.__loader__ is loader
    assert "exec_module" not in vars(loader)


def test_every_waiting_callback_runs_and_a_second_import_runs_none(make_module: Callable[[str, str], None]) -> None:
    make_module("late_seam_twice", "VALUE = 1\n")
    calls: list[str] = []
    run_when_imported("late_seam_twice", lambda _m: calls.append("a"))
    run_when_imported("late_seam_twice", lambda _m: calls.append("b"))

    importlib.import_module("late_seam_twice")
    importlib.import_module("late_seam_twice")

    assert calls == ["a", "b"]


def test_a_withdrawn_callback_does_not_run(make_module: Callable[[str, str], None]) -> None:
    make_module("late_seam_withdrawn", "VALUE = 1\n")
    seen: list[ModuleType] = []

    cancel = run_when_imported("late_seam_withdrawn", seen.append)
    cancel()
    cancel()  # idempotent
    importlib.import_module("late_seam_withdrawn")

    assert seen == []
    assert "late_seam_withdrawn" not in on_import._finder.pending


def test_a_failed_import_propagates_and_leaves_the_callback_withdrawable(make_module: Callable[[str, str], None]) -> None:
    make_module("late_seam_broken", "raise RuntimeError('boom')\n")
    seen: list[ModuleType] = []
    cancel = run_when_imported("late_seam_broken", seen.append)

    with pytest.raises(RuntimeError, match="boom"):
        importlib.import_module("late_seam_broken")

    assert seen == []
    cancel()
    assert "late_seam_broken" not in on_import._finder.pending


def test_a_module_that_does_not_exist_is_still_reported_as_missing() -> None:
    cancel = run_when_imported("late_seam_no_such_module", lambda _m: None)
    try:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("late_seam_no_such_module")
    finally:
        cancel()


_REPORT_PLUGIN = """
import sys

def pytest_sessionfinish(session, exitstatus):
    loaded = [name for name in {names!r} if name in sys.modules]
    print("\\nSEAM-MODULES-LOADED:" + ",".join(loaded))
    application = sorted(name for name in sys.modules if name == "specify_cli" or name.startswith("specify_cli."))
    print("APPLICATION-MODULES-LOADED:" + ",".join(application))
"""

# What ``pytest_configure`` still imports from the application for every run (#8197).
# A kernel test run may load these and nothing else under ``specify_cli``.
_CONFIGURE_TIME_APPLICATION_MODULES = frozenset({"specify_cli", "specify_cli.bootstrap", "specify_cli.bootstrap.env_file"})


def test_a_kernel_test_run_alone_imports_no_application_seam_module(tmp_path: Path) -> None:
    """The root seams must not import the application to set up a kernel test.

    ``tests/kernel/test_clock.py`` uses ``kernel.clock`` only. Before the seams
    waited for their module, this run ended with all three seam modules loaded.
    """
    (tmp_path / "seam_report_plugin.py").write_text(_REPORT_PLUGIN.format(names=_SEAM_MODULES), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), str(_REPO_ROOT)])

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/kernel/test_clock.py",
            "-q",
            "-s",
            "-p",
            "seam_report_plugin",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
        ],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    report = [line for line in result.stdout.splitlines() if line.startswith("SEAM-MODULES-LOADED:")]
    assert report == ["SEAM-MODULES-LOADED:"], result.stdout
    # The seams are three names; the guarantee is wider. Any other application module in
    # this run means the root conftest (or something it imports) reaches up again.
    application = [line for line in result.stdout.splitlines() if line.startswith("APPLICATION-MODULES-LOADED:")]
    assert len(application) == 1, result.stdout
    loaded = {name for name in application[0].partition(":")[2].split(",") if name}
    assert loaded <= _CONFIGURE_TIME_APPLICATION_MODULES, sorted(loaded - _CONFIGURE_TIME_APPLICATION_MODULES)
