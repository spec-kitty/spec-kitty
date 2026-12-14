"""Contract tests: validate fixture data against Pydantic Event model.

These tests prove that the fixture data documented in
docs/archive/api/batch-api-contract.md (rehomed from contracts/, then archived) and carried in
contracts/fixtures/ is valid according to the public ``spec_kitty_events``
Pydantic Event model.

Run: python -m pytest tests/contract/test_handoff_fixtures.py -v
"""

import json
from pathlib import Path

import pytest

from spec_kitty_events import Event


pytestmark = [pytest.mark.contract, pytest.mark.fast]
# ---------------------------------------------------------------------------
# Fixture data: one event per documented event type.
# These match the examples in docs/archive/api/batch-api-contract.md.
# ---------------------------------------------------------------------------

# Shared placeholder identity values for fixture envelopes. The handoff
# serialization tests only need these to be schema-valid (per the public
# spec_kitty_events.Event Pydantic model); their semantic content is
# irrelevant to the assertions below.
_FIXTURE_BUILD_ID = "spec-kitty-cli@a1b2c3d4e5f6"
_FIXTURE_PROJECT_UUID = "550e8400-e29b-41d4-a716-446655440000"
_FIXTURE_PROJECT_SLUG = "spec-kitty"
_FIXTURE_CORRELATION_ID = "01JMBYZ0000000000000000000"
_FIXTURE_SCHEMA_VERSION = "3.0.0"
_FIXTURE_DATA_TIER = 0


