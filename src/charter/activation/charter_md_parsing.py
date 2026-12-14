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
    """The policy bullets delivered to an agent, and whether they are complete.

    ``items`` holds every bullet of the ``## Policy Summary`` section
    (``from_section`` true), or a bounded excerpt of the document's bullets when
    the charter has no such section. ``omitted`` counts the bullets the excerpt
    leaves out; it is always 0 for an authored section.
    """

    items: tuple[str, ...] = ()
    omitted: int = 0
    from_section: bool = True


def _extract_policy_summary(content: str) -> PolicySummary:
    lines = content.splitlines()
    start = _find_section_start(lines, _POLICY_SUMMARY_HEADING)

    if start is None:
        # Fallback: an excerpt of the document's bullets, marked as such.
        bullets = _collect_bullets(lines, stop_at_section=False)
        kept = bullets[:_FALLBACK_BULLET_LIMIT]
        return PolicySummary(items=tuple(kept), omitted=len(bullets) - len(kept), from_section=False)

    return PolicySummary(items=tuple(_collect_bullets(lines[start + 1 :], stop_at_section=True)))


def _is_bullet_closer(stripped: str) -> bool:
    """A heading or a horizontal rule: it ends the open bullet and is no bullet itself."""
    return stripped.startswith("#") or (len(stripped) >= 3 and set(stripped) == {"-"})


def _collect_bullets(lines: list[str], *, stop_at_section: bool) -> list[str]:
    """Collect ``-`` bullets, each joined with its continuation lines.

    A continuation line is a non-bullet line that directly follows its bullet,
    or an indented one after a blank line. With ``stop_at_section`` the scan
    ends at the next ``## `` heading.
    """
    bullets: list[str] = []
    open_bullet = False
    after_blank = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            after_blank = True
            continue
        if stop_at_section and stripped.startswith("## "):
            break
        if _is_bullet_closer(stripped):
            open_bullet = False
        elif stripped.startswith("-"):
            item = stripped.lstrip("- ").strip()
            open_bullet = bool(item)
            if item:
                bullets.append(item)
        elif open_bullet and (not after_blank or line[0] in " \t"):
            bullets[-1] = f"{bullets[-1]} {stripped}"
        else:
            open_bullet = False
        after_blank = False
    return bullets


def _find_section_start(lines: list[str], heading: str) -> int | None:
    for index, line in enumerate(lines):
        if line.strip() == heading:
            return index
    return None
