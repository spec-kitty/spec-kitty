"""WP05 T027 — a placement-mismatch abort carries the real seeded count (#3390, FR-015).

Drives the REAL ``cutover_mission`` seed -> verify -> flip spine end to end (no
mock of ``cutover_mission`` itself, only of the placement port's resolved
home), so the seed phase genuinely writes ``status.events.jsonl`` to disk
*before* the flip fails. ``PlacementMismatchError`` must carry that
``seeded_count`` so a caller never under-reports already-written residue.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.migration import runtime_state_cutover as cutover_module
from specify_cli.migration.runtime_state_cutover import PlacementMismatchError, cutover_mission
from tests.unit.migration._backfill_fixture import build_mission

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def _force_mismatch(monkeypatch: pytest.MonkeyPatch, elsewhere: Path) -> None:
    """Make the placement port resolve every mission's PRIMARY home to
    *elsewhere* -- guaranteed to disagree with the real write target, so
    ``_flip_phase`` raises ``PlacementMismatchError`` for real (not mocked)."""
    monkeypatch.setattr(
        cutover_module,
        "_resolve_primary_home_or_degrade",
        lambda _feature_dir, **_owned: elsewhere,
    )


def test_placement_mismatch_error_carries_the_real_seeded_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Driving the real spine: the seed phase writes real events before the
    flip aborts, and the raised exception must carry that true count so a
    catching caller can build an honest CutoverResult."""
    alpha = build_mission(tmp_path, slug="alpha")
    _force_mismatch(monkeypatch, tmp_path / "elsewhere")

    events_path = alpha / "status.events.jsonl"
    events_before = events_path.stat().st_size

    with pytest.raises(PlacementMismatchError) as excinfo:
        cutover_mission(alpha)

    # The seed phase really did write to disk before the flip failed.
    assert events_path.stat().st_size > events_before

    assert excinfo.value.seeded_count > 0, "PlacementMismatchError must carry the real on-disk seeded_count so callers do not under-report already-written residue"
