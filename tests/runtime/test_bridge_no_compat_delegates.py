"""``runtime_bridge`` and its seams: dependency direction and the re-export surface (#2561, #2560).

#2561 and #2560 moved the bridge's helpers into seam modules
(``src/runtime/next/runtime_bridge_<seam>.py``). Three structural guarantees
outlive that move, and each is checked here against the code as it is, with no
list of the names that moved:

* **Direction.** No seam imports the bridge, in any form or scope. The seams are
  the bridge's dependencies; a seam reading back through the bridge recreates the
  cycle the split removed.
* **Re-exports are the seam's own objects.** A public name the bridge declares in
  ``__all__`` and a seam defines is that seam's object, not a wrapper around it.
* **Call style.** The bridge calls io-seam functions through the seam module
  (``_io_seam.<name>(...)``), never by a bare name, so tests that patch
  ``runtime_bridge_io.<name>`` reach every call.

Non-vacuity: the scanners are pure functions over source text, and the tests at
the end feed them synthetic offenders.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_NEXT = Path(__file__).resolve().parents[2] / "src" / "runtime" / "next"
_BRIDGE_PATH = _NEXT / "runtime_bridge.py"
_BRIDGE_MODULE = "runtime.next.runtime_bridge"
_IO_PATH = _NEXT / "runtime_bridge_io.py"
_SEAM_PATHS = sorted(_NEXT.glob("runtime_bridge_*.py"))


# ---------------------------------------------------------------------------
# Scanners (pure functions over source text)
# ---------------------------------------------------------------------------


def scan_bridge_imports(source: str) -> list[str]:
    """Every import of the bridge module, at any scope."""
    findings: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            findings += [f"line {node.lineno}: import {a.name}" for a in node.names if a.name == _BRIDGE_MODULE]
        elif isinstance(node, ast.ImportFrom):
            absolute = node.level == 0
            if (absolute and node.module == _BRIDGE_MODULE) or (not absolute and node.module == "runtime_bridge"):
                findings.append(f"line {node.lineno}: from {node.module} import ...")
            elif (absolute and node.module == "runtime.next") or (not absolute and node.module is None):
                findings += [f"line {node.lineno}: from {node.module or '.'} import runtime_bridge" for a in node.names if a.name == "runtime_bridge"]
    return findings


def top_level_functions(source: str) -> set[str]:
    """Names of the top-level functions *source* defines."""
    return {node.name for node in ast.parse(source).body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}


def scan_bare_calls(source: str, names: set[str]) -> list[str]:
    """``name(...)`` called by bare name instead of through its seam module."""
    return [
        f"line {n.lineno}: bare call {n.func.id}(...)"
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in names
    ]


def _module(path: Path) -> ModuleType:
    return importlib.import_module(f"runtime.next.{path.stem}")


# ---------------------------------------------------------------------------
# The guarantees
# ---------------------------------------------------------------------------


def test_the_seams_exist() -> None:
    """The scan below is meaningful only if it finds the seam modules."""
    assert len(_SEAM_PATHS) >= 5, _SEAM_PATHS


@pytest.mark.parametrize("seam_path", [pytest.param(p, id=p.stem) for p in _SEAM_PATHS])
def test_no_seam_imports_the_bridge(seam_path: Path) -> None:
    assert scan_bridge_imports(seam_path.read_text(encoding="utf-8")) == []


def test_public_re_exports_are_the_owning_seams_objects() -> None:
    bridge = importlib.import_module(_BRIDGE_MODULE)
    owned = 0
    for name in bridge.__all__:
        for seam_path in _SEAM_PATHS:
            seam = _module(seam_path)
            if name in vars(seam) and getattr(seam, name).__module__ == seam.__name__:
                owned += 1
                assert getattr(bridge, name) is getattr(seam, name), f"{name} on the bridge is not {seam.__name__}.{name}"
    assert owned, "no public bridge name is owned by a seam; the check found nothing to compare"


def test_the_bridge_calls_io_seam_functions_through_the_seam() -> None:
    bridge_source = _BRIDGE_PATH.read_text(encoding="utf-8")
    io_functions = top_level_functions(_IO_PATH.read_text(encoding="utf-8")) - top_level_functions(bridge_source)
    assert io_functions, "runtime_bridge_io defines no function; the call-style check found nothing to check"
    assert scan_bare_calls(bridge_source, io_functions) == []


# ---------------------------------------------------------------------------
# Non-vacuity: the scanners flag synthetic offenders
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "import runtime.next.runtime_bridge\n",
        "from runtime.next.runtime_bridge import get_or_start_run\n",
        "from runtime.next import runtime_bridge as rb\n",
        "from . import runtime_bridge\n",
        "from .runtime_bridge import query_current_state\n",
        "def f():\n    from runtime.next.runtime_bridge import x\n",
    ],
    ids=["import", "from-absolute", "package-member", "relative-member", "relative-from", "deferred"],
)
def test_scan_bridge_imports_flags_every_import_form(source: str) -> None:
    assert len(scan_bridge_imports(source)) == 1


def test_scan_bridge_imports_ignores_seam_and_unrelated_imports() -> None:
    source = "from runtime.next import runtime_bridge_io as _io_seam\nfrom runtime.next.runtime_bridge_query import q\nimport logging\n"
    assert scan_bridge_imports(source) == []


def test_scan_bare_calls_flags_a_bare_io_call_only() -> None:
    source = "def f():\n    get_or_start_run(1)\n    _io_seam.get_or_start_run(1)\n    other(1)\n"
    assert scan_bare_calls(source, {"get_or_start_run"}) == ["line 2: bare call get_or_start_run(...)"]
