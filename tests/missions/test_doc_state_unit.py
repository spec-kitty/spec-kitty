"""Unit tests for doc_state.py — iteration mode canonicalisation.

Covers canonical_iteration_mode() (canonical tokens, the legacy read-only alias,
rejected values) and read_documentation_state() surfacing the legacy alias
canonically without rewriting the file.
All tests use tmp_path (no real project required).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from specify_cli.doc_analysis.doc_state import (
    ITERATION_MODES,
    canonical_iteration_mode,
    read_documentation_state,
)

pytestmark = pytest.mark.fast


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


_VALID_META_BASE: dict = {
    "feature_number": "001",
    "slug": "001-test",
    "mission_slug": "001-test",
    "friendly_name": "Test Feature",
    "mission": "documentation",
    "target_branch": "main",
    "created_at": "2026-01-01T00:00:00+00:00",
}


def _make_meta(path: Path, extra: dict | None = None) -> Path:
    """Write a valid meta.json to *path* and return the Path."""
    data: dict = {**_VALID_META_BASE}
    if extra:
        data.update(extra)
    meta = path / "meta.json"
    meta.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


class TestIterationModeCanon:
    """Canonical tokens round-trip; the legacy alias is read-only."""

    @pytest.mark.parametrize("mode", sorted(ITERATION_MODES))
    def test_canonical_tokens_are_identity(self, mode: str) -> None:
        assert canonical_iteration_mode(mode) == mode

    def test_legacy_alias_maps_to_mission_specific(self) -> None:
        assert canonical_iteration_mode("feature_specific") == "mission_specific"

    @pytest.mark.parametrize("value", ["mission-specific", "gap-filling", "bogus", None, 3])
    def test_unknown_values_are_rejected(self, value: object) -> None:
        assert canonical_iteration_mode(value) is None

    def test_read_surfaces_legacy_value_canonically_without_rewriting(self, tmp_path: Path) -> None:
        meta = _make_meta(
            tmp_path,
            {"mission_type": "documentation", "documentation_state": {"iteration_mode": "feature_specific"}},
        )

        state = read_documentation_state(meta)

        assert state is not None
        assert state["iteration_mode"] == "mission_specific"
        # read-only alias: the file on disk is untouched
        assert json.loads(meta.read_text())["documentation_state"]["iteration_mode"] == "feature_specific"
