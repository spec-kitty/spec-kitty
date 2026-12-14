"""``charter.md`` prose parsing helpers (WP04 T020, #2532).

Relocated verbatim from ``charter.activation.context`` (single-owner, no-net-growth for
that file). Pure text-parsing over the ``charter.md`` content string — no
governance-decision logic lives here (see
``tests/charter/test_context_display_charter_md.py``'s ``INV-3`` static
proof: functions that decide *which* directives/tactics/paradigms apply must
never reference this prose-parsing surface).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ``_find_section_start`` de-exported after the context.py re-export shim
# retirement (doctrine-built-in-seam-consolidation WP06): it has no external
# ``src/`` importer left. It stays a module-internal helper used by
# ``_extract_policy_summary`` below.
__all__ = [
    "PolicySummary",
    "_extract_policy_summary",
]

_POLICY_SUMMARY_TITLE = "Policy Summary"

# The bound applies ONLY to the no-section fallback. Without a
# ``## Policy Summary`` section there is no authored summary: the bullets are
# whatever list items the document happens to contain, in document order, so
# delivering all of them would paste an arbitrary share of charter.md into every
# context load. A bounded excerpt is kept, and ``PolicySummary`` records that it
# is an excerpt and how many bullets it leaves out, so the renderer says so
# (#7908). An authored section is never bounded.
_FALLBACK_BULLET_LIMIT = 8


@dataclass(frozen=True)
class PolicySummary:
    """The policy bullets delivered to an agent, and what they leave out.

    ``items`` holds every list item of the ``Policy Summary`` section (a
    heading of any level; nested items keep their indentation and marker)
    (``from_section`` true), or a bounded excerpt of the document's bullets when
    the charter has no such section. ``omitted`` counts the bullets the excerpt
    leaves out; it is always 0 for an authored section. ``unshown_lines`` counts
    the section's lines that belong to no list item (prose, tables,
    sub-headings); it is only counted for an authored section.
    """

    items: tuple[str, ...] = ()
    omitted: int = 0
    from_section: bool = True
    unshown_lines: int = 0

    @property
    def complete(self) -> bool:
        """True when ``items`` is everything the authored section says."""
        return self.from_section and not self.omitted and not self.unshown_lines


def _extract_policy_summary(content: str) -> PolicySummary:
    lines = content.splitlines()
    found = _find_section_start(lines, _POLICY_SUMMARY_TITLE)

    if found is None:
        # Fallback: an excerpt of the document's list items, marked as such.
        bullets, _ = _collect_bullets(lines)
        kept = bullets[:_FALLBACK_BULLET_LIMIT]
        return PolicySummary(items=tuple(kept), omitted=len(bullets) - len(kept), from_section=False)

    start, level = found
    bullets, unshown = _collect_bullets(lines[start + 1 :], section_level=level)
    return PolicySummary(items=tuple(bullets), unshown_lines=unshown)


_ITEM, _CONTINUATION, _RULE, _SECTION_END, _OTHER = range(5)

# A list item: ``-``, ``*`` or ``+`` bullets and ``N.`` / ``N)`` numbered items.
_ITEM_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<marker>[-*+]|\d{1,9}[.)])(?:[ \t]+(?P<text>.*))?$")
_HEADING_RE = re.compile(r"^(?P<hashes>#{1,6})(?:[ \t]+(?P<title>.*?))?[ \t#]*$")
# An item indented this far or more is nested under the item above it.
_NESTED_INDENT = 2


def _heading_level(line: str, title: str | None = None) -> int | None:
    """The level of an unindented ATX heading (optionally with *title*), else None."""
    match = _HEADING_RE.match(line.rstrip())
    if match is None or (title is not None and (match["title"] or "").strip() != title):
        return None
    return len(match["hashes"])


def _item_text(line: str) -> str | None:
    """The delivered text of a list item line, or None when it is no list item.

    Top-level bullets lose their marker; numbered items keep their number. A
    nested item keeps its original indentation and marker, so the nesting stays
    visible. An empty item yields an empty string.
    """
    match = _ITEM_RE.match(line.expandtabs(4))
    if match is None:
        return None
    text = (match["text"] or "").strip()
    if not text:
        return ""
    marker = match["marker"]
    if len(match["indent"]) >= _NESTED_INDENT:
        return f"{match['indent']}{marker} {text}"
    return text if marker in "-*+" else f"{marker} {text}"


def _classify(line: str, *, in_fence: bool, open_item: bool, after_blank: bool, section_level: int) -> int:
    """Say what a non-blank line is to the list scan."""
    stripped = line.strip()
    indented = line[0] in " \t"
    if not in_fence:
        level = None if indented else _heading_level(line)
        if level is not None:
            return _SECTION_END if level <= section_level else _OTHER
        if len(stripped) >= 3 and set(stripped) <= {"-", "*", " "} and len(set(stripped) - {" "}) == 1:
            return _RULE
        if _item_text(line) is not None:
            return _ITEM
    if open_item and (indented or not after_blank):
        return _CONTINUATION
    return _OTHER


def _collect_bullets(lines: list[str], *, section_level: int = 0) -> tuple[list[str], int]:
    """Collect list items joined with their continuation lines, and count the rest.

    A continuation line is a non-item line that directly follows its item, or
    an indented one after a blank line. With a ``section_level`` above 0 the
    scan ends at the next heading of that level or higher outside a code
    fence. The second value counts the non-blank lines that ended up in no
    item (horizontal rules and empty items aside), so a caller can say they
    were not delivered.
    """
    bullets: list[str] = []
    unshown = 0
    open_item = in_fence = after_blank = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            after_blank = True
            continue
        kind = _classify(line, in_fence=in_fence, open_item=open_item, after_blank=after_blank, section_level=section_level)
        if kind == _SECTION_END:
            break
        if stripped.startswith("```"):
            in_fence = not in_fence
        if kind == _ITEM:
            item = _item_text(line) or ""
            open_item = bool(item)
            if item:
                bullets.append(item)
        elif kind == _CONTINUATION:
            bullets[-1] = f"{bullets[-1]} {stripped}"
        else:
            open_item = False
            unshown += kind != _RULE
        after_blank = False
    return bullets, unshown


def _find_section_start(lines: list[str], title: str) -> tuple[int, int] | None:
    """The index and level of the first heading (any level 1-6) named *title*."""
    for index, line in enumerate(lines):
        level = _heading_level(line, title)
        if level is not None:
            return index, level
    return None
