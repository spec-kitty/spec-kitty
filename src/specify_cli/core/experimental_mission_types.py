"""Experimental Mission types and the notice shown where an operator picks one.

Operator ruling R3 (2026-11-29): the ``research`` and ``documentation`` Mission
types are experimental. Their workflows have known gaps (#4221, #4034, #4906),
so the CLI says so at the point of use -- ``agent mission create`` and the
mission-type ``list`` / ``info`` / ``show`` surfaces -- not only in the user
docs. This module is the one place that names the experimental set and holds
the notice text; every surface renders through :func:`experimental_notice`.
"""

from __future__ import annotations

from collections.abc import Iterable

from specify_cli.core.constants import MISSION_TYPE_DOCUMENTATION, MISSION_TYPE_RESEARCH

# Ordered so a rendered notice is deterministic; membership is the contract.
_EXPERIMENTAL_MISSION_TYPES: tuple[str, ...] = (MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION)

_EXPERIMENTAL_MISSION_TYPE_NOTICE = (
    "Experimental Mission type ({mission_types}): known workflow gaps are tracked in #4221, #4034 and #4906; prefer software-dev for work you need to accept."
)


def experimental_notice(mission_types: Iterable[str | None]) -> str | None:
    """Return the notice naming the experimental types among *mission_types*, or ``None``."""
    present = set(mission_types)
    named = [mission_type for mission_type in _EXPERIMENTAL_MISSION_TYPES if mission_type in present]
    if not named:
        return None
    return _EXPERIMENTAL_MISSION_TYPE_NOTICE.format(mission_types=", ".join(named))


__all__ = ["experimental_notice"]
