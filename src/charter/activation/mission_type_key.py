"""Single boundary-safe mission-type key canonicalizer (WP-CANON, FR-012).

This module is the canonicalizer for the mission-type key that the ``charter``
layer and the ``specify_cli`` governance readers consume. One reader does not
import it: ``specify_cli.mission_metadata`` reads the persisted field itself,
because ``specify_cli.status`` imports that module and must not load the
activation layer. ``tests/architectural/test_mission_type_reader_invariants.py``
holds that reader to this module's answer. It lives in ``charter/`` because
the layer rule permits ``specify_cli -> charter`` but forbids the reverse
(C-001, ``tests/architectural/test_layer_rules.py``): placing it here lets both
layers import it without either crossing the boundary the wrong way.

The canonicalizer is deliberately **pure and minimal**:

* no I/O — it operates on an already-read raw string, never a path or file;
* **no baked-in default** — a typeless / absent value maps to ``None`` so that
  callers can degrade neutrally (FR-003a) instead of silently loading the
  ``software-dev`` governance profile (FR-001, FR-012);
* strip-only normalization — it does not lowercase or otherwise rewrite the
  identifier, preserving existing exact-match semantics (NFR-001).
"""

from __future__ import annotations

from typing import Any

__all__ = ["canonical_mission_type_key", "read_mission_type"]


def canonical_mission_type_key(raw: str | None) -> str | None:
    """Return the canonical mission-type key for a raw metadata value.

    Args:
        raw: The raw mission-type string as read from mission metadata (e.g. the
            ``mission_type`` or legacy ``mission`` field of ``meta.json``), or
            ``None`` when the field is absent.

    Returns:
        The whitespace-stripped canonical key, or ``None`` when the input is
        absent or blank. ``None`` is the *neutral / typeless* result — callers
        MUST treat it as "no mission type" and degrade accordingly (FR-003a);
        this function never substitutes a ``software-dev`` (or any) default.

    Examples:
        >>> canonical_mission_type_key("  research  ")
        'research'
        >>> canonical_mission_type_key("") is None
        True
        >>> canonical_mission_type_key(None) is None
        True
    """
    if raw is None:
        return None
    key = raw.strip()
    return key or None


def read_mission_type(meta: dict[str, Any]) -> str | None:
    """Return the canonical mission-type key recorded in a ``meta.json`` dict.

    This is the runtime-neutral reader that the in-scope mission-type readers
    delegate to, ``specify_cli.mission_metadata`` excepted (see the module docstring) (rc3 M5, FR-001). It reads **only** the canonical
    ``mission_type`` field — the legacy ``mission`` field is deliberately NOT
    consulted (FR-002, operator ruling 2026-08-20: legacy ``{"mission": …}``
    resolution is retired; a legacy-only mission must be backfilled via
    ``spec-kitty migrate backfill-mission-type`` before it resolves again).

    The field value is routed through :func:`canonical_mission_type_key`, so a
    typeless / absent / blank / non-string value maps to ``None`` (the neutral
    result) — it is NEVER substituted with a ``software-dev`` (or any) default
    (FR-003).

    Args:
        meta: An already-read ``meta.json`` mapping (dict-in — file I/O stays
            with each caller, FR-001 design decision #1). A non-mapping is not
            accepted here; callers guard the load.

    Returns:
        The canonical mission-type key, or ``None`` when the mission is typeless
        (absent / blank ``mission_type``, or a non-string value).

    Examples:
        >>> read_mission_type({"mission_type": "research"})
        'research'
        >>> read_mission_type({"mission_type": "  software-dev  "})
        'software-dev'
        >>> read_mission_type({"mission": "software-dev"}) is None  # legacy retired
        True
        >>> read_mission_type({}) is None
        True
    """
    raw = meta.get("mission_type")
    return canonical_mission_type_key(raw if isinstance(raw, str) else None)
