"""Tests for prompt content cleanliness in the canonical command templates.

These tests assert that the 9 canonical prompt-driven command template files
are free of dev-specific content that would break consumer projects:
  - No 057- or other feature-slug artifacts
  - No absolute machine paths (/Users/<user>/, /home/<user>/)
  - No .kittify/missions/ read instructions
  - No deprecated "planning repository" terminology
  - All templates >=50 non-empty lines
  - YAML frontmatter present and declares a non-empty ``description``
    (slash-command pickers like Claude Code read this for their UI)
  - Planning-workflow templates use "repository root checkout" terminology
  - tasks.md contains WP ownership metadata guidance fields
  - All templates include --mission guidance

WP06: T026
"""

from __future__ import annotations

from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Template discovery
# ---------------------------------------------------------------------------

pytestmark = [pytest.mark.unit, pytest.mark.fast]
# The tests and helpers shared with this suite's always-on lift live once, in
# ``tests/architectural/_lifted_root_command_template_cleanliness.py`` (#5015); importing a test is what makes pytest collect it here.
from tests.architectural._lifted_root_command_template_cleanliness import (
    PROMPT_DRIVEN,
    _PROMPT_STEPS_DIR,
    _FORBIDDEN_HOME_LITERAL,
    _template_content,
)
from tests.architectural._lifted_root_command_template_cleanliness import test_no_dev_specific_mission_slugs as test_no_dev_specific_mission_slugs
from tests.architectural._lifted_root_command_template_cleanliness import test_no_absolute_user_paths as test_no_absolute_user_paths
from tests.architectural._lifted_root_command_template_cleanliness import test_no_planning_repository_terminology as test_no_planning_repository_terminology

# All full prompt-driven command templates.



_REPO_ROOT = Path(__file__).parent.parent.parent
_ACTIVE_CODEBASE_PATHS: tuple[Path, ...] = (
    _REPO_ROOT / "src",
    _REPO_ROOT / "tests",
    _REPO_ROOT / "docs",
    _REPO_ROOT / "architecture",
    _REPO_ROOT / "research",
    _REPO_ROOT / "AGENTS.md",
    _REPO_ROOT / "README.md",
    _REPO_ROOT / "CHANGELOG.md",
)


def _active_codebase_files() -> list[Path]:
    """Return text files from the active codebase surface.

    `kitty-specs/` is intentionally excluded because the user wants to preserve
    historical artifacts there.
    """
    files: list[Path] = []
    for path in _ACTIVE_CODEBASE_PATHS:
        if path.is_file():
            files.append(path)
            continue
        files.extend(
            candidate
            for candidate in path.rglob("*")
            if candidate.is_file() and "__pycache__" not in candidate.parts and candidate.suffix != ".pyc"
        )
    return files


# ---------------------------------------------------------------------------
# T026-a: Template existence and minimum length
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", PROMPT_DRIVEN)
def test_template_exists(command: str) -> None:
    """Every prompt-driven command must have a template file."""
    f = _PROMPT_STEPS_DIR / command / "prompt.md"
    assert f.exists(), f"{command}/prompt.md not found in mission steps dir: {_PROMPT_STEPS_DIR}"


# ---------------------------------------------------------------------------
# T026-b: No feature slug artifacts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", PROMPT_DRIVEN)
def test_no_057_mission_slug(command: str) -> None:
    """Templates must not contain the 057- development slug."""
    content = _template_content(command)
    assert "057-" not in content, (
        f"{command}.md contains '057-' dev-time feature slug - strip before shipping"
    )


# ---------------------------------------------------------------------------
# T026-c: No absolute machine-specific paths
# ---------------------------------------------------------------------------


def test_no_user_specific_home_literal_in_active_codebase() -> None:
    """The active codebase must never ship a forbidden user-specific home path."""
    offenders = [
        path.relative_to(_REPO_ROOT).as_posix()
        for path in _active_codebase_files()
        if _FORBIDDEN_HOME_LITERAL in path.read_text(encoding="utf-8", errors="ignore")
    ]
    assert offenders == [], (
        "Found forbidden user-specific home path literal in active codebase files: "
        + ", ".join(offenders)
    )


# ---------------------------------------------------------------------------
# T026-d: No .kittify/missions/ read instructions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", PROMPT_DRIVEN)
def test_no_kittify_missions_read_instruction(command: str) -> None:
    """Templates must not instruct agents to read template files from .kittify/missions/.

    Agents should write content directly rather than reading from .kittify/missions/.
    """
    content = _template_content(command)
    lower = content.lower()
    # Flag if the template tells agents to read files from .kittify/missions/
    # (e.g., "read .kittify/missions/..." or "cat .kittify/missions/...")
    if ".kittify/missions/" in lower:
        # If .kittify/missions/ appears, verify it's not paired with a read instruction
        # Split on the marker and check context
        for line in content.splitlines():
            if ".kittify/missions/" in line.lower():
                assert "read" not in line.lower() and "cat " not in line.lower(), (
                    f"{command}.md contains .kittify/missions/ read instruction: {line.strip()!r}"
                )


# ---------------------------------------------------------------------------
# T026-e: No deprecated planning-location terminology
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T026-f: Planning-workflow templates use "repository root checkout"
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T026-g: YAML frontmatter present and declares a description
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", PROMPT_DRIVEN)
def test_has_yaml_frontmatter_with_description(command: str) -> None:
    """Templates must open with a YAML frontmatter block declaring ``description``.

    The asset generator preserves the template's frontmatter verbatim and
    places the version marker just after it.  Slash-command pickers (e.g.
    Claude Code) read the ``description`` field to populate their UI; without
    it, users see the raw HTML version-marker comment as the description.
    """
    from specify_cli.template.renderer import parse_frontmatter

    content = _template_content(command)
    assert content.startswith("---\n"), (
        f"{command}.md is missing YAML frontmatter — add a `---\\ndescription: "
        f"...\\n---` block so the slash-command picker has a real description"
    )
    metadata, _body, _raw = parse_frontmatter(content)
    description = str(metadata.get("description", "")).strip()
    assert description, (
        f"{command}.md frontmatter is missing a non-empty `description` field"
    )


# ---------------------------------------------------------------------------
# T026-h: --mission guidance present
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T026-i: tasks.md ownership metadata guidance
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T029 / T030: context resolve example includes --mission
# ---------------------------------------------------------------------------

