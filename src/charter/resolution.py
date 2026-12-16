"""Charter-layer facade for resolution-tier types from ``charter.offering.resolver``.

The runtime → charter → charter.offering boundary (ADR 2026-03-27-1, tightened by
mission ``charter-mediated-doctrine-selection-01KRTZCA``) requires runtime
modules under ``src/specify_cli/`` to reach charter offering artifacts only through
charter facades. ``ResolutionResult`` and ``ResolutionTier`` are re-exported
here as **pure re-exports** (object identity preserved). No behaviour, no
wrappers, no type aliases.

The canonical repo-root resolver that used to live here is an operational
primitive and now lives in :mod:`kernel.repo_root`.
"""
from __future__ import annotations

# Charter facade re-exports for charter.offering.resolver — see mission
# charter-mediated-doctrine-selection-01KRTZCA, contract
# contracts/charter-facade-modules.md.
from charter.offering.resolver import (
    ResolutionResult,
    ResolutionTier,
    asset_tier_candidates,
    mission_config_tier_candidates,
)

__all__ = [
    "ResolutionResult",
    "ResolutionTier",
    "asset_tier_candidates",
    "mission_config_tier_candidates",
]
