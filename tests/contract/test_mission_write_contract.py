"""Acceptance and refusal-parity tests of the ``mission-write`` contract (#6675, ADR 2026-10-27-1).

The module is resolved with the contract resolver (the one resolution authority) and checked
against the operator's protocol rulings: seven operations, the bearer scheme on every one, the
protocol header on every one but the handshake, closed success bodies and a ``WriteRefusal`` for
every refusal. Refusal-code parity is checked three ways: the contract, the client shapes
(``specify_cli.status.write_service_protocol``) and the inventory
``tests/contract/fixtures/mission_write_refusal_parity.yaml`` agree, and every code that claims
a CLI origin is found verbatim in the CLI file the inventory cites. The client shapes' serialized
requests and the module's examples validate against the resolved schemas. The transport paths the
launcher's client sends are pinned to the contract's ``servers`` url plus a path it declares
(#6910), with a positive control that a bare or doubled path is reported.

The module and the contract tools are the pinned ``contract-bundles`` and ``contract-tools`` extras of
spec-kitty-events (``make sync-services``, #6915); the bundle keeps each example on its schema's
``examples`` list, so an example is picked from that list by title and content, never by file name.
"""

from __future__ import annotations

import ast
import json
import subprocess
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

from runtime.next.event_bridge import WorkPackageTransition
from specify_cli.coordination.status_service import EventLogWriteContract
from specify_cli.status import write_service_protocol as wsp
from tests.contract import _mission_status_payloads as helper
from tests.contract._loader import load_tool
from tests.pinned_service_assets import expected_extra_root, require_pinned_extra

pytestmark = [pytest.mark.contract, pytest.mark.fast]

REPO_ROOT = Path(__file__).resolve().parents[2]
WRITE_MODULE = "mission-write"
#: The pinned contract tools and bundled ``mission-write`` module (``make sync-services``); see the autouse fixture below.
TOOLS_DIR = expected_extra_root("contract_tools") / "contracts" / "tools"
MODULE_DIR = expected_extra_root("contracts") / "bundle" / WRITE_MODULE
#: The ``code`` of each ``WriteRefusal`` example the contract carries; the list must equal the bundle's, so an empty one fails.
REFUSAL_EXAMPLE_CODES = (
    "COORDINATION_REF_MOVED",
    "DEPENDENCIES_NOT_SATISFIED",
    "PROTECTED_BRANCH_REFUSED",
    "SERVICE_BUSY",
    "TRANSITION_REJECTED",
    "WRITE_TOKEN_INVALID",
)
PARITY_FILE = Path(__file__).resolve().parent / "fixtures" / "mission_write_refusal_parity.yaml"
CLIENT_SOURCE = REPO_ROOT / "src" / "specify_cli" / "services" / "client.py"

OPERATIONS = {
    ("/handshake", "get"): "handshake",
    ("/health", "get"): "getHealth",
    ("/missions/{missionId}/work-package-transitions", "post"): "recordWorkPackageTransition",
    ("/missions/{missionId}/work-package-transitions/batch", "post"): "recordWorkPackageTransitionBatch",
    ("/missions/{missionId}/inner-state-annotations", "post"): "recordInnerStateAnnotation",
    ("/missions/{missionId}/status-log-repairs", "post"): "repairStatusLog",
    ("/shutdown", "post"): "shutdown",
}
PROBLEM_MEDIA_TYPE = "application/problem+json"
JSON_MEDIA_TYPE = "application/json"


@pytest.fixture(scope="module", autouse=True)
def _pinned_contracts() -> None:
    """Fail closed (never skip) before any test reads the pinned contract bundle or tools: ``make sync-services`` fetches them."""
    require_pinned_extra("contracts")
    require_pinned_extra("contract_tools")


@pytest.fixture(scope="module")
def tree() -> Iterator[dict[str, Any]]:
    with pytest.MonkeyPatch.context() as mp:
        resolver = load_tool(mp, TOOLS_DIR / "contract_resolver.py", "contract_resolver_mission_write", syspath=TOOLS_DIR)
        yield resolver.resolve(MODULE_DIR).tree


@pytest.fixture(scope="module")
def parity() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(PARITY_FILE.read_text(encoding="utf-8"))
    return loaded


