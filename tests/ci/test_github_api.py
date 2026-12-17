"""Exercise the real HTTP boundary of the CI scripts' GitHub client."""

from __future__ import annotations

import io
import json
import traceback
import urllib.error
from email.message import Message

import pytest

from scripts.ci import github_api

pytestmark = pytest.mark.fast
TOKEN = "test-private-token-should-never-appear"


def test_pages_reads_every_page_once_with_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    pages = {1: [{"id": n} for n in range(100)], 2: [{"id": 100}]}

    def respond(request, *, timeout):
        calls.append(request)
        assert request.get_method() == "GET"
        assert request.get_header("Authorization") == f"Bearer {TOKEN}"
        assert timeout == 30
        page = int(request.full_url.rsplit("page=", 1)[1])
        assert request.full_url == f"https://api.github.com/repos/spec-kitty/spec-kitty/actions/runs/7/artifacts?per_page=100&page={page}"
        return io.BytesIO(json.dumps({"artifacts": pages[page]}).encode())

    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setattr(github_api.urllib.request, "urlopen", respond)
    rows = github_api.GitHub("spec-kitty/spec-kitty").pages("actions/runs/7/artifacts", field="artifacts")
    assert [row["id"] for row in rows] == list(range(101))
    assert len(calls) == 2


def test_repository_must_be_an_owner_repo_pair() -> None:
    with pytest.raises(ValueError, match="invalid repository"):
        github_api.GitHub("spec-kitty/spec-kitty/../other")


@pytest.mark.parametrize(
    "body",
    [
        json.dumps({"message": f"Resource not accessible by integration {TOKEN}\n" + "x" * 900, "secret": "raw-body-private"}).encode(),
        b"not JSON raw-body-private",
        b"[123]",
        b'{"message": 123}',
        b'{"message": "' + b"x" * 9000 + b'"}',
        None,
        b"[" * 1500,
    ],
    ids=["github-message", "non-json", "non-object", "non-string-message", "oversized", "read-error", "deeply-nested"],
)
def test_http_failure_is_bounded_safe_and_never_retries(monkeypatch: pytest.MonkeyPatch, body: bytes | None) -> None:
    calls = []
    reads = []

    class BoundedResponse(io.BytesIO):
        def read(self, size=-1):
            reads.append(size)
            assert 0 < size <= 4096
            if body is None:
                raise OSError(f"private read failure {TOKEN}")
            return super().read(size)

    headers = Message()
    headers["X-GitHub-Request-Id"] = f"TEST:REQUEST:ID {TOKEN}\n" + "x" * 1000
    headers["X-Accepted-GitHub-Permissions"] = f"pull_requests=write {TOKEN}\t" + "x" * 1000
    headers["Authorization"] = f"Bearer {TOKEN}"
    headers["X-Private"] = "private-header-value"

    def refuse(request, *, timeout):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, 403, TOKEN, headers, BoundedResponse(body or b""))

    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setattr(github_api.urllib.request, "urlopen", refuse)
    with pytest.raises(ValueError, match="GitHub API HTTP 403") as caught:
        github_api.GitHub("spec-kitty/spec-kitty").request("actions/runs/7/artifacts")
    output = "".join(traceback.format_exception(caught.value))
    assert "HTTP 403" in str(caught.value)
    assert "TEST:REQUEST:ID" in output
    assert "pull_requests=write" in output
    assert all(secret not in output for secret in [TOKEN, "raw-body-private", "private-header-value"])
    assert len(str(caught.value)) < 1100
    assert "\n" not in str(caught.value)
    assert "\t" not in str(caught.value)
    assert "[redacted]" in output
    assert len(calls) == 1
    assert reads == [4096]
    if body and body.startswith(b'{"message": "Resource'):
        assert "Resource not accessible by integration" in output
        assert "[redacted]" in output
