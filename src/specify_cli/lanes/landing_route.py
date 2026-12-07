"""Which landing mechanism a not-yet-landed Mission uses (#8009, #7599, #6450).

A Mission lands through ``spec-kitty consolidate`` when it is coordination-bearing or has a
code (non-planning) lane in ``lanes.json``, until its landing is recorded. Acceptance precedes
consolidation for such a Mission (operator ruling 2026-12-07), so ``accept --mode pr`` defers
lane cleanup to ``consolidate`` and ``doctor workspaces --prune`` does not treat its lanes as
released. This neutral module is shared by ``acceptance`` and ``workspace``.
"""

from __future__ import annotations

from pathlib import Path

from specify_cli.lanes.persistence import CorruptLanesError

__all__ = ["lands_by_consolidation", "mission_lands_through_consolidation"]


def lands_by_consolidation(feature_dir: Path) -> bool:
    """Whether the Mission's topology is coordination-bearing (#6450 item 6).

    ``coord``/``lanes_with_coord`` Missions land through ``spec-kitty consolidate``;
    their coordination branch is internal, so an acceptance summary must not tell the
    operator to push it and open a pull request. Read from the same stored ``meta.json``
    the target-branch and minted-branch decisions already use: a Mission that records a
    ``coordination_branch`` is coordination-bearing whatever its explicit ``topology``
    spelling is.
    """
    from specify_cli.mission_metadata import load_meta_or_empty

    meta = load_meta_or_empty(feature_dir)
    return bool(meta.get("coordination_branch")) or str(meta.get("topology") or "") in {
        "coord",
        "lanes_with_coord",
    }


def _has_lanes_to_consolidate(feature_dir: Path, *, lands_by_consolidation: bool, corrupt_lanes: bool = False) -> bool:
    """Whether the Mission still has lanes for ``spec-kitty consolidate`` to land (#7599).

    Read from data already on disk, with no git read. The recorded landing
    (:func:`mission_runtime.landing.mission_has_landed`) is the only proof that nothing
    is left: a work package's ``done`` lane is not, since ``approved -> done`` and an
    unforced ``in_review -> done`` happen outside ``consolidate``. Until the landing,
    a coordination-bearing Mission and a Mission with a code (non-planning) lane in
    ``lanes.json`` land through ``consolidate``. An unreadable ``lanes.json`` answers
    *corrupt_lanes* (``False`` by default: the acceptance gates own that refusal; a
    destructive caller passes ``True`` to fail closed).
    """
    from mission_runtime import mission_has_landed
    from specify_cli.lanes.compute import is_planning_lane
    from specify_cli.lanes.persistence import read_lanes_json

    if mission_has_landed(feature_dir):
        return False
    if lands_by_consolidation:
        return True
    try:
        manifest = read_lanes_json(feature_dir)
    except CorruptLanesError:
        return corrupt_lanes
    return manifest is not None and any(not is_planning_lane(lane) for lane in manifest.lanes)


def mission_lands_through_consolidation(feature_dir: Path, *, corrupt_lanes: bool = False) -> bool:
    """Whether the not-yet-landed Mission in *feature_dir* still lands through ``spec-kitty consolidate`` (#8009).

    Coordination-bearing, or a code lane in ``lanes.json``, and no recorded landing
    (:func:`_has_lanes_to_consolidate`). *corrupt_lanes* is the answer for an unreadable ``lanes.json``.
    """
    return _has_lanes_to_consolidate(feature_dir, lands_by_consolidation=lands_by_consolidation(feature_dir), corrupt_lanes=corrupt_lanes)