def _operations(tree: Mapping[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    for path, item in tree["paths"].items():
        for method, operation in item.items():
            if method in {"get", "post", "put", "patch", "delete"}:
                yield path, method, operation


def _refusal_schema(tree: Mapping[str, Any]) -> dict[str, Any]:
    response = tree["paths"]["/missions/{missionId}/work-package-transitions"]["post"]["responses"]["409"]
    schema: dict[str, Any] = response["content"][PROBLEM_MEDIA_TYPE]["schema"]
    return schema


def _request_schema(tree: Mapping[str, Any], path: str) -> dict[str, Any]:
    schema: dict[str, Any] = tree["paths"][path]["post"]["requestBody"]["content"][JSON_MEDIA_TYPE]["schema"]
    return schema


def _success_schema(tree: Mapping[str, Any], path: str, method: str, status: str) -> dict[str, Any]:
    schema: dict[str, Any] = tree["paths"][path][method]["responses"][status]["content"][JSON_MEDIA_TYPE]["schema"]
    return schema


def _validate(schema: Mapping[str, Any], instance: Any) -> None:
    errors = sorted(Draft202012Validator(schema).iter_errors(instance), key=str)
    assert not errors, [error.message for error in errors]


def _example(title: str, **members: Any) -> Any:
    """The one example of the schema *title* whose top-level *members* have the given values (all of them when none are given)."""
    matching = [example for example in helper.bundled_examples(title, WRITE_MODULE) if all(example.get(key) == value for key, value in members.items())]
    assert len(matching) == 1, f"{len(matching)} {title} examples match {members}"
    return matching[0]


def _plain_unit() -> Any:
    """The plain ``TransitionUnit`` example: no ``operation`` and rows with no policy metadata (1.0.1 adds the other two)."""
    plain = [
        example
        for example in helper.bundled_examples("TransitionUnit", WRITE_MODULE)
        if "operation" not in example and all(row.get("policy_metadata") is None for row in example["rows"])
    ]
    assert len(plain) == 1, f"{len(plain)} plain TransitionUnit examples"
    return plain[0]


# -- operations and security --------------------------------------------------


def test_the_module_has_exactly_the_seven_operations(tree: dict[str, Any]) -> None:
    found = {(path, method): operation["operationId"] for path, method, operation in _operations(tree)}

    assert found == OPERATIONS


def test_every_operation_requires_the_bearer_token(tree: dict[str, Any]) -> None:
    scheme = tree["components"]["securitySchemes"]["writeToken"]

    assert (scheme["type"], scheme["scheme"]) == ("http", "bearer")
    assert tree["security"] == [{"writeToken": []}]
    for path, method, operation in _operations(tree):
        assert "security" not in operation, f"{method} {path} overrides the root security requirement"


# -- the client's transport paths (#6910) -----------------------------------------

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})


def path_violation(tree: Mapping[str, Any], path: str) -> str:
    """Why *path* is not the contract's server url followed by a path it declares ('' when it is)."""
    prefix = tree["servers"][0]["url"]
    if any(path == f"{prefix}{declared}" for declared in tree["paths"]):
        return ""
    if not path.startswith(f"{prefix}/"):
        return f"{path!r} is not under the contract's server prefix {prefix!r}"
    return f"{path!r} is not {prefix!r} followed by a path the contract declares"


def _service_paths(tree: Mapping[str, Any]) -> set[str]:
    """The declared paths tagged ``Service``: the operations the launcher's client sends."""
    return {
        path for path, item in tree["paths"].items() if any("Service" in operation.get("tags", ()) for method, operation in item.items() if method in _HTTP_METHODS)
    }


def test_the_client_prefix_is_the_contracts_server_url(tree: dict[str, Any]) -> None:
    assert tree["servers"][0]["url"] == wsp.API_PREFIX


def test_every_path_the_client_sends_is_a_declared_path_under_that_prefix(tree: dict[str, Any]) -> None:
    sent = (wsp.HANDSHAKE_PATH, wsp.HEALTH_PATH, wsp.SHUTDOWN_PATH)

    assert [path_violation(tree, path) for path in sent] == ["", "", ""]
    assert {path.removeprefix(wsp.API_PREFIX) for path in sent} == _service_paths(tree)


@pytest.mark.parametrize(
    "path",
    ["/handshake", pytest.param(f"{wsp.API_PREFIX}{wsp.HANDSHAKE_PATH}", id="doubled-prefix")],
)
def test_the_path_check_reports_a_path_outside_the_contract(tree: dict[str, Any], path: str) -> None:
    assert path_violation(tree, path)


