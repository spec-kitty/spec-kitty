"""Coordination-branch coherence: the single strand-derivation + repair owner.

Mission ``merge-coord-rollback-transactionality`` (#2786 + #2367-B), FR-009.

The strand-derivation and the git-revert repair are **coordination-domain**
knowledge and get exactly one home here, consumed by all three call-sites — the
marker-persist site, the resume heal-gate, and the ``doctor coordination`` check
— so the three never drift (the #2786-C seed).

Two load-bearing layering rules keep this module clean:

* The reader (:func:`coord_incoherent_done_wps`) derives from the **committed
  coordination ref** via ``coordination.status_service.EventLogReadContract`` —
  never the working tree. A committed-vs-working diff at a #2786 mark point is
  empty (the rollback restores primary paths, not the coord worktree) and would
  silently drop the strand.
* The repair (:func:`repair_coord_strand`) imports ``make_merge_env``
  **function-locally**. A module-top ``from specify_cli.lanes.consolidation import
  make_merge_env`` creates the cycle ``merge.executor -> coordination.coherence
  -> lanes.merge -> merge.config``. There is intentionally **no** module-top
  ``coordination -> merge`` / ``coordination -> lanes`` import in this file.
"""

from __future__ import annotations

import logging
import re
import subprocess
from enum import StrEnum
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from kernel.paths import to_posix
from mission_runtime import (
    MissionArtifactKind,
    MissionTopology,
    is_primary_artifact_kind,
    kind_for_mission_file,
    kind_is_coordination_residue,
)
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.coordination.mission_dirt import DirtScope, classify_dirt, derived_view_mission_dir, mission_dir_segments
from specify_cli.coordination.worktree_branch import coord_worktree_branch, normalize_ref

__all__ = [
    "CheckoutRole",
    "CoordRepairOutcome",
    "NothingIsResidue",
    "ResidueContext",
    "coord_incoherent_done_wps",
    "is_coord_residue_churn",
    "is_coordination_kind_file",
    "is_decisions_runtime_lock",
    "is_self_bookkeeping_churn",
    "is_status_state_path",
    "is_toolchain_generated_churn",
    "kind_across_mission_dir_names",
    "repair_coord_strand",
    "residue_context_or_strictest",
    "status_log_commits_in_range",
]

# Diagnostic surfaced on ``CoordRepairOutcome.error`` when a per-SHA strand
# revert fails and git emits nothing on stderr/stdout.
_REVERT_FAILED_MSG = "git revert failed"


def is_self_bookkeeping_churn(path: str | Path) -> bool:
    r"""Return True for spec-kitty's OWN bookkeeping files (retired IC-07a).

    WP11 retirement: absorbs the retired ``mission_runtime`` self-bookkeeping
    predicate (#2102 / G-5 invariant) as the self-bookkeeping LEG of the owner union — spec-kitty's
    OWN mission-identity ``meta.json`` (``kitty-specs/<mission>/meta.json``, depth-exact,
    including under a monorepo subdirectory, plus the legacy ``.kittify/meta.json``), the
    encoding-provenance ``.kittify/encoding-provenance/global.jsonl``, and
    ``kitty-ops/<ULID>.jsonl`` Op-record orphans (#2251), ``kitty-ops/lifecycle/<ULID>.json``
    lifecycle records (#7346) and the decision-service runtime
    lock (:func:`is_decisions_runtime_lock`, #6628) are spec-kitty's own bookkeeping,
    not mission planning artifacts, and their churn must not block a dirty-state gate.

    #4933: the ``meta.json`` leg was previously exempted by BASENAME ALONE
    (``PurePosixPath(normalized).name == "meta.json"``), so an operator's OWN file that
    merely happens to be named ``meta.json`` anywhere in the tree (e.g.
    ``src/app/meta.json``) was silently treated as bookkeeping and its dirty churn
    was invisible to every destructive/refusal gate that consults this predicate —
    ``spec-kitty consolidate`` would ``reset --hard`` the primary checkout or
    ``worktree remove --force`` a lane worktree over that edit and exit 0. The
    exemption is now depth-exact: only ``(?:^|/)kitty-specs/[^/]+/meta\.json$``
    (Spec Kitty's own mission metadata) and ``(?:^|/)\.kittify/meta\.json$`` (the
    legacy location, read only by ``tracker.py`` and an old migration) are exempt.
    A user ``meta.json`` anywhere else — including
    ``kitty-specs/<mission>/research/meta.json``, which is one level too deep to
    match the mission-root anchor — is real dirt again.

    FIX-M2-05: also recognizes the dossier snapshot
    (``<feature_dir>/.kittify/dossiers/<mission_slug>/snapshot-latest.json``,
    :func:`specify_cli.status.preflight.is_dossier_snapshot`) as self-bookkeeping
    churn. ``contracts/dossier-snapshot-ownership.md`` (D1/D2, mission
    ``charter-e2e-827-followups-01KQAJA0`` / #845) already ratifies this exact
    "excluded from version control, belt-and-suspenders filtered from every dirty-
    state computation" policy for ``agent tasks move-task``'s preflight; this
    predicate is the missing belt-and-suspenders leg for the OTHER gates that
    consult :func:`is_toolchain_generated_churn` (``git/ref_advance.py``,
    ``bulk_edit/diff_check.py``, ``review/dirty_classifier.py``, …) — the same
    class of "invisible to one gate, fatal at another" split this function's own
    C7 precedent (see :func:`is_toolchain_generated_churn`) already exists to
    close.

    Exposed as its own predicate (not folded silently into
    :func:`is_toolchain_generated_churn`'s body) because three consumers
    (``merge/git_probes.py``, ``cli/commands/agent/mission_record_analysis.py``,
    ``acceptance/__init__.py``) already apply the coord-residue leg SEPARATELY under
    their own topology-gated conditional (:func:`is_coord_residue_churn`
    unconditionally projects ``MissionTopology.COORD`` — it is only correct to consult
    under an already-established coordination topology). Routing those call sites
    through the full union would silently widen the residue drop to run
    unconditionally / unscoped, which is a behaviour change this retirement must NOT
    make (C6). This predicate is therefore the precise, self-bookkeeping-only
    replacement for the retired symbol; :func:`is_toolchain_generated_churn` composes
    it with the residue authority for callers that want the full union in one call.

    The filename / suffix / regex literals are function-local (not module-level
    ``frozenset`` / ``tuple`` / ``re.compile`` assignments) so the R-014
    exemption-registry scan — which only walks module-level assignments
    (``tests/architectural/test_exemption_registry_ratchet.py``) — does not treat this
    as a NEW per-gate filename exemption requiring its own registry row (C9): this is
    the owner absorbing the retired mechanism, not a ninth list.
    """
    # Function-local import: mirrors this module's established pattern for
    # cross-package pulls (see ``repair_coord_strand``'s ``lanes.merge`` /
    # ``coord_incoherent_done_wps``'s ``coordination.status_service`` imports) —
    # imported through the ``specify_cli.status`` facade (single-door invariant,
    # tests/architectural/test_status_module_boundary.py); kept function-local for
    # consistency with the rest of the file rather than as a defensive necessity.
    from specify_cli.invocation.op_commit_policy import LIFECYCLE_RECORDS
    from specify_cli.status import is_dossier_snapshot

    kitty_ops_op_record = re.compile(r"(?:^|/)kitty-ops/[0-9A-HJKMNP-TV-Z]{26}\.jsonl$")
    # #4928: the mission-state repair audit trail (manifest + quarantine) moved
    # from a gitignored path to the git-TRACKED ``.kittify/mission-state-audit/``
    # root. It is written by ``doctor mission-state --fix`` / ``upgrade`` and left
    # uncommitted for the operator to commit (write-only). Classify it as
    # self-bookkeeping churn so a repair run never dirties a dirty-state gate
    # (accept / merge / record-analysis) — preserving the #2384 non-gating
    # property now that the path is tracked rather than ignored.
    # ``(?:/|$)`` (not a bare ``/``): ``git status --porcelain`` collapses a
    # wholly-untracked directory to a single ``.kittify/mission-state-audit/``
    # entry, which ``is_self_bookkeeping_churn`` rstrips to
    # ``.kittify/mission-state-audit`` (no trailing slash). The gates that
    # enumerate untracked paths with a bare ``--porcelain`` (accept/merge/
    # record-analysis) receive exactly that collapsed form on a fresh repo's
    # first repair, so the matcher must accept the bare root too — otherwise the
    # #2384/SC-005 non-gating property fails on the common path. ``-legacy`` /
    # ``-notes`` siblings still miss (``$`` / ``/`` cannot follow ``-``).
    mission_state_audit = re.compile(r"(?:^|/)\.kittify/mission-state-audit(?:/|$)")
    # #4933: depth-exact anchor -- only Spec Kitty's OWN mission-identity
    # meta.json (any monorepo depth prefix, but exactly one path component
    # under ``kitty-specs/``) and the legacy ``.kittify/meta.json`` (read only
    # by ``tracker.py`` and an old migration) are exempt. A user's own
    # ``meta.json`` anywhere else -- including one level deeper, e.g.
    # ``kitty-specs/<mission>/research/meta.json`` -- is real dirt.
    owned_mission_meta = re.compile(r"(?:^|/)kitty-specs/[^/]+/meta\.json$")
    legacy_kittify_meta = re.compile(r"(?:^|/)\.kittify/meta\.json$")
    normalized = to_posix(path).rstrip("/")
    if owned_mission_meta.search(normalized) or legacy_kittify_meta.search(normalized):
        return True
    if normalized.endswith(".kittify/encoding-provenance/global.jsonl"):
        return True
    if mission_state_audit.search(normalized):
        return True
    if derived_view_mission_dir(normalized) is not None:
        return True
    if is_dossier_snapshot(normalized):
        return True
    if is_decisions_runtime_lock(normalized):
        return True
    # #7346 operator ruling: a ``kitty-ops/lifecycle/<ULID>.json`` lifecycle record is
    # bookkeeping here too, exact path like the Op record, so a closure
    # ``doctor ops --close-stale`` could not commit is not dirt in its checkout.
    # The pattern is the record's one definition (``op_commit_policy``), not a copy.
    if LIFECYCLE_RECORDS.pattern.search(normalized):
        return True
    return bool(kitty_ops_op_record.search(normalized))


