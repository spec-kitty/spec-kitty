"""Which governance provider a project has, and what it answers.

A project is governed through a provider when it carries the tracked pointer
``.kittify/charter/charter-service.json``, naming the Charter activation it uses
(the file First Contact writes). That file is the one discriminator between the
three situations Core keeps apart:

* **No provider established** -- no pointer. An ordinary operating condition:
  Core runs with what the project itself supplies.
* **Established, answering** -- the provider answers the question asked, with
  guidance, with an authoritative determination that nothing applies, or with
  an explicit refusal.
* **Established, unavailable** -- the pointer is present but no answer could be
  obtained. This is never read as "nothing applies".

The pointer also carries the project's one statement about unavailability,
``on_unavailable: refuse | report`` (default ``refuse``). It decides whether an
operation that *consults for guidance* continues with a stated gap. It never
makes a required input optional, and it never overrides a provider's explicit
refusal.

Core holds no copy of the activation and no fallback resolver: when a provider is
established, nothing local is consulted in its place.
"""

from __future__ import annotations

import atexit
import enum
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from kernel.tree_removal import remove_tool_owned_tree
from specify_cli.core.errors import StructuredError

if TYPE_CHECKING:
    from specify_cli.core.charter_provider import RecordedDefinition

#: The tracked pointer a governed project carries (the path First Contact uses).
POINTER_PATH = Path(".kittify") / "charter" / "charter-service.json"

OnUnavailable = Literal["refuse", "report"]
_ON_UNAVAILABLE_VALUES: tuple[OnUnavailable, ...] = ("refuse", "report")


class UnavailableCode(enum.StrEnum):
    """Why an established provider gave no answer."""

    POINTER_UNREADABLE = "CHARTER_POINTER_UNREADABLE"
    CLIENT_MISSING = "CHARTER_CLIENT_MISSING"
    NOT_CONFIGURED = "CHARTER_NOT_CONFIGURED"
    NO_ANSWER = "CHARTER_NO_ANSWER"
    CONTRACT_MISMATCH = "CHARTER_CONTRACT_MISMATCH"


@dataclass(frozen=True)
class Pointer:
    """What the tracked pointer says: the activation used, and the statement about unavailability."""

    activation_id: str
    revision: str
    on_unavailable: OnUnavailable = "refuse"


@dataclass(frozen=True)
class NotEstablished:
    """No governance provider is established for this project."""


@dataclass(frozen=True)
class Established:
    """A provider is established. ``fault`` is set when the pointer itself cannot be read."""

    pointer: Pointer | None
    fault: str | None = None

    @property
    def activation(self) -> str:
        return self.pointer.activation_id if self.pointer is not None else "(unreadable pointer)"

    @property
    def on_unavailable(self) -> OnUnavailable:
        # A pointer that cannot be read states nothing, so the default holds.
        return self.pointer.on_unavailable if self.pointer is not None else "refuse"


ProviderState = NotEstablished | Established


@dataclass(frozen=True)
class Answered:
    """The provider's guidance for the question asked."""

    activation: str
    revision: str
    governance_fingerprint: str
    text: str


@dataclass(frozen=True)
class NothingApplies:
    """The provider determined, authoritatively, that no guidance applies to the question."""

    activation: str
    revision: str
    governance_fingerprint: str


@dataclass(frozen=True)
class ProviderRefused:
    """The provider answered with an explicit refusal."""

    activation: str
    code: str
    detail: str


@dataclass(frozen=True)
class Unavailable:
    """The provider is established and could not be asked, or did not answer."""

    activation: str
    code: UnavailableCode
    detail: str
    on_unavailable: OnUnavailable


Guidance = NotEstablished | Answered | NothingApplies | ProviderRefused | Unavailable