def _client_transport_arguments() -> tuple[list[ast.expr], list[str]]:
    """The arguments the client passes to its transport (``_get``/``_request``), and the path constants among them."""
    module = ast.parse(CLIENT_SOURCE.read_text(encoding="utf-8"))
    arguments = [
        argument
        for node in ast.walk(module)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"_get", "_request"}
        for argument in node.args
    ]
    constants = [argument.id for argument in arguments if isinstance(argument, ast.Name) and argument.id.endswith("_PATH")]
    return arguments, constants


def test_the_client_sends_the_pinned_constants_and_no_path_literal(tree: dict[str, Any]) -> None:
    """A future operation written with a literal, or with an unpinned constant, fails here (#6910)."""
    arguments, constants = _client_transport_arguments()

    assert [argument for argument in arguments if isinstance(argument, ast.Constant) and isinstance(argument.value, str)] == []
    assert sorted(constants) == ["HANDSHAKE_PATH", "HEALTH_PATH", "SHUTDOWN_PATH"]
    assert [path_violation(tree, getattr(wsp, name)) for name in sorted(constants)] == ["", "", ""]


UNVERSIONED_OPERATIONS = frozenset({"handshake", "getHealth"})


def test_every_operation_but_handshake_and_health_requires_the_protocol_header(tree: dict[str, Any]) -> None:
    for path, method, operation in _operations(tree):
        headers = [p for p in operation.get("parameters", []) if p["in"] == "header" and p["name"] == wsp.WRITE_PROTOCOL_HEADER]
        if operation["operationId"] in UNVERSIONED_OPERATIONS:
            assert headers == []
        else:
            assert [h["required"] for h in headers] == [True], f"{method} {path}"


def test_every_refusal_is_a_write_refusal_and_every_success_body_is_closed(tree: dict[str, Any]) -> None:
    for path, method, operation in _operations(tree):
        for status, response in operation["responses"].items():
            content = response.get("content")
            if status.startswith("2"):
                if content is not None:
                    assert content[JSON_MEDIA_TYPE]["schema"]["additionalProperties"] is False, f"{method} {path} {status}"
                continue
            assert list(content) == [PROBLEM_MEDIA_TYPE], f"{method} {path} {status}"
            assert content[PROBLEM_MEDIA_TYPE]["schema"]["title"] == "WriteRefusal", f"{method} {path} {status}"
            codes = {code for code, fixed in wsp.REFUSAL_STATUS.items() if fixed == int(status)}
            assert codes, f"{method} {path} declares {status}, which no refusal code fixes"


# -- refusal vocabulary --------------------------------------------------------


def _contract_codes(tree: Mapping[str, Any]) -> list[str]:
    branch = next(
        part for part in _refusal_schema(tree)["allOf"] if "properties" in part and "code" in part.get("properties", {}) and "oneOf" in part["properties"]["code"]
    )
    return [option["const"] for option in branch["properties"]["code"]["oneOf"]]


def _contract_reasons(tree: Mapping[str, Any]) -> list[str]:
    branch = next(part for part in _refusal_schema(tree)["allOf"] if "oneOf" in part.get("properties", {}).get("type", {}))
    return [option["const"] for option in branch["properties"]["type"]["oneOf"]]


def _contract_statuses(tree: Mapping[str, Any]) -> dict[str, int]:
    return {
        part["if"]["properties"]["code"]["const"]: part["then"]["properties"]["status"]["const"]
        for part in _refusal_schema(tree)["allOf"]
        if "code" in part.get("if", {}).get("properties", {})
    }


def test_contract_codes_and_statuses_equal_the_client_vocabulary(tree: dict[str, Any]) -> None:
    codes = _contract_codes(tree)

    assert len(codes) == len(set(codes))
    assert set(codes) == {code.value for code in wsp.WriteRefusalCode}
    assert _contract_statuses(tree) == {code.value: status for code, status in wsp.REFUSAL_STATUS.items()}


def test_contract_reasons_equal_the_client_reason_urns(tree: dict[str, Any]) -> None:
    assert sorted(_contract_reasons(tree)) == sorted(reason.urn for reason in wsp.WriteRefusalReason)


# -- parity inventory ------------------------------------------------------------


