"""Negative import-boundary contracts for retired shared-package surfaces."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.architectural

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
# post-convergence-governance-01M1TMPH / WP03 (D6): drop the retired ``doctrine`` shim
# (src/doctrine.py — src/doctrine/ has 0 tracked files, so it scanned vacuously) and add the
# real live top-level packages ``mission_runtime`` + ``glossary`` so the retired-import scan
# covers every production root, not a stale subset.
_PRODUCTION_ROOTS = tuple(_SRC / name for name in ("specify_cli", "runtime", "charter", "glossary", "kernel", "mission_runtime"))


def _forbidden_imports(roots: tuple[Path, ...], prefix: str) -> list[str]:
    offenders: list[str] = []
    for root in roots:
        paths = [root] if root.is_file() else root.rglob("*.py")
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    if name == prefix or name.startswith(prefix + "."):
                        offenders.append(f"{path}:{node.lineno}:{name}")
    return offenders


def _assert_live_negative_import_guard(
    tmp_path: Path,
    forbidden_prefix: str,
) -> None:
    assert sum(1 for root in _PRODUCTION_ROOTS for _ in root.rglob("*.py")) > 0
    assert _forbidden_imports(_PRODUCTION_ROOTS, forbidden_prefix) == []

    planted = tmp_path / "planted.py"
    planted.write_text(f"from {forbidden_prefix}.removed import symbol\n", encoding="utf-8")
    assert _forbidden_imports((planted,), forbidden_prefix)

    clean = tmp_path / "clean.py"
    clean.write_text("from spec_kitty_events import Event\n", encoding="utf-8")
    assert _forbidden_imports((clean,), forbidden_prefix) == []


def test_production_never_imports_retired_runtime_package(tmp_path: Path) -> None:
    _assert_live_negative_import_guard(tmp_path, "spec_kitty_runtime")


def test_production_never_imports_retired_vendored_events(tmp_path: Path) -> None:
    _assert_live_negative_import_guard(tmp_path, "specify_cli.spec_kitty_events")
