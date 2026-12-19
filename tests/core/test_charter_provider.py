"""How Core maps what an established Charter answers onto its three situations.

The Charter client is consumed, not owned, so it is replaced here by a small
module of the same surface. What is verified is Core's side of the boundary:
guidance is delivered complete with its provenance; an explicit refusal or an
authoritative "not in force" is a refusal; a contract mismatch, a transport
failure or a missing client is unavailability with its code; and a definition
Charter supplies is written so Core's executor reads it as it reads any other.
"""

from __future__ import annotations

import enum
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pydantic
import pytest
import urllib3

from runtime.next.mission_definition import load_mission_definition
from specify_cli.core import charter_provider as cp
from specify_cli.core import governance_provider as gp

pytestmark = pytest.mark.unit


class _State(enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


@dataclass
class _Item:
    artifact_id: str
    kind: str = "directive"
    pack_id: str = "foundation"
    state: _State = _State.ACTIVE
    enforcement: str | None = "required"
    applies_through: str = "action"


@dataclass
class _Ref:
    kind: str
    artifact_id: str


@dataclass
class _Context:
    artifacts: list[_Item]
    activation_id: str = "proj"
    revision: str = "sha256:rev"
    governance_fingerprint: str = "fp1"
    inapplicable: list[Any] = field(default_factory=list)
    not_in_force: list[_Ref] = field(default_factory=list)

    @property
    def skipped(self) -> Any:
        return types.SimpleNamespace(mission_type_not_in_force=self.not_in_force)


class _ApiException(Exception):
    def __init__(self, status: int, body: str = "") -> None:
        super().__init__(status)
        self.status = status
        self.body = body
        self.reason = "error"


@dataclass
class _Service:
    """What the fake service answers; each field is one read."""

    contract: str = "0.2.0-rc.5"
    context: _Context | Exception = field(default_factory=lambda: _Context([_Item("DIRECTIVE_010"), _Item("tdd", kind="tactic", enforcement=None)]))
    mission_type_state: _State = _State.ACTIVE


class _EffectiveMissionTypesApi:
    """The mission-type reads: a definition of three steps (one on demand) and one skeleton."""

    def __init__(self, client: object) -> None:
        pass

    def get_effective_mission_type(self, activation: str, mission_type: str, _request_timeout: object) -> Any:
        artifact = lambda key, path, blocking, template=None: types.SimpleNamespace(  # noqa: E731
            artifact_key=key, path_pattern=path, blocking=blocking, artifact_class="output", template_path=template
        )
        steps = [types.SimpleNamespace(id="specify"), types.SimpleNamespace(id="plan"), types.SimpleNamespace(id="retro")]
        definition = types.SimpleNamespace(
            id=mission_type, schema_version="1.0", title="Checks", description="d", content=None,
            requires_substantive_spec=True, path_conventions=None, expected_output_artifacts=[artifact("output.report", "report.md", False)],
            steps=steps, skeletons=[types.SimpleNamespace(path="templates/spec-template.md")],
        )  # fmt: skip
        self._artifact = artifact
        return types.SimpleNamespace(mission_type=definition, pack_id="foundation")

    def get_effective_mission_step(self, activation: str, mission_type: str, step_id: str, _request_timeout: object) -> Any:
        artifact = lambda key, path, template=None: types.SimpleNamespace(  # noqa: E731
            artifact_key=key, path_pattern=path, blocking=True, artifact_class="output", template_path=template
        )
        outputs = {"specify": [artifact("input.spec.main", "spec.md", "templates/spec-template.md")], "plan": [artifact("output.plan.main", "plan.md")]}
        return types.SimpleNamespace(
            id=step_id, title=step_id.title(), description=None, role=None, on_demand=step_id == "retro",
            prompt=f"PROMPT-{step_id}", guidelines="GUIDE" if step_id == "specify" else None,
            expected_input_artifacts=[], expected_output_artifacts=outputs.get(step_id, []), substeps=[],
        )  # fmt: skip

    def get_effective_mission_skeleton(self, activation: str, mission_type: str, name: str, _request_timeout: object) -> Any:
        assert name == "spec-template.md"
        return types.SimpleNamespace(path="templates/spec-template.md", encoding="text", content="# Spec\n")


def _client_module(service: _Service, version: str = "0.2.0rc5") -> types.ModuleType:
    module = types.ModuleType("openkitty_charter_client")
    module.__version__ = version  # type: ignore[attr-defined]
    module.exceptions = types.SimpleNamespace(ApiException=_ApiException)  # type: ignore[attr-defined]

    def answer(value: Any) -> Any:
        if isinstance(value, Exception):
            raise value
        return value

    class Configuration:
        def __init__(self, host: str, access_token: str | None, retries: object) -> None:
            assert retries is False, "transport retries stay off"
            self.host = host

    class ApiClient:
        def __init__(self, configuration: Configuration) -> None:
            self.configuration = configuration

    class ServiceApi:
        def __init__(self, client: ApiClient) -> None:
            pass

        def get_service_info(self, _request_timeout: object) -> Any:
            assert _request_timeout == cp.REQUEST_TIMEOUT
            return types.SimpleNamespace(contract_version=service.contract)

    class ActivationApi:
        def __init__(self, client: ApiClient) -> None:
            pass

        def get_effective_action_context(self, activation: str, mission_type: str, action: str, _request_timeout: object) -> Any:
            return answer(service.context)

        def get_effective_consultation_context(self, activation: str, _request_timeout: object) -> Any:
            return answer(service.context)

        def list_effective_artifacts(self, activation: str, *, kind: str, state: str, page_size: int, _request_timeout: object) -> Any:
            assert (kind, state) == ("mission_type", "active")
            active = [types.SimpleNamespace(artifact_id="checks")] if service.mission_type_state is _State.ACTIVE else []
            return types.SimpleNamespace(items=active)

    for cls in (Configuration, ApiClient, ServiceApi, ActivationApi):
        setattr(module, cls.__name__, cls)
    module.EffectiveMissionTypesApi = _EffectiveMissionTypesApi  # type: ignore[attr-defined]
    module.ActivatableKind = str  # type: ignore[attr-defined]
    module.EffectiveArtifactState = str  # type: ignore[attr-defined]
    return module


@pytest.fixture
def established(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> gp.Established:
    monkeypatch.setenv(cp.URL_ENV, "http://127.0.0.1:18080")
    return gp.Established(pointer=gp.Pointer(activation_id="proj", revision="r1", on_unavailable="report"))


def _install(monkeypatch: pytest.MonkeyPatch, service: _Service, version: str = "0.2.0rc5") -> None:
    monkeypatch.setitem(sys.modules, "openkitty_charter_client", _client_module(service, version))


def test_guidance_is_delivered_complete_with_its_provenance(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service())

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert isinstance(guidance, gp.Answered)
    assert (guidance.revision, guidance.governance_fingerprint) == ("sha256:rev", "fp1")
    assert guidance.text.splitlines() == [
        "2 item(s) in force for software-dev/implement:",
        "- directive DIRECTIVE_010 [required] (foundation, through action)",
        "- tactic tdd (foundation, through action)",
    ]


def test_nothing_in_force_is_an_authoritative_nothing_applies(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(context=_Context([_Item("x", state=_State.INACTIVE)])))

    assert isinstance(cp.consult(established, mission_type="software-dev", action="implement"), gp.NothingApplies)


def test_a_mission_type_not_in_force_is_a_refusal_not_unavailability(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(context=_Context([], not_in_force=[_Ref("mission_type", "qa")])))

    guidance = cp.consult(established, mission_type="qa", action="implement")

    assert isinstance(guidance, gp.ProviderRefused)
    assert guidance.code == cp.MISSION_TYPE_NOT_IN_FORCE


def test_an_error_answer_keeps_the_providers_code(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(context=_ApiException(404, '{"title": "Not found", "detail": "no such activation", "code": "activation_not_found"}')))

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert guidance == gp.ProviderRefused("proj", "CHARTER_ACTIVATION_NOT_FOUND", "no such activation")


def _malformed_answer() -> pydantic.ValidationError:
    try:
        pydantic.TypeAdapter(int).validate_python("not a number")
    except pydantic.ValidationError as exc:
        return exc
    raise AssertionError("expected a validation error")


@pytest.mark.parametrize("status", [401, 403, 409, 422])
def test_every_other_error_answer_from_a_reachable_provider_is_a_refusal(established: gp.Established, monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    _install(monkeypatch, _Service(context=_ApiException(status, "{}")))

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert guidance == gp.ProviderRefused("proj", "CHARTER_REFUSED", "error")


@pytest.mark.parametrize(
    "failure",
    [_ApiException(503, "{}"), _ApiException(429, "{}"), _ApiException(408, "{}"), urllib3.exceptions.ProtocolError("Connection aborted.")],
    ids=["server-error", "rate-limited", "request-timeout", "transport"],
)
def test_no_answer_is_unavailability(established: gp.Established, monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    _install(monkeypatch, _Service(context=failure))

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.NO_ANSWER
    assert guidance.on_unavailable == "report"


def test_an_answer_outside_the_contract_is_a_contract_mismatch(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(context=_malformed_answer()))

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.CONTRACT_MISMATCH


def test_a_defect_in_the_caller_is_neither_an_answer_nor_unavailability(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(context=TypeError("unexpected keyword argument")))

    with pytest.raises(TypeError, match="unexpected keyword argument"):
        cp.consult(established, mission_type="software-dev", action="implement")


def test_a_service_on_another_contract_is_not_read(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service(contract="0.3.0", context=AssertionError("read after a failed handshake")))

    guidance = cp.consult(established, mission_type="software-dev", action="implement")

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.CONTRACT_MISMATCH


def test_no_endpoint_is_unavailability_not_absence(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _Service())
    monkeypatch.delenv(cp.URL_ENV)

    guidance = cp.consult(established, mission_type=None, action=None)

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.NOT_CONFIGURED


def test_without_the_client_the_provider_is_unavailable(established: gp.Established, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "openkitty_charter_client", None)

    guidance = cp.consult(established, mission_type=None, action=None)

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.CLIENT_MISSING


def test_a_supplied_definition_reads_as_the_executor_reads_any(established: gp.Established, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _install(monkeypatch, _Service())

    recorded = cp.obtain_definition(established, "checks", tmp_path / "def")

    assert isinstance(recorded, cp.RecordedDefinition)
    assert (recorded.activation, recorded.revision, recorded.governance_fingerprint, recorded.pack_id) == ("proj", "sha256:rev", "fp1", "foundation")
    definition = load_mission_definition(recorded.directory)
    assert [step.id for step in definition.steps] == ["specify", "plan"]
    assert [step.id for step in definition.on_demand_steps] == ["retro"]
    assert definition.step("specify").prompt == "PROMPT-specify"
    assert definition.step("specify").guidelines == "GUIDE"
    assert definition.blocking_outputs("plan") == {"plan.md"}
    assert definition.spec_template().read_text(encoding="utf-8") == "# Spec\n"


def test_a_definition_not_in_force_is_refused(established: gp.Established, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _install(monkeypatch, _Service(mission_type_state=_State.INACTIVE))

    result = cp.obtain_definition(established, "checks", tmp_path / "def")

    assert isinstance(result, gp.ProviderRefused)
    assert result.code == cp.MISSION_TYPE_NOT_IN_FORCE
    assert not (tmp_path / "def").exists()