def _tracked(path: str) -> bool:
    result = subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=REPO_ROOT, capture_output=True, check=False)  # noqa: S603, S607 -- fixed argv, git on PATH
    return result.returncode == 0


def parity_violations(inventory: Mapping[str, Any]) -> list[str]:
    """Every way the inventory disagrees with the client vocabulary or its cited CLI sources."""
    violations: list[str] = []
    codes = {row["code"]: row for row in inventory["codes"]}
    if len(codes) != len(inventory["codes"]):
        violations.append("a code is listed twice")
    if set(codes) != {code.value for code in wsp.WriteRefusalCode}:
        violations.append(f"inventory codes differ from WriteRefusalCode: {sorted(set(codes) ^ {c.value for c in wsp.WriteRefusalCode})}")
    for code, row in codes.items():
        if code in wsp.WriteRefusalCode.__members__ and row["status"] != wsp.REFUSAL_STATUS[wsp.WriteRefusalCode(code)]:
            violations.append(f"{code}: inventory status {row['status']} differs from the client's")
        protocol_only = wsp.WriteRefusalCode(code) in wsp.PROTOCOL_ONLY_CODES if code in wsp.WriteRefusalCode.__members__ else None
        if row["origin"] == "protocol":
            if "source" in row or protocol_only is False:
                violations.append(f"{code}: a protocol-only code names a CLI source or is not protocol-only in the client")
            continue
        source = row.get("source", "")
        if row["origin"] != "cli" or protocol_only or not source or not _tracked(source):
            violations.append(f"{code}: a CLI code needs origin cli, a tracked source and no protocol-only mark")
            continue
        text = (REPO_ROOT / source).read_text(encoding="utf-8")
        if f'"{code}"' not in text:
            violations.append(f"{code}: the literal is not in {source}")
    reasons = {row["reason"]: row for row in inventory["reasons"]}
    if set(reasons) != {reason.value for reason in wsp.WriteRefusalReason}:
        violations.append("inventory reasons differ from WriteRefusalReason")
    for reason, row in reasons.items():
        known = reason in {r.value for r in wsp.WriteRefusalReason}
        if known and row["code"] != wsp.REASON_CODE[wsp.WriteRefusalReason(reason)].value:
            violations.append(f"{reason}: travels under {row['code']} in the inventory but not in the client")
        protocol_only = wsp.WriteRefusalReason(reason) in wsp.PROTOCOL_ONLY_REASONS if known else None
        if row.get("origin") == "protocol":
            if "source" in row or "source_text" in row or protocol_only is False:
                violations.append(f"{reason}: a protocol-only reason names a CLI source or is not protocol-only in the client")
            continue
        if protocol_only or not _tracked(row["source"]) or row["source_text"] not in (REPO_ROOT / row["source"]).read_text(encoding="utf-8"):
            violations.append(f"{reason}: {row['source_text']!r} is not in {row['source']}")
    return violations


def test_every_refusal_code_has_a_proven_origin(parity: dict[str, Any], tree: dict[str, Any]) -> None:
    assert parity_violations(parity) == []
    assert [row["code"] for row in parity["codes"]] == _contract_codes(tree)


def test_the_parity_check_catches_a_wrong_source(parity: dict[str, Any]) -> None:
    mutated = {**parity, "codes": [dict(row) for row in parity["codes"]]}
    first_cli = next(row for row in mutated["codes"] if row["origin"] == "cli")
    first_cli["source"] = "src/specify_cli/status/write_service_protocol.py.missing"
    other = next(row for row in mutated["codes"] if row["origin"] == "cli" and row is not first_cli)
    other["source"] = "pyproject.toml"

    violations = parity_violations(mutated)

    assert any(first_cli["code"] in v for v in violations)
    assert any(other["code"] in v and "literal" in v for v in violations)


def test_the_parity_check_catches_a_wrong_reason_text(parity: dict[str, Any]) -> None:
    mutated = {**parity, "reasons": [dict(row) for row in parity["reasons"]]}
    mutated["reasons"][0]["source_text"] = "a text the CLI never raises"

    assert any(mutated["reasons"][0]["reason"] in v for v in parity_violations(mutated))


