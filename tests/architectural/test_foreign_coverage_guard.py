"""Foreign-coverage honesty guard (FR-001) — GREEN-AT-BASELINE, shrink-only.

For every registry ``modules[]`` row whose ``roots`` resolve to importable src
packages, this guard enforces one shrink-only check against the committed
MEASURED baseline in ``.github/ci-foreign-coverage-baseline.json``: a row's own
declared src root that no test in its resolved test dirs imports is "dark". The
set may not GROW beyond the recorded baseline. A new dark root fails; the
recorded ones are honest debt, not a hard fail.

Recorded exemptions (never gated): non-src-root rows (``ci``) and the
self-declared aggregate / inventory rows (``execution_context``, ``core_misc``,
``unit``, ``specify_cli_runtime``).

The guard PASSES at baseline by construction. The synthetic grow-fails /
shrink-passes proofs live in ``tests/ci/test_coverage_guards.py``. Import-based,
no test execution — well under the NFR-002 5 s budget.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

pytestmark = pytest.mark.architectural

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LIB_PATH = _REPO_ROOT / "scripts" / "ci" / "coverage_guard_lib.py"


def _load_lib() -> ModuleType:
    """Load ``scripts/ci/coverage_guard_lib.py`` by path (``scripts/ci`` is not
    an importable package — same pattern as ``test_sonar_project_version.py``)."""
    spec = importlib.util.spec_from_file_location("coverage_guard_lib", _LIB_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot build an import spec for {_LIB_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def lib() -> ModuleType:
    return _load_lib()


@pytest.fixture(scope="module")
def baseline(lib: ModuleType) -> dict[str, Any]:
    return cast("dict[str, Any]", lib.load_baseline())


def test_no_new_dark_root(lib: ModuleType, baseline: dict[str, Any]) -> None:
    """Shrink-only: no own root goes dark beyond the committed baseline."""
    grown = lib.grown_beyond_baseline(lib.dark_roots(), baseline["dark_roots"])
    assert not grown, (
        "new dark root(s) — a row's own src package that no test in its resolved "
        f"dirs imports: {grown}. Add a test importing it, or fold it into the "
        "committed baseline only if it is genuinely honest debt."
    )


def test_baseline_is_not_vacuous(lib: ModuleType, baseline: dict[str, Any]) -> None:
    """The baseline records real debt: the known dark root.

    Guards against a truncated / emptied sidecar silently passing the check.
    """
    assert "next::specify_cli.runtime" in baseline["dark_roots"]


def test_exempt_rows_are_never_dark_gated(lib: ModuleType) -> None:
    """Recorded exemptions (non-src ``ci`` + aggregate rows) never appear dark."""
    dark_modules = {entry.split("::", 1)[0] for entry in lib.dark_roots()}
    assert not (dark_modules & lib.RATIO_EXEMPT_MODULES), "an exempt aggregate/non-src row was reported dark — the exemption regressed"
