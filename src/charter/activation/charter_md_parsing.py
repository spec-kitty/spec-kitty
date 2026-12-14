"""``charter.md`` prose parsing helpers (WP04 T020, #2532).

Relocated verbatim from ``charter.activation.context`` (single-owner, no-net-growth for
that file). Pure text-parsing over the ``charter.md`` content string — no
governance-decision logic lives here (see
``tests/charter/test_context_display_charter_md.py``'s ``INV-3`` static
proof: functions that decide *which* directives/tactics/paradigms apply must
never reference this prose-parsing surface).
"""

from __future__ import annotations

from dataclasses import dataclass

# ``_find_section_start`` de-exported after the context.py re-export shim
# retirement (doctrine-built-in-seam-consolidation WP06): it has no external
# ``src/`` importer left. It stays a module-internal helper used by
# ``_extract_policy_summary`` below.
__all__ = [
    "PolicySummary",
    "_extract_policy_summary",
]

_POLICY_SUMMARY_HEADING = "## Policy Summary"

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

    ``items`` holds every ``-`` bullet of the ``## Policy Summary`` section
    (``from_section`` true), or a bounded excerpt of the document's bullets when
    the charter has no such section. ``omitted`` counts the bullets the excerpt
    leaves out; it is always 0 for an authored section. ``unshown_lines`` counts
    the section's lines that belong to no ``-`` bullet (prose, other list styles,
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
    start = _find_section_start(lines, _POLICY_SUMMARY_HEADING)

    if start is None:
        # Fallback: an excerpt of the document's bullets, marked as such.
        bullets, _ = _collect_bullets(lines, stop_at_section=False)
        kept = bullets[:_FALLBACK_BULLET_LIMIT]
        return PolicySummary(items=tuple(kept), omitted=len(bullets) - len(kept), from_section=False)

    bullets, unshown = _collect_bullets(lines[start + 1 :], stop_at_section=True)
    return PolicySummary(items=tuple(bullets), unshown_lines=unshown)


_BULLET, _CONTINUATION, _RULE, _SECTION_END, _OTHER = range(5)


def _classify(line: str, *, in_fence: bool, open_bullet: bool, after_blank: bool) -> int:
    """Say what a non-blank line is to the bullet scan."""
    stripped = line.strip()
    indented = line[0] in " \t"
    if not in_fence:
        if stripped.startswith("## ") and not indented:
            return _SECTION_END
        if stripped == "-" or stripped.startswith("- "):
            return _BULLET
        if len(stripped) >= 3 and set(stripped) == {"-"}:
            return _RULE
        if stripped.startswith("#") and not indented:
            return _OTHER
    if open_bullet and (indented or not after_blank):
        return _CONTINUATION
    return _OTHER


def _collect_bullets(lines: list[str], *, stop_at_section: bool) -> tuple[list[str], int]:
    """Collect ``-`` bullets joined with their continuation lines, and count the rest.

    A continuation line is a non-bullet line that directly follows its bullet,
    or an indented one after a blank line. With ``stop_at_section`` the scan
    ends at the next ``## `` heading outside a code fence. The second value
    counts the non-blank lines that ended up in no bullet (horizontal rules
    and empty bullets aside), so a caller can say they were not delivered.
    """
    bullets: list[str] = []
    unshown = 0
    open_bullet = in_fence = after_blank = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            after_blank = True
            continue
        kind = _classify(line, in_fence=in_fence, open_bullet=open_bullet, after_blank=after_blank)
        if kind == _SECTION_END and stop_at_section:
            break
        if stripped.startswith("```"):
            in_fence = not in_fence
        if kind == _BULLET:
            item = stripped[1:].strip()
            open_bullet = bool(item)
            if item:
                bullets.append(item)
        elif kind == _CONTINUATION:
            bullets[-1] = f"{bullets[-1]} {stripped}"
        else:
            open_bullet = False
            unshown += kind != _RULE
        after_blank = False
    return bullets, unshown


def _find_section_start(lines: list[str], heading: str) -> int | None:
    for index, line in enumerate(lines):
        if line.strip() == heading:
            return index
    return None
