"""The shared predicate ``canceled_dependency_lane_ids`` (#7931, #7881).

Both ``accept --mode pr`` (its lane cleanup) and ``consolidate`` (its claim and cleanup) decide
from this one function which fully canceled lanes a live lane still depends on.
"""

from __future__ import annotations

from dataclasses import replace

from specify_cli.consolidation import canceled_dependency_lane_ids
from specify_cli.lanes.models import ExecutionLane, LanesManifest


def _manifest() -> LanesManifest:
    return LanesManifest(
        version=1,
        mission_slug="demo-01ABCDEF",
        mission_id="01ABCDEF" + "0" * 18,
        mission_branch="kitty/mission-demo-01ABCDEF",
        target_branch="main",
        lanes=[],
        computed_at="2026-11-06T00:00:00+00:00",
        computed_from="test",
    )


def _lane(lane_id: str, wp: str, *depends: str) -> ExecutionLane:
    return ExecutionLane(lane_id=lane_id, wp_ids=(wp,), write_scope=(), predicted_surfaces=(), depends_on_lanes=depends, parallel_group=0)


def test_canceled_dependency_lanes_are_found_transitively() -> None:
    manifest = replace(
        _manifest(),
        lanes=[
            _lane("lane-a", "WP01"),
            _lane("lane-b", "WP02", "lane-a"),
            _lane("lane-c", "WP03", "lane-b"),
            _lane("lane-d", "WP04"),
            _lane("lane-e", "WP05", "lane-x"),
        ],
    )
    held = canceled_dependency_lane_ids(manifest, frozenset({"WP01", "WP02", "WP04"}))
    assert held == {"lane-a", "lane-b"}


def test_canceled_lane_that_depends_on_a_live_lane_is_not_held() -> None:
    # The #7881 shape: the canceled lane depends on a live one; nothing live depends on it.
    manifest = replace(_manifest(), lanes=[_lane("lane-a", "WP01"), _lane("lane-b", "WP02", "lane-a")])
    assert canceled_dependency_lane_ids(manifest, frozenset({"WP02"})) == frozenset()


def test_canceled_dependency_walk_terminates_on_a_cycle() -> None:
    # read_lanes_json does not reject cycles; a hand-edited lanes.json must not hang accept.
    manifest = replace(_manifest(), lanes=[_lane("lane-a", "WP01", "lane-b"), _lane("lane-b", "WP02", "lane-a", "lane-b"), _lane("lane-c", "WP03", "lane-a")])
    assert canceled_dependency_lane_ids(manifest, frozenset({"WP03"})) == frozenset()
    assert canceled_dependency_lane_ids(manifest, frozenset({"WP02"})) == {"lane-b"}


def test_planning_lane_is_neither_live_nor_held() -> None:
    # Consolidate's rule: a planning lane is never a live dependent and never a held dependency.
    planning_dependent = replace(_manifest(), lanes=[_lane("lane-a", "WP01"), _lane("lane-planning", "WP02", "lane-a")])
    assert canceled_dependency_lane_ids(planning_dependent, frozenset({"WP01"})) == frozenset()
    planning_dependency = replace(_manifest(), lanes=[_lane("lane-planning", "WP02"), _lane("lane-b", "WP03", "lane-planning")])
    assert canceled_dependency_lane_ids(planning_dependency, frozenset({"WP02"})) == frozenset()
