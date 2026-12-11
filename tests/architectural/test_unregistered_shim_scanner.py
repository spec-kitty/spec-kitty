"""Architectural test: compatibility shims are not allowed.

A compatibility shim is a module kept only to re-export a moved surface under
its old import path; it marks itself with ``__deprecated__ = True``. No module
under ``src/`` may carry that marker: move the callers and delete the old path
instead. Rules: ``docs/migrations/migration-and-shim-rules.md``.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.architectural._ast_scan import UnparseableSourceError, parse_file

pytestmark = [pytest.mark.architectural]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"


def _scan_deprecated_modules(src_root: Path) -> set[str]:
    """Walk src_root for .py files that carry __deprecated__ = True (assignment or annotation)."""
    found: set[str] = set()
    for py_file in src_root.rglob("*.py"):
        tree = parse_file(py_file)
        for node in ast.walk(tree):
            if _is_deprecated_assignment(node):
                found.add(str(py_file))
                break
    return found


def _is_deprecated_assignment(node: ast.AST) -> bool:
    if isinstance(node, ast.Assign):
        return any(
            isinstance(t, ast.Name) and t.id == "__deprecated__"
            for t in node.targets
        ) and isinstance(node.value, ast.Constant) and node.value.value is True
    if isinstance(node, ast.AnnAssign):
        return (
            isinstance(node.target, ast.Name)
            and node.target.id == "__deprecated__"
            and isinstance(node.value, ast.Constant)
            and node.value.value is True
        )
    return False


class TestShimScanner:
    def test_scanner_root_includes_top_level_modules(self) -> None:
        assert _SRC_ROOT == _REPO_ROOT / "src"

    def test_no_compatibility_shims_in_src(self) -> None:
        deprecated_modules = _scan_deprecated_modules(_SRC_ROOT)

        assert not deprecated_modules, (
            "Compatibility shims are not allowed; see "
            "docs/migrations/migration-and-shim-rules.md. "
            "Found __deprecated__ = True modules:\n"
            + "\n".join(f"  {p}" for p in sorted(deprecated_modules))
        )

    def test_scanner_detects_simple_assignment(self, tmp_path: Path) -> None:
        shim = tmp_path / "my_shim.py"
        shim.write_text("__deprecated__ = True\n")
        found = _scan_deprecated_modules(tmp_path)
        assert str(shim) in found

    def test_scanner_detects_annotated_assignment(self, tmp_path: Path) -> None:
        shim = tmp_path / "annotated_shim.py"
        shim.write_text("__deprecated__: bool = True\n")
        found = _scan_deprecated_modules(tmp_path)
        assert str(shim) in found

    def test_scanner_ignores_false_assignment(self, tmp_path: Path) -> None:
        non_shim = tmp_path / "not_shim.py"
        non_shim.write_text("__deprecated__ = False\n")
        found = _scan_deprecated_modules(tmp_path)
        assert not found

    def test_scanner_ignores_comment_occurrence(self, tmp_path: Path) -> None:
        comment_file = tmp_path / "comment_only.py"
        comment_file.write_text("# __deprecated__ = True at mission start\n")
        found = _scan_deprecated_modules(tmp_path)
        assert not found

    def test_scanner_fails_closed_on_syntax_error(self, tmp_path: Path) -> None:
        bad_file = tmp_path / "broken.py"
        bad_file.write_text("def (: pass\n")
        with pytest.raises(UnparseableSourceError, match="broken.py"):
            _scan_deprecated_modules(tmp_path)
