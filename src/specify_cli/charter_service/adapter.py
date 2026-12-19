"""Core's connection to a Charter service, through the client generated from the pinned contract.

First Contact (spec-kitty-charter#768): Core consumes governance through Charter and does not resolve it itself.
This module is the one place Core turns a call of the generated client into an answer or a named refusal.

- **Where the service is.** Core takes an endpoint and a credential from the environment
  (``SPEC_KITTY_CHARTER_URL``; ``SPEC_KITTY_CHARTER_TOKEN_FILE``, a file holding the bearer token). Who starts the
  service is the deployer's decision (spec-kitty-charter ADR-0086); nothing here starts one.
- **Which contract.** :meth:`CharterSession.handshake` reads the service's info and refuses a service whose contract
  ``major.minor`` is not the one the client was generated from (``client.lock.yaml``).
- **No answer is not an answer.** A refused, reset or stalled connection, and a failure the client raises itself
  (an ``ApiException`` with status 0), are :attr:`CharterRefusalCode.NO_ANSWER`: never an empty answer, never
  "nothing applies".
- **A write with no answer has an unknown outcome** (operator ruling 2026-12-14). Every call runs with an explicit
  timeout and with the transport's retries off, so a write is never sent twice. A write that gets no answer is
  :attr:`CharterRefusalCode.WRITE_OUTCOME_UNKNOWN`: the caller reads back what actually happened before it repeats it.
- **A refusal from the service is the answer.** It is :attr:`CharterRefusalCode.REFUSED`, carrying the HTTP status and
  the Problem's code.

The token is never part of a message.
"""

from __future__ import annotations

import enum
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, TypeVar

from ruamel.yaml import YAML

from specify_cli.core.errors import StructuredError

__all__ = [
    "CharterEndpoint",
    "CharterRefusal",
    "CharterRefusalCode",
    "CharterSession",
    "pinned_contract_version",
]

URL_ENV = "SPEC_KITTY_CHARTER_URL"
CREDENTIAL_PATH_ENV = "SPEC_KITTY_CHARTER_TOKEN_FILE"
API_PREFIX = "/api/v1"
#: (connect, read) seconds; the generated client sets no timeout of its own.
DEFAULT_TIMEOUT: tuple[float, float] = (5.0, 30.0)
_LOCK = Path(__file__).with_name("client.lock.yaml")
_GENERATE = "python scripts/charter_service/generate_client.py --contract <bundle> --generator <jar>"

T = TypeVar("T")


class CharterRefusalCode(enum.StrEnum):
    """Why Core has no usable answer from Charter."""

    NOT_CONFIGURED = "CHARTER_NOT_CONFIGURED"
    CLIENT_MISSING = "CHARTER_CLIENT_MISSING"
    NO_ANSWER = "CHARTER_NO_ANSWER"
    CONTRACT_MISMATCH = "CHARTER_CONTRACT_MISMATCH"
    REFUSED = "CHARTER_REFUSED"
    WRITE_OUTCOME_UNKNOWN = "CHARTER_WRITE_OUTCOME_UNKNOWN"
    NOT_ESTABLISHED = "CHARTER_NOT_ESTABLISHED"


