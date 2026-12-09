"""The specify prompt's ``spec-commit`` example subject names the Mission (#3844).

The example ``--message`` subject is extracted straight from the source template
(never a second, independently-typed literal) and must name the domain object
as ``mission``, like its sibling lifecycle generators.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# Same repo-root resolution idiom as tests/charter_offering/missions/test_prompt_emptiness.py.
_REPO_ROOT = Path(__file__).parents[3]  # file → missions → doctrine → tests → root
_SPECIFY_PROMPT = _REPO_ROOT / "packs" / "built-in" / "missions" / "mission-steps" / "software-dev" / "specify" / "prompt.md"

# The spec-commit instruction line inside the specify prompt. The example
# subject is the quoted --message value on this line.
_SPEC_COMMIT_MESSAGE_RE = re.compile(r'spec-kitty spec-commit .*--message "([^"]+)"')


def _example_spec_commit_subject() -> str:
    """Extract the example ``--message`` subject from the source template."""
    assert _SPECIFY_PROMPT.is_file(), f"software-dev/specify/prompt.md missing at: {_SPECIFY_PROMPT}"
    matches = _SPEC_COMMIT_MESSAGE_RE.findall(_SPECIFY_PROMPT.read_text(encoding="utf-8"))
    assert matches, (
        'no `spec-kitty spec-commit ... --message "..."` example found in '
        f"{_SPECIFY_PROMPT} -- the commit instruction was moved or reworded; "
        "update this guard to follow it"
    )
    return matches[0]


@pytest.mark.unit
@pytest.mark.fast
def test_spec_commit_example_subject_uses_canonical_mission_term() -> None:
    """The example subject names the domain object: ``mission`` (#3844).

    The Terminology Canon prefers ``mission`` over the prohibited ``feature``
    for canonical operator-facing language.
    """
    subject = _example_spec_commit_subject()
    assert " for mission " in subject, (
        f"example spec-commit subject {subject!r} should read 'Add spec for mission <slug>' (canonical term), not omit the domain-object word"
    )