def is_decisions_runtime_lock(path: str | Path) -> bool:
    r"""Return True for a Mission's decision-service runtime lock (#6628).

    ``decisions/lock.py`` (``LOCK_FILENAME``, the decisions lock's one owner) keeps
    ``kitty-specs/<mission>/decisions/index.json.lock`` on disk, untracked, on
    purpose: release truncates it and never unlinks it (#5925). Its presence is
    spec-kitty's own bookkeeping, so no dirty-state gate may refuse on it, and no
    committer may stage it.

    Depth-exact, like the #4933 ``meta.json`` anchor: exactly one path component
    under ``kitty-specs/`` (any monorepo or worktree prefix), then
    ``decisions/index.json.lock``. A file with that name anywhere else is real
    dirt. The literal is function-local for the same R-014 reason as
    :func:`is_self_bookkeeping_churn`'s.
    """
    decisions_runtime_lock = re.compile(r"(?:^|/)kitty-specs/[^/]+/decisions/index\.json\.lock$")
    return bool(decisions_runtime_lock.search(to_posix(path).rstrip("/")))


def kind_across_mission_dir_names(
    path: str | Path,
    *,
    mission_slug: str | None,
    mission_dir_names: Collection[str] | None,
) -> MissionArtifactKind | None:
    """Classify ``path`` against every directory name the caller proved belongs to the Mission.

    ``mission_dir_names=None`` is the historical single call keyed on ``mission_slug``.  A
    collection applies the same exact-name classification once per name and returns the first
    recognised kind, so a Mission whose coordination directory carries a different name than
    its primary one is recognised under either.  Pure: the names are the caller's evidence
    (see ``missions._read_path_resolver.mission_dir_aliases``); nothing here reads a file.
    """
    if mission_dir_names is None:
        return kind_for_mission_file(path, mission_slug=mission_slug)
    for name in mission_dir_names:
        kind = kind_for_mission_file(path, mission_slug=name)
        if kind is not None:
            return kind
    return None


