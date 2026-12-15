"""``charter context`` delivers the whole Policy Summary, or says it did not (#7908).

The guarantee, stated at the public command surface so it survives a
reimplementation of the rendering: the governance context an agent receives is
complete, or it is visibly marked incomplete, naming what was left out and
where to read it. It was broken by a silent cap of eight bullets, each cut to
its first line.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

pytestmark = pytest.mark.fast

_GOVERNANCE_YAML = "charter:\n  template_set: software-dev-default\n  selected_paradigms: []\n  selected_directives: []\n  available_tools: []\n"

# Sixteen principles; every third one spans two lines.
_PRINCIPLES = [(f"P{i}: principle {i} opens here", f"and principle {i} closes on a second line" if i % 3 == 0 else "") for i in range(1, 17)]


def _bullets_markdown() -> str:
    return "\n".join(f"- {head}\n  {tail}" if tail else f"- {head}" for head, tail in _PRINCIPLES)


def _context_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, charter_md: str, *, as_json: bool, normalise: bool = True) -> str:
    """Run the real ``spec-kitty charter context`` on a project holding *charter_md*."""
    import specify_cli.cli.commands.charter as charter_pkg
    from specify_cli.cli.commands.charter import charter_app

    repo_root = tmp_path / "repo"
    charter_dir = repo_root / ".kittify" / "charter"
    charter_dir.mkdir(parents=True)
    (charter_dir / "charter.md").write_text(charter_md, encoding="utf-8")
    (charter_dir / "governance.yaml").write_text(_GOVERNANCE_YAML, encoding="utf-8")
    (repo_root / ".kittify" / "config.yaml").write_text("mission_type_activations:\n  - software-dev\n", encoding="utf-8")
    monkeypatch.setattr(charter_pkg, "find_repo_root", lambda *_a, **_k: repo_root)

    args = ["context", "--action", "implement", "--no-mark-loaded"]
    result = CliRunner().invoke(charter_app, [*args, "--json"] if as_json else args)
    assert result.exit_code == 0, result.output
    text = json.loads(result.output)["text"] if as_json else result.output
    # The terminal rendering wraps long lines; compare on whitespace-normalised text.
    return " ".join(text.split()) if normalise else str(text)


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_authored_policy_summary_is_delivered_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    charter_md = f"# Project Charter\n\n## Policy Summary\n\n{_bullets_markdown()}\n\n## Other\n\n- outside the summary\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    missing = [part for head, tail in _PRINCIPLES for part in (head, tail) if part and part not in text]
    assert missing == []
    assert "INCOMPLETE" not in text


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_excerpt_without_a_summary_section_is_marked_incomplete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    # No "## Policy Summary" heading: the command can only excerpt the document.
    charter_md = f"# Project Charter\n\n## Principles\n\n{_bullets_markdown()}\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    omitted = [head for head, _tail in _PRINCIPLES if head not in text]
    assert omitted, "this charter is expected to exceed what the excerpt shows; if it no longer does, the bound is gone"
    assert "INCOMPLETE" in text
    assert f"{len(_PRINCIPLES) - len(omitted)} of {len(_PRINCIPLES)}" in text
    assert f"{len(omitted)} more are not shown" in text
    assert "Read the full charter:" in text
    assert "charter.md" in text.split("Read the full charter:", 1)[1]


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_summary_content_that_is_not_shown_is_marked_incomplete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    # An authored section that also holds prose and other list styles.
    charter_md = "# Project Charter\n\n## Policy Summary\n\nAll code MUST be reviewed.\n\n- dash rule\n\n* star rule\n1. numbered rule\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    assert "dash rule" in text
    not_shown = [part for part in ("All code MUST be reviewed.", "star rule", "numbered rule") if part not in text]
    if not_shown:
        assert "INCOMPLETE" in text
        assert "charter.md" in text.split("INCOMPLETE", 1)[1]


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_starter_charter_reports_no_summary_instead_of_a_stray_bullet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    # What `charter generate` seeds in a fresh project: a title and an HTML
    # comment. Its closing "-->" used to be delivered as the bullet "- >".
    charter_md = "# Project Charter — curated companion\n\n<!--\nThis file is a hand-authored, display-only companion.\n\nEdit it freely.\n-->\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    assert "- >" not in text
    assert "No explicit policy summary section found in charter.md." in text


def _summary_lines(text: str) -> list[str]:
    """The raw (not whitespace-normalised) lines between the summary header and the next block."""
    after = text.split("Policy Summary:", 1)[1]
    return [line for line in after.splitlines()[1:] if line.strip()][:8]


def _raw_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, charter_md: str) -> str:
    """The JSON ``text`` of ``charter context``, with its line structure kept."""
    return _context_text(tmp_path, monkeypatch, charter_md, as_json=True, normalise=False)


def test_star_plus_and_numbered_items_are_items_of_their_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    charter_md = "# Project Charter\n\n## Policy Summary\n\n- dash rule\n* star rule\n+ plus rule\n1. numbered rule\n2) paren rule\n"

    lines = _summary_lines(_raw_context(tmp_path, monkeypatch, charter_md))

    assert [line.strip() for line in lines[:5]] == ["- dash rule", "- star rule", "- plus rule", "- 1. numbered rule", "- 2) paren rule"]
    assert "INCOMPLETE" not in "\n".join(lines)


def test_nested_items_keep_their_nesting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    charter_md = "# Project Charter\n\n## Policy Summary\n\n- parent rule\n  - child rule\n1. numbered rule\n"

    lines = _summary_lines(_raw_context(tmp_path, monkeypatch, charter_md))

    parent, child, numbered = lines[:3]
    assert parent.strip() == "- parent rule"
    assert child.strip() == "- child rule"
    assert len(child) - len(child.lstrip()) > len(parent) - len(parent.lstrip())
    assert numbered.strip() == "- 1. numbered rule"
    assert "INCOMPLETE" not in "\n".join(lines)


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_policy_summary_heading_at_another_level_is_the_section(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    charter_md = "# Project Charter\n\n## Governance\n\n### Policy Summary\n\n- level three rule\n\n#### Detail\n\n- detail rule\n\n### Sibling\n\n- sibling rule\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    assert "level three rule" in text
    assert "detail rule" in text
    assert "sibling rule" not in text
    assert "no 'Policy Summary' heading" not in text
    # The sub-heading inside the section is not a list item, so it is named as unshown.
    assert "INCOMPLETE" in text


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_short_excerpt_without_a_summary_section_is_marked_incomplete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, as_json: bool) -> None:
    charter_md = "# Project Charter\n\n## Principles\n\n- first\n- second\n- third\n"

    text = _context_text(tmp_path, monkeypatch, charter_md, as_json=as_json)

    assert "INCOMPLETE" in text
    assert "charter.md has no 'Policy Summary' heading. The lines above are the 3 bullet(s) found in the document." in text
    assert "Read the full charter:" in text
