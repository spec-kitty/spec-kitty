"""What Core's Charter adapter guarantees to its callers, over a local stand-in for the service.

The stand-in is a loopback HTTP server whose behaviour each test chooses: answer, refuse, or accept and never answer.
It needs no Charter build; the generated client must be present (``scripts/charter_service/generate_client.py``).
"""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from specify_cli.charter_service import (
    CharterEndpoint,
    CharterRefusal,
    CharterRefusalCode,
    CharterSession,
    pinned_contract_version,
)
from specify_cli.charter_service.generated.api.activation_api import ActivationApi
from specify_cli.charter_service.generated.api.service_api import ServiceApi
from specify_cli.charter_service.generated.models.selection_request import SelectionRequest

pytestmark = pytest.mark.fast

TOKEN = "t" * 40
SHORT = (1.0, 0.5)


def _info(contract_version: str) -> dict[str, object]:
    return {
        "contractVersion": contract_version,
        "serviceVersion": "0.1.0",
        "worktree": "w",
        "sourceFingerprint": "sha256:" + "0" * 64,
        "_links": {"self": {"href": "/api/v1/info"}},
    }


class _Stub:
    """A loopback server; ``answer`` maps (method, path) to (status, body), or to None for "never answer"."""

    def __init__(self) -> None:
        self.answer: dict[tuple[str, str], tuple[int, dict[str, object]] | None] = {}
        self.received: list[tuple[str, str]] = []
        self.release = threading.Event()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                key = (self.command, self.path.split("?", 1)[0])
                stub.received.append(key)
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                reply = stub.answer.get(key, (404, {"title": "Not Found", "status": 404}))
                if reply is None:
                    stub.release.wait(5)
                    return
                status, body = reply
                data = json.dumps(body).encode()
                kind = "application/problem+json" if status >= 400 else "application/json"
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PUT = do_POST = do_DELETE = _handle

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub() -> Iterator[_Stub]:
    server = _Stub()
    yield server
    server.close()


def _session(url: str) -> CharterSession:
    return CharterSession(CharterEndpoint(url=url, token=TOKEN), timeout=SHORT)


def test_handshake_accepts_the_pinned_contract_line(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/info")] = (200, _info(pinned_contract_version()))
    with _session(stub.url) as session:
        assert session.handshake().contract_version == pinned_contract_version()


def test_handshake_refuses_another_contract_line(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/info")] = (200, _info("0.9.0"))
    with _session(stub.url) as session, pytest.raises(CharterRefusal) as refusal:
        session.handshake()
    assert refusal.value.code is CharterRefusalCode.CONTRACT_MISMATCH
    assert "0.9.0" in refusal.value.message


def test_a_refused_connection_is_no_answer_not_an_empty_one() -> None:
    with socket.socket() as bound:
        bound.bind(("127.0.0.1", 0))  # bound, never listening: the connection is refused
        url = f"http://127.0.0.1:{bound.getsockname()[1]}"
        with _session(url) as session, pytest.raises(CharterRefusal) as refusal:
            session.read(lambda api, timeout: ServiceApi(api).get_service_info(_request_timeout=timeout))
    assert refusal.value.code is CharterRefusalCode.NO_ANSWER


def test_a_stalled_read_is_no_answer(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/info")] = None
    with _session(stub.url) as session, pytest.raises(CharterRefusal) as refusal:
        session.read(lambda api, timeout: ServiceApi(api).get_service_info(_request_timeout=timeout))
    assert refusal.value.code is CharterRefusalCode.NO_ANSWER


def test_a_write_with_no_answer_is_sent_once_and_its_outcome_is_unknown(stub: _Stub) -> None:
    path = "/api/v1/activations/A1/selections/directive/D1"
    stub.answer[("PUT", path)] = None
    with _session(stub.url) as session, pytest.raises(CharterRefusal) as refusal:
        session.write(
            lambda api, timeout: ActivationApi(api).select_activation_artifact(
                "A1", "directive", "D1", SelectionRequest(), if_match='"r1"', _request_timeout=timeout
            ),
            read_back="activation A1",
        )
    assert refusal.value.code is CharterRefusalCode.WRITE_OUTCOME_UNKNOWN
    assert "activation A1" in refusal.value.remedy
    assert stub.received.count(("PUT", path)) == 1, "the transport must not re-send a write"


def test_a_refusal_is_the_services_answer_with_its_code(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/activations/missing")] = (
        404,
        {"title": "Activation not found", "status": 404, "code": "activation_not_found", "detail": "No activation missing."},
    )
    with _session(stub.url) as session, pytest.raises(CharterRefusal) as refusal:
        session.read(lambda api, timeout: ActivationApi(api).get_activation("missing", _request_timeout=timeout))
    assert refusal.value.code is CharterRefusalCode.REFUSED
    assert (refusal.value.status, refusal.value.problem_code) == (404, "activation_not_found")


def test_a_rejected_token_names_the_token_file_and_never_the_token(stub: _Stub) -> None:
    stub.answer[("GET", "/api/v1/info")] = (401, {"title": "Unauthorized", "status": 401})
    with _session(stub.url) as session, pytest.raises(CharterRefusal) as refusal:
        session.handshake()
    assert refusal.value.status == 401
    assert "SPEC_KITTY_CHARTER_TOKEN_FILE" in refusal.value.remedy
    assert TOKEN not in str(refusal.value) and TOKEN not in json.dumps(refusal.value.to_dict())


def test_no_configuration_is_a_named_refusal(tmp_path: Path) -> None:
    with pytest.raises(CharterRefusal) as refusal:
        CharterEndpoint.from_env({})
    assert refusal.value.code is CharterRefusalCode.NOT_CONFIGURED
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN + "\n", encoding="utf-8")
    endpoint = CharterEndpoint.from_env({"SPEC_KITTY_CHARTER_URL": "http://127.0.0.1:1/", "SPEC_KITTY_CHARTER_TOKEN_FILE": str(token_file)})
    assert endpoint == CharterEndpoint(url="http://127.0.0.1:1", token=TOKEN)
    assert TOKEN not in repr(endpoint)