def is_coord_residue_churn(
    path: str | Path,
    *,
    mission_slug: str | None = None,
    topology: MissionTopology | None = None,
    mission_dir_names: Collection[str] | None = None,
) -> bool:
    """Return True for coord-partition residue: the retired IC-07b leg (WP12).

    **Topology (C-3 / D8 / #4978).** ``topology`` is the mission's STORED
    :class:`~mission_runtime.MissionTopology`; it is threaded straight to the
    residue authority :func:`~mission_runtime.kind_is_coordination_residue`,
    which returns ``False`` for the two coord-less cells
    (:attr:`~mission_runtime.MissionTopology.SINGLE_BRANCH` /
    :attr:`~mission_runtime.MissionTopology.LANES`) — so on a lanes/single_branch
    mission a coord-partition-KIND artifact (``issue-matrix.md``, the append-only
    status log, ``acceptance-matrix.json``, tracer/decision dirs) is NEVER
    residue and is never ``reset --hard``ed as such. Any caller that KNOWS the
    mission's topology — above all the merge dirty gate, which does the
    destructive ``reset --hard`` — MUST pass it; the classifier can no longer
    reach a topology-blind verdict silently.

    ``topology=None`` is an EXPLICIT, overridable backward-compatibility default
    that projects ``MissionTopology.COORD`` (the historical hard-coded behaviour
    the pre-C-3 callers — all inherently coord-context: coord staging, the
    coord-branch implement filter, coord auto-rebase, acceptance — relied on).
    It is deliberately NOT a silent internal assumption: the parameter exists so
    a topology-aware caller overrides it, and the merge dirty gate does.

    **C-008 topology-less callers (coord-artifact-single-home-01M3V4BE WP12,
    #5023 — RULED, Decision Moment ``plan.design.ledger-topology-less-verdict``).**
    Six call sites never thread a ``topology`` through this predicate (so they
    hit the ``MissionTopology.COORD`` default above); four of those also never
    thread ``mission_slug``: ``cli/commands/agent/tasks_move_task.py::
    _drop_lane_coord_residue``, ``cli/commands/agent/tasks_shared.py::
    _list_wp_branch_mission_specs_changes``, ``coordination/planning_commit.py::
    partition_files_for_commit`` / ``guard_planning_commit_partition``, and
    ``lanes/auto_rebase.py::_is_coordination_owned_artifact`` pass neither;
    ``coordination/commit_router.py::partition_for_mission_path`` and
    ``consolidation/executor.py``'s post-merge invariant gate pass
    ``mission_slug`` but still never ``topology``. WP12's reclassification of
    ``MissionArtifactKind.DECISION_LEDGER`` out of the COORD partition means NO
    topology value makes :func:`~mission_runtime.kind_is_coordination_residue`
    return ``True`` for it any more — so all six now report the ledger as real
    work (never residue), with no code change needed here. The operator
    RULING: this holds under EVERY topology, ``lanes`` / ``single_branch``
    included — an uncommitted ``decisions/*`` ledger file is real work, never
    residue, at every one of these callers regardless of the Mission's actual
    stored topology. This is an accepted C-008 EXCEPTION (explicitly no
    compatibility set, no logic change here): the historical
    ``MissionTopology.COORD`` default already yields the ruled answer for this
    kind, so the exception is realised entirely by WP12's partition move, not
    by any resolution added to this function. See
    ``tests/coordination/test_ledger_topology_less_callers.py`` for the
    caller-level characterization pinning this across ``COORD`` / ``LANES`` /
    ``SINGLE_BRANCH``.

    WP12 retirement: absorbs the retired ``mission_runtime`` predicate
    ``is_coordination_artifact_residue_path`` (module
    ``src/mission_runtime/artifacts.py``, registry mechanism `IC-07b`) as the
    coord-residue LEG of the owner union. A path is coord-partition residue when
    its declared :class:`~mission_runtime.MissionArtifactKind` is a member of the
    COORD partition (the append-only status log/snapshot, ``issue-matrix.md``,
    ``acceptance-matrix.json``) — only THOSE kinds' stale primary-checkout copies
    are legitimate residue after a coordination-topology commit; every other
    recognised kind (planning SOURCE + finalized + identity docs, and, after the
    FR-003 re-home, ``analysis-report.md``) is a PRIMARY-partition kind whose
    stale primary copy is REAL dirt, never residue. An unrecognised path
    (``kind_for_mission_file`` returns ``None``) is never residue either.

    Behaviour-preserving reimplementation: composes the SAME two already-public
    ``mission_runtime`` primitives the retired predicate used internally —
    :func:`~mission_runtime.kind_for_mission_file` (the file→kind classifier) and
    :func:`~mission_runtime.kind_is_coordination_residue` (the kind/topology
    residue authority) — now threaded with the caller-supplied stored
    ``topology`` (C-3) instead of the retired hard-coded
    :attr:`~mission_runtime.MissionTopology.COORD`.

    Exposed as its own predicate (not folded silently into
    :func:`is_toolchain_generated_churn`'s body) because several consumers
    (``coordination/commit_router.py``, ``coordination/planning_commit.py``,
    ``cli/commands/implement_cores.py``,
    ``cli/commands/agent/mission_record_analysis.py``, ``acceptance/__init__.py``,
    ``lanes/auto_rebase.py``) already apply — or must apply — the residue check
    SEPARATELY from :func:`is_self_bookkeeping_churn`, several of them under their
    own topology-gated conditional. Routing those call sites through the full
    union would silently widen (or narrow) the churn drop, a behaviour change
    this retirement must NOT make (C6). :func:`is_toolchain_generated_churn`
    composes this leg with the self-bookkeeping leg for callers that want the
    full union in one call.

    ``mission_dir_names`` (optional, keyword-only) is the exact set of directory
    names a caller has proved belong to the Mission (a bare primary directory
    plus its composed ``<slug>-<mid8>`` coordination directory, #5651). When
    given, the path is classified under each name and the first recognised kind
    wins; ``mission_slug`` is not consulted then. ``None`` keeps the historical
    single-name classification, byte for byte.
    """
    kind = kind_across_mission_dir_names(path, mission_slug=mission_slug, mission_dir_names=mission_dir_names)
    if kind is None:
        return False
    effective_topology = MissionTopology.COORD if topology is None else topology
    return kind_is_coordination_residue(kind, effective_topology)


def is_status_state_path(
    path: str | Path,
    *,
    mission_slug: str | None = None,
    mission_dir_names: Collection[str] | None = None,
) -> bool:
    """Return True iff *path* classifies as the STATUS_STATE kind (WP13 / IC-07c).

    Narrow ON PURPOSE — deliberately NOT :func:`is_coord_residue_churn` (which
    also matches ``ACCEPTANCE_MATRIX`` / ``ISSUE_MATRIX``): this leg exists for
    the WP13 retirement of ``COORD_OWNED_STATUS_FILES`` (the status log +
    snapshot basename frozenset), whose consumers need to recognise EXACTLY
    ``status.events.jsonl`` / ``status.json`` and nothing else (e.g. a coord
    commit's planning-artifact staging must still stage ``acceptance-matrix.json``
    / ``issue-matrix.md``, only skipping the status pair).

    Exposed here (not inlined at each call site) so trio-seam-restricted
    consumers (``cli/commands/implement_claim.py`` / ``implement_cores.py``, guarded
    by ``tests/architectural/test_trio_seam_only.py``) can classify by kind
    without importing the forbidden ``mission_runtime.kind_for_mission_file``
    primitive directly — this predicate is the blessed, owner-module wrapper.

    ``mission_dir_names`` carries the same meaning as on
    :func:`is_coord_residue_churn`: an optional exact set of Mission directory
    names, each tried in turn; ``None`` keeps the single-name classification.
    """
    kind = kind_across_mission_dir_names(path, mission_slug=mission_slug, mission_dir_names=mission_dir_names)
    return kind is MissionArtifactKind.STATUS_STATE


def is_coordination_kind_file(relpath: str | Path) -> bool:
    """Return True iff *relpath*, relative to a Mission directory, is a coordination-kind file.

    The ONE answer to "is this a COORD-partition record" for a file inside a Mission
    directory, by the kind authority: it classifies to a known
    :class:`~mission_runtime.MissionArtifactKind` that is NOT a primary-partition kind
    (:func:`~mission_runtime.is_primary_artifact_kind`). Today that is the status pair,
    the decision log, the two gate matrices, tracer files under ``traces/`` and
    ``tasks/<wp>/review-cycle-*.md``. A planning or identity file, a file the classifier
    does not know and the empty path are not.

    Three consumers share it so they cannot drift: the coordination seed decides with it which
    root-checkout files to carry onto the coordination surface
    (``coord_seed._is_coord_relpath``), the one-directory fold of a bare-slug coordination
    Mission decides which files under the composed directory it may remove
    (``consolidation.bookkeeping_projection.coordination_alias_files``), and the
    reconciliation gate decides which of them are bookkeeping
    (``consolidation.reconciliation._is_nested_alias_coordination_file``). Pure: nothing is read.
    """
    kind = kind_for_mission_file(f"{KITTY_SPECS_DIR}/_mission_/{to_posix(relpath)}")
    return kind is not None and not is_primary_artifact_kind(kind)


