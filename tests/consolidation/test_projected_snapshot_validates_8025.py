"""#8025: the snapshot consolidation projects onto the target is the one ``status validate`` accepts.

The coordination-to-target bookkeeping projection used to write ``status.json`` from a
transitions-only reduction, while ``agent status validate`` compares against the full
materialization (annotations folded, Mission identity stamped, generation kept). A landed
Mission then failed validation, and the missing ``schema_version`` made a later
``materialize`` replay at the legacy generation.

These tests drive the projection itself over a coordination-shaped fixture; they do not run
``consolidate`` end to end.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import specify_cli.status  # noqa: F401  # import-order guard (mirror production)
from specify_cli.consolidation.bookkeeping_projection import _project_status_bookkeeping_to_target
from specify_cli.status import materialize, materialize_snapshot, materialize_to_json
from specify_cli.status.models import InnerStateChanged, Lane, StatusEvent, WPInnerStateDelta
from specify_cli.status.reducer import CURRENT_SNAPSHOT_SCHEMA_VERSION
from specify_cli.status.store import append_annotations_atomic_verified
from specify_cli.status.validate import validate_materialization_drift
from tests._support.status_seed import seed_status_event

pytestmark = [pytest.mark.fast]

_SLUG = "test-projected-snapshot-8025"
_MISSION_ID = "01KTDVHZKGCHCW6HQ4V577PNE8"
_CLAIM = "01TESTCWP01CLM000000000001"
_NOTE = "01TESTAWP01NTE000000000002"
_DONE = "01TESTCWP01DNE000000000003"


def _transition(feature_dir: Path, *, event_id: str, from_lane: Lane, to_lane: Lane, at: str, actor: str) -> None:
    seed_status_event(
        feature_dir,
        StatusEvent(
            event_id=event_id,
            mission_slug=_SLUG,
            mission_id=_MISSION_ID,
            wp_id="WP01",
            from_lane=from_lane,
            to_lane=to_lane,
            at=at,
            actor=actor,
            force=False,
            execution_mode="worktree",
        ),
    )


def _mission(tmp_path: Path) -> tuple[Path, Path]:
    """A target Mission directory that already holds a claim, and a coordination copy that is ahead of it."""
    mid8 = _MISSION_ID[:8]
    primary_dir = tmp_path / "kitty-specs" / _SLUG
    primary_dir.mkdir(parents=True)
    meta = {
        "mission_id": _MISSION_ID,
        "mission_slug": _SLUG,
        "slug": _SLUG,
        "mission_number": 7,
        "mission_type": "software-dev",
        "coordination_branch": f"kitty/mission-{_SLUG}-{mid8}",
        "target_branch": "main",
    }
    (primary_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    _transition(primary_dir, event_id=_CLAIM, from_lane=Lane.PLANNED, to_lane=Lane.CLAIMED, at="2026-06-06T11:00:00+00:00", actor="claude")

    coord_name = f"{_SLUG}-{mid8}"
    coord_specs = tmp_path / ".worktrees" / f"{coord_name}-coord" / "kitty-specs" / coord_name
    coord_specs.mkdir(parents=True)
    _transition(coord_specs, event_id=_CLAIM, from_lane=Lane.PLANNED, to_lane=Lane.CLAIMED, at="2026-06-06T11:00:00+00:00", actor="claude")
    append_annotations_atomic_verified(
        coord_specs,
        [InnerStateChanged(event_id=_NOTE, wp_id="WP01", at="2026-06-06T11:30:00+00:00", actor="claude", delta=WPInnerStateDelta(note="reviewed the parser"))],
    )
    _transition(coord_specs, event_id=_DONE, from_lane=Lane.APPROVED, to_lane=Lane.DONE, at="2026-06-06T12:00:00+00:00", actor="merge")
    return primary_dir, coord_specs


def test_the_projected_snapshot_passes_status_validate(tmp_path: Path) -> None:
    primary_dir, coord_specs = _mission(tmp_path)
    materialize(primary_dir)

    _events_path, status_path = _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    assert validate_materialization_drift(primary_dir) == []
    assert status_path.read_text(encoding="utf-8") == materialize_to_json(materialize_snapshot(primary_dir))


def test_the_projected_snapshot_keeps_annotations_identity_and_generation(tmp_path: Path) -> None:
    primary_dir, coord_specs = _mission(tmp_path)
    materialize(primary_dir)

    _events_path, status_path = _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    snapshot = json.loads(status_path.read_text(encoding="utf-8"))
    assert snapshot["schema_version"] == CURRENT_SNAPSHOT_SCHEMA_VERSION
    assert snapshot["mission_number"] == "7"
    assert snapshot["mission_type"] == "software-dev"
    assert "reviewed the parser" in json.dumps(snapshot["work_packages"]["WP01"])


def test_a_target_snapshot_of_the_legacy_generation_stays_at_it(tmp_path: Path) -> None:
    """A snapshot that records no ``schema_version`` replays at the legacy generation, as ``materialize`` does."""
    primary_dir, coord_specs = _mission(tmp_path)
    (primary_dir / "status.json").write_text("{}\n", encoding="utf-8")

    _events_path, status_path = _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    assert "schema_version" not in json.loads(status_path.read_text(encoding="utf-8"))
    assert validate_materialization_drift(primary_dir) == []


def test_a_target_without_a_snapshot_gets_one_of_the_current_generation(tmp_path: Path) -> None:
    primary_dir, coord_specs = _mission(tmp_path)

    _events_path, status_path = _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    assert json.loads(status_path.read_text(encoding="utf-8"))["schema_version"] == CURRENT_SNAPSHOT_SCHEMA_VERSION
    assert validate_materialization_drift(primary_dir) == []


def test_a_projection_that_cannot_materialize_leaves_both_target_files_untouched(tmp_path: Path) -> None:
    """The snapshot is computed before the first write, so a refusal changes nothing on the target."""
    primary_dir, coord_specs = _mission(tmp_path)
    materialize(primary_dir)
    events_before = (primary_dir / "status.events.jsonl").read_bytes()
    status_before = (primary_dir / "status.json").read_bytes()
    (primary_dir / "meta.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(Exception, match="meta.json"):
        _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    assert (primary_dir / "status.events.jsonl").read_bytes() == events_before
    assert (primary_dir / "status.json").read_bytes() == status_before


def test_an_unreadable_target_snapshot_is_replaced(tmp_path: Path) -> None:
    primary_dir, coord_specs = _mission(tmp_path)
    (primary_dir / "status.json").write_bytes(b"\xff\xfe not utf-8")

    _events_path, status_path = _project_status_bookkeeping_to_target(main_repo=tmp_path, mission_slug=_SLUG, status_feature_dir=coord_specs)

    assert "WP01" in json.loads(status_path.read_text(encoding="utf-8"))["work_packages"]
    assert validate_materialization_drift(primary_dir) == []
