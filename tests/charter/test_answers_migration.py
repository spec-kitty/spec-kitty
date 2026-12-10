"""FR-005 -- charter interview answers serializer hardening.

Mission ``charter-authority-flip-01M14RB3`` WP03 (T013).

``charter.activation.interview.write_interview_answers``'s ``fail_closed_on_
regression`` opt-in is a merge-then-guard serializer that preserves keys
``CharterInterview`` does not model and refuses to persist a change that
would drop an answer or reset a known selection to empty
(``test_interview_serializer_round_trips_extended_answers``).

The rename of a legacy top-level ``doctrine:`` key in ``answers.yaml`` is the
charter-pack cutover migration's job; its tests live with that migration.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from charter.activation.interview import (
    InterviewAnswersRegressionError,
    read_interview_answers,
    write_interview_answers,
)

pytestmark = pytest.mark.fast


# ---------------------------------------------------------------------------
# Interview serializer hardening
# ---------------------------------------------------------------------------

_EXTENDED_FLAT_FIXTURE = """\
mission: software-dev
profile: minimal

answers:
  project_intent: >
    Some project intent text.

selected_paradigms: []
selected_directives:
  - DIRECTIVE_001
selected_tactics:
  - tdd-red-green-refactor
available_tools:
  - git
  - pytest

selected_styleguides:
  - python-conventions
selected_toolguides:
  - git-agent-commit-signing
selected_procedures:
  - disciplined-defect-diagnosis
template_set: software-dev-default
custom_unknown_key: keep-me
"""


def test_interview_serializer_round_trips_extended_answers(tmp_path: Path) -> None:
    path = tmp_path / "answers.yaml"
    path.write_text(_EXTENDED_FLAT_FIXTURE, encoding="utf-8")

    interview = read_interview_answers(path)
    assert interview is not None
    assert interview.selected_tactics == ["tdd-red-green-refactor"]

    # Positive: writing the interview back unmodified preserves every
    # extended/unknown key this dataclass does not itself model.
    write_interview_answers(path, interview, fail_closed_on_regression=True)
    reloaded = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    assert reloaded["selected_styleguides"] == ["python-conventions"]
    assert reloaded["selected_toolguides"] == ["git-agent-commit-signing"]
    assert reloaded["selected_procedures"] == ["disciplined-defect-diagnosis"]
    assert reloaded["template_set"] == "software-dev-default"
    assert reloaded["custom_unknown_key"] == "keep-me"
    assert reloaded["answers"]["project_intent"].strip() == "Some project intent text."

    # Negative: deleting a previously-answered question fails closed.
    deleted_answer = replace(
        interview,
        answers={k: v for k, v in interview.answers.items() if k != "project_intent"},
    )
    with pytest.raises(InterviewAnswersRegressionError):
        write_interview_answers(path, deleted_answer, fail_closed_on_regression=True)

    # Negative: default-reset of a known selection list fails closed.
    reset_directives = replace(interview, selected_directives=[])
    with pytest.raises(InterviewAnswersRegressionError):
        write_interview_answers(path, reset_directives, fail_closed_on_regression=True)

    # Negative: emptying selected_tactics specifically fails closed.
    reset_tactics = replace(interview, selected_tactics=[])
    with pytest.raises(InterviewAnswersRegressionError):
        write_interview_answers(path, reset_tactics, fail_closed_on_regression=True)

    # The file on disk is untouched by the rejected writes above.
    still_reloaded = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    assert still_reloaded["selected_styleguides"] == ["python-conventions"]

    # Without the opt-in, the writer stays permissive (default production
    # behavior for the interactive interview flow, which legitimately
    # narrows selections session to session) -- but STILL preserves the
    # unmodeled extended keys via the unconditional merge.
    write_interview_answers(path, reset_tactics)
    permissive_reload = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    assert permissive_reload["selected_tactics"] == []
    assert permissive_reload["selected_styleguides"] == ["python-conventions"]
