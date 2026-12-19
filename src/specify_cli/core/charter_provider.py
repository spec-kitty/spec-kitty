"""Asking an established Charter: the one place Core talks to the governance provider.

Core consumes the client Charter generates and publishes for its contract
(``openkitty-charter-client``); it generates nothing itself. The client is
imported lazily, so a Core without it reports the provider as unavailable
(``CHARTER_CLIENT_MISSING``) and is otherwise unchanged.

Every read here is bounded: an explicit timeout per request and no transport
retries, so an unreachable provider becomes a named unavailability quickly
instead of a hang. Before the first read of a session, the service's contract is
checked against the one the client was generated from (``major.minor``); a
mismatch is unavailability with its own code, never an attempt to read anyway.

The provider's answers are mapped to Core's three situations without
interpretation: guidance it gives is delivered complete, with its provenance; an
explicit refusal or an authoritative "not in force" is a refusal; only the
absence of an answer is unavailability.

Core writes nothing to Charter here: establishment is Charter's (or a preset's),
not Core's.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from specify_cli.core.governance_provider import (
    Answered,
    Established,
    Guidance,
    NothingApplies,
    ProviderRefused,
    Unavailable,
    UnavailableCode,
)

URL_ENV = "SPEC_KITTY_CHARTER_URL"
CREDENTIAL_PATH_ENV = "SPEC_KITTY_CHARTER_TOKEN_FILE"
#: (connect, read) seconds for every request.
REQUEST_TIMEOUT = (3.05, 30.0)

MISSION_TYPE_NOT_IN_FORCE = "CHARTER_MISSION_TYPE_NOT_IN_FORCE"
MISSION_TYPE_KIND = "mission_type"


# 408 and 429 say the provider cannot answer now; they are not its answer.
_NOT_ANSWERING_NOW = frozenset({408, 429})


class _NoAnswer(Exception):
    """No usable answer was obtained; carries the unavailability code."""

    def __init__(self, code: UnavailableCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class _Refused(Exception):
    """The provider answered with an explicit refusal."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class RecordedDefinition:
    """A mission-type definition Charter supplied, written in the packs-contract layout."""

    directory: Path
    activation: str
    revision: str
    governance_fingerprint: str
    pack_id: str


def consult(state: Established, *, mission_type: str | None, action: str | None) -> Guidance:
    """What applies to ``action`` of ``mission_type`` under the project's activation."""
    assert state.pointer is not None
    activation = state.pointer.activation_id
    try:
        session = _Session.open()
        if mission_type and action:
            return _action_guidance(session, activation, mission_type, action)
        return _project_guidance(session, activation)
    except _Refused as refusal:
        return ProviderRefused(activation, refusal.code, refusal.detail)
    except _NoAnswer as missing:
        return Unavailable(activation, missing.code, missing.detail, state.on_unavailable)


def obtain_definition(state: Established, mission_type: str, destination: Path) -> RecordedDefinition | ProviderRefused | Unavailable:
    """Write the definition of ``mission_type`` the activation puts in force into ``destination``.

    The files land in the packs-contract layout Core's executor reads, so the
    Mission records this definition exactly as it records one a project supplies.
    """
    assert state.pointer is not None
    activation = state.pointer.activation_id
    try:
        session = _Session.open()
        return _write_definition(session, activation, mission_type, destination)
    except _Refused as refusal:
        return ProviderRefused(activation, refusal.code, refusal.detail)
    except _NoAnswer as missing:
        return Unavailable(activation, missing.code, missing.detail, state.on_unavailable)


