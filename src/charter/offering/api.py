"""Curated public surface of the charter offering (FR-001).

This module is the **single, enumerable manifest** of charter offering symbols that are
consumable from outside ``charter.offering``. A maintainer can read one file,
``charter/offering/api.py``, and see the complete public contract; the disposition-coupling
and no-leak gates (``tests/architectural/test_charter_offering_public_surface.py``) keep
this ``__all__`` from silently drifting off the WP01 census.

It is core's seam for offering reads: those reads cut over to the ``spec-kitty-charter``
service behind this module (ADR ``2026-10-03-1``), and the Python offering is replaced in
place.

History: the module was first written as the export list of a standalone
``spec-kitty-doctrine`` wheel. That wheel was never built; its manifest, build hook and
closure test (``test_doctrine_wheel_closure.py``) were deleted
(charter-code-topology-01M152G1, S5), and the wheel split was closed as not planned
(#3101; ADR ``2026-08-02-1``, Amendment 2026-12-13).
``test_charter_offering_public_surface.py`` is the live gate for this module's shape
(importable, sorted, disposition-coupled, facade-routed); it does not pin the exact symbol
set as a frozen literal.

Layering invariant (C-001)
--------------------------
``charter/offering/api.py`` exists **for the charter facades**, not as a runtime door. The
sanctioned reach stays ``runtime → charter.* facade → charter.offering``.
Runtime code under ``src/specify_cli/`` must NOT ``from charter.offering.api import …``
directly; the charter facades (WP03) re-export these symbols *by object identity*
and are the only sanctioned importers (see the offering reach-through boundary gate
``tests/architectural/test_runtime_charter_doctrine_boundary.py``).

Disposition provenance
----------------------
Every symbol below is tagged ``PUBLIC`` in the authoritative disposition manifest
``tests/architectural/test_doctrine_census.py::DISPOSITION`` (WP01). ``FACADE-ONLY``
paths (fronted by a charter facade but *not* part of the public contract)
and ``INTERNAL`` paths are deliberately absent — the negative guard
``tests/architectural/test_charter_offering_public_surface.py`` asserts that absence.

Contract kind (C-003)
---------------------
This is an in-process Python contract today (it ships and is versioned with ``spec-kitty-cli``), and
its types are **transitional**: the seam's return types become DTOs generated from the
spec-kitty-charter OpenAPI contract (spec-kitty-charter ADR-0004, tracked in core by #6218).
The hand-written types this module exports are recorded symbol by symbol — with today's type
and the generated-DTO direction — in the frozen census at
``tests/architectural/charter_offering_public_surface.yaml``. Read that census before binding
a consumer to a type here; it is the record of what is expected to change.
"""

from __future__ import annotations

# ArtifactKind / slug_for — the artifact-kind taxonomy enum and its
# slug-derivation helper (also fronted by charter.drg). PUBLIC per
# DISPOSITION["charter.offering.artifact_kinds"].
from charter.offering.artifact_kinds import ArtifactKind, slug_for

# Asset resolution surface — repository, sidecar manifest model, and the typed
# (fail-closed) error hierarchy a consumer catches. PUBLIC per
# DISPOSITION["charter.offering.assets.repository"] / ["charter.offering.assets.models"].
from charter.offering.assets.models import AssetManifest
from charter.offering.assets.repository import (
    AssetNotFoundError,
    AssetPathEscapeError,
    AssetRepository,
    AssetResolutionError,
)

# Public language vocabulary: the token list only (#6541). The catalog records, family
# data and family expansion stay internal (FR-008). PUBLIC per
# DISPOSITION["charter.offering.shared.language_catalog"].
from charter.offering.shared.language_catalog import LANGUAGE_TOKENS

# Model→task-type routing surface — the deterministic evaluator/loader callables
# plus their result types. PUBLIC per DISPOSITION["charter.offering.model_task_routing"]
# (the spec's "true gap" #1: evaluator / loader / RoutingRecommendation).
from charter.offering.model_task_routing.evaluator import RoutingRecommendation, evaluate
from charter.offering.model_task_routing.loader import CatalogLoadResult, load

#: The complete, curated charter offering public surface: the set the charter facades
#: re-export. Keep it sorted and explicit;
#: every entry MUST carry a disposition of ``PUBLIC`` in the WP01 census manifest.
__all__ = [
    "ArtifactKind",
    "AssetManifest",
    "AssetNotFoundError",
    "AssetPathEscapeError",
    "AssetRepository",
    "AssetResolutionError",
    "CatalogLoadResult",
    "LANGUAGE_TOKENS",
    "RoutingRecommendation",
    "evaluate",
    "load",
    "slug_for",
]
