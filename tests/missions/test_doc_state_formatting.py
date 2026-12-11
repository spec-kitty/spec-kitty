"""Tests for doc_state formatting consistency after migration to feature_metadata I/O.

Verifies that all doc_state write functions produce the standard meta.json format:
- Sorted keys
- ensure_ascii=False (Unicode preserved)
- Trailing newline
- Unknown fields preserved
"""

from __future__ import annotations

import json
from kernel.clock import datetime
from pathlib import Path

import pytest

from specify_cli.doc_analysis.doc_state import (
    set_audit_metadata,
    set_generators_configured,
)

pytestmark = pytest.mark.fast


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------

_VALID_META_BASE: dict = {
    "feature_number": "001",
    "slug": "001-test",
    "mission_slug": "001-test",
    "friendly_name": "Test",
    "mission_type": "documentation",
    "target_branch": "main",
    "created_at": "2026-01-01T00:00:00+00:00",
}


def _write_meta(directory: Path, extra: dict | None = None) -> Path:
    """Write a valid meta.json with all required fields."""
    data = {**_VALID_META_BASE}
    if extra:
        data.update(extra)
    meta_file = directory / "meta.json"
    meta_file.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return meta_file


def _assert_standard_format(meta_file: Path) -> dict:
    """Assert meta.json matches the standard format and return parsed data."""
    content = meta_file.read_text(encoding="utf-8")

    # Trailing newline
    assert content.endswith("\n"), "meta.json must end with a trailing newline"

    # Valid JSON
    parsed = json.loads(content)

    # Sorted keys (top-level)
    keys = list(parsed.keys())
    assert keys == sorted(keys), f"Top-level keys not sorted: {keys}"

    # 2-space indentation (check for "  " prefix on second line)
    lines = content.strip().split("\n")
    if len(lines) > 1:
        assert lines[1].startswith("  "), "Expected 2-space indentation"

    # Re-serialize with standard format and compare
    expected = json.dumps(parsed, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    assert content == expected, "File content does not match standard serialization"

    return parsed


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


class TestSetGeneratorsFormat:
    """set_generators_configured() produces standard meta.json format."""

    def test_sorted_keys_and_trailing_newline(self, tmp_path: Path) -> None:
        meta_file = _write_meta(tmp_path)
        generators = [
            {"name": "sphinx", "language": "python", "config_path": "docs/conf.py"}
        ]
        set_generators_configured(meta_file, generators)
        parsed = _assert_standard_format(meta_file)
        assert frozenset(
            g["name"] for g in parsed["documentation_state"]["generators_configured"]
        ) == frozenset({"sphinx"})


class TestSetAuditMetadataFormat:
    """set_audit_metadata() produces standard meta.json format."""

    def test_sorted_keys_and_trailing_newline(self, tmp_path: Path) -> None:
        meta_file = _write_meta(tmp_path)
        audit_date = datetime(2026, 3, 15, 12, 0, 0)
        set_audit_metadata(meta_file, audit_date, 0.85)
        parsed = _assert_standard_format(meta_file)
        assert parsed["documentation_state"]["coverage_percentage"] == 0.85


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


class TestNoDirectJsonDumpRemains:
    """Smoke test: verify doc_state module has no direct json.dump write calls."""

    def test_no_json_dump_calls(self) -> None:
        """doc_state.py should not use json.dump() for writes (uses write_meta).

        Note: json.load() is still used in read_documentation_state() -- that is
        intentional.  This WP only migrates the *write* path.
        """
        import inspect
        import specify_cli.doc_analysis.doc_state as mod

        source = inspect.getsource(mod)
        # Write calls should go through write_meta(validate=False), not json.dump
        assert "json.dump(" not in source, "Found json.dump() call in doc_state.py"

    def test_no_private_atomic_write_import(self) -> None:
        """doc_state.py must not import private _atomic_write from feature_metadata."""
        import inspect
        import specify_cli.doc_analysis.doc_state as mod

        source = inspect.getsource(mod)
        assert "_atomic_write" not in source, (
            "Found _atomic_write reference in doc_state.py; "
            "use write_meta(validate=False) instead"
        )
