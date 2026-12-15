"""``mission_runtime`` — the canonical execution-state surface.

This umbrella package is the single, screaming home for execution-state
resolution: given a mission (and optional work package), it produces a fully
resolved, CWD-invariant :class:`MissionExecutionContext`. Consumers import **only** from
this package root; internal submodules (``context``, ``resolution``) are
import-forbidden from outside the package and enforced by
``tests/architectural/test_mission_runtime_surface.py`` (FR-005).

The public API is expressed over context objects, never over path fragments —
callers receive a resolved context and never reconstruct the mission-spec
directory from ``main_repo_root`` + the specs dir name + ``mission_slug``
themselves (FR-009).

WP02 stood up the package empty-but-registered (lean ``__all__`` over stub
symbols + layer-guard registration); WP03 relocated the hardened resolver here
and removed the old ``specify_cli.core.execution_context`` module outright (all
callers were migrated to this package root). A few historical command-oriented
names remain as compatibility attributes for first-party callers, but they are
not part of the public ``__all__`` surface.

The root surface is exactly what ``src/`` consumers outside the package import
(pinned by ``tests/architectural/test_mission_runtime_surface.py``). The
value-object internals -- the context fragments, ``MissionArtifactContext``,
``MissionArtifactHome`` / ``artifact_home_for``, and the ``ResolvedSurface`` /
``SurfaceLocations`` / ``translate_surface`` translation trio -- were demoted
off the root in mission dead-port-disposition-01M1TZVN (FR-014): nothing
outside the package imported them, so tests reach them from their defining
submodule instead of widening the public surface for test convenience.
``OwnedCheckout`` is on the root because the ``runtime`` and ``specify_cli``
layers both consume it as the validated ownership fact (ADR
2026-06-07-1; WP03 of owned-checkout-lifecycle-authority-01M3M2ZB amends it).

See ADR ``docs/adr/3.x/2026-06-07-1-execution-state-canonical-surface.md``.
"""

from __future__ import annotations

from typing import Any

from mission_runtime.context import (
    CommitTarget,
    MissionContext,
    MissionExecutionContext,
    MissionTopology,
    TopologyManifestMismatch,
    assert_topology_matches_manifest,
    classify_topology,
    is_single_branch,
    routes_through_coordination,
    unstamped_runtime_topology,
)
from mission_runtime.artifacts import (
    MissionArtifactKind,
    TopologySurface,
    is_primary_artifact_kind,
    kind_for_mission_file,
    kind_is_coordination_residue,
    mission_file_basenames_for_kind,
)

# owned-checkout-lifecycle-authority WP12 (FR-025): the one claim-commit authority
# every review path shares; on the package root because MR-1/MR-2 forbid
# submodule imports from outside the package.
from mission_runtime.claim_commit import (
    ClaimCommitUnresolved,
    StatusRef,
    claim_commit_for_wp,
    # review-context-wp-diff-01M774QF (#7578, IC-03): the general event-commit lookup the
    # review range shares with the claim-commit wrapper (one ``-S`` authority).
    commit_introducing_status_event,
)
from mission_runtime.checkout_identity import (
    CheckoutIdentityError,
    enforce_checkout_identity,
)
from mission_runtime.identity import handle_names_mission, mid8_from_slug, resolve_mid8
from mission_runtime.lifecycle_phase import consolidation_closed, open_consolidation_record_after_landing

# lane-worktree-model-hardening WP05 (ADR 2026-11-06-2/-3): the placement seam's one
# "landed" reader, shared by the status read door and the FR-061 PRIMARY placement.
from mission_runtime.landing import (
    CONSOLIDATION_RECORD_FILENAME,
    consolidation_run,
    consolidation_run_in_progress,
    consolidation_runtime_dir,
    mission_has_landed,
)
from mission_runtime.resolution import (
    ActionContextError,
    IssueMatrixRefReadError,
    PlacementSeam,
    PlanningCheckoutMissing,
    PlanningWriteRef,
    PlanningWriteRefUnavailable,
    coord_read_dir_for,
    declared_read_surface,
    default_mission_primary_ref,
    default_mission_rule_applies,
    explicit_planning_rule_applies,
    planning_checkout_missing_message,
    mission_context_for,
    placement_seam,
    planning_write_ref,
    read_dir_for,
    resolve_action_context,
    assert_consolidated_write_checkout,
    resolve_artifact_surface,
    resolve_create_time_write_target,
    resolve_placement_only,
    resolve_single_branch_write_ref,
    resolve_topology,
    single_branch_write_ref,
)