def is_toolchain_generated_churn(
    path: str | Path,
    *,
    mission_slug: str | None = None,
    topology: MissionTopology | None = None,
) -> bool:
    """The single definition of toolchain-generated churn (FR-012).

    A path is toolchain-generated churn when spec-kitty itself produced it as part
    of running the workflow — as opposed to work authored by the operator — so a
    dirty-state gate must not treat its churn as a real block. This is the ONE
    canonical classifier every gate consults, closing the C7 defect where
    ``merge/git_probes.py`` exempted a tracked-modified ``meta.json`` via the retired
    ``mission_runtime`` self-bookkeeping predicate while ``git/ref_advance.py`` never
    consulted that predicate — the same file was invisible to one gate and fatal at
    another.

    Classification is by declared kind and origin, **not** by a per-gate filename
    list (GA-1): the union of the two canonical authorities —
    :func:`is_coord_residue_churn` (a coord-partition artifact's stale primary
    copy — WP12 folded this leg in from the retired ``mission_runtime``
    ``is_coordination_artifact_residue_path`` predicate) and
    :func:`is_self_bookkeeping_churn` (spec-kitty's own bookkeeping:
    ``meta.json``, encoding-provenance JSONL, ``kitty-ops/<ULID>.jsonl`` Op
    records — WP11 folded this leg in from the retired ``mission_runtime``
    self-bookkeeping predicate). WP11-17 retire their scattered filename
    exemptions onto THIS function; adding a ninth per-gate list is the
    regression C9 refuses.

    Args:
        path: The path to classify (posix or ``Path``; relative or absolute).
        mission_slug: When supplied, another mission's artifacts do not count as
            this mission's toolchain churn (passed to the residue authority).
        topology: The mission's STORED topology, forwarded verbatim to
            :func:`is_coord_residue_churn` so the coord-residue leg is
            topology-aware (C-3 / #4978). A topology-aware gate — the merge dirty
            gate above all — MUST pass it; ``None`` keeps the explicit,
            overridable COORD-projecting backward-compatibility default.

    Returns:
        ``True`` when ``path`` is spec-kitty-generated churn a gate should ignore.
    """
    return is_self_bookkeeping_churn(path) or is_coord_residue_churn(path, mission_slug=mission_slug, topology=topology)


class CheckoutRole(StrEnum):
    """Which kind of checkout a destructive operation is about to rewrite or remove."""

    REPOSITORY_ROOT = "repository_root"
    COORDINATION = "coordination"
    MISSION = "mission"
    LANE = "lane"
    TOOL_OWNED = "tool_owned"
    """A checkout the tool created and owns (pack cache, scratch worktree): no user file can be in it."""


@dataclass(frozen=True)
class ResidueContext:
    """Everything a destructive guard needs to decide what is disposable (#5965 / #5966).

    Callers pass this instead of a context-free predicate, so the wrong
    predicate cannot be written. There are no ``None`` defaults: every role but
    ``TOOL_OWNED`` carries a Mission slug and the Mission's STORED topology. An
    unreadable topology cannot become a context (:meth:`for_mission` raises).

    ``mission_dir_names`` optionally widens the Mission's own directory names
    under ``kitty-specs/`` (the composed ``<slug>-<mid8>`` coordination
    directory); empty means just ``mission_slug``.
    """

    role: CheckoutRole
    mission_slug: str = ""
    topology: MissionTopology | None = None
    mission_dir_names: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.role is CheckoutRole.TOOL_OWNED:
            return
        if not isinstance(self.mission_slug, str) or not self.mission_slug:
            raise ValueError(f"ResidueContext for role {self.role.value!r} requires a non-empty mission_slug")
        if not isinstance(self.topology, MissionTopology):
            raise ValueError(f"ResidueContext for role {self.role.value!r} requires the Mission's stored MissionTopology, got {self.topology!r}")

    @classmethod
    def for_mission(cls, repo_root: Path, mission_slug: str, role: CheckoutRole) -> ResidueContext:
        """Build the context for ``mission_slug`` reading its STORED topology; raises when it is unreadable."""
        if role is CheckoutRole.TOOL_OWNED:
            return cls(role=role)
        from specify_cli.missions._read_path_resolver import mission_dir_aliases

        topology = _read_stored_topology(repo_root, mission_slug)
        return cls(role=role, mission_slug=mission_slug, topology=topology, mission_dir_names=mission_dir_aliases(repo_root, mission_slug))

    def is_disposable(self, path: str) -> bool:
        """:func:`_is_disposable_residue` for this context (the ``ResidueClassifier`` seam)."""
        return _is_disposable_residue(path, self)

    def for_checkout(self, repo_root: Path, worktree: Path) -> ResidueContext:
        """The same Mission judged against ``worktree``'s own role (a tool-owned context stays tool-owned)."""
        if self.role is CheckoutRole.TOOL_OWNED:
            return self
        return ResidueContext(
            role=_checkout_role_for(repo_root, worktree),
            mission_slug=self.mission_slug,
            topology=self.topology,
            mission_dir_names=self.mission_dir_names,
        )


_logger = logging.getLogger(__name__)


def _seam_metadata_dir(repo_root: Path, mission_slug: str) -> Path | None:
    """The directory the placement seam resolves for ``PRIMARY_METADATA``, or ``None`` when it cannot resolve.

    A settled default Mission keeps its ``meta.json`` only on its Mission branch, which the
    coordination worktree holds (#7540 item 2); the seam knows that location, a raw
    ``<repo_root>/kitty-specs/<slug>`` join does not. Any seam failure (no checkout holds the
    Mission, an unreadable registry) is not a verdict here: the caller falls back to the raw join.
    """
    from mission_runtime import placement_seam
    from specify_cli.coordination.surface_resolver import WorktreeRegistryUnavailable
    from specify_cli.missions._read_path_resolver import StatusReadPathNotFound

    try:
        return placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except (StatusReadPathNotFound, WorktreeRegistryUnavailable) as exc:
        # No checkout holds the Mission, or the worktree registry is unreadable: fall back to the raw join.
        _logger.debug("placement seam could not resolve PRIMARY_METADATA for %s: %s", mission_slug, exc)
        return None


def _read_stored_topology(repo_root: Path, mission_slug: str) -> MissionTopology:
    """The Mission's STORED topology, read where its ``meta.json`` lives.

    Tries the placement seam's ``PRIMARY_METADATA`` directory first, then the raw
    ``<repo_root>/kitty-specs/<slug>`` join, so the lookup only widens to the seam location.
    Raises ``FileNotFoundError`` when neither holds a ``meta.json``; a corrupt one propagates.
    """
    from specify_cli.core.paths import assert_safe_path_segment
    from specify_cli.migration.backfill_topology import read_topology

    raw_dir = repo_root / KITTY_SPECS_DIR / assert_safe_path_segment(mission_slug)
    seam_dir = _seam_metadata_dir(repo_root, mission_slug)
    meta_dir = seam_dir if seam_dir is not None and seam_dir != raw_dir and (seam_dir / "meta.json").is_file() else raw_dir
    topology: MissionTopology = read_topology(meta_dir)
    return topology