def test_the_parity_check_catches_a_reason_wrongly_marked_protocol_only(parity: dict[str, Any]) -> None:
    mutated = {**parity, "reasons": [dict(row) for row in parity["reasons"]]}
    cli_reason = next(row for row in mutated["reasons"] if row.get("origin") != "protocol")
    protocol_reason = next(row for row in mutated["reasons"] if row.get("origin") == "protocol")
    cli_reason.pop("source"), cli_reason.pop("source_text")
    cli_reason["origin"] = "protocol"
    protocol_reason.pop("origin")
    protocol_reason.update(source="src/specify_cli/status/wp_state.py", source_text="Illegal transition")

    violations = parity_violations(mutated)

    assert any(cli_reason["reason"] in v and "protocol-only" in v for v in violations)
    assert any(protocol_reason["reason"] in v for v in violations)


# -- client shapes against the contract -----------------------------------------


@dataclass(frozen=True)
class _Row:
    payload: dict[str, Any]

    @property
    def event_id(self) -> str:
        return str(self.payload["event_id"])

    def to_dict(self) -> dict[str, Any]:
        return dict(self.payload)


COORDINATION_BRANCH = "kitty/mission-demo-01M5Z6N5"


def _ref_commit_unit_from_the_port(tmp_path: Path) -> wsp.TransitionUnit:
    """A coordination write: the caller asks from the repository root; the branch comes from the Mission's meta.json."""
    mission_dir = tmp_path / ".worktrees" / "demo-01M5Z6N5-coord" / "kitty-specs" / "demo-01M5Z6N5"
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps({"coordination_branch": COORDINATION_BRANCH}), encoding="utf-8")
    transition = WorkPackageTransition(
        write_location=mission_dir,
        rows=(_Row(_plain_unit()["rows"][0]),),
        write_contract=EventLogWriteContract.coordination_transaction_append(mission_dir),
    )
    return wsp.transition_unit_from(transition, checkout=tmp_path, repository_root=tmp_path)


def _checkout_append_unit_from_the_port(tmp_path: Path) -> wsp.TransitionUnit:
    mission_dir = tmp_path / "kitty-specs" / "demo-01M5Z6N5"
    mission_dir.mkdir(parents=True)
    transition = WorkPackageTransition(write_location=mission_dir, rows=(_Row(_plain_unit()["rows"][0]),))
    return wsp.transition_unit_from(transition, checkout=tmp_path, repository_root=tmp_path)


def test_requests_the_client_builds_validate_against_the_contract(tree: dict[str, Any], tmp_path: Path) -> None:
    ref_commit = _ref_commit_unit_from_the_port(tmp_path / "coordination")
    checkout_append = _checkout_append_unit_from_the_port(tmp_path / "checkout")

    assert (ref_commit.context.checkout, ref_commit.context.mission_directory) == (".", "kitty-specs/demo-01M5Z6N5")
    assert ref_commit.context.destination_ref == COORDINATION_BRANCH
    for unit in (ref_commit, checkout_append):
        annotation = wsp.AnnotationRequest(wp_id="WP01", row=_example("AnnotationRequest")["row"], context=unit.context)
        _validate(_request_schema(tree, "/missions/{missionId}/work-package-transitions"), unit.to_wire())
        _validate(_request_schema(tree, "/missions/{missionId}/work-package-transitions/batch"), wsp.TransitionBatch(units=(unit, unit)).to_wire())
        _validate(_request_schema(tree, "/missions/{missionId}/inner-state-annotations"), annotation.to_wire())
        _validate(_request_schema(tree, "/missions/{missionId}/status-log-repairs"), wsp.StatusLogRepairRequest(context=unit.context).to_wire())


def test_a_ref_commit_without_its_coordination_branch_is_refused_by_the_contract_and_the_client(tree: dict[str, Any]) -> None:
    context = {**_plain_unit()["context"], "writeSurface": wsp.WriteSurface.COORDINATION_REF_COMMIT.value, "destinationRef": None}

    assert list(Draft202012Validator(_context_schema(tree)).iter_errors(context))
    with pytest.raises(wsp.ProtocolShapeError):
        wsp.RequestContext(actor="claude", checkout=".", mission_directory="kitty-specs/demo", write_surface=wsp.WriteSurface.COORDINATION_REF_COMMIT)