class GovernanceRefusal(StructuredError):
    """An operation that needs the provider cannot proceed; nothing has been changed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = code


def provider_state(project_root: Path) -> ProviderState:
    """The governance provider situation of ``project_root``, by its tracked pointer."""
    path = project_root / POINTER_PATH
    if not path.exists():
        return NotEstablished()
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return Established(pointer=None, fault=f"{POINTER_PATH.as_posix()} cannot be read: {exc}")
    if not isinstance(record, dict):
        return Established(pointer=None, fault=f"{POINTER_PATH.as_posix()} is not a JSON object")
    activation_id, revision = record.get("activation_id"), record.get("revision")
    on_unavailable = record.get("on_unavailable", "refuse")
    if not isinstance(activation_id, str) or not activation_id or not isinstance(revision, str):
        return Established(pointer=None, fault=f"{POINTER_PATH.as_posix()} names no activation_id and revision")
    if on_unavailable not in _ON_UNAVAILABLE_VALUES:
        return Established(pointer=None, fault=f"{POINTER_PATH.as_posix()}: on_unavailable must be 'refuse' or 'report', not {on_unavailable!r}")
    return Established(pointer=Pointer(activation_id=activation_id, revision=revision, on_unavailable=on_unavailable))


def consult(project_root: Path, *, mission_type: str | None, action: str | None) -> Guidance:
    """Ask the established provider what applies to ``action`` of ``mission_type``.

    Never raises for an unavailable provider: unavailability is a result, reported
    with its code, so no caller can mistake it for "nothing applies".
    """
    state = provider_state(project_root)
    if isinstance(state, NotEstablished):
        return state
    if state.pointer is None:
        return Unavailable(state.activation, UnavailableCode.POINTER_UNREADABLE, state.fault or "", state.on_unavailable)
    return _ask(state, mission_type=mission_type, action=action)


def _ask(state: Established, *, mission_type: str | None, action: str | None) -> Guidance:
    """The consultation itself, through the Charter client."""
    from specify_cli.core import charter_provider

    guidance: Guidance = charter_provider.consult(state, mission_type=mission_type, action=action)
    return guidance


def preflight(project_root: Path, *, mission_type: str | None, action: str | None, operation: str) -> Guidance:
    """Consult before an operation hands work to a performer; refuse before any state changes.

    Refuses when the provider explicitly refuses, and when it is unavailable and the
    project's statement is ``refuse``. Otherwise returns the guidance for the caller
    to deliver, including a stated gap under ``report``.
    """
    guidance = consult(project_root, mission_type=mission_type, action=action)
    if isinstance(guidance, ProviderRefused):
        raise GovernanceRefusal(
            guidance.code,
            f"{operation} refused: the governance provider (Charter activation {guidance.activation}) refused: {guidance.detail}. Nothing was changed.",
        )
    if isinstance(guidance, Unavailable) and guidance.on_unavailable == "refuse":
        raise GovernanceRefusal(guidance.code.value, _unavailable_refusal(guidance, operation))
    return guidance


def provided_definition(project_root: Path, mission_type: str, *, operation: str) -> RecordedDefinition | None:
    """The Mission Type definition a governed project's provider supplies, written into a scratch directory.

    ``None`` when no provider is established: the project supplies its own. For a
    governed project the definition is a required input, so the project's
    ``on_unavailable`` statement does not apply: without it the Mission cannot be
    created, and nothing local stands in for it.
    """
    from specify_cli.core import charter_provider

    state = provider_state(project_root)
    if isinstance(state, NotEstablished):
        return None
    if state.pointer is None:
        code, detail = UnavailableCode.POINTER_UNREADABLE.value, state.fault or ""
    else:
        workdir = Path(tempfile.mkdtemp(prefix="spec-kitty-definition-"))
        atexit.register(remove_tool_owned_tree, workdir, tool_root=workdir, reason="scratch copy of a provider-supplied Mission Type definition", best_effort=True)
        result = charter_provider.obtain_definition(state, mission_type, workdir)
        if isinstance(result, charter_provider.RecordedDefinition):
            return result
        code = result.code.value if isinstance(result, Unavailable) else result.code
        detail = result.detail
    raise GovernanceRefusal(
        code,
        f"{operation} refused: this project is governed through Charter activation {state.activation}, "
        f"which must supply the {mission_type} Mission Type definition, and it did not ({code}: {detail}). "
        "A local definition is not used in its place. Nothing was changed.",
    )


def _situation(guidance: Unavailable) -> str:
    """Why the governance is missing, in words that keep incompatibility apart from unreachability."""
    if guidance.code is UnavailableCode.CONTRACT_MISMATCH:
        return "it answers on a contract this Core cannot read"
    return "it could not be asked"


def _unavailable_refusal(guidance: Unavailable, operation: str) -> str:
    return (
        f"{operation} refused: this project is governed through Charter activation {guidance.activation}, "
        f"and {_situation(guidance)} ({guidance.code.value}: {guidance.detail}). Nothing was changed. "
        f'To continue with the gap stated instead, set "on_unavailable": "report" in {POINTER_PATH.as_posix()}.'
    )


def gap_notice(guidance: Guidance, operation: str) -> str | None:
    """The operator's statement that ``operation`` goes on without the governance it is subject to.

    Under ``report`` an operation that hands work to a performer continues when the
    provider is unavailable; the performer's prompt states the gap, and this line
    states it to whoever ran the command, so governed work never turns ungoverned
    unannounced. ``None`` when nothing is missing.
    """
    if not isinstance(guidance, Unavailable):
        return None
    return (
        f"Warning: {guidance.code.value}: {operation} continues WITHOUT the governance of Charter activation "
        f"{guidance.activation}: {_situation(guidance)} ({guidance.detail}). The performer's prompt states the gap. "
        f'To refuse instead, set "on_unavailable": "refuse" in {POINTER_PATH.as_posix()}.'
    )


def render(guidance: Guidance) -> str | None:
    """The guidance section a performer receives, or ``None`` when no provider is established."""
    if isinstance(guidance, NotEstablished):
        return None
    if isinstance(guidance, Answered):
        provenance = f"revision {guidance.revision}, governance {guidance.governance_fingerprint}"
        return f"Governance from Charter activation {guidance.activation} ({provenance}):\n\n{guidance.text}"
    if isinstance(guidance, NothingApplies):
        return (
            f"Governance: Charter activation {guidance.activation} (revision {guidance.revision}, "
            f"governance {guidance.governance_fingerprint}) determined that no governance applies to this step."
        )
    if isinstance(guidance, ProviderRefused):
        return f"Governance: REFUSED by Charter activation {guidance.activation} ({guidance.code}: {guidance.detail})."
    return (
        f"Governance: UNAVAILABLE. This project is governed through Charter activation {guidance.activation}, "
        f"and {_situation(guidance)} ({guidance.code.value}: {guidance.detail}). "
        "Obligations may apply to this step that this prompt does not show."
    )