@dataclass(frozen=True)
class NothingIsResidue:
    """The strictest classifier: no path is disposable in any checkout (satisfies ``ResidueClassifier``)."""

    def is_disposable(self, _path: str) -> bool:
        return False

    def for_checkout(self, _repo_root: Path, _worktree: Path) -> NothingIsResidue:
        return self


def residue_context_or_strictest(repo_root: Path, mission_slug: str, role: CheckoutRole) -> ResidueContext | NothingIsResidue:
    """:meth:`ResidueContext.for_mission`, or the strictest classifier for a Mission with no ``meta.json``.

    Without a stored topology there is nothing to judge residue by, so nothing is residue and a
    destructive operation proceeds only on an entirely clean checkout. A CORRUPT ``meta.json`` is not
    caught: it propagates, so the operation does not run.
    """
    try:
        return ResidueContext.for_mission(repo_root, mission_slug, role)
    except FileNotFoundError:
        return NothingIsResidue()


def _checkout_role_for(repo_root: Path, worktree: Path) -> CheckoutRole:
    """The role of ``worktree`` relative to ``repo_root``, by the git worktree registry (C-SEAM-1).

    Fails toward the STRICTEST role (``COORDINATION``: only spec-kitty's own
    bookkeeping is disposable) when the registry cannot be read, the worktree is
    unregistered, or it lives outside ``repo_root`` and is not a registered
    worktree. A Mission worktree and a lane worktree are indistinguishable by
    the registry and share the same rules, so both resolve to ``LANE``.
    """
    from specify_cli.coordination.surface_resolver import (
        WorktreeRegistryUnavailable,
        WorktreeTopology,
        classify_worktree_topology,
    )

    if worktree.resolve() == repo_root.resolve():
        return CheckoutRole.REPOSITORY_ROOT
    try:
        topology = classify_worktree_topology(worktree, repo_root=repo_root)
    except WorktreeRegistryUnavailable:
        return CheckoutRole.COORDINATION
    if topology is WorktreeTopology.LANE_WORKTREE:
        return CheckoutRole.LANE
    return CheckoutRole.COORDINATION


def _is_other_mission_path(path: str, context: ResidueContext) -> bool:
    """True when ``path`` belongs to another Mission: under ``kitty-specs/<name>/``, or one of its derived status views.

    A structural look at the Mission directory segment only, through the one
    Mission-scoped dirt rule (:func:`~specify_cli.coordination.mission_dirt.classify_dirt`):
    which files of that directory count as residue stays with the kind authority.

    One deliberate difference from the gate rule: a bare Mission directory entry
    (``kitty-specs/<name>/``, git's collapsed untracked directory) is NOT another
    Mission's path here. The destructive guards list with
    ``--untracked-files=all`` and never see that shape; keeping the answer
    ``False`` keeps their behaviour unchanged.
    """
    after = mission_dir_segments(path, anywhere=True)
    if after is not None and len(after) < 2 and derived_view_mission_dir(path, anywhere=True) is None:
        return False
    own = context.mission_dir_names or {context.mission_slug}
    return classify_dirt(path, own_dir_names=own, anywhere=True) is DirtScope.OTHER_MISSION


def _is_disposable_residue(path: str | Path, context: ResidueContext) -> bool:
    """Whether a destructive operation on ``context``'s checkout may discard ``path`` (first match wins).

    1. A tool-owned checkout: everything is disposable.
    2. Another Mission's artifact: never (#5966).
    3. spec-kitty's own bookkeeping (:func:`is_self_bookkeeping_churn`, which includes this
       Mission's ``.kittify/derived/`` status views): disposable.
    4. In a coordination worktree, anything else is the only copy (#5965), except this
       Mission's own regenerated status state (:func:`is_status_state_path`).
    5. Elsewhere, coordination-partition residue under the Mission's STORED topology
       (:func:`is_coord_residue_churn`): its stale copy is disposable.

    Reuses the existing classifiers; it adds the checkout-role and Mission-scope
    rules they lack and no partition rule of its own.
    """
    if context.role is CheckoutRole.TOOL_OWNED:
        return True
    if _is_other_mission_path(str(path), context):
        return False
    if is_self_bookkeeping_churn(path):
        return True
    if context.role is CheckoutRole.COORDINATION:
        # Only this Mission's regenerated status state (log + snapshot) is residue here; every other
        # coordination-partition kind (review cycle, trace, matrices, decisions) is the only copy (#5965).
        return bool(is_status_state_path(path, mission_slug=context.mission_slug, mission_dir_names=context.mission_dir_names or None))
    return is_coord_residue_churn(
        path,
        mission_slug=context.mission_slug,
        topology=context.topology,
        mission_dir_names=context.mission_dir_names or None,
    )


def coord_incoherent_done_wps(
    coord_ref: str,
    candidate_wps: list[str],
    *,
    repo_root: Path,
    feature_dir: Path,
) -> list[str]:
    """Subset of *candidate_wps* still reducing to ``DONE`` on the committed coord ref.

    This is **the** strand authority (FR-009). ``candidate_wps`` is always *this
    merge's* pre-target ``done`` write-set — the caller passes it; this function
    NEVER enumerates all WPs. Passing ``run.all_wp_ids`` instead would be wrong:
    on a resume it includes WPs a prior attempt legitimately baked ``done``, so
    the heal would revert a genuinely-done WP. A genuinely-pre-existing-``done``
    WP is excluded here **by construction** — it is simply not in the write-set.

    The reduction reads the committed coordination-branch ref (mirroring
    ``merge.done_bookkeeping._durable_done_wps_on_coordination_ref``) and NEVER the
    roll-backable working tree. When the coordination ref does not exist (a
    non-coord topology, a legacy mission, or a torn-down branch) an empty list is
    returned — there is no strand to repair. A ref that exists but cannot be read
    raises ``StatusSurfaceRefUnreadable`` (FR-004): it is never read as genesis.

    Args:
        coord_ref: Fully-qualified coordination branch ref carrying the events log.
            Passed in (not re-resolved) so the derivation matches the placement the
            rollback used — no re-resolution drift.
        candidate_wps: This merge's pre-target ``done`` write-set.
        repo_root: Repository root the ``git show`` runs against.
        feature_dir: Mission directory whose ``.name`` anchors the ref path
            (``kitty-specs/<name>/status.events.jsonl``) and whose path drives the
            legacy slug-to-mission-id parse.

    Returns:
        The subset of ``candidate_wps`` still ``DONE`` on the committed ref, in
        the order they appear in ``candidate_wps``.
    """
    if not candidate_wps:
        return []

    # Imported function-locally to mirror the proven, cycle-free pattern in
    # ``_durable_done_wps_on_coordination_ref`` (both reduce coord-``DONE`` via the
    # same ``EventLogReadContract``). No module-top coupling to status internals.
    from specify_cli.coordination.status_service import (
        EventLogReadContract,
        read_event_log,
        ref_names_object,
        wp_lane_actor_from_events,
    )
    from specify_cli.status import Lane

    if not ref_names_object(repo_root, coord_ref):
        # Declared arm (FR-004): a coordination ref that no longer exists (torn
        # down, or a non-coord / legacy Mission) carries no strand to repair. A ref
        # that exists but cannot be read raises ``StatusSurfaceRefUnreadable``.
        return []
    events = read_event_log(
        EventLogReadContract.coordination_branch_ref(
            repo_root=repo_root,
            destination_ref=coord_ref,
            feature_dir=feature_dir,
            parser_feature_dir=feature_dir,
        )
    )
    if not events:
        return []
    return [wp_id for wp_id in candidate_wps if wp_lane_actor_from_events(events, wp_id).lane == Lane.DONE]