class _Session:
    """A client bound to the configured endpoint, after the contract handshake."""

    def __init__(self, api_client: Any, module: Any) -> None:
        self.api_client = api_client
        self.module = module

    @classmethod
    def open(cls) -> _Session:
        try:
            import openkitty_charter_client as module
        except ImportError as exc:
            raise _NoAnswer(UnavailableCode.CLIENT_MISSING, "the Charter client (openkitty-charter-client) is not installed") from exc
        url = os.environ.get(URL_ENV, "").strip()
        if not url:
            raise _NoAnswer(UnavailableCode.NOT_CONFIGURED, f"no Charter endpoint is configured ({URL_ENV} is not set)")
        configuration = module.Configuration(host=url.rstrip("/") + "/api/v1", access_token=_token(), retries=False)
        session = cls(module.ApiClient(configuration), module)
        session.handshake()
        return session

    def handshake(self) -> None:
        info = self.call(self.module.ServiceApi(self.api_client).get_service_info)
        expected = _major_minor(self.module.__version__)
        served = _major_minor(info.contract_version)
        if served != expected:
            raise _NoAnswer(
                UnavailableCode.CONTRACT_MISMATCH,
                f"the service answers contract {info.contract_version}; this Core's client speaks {'.'.join(expected)}.x",
            )

    def call(self, operation: Any, *args: Any, **kwargs: Any) -> Any:
        """One bounded read: a refusal or unavailability is raised as its own kind, with its code.

        A 4xx is the reachable provider's answer and is a refusal, except the two
        statuses that say it cannot answer now (408, 429). A response the contract
        does not type is a contract mismatch. Any other exception is a defect in
        this caller, which is neither an answer nor unavailability, so it propagates.
        """
        import pydantic
        import urllib3

        exceptions = self.module.exceptions
        try:
            return operation(*args, _request_timeout=REQUEST_TIMEOUT, **kwargs)
        except exceptions.ApiException as exc:
            status = getattr(exc, "status", None) or 0
            code, detail = _problem(exc)
            if 400 <= status < 500 and status not in _NOT_ANSWERING_NOW:
                raise _Refused(f"CHARTER_{(code or 'REFUSED').upper()}", detail) from exc
            raise _NoAnswer(UnavailableCode.NO_ANSWER, f"HTTP {status}: {detail}") from exc
        except urllib3.exceptions.HTTPError as exc:  # connection refused, timeout, protocol error
            raise _NoAnswer(UnavailableCode.NO_ANSWER, f"{type(exc).__name__}: {exc}") from exc
        except pydantic.ValidationError as exc:
            raise _NoAnswer(UnavailableCode.CONTRACT_MISMATCH, f"the service answered outside its contract: {exc}") from exc


def _token() -> str | None:
    path = os.environ.get(CREDENTIAL_PATH_ENV, "").strip()
    if not path:
        return None
    try:
        return Path(path).read_text(encoding="utf-8").strip() or None
    except OSError as exc:
        raise _NoAnswer(UnavailableCode.NOT_CONFIGURED, f"{CREDENTIAL_PATH_ENV} names {path}, which cannot be read: {exc}") from exc


def _major_minor(version: str) -> tuple[str, str]:
    parts = version.replace("-", ".").split(".")
    minor = "".join(ch for ch in (parts[1] if len(parts) > 1 else "0") if ch.isdigit()) or "0"
    return parts[0], minor


def _problem(exc: Any) -> tuple[str | None, str]:
    """The Problem's stable code and its detail, from an error answer."""
    import json

    body = getattr(exc, "body", None)
    try:
        problem = json.loads(body) if isinstance(body, str | bytes) and body else {}
    except ValueError:
        problem = {}
    if not isinstance(problem, dict):
        problem = {}
    detail = str(problem.get("detail") or problem.get("title") or getattr(exc, "reason", "") or "refused")
    code = problem.get("code")
    return (str(code) if code else None), detail


def _action_guidance(session: _Session, activation: str, mission_type: str, action: str) -> Guidance:
    api = session.module.ActivationApi(session.api_client)
    context = session.call(api.get_effective_action_context, activation, mission_type, action)
    if any(ref.kind == MISSION_TYPE_KIND and ref.artifact_id == mission_type for ref in context.skipped.mission_type_not_in_force):
        raise _Refused(MISSION_TYPE_NOT_IN_FORCE, f"mission type {mission_type!r} is not in force under activation {activation}")
    return _guidance(context, heading=f"{mission_type}/{action}")


def _project_guidance(session: _Session, activation: str) -> Guidance:
    api = session.module.ActivationApi(session.api_client)
    context = session.call(api.get_effective_consultation_context, activation)
    return _guidance(context, heading="this project")


def _guidance(context: Any, *, heading: str) -> Guidance:
    in_force = [item for item in context.artifacts if str(getattr(item.state, "value", item.state)) == "active"]
    if not in_force:
        return NothingApplies(context.activation_id, context.revision, context.governance_fingerprint)
    return Answered(
        context.activation_id, context.revision, context.governance_fingerprint, render_complete(in_force, heading=heading, inapplicable=len(context.inapplicable))
    )


