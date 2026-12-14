"""The establish-and-consult journey's own guarantees, over the loopback stand-in for a Charter service."""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.charter_service import CharterEndpoint, CharterRefusal, CharterRefusalCode, CharterSession
from specify_cli.charter_service.journey import (
    Arrangement,
    ConsultedContext,
    Established,
    Selection,
    consult,
    establish,
    load_arrangement,
    read_pointer,
    recover,
    write_pointer,
)
from tests.specify_cli.charter_service.conftest import _Stub

pytestmark = pytest.mark.fast

TOKEN = "t" * 40
REVISION = "sha256:" + "1" * 64


def _session(stub: _Stub) -> CharterSession:
    return CharterSession(CharterEndpoint(url=stub.url, token=TOKEN), timeout=(1.0, 0.5))


def _activation(activation_id: str, revision: str = REVISION) -> dict[str, object]:
    return {
        "activationId": activation_id,
        "revision": revision,
        "config": {"schemaVersion": 2, "packs": [{"packId": "foundation"}]},
        "_links": {"self": {"href": f"/api/v1/activations/{activation_id}"}},
    }


def _types(activation_id: str, active: list[str]) -> dict[str, object]:
    return {
        "activationId": activation_id,
        "revision": REVISION,
        "governanceFingerprint": REVISION,
        "summary": {"active": len(active), "inactive": 0, "excluded": 0, "required": 0, "locked": 0, "skipped": 0},
        "items": [
            {
                "kind": "mission_type",
                "artifactId": t,
                "packId": "foundation",
                "level": "built-in",
                "state": "active",
                "required": False,
                "policy": "open",
                "reason": "selected",
                "_links": {},
            }
            for t in active
        ],
        "environment": [],
        "inapplicable": [],
        "pageInfo": {"hasNextPage": False, "pageSize": 50},
        "_links": {"self": {"href": f"/api/v1/activations/{activation_id}/artifacts"}},
    }


def test_the_example_arrangement_reads_as_written() -> None:
    path = Path(__file__).resolve().parents[3] / "scripts" / "charter_service" / "first-contact-arrangement.yaml"
    arrangement = load_arrangement(path)
    assert arrangement.packs == ("foundation",)
    assert arrangement.selections == (Selection(kind="mission_type", artifact_id="software-dev", cascade=("all",)),)
    assert "not a ratified default" in arrangement.label


def test_establishing_creates_only_and_a_lost_answer_is_read_back_not_repeated(stub: _Stub) -> None:
    put = ("PUT", "/api/v1/activations/sk-1")
    stub.answer[put] = None  # the service never answers the create
    arrangement = Arrangement(label="test", packs=("foundation",))
    with _session(stub) as session:
        with pytest.raises(CharterRefusal) as refusal:
            establish(session, arrangement, "sk-1")
        assert refusal.value.code is CharterRefusalCode.WRITE_OUTCOME_UNKNOWN
        stub.answer[("GET", "/api/v1/activations/sk-1")] = (200, _activation("sk-1"))
        assert recover(session, "sk-1", "test") == Established("sk-1", REVISION, "test")
    assert stub.received.count(put) == 1


def test_reading_back_an_activation_that_is_not_held_says_so(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/activations/sk-2")] = (
        404,
        {"title": "Activation not found", "status": 404, "code": "activation_not_found"},
    )
    with _session(stub) as session:
        assert recover(session, "sk-2", "test") is None


def test_a_mission_type_not_in_force_is_a_refusal_not_an_empty_context(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/activations/sk-3/artifacts")] = (200, _types("sk-3", ["software-dev"]))
    with _session(stub) as session, pytest.raises(CharterRefusal) as refusal:
        consult(session, "sk-3", "research", "specify")
    assert refusal.value.code is CharterRefusalCode.NOT_ESTABLISHED
    assert ("GET", "/api/v1/activations/sk-3/mission-types/research/actions/specify/context") not in stub.received


def test_an_empty_context_names_the_activation_it_came_from() -> None:
    text = ConsultedContext("sk-4", REVISION, REVISION, "software-dev", "specify", (), 0).render()
    assert "sk-4" in text and REVISION in text
    assert "No artifact in force governs this action" in text


def test_the_pointer_round_trips_and_its_absence_is_not_established(tmp_path: Path) -> None:
    with pytest.raises(CharterRefusal) as refusal:
        read_pointer(tmp_path)
    assert refusal.value.code is CharterRefusalCode.NOT_ESTABLISHED
    established = Established("sk-5", REVISION, "first-contact")
    write_pointer(tmp_path, established)
    assert read_pointer(tmp_path) == established
