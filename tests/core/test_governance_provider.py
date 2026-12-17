"""The three governance-provider situations, and what each lets an operation do.

Verified here: the tracked pointer alone decides "not established" against
"established"; an established provider that gives no answer is reported as
unavailable with a code (never as "nothing applies"); the project's
``on_unavailable`` statement decides continuation only for guidance, never for an
explicit refusal or a required input.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from specify_cli.core import governance_provider as gp

pytestmark = pytest.mark.unit


def _pointer(project: Path, record: object) -> None:
    path = project / gp.POINTER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(record if isinstance(record, str) else json.dumps(record), encoding="utf-8")


_VALID = {"activation_id": "proj", "revision": "r1", "arrangement": "prepared"}


@pytest.fixture(autouse=True)
def _unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking the provider fails as it does with no endpoint: these tests are about the situations, not the client."""

    def ask(state: gp.Established, **_: object) -> gp.Guidance:
        return gp.Unavailable(state.activation, gp.UnavailableCode.NO_ANSWER, "no answer", state.on_unavailable)

    monkeypatch.setattr(gp, "_ask", ask)


def test_no_pointer_is_no_provider(tmp_path: Path) -> None:
    assert gp.provider_state(tmp_path) == gp.NotEstablished()
    assert gp.consult(tmp_path, mission_type="software-dev", action="implement") == gp.NotEstablished()
    assert gp.render(gp.NotEstablished()) is None


def test_a_pointer_establishes_the_provider_with_refuse_by_default(tmp_path: Path) -> None:
    _pointer(tmp_path, _VALID)

    state = gp.provider_state(tmp_path)

    assert state == gp.Established(pointer=gp.Pointer(activation_id="proj", revision="r1", on_unavailable="refuse"))


@pytest.mark.parametrize(
    "record",
    ["{not json", "[]", {"revision": "r1"}, {"activation_id": "", "revision": "r1"}, {**_VALID, "on_unavailable": "ignore"}],
)
def test_an_unreadable_pointer_is_unavailability_never_absence(tmp_path: Path, record: object) -> None:
    _pointer(tmp_path, record)

    guidance = gp.consult(tmp_path, mission_type=None, action="implement")

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.POINTER_UNREADABLE
    assert guidance.on_unavailable == "refuse"


def test_an_established_provider_that_cannot_be_asked_is_unavailable(tmp_path: Path) -> None:
    _pointer(tmp_path, _VALID)

    guidance = gp.consult(tmp_path, mission_type="software-dev", action="implement")

    assert isinstance(guidance, gp.Unavailable)
    assert guidance.code is gp.UnavailableCode.NO_ANSWER
    assert guidance.activation == "proj"


def test_unavailable_under_refuse_refuses_the_operation(tmp_path: Path) -> None:
    _pointer(tmp_path, _VALID)

    with pytest.raises(gp.GovernanceRefusal) as caught:
        gp.preflight(tmp_path, mission_type=None, action="implement", operation="implement WP01")

    assert caught.value.error_code == "CHARTER_NO_ANSWER"
    assert "Nothing was changed" in str(caught.value)
    assert '"on_unavailable": "report"' in str(caught.value)


def test_unavailable_under_report_continues_with_the_gap_stated(tmp_path: Path) -> None:
    _pointer(tmp_path, {**_VALID, "on_unavailable": "report"})

    guidance = gp.preflight(tmp_path, mission_type=None, action="implement", operation="implement WP01")
    text = gp.render(guidance)

    assert isinstance(guidance, gp.Unavailable)
    assert text is not None
    assert text.startswith("Governance: UNAVAILABLE")
    assert "proj" in text and "CHARTER_NO_ANSWER" in text
    assert "Obligations may apply" in text


def test_an_explicit_refusal_refuses_even_under_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pointer(tmp_path, {**_VALID, "on_unavailable": "report"})
    monkeypatch.setattr(gp, "_ask", lambda state, **_: gp.ProviderRefused(state.activation, "CHARTER_REFUSED", "mission type not in force"))

    with pytest.raises(gp.GovernanceRefusal) as caught:
        gp.preflight(tmp_path, mission_type="software-dev", action="implement", operation="implement WP01")

    assert caught.value.error_code == "CHARTER_REFUSED"
    assert "mission type not in force" in str(caught.value)


def test_an_answer_and_a_nothing_applies_determination_both_continue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _pointer(tmp_path, _VALID)
    answers = iter([gp.Answered("proj", "r1", "fp", "- directive D1 [required]"), gp.NothingApplies("proj", "r1", "fp")])
    monkeypatch.setattr(gp, "_ask", lambda state, **_: next(answers))

    answered = gp.render(gp.preflight(tmp_path, mission_type=None, action="implement", operation="op"))
    nothing = gp.render(gp.preflight(tmp_path, mission_type=None, action="implement", operation="op"))

    assert answered is not None and "directive D1" in answered and "revision r1" in answered
    assert nothing is not None and "determined that no governance applies" in nothing


def test_a_required_definition_is_refused_whatever_the_project_statement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.core import charter_provider

    _pointer(tmp_path, {**_VALID, "on_unavailable": "report"})
    monkeypatch.setattr(
        charter_provider,
        "obtain_definition",
        lambda state, mission_type, workdir: gp.Unavailable(state.activation, gp.UnavailableCode.NO_ANSWER, "no answer", "report"),
    )

    with pytest.raises(gp.GovernanceRefusal) as caught:
        gp.provided_definition(tmp_path, "qa", operation="agent mission create")

    assert caught.value.error_code == "CHARTER_NO_ANSWER"
    assert "A local definition is not used in its place" in str(caught.value)


def test_an_unreadable_pointer_refuses_a_required_definition(tmp_path: Path) -> None:
    _pointer(tmp_path, "{not json")

    with pytest.raises(gp.GovernanceRefusal) as caught:
        gp.provided_definition(tmp_path, "qa", operation="agent mission create")

    assert caught.value.error_code == "CHARTER_POINTER_UNREADABLE"


def test_no_provider_supplies_no_definition(tmp_path: Path) -> None:
    assert gp.provided_definition(tmp_path, "qa", operation="op") is None
