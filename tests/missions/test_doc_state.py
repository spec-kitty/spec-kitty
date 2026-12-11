"""Tests for documentation state management."""

import json
from kernel.clock import datetime

import pytest

from specify_cli.doc_analysis.doc_state import (
    set_generators_configured,
    set_audit_metadata,
    read_documentation_state,
)

pytestmark = pytest.mark.fast


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------

_VALID_META_BASE = {
    "feature_number": "001",
    "slug": "001-test",
    "mission_slug": "001-test",
    "friendly_name": "Test",
    "mission_type": "documentation",
    "target_branch": "main",
    "created_at": "2026-01-01T00:00:00+00:00",
}


def _write_meta(path, extra=None):
    """Write a valid meta.json with all required fields and optional extras."""
    data = {**_VALID_META_BASE}
    if extra:
        data.update(extra)
    meta_file = path / "meta.json" if path.name != "meta.json" else path
    meta_file.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return meta_file

# Test state reading
def test_read_documentation_state(tmp_path):
    """Test reading state from meta.json."""
    meta_file = _write_meta(tmp_path, extra={
        "documentation_state": {
            "iteration_mode": "gap_filling",
            "divio_types_selected": ["tutorial"],
            "generators_configured": [],
            "target_audience": "end-users",
            "last_audit_date": "2026-01-12T00:00:00Z",
            "coverage_percentage": 0.5,
        }
    })

    state = read_documentation_state(meta_file)
    assert state is not None
    assert state["iteration_mode"] == "gap_filling"
    assert state["coverage_percentage"] == 0.5


# Test non-documentation missions unaffected
def test_read_state_for_non_doc_mission(tmp_path):
    """Test returns None for non-documentation missions."""
    meta_file = _write_meta(tmp_path, extra={"mission_type": "software-dev"})

    state = read_documentation_state(meta_file)
    assert state is None


def test_set_generators_configured(tmp_path):
    """Test set_generators_configured updates state."""
    meta_file = _write_meta(tmp_path)

    generators = [{"name": "sphinx", "language": "python", "config_path": "docs/conf.py"}]
    set_generators_configured(meta_file, generators)

    with open(meta_file) as f:
        meta = json.load(f)
    assert frozenset(
        g["name"] for g in meta["documentation_state"]["generators_configured"]
    ) == frozenset({"sphinx"})


def test_set_audit_metadata(tmp_path):
    """Test set_audit_metadata updates state."""
    meta_file = _write_meta(tmp_path)

    audit_date = datetime(2026, 1, 12, 10, 30, 0)
    set_audit_metadata(meta_file, audit_date, 0.75)

    with open(meta_file) as f:
        meta = json.load(f)
    assert meta["documentation_state"]["last_audit_date"] == "2026-01-12T10:30:00"
    assert meta["documentation_state"]["coverage_percentage"] == 0.75


def test_invalid_generator_config_rejected(tmp_path):
    """Test invalid generator config raises ValueError."""
    meta_file = _write_meta(tmp_path)

    # Missing 'name' field
    with pytest.raises(ValueError, match="missing 'name' field"):
        set_generators_configured(meta_file, [{"language": "python"}])

    # Invalid generator name
    with pytest.raises(ValueError, match="Invalid generator name"):
        set_generators_configured(meta_file, [
            {"name": "invalid", "language": "python", "config_path": "docs/conf.py"}
        ])


def test_invalid_coverage_percentage_rejected(tmp_path):
    """Test invalid coverage_percentage raises ValueError."""
    meta_file = _write_meta(tmp_path)

    # Too high
    with pytest.raises(ValueError, match="must be 0.0-1.0"):
        set_audit_metadata(meta_file, None, 1.5)

    # Negative
    with pytest.raises(ValueError, match="must be 0.0-1.0"):
        set_audit_metadata(meta_file, None, -0.1)
