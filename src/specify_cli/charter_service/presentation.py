"""Agent-facing text for governance consulted from Charter (First Contact, #768 increment 1).

Presentation is the consumer's: Charter answers what governs an action, and Core decides how a performer reads it.
One guarantee holds whatever the layout (from Core #7908): the text is complete, or it says it is not. Every artifact
of the answer is rendered, in the order Charter gave within each kind, with no length budget, and the closing line
states how many items the text holds.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from specify_cli.charter_service.journey import ConsultedContext

__all__ = ["render_for_agent"]

#: Kinds in reading order: what binds first, then how to think, then how to act. Others follow in answer order.
_KIND_ORDER = ("directive", "paradigm", "styleguide", "tactic", "procedure", "toolguide")
_HEADINGS = {
    "directive": "Directives",
    "paradigm": "Paradigms",
    "styleguide": "Style guides",
    "tactic": "Tactics",
    "procedure": "Procedures",
    "toolguide": "Tool guides",
}


def _label(value: Any) -> str:
    """A list element as one line: a string as is, else its title or name, else its text form."""
    if isinstance(value, str):
        return value.strip()
    for attribute in ("title", "name", "summary", "description"):
        text = getattr(value, attribute, None)
        if isinstance(text, str) and text.strip():
            return text.strip()
    return str(value)


def _bullets(values: Iterable[Any] | None, *, numbered: bool = False) -> list[str]:
    return [f"{index}. {_label(v)}" if numbered else f"- {_label(v)}" for index, v in enumerate(values or (), start=1)]


def _paragraph(text: Any) -> list[str]:
    return [str(text).strip()] if isinstance(text, str) and text.strip() else []


def _body_lines(kind: str, member: Any) -> list[str]:
    """The parts of an artifact's body a performer acts on, per kind."""
    if kind == "directive":
        return _paragraph(member.intent) + _paragraph(member.scope) + _bullets(member.integrity_rules)
    if kind == "tactic":
        return _paragraph(member.purpose) + _bullets(member.steps, numbered=True)
    if kind == "procedure":
        return _paragraph(member.description) + _bullets(member.steps, numbered=True)
    if kind == "paradigm":
        return _paragraph(member.summary) + _bullets(member.principles)
    if kind == "styleguide":
        return _paragraph(member.scope) + _bullets(member.principles)
    if kind == "toolguide":
        return _paragraph(member.summary)
    return []


def _artifact(item: Any) -> list[str]:
    kind = item.kind.value
    member = getattr(item.body, kind, None) if item.body is not None else None
    title = (getattr(member, "title", None) or getattr(member, "name", None) or "") if member is not None else ""
    force = f" [{item.enforcement}]" if item.enforcement else ""
    lines = [f"### {item.artifact_id}{' — ' + title if title else ''}{force} ({item.pack_id})"]
    if member is None:
        lines.append(f"(Charter served no body for this {kind}; read it from the activation.)")
    else:
        lines.extend(_body_lines(kind, member))
    return lines


def render_for_agent(context: ConsultedContext) -> str:
    """The consulted governance as Markdown for a performer, complete, with its provenance and a count line."""
    by_kind: dict[str, list[Any]] = {}
    for item in context.artifacts:
        by_kind.setdefault(item.kind.value, []).append(item)
    order = [k for k in _KIND_ORDER if k in by_kind] + [k for k in by_kind if k not in _KIND_ORDER]

    lines = [
        f"# Governance for {context.mission_type} / {context.action}",
        "",
        f"From Charter activation `{context.activation_id}`, revision `{context.revision}`, governance `{context.governance_fingerprint}`.",
    ]
    if not context.artifacts:
        lines += ["", "No artifact in force governs this action under this activation."]
    for kind in order:
        lines += ["", f"## {_HEADINGS.get(kind, kind)}"]
        for item in by_kind[kind]:
            lines += ["", *_artifact(item)]
    if context.inapplicable:
        lines += ["", f"{context.inapplicable} item(s) are marked inapplicable in this environment."]
    lines += ["", f"This text holds all {len(context.artifacts)} item(s) Charter answered; nothing was left out."]
    return "\n".join(lines) + "\n"