class CharterRefusal(StructuredError):
    """Core has no usable answer from Charter; ``code`` says why, ``remedy`` what to do."""

    def __init__(
        self,
        code: CharterRefusalCode,
        message: str,
        remedy: str,
        *,
        status: int | None = None,
        problem_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.error_code = code.value
        self.message = message
        self.remedy = remedy
        self.status = status
        self.problem_code = problem_code

    def __str__(self) -> str:
        return f"{self.message}\nRemedy: {self.remedy}\nError code: {self.code}."

    def to_dict(self) -> dict[str, Any]:
        """The JSON envelope: the code, the message, the remedy and, for a refusal, the service's status and code."""
        envelope: dict[str, Any] = {"error_code": self.error_code, "message": self.message, "remedy": self.remedy}
        if self.status is not None:
            envelope["status"] = self.status
        if self.problem_code is not None:
            envelope["problem_code"] = self.problem_code
        return envelope


def pinned_contract_version() -> str:
    """The contract version the generated client was made from, as ``client.lock.yaml`` records it."""
    lock = YAML(typ="safe").load(_LOCK.read_text(encoding="utf-8"))
    return str(lock["contract"]["version"])


def _major_minor(version: str) -> tuple[str, str]:
    parts = version.split("-", 1)[0].split(".")
    return (parts[0], parts[1] if len(parts) > 1 else "0")


@dataclass(frozen=True)
class CharterEndpoint:
    """Where the Charter service answers, and the bearer token for it. ``repr`` never shows the token."""

    url: str
    token: str

    def __repr__(self) -> str:
        return f"CharterEndpoint(url={self.url!r})"

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> CharterEndpoint:
        """The endpoint named by ``SPEC_KITTY_CHARTER_URL`` and ``SPEC_KITTY_CHARTER_TOKEN_FILE``."""
        env = os.environ if environ is None else environ
        url, token_file = env.get(URL_ENV, "").strip(), env.get(CREDENTIAL_PATH_ENV, "").strip()
        remedy = f"set {URL_ENV} to the service's base URL and {CREDENTIAL_PATH_ENV} to a file holding its bearer token"
        if not url or not token_file:
            raise CharterRefusal(CharterRefusalCode.NOT_CONFIGURED, "No Charter service is configured.", remedy)
        try:
            token = Path(token_file).read_text(encoding="utf-8").strip()
        except OSError as cause:
            raise CharterRefusal(CharterRefusalCode.NOT_CONFIGURED, f"The Charter token file {token_file} cannot be read ({cause.strerror}).", remedy) from None
        if not token:
            raise CharterRefusal(CharterRefusalCode.NOT_CONFIGURED, f"The Charter token file {token_file} is empty.", remedy)
        return cls(url=url.rstrip("/"), token=token)


class CharterSession:
    """One connection to a Charter service: open it with ``with``, then :meth:`handshake`, :meth:`read`, :meth:`write`.

    An operation is a callable that receives the generated ``ApiClient`` and the timeout to pass as
    ``_request_timeout``, for example ``lambda api, timeout: ServiceApi(api).get_service_info(_request_timeout=timeout)``.
    """

    def __init__(self, endpoint: CharterEndpoint, *, timeout: tuple[float, float] = DEFAULT_TIMEOUT) -> None:
        self.endpoint = endpoint
        self.timeout = timeout
        self._client: Any = None

    def __enter__(self) -> CharterSession:
        try:
            from specify_cli.charter_service import generated
        except ImportError:
            raise CharterRefusal(CharterRefusalCode.CLIENT_MISSING, "The generated Charter client is not present.", f"run {_GENERATE}") from None
        # retries=0: urllib3's default retries a failed request up to three more times and re-sends a PUT or DELETE,
        # which could apply a write twice. One attempt, one timeout.
        configuration = generated.Configuration(host=self.endpoint.url + API_PREFIX, access_token=self.endpoint.token, retries=0)
        self._client = generated.ApiClient(configuration)
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        if self._client is not None:
            # The generated ApiClient's own __exit__ releases nothing; clear its connection pool here.
            self._client.rest_client.pool_manager.clear()
            self._client = None

    def handshake(self) -> Any:
        """Reads the service's info and refuses a service on another contract ``major.minor``; returns the info."""
        from specify_cli.charter_service.generated.api.service_api import ServiceApi

        info = self.read(lambda api, timeout: ServiceApi(api).get_service_info(_request_timeout=timeout))
        pinned, served = pinned_contract_version(), str(info.contract_version)
        if _major_minor(served) != _major_minor(pinned):
            raise CharterRefusal(
                CharterRefusalCode.CONTRACT_MISMATCH,
                f"The Charter service at {self.endpoint.url} serves contract {served}; this client speaks {pinned}.",
                f"run a Charter service on contract {pinned}, or regenerate the client from the service's contract ({_GENERATE})",
            )
        return info

    def read(self, operation: Callable[[Any, tuple[float, float]], T]) -> T:
        """Runs a read; no answer or a refusal is a :class:`CharterRefusal`."""
        return self._run(operation, write=None)

    def write(self, operation: Callable[[Any, tuple[float, float]], T], *, read_back: str) -> T:
        """Runs a write once. With no answer its outcome is unknown: the refusal names *read_back*, what to read first."""
        return self._run(operation, write=read_back)

    def _run(self, operation: Callable[[Any, tuple[float, float]], T], *, write: str | None) -> T:
        if self._client is None:
            raise RuntimeError("open the session with `with CharterSession(...)` first")
        import urllib3

        from specify_cli.charter_service.generated.exceptions import ApiException

        try:
            return operation(self._client, self.timeout)
        except urllib3.exceptions.HTTPError as cause:
            raise self._no_answer(type(cause).__name__, write) from None
        except ApiException as cause:
            if not cause.status:
                # Raised by the client itself (a TLS error, a request it cannot encode): no Problem, no answer.
                raise self._no_answer(f"client error: {cause.reason}", write) from None
            raise self._refused(cause) from None

    def _no_answer(self, cause: str, write: str | None) -> CharterRefusal:
        url = self.endpoint.url
        if write is not None:
            return CharterRefusal(
                CharterRefusalCode.WRITE_OUTCOME_UNKNOWN,
                f"The Charter service at {url} gave no answer to a write ({cause}); the write may or may not have been applied.",
                f"read {write} back (its revision or ETag) to learn whether the write was applied; do not repeat it before that",
            )
        return CharterRefusal(
            CharterRefusalCode.NO_ANSWER,
            f"The Charter service at {url} gave no answer ({cause}).",
            "check that the Charter service is running and reachable at that address (its deployer starts it), then retry",
        )

    def _refused(self, cause: Any) -> CharterRefusal:
        from specify_cli.charter_service.generated.models.problem import Problem

        title, detail, code = cause.reason or "refused", "", None
        try:
            problem = Problem.from_json(cause.body)
            if problem is not None:
                title, detail, code = problem.title, problem.detail or "", problem.code
        except (ValueError, TypeError):
            pass
        message = f"The Charter service refused the request: {cause.status} {title}" + (f": {detail}" if detail else "")
        remedy = (
            f"check the token in {CREDENTIAL_PATH_ENV}: the service does not accept it"
            if cause.status == 401
            else "act on the service's refusal above; it is the authoritative answer"
        )
        return CharterRefusal(CharterRefusalCode.REFUSED, message, remedy, status=cause.status, problem_code=code)
