"""The fresh-project establish-and-consult journey through the Charter service (First Contact, #768 increment 1).

**Establish.** A project adopts a *prepared arrangement*: a small, labelled document naming the offerings it builds on
and the selections it makes. Charter stores the result as an activation under an id Core chooses, so the write can be
repeated safely and read back by that id. Nothing is selected implicitly: what is in force is what the arrangement
selects (K4 dispatch of 2026-12-14; the content of any default arrangement is not ratified).

**Consult.** Core asks Charter what governs one action of a mission type, with the bodies inline, and reports it with
the activation's revision and governance fingerprint. A mission type that is not in force is a refusal
(``CHARTER_NOT_ESTABLISHED``), never an empty "nothing applies". An answer that is empty while the mission type is
in force is reported as such, with the activation it came from.

Core keeps a pointer to the activation it uses (``.kittify/charter/charter-service.json``), not a copy of governance.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from specify_cli.charter_service.adapter import CharterRefusal, CharterRefusalCode, CharterSession

__all__ = [
    "POINTER_PATH",
    "Arrangement",
    "ConsultedContext",
    "Established",
    "Selection",
    "consult",
    "establish",
    "load_arrangement",
    "new_activation_id",
    "read_pointer",
    "recover",
    "write_pointer",
]

#: Where a project records which Charter activation it uses, relative to the project root.
POINTER_PATH = Path(".kittify") / "charter" / "charter-service.json"


@dataclass(frozen=True)
class Selection:
    """One selection of an arrangement: an artifact (or a mission type), and the kinds it cascades into."""

    kind: str
    artifact_id: str
    cascade: tuple[str, ...] = ()


@dataclass(frozen=True)
class Arrangement:
    """A prepared arrangement: its label, the packs it builds on, the selections it makes."""

    label: str
    packs: tuple[str, ...]
    selections: tuple[Selection, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Established:
    """The activation a project uses: its id, the revision last written, and the arrangement's label."""

    activation_id: str
    revision: str
    label: str


@dataclass(frozen=True)
class ConsultedContext:
    """What governs one action, as Charter answered it."""

    activation_id: str
    revision: str
    governance_fingerprint: str
    mission_type: str
    action: str
    artifacts: tuple[Any, ...]
    inapplicable: int

    def render(self) -> str:
        """Plain text for a performer: the provenance line, then one line per artifact in force."""
        lines = [
            f"Governance for {self.mission_type}/{self.action} from Charter activation {self.activation_id}",
            f"(revision {self.revision}, governance {self.governance_fingerprint})",
        ]
        if not self.artifacts:
            lines.append("No artifact in force governs this action under this activation.")
        for item in self.artifacts:
            kind = item.kind.value
            member = getattr(item.body, kind, None) if item.body is not None else None
            title = getattr(member, "title", None) or ""
            force = f" [{item.enforcement}]" if item.enforcement else ""
            named = f": {title}" if title else ""
            lines.append(f"- {kind} {item.artifact_id}{force}{named} ({item.pack_id})")
        if self.inapplicable:
            lines.append(f"{self.inapplicable} item(s) are marked inapplicable in this environment; see the activation.")
        return "\n".join(lines)


def load_arrangement(path: Path) -> Arrangement:
    """Reads an arrangement from a YAML or JSON file: ``label``, ``packs`` and ``selections``."""
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    selections = tuple(Selection(kind=s["kind"], artifact_id=s["id"], cascade=tuple(s.get("cascade", ()))) for s in data.get("selections", ()))
    return Arrangement(label=str(data["label"]), packs=tuple(data["packs"]), selections=selections)


def new_activation_id() -> str:
    """An id for a new activation, chosen by Core so the establishing write can be read back by it."""
    return "sk-" + secrets.token_hex(12)