FIXTURE_EVENTS = [
    # 1. WPStatusChanged (from fixture_01)
    {
        "event_id": "01JMBY7K8N3QRVX2DPFG5HWT4E",
        "event_type": "WPStatusChanged",
        "aggregate_id": "WP01",
        "payload": {
            "wp_id": "WP01",
            "from_lane": "planned",
            "to_lane": "in_progress",
            "actor": "claude-agent",
            "mission_slug": "039-cli-2x-readiness",
            "execution_mode": "worktree",
        },
        "timestamp": "2026-02-12T10:00:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 1,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 2. WPCreated (from fixture_02)
    {
        "event_id": "01JMBYA1B2C3D4E5F6G7H8J9KB",
        "event_type": "WPCreated",
        "aggregate_id": "WP10",
        "payload": {
            "wp_id": "WP10",
            "wp_title": "End-to-end integration test suite",
            "mission_slug": "039-cli-2x-readiness",
            "depends_on": ["WP02", "WP03"],
            "actor": "claude",
        },
        "timestamp": "2026-02-12T11:01:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 11,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 3. WPAssigned
    {
        "event_id": "01JMBYD5E6F7G8H9J0K1W2MACP",
        "event_type": "WPAssigned",
        "aggregate_id": "WP07",
        "payload": {
            "wp_id": "WP07",
            "agent_id": "wp07-agent",
            "phase": "implementation",
            "retry_count": 0,
        },
        "timestamp": "2026-02-12T10:26:30+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 5,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 4. MissionCreated (from fixture_02)
    {
        "event_id": "01JMBYA1B2C3D4E5F6G7H8J9KC",
        "event_type": "MissionCreated",
        "aggregate_id": "040-next-feature",
        "payload": {
            "mission_slug": "040-next-feature",
            "mission_number": 40,
            "mission_type": "software-dev",
            "target_branch": "main",
            "wp_count": 5,
            "friendly_name": "040 Next Feature",
            "purpose_tldr": "040 Next Feature",
            "purpose_context": "Deliver 040 Next Feature on main.",
            "created_at": "2026-02-12T11:02:00+00:00",
        },
        "timestamp": "2026-02-12T11:02:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 12,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 5. MissionClosed
    {
        "event_id": "01JMBYE6F7G8H9J0K1W2M3NBDQ",
        "event_type": "MissionClosed",
        "aggregate_id": "039-cli-2x-readiness",
        "payload": {
            "mission_slug": "039-cli-2x-readiness",
            "mission_number": 39,
            "mission_type": "software-dev",
            "total_wps": 9,
            "completed_at": "2026-02-12T18:00:00+00:00",
            "total_duration": "8h 30m",
        },
        "timestamp": "2026-02-12T18:00:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 100,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 6. HistoryAdded
    {
        "event_id": "01JMBYF7G8H9J0K1W2M3N4PCER",
        "event_type": "HistoryAdded",
        "aggregate_id": "WP07",
        "payload": {
            "wp_id": "WP07",
            "entry_type": "note",
            "entry_content": "Completed contract document with fixture data",
            "author": "wp07-agent",
        },
        "timestamp": "2026-02-12T14:00:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 50,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 7. ErrorLogged
    {
        "event_id": "01JMBYG8H9J0K1W2M3N4P5QDFS",
        "event_type": "ErrorLogged",
        "aggregate_id": "WP03",
        "payload": {
            "error_type": "validation",
            "error_message": "Missing required field: wp_id in WPCreated payload",
            "wp_id": "WP03",
            "stack_trace": None,
            "agent_id": "wp03-agent",
        },
        "timestamp": "2026-02-12T15:00:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 60,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
    # 8. DependencyResolved
    {
        "event_id": "01JMBYH9J0K1W2M3N4P5Q6REGT",
        "event_type": "DependencyResolved",
        "aggregate_id": "WP04",
        "payload": {
            "wp_id": "WP04",
            "dependency_wp_id": "WP02",
            "resolution_type": "completed",
        },
        "timestamp": "2026-02-12T16:00:00+00:00",
        "build_id": _FIXTURE_BUILD_ID,
        "node_id": "a1b2c3d4e5f6",
        "lamport_clock": 70,
        "causation_id": None,
        "project_uuid": _FIXTURE_PROJECT_UUID,
        "project_slug": _FIXTURE_PROJECT_SLUG,
        "correlation_id": _FIXTURE_CORRELATION_ID,
        "schema_version": _FIXTURE_SCHEMA_VERSION,
        "data_tier": _FIXTURE_DATA_TIER,
    },
]


def _event_test_id(event_data: dict) -> str:
    """Generate a human-readable test ID from fixture event."""
    return f"{event_data['event_type']}:{event_data['event_id'][:12]}"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestFixtureValidation:
    """Validate that every fixture event passes the Pydantic Event model."""

    @pytest.mark.parametrize("event_data", FIXTURE_EVENTS, ids=_event_test_id)
    def test_fixture_validates_against_event_model(self, event_data: dict):
        """Each fixture event must parse successfully via the Pydantic Event model."""
        event = Event(**event_data)
        assert event.event_id == event_data["event_id"]
        assert event.event_type == event_data["event_type"]
        assert event.aggregate_id == event_data["aggregate_id"]
        assert event.lamport_clock == event_data["lamport_clock"]
        assert event.node_id == event_data["node_id"]

    @pytest.mark.parametrize("event_data", FIXTURE_EVENTS, ids=_event_test_id)
    def test_fixture_event_id_is_valid_ulid(self, event_data: dict):
        """event_id must be exactly 26 Crockford Base32 characters."""
        import re

        ulid_pattern = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
        assert ulid_pattern.match(event_data["event_id"]), (
            f"event_id {event_data['event_id']!r} does not match ULID pattern"
        )

class TestEventTypeCoverage:
    """Ensure fixtures cover all documented event types."""

    def test_all_event_types_covered(self):
        """Fixtures must include at least one event for each of the 8 documented types."""
        fixture_types = {e["event_type"] for e in FIXTURE_EVENTS}
        expected_types = {
            "WPStatusChanged",
            "WPCreated",
            "WPAssigned",
            "MissionCreated",
            "MissionClosed",
            "HistoryAdded",
            "ErrorLogged",
            "DependencyResolved",
        }
        assert fixture_types == expected_types, (
            f"Missing types: {expected_types - fixture_types}, Extra types: {fixture_types - expected_types}"
        )


class TestFixtureJsonFiles:
    """Validate the fixture JSON files in contracts/fixtures/."""

    FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent / "contracts" / "fixtures"

    def _load_fixture(self, filename: str) -> dict:
        """Load and parse a fixture JSON file."""
        path = self.FIXTURES_DIR / filename
        assert path.exists(), f"Fixture file not found: {path}"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_fixture_01_events_validate(self):
        """fixture_01 events pass Pydantic Event model."""
        data = self._load_fixture("fixture_01_single_wp_status_changed.json")
        for event_data in data["request"]["events"]:
            # Extract core fields for the Pydantic model
            core = {
                "event_id": event_data["event_id"],
                "event_type": event_data["event_type"],
                "aggregate_id": event_data["aggregate_id"],
                "payload": event_data["payload"],
                "timestamp": event_data["timestamp"],
                "build_id": event_data["build_id"],
                "node_id": event_data["node_id"],
                "lamport_clock": event_data["lamport_clock"],
                "causation_id": event_data.get("causation_id"),
                "project_uuid": event_data["project_uuid"],
                "project_slug": event_data.get("project_slug"),
                "correlation_id": event_data["correlation_id"],
                "schema_version": event_data.get("schema_version", "3.0.0"),
                "data_tier": event_data.get("data_tier", 0),
            }
            event = Event(**core)
            assert event.event_id == event_data["event_id"]

    def test_fixture_02_events_validate(self):
        """fixture_02 events (mixed batch) pass Pydantic Event model."""
        data = self._load_fixture("fixture_02_mixed_batch.json")
        assert len(data["request"]["events"]) == 3
        for event_data in data["request"]["events"]:
            core = {
                "event_id": event_data["event_id"],
                "event_type": event_data["event_type"],
                "aggregate_id": event_data["aggregate_id"],
                "payload": event_data["payload"],
                "timestamp": event_data["timestamp"],
                "build_id": event_data["build_id"],
                "node_id": event_data["node_id"],
                "lamport_clock": event_data["lamport_clock"],
                "causation_id": event_data.get("causation_id"),
                "project_uuid": event_data["project_uuid"],
                "project_slug": event_data.get("project_slug"),
                "correlation_id": event_data["correlation_id"],
                "schema_version": event_data.get("schema_version", "3.0.0"),
                "data_tier": event_data.get("data_tier", 0),
            }
            Event(**core)

    def test_fixture_03_is_same_event_id_as_fixture_01(self):
        """fixture_03 (duplicate) must use the same event_id as fixture_01."""
        f01 = self._load_fixture("fixture_01_single_wp_status_changed.json")
        f03 = self._load_fixture("fixture_03_duplicate_event.json")
        assert f01["request"]["events"][0]["event_id"] == f03["request"]["events"][0]["event_id"]

    def test_fixture_04_has_rejection(self):
        """fixture_04 expected response has 'rejected' status."""
        data = self._load_fixture("fixture_04_rejected_event.json")
        results = data["expected_response"]["body"]["results"]
        assert len(results) == 1
        assert results[0]["status"] == "rejected"
        assert "error" in results[0]

    def test_fixture_05_is_http_400(self):
        """fixture_05 expected response is HTTP 400 with error and details."""
        data = self._load_fixture("fixture_05_http_400_error.json")
        assert data["expected_response"]["status_code"] == 400
        body = data["expected_response"]["body"]
        assert "error" in body
        assert "details" in body


class TestLaneMapping:
    """Validate canonical lane payload in fixtures."""

    def test_wp_status_changed_uses_canonical_lane_values(self):
        """WPStatusChanged fixture events use canonical lane values."""
        valid_lanes = {"planned", "claimed", "in_progress", "for_review", "approved", "done", "blocked", "canceled"}
        for event_data in FIXTURE_EVENTS:
            if event_data["event_type"] == "WPStatusChanged":
                payload = event_data["payload"]
                assert payload["from_lane"] in valid_lanes, f"Invalid from_lane: {payload['from_lane']}"
                assert payload["to_lane"] in valid_lanes, f"Invalid to_lane: {payload['to_lane']}"
