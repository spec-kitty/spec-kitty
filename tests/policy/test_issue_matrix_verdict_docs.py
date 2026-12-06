"""Keep the human-authored issue-matrix verdict lists aligned with the enum."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = [pytest.mark.fast, pytest.mark.corpus]

ROOT = Path(__file__).resolve().parents[2]
ENUM_PATH = ROOT / "src/specify_cli/cli/commands/review/_issue_matrix.py"
SKILL_PATH = (
    ROOT
    / "src/charter/offering/skills/spec-kitty-mission-review/SKILL.md"
)
ERROR_CODES_PATH = ROOT / "src/specify_cli/cli/commands/review/ERROR_CODES.md"


def _enum_verdicts() -> set[str]:
    tree = ast.parse(ENUM_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != "IssueMatrixVerdict":
            continue
        values: set[str] = set()
        for statement in node.body:
            if not isinstance(statement, ast.Assign):
                continue
            if len(statement.targets) != 1 or not isinstance(statement.targets[0], ast.Name):
                continue
            if not statement.targets[0].id.isupper():
                continue
            if isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str):
                values.add(statement.value.value)
        return values
    raise AssertionError("IssueMatrixVerdict was not found")


def _backticked_verdicts(text: str) -> set[str]:
    return set(re.findall(r"`([a-z]+(?:-[a-z]+)*)`", text))


def test_mission_review_gate_lists_every_issue_matrix_verdict() -> None:
    skill = SKILL_PATH.read_text(encoding="utf-8")
    gate = skill.split("For every row in the matrix table", 1)[1]
    gate = gate.split("For every `deferred-with-followup` row", 1)[0]

    missing = _enum_verdicts() - _backticked_verdicts(gate)
    assert not missing, f"Mission-review Gate 4 omits verdicts: {sorted(missing)}"


def test_error_code_allow_lists_include_every_issue_matrix_verdict() -> None:
    error_codes = ERROR_CODES_PATH.read_text(encoding="utf-8")
    required_verdicts = _enum_verdicts()

    for section_name in ("ISSUE_MATRIX_MISSING", "ISSUE_MATRIX_VERDICT_UNKNOWN"):
        section = error_codes.split(f"## {section_name}", 1)[1]
        section = section.split("\n---", 1)[0]
        missing = required_verdicts - _backticked_verdicts(section)
        assert not missing, f"{section_name} omits verdicts: {sorted(missing)}"