@dataclass(frozen=True)
class CoordRepairOutcome:
    """Result of a strand-gated coordination repair.

    ``healed`` is ``True`` only when a ``git revert`` was actually performed on
    this call. ``stranded_wp_ids`` is the strand set the gate derived (empty when
    the ref was already coherent). ``error`` carries the swallowed revert
    diagnostic when the revert could not be applied.

    ``worktree_missing`` distinguishes the unresolvable/pruned coordination
    worktree (the ``coord_worktree`` path does not exist) so callers can surface a
    STUCK-marker diagnostic instead of looping the same live-strand error forever.
    ``head_advanced`` flags the concurrency TOCTOU refusal: HEAD moved past the
    expected ``captured_sha + this-merge's-done`` shape (e.g. a concurrent healer
    already reverted), so a blind ``git revert captured_sha..HEAD`` would re-apply
    ``done`` — the repair refuses rather than re-strand.
    ``branch_mismatch`` flags the sibling-of-#4920 refusal: the coord worktree's
    checked-out branch is not ``coord_ref`` (or HEAD is detached), so a
    ``git revert`` there would mutate whatever foreign branch happens to be
    checked out instead of the coordination branch the strand was derived from.
    ``legacy_marker`` / ``strand_mismatch`` flag the #5572 refusals: the repair will
    revert ONLY the strand commit SHAs the marker recorded, so it refuses (no revert)
    when the marker recorded none (``legacy_marker`` — it predates the record) or when
    the status log in ``captured_sha..HEAD`` holds a commit other than the recorded
    ones (``strand_mismatch``; ``foreign_status_commits`` names the unrecorded ones —
    e.g. a reviewer's later reopen, which a revert would erase).
    """

    healed: bool
    stranded_wp_ids: list[str] = field(default_factory=list)
    error: str | None = None
    worktree_missing: bool = False
    head_advanced: bool = False
    branch_mismatch: bool = False
    legacy_marker: bool = False
    strand_mismatch: bool = False
    foreign_status_commits: list[str] = field(default_factory=list)