@pytest.mark.parametrize(
    ("path", "method", "status", "example", "shape"),
    [
        ("/missions/{missionId}/work-package-transitions", "post", "201", ("DurabilityAck", {"replayed": False, "statusCommit": None}), wsp.DurabilityAck),
        ("/missions/{missionId}/work-package-transitions", "post", "201", ("DurabilityAck", {"replayed": True}), wsp.DurabilityAck),
        ("/missions/{missionId}/work-package-transitions/batch", "post", "201", ("BatchDurabilityAck", {}), wsp.BatchDurabilityAck),
        ("/handshake", "get", "200", ("Handshake", {}), wsp.Handshake),
        ("/health", "get", "200", ("Health", {"status": "ready"}), wsp.Health),
    ],
    ids=["DurabilityAck.appended", "DurabilityAck.replayed", "BatchDurabilityAck.two-units", "Handshake.example", "Health.ready"],
)
def test_success_examples_validate_and_the_client_reads_them(
    tree: dict[str, Any], path: str, method: str, status: str, example: tuple[str, dict[str, Any]], shape: Any
) -> None:
    title, members = example
    body = _example(title, **members)

    _validate(_success_schema(tree, path, method, status), body)
    shape.from_wire(body)


def test_the_ref_commit_acknowledgement_names_its_status_commit(tree: dict[str, Any]) -> None:
    body = next(example for example in helper.bundled_examples("DurabilityAck", WRITE_MODULE) if example.get("statusCommit") is not None)

    _validate(_success_schema(tree, "/missions/{missionId}/work-package-transitions", "post", "201"), body)
    assert wsp.DurabilityAck.from_wire(body).status_commit == body["statusCommit"]


@pytest.mark.parametrize("action", [action.value for action in wsp.StatusLogRepairAction])
def test_repair_examples_validate_and_the_client_reads_them(tree: dict[str, Any], action: str) -> None:
    body = _example("StatusLogRepairAck", action=action)

    _validate(_success_schema(tree, "/missions/{missionId}/status-log-repairs", "post", "200"), body)
    assert wsp.StatusLogRepairAck.from_wire(body).action.value == action


def test_the_repair_action_vocabulary_equals_the_client_enum(tree: dict[str, Any]) -> None:
    schema = _success_schema(tree, "/missions/{missionId}/status-log-repairs", "post", "200")

    assert schema["properties"]["action"]["enum"] == [action.value for action in wsp.StatusLogRepairAction]


def test_the_refusal_examples_are_exactly_the_listed_codes() -> None:
    codes = sorted(example["code"] for example in helper.bundled_examples("WriteRefusal", WRITE_MODULE))
    assert codes == sorted(REFUSAL_EXAMPLE_CODES), f"the contract's WriteRefusal examples carry {codes}"


@pytest.mark.parametrize("code", REFUSAL_EXAMPLE_CODES)
def test_refusal_examples_validate_and_the_client_reads_them(tree: dict[str, Any], code: str) -> None:
    body = _example("WriteRefusal", code=code)

    _validate(_refusal_schema(tree), body)
    refusal = wsp.WriteRefusal.from_wire(body)
    assert (refusal.reason is not None) == ("type" in body)


def test_a_refusal_with_the_wrong_status_for_its_code_is_invalid(tree: dict[str, Any]) -> None:
    body = {"title": "Transition rejected", "status": 422, "code": "TRANSITION_REJECTED"}

    assert list(Draft202012Validator(_refusal_schema(tree)).iter_errors(body))


def test_an_empty_unit_and_an_oversized_batch_are_invalid(tree: dict[str, Any]) -> None:
    unit = _plain_unit()
    empty = {**unit, "rows": []}
    oversized = {"units": [unit] * (wsp.MAX_BATCH_UNITS + 1)}

    assert list(Draft202012Validator(_request_schema(tree, "/missions/{missionId}/work-package-transitions")).iter_errors(empty))
    assert list(Draft202012Validator(_request_schema(tree, "/missions/{missionId}/work-package-transitions/batch")).iter_errors(oversized))


def test_the_module_keeps_its_hands_off_the_events_envelope(tree: dict[str, Any]) -> None:
    row = _request_schema(tree, "/missions/{missionId}/work-package-transitions")["properties"]["rows"]["items"]

    assert row["required"] == ["event_id"]
    # 1.0.1 documents one policy_metadata key (wp_window, spec-kitty-events#229) and leaves the object open.
    assert list(row["properties"]) == ["event_id", "policy_metadata"]
    assert row["properties"]["policy_metadata"]["additionalProperties"] is True
    assert list(row["properties"]["policy_metadata"]["properties"]) == ["wp_window"]
    assert row["additionalProperties"] is True
    assert "spec-kitty-events#92" in row["description"]