# owned-checkout-lifecycle-authority WP01 (FR-001/C-003): the validated ownership
# fact that every owned read/write consumes, exported here because runtime and
# specify_cli layers may only import it from the package root (MR-1/MR-2).
from mission_runtime.owned_checkout import (
    OwnedCheckout,
    OwnedRefusalCode,
)
from mission_runtime.issue_matrix_partition import resolve_issue_matrix_partition
from mission_runtime.mission_resolver_port import MissionResolver

# The refusals the seam's callers catch (``refusals.py``); with ``ActionContextError``
# they are the vocabulary consumers import from this root.
from mission_runtime.refusals import (
    CLAIM_ON_CONSOLIDATED_MISSION,
    CONSOLIDATED_CHECKOUT_MISMATCH,
    ClosedPhaseWriteRefused,
    MissionSelectorAmbiguous,
    StatusReadPathNotFound,
)
from mission_runtime.read_dir_degrade import (
    ReadDegradeStrategy,
    ReadDirDecision,
    resolve_read_dir_or_degrade,
)
from mission_runtime.write_target_degrade import (
    assert_coord_write_materialized,
    resolve_write_target_or_degrade,
)

# coord-artifact-single-home-01M3V4BE WP03 (FR-003a/FR-004): the write-location
# accessor's value objects. MR-1/MR-2 forbid submodule imports, so both live on
# the package root -- ``specify_cli.coordination.coord_seed`` (and WP04's
# ``PlacementSeam.write_dir``) import them from here only.
from mission_runtime.write_location import (
    Establishment,
    SeedReport,
    WriteLocation,
)

# #5287: the one remote-only branch remedy, shared by the coordination refusals,
# the doctor and the status read door (MR-1/MR-2: consumers import it from here).
from mission_runtime.coord_remedy import (
    coordination_doctor_command,
    remote_only_branch,
    remote_only_steps,
)