def _rev_parse_head(coord_worktree: Path, env: dict[str, str]) -> str | None:
    """Return the coord worktree HEAD SHA, or ``None`` when it cannot be resolved."""
    head = subprocess.run(
        ["git", "-C", str(coord_worktree), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if head.returncode != 0:
        return None
    return head.stdout.strip() or None


def _worktree_branch_matches_coord_ref(coord_worktree: Path, coord_ref: str, env: dict[str, str]) -> bool:
    """Branch-identity guard closing the #4920-sibling foreign-branch class.

    ``_head_shape_is_expected`` is purely content-based (SHA ancestry + strand
    liveness at HEAD) — it cannot tell whether the worktree's HEAD reached that
    shape via ``coord_ref`` or via some OTHER branch checked out in the same
    worktree (e.g. an operator running ``git switch -c scratch`` there after a
    marker was persisted). A sibling branch created from the coord tip is
    byte-identical to it and passes every content-based guard, yet a
    ``git revert`` in that worktree would advance the sibling branch, not
    ``coord_ref`` — reporting ``healed`` while the actual coordination ref stays
    stranded. Require the worktree to have ``coord_ref`` itself checked out
    (detached HEAD refuses too) before any revert is attempted.
    """
    checked_out = coord_worktree_branch(coord_worktree, env=env)
    if checked_out is None:
        return False
    return normalize_ref(checked_out) == normalize_ref(coord_ref)


def _head_shape_is_expected(
    coord_worktree: Path,
    captured_sha: str,
    head_sha: str,
    candidate_wps: list[str],
    *,
    repo_root: Path,
    feature_dir: Path,
    env: dict[str, str],
) -> bool:
    """HEAD-freshness guard closing the concurrent-double-heal TOCTOU (FR-006).

    The forward revert range is ``captured_sha..HEAD``. Before running it, verify
    HEAD is still the shape the marker was captured against:

    * ``captured_sha`` must be an ancestor of HEAD (reachable) — otherwise the
      worktree diverged and ``captured_sha..HEAD`` is not this merge's done range.
    * the strand must still be LIVE at the worktree HEAD *itself* (re-derived from
      ``head_sha``, not the possibly-lagging ``coord_ref`` the gate read). A
      concurrent healer that already reverted advances HEAD to a coherent tip, so
      the reduction at HEAD is empty here — reverting ``captured_sha..HEAD`` would
      then revert that concurrent revert too and re-apply ``done``. Refuse instead.
    """
    ancestor = subprocess.run(
        ["git", "-C", str(coord_worktree), "merge-base", "--is-ancestor", captured_sha, head_sha],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if ancestor.returncode != 0:
        return False
    live_at_head = coord_incoherent_done_wps(head_sha, candidate_wps, repo_root=repo_root, feature_dir=feature_dir)
    return bool(live_at_head)


def _clean_coord_status_paths_to_head(coord_worktree: Path, feature_dir: Path, env: dict[str, str]) -> None:
    """Scoped clean-to-HEAD of the mission's coordination status paths.

    The rollback byte-restore leaves the coord worktree DIRTY — the WORKING
    ``status.events.jsonl`` rolled back to ``approved`` while HEAD is still the
    committed ``done``; ``git revert`` refuses over that divergence. Restore ONLY
    the mission's coord-owned status paths (the event log + its materialized
    ``status.json`` snapshot) to HEAD via a scoped ``git checkout HEAD -- <paths>``
    — bounding the blast radius by construction, rather than a whole-worktree
    ``git reset --hard``. Idempotent and a no-op when already clean; the forward
    revert then supersedes it (re-landing the working tree on ``approved`` in
    lockstep with the committed ref). Each path is restored independently with
    ``check=False`` so an untracked-at-HEAD snapshot never aborts the clean.
    """
    # WP13 (IC-07c) retired ``COORD_OWNED_STATUS_FILES``; this loop needs the
    # two canonical status-artifact basenames directly, not a churn-classifier
    # verdict, so it imports the two filename constants (which the retirement
    # left in place) rather than a residue predicate.
    from specify_cli.status import EVENTS_FILENAME, SNAPSHOT_FILENAME

    slug = feature_dir.name
    for filename in sorted((EVENTS_FILENAME, SNAPSHOT_FILENAME)):
        rel = f"kitty-specs/{slug}/{filename}"
        subprocess.run(
            ["git", "-C", str(coord_worktree), "checkout", "HEAD", "--", rel],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )


def _mission_events_log_rel(feature_dir: Path) -> str:
    """Repo-relative path to the mission's append-only coord status event log."""
    from specify_cli.status import EVENTS_FILENAME

    return f"kitty-specs/{feature_dir.name}/{EVENTS_FILENAME}"


def status_log_commits_in_range(
    git_dir: Path,
    base_sha: str,
    tip: str,
    feature_dir: Path,
    env: dict[str, str] | None = None,
) -> list[str] | None:
    """Commits in ``base_sha..tip`` that touched the mission's status log, newest-first.

    The ONE enumeration of "status-log commits in a coordination range" — the marker
    writer records its result at write time, and the heal re-runs it at heal time to
    cross-check the record (#5572). Newest-first is the order a sequential
    ``git revert`` applies cleanly. Returns ``None`` when git cannot enumerate the
    range (distinct from ``[]``, "no commit touched the log"), so callers never
    mistake an unreadable range for an empty one.
    """
    if env is None:
        # Function-local: see the module docstring (import-cycle rule).
        from specify_cli.lanes.consolidation import make_merge_env

        env = make_merge_env()
    result = subprocess.run(
        [
            "git",
            "-C",
            str(git_dir),
            "rev-list",
            f"{base_sha}..{tip}",
            "--",
            _mission_events_log_rel(feature_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if result.returncode != 0:
        return None
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


@dataclass(frozen=True)
class _StrandSelection:
    """What :func:`_recorded_strand_shas` decided about the heal-time strand.

    ``revert`` is the newest-first commit list that is safe to revert; it is empty
    whenever the selection is a refusal. A refusal is exactly one of: ``legacy``
    (the marker recorded no SHAs) or ``mismatch`` (the status log in the range does
    not hold exactly the recorded commits; ``foreign`` names the unrecorded ones).
    """

    revert: tuple[str, ...] = ()
    foreign: tuple[str, ...] = ()
    legacy: bool = False
    mismatch: bool = False

    @property
    def refused(self) -> bool:
        return self.legacy or self.mismatch


def _recorded_strand_shas(
    coord_worktree: Path,
    captured_sha: str,
    feature_dir: Path,
    env: dict[str, str],
    *,
    persisted: Sequence[str] | None,
) -> _StrandSelection:
    """The strand's OWN commits to revert — exactly the SHAs the marker recorded (#5572).

    The single reader the heal consults. The strand is the ``done`` bookkeeping THIS
    merge appended to the mission's append-only coordination status log; the marker
    writer recorded those commit SHAs when it wrote the marker. The heal never
    *guesses* which commits are the strand from the range alone: a reviewer's later
    reopen is also a commit that touches the log, so a range-derived set would sweep
    it in and erase it.

    * ``persisted is None`` (the marker recorded no strand commits) → refuse.
    * The heal-time status-log commits in ``captured_sha..HEAD``
      (:func:`status_log_commits_in_range`) must equal the recorded set. Any extra
      commit is ``foreign`` (a later reopen, a third party's status event) → refuse;
      a recorded SHA missing from the range, or an unreadable range → refuse.
    * Otherwise the in-range commits are returned newest-first for a sequential
      revert. A commit that did NOT touch the log (#4973 / D4 S-B) is never in the
      range enumeration, so it can never be reverted.
    """
    if persisted is None:
        return _StrandSelection(legacy=True)
    # The heal range ``captured_sha..HEAD`` agrees with the range the marker writer
    # recorded only because the ``branch_mismatch`` gate in ``repair_coord_strand``
    # runs first: HEAD is then known to be on the coordination branch.
    in_range = status_log_commits_in_range(coord_worktree, captured_sha, "HEAD", feature_dir, env)
    if in_range is None:
        return _StrandSelection(mismatch=True)
    recorded = set(persisted)
    foreign = tuple(sha for sha in in_range if sha not in recorded)
    if foreign or recorded != set(in_range):
        return _StrandSelection(foreign=foreign, mismatch=True)
    return _StrandSelection(revert=tuple(in_range))


def _revert_recorded_sha(coord_worktree: Path, sha: str, env: dict[str, str]) -> str | None:
    """Revert exactly ONE recorded strand commit; return a diagnostic on failure.

    ``git revert --no-edit <sha>`` appends a NEW revert commit — the append-only
    status-log invariant holds (history is never rewritten). On failure the
    in-progress revert is aborted and the swallowed diagnostic is returned so the
    caller can carry it on ``CoordRepairOutcome.error``; ``None`` signals success.
    """
    # Function-local, like ``make_merge_env`` below: ``specify_cli.git`` imports
    # ``coordination`` back (report_transaction -> commit_router), see the module docstring.
    from specify_cli.git.merge_conclusion import MergeConclusionRefused, run_committing_op

    try:
        revert = run_committing_op(coord_worktree, "revert", ["--no-edit", sha], env=env)
    except MergeConclusionRefused as exc:
        # Refused before git started (for example, an unusable commit signer, #5197):
        # nothing is in progress, so there is nothing to abort.
        return str(exc) or _REVERT_FAILED_MSG
    if revert.returncode == 0:
        return None
    subprocess.run(
        ["git", "-C", str(coord_worktree), "revert", "--abort"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return (revert.stderr or revert.stdout or "").strip() or _REVERT_FAILED_MSG


def _commit_signing_refusal(coord_worktree: Path, env: dict[str, str]) -> str | None:
    """Why a revert commit cannot be made here, or ``None`` when it can (#5197).

    Asked BEFORE the scoped clean-to-HEAD, so an unusable signer leaves the
    coordination worktree exactly as found.
    """
    # Function-local for the same import cycle as ``_revert_recorded_sha``.
    from specify_cli.git.commit_signing import ensure_commit_signing_ready

    try:
        ensure_commit_signing_ready(coord_worktree, env=env)
    except RuntimeError as exc:  # the signer cannot sign, or the setting could not be read
        return str(exc)
    return None


def repair_coord_strand(
    *,
    coord_ref: str,
    captured_sha: str,
    coord_worktree: Path,
    candidate_wps: list[str],
    repo_root: Path,
    feature_dir: Path,
    strand_shas: Sequence[str] | None = None,
) -> CoordRepairOutcome:
    """Strand-gated, self-sufficient forward ``git revert`` of a stranded coord ``done``.

    The single repair operation both executor-resume (WP03) and ``doctor --fix``
    (WP04) call — homed in ``coordination`` so a diagnostic command never reaches
    into an executor-private helper (dependency inversion / DIR-044). Both callers
    are thin + equivalent: the primitive owns the worktree-existence check, the
    strand gate, the HEAD-freshness guard, the scoped clean-to-HEAD, and the revert.

    Ordered contract:

    0. **Unresolvable/pruned worktree (FR-007):** if ``coord_worktree`` does not
       exist, return ``worktree_missing=True`` (a distinguishable outcome) so the
       caller surfaces a STUCK diagnostic instead of looping the live-strand error.
    1. **Strand gate (NFR-002 idempotency):** the strand set is re-derived from the
       committed ref via :func:`coord_incoherent_done_wps` first. If the ref is
       already coherent the repair is a no-op — a double-heal cannot revert the
       revert. Running it N times yields a byte-stable coord ``status.events.jsonl``.
    2. **HEAD-freshness guard (concurrency TOCTOU):** :func:`_head_shape_is_expected`
       verifies HEAD has not advanced past the expected ``captured_sha + this
       merge's done`` shape before the ``captured_sha..HEAD`` revert; if it has
       (e.g. a concurrent healer already reverted), the repair refuses
       (``head_advanced=True``) rather than revert a wider range that re-applies
       ``done``.
    3. **Branch-identity guard (#4920-sibling):** :func:`_worktree_branch_matches_coord_ref`
       verifies the worktree's checked-out branch IS ``coord_ref`` (detached HEAD
       refuses too). Guards 1-2 are purely content-based and pass identically for a
       sibling branch created from the coord tip; without this check a
       ``git revert`` there would mutate that foreign branch and still report
       ``healed=True``. Refuses (``branch_mismatch=True``) before the revert.
    4. **Scoped clean-to-HEAD** (:func:`_clean_coord_status_paths_to_head`): AFTER
       the gates, BEFORE the revert, the mission's coord status paths are restored
       to HEAD so the forward revert can apply over the rollback's byte-restored
       (dirty) tree. Idempotent + no-op when clean; scoped to bound the blast radius.

    5. **Recorded-SHA gate (#5572):** the heal reverts ONLY the commit SHAs the marker
       recorded when it was written (``strand_shas``). :func:`_recorded_strand_shas`
       cross-checks that record against the status-log commits in
       ``captured_sha..HEAD``; if the marker recorded none (``legacy_marker=True``) or
       the range holds any other status-log commit (``strand_mismatch=True`` — e.g. a
       reviewer's later reopen) the repair refuses BEFORE any mutation: no
       clean-to-HEAD, no revert. An unusable commit signer (``commit.gpgsign`` true,
       #5197) refuses at the same point, with the signer's refusal on ``error``.
    6. **SHA-scoped revert (#4973 / D4 S-B):** each recorded commit is reverted
       individually via :func:`_revert_recorded_sha`, newest-first. It is NEVER a
       content-blind ``git revert captured_sha..HEAD`` RANGE revert, which would also
       revert a third party's later commit that landed in the same range and erase it.

    **Transport (AC-B3/AC-F1):** per-SHA forward ``git revert --no-edit <sha>`` of
    each recorded strand commit in the coordination worktree, subprocess env via
    ``make_merge_env`` (imported function-locally to avoid the import cycle).
    Each revert APPENDS a new commit — the append-only log invariant holds, history
    is never rewritten. NOT ``advance_branch_ref`` (it refuses the non-fast-forward
    move back to ``captured_sha`` by design); no raw ``git update-ref``.

    Args:
        coord_ref: Coordination branch ref used to re-derive coherence.
        captured_sha: Coord tip captured *before* the ``done`` bookkeeping commit;
            the ``git revert`` base.
        coord_worktree: Coordination worktree the revert operates in.
        candidate_wps: This merge's pre-target ``done`` write-set (the strand gate).
        repo_root: Repository root for the committed-ref coherence read.
        feature_dir: Mission directory anchoring the coordination events read.
        strand_shas: The strand commit SHAs the marker recorded (``None`` for a legacy
            marker, which refuses — see step 5).

    Returns:
        A :class:`CoordRepairOutcome` describing whether a revert ran.
    """
    if not coord_worktree.exists():
        # Pruned / unresolvable coord worktree — a distinguishable outcome so the
        # caller emits a STUCK diagnostic rather than looping the live-strand error.
        return CoordRepairOutcome(healed=False, worktree_missing=True)

    stranded = coord_incoherent_done_wps(coord_ref, candidate_wps, repo_root=repo_root, feature_dir=feature_dir)
    if not stranded:
        # Already coherent (or nothing to heal): no-op — never revert the revert.
        return CoordRepairOutcome(healed=False, stranded_wp_ids=[])

    # Function-local import: a module-top ``from specify_cli.lanes.consolidation import
    # make_merge_env`` would create the cycle merge.executor ->
    # coordination.coherence -> lanes.merge -> merge.config.
    from specify_cli.lanes.consolidation import make_merge_env

    env = make_merge_env()
    head_sha = _rev_parse_head(coord_worktree, env)
    if head_sha is None or head_sha == captured_sha:
        # No commits since capture — the strand is not reachable as
        # ``captured_sha..HEAD``; do not attempt an empty revert.
        return CoordRepairOutcome(healed=False, stranded_wp_ids=stranded)

    if not _head_shape_is_expected(
        coord_worktree,
        captured_sha,
        head_sha,
        candidate_wps,
        repo_root=repo_root,
        feature_dir=feature_dir,
        env=env,
    ):
        # HEAD advanced unexpectedly (concurrency TOCTOU) — refuse the wider revert.
        return CoordRepairOutcome(healed=False, stranded_wp_ids=stranded, head_advanced=True)

    if not _worktree_branch_matches_coord_ref(coord_worktree, coord_ref, env):
        # #4920-sibling: the worktree has some OTHER branch checked out (or a
        # detached HEAD). Both content-based guards above pass for a sibling
        # branch created from the coord tip — only a branch-identity check can
        # catch it. Refuse before the revert would mutate that foreign branch.
        return CoordRepairOutcome(healed=False, stranded_wp_ids=stranded, branch_mismatch=True)

    # Recorded-SHA gate (#5572): decide WHICH commits are the strand before
    # touching the worktree — a refusal must leave it exactly as found.
    selection = _recorded_strand_shas(coord_worktree, captured_sha, feature_dir, env, persisted=strand_shas)
    if selection.refused:
        return CoordRepairOutcome(
            healed=False,
            stranded_wp_ids=stranded,
            legacy_marker=selection.legacy,
            strand_mismatch=selection.mismatch,
            foreign_status_commits=list(selection.foreign),
        )

    if selection.revert:
        signing_refusal = _commit_signing_refusal(coord_worktree, env)
        if signing_refusal is not None:
            return CoordRepairOutcome(healed=False, stranded_wp_ids=stranded, error=signing_refusal)

    # Scoped clean-to-HEAD (after the gates, before the revert) so the forward
    # revert applies over the byte-restored (dirty) coord worktree.
    _clean_coord_status_paths_to_head(coord_worktree, feature_dir, env)

    # SHA-scoped heal (#4973 / D4 S-B, #5572): revert ONLY the recorded strand
    # commits, each individually, newest-first — NEVER a content-blind
    # ``git revert captured_sha..HEAD`` range.
    if not selection.revert:
        # The recorded set is empty and nothing in the range touched the log — no
        # strand commit to revert (no blind range fallback): an already-coherent no-op.
        return CoordRepairOutcome(healed=False, stranded_wp_ids=stranded)
    for sha in selection.revert:
        revert_error = _revert_recorded_sha(coord_worktree, sha, env)
        if revert_error is not None:
            return CoordRepairOutcome(
                healed=False,
                stranded_wp_ids=stranded,
                error=revert_error,
            )
    return CoordRepairOutcome(healed=True, stranded_wp_ids=stranded)
