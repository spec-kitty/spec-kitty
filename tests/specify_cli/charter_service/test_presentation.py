"""The agent-facing rendering is complete: every artifact Charter answered appears, and the count says so."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from specify_cli.charter_service.journey import ConsultedContext
from specify_cli.charter_service.presentation import render_for_agent

pytestmark = pytest.mark.fast

REVISION = "sha256:" + "2" * 64


def _item(kind: str, artifact_id: str, body: object | None, enforcement: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(kind=SimpleNamespace(value=kind), artifact_id=artifact_id, pack_id="foundation", enforcement=enforcement, body=body)


def _context(*items: SimpleNamespace) -> ConsultedContext:
    return ConsultedContext("sk-9", REVISION, REVISION, "software-dev", "implement", tuple(items), 0)


def test_every_artifact_appears_with_what_a_performer_acts_on() -> None:
    directive = SimpleNamespace(title="Quality Gate", intent="Tests pass before handoff.", scope="Executable changes.", integrity_rules=["No red tests."])
    tactic = SimpleNamespace(name="ATDD", purpose="Start from behaviour.", steps=[SimpleNamespace(title="Define acceptance")])
    text = render_for_agent(
        _context(
            _item("tactic", "atdd", SimpleNamespace(tactic=tactic)),
            _item("directive", "D30", SimpleNamespace(directive=directive), enforcement="required"),
            _item("skill", "a-skill", None),
        )
    )
    assert text.index("## Directives") < text.index("## Tactics") < text.index("## skill")
    for expected in ("D30 — Quality Gate [required]", "Tests pass before handoff.", "- No red tests.", "1. Define acceptance"):
        assert expected in text
    assert "Charter served no body for this skill" in text
    assert "holds all 3 item(s)" in text
    assert "sk-9" in text and REVISION in text


def test_an_empty_answer_says_nothing_governs_and_names_its_source() -> None:
    text = render_for_agent(_context())
    assert "No artifact in force governs this action" in text
    assert "holds all 0 item(s)" in text and "sk-9" in text