__all__ = [
    "ActionContextError",
    # #8231: the refusal code of implement's claim on a coordination Mission whose consolidation has closed.
    "CLAIM_ON_CONSOLIDATED_MISSION",
    # #8149: the refusal code of a closed-phase write from a checkout that does not carry the landing.
    "CONSOLIDATED_CHECKOUT_MISMATCH",
    # #8149: consolidate's runtime-record file name; its one home is ``landing.py``.
    "CONSOLIDATION_RECORD_FILENAME",
    "CheckoutIdentityError",
    "ClaimCommitUnresolved",
    # ``refusals.py`` (#8149): a closed Mission's coordination write cannot land in the invoking checkout.
    "ClosedPhaseWriteRefused",
    "CommitTarget",
    # coord-artifact-single-home-01M3V4BE WP03: the write-location accessor's
    # ``Establishment`` outcome enum (``write_location.py``).
    "Establishment",
    # #5222 (F2): promoted onto the package root so review/doctor consumers of
    # ``read_issue_matrix_ref_content`` (via ``resolve_issue_matrix_partition``)
    # can catch it by type instead of a bare ``Exception`` -- it was reachable
    # only via the import-forbidden ``mission_runtime.resolution`` submodule
    # before (MR-1/MR-2).
    "IssueMatrixRefReadError",
    "MissionArtifactKind",
    "MissionContext",
    "MissionExecutionContext",
    "MissionResolver",
    # ``refusals.py``: a handle that matches more than one Mission.
    "MissionSelectorAmbiguous",
    "MissionTopology",
    "OwnedCheckout",
    "OwnedRefusalCode",
    "PlacementSeam",
    # #7860: the planning lane's write branch and its typed refusals.
    "PlanningCheckoutMissing",
    "PlanningWriteRef",
    "PlanningWriteRefUnavailable",
    "ReadDegradeStrategy",
    "ReadDirDecision",
    # coord-artifact-single-home-01M3V4BE WP03: the seed-operation result value
    # object (``write_location.py``) -- referenced by ``WriteLocation.seed``.
    "SeedReport",
    # ``refusals.py``: no surface carries the requested Mission directory.
    "StatusReadPathNotFound",
    # #7578 (IC-03): the ref-sourced status surface of ``commit_introducing_status_event``.
    "StatusRef",
    "TopologyManifestMismatch",
    "TopologySurface",
    # coord-artifact-single-home-01M3V4BE WP03: the write-location accessor's
    # result value object (``write_location.py``) -- the public face of
    # ``establish_coord_write_location`` / the future ``PlacementSeam.write_dir``.
    "WriteLocation",
    "assert_consolidated_write_checkout",
    "assert_coord_write_materialized",
    "assert_topology_matches_manifest",
    # owned-checkout-lifecycle-authority WP07 review cycle 2 MEDIUM: the ONE
    # canonical "does this legacy bare root name the same checkout as this
    # validated fact" predicate -- see its own docstring in owned_checkout.py.
    "claim_commit_for_wp",
    "classify_topology",
    # #7578 (IC-03): the general event-commit lookup (``claim_commit.py``).
    "commit_introducing_status_event",
    # #8149: the one home of consolidate's runtime-record layout (the lifecycle-phase probe and
    # ``specify_cli.consolidation.workspace`` both read it).
    # #8149: marks a consolidate run as consolidation's open window for the phase probe.
    # #8231: whether consolidation has closed, for callers that may not import ``LifecyclePhase``.
    "consolidation_closed",
    "consolidation_run",
    "consolidation_run_in_progress",
    "consolidation_runtime_dir",
    "coord_read_dir_for",
    "coordination_doctor_command",
    "declared_read_surface",
    # #7578 (H1): the pure PRIMARY write-ref rule of a default Mission (FR-061), read by the review range.
    "default_mission_primary_ref",
    # #7860 (C-004): the one FR-061 predicate, shared by every reader of the default-Mission rule.
    "default_mission_rule_applies",
    "enforce_checkout_identity",
    "explicit_planning_rule_applies",
    "handle_names_mission",
    "is_primary_artifact_kind",
    # owned-ssot-3862 item A: the SINGLE enum-based single_branch predicate the
    # owned-placement arms and the owned checkout preflight dispose against.
    "is_single_branch",
    "kind_for_mission_file",
    "kind_is_coordination_residue",
    "mid8_from_slug",
    "mission_context_for",
    # The kind -> basenames inversion of the basename->kind classifier; the ONE
    # derivation ``surface_resolver`` and finalize's COORD dirt probe share.
    "mission_file_basenames_for_kind",
    "mission_has_landed",
    # #8149: a landed Mission whose consolidation record was left open (the write entry points warn).
    "open_consolidation_record_after_landing",
    "placement_seam",
    "planning_checkout_missing_message",
    # #7860: one write-branch rule for the planning lane (workspace, claim base, evidence window).
    "planning_write_ref",
    # settled-placement-surface (#7595): the PRIMARY-metadata reader the core
    # target-branch helpers use (not PlacementSeam.read_dir, which recurses via
    # resolve_lifecycle_phase); they may only import it from the package root.
    "read_dir_for",
    "remote_only_branch",
    "remote_only_steps",
    "resolve_action_context",
    "resolve_artifact_surface",
    "resolve_create_time_write_target",
    # issue-matrix-partition-integrity (#5171/#4943): the single two-partition
    # split every issue-matrix gate consumes.
    "resolve_issue_matrix_partition",
    "resolve_mid8",
    "resolve_placement_only",
    "resolve_read_dir_or_degrade",
    "resolve_single_branch_write_ref",
    "resolve_topology",
    "resolve_write_target_or_degrade",
    "routes_through_coordination",
    "single_branch_write_ref",
    "unstamped_runtime_topology",
]

_COMPAT_ATTRS = frozenset(
    {
        "ActionName",
        "ACTION_NAMES",
        "_resolve_mission_slug",
    }
)


def __getattr__(name: str) -> Any:
    """Resolve historical first-party names without widening ``__all__``."""
    if name not in _COMPAT_ATTRS:
        raise AttributeError(name)
    from mission_runtime import resolution

    return getattr(resolution, name)