def recover(session: CharterSession, activation_id: str, label: str) -> Established | None:
    """Reads back an activation after a write had no answer: what Charter holds under the id, or None."""
    from specify_cli.charter_service.generated.api.activation_api import ActivationApi

    try:
        activation = session.read(lambda api, t: ActivationApi(api).get_activation(activation_id, _request_timeout=t))
    except CharterRefusal as refusal:
        if refusal.problem_code == "activation_not_found":
            return None
        raise
    return Established(activation_id=activation_id, revision=activation.revision, label=label)


def establish(session: CharterSession, arrangement: Arrangement, activation_id: str) -> Established:
    """Creates the activation under *activation_id* and makes the arrangement's selections, each once.

    Every write is conditional: the create only creates (``If-None-Match: *``), and each selection names the revision
    it builds on (``If-Match``). A write with no answer raises ``CHARTER_WRITE_OUTCOME_UNKNOWN``; :func:`recover`
    reads back what Charter holds before anything is repeated.
    """
    from specify_cli.charter_service.generated.api.activation_api import ActivationApi
    from specify_cli.charter_service.generated.models.activation_config import ActivationConfig
    from specify_cli.charter_service.generated.models.cascade_kind import CascadeKind
    from specify_cli.charter_service.generated.models.pack_pin import PackPin
    from specify_cli.charter_service.generated.models.selection_request import SelectionRequest

    where = f"activation {activation_id}"
    config = ActivationConfig(schema_version=2, packs=[PackPin(pack_id=p) for p in arrangement.packs])
    session.write(
        lambda api, t: ActivationApi(api).replace_activation(activation_id, config, if_none_match="*", _request_timeout=t),
        read_back=where,
    )
    revision = session.read(lambda api, t: ActivationApi(api).get_activation(activation_id, _request_timeout=t)).revision
    for selection in arrangement.selections:
        request = SelectionRequest(cascade=[CascadeKind(k) for k in selection.cascade] or None)

        def select(api: Any, t: tuple[float, float], s: Selection = selection, r: Any = request, rev: str = revision) -> Any:
            return ActivationApi(api).select_activation_artifact(activation_id, s.kind, s.artifact_id, r, if_match=f'"{rev}"', _request_timeout=t)

        revision = session.write(select, read_back=where).revision
    return Established(activation_id=activation_id, revision=revision, label=arrangement.label)


def consult(session: CharterSession, activation_id: str, mission_type: str, action: str) -> ConsultedContext:
    """What governs *action* of *mission_type* under the activation, bodies inline; refuses a type not in force."""
    from specify_cli.charter_service.generated.api.activation_api import ActivationApi

    types = session.read(lambda api, t: ActivationApi(api).list_effective_artifacts(activation_id, kind="mission_type", _request_timeout=t))
    in_force = {i.artifact_id for i in types.items if i.state.value == "active"}
    if mission_type not in in_force:
        raise CharterRefusal(
            CharterRefusalCode.NOT_ESTABLISHED,
            f"Mission type {mission_type} is not in force under Charter activation {activation_id}.",
            f"select {mission_type} in the activation (establish it with an arrangement that selects it)",
        )
    context = session.read(
        lambda api, t: ActivationApi(api).get_effective_action_context(activation_id, mission_type, action, include=["body"], _request_timeout=t)
    )
    return ConsultedContext(
        activation_id=context.activation_id,
        revision=context.revision,
        governance_fingerprint=context.governance_fingerprint,
        mission_type=mission_type,
        action=action,
        artifacts=tuple(context.artifacts),
        inapplicable=len(context.inapplicable),
    )


def write_pointer(project_root: Path, established: Established) -> Path:
    """Records which activation the project uses; returns the file written."""
    path = project_root / POINTER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"activation_id": established.activation_id, "revision": established.revision, "arrangement": established.label}
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def read_pointer(project_root: Path) -> Established:
    """The activation the project uses; a project with none is ``CHARTER_NOT_ESTABLISHED``."""
    path = project_root / POINTER_PATH
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CharterRefusal(
            CharterRefusalCode.NOT_ESTABLISHED,
            "This project has not established governance in Charter.",
            "establish it from a prepared arrangement",
        ) from None
    return Established(activation_id=record["activation_id"], revision=record["revision"], label=record["arrangement"])
