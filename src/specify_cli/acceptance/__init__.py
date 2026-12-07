#!/usr/bin/env python3
"""Acceptance workflow utilities for Spec Kitty missions."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from kernel.clock import now_utc_stamp
from kernel.git import StatusEntry
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from charter.encoding_recovery import recover as _recover_encoding
from kernel.paths import to_posix
from specify_cli.core.agent_config import get_auto_commit_default
from specify_cli.core.paths import read_target_branch_from_meta
from specify_cli.decisions.models import DecisionStatus
from specify_cli.decisions.store import load_index
from specify_cli.mission import Mission, MissionError, get_mission_for_feature
from specify_cli.mission_metadata import locked_update_meta, record_acceptance, resolve_mission_identity
from specify_cli.status import CanonicalStatusNotFoundError
from specify_cli.status import EVENTS_FILENAME, SNAPSHOT_FILENAME, StoreError

from specify_cli.task_utils import (
    LANES,
    WorkPackage,
    get_lane_from_frontmatter,
    git_status_entries,
    run_git,
    split_frontmatter,
)
from specify_cli.task_utils.support import TaskCliError
from specify_cli.lanes.persistence import CorruptLanesError
from specify_cli.runtime.resolver import resolve_configured_artifact_name
from specify_cli.upgrade.pre30_guard import check_pre30_layout
from specify_cli.validators.paths import normalize_path_token

# WP04 (coord-authority-trio-degod-01KX7094) split: pure lane-gate checks live
# in ``gates_core`` (T022), pure WP-summary/path-convention helpers live
# in ``summary_core`` (T021). Bare re-export shims, NOT added to ``__all__`` (T025) —
# ``accept.py`` and the WP01 characterization suite keep importing these names
# straight off ``specify_cli.acceptance``; only ``collect_feature_summary`` /
# ``perform_acceptance`` (the executor) and the already-public ``WorkPackageState``
# are load-bearing package exports.
from .gates_core import (
    PLANNING_ARTIFACT_ONLY_SKIP_REASON,
    AcceptanceCheckDiagnostic,
    LaneGateOutcome,
    _check_lane_gates,
    _find_unchecked_tasks,
    _normalized_unchecked_tasks,
)
from .summary_core import (
    WorkPackageState,
    _build_recommended_fix_order,
    build_canceled_wp_report,
    build_warnings,
    build_work_package_state,
    evaluate_path_conventions,
)

if TYPE_CHECKING:
    from mission_runtime import OwnedCheckout
    from specify_cli.coordination.commit_router import CommitRouterResult
    from specify_cli.consolidation.lane_cleanup import LaneCleanupReport
    from specify_cli.workspace.process_probe import ProcessProbeResult
from specify_cli.status_lanes import has_operator_provenance, is_acceptable_ending

logger = logging.getLogger(__name__)

AcceptanceMode = str  # Expected values: "pr", "local", "checklist"

# FR-004 (#2709): canonical acceptance/VCS provenance field shapes reconciled by
# the ``meta.json`` squash merge driver. These are the target-authoritative scalar
# keys ``record_acceptance``/``set_vcs_lock`` (``mission_metadata``) stamp; the
# squash driver overlays the target-branch (accepted-newer) value for each, while
# ``ACCEPTANCE_HISTORY_FIELD`` is unioned (append-only) across both sides. Kept here
# as the single canonical field-shape source (DIRECTIVE_044) so the driver never
# re-hardcodes the key list.
ACCEPTANCE_HISTORY_FIELD = "acceptance_history"
ACCEPTANCE_PROVENANCE_FIELDS: tuple[str, ...] = (
    "accepted_at",
    "accepted_by",
    "accepted_from_commit",
    "acceptance_mode",
    "accept_commit",
    "vcs",
    "vcs_locked_at",
)

# FR-009/FR-010 (#3599): the accept triple is sourced from the per-type
# expected-artifacts.yaml path_pattern authority, not hardcoded literals --
# byte-compatible with the prior "spec.md"/"plan.md"/"tasks.md" literals for
# software-dev (NFR-003). See
# tests/specify_cli/runtime/test_configured_artifact_name.py.
#
# #3622: resolved lazily (call-time, not import-time) so a malformed built-in
# expected-artifacts.yaml raises at point-of-use rather than on
# `import specify_cli.acceptance`. ``SPEC_FILE``/``PLAN_FILE``/``TASKS_FILE``/
# ``PRIMARY_ARTIFACT_FILES`` stay readable as module attributes (module
# __getattr__ below) for the existing ``from specify_cli.acceptance import
# SPEC_FILE`` style API; in-module call sites use the ``_spec_file()`` etc.
# functions directly since bare-name global lookups don't route through
# module __getattr__.
QUICKSTART_FILE = "quickstart.md"
DATA_MODEL_FILE = "data-model.md"
RESEARCH_FILE = "research.md"


def _spec_file() -> str:
    value: str = resolve_configured_artifact_name("input.spec.main")
    return value


def _plan_file() -> str:
    value: str = resolve_configured_artifact_name("output.plan.main")
    return value


def _tasks_file() -> str:
    value: str = resolve_configured_artifact_name("output.tasks.list")
    return value


def _primary_artifact_files() -> tuple[str, str, str, str, str, str]:
    return (
        _spec_file(),
        _plan_file(),
        QUICKSTART_FILE,
        _tasks_file(),
        RESEARCH_FILE,
        DATA_MODEL_FILE,
    )


def __getattr__(name: str) -> str | tuple[str, str, str, str, str, str]:
    if name == "SPEC_FILE":
        return _spec_file()
    if name == "PLAN_FILE":
        return _plan_file()
    if name == "TASKS_FILE":
        return _tasks_file()
    if name == "PRIMARY_ARTIFACT_FILES":
        return _primary_artifact_files()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_DECISION_ID_MARKER = "decision_id:"
# WP02 (mission-completion-terminal-state): the former ``_ACCEPTED_READY_LANES``
# module constant is retired onto the single acceptable-ending authority
# (``specify_cli.status_lanes.is_acceptable_ending``, FR-005 / directive 044).

_LEGACY_NOT_DONE_LANES = ("planned", "claimed", "doing", "in_progress", "for_review")
# The ``canceled`` hint (FR-003) names the WP and states that operator-authored
# cancellation provenance is required — a synthetic cancellation (``--force``
# with no operator ``--note``) cannot be used to skip work silently. The trailing
# "reopen or replace it … approved or done" guidance is retained so the message
# stays actionable for an operator who did not mean to cancel.
_ACTIONABLE_LANE_BLOCKER_HINTS = {
    "in_review": "review is still in progress; complete the review and move the work package to approved or done",
    "blocked": "work package is blocked; resolve the blocker and move the work package to approved or done",
    "canceled": (
        "work package is canceled; operator-authored cancellation provenance required — reopen or replace it, then move the work package to approved or done"
    ),
}


def _is_accept_pipeline_own_write(path: str, *, mission_slug: str) -> bool:
    """True when *path* is one of the accept pipeline's own convergence writes.

    Retires the former accept-owned-paths filename frozenset (IC-07g / R-014)
    onto the shared :func:`mission_runtime.kind_for_mission_file` owner
    classifier. The accept pipeline itself writes exactly two mission-artifact
    files — ``acceptance-matrix.json`` (the ``ACCEPTANCE_MATRIX`` kind, written
    by ``_check_lane_gates`` when ``mutate_matrix=True``) and ``status.json``
    (the daemon-materialized view) — and must ignore its own writes,
    UNCONDITIONALLY (every topology, not only under coordination), for the
    accept ∘ accept convergence guarantee to hold (#1883).

    ``status.json`` is deliberately matched by its OWN basename, not by the
    coarse ``STATUS_STATE`` kind: that kind also carries ``status.events.jsonl``
    (the append-only lane-state log, ``mission_runtime/artifacts.py``'s
    ``_MISSION_FILE_KIND_BY_BASENAME``). The accept pipeline only *reads*
    ``status.events.jsonl`` — it never appends to it (the writer is
    ``status/store.py`` via ``move-task`` / ``mark-status``) — so it is NOT an
    accept-pipeline own-write, and a dirty one is real, uncommitted lane-state
    the accept gate must still block (review-cycle-1 BLOCKER 1; the retired
    accept-owned-paths filename set never contained it either). Matching the
    coarse kind here would silently widen the exemption past what was ever
    excluded and reintroduce exactly the false pass this retirement must not
    make (C6).

    Also deliberately NOT the wider ``is_toolchain_generated_churn`` union:
    that union's coord-residue leg is hardcoded to project against
    ``MissionTopology.COORD``, so calling it unconditionally here would ALSO
    make ``issue-matrix.md`` (the third ``ACCEPTANCE_MATRIX``-adjacent
    placement kind, ``ISSUE_MATRIX``) benign on a FLAT mission — the same class
    of widening, one level up. The wider, topology-gated ``ISSUE_MATRIX``
    residue exclusion stays exactly where it was:
    :func:`_filter_coordination_residue` below. ``mission_slug`` scopes the
    match to the CURRENT mission only — another mission's ``status.json`` is
    not this pipeline's own write and must still block.
    """
    from mission_runtime import MissionArtifactKind, kind_for_mission_file

    kind = kind_for_mission_file(path, mission_slug=mission_slug)
    if kind is MissionArtifactKind.ACCEPTANCE_MATRIX:
        return True
    if kind is MissionArtifactKind.STATUS_STATE:
        basename = to_posix(path).rsplit("/", 1)[-1]
        # Explicit ``bool`` annotation re-narrows the comparison: under this
        # project's ``follow_imports = "skip"`` mypy config,
        # ``SNAPSHOT_FILENAME`` (imported from the cross-module status facade)
        # is seen as ``Any``, and ``str == Any`` types as ``Any`` rather than
        # ``bool`` — the same cross-module-boundary pattern documented on
        # ``mission_runtime.resolution.PlacementSeam.read_dir``.
        is_status_snapshot: bool = basename == SNAPSHOT_FILENAME
        return is_status_snapshot
    return False


def _encoding_backup_scope_prefix(
    repo_root: Path,
    feature: str,
    *,
    owned: OwnedCheckout | None = None,
) -> str | None:
    """The posix-relative ``<primary-feature-dir>/`` prefix a backup must fall under.

    Resolves the CURRENT mission's PRIMARY feature directory through the same
    kind-aware seam :func:`_planning_read_dir` uses
    (``mission_runtime.placement_seam``) rather than composing it from the raw
    ``KITTY_SPECS_DIR`` constant (trio-seam-only invariant,
    ``test_trio_imports_route_only_through_seam_wrappers`` --
    coord-authority-trio-degod-01KX7094 WP05): the accept trio's ``__init__.py``
    must never import that primitive directly. Behavior-preserving for the
    common case -- for a coord-less (``SINGLE_BRANCH``/``LANES``) mission this
    resolves the identical ``kitty-specs/<mission_slug>`` directory the retired
    raw composition pointed to -- and it is a correctness upgrade for a
    canonically-``<slug>-<mid8>``-renamed mission, where the raw literal
    ``mission_slug`` string no longer matched the on-disk directory name but
    this seam-resolved one does.

    Returns ``None`` (fail-closed, matching every other predicate in this
    module) when the resolved directory sits inside neither ``repo_root`` nor
    the checkout holding an explicit Mission's planning branch -- an unexpected
    shape for the PRIMARY anchor this seam returns, but never silently treated
    as a match.
    """
    from specify_cli.missions.planning_branch_holder import explicit_planning_checkout_root

    feature_dir = _planning_read_dir(repo_root, feature, owned=owned)
    # An explicit Mission held in another checkout is relative to that checkout (#7980).
    try:
        relative = feature_dir.relative_to(explicit_planning_checkout_root(repo_root, feature_dir))
    except ValueError:
        return None
    return f"{to_posix(relative)}/"


def _is_own_encoding_backup_write(path: str, *, feature_dir_prefix: str | None) -> bool:
    """True when *path* is the accept pipeline's OWN encoding-recovery backup.

    ``accept --normalize-encoding`` (FR-005 / #4968) writes an untracked
    ``<artifact><_ENCODING_BACKUP_SUFFIX>`` sibling next to every artifact it
    repairs (:func:`_write_recovered_artifact`) BEFORE the in-place UTF-8
    rewrite. After a SUCCESSFUL repair,
    ``_collect_summary_with_optional_repair`` (``cli/commands/accept.py``)
    re-collects the summary exactly once -- and without this exclusion that
    re-collect's ``git status`` snapshot sees the freshly-written ``.bak`` as
    untracked dirt, flips ``AcceptanceSummary.ok`` False, and makes a REAL
    (non-``--diagnose``) accept exit 1 on its own successful repair (#4962
    review fold A). Every test exercising the repair path before this fix used
    ``--diagnose``, which exits 0 unconditionally before the ``ok`` gate, so
    the self-block was untested.

    Scoped NARROWLY to the CURRENT mission's feature dir via
    *feature_dir_prefix* (:func:`_encoding_backup_scope_prefix`) and the exact
    ``_ENCODING_BACKUP_SUFFIX`` (``.bak``) suffix -- deliberately NOT a
    repo-wide ``*.bak`` rule: a tracked ``.bak`` fixture elsewhere in the repo,
    a user's own stray ``.bak`` file outside the mission tree, or another
    mission's backup must still block (matches the narrow, mission-scoped
    posture of :func:`_is_accept_pipeline_own_write` above -- this is
    deliberately NOT folded into the shared
    :func:`specify_cli.coordination.coherence.is_self_bookkeeping_churn`
    authority, which has no mission-scoping parameter and would have to widen
    to a repo-wide ``*.bak`` match to serve this call site). ``feature_dir_prefix
    is None`` (the fail-closed resolution outcome) never matches -- a genuinely
    unresolvable scope must not be silently treated as "this is our own write".
    """
    if feature_dir_prefix is None:
        return False
    normalized = to_posix(path)
    if not normalized.startswith(feature_dir_prefix):
        return False
    return normalized.endswith(_ENCODING_BACKUP_SUFFIX)


def _mission_routes_through_coordination(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> bool:
    """True when ``feature`` routes through coordination under its STORED topology.

    FR-008 / FR-005: the accept dirty-tree gate is topology-aware. Read the WP02
    **stored** :class:`MissionTopology` via :func:`resolve_topology` and ask the
    ONE canonical :func:`routes_through_coordination` predicate — never the
    retired per-ref ``.kind`` arm (the predicate takes a ``MissionTopology``, not
    a ``CommitTarget``; passing a placement ref made it always-``False`` and
    silently disabled the residue filter). Under coordination topology the
    recognized coordination residue on the primary checkout is dropped from the
    dirty set; under a flat (``single_branch`` / ``lanes``) topology the predicate
    is ``False`` so the residue filter never runs and a flat mission's real
    primary artifacts STILL block.

    An unresolvable handle degrades to a non-coordination shape (fail-closed /
    conservative: the full dirty set is preserved, never widening the gate on a
    resolution edge case — NFR-003 / C-004), exactly as the canonical
    ``cli/commands/agent/mission.py`` routing site relies on.
    """
    from mission_runtime import (
        MissionArtifactKind,
        TopologySurface,
        resolve_topology,
        routes_through_coordination,
    )

    if owned is None:
        return routes_through_coordination(resolve_topology(repo_root, feature))

    from specify_cli.acceptance.execution_context import declared_home_surface

    return (
        declared_home_surface(
            repo_root,
            feature,
            MissionArtifactKind.ACCEPTANCE_MATRIX,
            owned=owned,
        )
        is TopologySurface.COORD
    )


def _accept_dirty_gate(
    git_dirty_raw: Sequence[StatusEntry],
    *,
    repo_root: Path,
    feature: str,
    owned: OwnedCheckout | None = None,
) -> list[str]:
    """Compute the accept dirty set: accept-owned exclusion + FR-008 coord residue.

    Five filters compose:

    1. **Accept-owned convergence (#1883):** the accept gate's own writes
       (``acceptance-matrix.json`` + ``status.json``) are excluded via
       :func:`_is_accept_pipeline_own_write`, the shared
       :func:`mission_runtime.kind_for_mission_file` owner classifier scoped to
       exactly those two kinds (IC-07g retired the former accept-owned-paths
       filename frozenset onto it) — unconditionally, every topology, so
       ``accept ∘ accept`` converges in every mode.
    2. **Encoding-backup exclusion (#4962 review fold A):** the accept
       pipeline's OWN ``--normalize-encoding`` recovery backup
       (``<artifact><_ENCODING_BACKUP_SUFFIX>``, written by
       :func:`_write_recovered_artifact`) is excluded via
       :func:`_is_own_encoding_backup_write`, narrowly scoped to the CURRENT
       mission's feature dir (resolved once here via
       :func:`_encoding_backup_scope_prefix`, the seam-only replacement for the
       retired raw ``KITTY_SPECS_DIR`` composition) + the exact backup suffix --
       so a successful in-place repair does not self-block the very accept run
       that produced it. Not folded into filter 1's classifier (the backup is
       not a recognised :class:`~mission_runtime.MissionArtifactKind`) or into
       filter 3 below (mission-scoping, not a repo-wide ``*.bak`` rule).
    3. **Self-bookkeeping exclusion (#2251):** spec-kitty's own bookkeeping
       files (``meta.json``, encoding-provenance JSONL, and ``kitty-ops/<ULID>.jsonl``
       Op-record orphans) are excluded via the SINGLE shared
       :func:`specify_cli.coordination.coherence.is_self_bookkeeping_churn`
       authority — no independent literal carried here (G-5 invariant / #1914
       framing; WP11 retired the former ``mission_runtime`` self-bookkeeping predicate
       onto this owner-module leg).
    4. **FR-008 topology-aware residue:** under coordination topology the
       recognized coordination residue (stale primary copies of artifacts owned
       by the coordination branch) is excluded via the SAME per-ref pattern the
       record-analysis preflight uses (:func:`routes_through_coordination` + the
       :func:`specify_cli.coordination.coherence.is_coord_residue_churn` residue
       leg -- WP12 retired the former ``mission_runtime`` predicate onto this
       owner leg). A flat mission routes through PRIMARY, so its real primary
       artifacts STILL block. The accept-owned exclusion (1) is NOT widened to
       this leg's ``ISSUE_MATRIX`` kind (see :func:`_is_accept_pipeline_own_write`).

    5. **Uncommitted decision ledger (FR-009b / G1):** the CURRENT mission's
       PRIMARY decision ledger (``decisions/index.json`` + ``DM-*.md``, the
       ``DECISION_LEDGER`` kind) is accept's to commit -- the residual
       acceptance commit lands it on the target -- so it must not block the gate
       that precedes that commit (:func:`~.ledger_dirt.is_mission_decision_ledger_entry`).
       Another mission's ledger and every other path still block.

    Non-accept-owned, non-backup, non-self-bookkeeping, non-residue, non-ledger
    dirt is preserved verbatim (fail-closed, NFR-003).
    """
    from specify_cli.coordination.coherence import is_self_bookkeeping_churn

    from .ledger_dirt import is_mission_decision_ledger_entry

    encoding_backup_prefix = _encoding_backup_scope_prefix(repo_root, feature, owned=owned)

    git_dirty = [
        entry
        for entry in git_dirty_raw
        if not _is_accept_pipeline_own_write(str(entry.path), mission_slug=feature)
        and not _is_own_encoding_backup_write(str(entry.path), feature_dir_prefix=encoding_backup_prefix)
        and not is_self_bookkeeping_churn(str(entry.path))
        and not is_mission_decision_ledger_entry(entry, repo_root=repo_root, mission_slug=feature)
    ]
    remaining = _filter_coordination_residue(
        git_dirty,
        repo_root=repo_root,
        feature=feature,
        owned=owned,
    )
    # ``git_dirty`` is operator-facing display text; it is never parsed back.
    return [entry.display() for entry in remaining]


def _filter_coordination_residue(
    dirty_entries: Sequence[StatusEntry],
    *,
    repo_root: Path,
    feature: str,
    owned: OwnedCheckout | None = None,
) -> list[StatusEntry]:
    """Drop coordination-residue dirty entries when the mission routes through coord.

    FR-008 convergence on the ``mission.py`` reference pattern: only when
    :func:`routes_through_coordination` holds does
    :func:`specify_cli.coordination.commit_router.partition_for_mission_path`
    (WP16, US3.7 — the SAME per-path partition verdict the commit router's own
    ``_group_files_by_partition`` consults, re-exported from
    ``commit_router.__all__`` once this gate became its first cross-module
    caller) get to exclude a path. The predicate is NOT a widening of the
    accept-owned exclusion (:func:`_is_accept_pipeline_own_write`): it is the
    per-ref coordination gate applied to recognized coordination-owned
    artifacts (spec / plan / tasks / lanes / status / matrices / checklists)
    left stale on the primary checkout. Real source edits, unknown mission
    scratch files, and another mission's artifacts are not recognized residue,
    so they still block. Calling the SAME function the committer's grouping
    uses (rather than restating its underlying
    :func:`~specify_cli.coordination.coherence.is_coord_residue_churn` call
    separately) is what makes the gate/committer agreement (R9) hold by
    construction, not by coincidence.
    """
    from specify_cli.coordination.commit_router import partition_for_mission_path

    if not _mission_routes_through_coordination(
        repo_root,
        feature,
        owned=owned,
    ):
        return list(dirty_entries)
    return [entry for entry in dirty_entries if partition_for_mission_path(repo_root, feature, Path(str(entry.path)), owned=owned) != "coordination"]


#: Canonical "not ready" wording for a failed host readiness verdict
#: (``summary.ok is False``). Single-sourced (review cycle 1, WP03 nit) so
#: every caller -- ``perform_acceptance`` below and orchestrator-api's
#: ``accept_mission`` (``orchestrator_api/consolidation.py``) -- describes the
#: same refusal with the identical string, rather than each holding its own
#: copy that can drift.
ACCEPTANCE_CHECKS_FAILED_MESSAGE = "Acceptance checks failed; run verify to see outstanding issues."


class AcceptanceError(TaskCliError):
    """Raised when acceptance cannot complete due to outstanding issues."""


#: Refusal code of an acceptance record that was written but could not be committed (#7550).
ACCEPT_RECORD_COMMIT_FAILED = "ACCEPT_RECORD_COMMIT_FAILED"


class AcceptanceRecordCommitError(AcceptanceError):
    """The acceptance record is written in ``meta.json`` but its commit failed (#7550).

    The message starts with :data:`ACCEPT_RECORD_COMMIT_FAILED` and names the remedy, so the
    ``accept`` command's ``except AcceptanceError`` handler renders it as a refusal (exit 1),
    never a traceback.
    """

    error_code = ACCEPT_RECORD_COMMIT_FAILED

    def __init__(self, mission_slug: str, meta_path: Path, cause: str):
        super().__init__(
            f"{ACCEPT_RECORD_COMMIT_FAILED}: the acceptance record of mission {mission_slug!r} could not be "
            f"committed ({cause}). The record stays written in {meta_path}. Fix the cause, then re-run "
            f"`spec-kitty accept --mission {mission_slug}`."
        )
        self.mission_slug = mission_slug
        self.meta_path = meta_path


class ArtifactEncodingError(AcceptanceError):
    """Raised when a project artifact cannot be decoded as UTF-8."""

    def __init__(self, path: Path, error: UnicodeDecodeError):
        byte = error.object[error.start : error.start + 1]
        byte_display = f"0x{byte[0]:02x}" if byte else "unknown"
        message = f"Invalid UTF-8 encoding in {path}: byte {byte_display} at offset {error.start}. Run with --normalize-encoding to fix automatically."
        super().__init__(message)
        self.path = path
        self.error = error


class EncodingBackupCollisionError(AcceptanceError):
    """Raised when a ``--normalize-encoding`` repair finds a pre-existing
    ``<name><_ENCODING_BACKUP_SUFFIX>`` sibling for the artifact it is about
    to rewrite (#4962 review fold B).

    Mirrors ``migrate charter-encoding``'s collision rule
    (``cli/commands/migrate/charter_encoding.py::_BackupCollisionError``,
    data-model.md "Backup artifact"): the existing backup is NEVER silently
    overwritten -- doing so would destroy the only surviving copy of some
    PRIOR repair's original bytes, breaking the "never a one-way trip"
    guarantee :func:`_write_recovered_artifact` exists to uphold. ``accept``
    refuses instead, surfacing through the command's ``except AcceptanceError``
    handler (exit 1), so the operator can inspect/remove the stale backup and
    re-run ``--normalize-encoding``.
    """

    def __init__(self, path: Path, backup_path: Path):
        message = (
            f"Refusing to normalize {path}: a backup already exists at "
            f"{backup_path} and would be silently overwritten. Remove or "
            "rename the existing backup, then re-run `accept --normalize-encoding`."
        )
        super().__init__(message)
        self.path = path
        self.backup_path = backup_path


def _format_lane_blocker(lane: str, wp_id: str) -> str:
    hint = _ACTIONABLE_LANE_BLOCKER_HINTS.get(lane)
    if hint is None:
        hint = "move the work package to approved or done"
    return f"{wp_id}: canonical lane is '{lane}'; {hint}."


@dataclass
class AcceptanceSummary:
    feature: str
    repo_root: Path
    feature_dir: Path
    tasks_dir: Path
    branch: str | None
    worktree_root: Path
    primary_repo_root: Path
    lanes: dict[str, list[str]]
    work_packages: list[WorkPackageState]
    metadata_issues: list[str]
    activity_issues: list[str]
    unchecked_tasks: list[str]
    needs_clarification: list[str]
    missing_artifacts: list[str]
    optional_missing: list[str]
    git_dirty: list[str]
    path_violations: list[str]
    warnings: list[str]
    skipped_checks: list[AcceptanceCheckDiagnostic] = field(default_factory=list)
    blocked_checks: list[AcceptanceCheckDiagnostic] = field(default_factory=list)
    recommended_fix_order: list[str] = field(default_factory=list)
    #: Accept-eligible cancellations (operator provenance) in the pinned NFR-003
    #: shape ``{wp_id, reason, actor, at}``. A synthetic cancellation is NOT here
    #: — it surfaces as a blocker via :meth:`outstanding` instead.
    canceled_wps: list[dict[str, str]] = field(default_factory=list)
    #: WP02 / FR-010: the surface the acceptance-matrix gate actually evaluated
    #: (``gates_core._evaluate_acceptance_matrix``'s resolved ``matrix_dir``),
    #: set whenever the matrix gate ran at all -- mutated or read-only. ``None``
    #: means the gate never ran; :attr:`acceptance_matrix_gate_skip_reason`
    #: then says whether that is the ONE legitimate skip (planning-artifact-only)
    #: or a stop this summary's ``ok=False`` already reflects. Consumed by
    #: ``_commit_acceptance_meta``'s FR-010 pre-stamp guard.
    acceptance_matrix_dir: Path | None = None
    #: Set to :data:`~specify_cli.acceptance.gates_core.
    #: PLANNING_ARTIFACT_ONLY_SKIP_REASON` when the matrix gate was skipped
    #: because this is a planning-artifact-only mission (no code lanes, so no
    #: ``acceptance-matrix.json`` is ever produced) -- the ONLY reason
    #: ``acceptance_matrix_dir is None`` is allowed to bypass the FR-010 guard.
    #: ``None`` for every other "gate never ran" case.
    acceptance_matrix_gate_skip_reason: str | None = None
    #: #7566: the reason given with ``accept --waive-path-conventions`` for this
    #: run (``None`` when not waived). Path-convention misses were advisory for
    #: this summary, and :func:`_stamp_acceptance_record` records the reason on
    #: the acceptance history entry. Never set on the orchestrator-api path.
    path_conventions_waiver_reason: str | None = None

    def _operator_provenance_by_wp(self) -> dict[str, bool]:
        """Per-WP operator-provenance lookup carried from the bucketing seam."""
        return {wp.work_package_id: wp.has_operator_provenance for wp in self.work_packages}

    @property
    def all_done(self) -> bool:
        """True when every WP is at an acceptable ending AND the mission delivered something.

        Decides the ``canceled`` case PER-WP (T009): the provenance-free lane
        bucket cannot tell an operator cancellation from a synthetic one, so
        acceptability is evaluated through the single
        :func:`~specify_cli.status_lanes.is_acceptable_ending` authority with the
        per-WP provenance carried onto :class:`WorkPackageState`. ``approved`` /
        ``done`` are always acceptable; ``canceled`` only with operator
        provenance; every other lane blocks.

        The vacuous guard is preserved: a mission with no tracked WPs is
        ``all_done`` (nothing outstanding). The spec "delivered nothing" guard is
        explicit and separate: a mission whose WPs are ALL canceled (none reached
        ``approved``/``done``) is NOT complete even though each cancellation is an
        acceptable ending on its own.
        """
        provenance = self._operator_provenance_by_wp()
        saw_wp = False
        delivered_something = False
        for lane, wp_ids in self.lanes.items():
            for wp_id in wp_ids:
                saw_wp = True
                if not is_acceptable_ending(lane, has_provenance=provenance.get(wp_id, False)):
                    return False
                # ``is_acceptable_ending(lane, has_provenance=False)`` is True
                # for exactly ``approved``/``done`` — the lanes that count as
                # delivered work (a canceled ending, even acceptable, delivered
                # nothing on its own).
                if is_acceptable_ending(lane, has_provenance=False):
                    delivered_something = True
        if not saw_wp:
            return True
        return delivered_something

    @property
    def ok(self) -> bool:
        return (
            self.all_done
            and not self.metadata_issues
            and not self.activity_issues
            and not self.unchecked_tasks
            and not self.needs_clarification
            and not self.missing_artifacts
            and not self.git_dirty
            and not self.path_violations
        )

    def _lane_blockers(self) -> list[str]:
        """Actionable lane blockers, with operator-canceled WPs excluded.

        A ``canceled`` WP with operator-authored provenance is an acceptable
        ending (reported under ``canceled_wps``), never a blocker (FR-001/FR-002);
        a synthetic cancellation stays a blocker naming the missing provenance
        (FR-003). Every other actionable lane (``in_review``/``blocked``) is a
        blocker as before (FR-006).
        """
        provenance = self._operator_provenance_by_wp()
        blockers: list[str] = []
        for lane in _ACTIONABLE_LANE_BLOCKER_HINTS:
            for wp_id in self.lanes.get(lane, []):
                if lane == "canceled" and provenance.get(wp_id, False):
                    continue
                blockers.append(_format_lane_blocker(lane, wp_id))
        return blockers

    def _delivered_nothing_blockers(self) -> list[str]:
        """Explicit "delivered nothing" guard (spec Edge Case).

        When every tracked WP is at an acceptable ending but NONE reached
        ``approved``/``done`` (i.e. all are canceled), the mission delivered
        nothing and must not be silently reported complete. This is an explicit
        check, not an accident of terminal-lane classification.
        """
        provenance = self._operator_provenance_by_wp()
        saw_wp = False
        delivered_something = False
        for lane, wp_ids in self.lanes.items():
            for wp_id in wp_ids:
                saw_wp = True
                if not is_acceptable_ending(lane, has_provenance=provenance.get(wp_id, False)):
                    return []  # a real blocker already fires elsewhere
                if is_acceptable_ending(lane, has_provenance=False):
                    delivered_something = True
        if saw_wp and not delivered_something:
            return ["mission delivered nothing: every work package is canceled; none reached approved or done"]
        return []

    def outstanding(self) -> dict[str, list[str]]:
        buckets = {
            "not_done": [
                *(wp_id for lane in _LEGACY_NOT_DONE_LANES for wp_id in self.lanes.get(lane, [])),
            ],
            "lane_blockers": self._lane_blockers(),
            "delivered_nothing": self._delivered_nothing_blockers(),
            "metadata": self.metadata_issues,
            "activity": self.activity_issues,
            "unchecked_tasks": self.unchecked_tasks,
            "needs_clarification": self.needs_clarification,
            "missing_artifacts": self.missing_artifacts,
            "git_dirty": self.git_dirty,
            "path_violations": self.path_violations,
        }
        return {key: value for key, value in buckets.items() if value}

    def failed_checks(self) -> list[AcceptanceCheckDiagnostic]:
        return [AcceptanceCheckDiagnostic(check=check, detail=detail) for check, details in self.outstanding().items() for detail in details]

    def to_dict(self) -> dict[str, object]:
        identity = resolve_mission_identity(self.feature_dir)
        return {
            "mission_slug": identity.mission_slug,
            "mission_number": identity.mission_number,
            "mission_type": identity.mission_type,
            "branch": self.branch,
            "repo_root": str(self.repo_root),
            "feature_dir": str(self.feature_dir),
            "tasks_dir": str(self.tasks_dir),
            "worktree_root": str(self.worktree_root),
            "primary_repo_root": str(self.primary_repo_root),
            "lanes": self.lanes,
            "work_packages": [
                {
                    "id": wp.work_package_id,
                    "lane": wp.lane,
                    "title": wp.title,
                    "path": wp.path,
                    "latest_lane": wp.latest_lane,
                    "has_lane_entry": wp.has_lane_entry,
                    "metadata": wp.metadata,
                }
                for wp in self.work_packages
            ],
            "metadata_issues": self.metadata_issues,
            "activity_issues": self.activity_issues,
            "unchecked_tasks": self.unchecked_tasks,
            "needs_clarification": self.needs_clarification,
            "missing_artifacts": self.missing_artifacts,
            "optional_missing": self.optional_missing,
            "git_dirty": self.git_dirty,
            "path_violations": self.path_violations,
            "warnings": self.warnings,
            "failed_checks": [item.to_dict() for item in self.failed_checks()],
            "skipped_checks": [item.to_dict() for item in self.skipped_checks],
            "blocked_checks": [item.to_dict() for item in self.blocked_checks],
            "recommended_fix_order": self.recommended_fix_order,
            "canceled_wps": self.canceled_wps,
            "all_done": self.all_done,
            "ok": self.ok,
        }


@dataclass
class AcceptanceResult:
    summary: AcceptanceSummary
    mode: AcceptanceMode
    accepted_at: str
    accepted_by: str
    parent_commit: str | None
    accept_commit: str | None
    commit_created: bool
    instructions: list[str]
    cleanup_instructions: list[str]
    notes: list[str] = field(default_factory=list)
    accepted_wps: list[str] = field(default_factory=list)
    approved_wps: list[str] = field(default_factory=list)
    done_wps: list[str] = field(default_factory=list)
    merge_pending_wps: list[str] = field(default_factory=list)
    #: NFR-003 ``accept --json`` field: accept-eligible cancellations in the
    #: pinned ``{wp_id, reason, actor, at}`` shape (schema
    #: ``contracts/accept-canceled-wps.schema.json``). Distinct from blockers.
    canceled_wps: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "accepted_at": self.accepted_at,
            "accepted_by": self.accepted_by,
            "mode": self.mode,
            "parent_commit": self.parent_commit,
            "accept_commit": self.accept_commit,
            "commit_created": self.commit_created,
            "instructions": self.instructions,
            "cleanup_instructions": self.cleanup_instructions,
            "notes": self.notes,
            "accepted_wps": self.accepted_wps,
            "approved_wps": self.approved_wps,
            "done_wps": self.done_wps,
            "merge_pending_wps": self.merge_pending_wps,
            "canceled_wps": self.canceled_wps,
            "summary": self.summary.to_dict(),
        }


def _iter_work_packages(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> Iterable[WorkPackage]:
    """Iterate over work packages in flat tasks/ directory layout.

    Pre-3.0 missions (lane-directory layout) are hard-rejected with
    :class:`~specify_cli.upgrade.pre30_guard.Pre30LayoutError` — run
    ``spec-kitty upgrade`` to migrate before running the acceptance scan.
    """
    # WORK_PACKAGE_TASK is a PRIMARY-partition kind: route the WP-task read
    # through the kind-aware seam so a coord-topology mission reads its tasks off
    # the PRIMARY surface (where they live), not the materialized -coord husk
    # whose tasks/ dir is absent (closeout N+1 — debbie §3).
    feature_path = _wp_tasks_read_dir(
        repo_root,
        feature,
        owned=owned,
    )
    tasks_dir = feature_path / "tasks"
    if not tasks_dir.exists():
        raise AcceptanceError(f"Feature '{feature}' has no tasks directory at {tasks_dir}.")

    # Pre-3.0 layout: hard-reject (defense-in-depth — collect_feature_summary
    # also guards eagerly). The retirement of the legacy reader must NOT degrade
    # into a silent warn-and-skip: yielding zero work packages makes
    # AcceptanceSummary vacuously ``all_done`` and lets ``accept`` auto-commit an
    # unmigrated mission whose real (possibly un-done) WPs still sit in
    # ``tasks/planned/`` etc. (#1057 / squad Blocker 1). Fail closed with the
    # ``spec-kitty upgrade`` migration message, matching the task commands.
    check_pre30_layout(feature_path)

    # Flat-layout: tasks/ directory, lane from frontmatter.
    for path in sorted(tasks_dir.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        text = _read_text_strict(path)
        front, body, padding = split_frontmatter(text)
        try:
            lane = get_lane_from_frontmatter(path, warn_on_missing=False)
        except CanonicalStatusNotFoundError:
            lane = "uninitialized"
        relative = path.relative_to(tasks_dir)
        yield WorkPackage(
            feature=feature,
            path=path,
            current_lane=lane,
            relative_subpath=relative,
            frontmatter=front,
            body=body,
            padding=padding,
        )


def _read_text_strict(path: Path) -> str:
    """Read a file as UTF-8, raising ArtifactEncodingError on decode failure."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ArtifactEncodingError(path, exc) from exc


def _check_needs_clarification(files: Sequence[Path]) -> list[str]:
    results: list[str] = []
    for file_path in files:
        if file_path.exists():
            text = _read_text_strict(file_path)
            if _has_blocking_clarification_marker(file_path, text):
                results.append(str(file_path))
    return results


def _has_blocking_clarification_marker(file_path: Path, text: str) -> bool:
    markers = list(_iter_clarification_decision_ids(text))
    if not markers:
        return False

    index = load_index(file_path.parent)
    entries_by_id = {entry.decision_id: entry for entry in index.entries}
    for decision_id in markers:
        entry = entries_by_id.get(decision_id)
        if entry is None or entry.status in {DecisionStatus.OPEN, DecisionStatus.DEFERRED}:
            return True
    return False


def _iter_clarification_decision_ids(text: str) -> Iterable[str]:
    for line in text.splitlines():
        marker_start = line.find("[NEEDS CLARIFICATION:")
        if marker_start == -1:
            continue
        marker_end = line.find("]", marker_start)
        if marker_end == -1:
            continue
        comment_start = line.find("<!--", marker_end)
        if comment_start == -1:
            continue
        comment_end = line.find("-->", comment_start + 4)
        if comment_end == -1:
            continue
        comment_body = line[comment_start + 4 : comment_end]
        decision_id_index = comment_body.find(_DECISION_ID_MARKER)
        if decision_id_index == -1:
            continue
        decision_id_text = comment_body[decision_id_index + len(_DECISION_ID_MARKER) :].strip()
        if decision_id_text:
            yield decision_id_text.split(maxsplit=1)[0]


# Fallback optional-artifact tokens used when a mission is absent or its config
# carries no ``artifacts`` block (#3785). This mirrors the historical hardcoded
# list; it deliberately omits software-dev's ``checklists/`` — the mission's own
# ``artifacts.optional`` declaration is the SSOT when available (FR-006).
_FALLBACK_OPTIONAL_ARTIFACTS: tuple[str, ...] = (
    QUICKSTART_FILE,
    DATA_MODEL_FILE,
    RESEARCH_FILE,
    "contracts",
)


def _optional_artifact_tokens(mission: Mission | None) -> list[str]:
    """Optional-artifact tokens for a mission (#3785, FR-006).

    Prefers the mission's declared ``artifacts.optional`` (via the null-safe
    :meth:`Mission.get_optional_artifacts`) so the set stays the single source of
    truth — including software-dev's ``checklists/``. Falls back to
    :data:`_FALLBACK_OPTIONAL_ARTIFACTS` when there is no mission (``MissionError``)
    OR the mission config has no ``artifacts`` attribute. The ``getattr`` guard is
    load-bearing (C-009): the #3783 regression injects an artifacts-less
    ``SimpleNamespace`` config, on which ``get_optional_artifacts()`` would raise
    ``AttributeError`` (paths.py:160 uses the same guard).
    """
    if mission is not None and getattr(mission.config, "artifacts", None) is not None:
        return list(mission.get_optional_artifacts())
    return list(_FALLBACK_OPTIONAL_ARTIFACTS)


def _approved_lane_source_roots(
    repo_root: Path,
    feature_dir: Path,
    lanes: dict[str, list[str]],
) -> tuple[Path, ...]:
    """Worktrees of this mission's fully-approved execution lanes (#4254).

    Acceptance evaluates path conventions BEFORE the approved lane's source is
    integrated into the primary checkout, so a lane that introduces the first
    ``tests/`` or ``docs/`` has them only in its own worktree. Those trees are
    the genuine candidate source for this acceptance, and they are what the
    build-path check may additionally look in.

    Only lanes whose every work package is already ``approved``/``done`` are
    returned, so an unapproved lane — or any other checkout on disk — can
    never satisfy a declared path. A lane with no work packages contributes
    nothing. Missing or corrupt ``lanes.json`` yields no roots at all: the
    check then behaves exactly as it did before this change rather than
    guessing at a topology.

    The planning (repo-root) lane has no worktree of its own (#5100): its work
    lands in the write checkout, which the check already reads, so it
    contributes no extra root and is never passed to
    :func:`predict_lane_worktree`, which refuses it.
    """
    from specify_cli.lanes.compute import is_planning_lane
    from specify_cli.lanes.persistence import CorruptLanesError, read_lanes_json
    from specify_cli.lanes.worktree_allocator import predict_lane_worktree

    accepted_wps = {*lanes.get("approved", []), *lanes.get("done", [])}
    if not accepted_wps:
        return ()
    try:
        manifest = read_lanes_json(feature_dir)
    except CorruptLanesError:
        return ()
    if manifest is None:
        return ()

    roots: list[Path] = []
    for lane in manifest.lanes:
        lane_wps = set(getattr(lane, "wp_ids", ()) or ())
        if is_planning_lane(lane) or not lane_wps or not lane_wps <= accepted_wps:
            continue
        candidate, _lane_branch = predict_lane_worktree(repo_root, manifest.mission_slug, lane.lane_id)
        if candidate.is_dir():
            roots.append(candidate)
    return tuple(roots)


def _missing_artifacts(feature_dir: Path, mission: Mission | None) -> tuple[list[str], list[str]]:
    required = [feature_dir / _spec_file(), feature_dir / _plan_file(), feature_dir / _tasks_file()]
    # ``Path`` normalizes trailing slashes, so a ``contracts/`` token maps to the
    # same relative string ``contracts`` the ``normalize_path_token`` dedup expects
    # (C-003: severity for ``contracts/`` is decided downstream, unchanged here).
    optional = [feature_dir / token for token in _optional_artifact_tokens(mission)]
    missing_required = [str(p.relative_to(feature_dir)) for p in required if not p.exists()]
    missing_optional = [str(p.relative_to(feature_dir)) for p in optional if not p.exists()]
    return missing_required, missing_optional


#: Suffix for the original-bytes backup written before an in-place encoding
#: repair (#4968). Mirrors ``cli/commands/migrate/backfill_provenance.py``'s
#: ``_CorpusWriteTransaction`` naming convention.
_ENCODING_BACKUP_SUFFIX = ".bak"


@dataclass(frozen=True)
class _RecoveredArtifactText:
    """A confidently-recovered, non-trivial encoding repair for one artifact.

    Returned only when the artifact was NOT already valid UTF-8 and the
    canonical detector reached a non-``ambiguous`` verdict — carries the
    honest ``source_encoding``/``confidence`` the caller reports (#4968 FR-005).
    """

    text: str
    source_encoding: str
    confidence: float


def _gather_primary_encoding_candidates(feature_dir: Path) -> list[Path]:
    """Every artifact ``normalize_feature_encoding`` scans: the
    ``PRIMARY_ARTIFACT_FILES`` planning docs plus the ``tasks/``, ``research/``
    and ``checklists/`` markdown subtrees (all PRIMARY-partition kinds)."""
    candidates: list[Path] = [feature_dir / artifact_name for artifact_name in _primary_artifact_files()]
    result = [p for p in candidates if p.exists()]
    for subdir in (feature_dir / "tasks", feature_dir / "research", feature_dir / "checklists"):
        if subdir.exists():
            result.extend(subdir.rglob("*.md"))
    return result


def _recover_normalized_text(data: bytes) -> _RecoveredArtifactText | None:
    """Recover legacy-encoded bytes to UTF-8 text via the canonical detector.

    Delegates whole-file encoding recovery to
    :func:`charter.encoding_recovery.recover` (WP01) — the SAME chokepoint the
    charter read path and ``migrate charter-encoding`` use
    (``contracts/detector-contract.md``). Returns ``None`` in two cases,
    identically (no rewrite either way):

    - ``data`` is already valid UTF-8 (nothing to repair), or
    - the detector cannot confidently settle on a codepage (``ambiguous``).

    An ambiguous artifact is left completely untouched — never silently
    "Normalized" into mojibake — so a subsequent strict UTF-8 read of the
    SAME unchanged bytes raises :class:`ArtifactEncodingError` again,
    surfacing a blocking verdict to the caller (#4968). This retires the
    former cp1252-then-latin-1-then-``utf-8``-``errors="replace"`` fallback
    chain, which never refused and could silently corrupt content (either via
    lossy ``U+FFFD`` replacement or, for a strictly-decodable cp1252 file,
    via the ASCII smart-punctuation substitution this function no longer
    performs at all).
    """
    result = _recover_encoding(data, unsafe=False)
    if result.ambiguous or result.text is None or not result.normalization_applied:
        return None
    return _RecoveredArtifactText(
        text=result.text,
        source_encoding=result.source_encoding or "unknown",
        confidence=result.confidence,
    )


def _write_recovered_artifact(path: Path, text: str) -> Path:
    """Back up the original bytes, then atomically rewrite ``path`` as UTF-8.

    Mirrors the safe temp-file + ``Path.replace`` swap idiom
    ``cli/commands/migrate/backfill_provenance.py``'s
    ``_CorpusWriteTransaction.write`` uses: the ORIGINAL bytes are preserved
    verbatim at ``<name>.bak`` (sibling file, same directory) BEFORE the
    in-place rewrite, so a repaired artifact is never a one-way trip (#4968 —
    the prior ``normalize_feature_encoding`` overwrote in place with no
    backup at all).

    Raises:
        EncodingBackupCollisionError: a ``<name><_ENCODING_BACKUP_SUFFIX>``
            sibling already exists (#4962 review fold B). Mirrors
            ``migrate charter-encoding``'s ``_BackupCollisionError`` guard —
            an existing backup is NEVER silently overwritten (it may be the
            only surviving copy of a PRIOR repair's original bytes); this
            function had no such guard before fold B, unlike migrate's
            equivalent ``_write_normalized_with_backup``.
    """
    original_bytes = path.read_bytes()
    backup_path = path.with_name(f"{path.name}{_ENCODING_BACKUP_SUFFIX}")
    if backup_path.exists():
        raise EncodingBackupCollisionError(path, backup_path)
    backup_path.write_bytes(original_bytes)

    tmp_path = path.with_name(f"{path.name}.tmp-{uuid4().hex}")
    tmp_path.write_text(text, encoding="utf-8")
    tmp_path.replace(path)
    return backup_path


def normalize_feature_encoding(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> list[Path]:
    """Recover mission-artifact encoding to UTF-8 via the canonical detector.

    Every rewritten artifact is backed up (original bytes, ``<name>.bak``)
    before its in-place UTF-8 rewrite, and the honest detected codepage +
    confidence + backup path are logged (FR-005 "honest output" — #4968).
    An artifact the detector cannot confidently settle (``ambiguous``) is
    left completely untouched: no rewrite, no backup, so the caller's
    (unchanged) next strict-UTF-8 read still refuses it.
    """
    # Every artifact this normalizer touches — the planning docs in
    # ``PRIMARY_ARTIFACT_FILES`` plus the ``tasks/`` (WORK_PACKAGE_TASK),
    # ``research/`` (RESEARCH) and ``checklists/`` (CHECKLIST) subtrees — is a
    # PRIMARY-partition kind, so the encoding-recovery scan must read the PRIMARY
    # surface, not the coord-aware husk. Pre-fix this used
    # ``resolve_feature_dir_for_mission`` (coord-aware); on a coord-topology
    # mission it scanned the materialized ``-coord`` worktree, missing the real
    # primary artifacts an encoding fault lives in (closeout N+1 sibling — debbie
    # §3). ``_planning_read_dir`` resolves the PRIMARY surface via the same
    # kind-aware seam; behavior-neutral for a FLATTENED mission.
    feature_dir = _planning_read_dir(
        repo_root,
        feature,
        owned=owned,
    )
    if not feature_dir.exists():
        return []

    rewritten: list[Path] = []
    seen: set[Path] = set()
    for path in _gather_primary_encoding_candidates(feature_dir):
        if path in seen or not path.exists():
            continue
        seen.add(path)
        recovered = _recover_normalized_text(path.read_bytes())
        if recovered is None:
            continue
        backup_path = _write_recovered_artifact(path, recovered.text)
        logger.info(
            "Normalized artifact encoding: %s (detected %s, confidence %.2f, backup %s)",
            path,
            recovered.source_encoding,
            recovered.confidence,
            backup_path,
        )
        rewritten.append(path)
    return rewritten


def _resolve_git_context(repo_root: Path) -> tuple[str | None, Path, Path, tuple[StatusEntry, ...]]:
    """Collect branch, worktree root, primary repo root, and dirty files."""
    branch: str | None = None
    try:
        branch_value = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root, check=True).stdout.strip()
        if branch_value and branch_value != "HEAD":
            branch = branch_value
    except TaskCliError:
        pass

    try:
        worktree_root = Path(run_git(["rev-parse", "--show-toplevel"], cwd=repo_root, check=True).stdout.strip()).resolve()
    except TaskCliError:
        worktree_root = repo_root

    try:
        git_common_dir = Path(run_git(["rev-parse", "--git-common-dir"], cwd=repo_root, check=True).stdout.strip()).resolve()
        primary_repo_root = git_common_dir.parent
    except TaskCliError:
        primary_repo_root = repo_root

    try:
        git_dirty = git_status_entries(repo_root)
    except TaskCliError as exc:
        # Fail closed: an unreadable working tree cannot be proven clean, so it must
        # never satisfy the clean-tree readiness gate as an empty dirty set.
        raise AcceptanceError(f"Cannot verify a clean working tree: git status failed: {exc}") from exc

    return branch, worktree_root, primary_repo_root, git_dirty


def _collect_snapshot_wps(
    feature: str,
    feature_dir: Path,
    activity_issues: list[str],
    *,
    implementers: dict[str, str | None] | None = None,
    generic_claimants: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Load canonical WP states from status.events.jsonl; append issues on failure.

    When *implementers* is given it is filled with each WP's implementer of record,
    projected by :mod:`specify_cli.status.review_roles` from the same transitions
    (#5781), so the strict gate costs no second read of the log.
    """
    events_path = feature_dir / EVENTS_FILENAME
    _missing_msg = (
        f"No canonical state found for mission '{feature}'. "
        "Cannot validate acceptance without status.events.jsonl. "
        f"Run 'spec-kitty agent mission finalize-tasks --mission {feature}' to bootstrap the event log."
    )
    if not events_path.exists():
        activity_issues.append(_missing_msg)
        return {}
    try:
        from specify_cli.status import reduce
        from specify_cli.status import read_event_stream

        event_stream = read_event_stream(feature_dir)
        snapshot = reduce(event_stream.transitions, event_stream.annotations)
    except StoreError as exc:
        raise AcceptanceError(f"Status event log is corrupted for mission '{feature}': {exc}") from exc
    # ``snapshot`` comes from mypy-skipped status modules (#7334): the typed
    # local keeps the return honest instead of leaking ``Any``.
    work_packages: dict[str, dict[str, Any]] = snapshot.work_packages
    if not work_packages:
        activity_issues.append(_missing_msg)
    if implementers is not None:
        from specify_cli.status import latest_implementer_identity

        implementers.update({wp_id: latest_implementer_identity(event_stream.transitions, wp_id) for wp_id in work_packages})
    if generic_claimants is not None:
        from specify_cli.status import generic_implementation_claimants

        generic_claimants.update(generic_implementation_claimants(event_stream.transitions))
    return work_packages


def _status_read_feature_dir(
    repo_root: Path,
    feature: str,
    feature_dir: Path,
    *,
    owned: OwnedCheckout | None = None,
) -> Path:
    """Return canonical status read path for acceptance lane validation.

    Routes through the SINGLE guarded read-side seam
    (:func:`resolve_handle_to_read_path`, IC-01 / FR-001): the seam owns the
    primary-meta probe and the ONE sanctioned mid8 cascade
    (``meta.mid8`` → ``resolve_mid8(meta.mission_id)`` → ``mid8_from_slug``,
    NFR-005/#1868) internally, so this caller no longer derives the mid8 in
    parallel (WP01 reroute — byte-identical: the seam derives the same mid8 and
    forwards it to the existence-gated topology resolver with
    ``require_exists=False``).

    The acceptance-specific ``status_dir if status_dir.exists() else feature_dir``
    fallback is preserved verbatim: acceptance validation must stay LENIENT and
    degrade to the primary anchor dir rather than fail-close.
    """
    from specify_cli.missions._read_path_resolver import resolve_handle_to_read_path

    if owned is not None:
        from mission_runtime import MissionArtifactKind, placement_seam

        owned_status: Path = placement_seam(repo_root, feature, owned=owned).read_dir(MissionArtifactKind.STATUS_STATE)
        return owned_status
    status_dir = resolve_handle_to_read_path(repo_root, feature)
    return status_dir if status_dir.exists() else feature_dir


# Planning artifacts the accept gate inspects, mapped to their canonical
# ``MissionArtifactKind`` (FR-002 / data-model.md site map rows 2-9). Every entry
# is a PRIMARY-partition kind (``is_primary_artifact_kind`` True), so each resolves
# the SAME primary feature dir through the WP01 read seam. ``quickstart.md`` carries
# no dedicated kind; it is a planning checklist doc classified ``CHECKLIST`` (a
# PRIMARY-partition kind) — the same answer the shared classifier
# ``kind_for_mission_file`` gives since #5552, so the two never disagree.
def _accept_planning_artifact_kinds() -> dict[str, Any]:
    from mission_runtime import MissionArtifactKind

    return {
        _spec_file(): MissionArtifactKind.SPEC,
        _plan_file(): MissionArtifactKind.FINALIZED_EXECUTION_PLAN,
        _tasks_file(): MissionArtifactKind.TASKS_INDEX,
        RESEARCH_FILE: MissionArtifactKind.RESEARCH,
        DATA_MODEL_FILE: MissionArtifactKind.DATA_MODEL,
        QUICKSTART_FILE: MissionArtifactKind.CHECKLIST,
    }


def _planning_read_dir(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> Path:
    """Return the PRIMARY mission dir the accept gate reads planning artifacts from.

    FR-002 (#2085): the accept gate's PLANNING reads (spec/plan/tasks/research/
    data-model/quickstart) are split off the coord-aware ``status_feature_dir`` and
    routed onto the SINGLE kind-aware read seam
    (:func:`~specify_cli.missions._read_path_resolver.resolve_planning_read_dir`,
    WP01). Because every planning artifact the gate reads is a PRIMARY-partition
    kind, they all resolve the same primary feature dir; we resolve once (keyed on
    ``SPEC``) and the per-artifact existence checks reuse it. This is NOT a parallel
    resolver (C-001 forbids a NEW resolver, not consuming the existing one): it is a
    thin caller of the shared chokepoint, mirroring ``mission.py::_planning_read_dir``.

    The STATUS/acceptance reads (``status.events.jsonl``, acceptance-matrix) keep
    using ``status_feature_dir`` with its leniency (C-002) — they are NOT routed here.

    coord-primary-partition-lock WP01 (T004): the final resolve routes through
    the placement seam's ``read_dir`` rather than ``resolve_planning_read_dir``
    directly — DRY-only consolidation (C-001), out-of-map edit (this file is not
    a WP01 owned file; the 4 duplicate ``_planning_read_dir`` wrapper copies
    collapse onto the seam's single read entry point).
    """
    from mission_runtime import is_primary_artifact_kind, placement_seam

    kinds = _accept_planning_artifact_kinds()
    # Guard the "resolve once and reuse" invariant: every planning artifact the gate
    # reads MUST be a PRIMARY-partition kind, so they all resolve the same primary
    # dir. If a future single-line reclassification in ``mission_runtime.artifacts``
    # moves one across the partition (NFR-004), fail LOUD here rather than silently
    # reading a stale coord surface for one artifact.
    non_primary = sorted(name for name, kind in kinds.items() if not is_primary_artifact_kind(kind))
    if non_primary:
        raise AcceptanceError(
            "Accept-gate planning split invariant violated: planning artifact(s) "
            f"{non_primary} are no longer PRIMARY-partition kinds; the per-artifact "
            "read dir must be resolved individually (FR-002 / data-model.md)."
        )
    # Explicit ``Path`` annotation: under the project's ``follow_imports = "skip"``
    # mypy config the cross-module ``PlacementSeam.read_dir`` return is seen as
    # ``Any``; the annotation re-narrows it (the method IS typed ``-> Path``) so the
    # chokepoint return is not an ``Any`` leak — matching ``mission.py::_planning_read_dir``.
    read_dir: Path = placement_seam(
        repo_root,
        feature,
        owned=owned,
    ).read_dir(kinds[_spec_file()])
    return read_dir


def _planning_holding_checkout(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> Path:
    """The checkout holding the Mission's PRIMARY partition, as the placement seam reports it (#7602)."""
    from mission_runtime import placement_seam

    # The planning artifacts are PRIMARY-partition kinds (checked by ``_planning_read_dir``'s
    # caller invariant), so ``write_dir`` is the pure declared-PRIMARY derivation: no coordination
    # state is established.
    holder: Path = placement_seam(repo_root, feature, owned=owned).write_dir(_accept_planning_artifact_kinds()[_spec_file()]).surface_root
    return holder


def _wp_tasks_read_dir(repo_root: Path, feature: str, *, owned: OwnedCheckout | None = None) -> Path:
    """Return the PRIMARY mission dir the accept gate reads WP tasks from.

    Closeout N+1 (debbie §3): the accept gate's WP-task iteration
    (:func:`_iter_work_packages`) reads ``tasks/WP*.md`` — a
    ``WORK_PACKAGE_TASK`` artifact, a PRIMARY-partition kind. Pre-fix it resolved
    the coord-aware :func:`resolve_feature_dir_for_mission`, landing on the
    materialized ``-coord`` worktree whose ``tasks/`` directory is ABSENT (WP
    tasks live on PRIMARY for both read and write — INV-5 symmetry). The REAL
    accept gate then raised ``AcceptanceError: ... has no tasks directory`` for a
    coord-topology mission whose WP tasks live (correctly) only on primary.

    This routes the WP-task read through the SAME kind-aware chokepoint the
    planning-doc reads use (:meth:`~mission_runtime.PlacementSeam.read_dir`),
    keyed on ``WORK_PACKAGE_TASK`` — mirroring the WP04 ``map-requirements``
    fix (tasks.py: ``resolve_planning_read_dir`` for the WP-task glob).
    Behavior-neutral for a FLATTENED mission (candidate == primary).
    The STATUS reads stay on ``status_feature_dir`` (C-002), unchanged.

    read-side-placement-seam-migration WP07: routed through
    :func:`~mission_runtime.placement_seam` (fail-loud on a deleted-coord
    mismatch, NFR-002) instead of the kind-blind
    ``resolve_planning_read_dir`` — mirrors ``_planning_read_dir`` above, the
    sibling accept-gate PRIMARY read. Behavior-neutral here: WORK_PACKAGE_TASK
    is PRIMARY-partition, so both resolve the identical primary dir.
    """
    from mission_runtime import MissionArtifactKind, is_primary_artifact_kind, placement_seam

    # Fail LOUD if a future reclassification moves WORK_PACKAGE_TASK off the
    # primary partition (NFR-004): the gate's WP-task read must stay on the same
    # single primary surface as the WP-task write, never silently a coord husk.
    if not is_primary_artifact_kind(MissionArtifactKind.WORK_PACKAGE_TASK):
        raise AcceptanceError(
            "Accept-gate WP-task read invariant violated: WORK_PACKAGE_TASK is no "
            "longer a PRIMARY-partition kind; the WP-task read dir must be resolved "
            "against its current partition (closeout N+1 / data-model.md)."
        )
    read_dir: Path = placement_seam(
        repo_root,
        feature,
        owned=owned,
    ).read_dir(MissionArtifactKind.WORK_PACKAGE_TASK)
    return read_dir


def _primary_anchor_feature_dir(
    repo_root: Path,
    feature: str,
    read_dir: Path,
    *,
    owned: OwnedCheckout | None = None,
) -> Path:
    """Return the primary-checkout mission dir anchoring ``AcceptanceSummary``.

    ``resolve_feature_dir_for_mission`` hands back the coord-aware READ
    directory — the coordination worktree once one is materialized. The
    summary's identity anchor (``AcceptanceSummary.feature_dir``) must stay on
    the primary checkout (status source of truth is feature metadata on main:
    ``_commit_acceptance_meta`` records acceptance into the primary
    ``meta.json``), while artifact/status reads stay coord-aware through
    ``_status_read_feature_dir``.

    The primary dir name can differ from the read dir name — backfilled legacy
    missions carry no ``-<mid8>`` suffix on the primary side while their coord
    mission dir does — so the anchor is derived from the mission *handle*,
    never recomposed from the read dir's name:

    1. literal handle → primary composition (covers canonical ``<slug>-<mid8>``
       names AND backfilled legacy names);
    2. handle resolver (mid8 / ULID / numeric prefix / human slug) → the
       primary directory it indexed;
    3. fall back to the resolved read dir rather than fail when no
       primary-side directory exists (identity/existence was already validated
       by the read resolution).

    read-side-seam-primary-primitive-closure-01KYKMMT WP05/FR-004/FR-015:
    step 1's composition is routed through the kind-aware seam
    (``PRIMARY_METADATA`` is a PRIMARY-partition kind, so it resolves the
    topology-blind primary dir directly -- it never consults the coord husk
    the *kind-blind* ``resolve_feature_dir_for_mission`` handed the caller's
    ``read_dir`` argument can land on, which is exactly why this function
    exists as a separate anchor).
    """
    from mission_runtime import MissionArtifactKind, placement_seam

    primary_candidate: Path = placement_seam(
        repo_root,
        feature,
        owned=owned,
    ).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    if primary_candidate.exists():
        return primary_candidate

    from specify_cli.context.mission_resolver import (
        AmbiguousHandleError,
        MissionNotFoundError,
        resolve_mission,
    )

    try:
        resolved = resolve_mission(feature, owned.owned_root if owned is not None else repo_root)
    except (AmbiguousHandleError, MissionNotFoundError):
        return read_dir
    resolved_primary: Path = resolved.feature_dir
    if resolved_primary.exists():
        return resolved_primary
    return read_dir


def _validate_wp_readiness(
    expected_wp_ids: list[str],
    snapshot_wps: dict[str, dict[str, Any]],
    events_path: Path,
    activity_issues: list[str],
) -> None:
    """WPs must be at an acceptable ending for acceptance (FR-005).

    Routed through the single :func:`~specify_cli.status_lanes.is_acceptable_ending`
    authority: ``approved``/``done`` unconditionally, plus a ``canceled`` WP that
    carries operator-authored provenance (read from this same coord-surface
    snapshot via the shared :func:`~specify_cli.status_lanes.has_operator_provenance`
    accessor). A synthetic cancellation or any non-terminal lane still produces
    an activity issue here (FR-003/FR-006); its FR-003-specific "operator-authored
    cancellation provenance required" diagnostic is surfaced by
    :meth:`AcceptanceSummary.outstanding`'s lane blockers.
    """
    if not (events_path.exists() and snapshot_wps):
        return
    for wp_id in expected_wp_ids:
        wp_snapshot = snapshot_wps.get(wp_id)
        if wp_snapshot is None:
            activity_issues.append(f"{wp_id}: no canonical state found in status.events.jsonl")
            continue
        lane = wp_snapshot.get("lane")
        if not is_acceptable_ending(str(lane), has_provenance=has_operator_provenance(wp_snapshot)):
            activity_issues.append(f"{wp_id}: canonical lane is '{lane}', expected 'approved' or 'done'")


def _target_branch_for_feature(feature_dir: Path) -> str | None:
    """Thin adapter over the single ``target_branch`` read authority (FR-008 / #2139)."""
    # str(...) narrows the cross-module Any mypy sees under this repo's
    # `follow_imports = "skip"` override for specify_cli.* (pyproject.toml);
    # value is already str | None here (the authority's real contract),
    # mirroring the same cast pattern in core/paths.py:723.
    value = read_target_branch_from_meta(feature_dir)
    return str(value) if value is not None else None


@dataclass
class _GatheredWorkPackages:
    """The WP-specific facts ``collect_feature_summary`` gathers (empty for a non-WP mission)."""

    lanes: dict[str, list[str]]
    work_packages: list[WorkPackageState] = field(default_factory=list)
    metadata_issues: list[str] = field(default_factory=list)
    canceled_wps: list[dict[str, str]] = field(default_factory=list)
    all_packages_acceptable: bool = False


def _gather_work_packages(
    repo_root: Path,
    feature: str,
    primary_slug: str,
    status_feature_dir: Path,
    activity_issues: list[str],
    *,
    strict_metadata: bool,
    owned: OwnedCheckout | None,
) -> _GatheredWorkPackages:
    gathered = _GatheredWorkPackages(lanes={lane: [] for lane in LANES})
    lanes = gathered.lanes
    implementers: dict[str, str | None] = {}
    generic_claimants: dict[str, str] = {}
    snapshot_wps = _collect_snapshot_wps(feature, status_feature_dir, activity_issues, implementers=implementers, generic_claimants=generic_claimants)
    # #3656: WP paths come from the placement seam, whose PRIMARY-partition
    # reads resolve against the seam's checkout root -- the owned checkout
    # root when owned, otherwise the MAIN repo root (it applies
    # get_main_repo_root to repo_root first). Anchor the relative WP path on
    # that same root, never the raw repo_root, so a linked-worktree invocation
    # does not raise ValueError from relative_to.
    from specify_cli.core.paths import get_main_repo_root

    wp_path_root = owned.owned_root if owned is not None else get_main_repo_root(repo_root)
    expected_wp_ids: list[str] = []
    for wp in _iter_work_packages(repo_root, primary_slug, owned=owned):
        wp_id = wp.work_package_id or wp.path.stem
        expected_wp_ids.append(wp_id)

        wp_snapshot = snapshot_wps.get(wp_id)
        state, wp_metadata_issues = build_work_package_state(
            wp,
            wp_id,
            wp_snapshot,
            wp_path_root=wp_path_root,
            strict_metadata=strict_metadata,
            implementer=implementers.get(wp_id),
            generic_claimant=generic_claimants.get(wp_id),
        )
        bucket_lane = state.lane
        if bucket_lane in lanes:
            lanes[bucket_lane].append(wp_id)
        else:
            lanes["planned"].append(wp_id)
        gathered.metadata_issues.extend(wp_metadata_issues)
        gathered.work_packages.append(state)

        # FR-002/NFR-003: an operator-canceled WP is reported separately (the
        # provenance/reason/actor/at read from the coord-surface snapshot that
        # ``status_feature_dir`` already resolves), decided per-WP at the
        # bucketing seam — the provenance-free lane bucket cannot carry it.
        canceled_entry = build_canceled_wp_report(wp_id, wp_snapshot)
        if canceled_entry is not None:
            gathered.canceled_wps.append(canceled_entry)

    _validate_wp_readiness(expected_wp_ids, snapshot_wps, status_feature_dir / EVENTS_FILENAME, activity_issues)

    # Provenance-aware terminality for the FR-009 unchecked-task normalization
    # (T007): the lane-only view cannot see whether a ``canceled`` WP is
    # operator-authored, so decide it here from the per-WP data. Mirrors the
    # ``_all_work_packages_terminal`` "no tracked WP → not terminal" guard.
    gathered.all_packages_acceptable = bool(gathered.work_packages) and all(
        is_acceptable_ending(state.lane, has_provenance=state.has_operator_provenance) for state in gathered.work_packages
    )
    return gathered


def collect_feature_summary(
    repo_root: Path,
    feature: str,
    *,
    strict_metadata: bool = True,
    mutate_matrix: bool = True,
    owned: OwnedCheckout | None = None,
    path_conventions_waiver_reason: str | None = None,
) -> AcceptanceSummary:
    # WP09/FR-001 (kind-correct): ``_primary_anchor_feature_dir`` only needs
    # the coord-aware existence/identity read described in its own docstring
    # ("identity/existence was already validated by the read resolution") —
    # the ``PRIMARY_METADATA`` home, not a specific artifact's content.
    from mission_runtime import MissionArtifactKind, placement_seam

    read_feature_dir = placement_seam(repo_root, feature, owned=owned).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    feature_dir = _primary_anchor_feature_dir(repo_root, feature, read_feature_dir, owned=owned)
    tasks_dir = feature_dir / "tasks"
    if not feature_dir.exists():
        raise AcceptanceError(f"Mission directory not found: {feature_dir}")

    # #1057 / squad Blocker 1: hard-reject a pre-3.0 lane-directory mission BEFORE
    # building the summary. WP tasks are a PRIMARY-partition kind, so they live on
    # the primary anchor dir; the legacy detector reads ``tasks/{lane}/`` there.
    # Without this guard the retired legacy reader degraded into an empty WP set →
    # vacuously ``all_done`` → ``accept`` auto-committed an unmigrated mission. The
    # raised ``Pre30LayoutError`` carries the ``spec-kitty upgrade`` instruction and
    # is surfaced as exit 1 by every acceptance/verify entrypoint.
    check_pre30_layout(feature_dir)

    branch, worktree_root, primary_repo_root, git_dirty_raw = _resolve_git_context(repo_root)

    status_feature_dir = _status_read_feature_dir(repo_root, feature, feature_dir, owned=owned)
    git_dirty = _accept_dirty_gate(
        git_dirty_raw,
        repo_root=repo_root,
        feature=feature,
        owned=owned,
    )

    activity_issues: list[str] = []
    skipped_checks: list[AcceptanceCheckDiagnostic] = []
    blocked_checks: list[AcceptanceCheckDiagnostic] = []

    # #2122: PRIMARY-partition reads (WP tasks/, planning artifacts) must key on
    # the canonical PRIMARY slug, not the raw handle (the already-resolved
    # primary anchor's name; STATUS reads stay coord-aware on the raw ``feature``, C-002).
    primary_slug = feature_dir.name

    # A non-WP workflow is vouched for by its real completed runtime and
    # declared artifacts, never by fabricating tasks, lanes or WP state: only
    # the WP-specific gathering varies, everything below is shared.
    from .non_wp_runtime import collect_non_wp_runtime_facts

    non_wp = collect_non_wp_runtime_facts(
        repo_root=repo_root,
        feature_dir=feature_dir,
        status_feature_dir=status_feature_dir,
        wp_tasks_dir=_wp_tasks_read_dir(repo_root, primary_slug, owned=owned),
        owned=owned,
    )
    if non_wp is None:
        gathered = _gather_work_packages(
            repo_root,
            feature,
            primary_slug,
            status_feature_dir,
            activity_issues,
            strict_metadata=strict_metadata,
            owned=owned,
        )
    else:
        gathered = _GatheredWorkPackages(lanes={lane: [] for lane in LANES})
        activity_issues.extend(non_wp.activity_issues)
    lanes = gathered.lanes
    metadata_issues = gathered.metadata_issues

    # FR-002 (#2085): PLANNING reads (spec/plan/tasks/research/data-model/quickstart)
    # resolve the PRIMARY surface via the WP01 kind-aware seam; the STATUS reads above
    # (status.events.jsonl) and below (acceptance-matrix via _check_lane_gates) stay on
    # the coord-aware status_feature_dir (C-002). The single status_feature_dir variable
    # is split per-partition WITHOUT renaming it (additive: a new planning_read_dir).
    planning_read_dir = _planning_read_dir(repo_root, primary_slug, owned=owned)

    if non_wp is None:
        unchecked_tasks = _find_unchecked_tasks(planning_read_dir / _tasks_file())
        clarification_files = [
            planning_read_dir / "spec.md",
            planning_read_dir / "plan.md",
            planning_read_dir / "quickstart.md",
            planning_read_dir / _tasks_file(),
            planning_read_dir / "research.md",
            planning_read_dir / "data-model.md",
        ]
    else:
        unchecked_tasks = []
        clarification_files = [planning_read_dir / name for name in non_wp.required_artifacts]
    needs_clarification = _check_needs_clarification(clarification_files)
    try:
        mission = get_mission_for_feature(feature_dir)
    except MissionError:
        mission = None

    # #3785 T012: the mission is fetched BEFORE _missing_artifacts so the optional
    # set is derived from the mission's declared artifacts.optional (SSOT, FR-006)
    # instead of a drifted hardcoded list. Nothing between depended on the old order.
    missing_required, missing_optional = _missing_artifacts(planning_read_dir, mission)
    if non_wp is not None:
        missing_required = non_wp.missing_artifacts

    path_violations, path_convention_warning, dedup_tokens = evaluate_path_conventions(
        mission,
        repo_root,
        feature_dir,
        planning_read_dir,
        strict_metadata=strict_metadata,
        candidate_source_roots=_approved_lane_source_roots(repo_root, feature_dir, lanes),
        holding_checkout=_planning_holding_checkout(repo_root, primary_slug, owned=owned),
        path_conventions_waiver_reason=path_conventions_waiver_reason,
    )
    if dedup_tokens:
        # FR-002: apply the dedup query result explicitly — evaluate_path_conventions
        # is a pure query and never mutates our list itself (summary_core.py).
        missing_optional = [entry for entry in missing_optional if normalize_path_token(entry) not in dedup_tokens]

    warnings = build_warnings(
        missing_optional=missing_optional,
        path_violations=path_violations,
        path_convention_warning=path_convention_warning,
    )

    # read-side-seam-primary-primitive-closure-01KYKMMT WP05/FR-015 (#2824
    # residual — the functional defect was already fixed in 6923d1d40; only
    # this comment was stale): ``read_feature_dir`` is the PRIMARY_METADATA
    # seam read (line 923 above) — it resolves the topology-blind PRIMARY dir
    # for EVERY topology, never the coordination worktree. ``lanes.json``
    # (``LANE_STATE``) is itself a PRIMARY-partition kind (C-001 — it travels
    # with tasks.md), so reading it off this PRIMARY anchor is correct, not a
    # husk risk. ``acceptance-matrix.json`` (``ACCEPTANCE_MATRIX``) is a
    # COORD-partition kind and is NOT read from this ``feature_dir`` argument
    # at all: ``_check_lane_gates`` -> ``_evaluate_acceptance_matrix`` resolves
    # its own coord-aware surface internally (``_acceptance_matrix_read_dir``,
    # gates_core.py), independent of the PRIMARY dir passed here.
    if non_wp is None:
        lane_gate_outcome = _check_lane_gates(
            repo_root,
            read_feature_dir,
            branch,
            activity_issues,
            skipped_checks,
            blocked_checks,
            mutate_matrix=mutate_matrix,
            owned=owned,
        )
    else:
        # No code lanes, so no acceptance matrix is ever produced.
        lane_gate_outcome = LaneGateOutcome(skip_reason=PLANNING_ARTIFACT_ONLY_SKIP_REASON)
    normalized_unchecked_tasks = _normalized_unchecked_tasks(unchecked_tasks, lanes, all_packages_acceptable=gathered.all_packages_acceptable)
    recommended_fix_order = _build_recommended_fix_order(
        lanes=lanes,
        metadata_issues=metadata_issues,
        activity_issues=activity_issues,
        unchecked_tasks=normalized_unchecked_tasks,
        needs_clarification=needs_clarification,
        missing_artifacts=missing_required,
        git_dirty=git_dirty,
        path_violations=path_violations,
        blocked_checks=blocked_checks,
    )

    return AcceptanceSummary(
        feature=feature,
        repo_root=repo_root,
        feature_dir=feature_dir,
        tasks_dir=tasks_dir,
        branch=branch,
        worktree_root=worktree_root,
        primary_repo_root=primary_repo_root,
        lanes=lanes,
        work_packages=gathered.work_packages,
        metadata_issues=metadata_issues,
        activity_issues=activity_issues,
        unchecked_tasks=normalized_unchecked_tasks,
        needs_clarification=needs_clarification,
        missing_artifacts=missing_required,
        optional_missing=missing_optional,
        git_dirty=git_dirty,
        path_violations=path_violations,
        warnings=warnings,
        skipped_checks=skipped_checks,
        blocked_checks=blocked_checks,
        recommended_fix_order=recommended_fix_order,
        canceled_wps=gathered.canceled_wps,
        acceptance_matrix_dir=lane_gate_outcome.matrix_dir,
        acceptance_matrix_gate_skip_reason=lane_gate_outcome.skip_reason,
        path_conventions_waiver_reason=path_conventions_waiver_reason,
    )


def choose_mode(preference: str | None, repo_root: Path) -> AcceptanceMode:
    if preference in {"pr", "local", "checklist"}:
        return preference
    try:
        remotes = run_git(["remote"], cwd=repo_root, check=False).stdout.strip().splitlines()
        if remotes:
            return "pr"
    except TaskCliError:
        pass
    return "local"


def resolve_acceptance_actor(actor: str | None) -> str:
    return (actor or os.getenv("USER") or os.getenv("USERNAME") or "system").strip()


def acceptance_lane_derivations(summary: AcceptanceSummary) -> dict[str, list[str]]:
    approved_wps = list(summary.lanes.get("approved", []))
    done_wps = list(summary.lanes.get("done", []))
    return {
        "accepted_wps": [*approved_wps, *done_wps],
        "approved_wps": approved_wps,
        "done_wps": done_wps,
        "merge_pending_wps": approved_wps,
    }


_WELL_KNOWN_INTEGRATION_BRANCHES = frozenset({"main", "master", "develop", "development", "2.x", "3.x"})


def _stamp_acceptance_record(
    summary: AcceptanceSummary,
    actor_name: str,
    mode: AcceptanceMode,
    parent_commit: str | None,
    *,
    lenient: bool = False,
) -> None:
    """FR-010: record acceptance only after the locked pre-stamp verdict re-check.

    ``record_acceptance`` (a pure ``meta.json`` filesystem write, no
    subprocess -- safe to run while the status lock is held) runs INSIDE
    :func:`~specify_cli.acceptance.matrix.locked_acceptance_verdict_guard`,
    which re-reads the acceptance matrix fresh under the SAME per-mission
    status lock :func:`~specify_cli.acceptance.matrix.
    locked_reread_splice_and_write` uses (C-004: keyed on
    ``acceptance_matrix_dir.name``) and refuses unless its verdict is
    ``pass``/``pass_pending_consolidation`` -- so a verdict a concurrent
    ``acceptance-verdict`` invocation commits AFTER the gate's splice but
    BEFORE this stamp is still caught (SC-005) instead of being silently
    accepted over.

    A planning-artifact-only mission never produces an acceptance matrix at
    all (:data:`~specify_cli.acceptance.gates_core.
    PLANNING_ARTIFACT_ONLY_SKIP_REASON`, the ONE case
    ``collect_feature_summary`` legitimately never evaluated the gate for) --
    that is the only case this guard is bypassed. Any OTHER
    ``acceptance_matrix_dir is None`` fails closed: this is a defensive
    posture, not a proven-unreachable path, since ``summary.ok`` being True
    with no matrix gate outcome recorded would itself be a latent bug this
    guard refuses to paper over.
    """
    matrix_dir = summary.acceptance_matrix_dir
    if matrix_dir is None:
        if summary.acceptance_matrix_gate_skip_reason == PLANNING_ARTIFACT_ONLY_SKIP_REASON:
            record_acceptance(
                summary.feature_dir,
                accepted_by=actor_name,
                mode=mode,
                from_commit=parent_commit,
                accept_commit=None,
                lenient=lenient,
                path_conventions_waiver_reason=summary.path_conventions_waiver_reason,
            )
            return
        raise AcceptanceError(
            "Cannot record acceptance: no acceptance-matrix gate outcome was recorded for "
            f"mission {summary.feature!r} and this is not a planning-artifact-only mission. "
            "Refusing to stamp acceptance without the FR-010 pre-stamp verdict re-check."
        )

    from specify_cli.acceptance.matrix import AcceptanceVerdictNotReadyError, locked_acceptance_verdict_guard
    from specify_cli.status import FeatureStatusLockTimeoutError

    try:
        with locked_acceptance_verdict_guard(summary.repo_root, matrix_dir):
            record_acceptance(
                summary.feature_dir,
                accepted_by=actor_name,
                mode=mode,
                from_commit=parent_commit,
                accept_commit=None,
                lenient=lenient,
                path_conventions_waiver_reason=summary.path_conventions_waiver_reason,
            )
    except AcceptanceVerdictNotReadyError as exc:
        raise AcceptanceError(f"Acceptance matrix verdict is not ready to accept: {exc}") from exc
    except FeatureStatusLockTimeoutError as exc:
        raise AcceptanceError(f"Acceptance matrix lock timed out while recording acceptance: {exc}") from exc


def _stamp_accept_commit(feature_dir: Path, accept_commit: str) -> bool:
    """Stamp *accept_commit* into ``meta.json`` (and the newest history entry) under the Mission lock.

    Returns ``False`` when the Mission has no ``meta.json`` (nothing to stamp, nothing to commit).
    A corrupt ``meta.json`` raises the typed ``MissionMetaReadError`` (FR-007 route).
    """

    def mutate(meta: dict[str, Any]) -> None:
        meta["accept_commit"] = accept_commit
        history = meta.get("acceptance_history", [])
        if history:
            history[-1]["accept_commit"] = accept_commit

    try:
        locked_update_meta(feature_dir, mutate)
    except FileNotFoundError:
        return False
    return True


def _record_parent_commit(feature_dir: Path) -> str | None:
    """Tip of the branch the acceptance record is written on (``accepted_from_commit``, #7550).

    ``rev-parse HEAD`` runs in the checkout that holds *feature_dir* (the placement seam's write
    home: the coordination worktree's Mission branch for a settled default Mission, the repository
    root checkout for a ``single_branch`` Mission on its own branch), never in the repository root
    checkout, whose HEAD is the target branch the record does not describe.
    """
    try:
        return run_git(["rev-parse", "HEAD"], cwd=feature_dir, check=False).stdout.strip() or None
    except (TaskCliError, OSError):
        return None


def accept_record_dir(repo_root: Path, mission_slug: str, *, owned: OwnedCheckout | None = None) -> Path:
    """The Mission directory accept writes its record into (the summary's ``feature_dir`` rule).

    The same resolution :func:`collect_feature_summary` uses: the placement seam's
    ``PRIMARY_METADATA`` home, anchored by :func:`_primary_anchor_feature_dir`.
    """
    from mission_runtime import MissionArtifactKind, placement_seam

    read_dir = placement_seam(repo_root, mission_slug, owned=owned).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    return _primary_anchor_feature_dir(repo_root, mission_slug, read_dir, owned=owned)


def accept_primary_ref(record_dir: Path, policy: Any) -> str | None:
    """The branch accept's PRIMARY commits land on (decision ``plan.design.accept-primary-leg-ref``).

    It is the unprotected branch checked out in the checkout that holds *record_dir*, so the
    acceptance-metadata commit and the residual PRIMARY leg land on the branch the record is
    written on (#7550): the Mission branch in the coordination worktree for a settled default
    Mission, the repository root checkout's branch otherwise. ``None`` (the router's own
    placement and protected-branch guard apply) for a protected or detached checkout or an
    unreadable one.
    """
    try:
        branch = str(run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=record_dir, check=False).stdout).strip()
    except (TaskCliError, OSError):
        return None
    if not branch or branch == "HEAD" or policy.is_protected(branch):
        return None
    return branch


@dataclass(frozen=True)
class _AcceptanceRecordCommit:
    """The outcome of committing the acceptance record (#7599 adds the branch it landed on)."""

    parent_commit: str | None
    accept_commit: str | None
    commit_created: bool
    #: The branch ``commit_for_mission`` committed the record on (its placement ref);
    #: ``None`` when no commit was made, so no "Next steps" line claims a branch it did not write.
    record_branch: str | None = None

    def as_tuple(self) -> tuple[str | None, str | None, bool]:
        return self.parent_commit, self.accept_commit, self.commit_created


def _commit_acceptance_meta(
    summary: AcceptanceSummary,
    actor_name: str,
    mode: AcceptanceMode,
    *,
    lenient: bool = False,
    owned: OwnedCheckout | None = None,
) -> tuple[str | None, str | None, bool]:
    """Record acceptance in meta.json and commit; return (parent_commit, accept_commit, commit_created).

    Compatibility wrapper over :func:`_record_and_commit_acceptance`, kept for existing callers and tests.
    """
    return _record_and_commit_acceptance(summary, actor_name, mode, lenient=lenient, owned=owned).as_tuple()


def _record_and_commit_acceptance(
    summary: AcceptanceSummary,
    actor_name: str,
    mode: AcceptanceMode,
    *,
    lenient: bool = False,
    owned: OwnedCheckout | None = None,
) -> _AcceptanceRecordCommit:
    """Record acceptance in meta.json and commit it; the outcome names the branch the commit landed on.

    The record is committed through the one placement-aware commit seam
    (:func:`_commit_acceptance_meta_via_router` → ``commit_for_mission`` with
    ``PRIMARY_METADATA``) on every topology (#7550). The seam commits on the
    branch that holds ``summary.feature_dir``: the Mission branch in the
    coordination worktree for a settled default Mission, the root checkout's
    branch for a ``single_branch`` Mission on its own branch, and the
    coordination worktree (materialised on demand, C-001 / FR-003) on a
    protected primary. Protection provenance flows through
    ``ProtectionPolicy.resolve`` (FR-007 / FR-009). There is no second, raw
    ``git add`` path: staging a placement-resolved path from the repository
    root checkout hit the git-ignored ``.worktrees/`` directory. ``owned`` is
    the validated owned-checkout fact the CLI edge resolved ``summary.feature_dir``
    with; the commit resolves its placement against the same fact.

    WP02 / FR-010 / C-003: the ``record_acceptance`` write (and ONLY that
    write -- never the git commit, which stays OUTSIDE any lock span)
    happens inside :func:`_stamp_acceptance_record`'s locked pre-stamp
    verdict re-check.
    """
    from specify_cli.git.protection_policy import ProtectionPolicy

    policy = ProtectionPolicy.resolve(summary.repo_root)
    parent_commit = _record_parent_commit(summary.feature_dir)

    _stamp_acceptance_record(summary, actor_name, mode, parent_commit, lenient=lenient)

    return _route_acceptance_record(
        repo_root=summary.repo_root,
        mission_slug=summary.feature,
        meta_path=summary.feature_dir / "meta.json",
        policy=policy,
        parent_commit=parent_commit,
        primary_ref=accept_primary_ref(summary.feature_dir, policy),
        owned=owned,
    )


def _route_meta_commit(
    *,
    repo_root: Path,
    mission_slug: str,
    meta_path: Path,
    policy: Any,
    message: str,
    primary_ref: str | None,
    owned: OwnedCheckout | None = None,
) -> CommitRouterResult:
    """Commit *meta_path* through ``commit_for_mission`` (``PRIMARY_METADATA``).

    Any other exception the commit seam raises (git, placement, materialisation) becomes the named
    refusal :class:`AcceptanceRecordCommitError` (#7550): the record is already written, so the
    operator gets the code and the remedy, never a traceback. A corrupt ``meta.json``
    (``MissionMetaReadError``) propagates as itself.
    """
    from mission_runtime import MissionArtifactKind
    from specify_cli.coordination.commit_router import commit_for_mission
    from specify_cli.core.paths import MissionMetaReadError

    try:
        return commit_for_mission(
            repo_root=repo_root,
            mission_slug=mission_slug,
            files=(meta_path,),
            message=message,
            policy=policy,
            # meta.json is PRIMARY_METADATA (write-surface-coherence WP02 / T009):
            # the placement seam resolves the branch that holds it.
            kind=MissionArtifactKind.PRIMARY_METADATA,
            primary_ref=primary_ref,
            owned=owned,
        )
    except MissionMetaReadError:
        # A corrupt ``meta.json`` keeps its typed fail-closed error (FR-007 / NFR-003).
        raise
    except Exception as exc:  # translated, never swallowed: the refusal carries the cause
        raise AcceptanceRecordCommitError(mission_slug, meta_path, f"{type(exc).__name__}: {exc}") from exc


def _commit_accept_commit_stamp(
    *,
    repo_root: Path,
    mission_slug: str,
    meta_path: Path,
    policy: Any,
    primary_ref: str | None,
    owned: OwnedCheckout | None,
) -> None:
    """Second commit: record the ``accept_commit`` SHA back into ``meta.json``; best-effort.

    The acceptance commit already landed, so a failure here only warns (T088 / D8): it never
    turns into the ``ACCEPT_RECORD_COMMIT_FAILED`` refusal of the first commit.
    """
    try:
        second_result = _route_meta_commit(
            repo_root=repo_root,
            mission_slug=mission_slug,
            meta_path=meta_path,
            policy=policy,
            message=f"Record acceptance commit for {mission_slug}",
            primary_ref=primary_ref,
            owned=owned,
        )
    except AcceptanceRecordCommitError as exc:
        logger.warning("accept: recording accept_commit for %s did not land: %s", mission_slug, exc)
        return
    for surface in second_result.surfaces:
        if surface.status not in ("committed", "unchanged"):
            logger.warning(
                "accept: recording accept_commit on %s (%s) for %s did not land (%s): %s",
                surface.surface,
                surface.branch,
                mission_slug,
                surface.status,
                surface.diagnostic or "no diagnostic available",
            )


def _commit_acceptance_meta_via_router(
    *,
    repo_root: Path,
    mission_slug: str,
    meta_path: Path,
    policy: Any,
    parent_commit: str | None,
    primary_ref: str | None = None,
    owned: OwnedCheckout | None = None,
) -> tuple[str | None, str | None, bool]:
    """Commit the acceptance record through ``commit_for_mission``; return (parent_commit, accept_commit, commit_created).

    Compatibility wrapper over :func:`_route_acceptance_record`, kept for existing callers and tests.
    """
    return _route_acceptance_record(
        repo_root=repo_root,
        mission_slug=mission_slug,
        meta_path=meta_path,
        policy=policy,
        parent_commit=parent_commit,
        primary_ref=primary_ref,
        owned=owned,
    ).as_tuple()


def _route_acceptance_record(
    *,
    repo_root: Path,
    mission_slug: str,
    meta_path: Path,
    policy: Any,
    parent_commit: str | None,
    primary_ref: str | None = None,
    owned: OwnedCheckout | None = None,
) -> _AcceptanceRecordCommit:
    """Commit the acceptance record through ``commit_for_mission`` (the only commit path, #7550).

    ``commit_for_mission`` resolves the placement and materialises the
    coordination worktree on demand (C-001).

    ``policy`` accepts any object satisfying the ``_ProtectionPolicyProtocol``
    structural protocol in ``commit_router`` (duck-typed; always a ``ProtectionPolicy``
    instance at runtime — using ``Any`` avoids a cross-module Protocol import).
    """
    from specify_cli.coordination.commit_outcome import render_commit_outcome

    router_result = _route_meta_commit(
        repo_root=repo_root,
        mission_slug=mission_slug,
        meta_path=meta_path,
        policy=policy,
        message=f"Accept {mission_slug}",
        primary_ref=primary_ref,
        owned=owned,
    )
    # T088 (contract rule 6): render through the shared trio rather than
    # formatting surfaces by hand. The render is an additional, non-blocking
    # trace of the SAME outcome the refusal below describes.
    for line in render_commit_outcome(router_result):
        logger.debug("accept: %s", line)

    if router_result.status == "unchanged":
        return _AcceptanceRecordCommit(parent_commit, None, False)

    if router_result.status not in ("committed",):
        raise AcceptanceRecordCommitError(mission_slug, meta_path, f"commit status {router_result.status}: {router_result.diagnostic or 'no diagnostic available'}")

    accept_commit: str | None = router_result.commit_hash

    # Corruption surfaces as the typed ``MissionMetaReadError`` and PROPAGATES
    # (swallowing it would silently skip stamping ``accept_commit`` into meta.json).
    if accept_commit and _stamp_accept_commit(meta_path.parent, accept_commit):
        _commit_accept_commit_stamp(repo_root=repo_root, mission_slug=mission_slug, meta_path=meta_path, policy=policy, primary_ref=primary_ref, owned=owned)

    # #7599: the placement ref is the branch the commit seam committed the record on (the
    # unprotected checkout's branch via ``primary_ref``, else the seam's own placement).
    return _AcceptanceRecordCommit(parent_commit, accept_commit, True, record_branch=router_result.placement_ref or None)


def _build_acceptance_instructions(
    summary: AcceptanceSummary,
    mode: AcceptanceMode,
    branch: str,
    is_integration_branch: bool,
    *,
    landed_by_consolidate: bool = False,
    lands_by_consolidation: bool = False,
    lanes_to_consolidate: bool = False,
    record_branch: str | None = None,
) -> tuple[list[str], list[str]]:
    """Build human-readable next-step and cleanup instruction lists.

    ``landed_by_consolidate``: *branch* is a protected single_branch Mission's minted
    branch, which ``spec-kitty consolidate`` lands on the target and then removes.

    ``lands_by_consolidation``: the Mission's topology is coordination-bearing, so
    `spec-kitty consolidate` is how it lands and no pull request is opened for it
    (#6450 item 6: the integration-branch arm used to say "Push and open a pull
    request if needed" on a topology where that instruction cannot be followed).

    ``lanes_to_consolidate`` / ``record_branch`` (#7599): the Mission still has lanes
    to consolidate, and the branch its acceptance record was committed to. The local
    integration-branch arm says "No merge needed" only when nothing remains to
    consolidate; otherwise it names *record_branch* (falling back to *branch*) and
    ``spec-kitty consolidate``.
    """
    instructions: list[str] = []
    cleanup_instructions: list[str] = []

    if mode == "pr":
        if is_integration_branch and lands_by_consolidation:
            # #6450 (6): a coordination-bearing Mission is landed by consolidate; the
            # coordination branch is internal, so there is no pull request to open.
            # #7599 fold: name the branch the record was committed to, or none.
            recorded = "Acceptance passed." if record_branch is None else f"Acceptance recorded on `{record_branch}`."
            instructions.append(
                f"{recorded} This Mission lands through "
                f"`spec-kitty consolidate --mission {summary.feature}`; its coordination "
                f"branch is internal and that command lands it."
            )
        elif is_integration_branch:
            instructions.append(f"Acceptance recorded on integration branch `{branch}`. Push and open a pull request if needed.")
        else:
            instructions.extend(
                [
                    f"Review the acceptance commit on branch `{branch}`.",
                    f"Run the mission consolidation when ready: `spec-kitty consolidate --mission {summary.feature}`",
                    "After merge, run /spec-kitty-mission-review and the retrospective workflow.",
                ]
            )
    elif mode == "local":
        instructions.extend(_local_mode_lines(summary, branch, is_integration_branch, lanes_to_consolidate=lanes_to_consolidate, record_branch=record_branch))
    else:  # checklist
        instructions.append(f"All checks passed. Recommended next step: `spec-kitty consolidate --mission {summary.feature}`.")

    if mode == "pr":
        if lanes_to_consolidate:
            # #8009: acceptance precedes consolidation for a Mission that lands through it; the lanes stay.
            cleanup_instructions.append(
                f"Lane cleanup is deferred to `spec-kitty consolidate --mission {summary.feature}`: this Mission lands "
                "through consolidate, which still reads its lanes and removes them after the verified landing. If the "
                f"pull request's merge lands it instead, record that merge (`spec-kitty migrate backfill-merge-commit "
                f"--mission {summary.feature} --merge-commit <sha>`) and the lanes are released to `{_PRUNE_BACKSTOP}`."
            )
            return instructions, cleanup_instructions
        # FR-036: pr mode removes absorbed lanes itself; no raw ``git worktree remove`` / ``git branch -d``.
        cleanup_instructions.append(f"Lanes the pushed pull request head does not carry yet stay in place; after it lands, run `{_PRUNE_BACKSTOP}`.")
        return instructions, cleanup_instructions
    if summary.worktree_root != summary.primary_repo_root:
        # #7327: like the pr arm (FR-036), never hand the operator a raw
        # ``git worktree remove`` recipe; the guarded removal is the CLI's own,
        # with the prune backstop behind it.
        cleanup_instructions.append(f"After merging, reap the landed worktree with `{_PRUNE_BACKSTOP}`.")
    if landed_by_consolidate:
        cleanup_instructions.append(
            f"`spec-kitty consolidate` lands the Mission branch `{branch}` onto its target branch and removes it; there is nothing to delete by hand."
        )
    elif not is_integration_branch:
        cleanup_instructions.append(
            f"`spec-kitty consolidate --mission {summary.feature}` owns the Mission branch removal through its "
            f"guarded cleanup; run `{_PRUNE_BACKSTOP}` for anything it leaves behind."
        )

    return instructions, cleanup_instructions


_PRUNE_BACKSTOP = "spec-kitty doctor workspaces --prune"


def _local_mode_lines(
    summary: AcceptanceSummary,
    branch: str,
    is_integration_branch: bool,
    *,
    lanes_to_consolidate: bool,
    record_branch: str | None,
) -> list[str]:
    """The local-mode "Next steps" (#7599: "No merge needed" only when nothing remains to consolidate)."""
    if not is_integration_branch:
        return [
            f"Acceptance passed. Run the mission consolidation: `spec-kitty consolidate --mission {summary.feature}`",
            "After merge, run /spec-kitty-mission-review and the retrospective workflow.",
        ]
    if lanes_to_consolidate:
        lands_through = f"This Mission lands through `spec-kitty consolidate --mission {summary.feature}`; run it next."
        if record_branch is None:
            return [f"Acceptance passed. {lands_through}"]
        return [f"Acceptance recorded on `{record_branch}`. {lands_through}"]
    return [f"Acceptance recorded directly on `{branch}`. No merge needed."]


def _pr_head_remote(repo_root: Path, branch: str) -> str:
    """The remote the PR head is pushed to: ``branch.<b>.remote``, else ``origin``."""
    configured = run_git(["config", "--get", f"branch.{branch}.remote"], cwd=repo_root, check=False).stdout.strip()
    return configured if configured and configured != "." else "origin"


def pr_mode_lane_cleanup(
    repo_root: Path,
    feature_dir: Path,
    branch: str,
    *,
    canceled_wp_ids: frozenset[str],
    defer_to_consolidate: bool,
    probe: Callable[[Sequence[Path]], ProcessProbeResult] | None = None,
) -> LaneCleanupReport | None:
    """FR-036 / SC-006: remove every code lane the pushed PR head absorbs, before the PR merges (unless the Mission retains it).

    The landing proof is the PR head's tracking ref ``refs/remotes/<remote>/<branch>``; each lane goes
    through the lane-cleanup module bound to ``guarded_landed_removal``. A lane the pushed head does
    not carry is kept with the guard's code (``NOT_LANDED_ON_NAMED_REMOTE``), a missing tracking ref
    keeps every lane (``LANDING_REF_UNNAMED``). ``None`` when the Mission has no ``lanes.json``.

    #7931: a lane whose work packages are all in *canceled_wp_ids* and that a live lane depends on
    is kept, branch, worktree and lane-tip ref alike (``CANCELED_DEPENDENCY_LANE_KEPT``):
    ``consolidate`` reads it to subtract its commits from the dependent lane, and refuses when it
    is missing. This holds for the work package statuses as they stand when accept runs.
    ``consolidate`` judges the lane again under the same guard after the landing: a canceled lane
    that holds commits stays kept.

    #8009 (operator ruling 2026-12-07: acceptance precedes consolidation for a Mission whose landing
    mechanism is consolidation): with *defer_to_consolidate*, every lane that is not fully canceled
    is kept too (``CLEANUP_DEFERRED_TO_CONSOLIDATE``), because ``consolidate`` still reads it to
    attribute the approved work and refuses when it is missing. Only a fully canceled lane no live
    lane depends on is cleaned up here. A Mission that lands through the pull-request merge keeps
    the FR-036 cleanup unchanged.
    """
    from specify_cli.consolidation import lane_cleanup
    from specify_cli.consolidation import canceled_dependency_lane_ids
    from specify_cli.coordination.coherence import CheckoutRole, residue_context_or_strictest
    from specify_cli.core.paths import resolve_merge_retention
    from specify_cli.lanes.compute import lane_fully_canceled
    from specify_cli.lanes.persistence import read_lanes_json
    from specify_cli.workspace.process_probe import processes_with_cwd_under

    manifest = read_lanes_json(feature_dir)
    if manifest is None:
        return None
    # The Mission's own retention policy (meta.json) governs, exactly as it does for consolidate; a
    # corrupt meta.json raises (MissionMetaReadError) before any lane is touched.
    decision = resolve_merge_retention(feature_dir, explicit_delete_branch=None, explicit_remove_worktree=None)
    retention = lane_cleanup.LaneRetention(remove_worktree=decision.remove_worktree, delete_branch=decision.delete_branch)
    items = lane_cleanup.plan_lane_cleanup(manifest, repo_root=repo_root)
    held = canceled_dependency_lane_ids(manifest, canceled_wp_ids)
    deferred = frozenset(lane.lane_id for lane in manifest.lanes if not lane_fully_canceled(lane, canceled_wp_ids)) if defer_to_consolidate else frozenset()
    kept = [
        lane_cleanup.kept_canceled_dependency_lane(item) if item.lane_id in held else lane_cleanup.kept_for_consolidate(item)
        for item in items
        if item.lane_id in held or item.lane_id in deferred
    ]
    items = tuple(item for item in items if item.lane_id not in held and item.lane_id not in deferred)
    remote = _pr_head_remote(repo_root, branch)
    landing = lane_cleanup.RemoteRef(remote=remote, ref=f"refs/remotes/{remote}/{branch}")
    context = residue_context_or_strictest(repo_root, manifest.mission_slug, CheckoutRole.LANE)
    # #7747 (G1): the Mission slug makes the landing proof set aside the bookkeeping a lane never authored.
    remover = lane_cleanup.GuardedLaneRemover(repo_root, context=context, probe=probe or processes_with_cwd_under, mission_slug=manifest.mission_slug)
    report = lane_cleanup.apply(items, remover, landing=landing, retention=retention)
    return lane_cleanup.LaneCleanupReport(results=(*kept, *report.results)) if kept else report


def _pr_mode_cleanup_lines(summary: AcceptanceSummary, branch: str, *, defer_to_consolidate: bool) -> list[str]:
    """The cleanup report lines of a committed pr-mode acceptance; never raises (a failed cleanup is a note)."""
    from specify_cli.consolidation import acceptably_canceled_wp_ids

    try:
        # The one source consolidate reads for its own hold (operator-provenance cancels only), not the
        # summary's broader canceled bucket, so accept and consolidate judge the same lanes (#7941).
        canceled = frozenset(acceptably_canceled_wp_ids(summary.primary_repo_root, summary.feature))
        report = pr_mode_lane_cleanup(summary.primary_repo_root, summary.feature_dir, branch, canceled_wp_ids=canceled, defer_to_consolidate=defer_to_consolidate)
    except (OSError, RuntimeError, ValueError, CorruptLanesError) as exc:  # the acceptance is committed: report, never raise
        return [f"Lane cleanup did not run ({exc}); run `{_PRUNE_BACKSTOP}` after the pull request lands."]
    return report.render_lines() if report is not None else []


def _lands_by_consolidation(feature_dir: Path) -> bool:
    """Whether the Mission's topology is coordination-bearing (#6450 item 6).

    ``coord``/``lanes_with_coord`` Missions land through ``spec-kitty consolidate``;
    their coordination branch is internal, so an acceptance summary must not tell the
    operator to push it and open a pull request. Read from the same stored ``meta.json``
    the target-branch and minted-branch decisions already use — a Mission that records a
    ``coordination_branch`` is coordination-bearing whatever its explicit ``topology``
    spelling is.
    """
    from specify_cli.mission_metadata import load_meta_or_empty

    meta = load_meta_or_empty(feature_dir)
    return bool(meta.get("coordination_branch")) or str(meta.get("topology") or "") in {
        "coord",
        "lanes_with_coord",
    }


def _has_lanes_to_consolidate(feature_dir: Path, *, lands_by_consolidation: bool) -> bool:
    """Whether the Mission still has lanes for ``spec-kitty consolidate`` to land (#7599).

    Read from data already on disk, with no git read. The recorded landing
    (:func:`mission_runtime.landing.mission_has_landed`) is the only proof that nothing
    is left: a work package's ``done`` lane is not, since ``approved -> done`` and an
    unforced ``in_review -> done`` happen outside ``consolidate``. Until the landing,
    a coordination-bearing Mission and a Mission with a code (non-planning) lane in
    ``lanes.json`` land through ``consolidate``. An unreadable ``lanes.json`` answers
    ``False``: the acceptance gates own that refusal.
    """
    from mission_runtime import mission_has_landed
    from specify_cli.lanes.compute import is_planning_lane
    from specify_cli.lanes.persistence import read_lanes_json

    if mission_has_landed(feature_dir):
        return False
    if lands_by_consolidation:
        return True
    try:
        manifest = read_lanes_json(feature_dir)
    except CorruptLanesError:
        return False
    return manifest is not None and any(not is_planning_lane(lane) for lane in manifest.lanes)


def mission_lands_through_consolidation(feature_dir: Path) -> bool:
    """Whether the not-yet-landed Mission in *feature_dir* still lands through ``spec-kitty consolidate`` (#8009).

    Coordination-bearing, or a code lane in ``lanes.json``, and no recorded landing
    (:func:`_has_lanes_to_consolidate`). Acceptance precedes consolidation for such a Mission
    (operator ruling 2026-12-07): ``accept --mode pr`` defers lane cleanup to it, and
    ``doctor workspaces --prune`` does not treat its lanes as released.
    """
    return _has_lanes_to_consolidate(feature_dir, lands_by_consolidation=_lands_by_consolidation(feature_dir))


def _consolidate_lands_branch(summary: AcceptanceSummary, branch: str, target_branch: str | None) -> bool:
    """True when *branch* is the minted branch of a protected single_branch Mission."""
    if not target_branch or branch == target_branch:
        return False
    from specify_cli.lanes.single_branch_landing import minted_branch_from_meta
    from specify_cli.mission_metadata import load_meta_or_empty

    # ``minted_branch_from_meta`` comes from a mypy-skipped module (#7334): the
    # typed local keeps the return honest instead of leaking ``Any``.
    minted: str | None = minted_branch_from_meta(load_meta_or_empty(summary.feature_dir), target_branch)
    return minted == branch


def perform_acceptance(
    summary: AcceptanceSummary,
    *,
    mode: AcceptanceMode,
    actor: str | None,
    tests: Sequence[str] | None = None,
    auto_commit: bool | None = None,
    lenient: bool = False,
    owned: OwnedCheckout | None = None,
    pr_landed: bool = False,
) -> AcceptanceResult:
    """Record the acceptance and build its next steps.

    *pr_landed*: the Mission's pull-request merge is declared and verified (``accept --mode pr
    --merge-commit``), so the PR merge is its landing and nothing is left for ``consolidate``: pr-mode
    lane cleanup runs (FR-036) instead of deferring to ``consolidate`` (#8009).
    """
    if auto_commit is None:
        auto_commit = get_auto_commit_default(summary.repo_root)

    if mode != "checklist" and not summary.ok:
        raise AcceptanceError(ACCEPTANCE_CHECKS_FAILED_MESSAGE)

    actor_name = resolve_acceptance_actor(actor)
    timestamp = now_utc_stamp()

    record_commit = _AcceptanceRecordCommit(None, None, False)

    if auto_commit and mode != "checklist":
        record_commit = _record_and_commit_acceptance(summary, actor_name, mode, lenient=lenient, owned=owned)
    parent_commit, accept_commit, commit_created = record_commit.as_tuple()

    branch = summary.branch or summary.feature
    # FR-008 / #2139: delegate to the single target_branch read authority
    # (via the local thin adapter) instead of re-embedding a raw
    # ``load_meta(...).get("target_branch")`` extraction here.
    _target_branch = _target_branch_for_feature(summary.feature_dir)
    is_integration_branch = branch == _target_branch or (_target_branch is None and branch in _WELL_KNOWN_INTEGRATION_BRANCHES)

    landed_by_consolidate = _consolidate_lands_branch(summary, branch, _target_branch)
    lands_by_consolidation = _lands_by_consolidation(summary.feature_dir)
    lanes_to_consolidate = not pr_landed and _has_lanes_to_consolidate(summary.feature_dir, lands_by_consolidation=lands_by_consolidation)
    instructions, cleanup_instructions = _build_acceptance_instructions(
        summary,
        mode,
        branch,
        is_integration_branch,
        landed_by_consolidate=landed_by_consolidate,
        lands_by_consolidation=lands_by_consolidation,
        lanes_to_consolidate=lanes_to_consolidate,
        record_branch=record_commit.record_branch,
    )

    if mode == "pr" and commit_created:
        cleanup_instructions.extend(_pr_mode_cleanup_lines(summary, branch, defer_to_consolidate=lanes_to_consolidate))

    notes: list[str] = []
    if accept_commit:
        notes.append(f"Acceptance commit: {accept_commit}")
    if parent_commit:
        notes.append(f"Accepted from parent commit: {parent_commit}")
    if tests:
        notes.append("Validation commands:")
        notes.extend(f"  - {cmd}" for cmd in tests)

    lane_derivations = acceptance_lane_derivations(summary)

    return AcceptanceResult(
        summary=summary,
        mode=mode,
        accepted_at=timestamp,
        accepted_by=actor_name,
        parent_commit=parent_commit,
        accept_commit=accept_commit,
        commit_created=commit_created,
        instructions=instructions,
        cleanup_instructions=cleanup_instructions,
        notes=notes,
        accepted_wps=lane_derivations["accepted_wps"],
        approved_wps=lane_derivations["approved_wps"],
        done_wps=lane_derivations["done_wps"],
        merge_pending_wps=lane_derivations["merge_pending_wps"],
        canceled_wps=summary.canceled_wps,
    )


__all__ = [
    "ACCEPTANCE_CHECKS_FAILED_MESSAGE",
    "ACCEPTANCE_HISTORY_FIELD",
    "ACCEPTANCE_PROVENANCE_FIELDS",
    "AcceptanceError",
    "AcceptanceMode",
    "AcceptanceResult",
    "AcceptanceSummary",
    "acceptance_lane_derivations",
    "ArtifactEncodingError",
    "EncodingBackupCollisionError",
    "WorkPackageState",
    "choose_mode",
    "mission_lands_through_consolidation",
    "collect_feature_summary",
    "normalize_feature_encoding",
    "perform_acceptance",
    "resolve_acceptance_actor",
]