def test_the_bundled_root_reads_without_the_resolver() -> None:
    # A consumer with only PyYAML can read the bundled root and see the seven path keys.
    root: dict[str, Any] = yaml.safe_load((MODULE_DIR / "openapi.yaml").read_text(encoding="utf-8"))

    assert {path for path, _ in OPERATIONS} == set(root["paths"])
    assert root["info"]["version"] == "1.0.1-SNAPSHOT"


# -- pre-merge squad folds -------------------------------------------------------


def _context_schema(tree: Mapping[str, Any]) -> dict[str, Any]:
    schema: dict[str, Any] = _request_schema(tree, "/missions/{missionId}/work-package-transitions")["properties"]["context"]
    return schema


def test_the_write_surface_wire_values_name_no_retired_alias(tree: dict[str, Any]) -> None:
    values = _context_schema(tree)["properties"]["writeSurface"]["enum"]

    assert values == [surface.value for surface in wsp.WriteSurface] == ["checkout_append", "coordination_ref_commit"]


@pytest.mark.parametrize("field", ["checkout", "missionDirectory"])
@pytest.mark.parametrize("value", ["..", "../x", "a/../b", "/abs", "C:/x", "a\\b", ""])
def test_request_paths_refuse_escapes_and_host_paths(tree: dict[str, Any], field: str, value: str) -> None:
    context = {**_plain_unit()["context"], field: value}

    assert list(Draft202012Validator(_context_schema(tree)).iter_errors(context)), f"{field}={value!r} was accepted"


@pytest.mark.parametrize("value", [".", "kitty-specs/demo-01M5Z6N5", ".worktrees/demo-01M5Z6N5-lane-a"])
def test_request_paths_accept_relative_forward_slash_paths(tree: dict[str, Any], value: str) -> None:
    context = {**_plain_unit()["context"], "checkout": value}

    _validate(_context_schema(tree), context)


def test_a_reason_travels_only_under_its_own_code(tree: dict[str, Any]) -> None:
    mismatched = {"type": wsp.WriteRefusalReason.DEPENDENCIES_UNSATISFIED.urn, "title": "t", "status": 409, "code": "TRANSITION_REJECTED"}
    matched = {**mismatched, "code": "DEPENDENCIES_NOT_SATISFIED"}

    assert list(Draft202012Validator(_refusal_schema(tree)).iter_errors(mismatched))
    _validate(_refusal_schema(tree), matched)


def test_a_fully_replayed_batch_acknowledges_zero_fsyncs(tree: dict[str, Any]) -> None:
    replayed = _example("DurabilityAck", replayed=True)
    body = {"units": [replayed, replayed], "fsyncs": 0}

    _validate(_success_schema(tree, "/missions/{missionId}/work-package-transitions/batch", "post", "201"), body)
    assert wsp.BatchDurabilityAck.from_wire(body).fsyncs == 0


def test_the_unauthorized_answer_declares_its_challenge(tree: dict[str, Any]) -> None:
    response = tree["paths"]["/missions/{missionId}/work-package-transitions"]["post"]["responses"]["401"]

    assert "WWW-Authenticate" in response["headers"]


def test_a_busy_answer_declares_retry_after(tree: dict[str, Any]) -> None:
    response = tree["paths"]["/missions/{missionId}/work-package-transitions"]["post"]["responses"]["503"]

    assert "Retry-After" in response["headers"]


def test_every_reason_branch_binds_the_code_the_client_binds(tree: dict[str, Any]) -> None:
    bound = {
        part["if"]["properties"]["type"]["const"]: part["then"]["properties"]["code"]["const"]
        for part in _refusal_schema(tree)["allOf"]
        if "type" in part.get("if", {}).get("properties", {})
    }

    assert bound == {reason.urn: code.value for reason, code in wsp.REASON_CODE.items()}


def test_the_row_encoding_is_the_clis_one_encoder(tree: dict[str, Any]) -> None:
    # ADR 2026-10-22-1 D-7: the service writes the bytes store.serialize_event_line writes,
    # sanitize_event_for_log first (it strips host and developer fields), then sorted keys.
    description = _request_schema(tree, "/missions/{missionId}/work-package-transitions")["description"]

    assert "serialize_event_line" in description
    assert "sanitize_event_for_log" in description