def render_complete(items: Iterable[Any], *, heading: str, inapplicable: int = 0) -> str:
    """Every item in force, one line each, and how many there are: nothing is cut silently."""
    listed = list(items)
    lines = [f"{len(listed)} item(s) in force for {heading}:"]
    for item in listed:
        kind = str(getattr(item.kind, "value", item.kind))
        force = f" [{item.enforcement}]" if getattr(item, "enforcement", None) else ""
        through = f", through {item.applies_through}" if getattr(item, "applies_through", None) else ""
        lines.append(f"- {kind} {item.artifact_id}{force} ({item.pack_id}{through})")
    if inapplicable:
        lines.append(f"{inapplicable} further item(s) are marked inapplicable in this environment; they are not listed.")
    return "\n".join(lines)


def _write_definition(session: _Session, activation: str, mission_type: str, destination: Path) -> RecordedDefinition:
    api = session.module.ActivationApi(session.api_client)
    # The list read, not the single-artifact read: for a mission type the service answers
    # .../artifacts/mission_type/{id} with the mission-type envelope, which the client
    # cannot read as an effective artifact.
    in_force = session.call(
        api.list_effective_artifacts,
        activation,
        kind=session.module.ActivatableKind(MISSION_TYPE_KIND),
        state=session.module.EffectiveArtifactState("active"),
        page_size=200,
    )
    if mission_type not in {item.artifact_id for item in in_force.items}:
        raise _Refused(MISSION_TYPE_NOT_IN_FORCE, f"mission type {mission_type!r} is not in force under activation {activation}")
    types = session.module.EffectiveMissionTypesApi(session.api_client)
    envelope = session.call(types.get_effective_mission_type, activation, mission_type)
    definition = envelope.mission_type
    steps = [session.call(types.get_effective_mission_step, activation, mission_type, summary.id) for summary in definition.steps]
    skeletons = [session.call(types.get_effective_mission_skeleton, activation, mission_type, _skeleton_name(s.path)) for s in definition.skeletons]
    context = session.call(api.get_effective_consultation_context, activation)

    destination.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "schema_version": definition.schema_version,
        "id": definition.id,
        "title": definition.title,
        "description": definition.description,
        "requires_substantive_spec": definition.requires_substantive_spec,
        "expected_output_artifacts": [_artifact(a) for a in definition.expected_output_artifacts],
        "steps": [_step(step, destination) for step in steps if not step.on_demand],
        "on_demand_steps": [_step(step, destination) for step in steps if step.on_demand],
    }
    if definition.content:
        record["content"] = definition.content
    if definition.path_conventions is not None:
        record["path_conventions"] = {k: v for k, v in definition.path_conventions.to_dict().items() if v is not None}
    for skeleton in skeletons:
        target = destination / skeleton.path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = skeleton.content.encode("utf-8") if skeleton.encoding == "text" else base64.b64decode(skeleton.content)
        target.write_bytes(data)
    (destination / f"{definition.id}.mission-type.yaml").write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return RecordedDefinition(destination, activation, context.revision, context.governance_fingerprint, envelope.pack_id)


def _skeleton_name(path: str) -> str:
    """A skeleton's one-segment name: its path under templates/, '~' as '~0', then '/' as '~1'."""
    relative = path.removeprefix("templates/")
    return relative.replace("~", "~0").replace("/", "~1")


def _artifact(artifact: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {"artifact_key": artifact.artifact_key, "path_pattern": artifact.path_pattern, "blocking": artifact.blocking}
    if getattr(artifact, "artifact_class", None):
        entry["artifact_class"] = artifact.artifact_class
    if getattr(artifact, "template_path", None):
        entry["template_path"] = artifact.template_path
    return entry


def _step(step: Any, destination: Path) -> dict[str, Any]:
    entry: dict[str, Any] = {"id": step.id, "title": step.title}
    if step.description:
        entry["description"] = step.description
    if step.role:
        entry["role"] = step.role
    prompt = destination / "steps" / f"{step.id}.prompt.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text(step.prompt or "", encoding="utf-8")
    entry["prompt_path"] = f"steps/{step.id}.prompt.md"
    if step.guidelines is not None:
        (destination / "steps" / f"{step.id}.guidelines.md").write_text(step.guidelines, encoding="utf-8")
        entry["guidelines_path"] = f"steps/{step.id}.guidelines.md"
    if step.expected_input_artifacts:
        entry["expected_input_artifacts"] = [_artifact(a) for a in step.expected_input_artifacts]
    if step.expected_output_artifacts:
        entry["expected_output_artifacts"] = [_artifact(a) for a in step.expected_output_artifacts]
    if step.substeps:
        entry["substeps"] = [s.to_dict() for s in step.substeps]
    return entry
