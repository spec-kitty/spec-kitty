"""Keep the hand-written issue-matrix verdict allow-lists equal to the enum (#7963).

The mission-review skill's Gate 4 list and the three allow-list lines in
``ERROR_CODES.md`` are prose copies of :class:`IssueMatrixVerdict`. Each copy
must name exactly the enum's values, so a new verdict (or a dropped one)
cannot drift silently. The test lives in this per-PR directory because the
CI routing for both guarded files (the review package and the shipped
skills) runs it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from specify_cli.cli.commands.review._issue_matrix import IssueMatrixVerdict

pytestmark = [pytest.mark.fast]

_ROOT = Path(__file__).resolve().parents[5]
_SKILL_PATH = _ROOT / "src/charter/offering/skills/spec-kitty-mission-review/SKILL.md"
_ERROR_CODES_PATH = _ROOT / "src/specify_cli/cli/commands/review/ERROR_CODES.md"

_GATE4_INTRO = "For every row in the matrix table, assert that the `verdict` cell is one of:"
_BULLET = re.compile(r"^- `([a-z]+(?:-[a-z]+)*)`")
_BACKTICKED = re.compile(r"`([a-z]+(?:-[a-z]+)*)`")
# The three allow-list lines in ERROR_CODES.md (ISSUE_MATRIX_MISSING step 2,
# VERDICT_UNKNOWN "When it fires" and remediation step 1).
_ALLOW_LIST_LINE = re.compile(r"valid verdict from the allow-list:|closed-set allow-list \(|unknown verdict with one of:")
_EXPECTED_ALLOW_LIST_LINES = 3

_ENUM = frozenset(str(v) for v in IssueMatrixVerdict)


def _gate4_verdicts(skill: str) -> set[str]:
    """Return the verdicts of the Gate 4 bullet list, which ends at the first blank line."""
    _, found, rest = skill.partition(_GATE4_INTRO)
    assert found, "Gate 4 allow-list intro not found in the mission-review skill"
    verdicts: set[str] = set()
    for line in rest.lstrip("\n").splitlines():
        if not line.strip():
            break
        match = _BULLET.match(line)
        if match:
            verdicts.add(match.group(1))
    return verdicts


def _allow_list_lines(error_codes: str) -> list[str]:
    return [line for line in error_codes.splitlines() if _ALLOW_LIST_LINE.search(line)]


def test_gate4_list_names_exactly_the_enum_verdicts() -> None:
    assert _gate4_verdicts(_SKILL_PATH.read_text(encoding="utf-8")) == _ENUM


def test_error_code_allow_lists_name_exactly_the_enum_verdicts() -> None:
    lines = _allow_list_lines(_ERROR_CODES_PATH.read_text(encoding="utf-8"))
    assert len(lines) == _EXPECTED_ALLOW_LIST_LINES, lines
    for line in lines:
        assert set(_BACKTICKED.findall(line)) == _ENUM, line


def test_a_dropped_verdict_is_detected() -> None:
    """Negative case: removing one verdict from either copy makes the check fail."""
    skill = _SKILL_PATH.read_text(encoding="utf-8").replace("- `not-applicable`", "- not applicable", 1)
    assert _gate4_verdicts(skill) == _ENUM - {"not-applicable"}

    error_codes = _ERROR_CODES_PATH.read_text(encoding="utf-8").replace("`not-applicable`, ", "", 1)
    assert any(set(_BACKTICKED.findall(line)) != _ENUM for line in _allow_list_lines(error_codes))
