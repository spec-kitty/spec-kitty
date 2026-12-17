"""Small read-only GitHub REST client for CI scripts.

Authenticates with ``GH_TOKEN`` and never puts the token or a raw response
body into an error message.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

__all__ = ["GitHub"]


def _http_failure(error: urllib.error.HTTPError, token: str) -> str:
    """Expose bounded GitHub diagnostics without credentials or raw responses."""
    message: Any = None
    try:
        with error:
            payload = json.loads(error.read(4096))
        if isinstance(payload, dict):
            message = payload.get("message")
    except (OSError, ValueError, RecursionError):
        pass

    def bounded(value: Any, limit: int) -> str:
        text = value if isinstance(value, str) else "unavailable"
        if token:
            text = text.replace(token, "[redacted]")
        # Quote control characters before bounding the final emitted text.
        return json.dumps(text, ensure_ascii=True)[:limit]

    headers = error.headers
    return (
        f"GitHub API HTTP {error.code}: message={bounded(message, 512)}; "
        f"request_id={bounded(headers.get('X-GitHub-Request-Id') if headers else None, 128)}; "
        f"accepted_permissions={bounded(headers.get('X-Accepted-GitHub-Permissions') if headers else None, 256)}"
    )


class GitHub:
    """Authenticated GET boundary for one repository; errors never include credentials."""

    def __init__(self, repository: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("invalid repository")
        self.repository = repository

    def request(self, path: str) -> Any:
        token = os.environ["GH_TOKEN"]
        request = urllib.request.Request(
            f"https://api.github.com/repos/{self.repository}/{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise ValueError(_http_failure(error, token)) from None

    def pages(self, path: str, field: str | None = None) -> list[dict[str, Any]]:
        rows = []
        for page in range(1, 101):
            separator = "&" if "?" in path else "?"
            result = self.request(f"{path}{separator}per_page=100&page={page}")
            batch = result[field] if field else result
            rows.extend(batch)
            if len(batch) < 100:
                return rows
        raise ValueError("API result exceeded bounded pagination; refusing incomplete evidence")
