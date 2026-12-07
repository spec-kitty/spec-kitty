"""Canonical status-surface resolver for Spec Kitty missions.

This module is the **sole** canonical authority for coord-vs-primary
status-surface selection (FR-001 / FR-007). Every mission-surface read routes
through :func:`resolve_status_surface_with_anchor` — directly, or via the
blessed ``resolve_surface_dir_or_typed_error`` delegator (aggregate /
``mission_runtime``) — so no secondary fallback or parallel resolution
mechanism survives outside this seam. ``coordination/status_transition.py``'s
former path-shape topology predicates (the #1900 5th selection site) now
delegate to :func:`classify_worktree_topology` / :func:`is_registered_coord_worktree`
here; the C-002 topology-ratchet allowlist entry that reserved them is drained
(tests/architectural/test_topology_resolution_boundary.py). Any contributor
reaching for a parallel resolution path should treat this constraint as
load-bearing (NFR-003 compliance boundary).

**The status read door is canonical** (ADR ``2026-11-06-2-one-status-read-contract``,
Mission lane-worktree-model-hardening WP05): the source decision of a status read lives in
:func:`specify_cli.status.read_surface.resolve_status_read`.
:func:`resolve_status_surface_with_anchor` delegates its decision there and only projects it to
the legacy path form for the callers WP06/WP07 have not moved onto the door yet. The former
loud repository-root fallback for an EMPTY coordination worktree (Option B, ADR
``2026-06-19-1``) is gone for status reads: an empty or unmaterialized coordination worktree
reads the committed coordination branch, and only a branch that holds no log yet takes the
declared pre-seed fallback to the write checkout. (The coord-*deleted* case stays a hard-fail
-- :class:`CoordinationBranchDeleted`, #1848 -- because a deleted branch carrying unmerged
status is data loss, not a degraded read.)

Coord-topology resolution happens **exactly once** (FR-036). The coord-aware
:func:`candidate_feature_dir_for_mission` resolver already returns the
coordination-worktree feature dir whenever that worktree is materialized on
disk; this module therefore never re-invokes that resolver on an
already-resolved root. The only remaining case it handles directly is the
transitional window where ``meta.json`` declares ``coordination_branch`` but
the coord worktree has not been materialized yet — there it composes the coord
path **once**, by hand, rather than resolving a second time. Re-running the
coord-aware resolver against a coord root nested
``.worktrees/<m>-coord/.worktrees/<m>-coord/…`` (the #1772 double-resolution
bug); building the path directly avoids that.
"""

from __future__ import annotations

import enum
import logging
import ntpath
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

import kernel.paths as kernel_paths
from kernel.git import GitCommandError, tree_paths
from kernel.git.read_cache import Depends, cached_git_read
from kernel.git.remote import resolve_remote
from kernel.git.tracking_branch import ensure_local_tracking_branch, is_local_head, owning_tracking_ref
from mission_runtime import (
    CommitTarget,
    MissionArtifactKind,
    MissionTopology,
    OwnedCheckout,
    classify_topology,
    mission_file_basenames_for_kind,
    resolve_write_target_or_degrade,
    routes_through_coordination,
)
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.git.remote_probes import RemoteLookup, remote_branch_lookup
from specify_cli.lanes.branch_naming import mid8_from_slug
from specify_cli.missions._read_path_resolver import (
    CoordState,
    StatusReadPathNotFound,
    _canonicalize_primary_read_handle,
    _compose_primary_feature_dir,
    _declared_mid8,
    candidate_feature_dir_for_mission,
    coord_feature_dir,
    probe_coord_state,
    read_primary_meta,
    stored_topology_from_meta,
)

__all__ = [
    "CoordinationBranchDeleted",
    "CoordinationWorktreeUnmaterialized",
    "ResolvedStatusSurface",
    "StatusReadPathNotFound",
    "WorktreeRegistryUnavailable",
    "WorktreeTopology",
    "classify_worktree_topology",
    "coord_branch_tracking_ref",
    "ensure_coord_branch_local_head",
    "is_registered_coord_worktree",
    "is_under_worktrees_segment",
    "materialize_coord_surface_for_write",
    "primary_read_targets_coord_worktree",
    "read_worktree_registry",
    "resolve_declared_mid8",
    "resolve_for_write",
    "resolve_status_surface",
    "WorktreeCheckouts",
    "resolve_status_surface_with_anchor",
    "worktree_checkouts",
]

logger = logging.getLogger(__name__)

_WORKTREES_SEGMENT = ".worktrees"
_COORD_SUFFIX = "-coord"
_STATUS_EVENTS_FILENAME = "status.events.jsonl"


def _topology_uses_coord_surface(topology: MissionTopology) -> bool:
    """True when *topology* places the status surface on a coordination ref.

    Thin call-through to the ONE canonical routing predicate
    (:func:`mission_runtime.routes_through_coordination`) over the ONE canonical
    coord-routing set — no second ``{COORD, LANES_WITH_COORD}`` set is restated
    here (FR-005 / SC-001). The surface-shape projection of the WP02 stored
    topology (FR-004): the PRIMARY-vs-coord decision is READ from the topology,
    not re-inferred from ``coordination_branch is None`` (the retired #2069 third
    derivation). Retained as a thin shim so the cross-module
    ``_read_path_resolver`` consumer keeps its import; WP17 collapses both onto
    the canonical predicate directly.
    """
    return routes_through_coordination(topology)


class WorktreeTopology(enum.Enum):
    """How a worktree path relates to a mission's commit destination.

    Produced ONLY by :func:`classify_worktree_topology`. No consumer may derive
    topology from path shape directly (C-SEAM-1): the ``-coord`` suffix and the
    ``.worktrees`` segment merely *propose*; the ``git worktree list
    --porcelain`` registry *disposes*.
    """

    PRIMARY = "primary"
    """The main checkout (not under a registered ``.worktrees`` entry)."""
    COORD_WORKTREE = "coord_worktree"
    """A registered ``<slug>-<mid8>-coord`` worktree."""
    LANE_WORKTREE = "lane_worktree"
    """A registered lane worktree (registered, but NOT coord)."""
    UNREGISTERED = "unregistered"
    """Under ``.worktrees`` but absent from the git registry (husk, F-005)."""


class WorktreeRegistryUnavailable(RuntimeError):
    """Raised when the git worktree registry cannot be read.

    Name proposes coord/lane topology; without the registry to dispose, the
    seam fails closed rather than guessing from path shape (NFR-003). Carries a
    stable ``error_code`` so callers route without string parsing.
    """

    error_code: str = "WORKTREE_REGISTRY_UNAVAILABLE"

    def __init__(self, *, repo_root: Path, detail: str) -> None:
        self.repo_root = repo_root
        self.detail = detail
        super().__init__(f"Could not read the git worktree registry at {repo_root}: {detail}. Topology cannot be determined from path shape alone; fail closed.")


def _target_log_shows_landing(repo_root: Path, primary_candidate: Path) -> str | None:
    """The latest done date when the target's status log shows a landing, else ``None`` (#7433).

    The one terminal-WP rule (:mod:`specify_cli.status.landing_evidence`, ADR ``2026-11-06-2``)
    applied to the log consolidation lands on the target. ``mission_number`` plays no part
    (#5471 assigns it to Missions that never landed). Non-raising: an absent or unreadable log
    answers ``None`` (the ordinary flatten remedy).
    """
    from specify_cli.status import landing_evidence_at_target

    evidence = landing_evidence_at_target(repo_root, primary_candidate)
    return evidence.merged_at if evidence.holds else None


# ``StatusReadPathNotFound`` resolves to ``Any`` under this project's mypy
# config because ``src/specify_cli/missions/`` is in the mypy ``exclude`` list
# (pyproject ``[tool.mypy] exclude``), so mypy cannot see the real base class
# and reports ``cannot subclass "Any"``. The subclass is correct and intended:
# every existing ``except StatusReadPathNotFound`` handler must keep catching
# R3 (fail-closed), while the distinct ``error_code`` lets callers route on the
# deleted-branch recovery. The mypy error is a config artifact, not a code
# defect — narrowly suppressed here with rationale per the project's
# suppression policy. The CI-authoritative invocation
# (``mypy --strict src/specify_cli src/charter src/doctrine``) resolves the base
# class normally, so ``[misc]`` does not fire there and would be reported as
# ``unused-ignore``; pairing both codes keeps the suppression silent under BOTH
# the single-file run (``[misc]``) and the full-package CI run (``[unused-ignore]``).
class CoordinationBranchDeleted(StatusReadPathNotFound):  # type: ignore[misc, unused-ignore]
    """#1889 row R3: ``coordination_branch`` is declared in ``meta.json`` but the
    branch no longer exists in git (deleted), and the coord worktree is absent.

    A deleted coord branch carrying unmerged status is *data loss*, not a
    degraded read — surfaced loudly with an actionable ``next_step`` and a
    distinct ``error_code`` so the resolver NEVER silently falls back to the
    primary checkout (composes with the #1848 status-transition carve-out).

    Subclasses :class:`StatusReadPathNotFound` so existing fail-closed handlers
    still catch it, while the distinct ``error_code`` / type lets callers that
    care surface the deleted-branch recovery path.
    """

    error_code: str = "COORDINATION_BRANCH_DELETED"

    def __init__(
        self,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coordination_branch: str,
        coord_candidate: Path,
        primary_candidate: Path,
    ) -> None:
        self.coordination_branch = coordination_branch
        landed_at = _target_log_shows_landing(repo_root, primary_candidate)
        if landed_at is not None:
            # A landed Mission whose coordination branch consolidation removed, recorded before
            # ``merged_at`` existed (#4090): flattening would be the wrong repair, the backfill
            # migration stamps the landing marker (#7433). The terminal-WP evidence only picks
            # the remedy text here; the landed verdict stays ``mission_has_landed`` alone.
            self.next_step = (
                f"The coordination branch {coordination_branch!r} declared in "
                f"meta.json no longer exists, and the status log on the target shows "
                f"every work package done or canceled (last done {landed_at}) but "
                f"meta.json has no merged_at: this Mission landed before the landing "
                f"marker was recorded. Run `spec-kitty upgrade` to stamp merged_at; do "
                f"not drop the `coordination_branch` key."
            )
        else:
            self.next_step = (
                f"The coordination branch {coordination_branch!r} declared in "
                f"meta.json does not exist in git (never created or deleted). "
                f"Flatten the mission — drop the `coordination_branch` key from "
                f"meta.json — to recover: run `spec-kitty doctor coordination --fix --mission {mission_slug}` "
                f"to flatten automatically, or remove the key manually and run "
                f"`spec-kitty migrate backfill-topology`."
            )
        super().__init__(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8,
            coord_candidate=coord_candidate,
            primary_candidate=primary_candidate,
        )

    def __str__(self) -> str:  # pragma: no cover - trivial formatting
        return f"Coordination branch {self.coordination_branch!r} for mission {self.mission_slug!r} is declared in meta.json but deleted from git. {self.next_step}"

    @classmethod
    def for_mission(
        cls,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coordination_branch: str | None,
        primary_candidate: Path,
    ) -> CoordinationBranchDeleted:
        """Build the #1848 deleted-branch error payload from the probe's inputs.

        The ONE construction site for the ``DELETED`` → fail-closed policy
        (#4403): every consumer of
        :func:`~specify_cli.missions._read_path_resolver.probe_coord_state`
        that refuses a deleted coordination branch routes through this factory
        instead of hand-rebuilding the same 6-kwarg payload — this resolver's
        ``resolve_status_surface_with_anchor``, ``mission_runtime.resolution``'s
        ``_resolve_status_surface_dir`` effective-root arm and
        ``_classify_artifact_surface``, and ``_read_path_resolver``'s
        ``_resolve_not_found`` DELETED tail and ``resolve_handle_to_read_path``
        pre-probe tail. (The issue counted three sites; the two
        ``_read_path_resolver`` legs are the same policy and were consolidated
        in the same pass — the whack-a-field risk was two of five sites
        drifting on a ``CoordState``→policy contract change.)

        ``coord_candidate`` is composed here via WP01's
        :func:`~specify_cli.missions._read_path_resolver.coord_feature_dir`
        single grammar — the one value every site already built identically.
        ``primary_candidate`` stays a caller parameter because its PROVENANCE
        genuinely differs per site (the seam-resolved ``read_dir_for`` dir, a
        backfill-recovered bare dir, or the composed primary dir); each site's
        own in-hand value is the authoritative primary anchor.

        ``coordination_branch`` is ``str | None`` only defensively:
        ``probe_coord_state`` can answer ``DELETED`` only when a branch was
        supplied, so the ``or ""`` coercion below is unreachable on any real
        call path (kept so a future caller cannot crash the data-loss raise
        with a ``None`` branch).
        """
        return cls(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8,
            coordination_branch=coordination_branch or "",
            coord_candidate=coord_feature_dir(repo_root, mission_slug, mid8),
            primary_candidate=primary_candidate,
        )


# See the ``CoordinationBranchDeleted`` comment above this class for why the
# ``StatusReadPathNotFound`` subclass triggers a mypy config artifact
# (``src/specify_cli/missions/`` is excluded from ``[tool.mypy] exclude``) that
# is narrowly suppressed here for the same reason, with the same pairing of
# codes for the single-file vs. full-package mypy invocations.
class CoordinationWorktreeUnmaterialized(StatusReadPathNotFound):  # type: ignore[misc, unused-ignore]
    """#4959 (mission ``coord-read-fail-closed``, DM-01M38VWD): ``coordination_branch``
    is declared in ``meta.json`` AND still exists in git, but the coordination
    worktree has never been materialized on disk (the fresh-clone / CI /
    removed-worktree window — :attr:`~specify_cli.missions._read_path_resolver.
    CoordState.UNMATERIALIZED`).

    Before this fix, a coord-partition read in this state silently substituted
    the empty PRIMARY checkout for the (not-yet-existing) coord surface —
    readers then acted on that emptiness as if it were the real document (a
    tracer writer would clobber from its default header; a no-catch reader
    would treat "no content" as "nothing was ever written"). The branch is NOT
    lost — unlike :class:`CoordinationBranchDeleted` — so the actionable
    recovery is to MATERIALIZE the coordination worktree, never to flatten the
    mission (flattening a coord branch that still carries real history would
    be destructive and is the wrong recovery here).

    Subclasses :class:`StatusReadPathNotFound` so every existing fail-closed
    handler keeps catching it (sanctioned read-only degraders such as
    ``mission_runtime.read_dir_degrade`` and ``review.cycle`` continue to
    degrade unchanged), while the distinct ``error_code`` lets a caller that
    cares route on the materialize-vs-flatten distinction.

    #4979 (FR-006): ``next_step`` branches on whether *coordination_branch* is
    still a LOCAL head (:func:`_coord_branch_is_local_head`, the same
    LOCAL-strict signal the write gate uses, C-002). A remote-only branch
    (single-branch/shallow/CI clone, or a pruned remote-tracking ref) reached
    this state via :func:`_coord_branch_exists`'s new remote arm — ``doctor
    workspaces --fix``'s ``git worktree add`` would fail on that unfetched ref,
    so the guidance leads with the canonical remote-only steps (#5287,
    :mod:`mission_runtime.coord_remedy`): fetch the branch from the remote that
    owns it into its remote-tracking ref (only when this clone lacks it), create
    the local branch, then ``doctor coordination --fix``. A local head that is
    simply not yet checked out keeps the self-materializes-or-``doctor
    coordination --fix`` guidance.
    """

    error_code: str = "COORDINATION_WORKTREE_UNMATERIALIZED"

    def __init__(
        self,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coordination_branch: str,
        coord_candidate: Path,
        primary_candidate: Path,
    ) -> None:
        self.coordination_branch = coordination_branch
        self.next_step = self._compose_next_step(repo_root, coordination_branch, mission_slug, mid8, coord_candidate)
        super().__init__(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8,
            coord_candidate=coord_candidate,
            primary_candidate=primary_candidate,
        )

    def __str__(self) -> str:  # pragma: no cover - trivial formatting
        return f"Coordination branch {self.coordination_branch!r} for mission {self.mission_slug!r} is unmaterialized. {self.next_step}"

    @staticmethod
    def _compose_next_step(
        repo_root: Path,
        coordination_branch: str,
        mission_slug: str,
        mid8: str,
        coord_candidate: Path,
    ) -> str:
        """Branch the recovery guidance on local-head vs remote-only (FR-006).

        ``coordination_branch`` empty (the defensive ``or ""`` coercion —
        unreachable on any real call path per :meth:`for_mission`) keeps the
        local-head guidance: there is no branch name to fetch.

        #5113: both branches lead with the command that ACTUALLY materializes
        the worktree. The primary remedy is ``spec-kitty doctor coordination
        --mission <slug> --fix`` (which #5166 wires up to materialize a missing
        coordination worktree), with the concrete ``git worktree add`` against
        the coord worktree ROOT (mirroring the #2240 ``_coordination_doctor.py``
        COORDINATION_WORKTREE_MISSING hint) named as the manual fallback for
        when the doctor command cannot. Neither branch names ``spec-kitty
        doctor workspaces --fix`` (which only removes stale registrations and
        cannot create a worktree). Coordination writes now self-materialize on
        demand (#5166 extends ``materialize_coord_surface_for_write`` to the
        decision-write path), so this message is the manual path. The worktree
        path is composed via the canonical ``CoordinationWorkspace.worktree_path``
        (a pure path composer; requires a non-empty mid8, guaranteed for an
        UNMATERIALIZED state), falling back to the read-path grammar defensively.

        #5287: the remote-only arm prints the canonical steps from
        :mod:`mission_runtime.coord_remedy` (fetch from the resolved remote only
        when this clone lacks the tracking ref, create the local branch, then the
        doctor). It no longer claims the checkout "has not fetched" the branch,
        which is false on a fresh clone, nor hard-codes ``origin``.
        """
        if mid8:
            from specify_cli.coordination.workspace import CoordinationWorkspace

            coord_worktree_root: Path = CoordinationWorkspace.worktree_path(repo_root, mission_slug, mid8)
        else:  # pragma: no cover - mid8 is always resolved for UNMATERIALIZED
            coord_worktree_root = coord_candidate.parent.parent
        doctor_cmd = f"spec-kitty doctor coordination --mission {mission_slug} --fix"
        materialize_cmd = f"git -C {shlex.quote(str(repo_root))} worktree add {shlex.quote(str(coord_worktree_root))} {coordination_branch}"
        if coordination_branch and not _coord_branch_is_local_head(repo_root, coordination_branch):
            from mission_runtime import coordination_doctor_command, remote_only_branch, remote_only_steps

            steps = remote_only_steps(
                remote_only_branch(repo_root, coordination_branch),
                repo_root,
                coordination_doctor_command(mission_slug),
            )
            return (
                f"The coordination branch {coordination_branch!r} declared in "
                f"meta.json exists only on a remote: this checkout has no local "
                f"branch for it, so its coordination worktree is not "
                f"materialized. {steps} If that command cannot, materialize it "
                f"manually with `{materialize_cmd}` once the local branch exists. "
                f"Keep the `coordination_branch` key in meta.json as-is — the "
                f"branch is not lost."
            )
        return (
            f"The coordination branch {coordination_branch!r} declared in "
            f"meta.json exists in git, but its coordination worktree has not "
            f"been materialized yet. Coordination writes such as "
            f"`spec-kitty agent decision open` materialize it on demand; to "
            f"materialize it now, run `{doctor_cmd}` (if that command cannot, "
            f"materialize it manually with `{materialize_cmd}`). "
            f"`spec-kitty doctor workspaces --fix` only removes stale "
            f"registrations and cannot create the worktree. Keep the "
            f"`coordination_branch` key in meta.json as-is — the branch is "
            f"not lost, only not yet checked out."
        )

    @classmethod
    def for_mission(
        cls,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coordination_branch: str | None,
        primary_candidate: Path,
    ) -> CoordinationWorktreeUnmaterialized:
        """Build the #4959 unmaterialized-worktree error payload.

        Mirrors :meth:`CoordinationBranchDeleted.for_mission` — the ONE
        construction site for the ``UNMATERIALIZED`` → fail-closed policy, so
        every seam consumer builds the same payload shape instead of
        hand-rolling it. ``coord_candidate`` is composed via the same
        :func:`~specify_cli.missions._read_path_resolver.coord_feature_dir`
        single grammar as the sibling; ``primary_candidate`` stays a caller
        parameter because its provenance genuinely differs per call site.

        ``coordination_branch`` is ``str | None`` only defensively:
        ``probe_coord_state`` can answer ``UNMATERIALIZED`` only when a
        branch was supplied, so the ``or ""`` coercion below is unreachable
        on any real call path (kept so a future caller cannot crash this
        raise with a ``None`` branch).
        """
        return cls(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8,
            coordination_branch=coordination_branch or "",
            coord_candidate=coord_feature_dir(repo_root, mission_slug, mid8),
            primary_candidate=primary_candidate,
        )


@dataclass(frozen=True)
class WorktreeCheckouts:
    """What ``git worktree list --porcelain`` says each checkout is: its path and the branch it has checked out.

    ``entries`` holds ``(path as git printed it, full branch ref or None)`` in git's order
    (the main checkout first); ``None`` is a detached or bare checkout. ``failure`` is the
    detail of a listing git refused (``entries`` is then empty).
    """

    entries: tuple[tuple[Path, str | None], ...]
    failure: str | None = None

    def holder_of(self, full_ref: str) -> Path | None:
        """The first checkout that has *full_ref* checked out, or ``None``."""
        return next((path for path, branch in self.entries if branch == full_ref), None)


def _list_worktree_checkouts(repo_root: Path) -> WorktreeCheckouts:
    # #7689: the full listing is shared with every other reader of it (the same key as
    # ``ref_advance._list_worktrees``) and fingerprinted on the whole git metadata.
    result = cached_git_read(
        repo_root,
        ("worktree-list-porcelain", str(repo_root)),
        lambda: subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "list", "--porcelain"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ),
        store_if=lambda listing: listing.returncode == 0,  # a failed listing is never reused by any reader of the key
    )
    if result.returncode != 0:
        return WorktreeCheckouts((), failure=result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}")
    entries: list[tuple[Path, str | None]] = []
    for line in result.stdout.splitlines():
        # Kept exactly as git printed them (the holder lookup's pre-#8003 parse); the registry strips its own copy.
        if line.startswith("worktree "):
            entries.append((Path(line[len("worktree ") :]), None))
        elif line.startswith("branch ") and entries:
            entries[-1] = (entries[-1][0], line[len("branch ") :])
    return WorktreeCheckouts(tuple(entries))


def worktree_checkouts(repo_root: Path) -> WorktreeCheckouts:
    """Every checkout of the repository at *repo_root* and the branch it has checked out (#8003).

    The one read behind :func:`read_worktree_registry` and the branch-holder lookup
    (``status.read_surface.non_lane_checkout_holding_branch``). Its answer is a function of
    the checkouts alone (:class:`kernel.git.read_cache.Depends` ``checkouts``: each
    ``HEAD``'s symbolic target, the config, the linked worktrees' administrative files and
    whether each checkout exists), never of a branch's value. So inside a run scope a repeat
    costs no process across the run's own ref moves, and a checkout switch, a branch rename
    or a worktree add, move, remove, lock or prune re-asks git before the next answer.
    Outside a scope it is the plain listing. A failed listing is returned, never stored.

    Raises:
        OSError: git cannot be started (never stored).
    """
    return cached_git_read(
        repo_root,
        ("worktree-checkouts", str(repo_root)),
        lambda: _list_worktree_checkouts(repo_root),
        depends=Depends(checkouts=True),
        store_if=lambda listing: listing.failure is None,
    )


def read_worktree_registry(repo_root: Path) -> frozenset[Path]:
    """Return resolved paths registered in ``git worktree list --porcelain``.

    The single authority for "is this path a registered worktree". Fails closed
    via :class:`WorktreeRegistryUnavailable` when git cannot be consulted —
    name-derived guessing is never substituted (NFR-003). Exemplar:
    ``cli/commands/doctor.py:~3063`` (the cache-once-per-pass pattern).

    Batch callers (dashboard scanner, status_service contract routing) read this
    once and pass the result as ``registry=`` to :func:`classify_worktree_topology`
    rather than re-shelling per path.
    """
    try:
        listing = worktree_checkouts(repo_root)
    except OSError as exc:  # git missing / not executable
        raise WorktreeRegistryUnavailable(repo_root=repo_root, detail=str(exc)) from exc
    if listing.failure is not None:
        raise WorktreeRegistryUnavailable(repo_root=repo_root, detail=listing.failure)
    registered: set[Path] = set()
    for path, _branch in listing.entries:
        try:
            registered.add(Path(str(path).strip()).resolve())
        except OSError:
            continue
    return frozenset(registered)


def is_under_worktrees_segment(path: Path) -> bool:
    """Return whether *path* lives under a ``.worktrees`` segment (shape only).

    The blessed home for the ``".worktrees" in parts`` idiom (C-SEAM-1). This is
    a pure *shape proposal* — it answers "does this path's layout look like a
    worktree path", NOT "is it a registered coord worktree". Contract-label
    consistency guards (status_service) use this; topology *routing* decisions
    must use :func:`is_registered_coord_worktree` / :func:`classify_worktree_topology`,
    which additionally consult the git registry so a husk cannot spoof the
    authority.
    """
    return _WORKTREES_SEGMENT in path.parts


def _resolves_within(path: Path, ancestor: Path) -> bool:
    """True when *path* resolves to *ancestor* itself or nested beneath it.

    A local re-implementation of ``mission_runtime.owned_checkout._is_within``
    rather than an import of it: that name is a private submodule symbol, and
    gates MR-1/MR-2 (``tests/architectural/test_mission_runtime_surface.py``)
    forbid reaching past the ``mission_runtime`` package root for anything but
    :class:`OwnedCheckout` / ``OwnedRefusalCode``. Both paths are resolved
    with ``strict=False`` so a not-yet-created path (a first write creates
    ``feature_dir``) still compares correctly, and a symlinked alias of the
    owned root collapses to the same identity. Windows case-folding mirrors
    WP01's rule exactly (``ntpath.normcase`` via the patchable
    ``kernel_paths.is_windows()`` seam) -- never ``str.casefold()`` or the
    bare ``os.path.normcase`` (see ``mission_runtime.owned_checkout._is_within``
    docstring for why not).
    """
    resolved_path = path.resolve(strict=False)
    resolved_ancestor = ancestor.resolve(strict=False)
    if kernel_paths.is_windows():
        norm_path = ntpath.normcase(str(resolved_path))
        norm_ancestor = ntpath.normcase(str(resolved_ancestor))
        if norm_path == norm_ancestor:
            return True
        return any(ntpath.normcase(str(parent)) == norm_ancestor for parent in resolved_path.parents)
    return resolved_path == resolved_ancestor or resolved_ancestor in resolved_path.parents


def primary_read_targets_coord_worktree(path: Path, *, owned: OwnedCheckout | None) -> bool:
    """Does a repository-root-labelled contract *path* target a coordination worktree?

    The ONE place the status contract layer (``status_service.py``) asks this
    question (WP06, FR-013/FR-014). The *validated ownership fact*, when
    supplied, is consulted BEFORE path shape: a path inside ``owned.owned_root``
    is never coordination, no matter its ``.worktrees``-shaped ancestry --
    the exemption is sound only because ``owned`` was minted by the canonical
    validator (:func:`specify_cli.core.owned_mission.resolve_owned_mission`),
    which already proved registration, branch and topology for that specific
    checkout. The exemption covers ONLY the fact's own subtree: a sibling
    worktree under the same repository root (a registered coordination
    worktree, or an unrelated lane) still classifies by shape.

    When no fact covers *path* (``owned is None``, or *path* lies outside
    ``owned.owned_root``), classification falls through to
    :func:`is_under_worktrees_segment` -- today's shape-only answer,
    byte-identical for every non-owned caller.

    NFR-002: zero git subprocess calls in every branch. The fact already
    proves registration and branch; consulting the worktree registry here
    would re-derive what the fact already established.
    """
    if owned is not None and _resolves_within(path, owned.owned_root):
        return False
    return is_under_worktrees_segment(path)


def _enclosing_worktree_root(path: Path) -> Path | None:
    """Return the ``.worktrees/<name>`` ancestor of *path*, or ``None``.

    Walks the resolved path's parents looking for the first directory whose
    parent is the ``.worktrees`` segment. ``path`` itself is included so a
    worktree-root argument resolves to itself.
    """
    resolved = path.resolve(strict=False)
    for candidate in (resolved, *resolved.parents):
        if candidate.parent.name == _WORKTREES_SEGMENT:
            return candidate
    return None


def classify_worktree_topology(
    path: Path,
    *,
    repo_root: Path | None = None,
    registry: frozenset[Path] | None = None,
) -> WorktreeTopology:
    """Classify *path* against the git worktree registry (C-SEAM-1).

    The ``-coord`` suffix and ``.worktrees`` segment only *propose* topology;
    the registry *disposes*:

    * a path with no ``.worktrees`` ancestor → :attr:`WorktreeTopology.PRIMARY`;
    * a ``.worktrees/<name>`` ancestor that git registers and whose name ends in
      ``-coord`` → :attr:`WorktreeTopology.COORD_WORKTREE`;
    * a registered ``.worktrees`` ancestor that is NOT coord →
      :attr:`WorktreeTopology.LANE_WORKTREE`;
    * a ``.worktrees`` ancestor absent from the registry (husk, F-005) →
      :attr:`WorktreeTopology.UNREGISTERED`.

    Single git-registry read per call (or none when *registry* is injected).
    Callers that route many paths in one pass (status_service) MUST pass the
    cached *registry* set rather than re-shelling per path.

    Args:
        path: The path whose topology is classified.
        repo_root: Repo root for the registry read. Defaults to the first git
            checkout enclosing *path* — but injecting it (and *registry*) is
            preferred for batch callers.
        registry: An already-parsed porcelain set. When provided, NO git is
            consulted (the path is matched against it directly).

    Raises:
        WorktreeRegistryUnavailable: when *registry* is omitted and the git
            registry cannot be read — fail closed, never guess.
    """
    worktree_root = _enclosing_worktree_root(path)
    if worktree_root is None:
        return WorktreeTopology.PRIMARY

    if registry is None:
        root_for_registry = repo_root if repo_root is not None else path
        registry = read_worktree_registry(root_for_registry)

    if worktree_root not in registry:
        # Name proposes a worktree; the registry disposes: a husk (F-005).
        return WorktreeTopology.UNREGISTERED
    if worktree_root.name.endswith(_COORD_SUFFIX):
        return WorktreeTopology.COORD_WORKTREE
    return WorktreeTopology.LANE_WORKTREE


def is_registered_coord_worktree(
    path: Path,
    *,
    repo_root: Path | None = None,
    registry: frozenset[Path] | None = None,
) -> bool:
    """True iff *path* is inside a worktree that BOTH ends in ``-coord`` AND is
    registered in ``git worktree list --porcelain``.

    The ``-coord`` suffix only *proposes* coord topology; the porcelain registry
    *disposes*. A lane worktree, the primary checkout, or a husk (suffix
    present, not registered) returns ``False`` — killing the split-brain where a
    lane/husk path silently receives coord write-contract routing (#1589/#1821,
    F-005 husks).

    Convenience predicate over :func:`classify_worktree_topology`; see it for
    the ``repo_root`` / ``registry`` semantics and the fail-closed posture.
    """
    return classify_worktree_topology(path, repo_root=repo_root, registry=registry) is WorktreeTopology.COORD_WORKTREE


def _roots_own_checkout(repo_root: Path) -> bool:
    """Return whether *repo_root* is itself the root of the repository git finds.

    ``git rev-parse`` answers for ANY directory inside a repository, so on a host
    where an ancestor of *repo_root* happens to be some unrelated checkout
    (#154), the walk-up finds THAT repo and a ref lookup below would judge this
    mission's declared coordination branch against a stranger's ref space. A
    linked worktree still roots its own checkout (``--show-toplevel`` names the
    worktree); a bare repo roots its git dir AT ``repo_root``.
    """
    try:
        top = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        if top.returncode == 0:
            return Path(top.stdout.strip()).resolve() == repo_root.resolve()
        # No work tree here: either not a repository at all, or a bare repo.
        gitdir = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--absolute-git-dir"],
            check=False,
            capture_output=True,
            text=True,
        )
        return gitdir.returncode == 0 and Path(gitdir.stdout.strip()).resolve() == repo_root.resolve()
    except OSError:
        return False


def _coord_branch_exists_via_remote(repo_root: Path, coord_branch: str) -> bool:
    """Consult the shared remote primitive (#4979 FR-001/FR-003, C-001).

    The LAST arm of :func:`_coord_branch_exists`, reached only after the local
    head and the ``refs/remotes/`` fast paths both miss (NFR-001 ordering): a
    coordination branch that lives ONLY on a remote (single-branch / shallow /
    CI clone, or a pruned local remote-tracking ref — neither of which the
    ``refs/remotes/`` scan above can see) is NOT "never created". A ``HIT`` or
    an inconclusive ``ERROR`` both fail closed toward "present"; a reachable
    ``CLEAN_MISS`` across every remote — or zero remotes configured at all —
    preserves the genuine-deletion verdict (FR-002/FR-003).
    """
    outcome = remote_branch_lookup(repo_root, coord_branch)
    return outcome in (RemoteLookup.HIT, RemoteLookup.ERROR)


def _coord_branch_exists(repo_root: Path, coord_branch: str) -> bool:
    """Return whether *coord_branch* still exists in git or on any remote.

    Used to split #1889 row R2 (branch exists, worktree not yet materialized)
    from row R3 (branch DELETED). A registry read cannot tell these apart — only
    the ref existence does. Fails closed: when git is unreadable OR ``repo_root``
    is not the root of its own git repository — including an ad-hoc directory
    that merely sits INSIDE some enclosing checkout, where the enclosing repo's
    refs say nothing about this mission's branch (#154) — the branch is treated
    as present (R2/R2′ path), because the materialization guard one level up
    still fail-closes; we never *invent* a deleted-branch error from a
    non-repo / foreign-repo context.

    #4979 (FR-001): once the local head AND the already-fetched
    ``refs/remotes/`` scan both miss, the LAST arm consults the shared
    :func:`~specify_cli.git.remote_probes.remote_branch_lookup` primitive
    (NFR-001 ordering — never fired when a cheaper arm already answered) so a
    branch that lives only on a remote the local checkout never fetched
    (single-branch / shallow / CI clone, or a pruned remote-tracking ref) is
    still recognised as present rather than "never created".
    """
    try:
        inside = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--git-dir"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return True
    if inside.returncode != 0 or not _roots_own_checkout(repo_root):
        # Not a git repository (e.g. an ad-hoc tmp dir), or only a guest of an
        # enclosing one: we cannot assert the branch was deleted from THIS
        # mission's repo, so do not fire R3. Treat as present.
        return True
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--verify", "--quiet", f"refs/heads/{coord_branch}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return True
    if result.returncode == 0:
        return True
    # Local head absent, but a coordination branch that lives only on a remote
    # (fresh clone, CI checkout, pruned local branch) is NOT "never created".
    # Firing R3 here lets `doctor coordination --fix` delete a genuinely-coord
    # mission's coordination_branch and silently flatten it (#2614 data-loss vector).
    try:
        remotes = subprocess.run(
            ["git", "-C", str(repo_root), "for-each-ref", "--format=%(refname)", "refs/remotes/"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return True
    if remotes.returncode == 0:
        prefix = "refs/remotes/"
        for line in remotes.stdout.splitlines():
            if not line.startswith(prefix):
                continue
            _, _, branch = line[len(prefix) :].partition("/")  # <remote>/<branch...>
            if branch == coord_branch:
                return True
    # #4979: the already-fetched refs/remotes/ scan above cannot see a branch
    # the local checkout never fetched at all (single-branch/shallow/CI clone)
    # or a remote-tracking ref that was pruned while the branch still lives on
    # the actual remote. Consult the remote authority directly.
    return _coord_branch_exists_via_remote(repo_root, coord_branch)


def _coord_branch_is_local_head(repo_root: Path, coord_branch: str) -> bool:
    """Return whether *coord_branch* exists as a LOCAL head (``refs/heads/``).

    Distinct from :func:`_coord_branch_exists`, which treats a remote-only branch
    (``refs/remotes/origin/<branch>``) as present so the READ path never fires the
    #2614 deleted-branch false-positive on a fresh clone. The WRITE gate (S-C /
    #4970) needs the STRICTER signal: only a local head can be checked out into a
    coordination worktree without forking from the primary branch, so a WRITE that
    would otherwise self-materialize the coord surface is safe ONLY when the branch
    is a local head. Fails closed — an unreadable/foreign git context returns
    ``False`` (no local head proven ⇒ the WRITE must refuse rather than clobber).
    """
    return is_local_head(repo_root, coord_branch)


def coord_branch_tracking_ref(repo_root: Path, coord_branch: str) -> str | None:
    """Return the remote-tracking ref this clone holds for *coord_branch*, or ``None``.

    #5936: the remote is the one that owns the branch
    (:func:`kernel.git.remote.resolve_remote`: ``branch.<b>.remote``, then the
    only configured remote, then ``origin``), never a scan of every remote, so
    two remotes carrying different tips can never pick one silently. Local reads
    only; no remote is contacted (ADR 2026-10-06-3). ``None`` when no owning
    remote resolves, or this clone has no commit at
    ``refs/remotes/<remote>/<coord_branch>`` (a single-branch / shallow clone
    that never fetched it, or a pruned tracking ref).
    """
    # Delegates to the one owning-remote rule (#7806). ``resolve_remote`` is passed
    # by this module's binding so it stays this helper's seam.
    return owning_tracking_ref(repo_root, coord_branch, remote_resolver=resolve_remote)


def ensure_coord_branch_local_head(repo_root: Path, coord_branch: str) -> bool:
    """Make *coord_branch* a local head, creating it from its remote-tracking ref (#5936).

    A teammate's clone (``git clone`` / ``git pull`` of a coordination Mission)
    carries the coordination branch only as ``refs/remotes/<remote>/<branch>``.
    That ref IS the branch's shared history, so a local branch started from it
    never forks from the primary branch (the #4970 hazard): this is what rc5's
    ``git worktree add <path> <branch>`` did through git's own remote-tracking
    DWIM. The branch is created with ``--track`` so its upstream is the owning
    remote.

    Returns ``True`` when *coord_branch* is a local head afterwards (already was,
    created here, or created by a concurrent process). Returns ``False``, writing
    nothing, when this clone holds no remote-tracking ref for it
    (:func:`coord_branch_tracking_ref`): the caller keeps refusing, fail-closed,
    because nothing local proves the branch's content.

    Write-side only: a read path must never call this (reads stay side-effect free).
    """
    # Delegates to the one helper (#7806); this module's two named probes stay its seams.
    return ensure_local_tracking_branch(
        repo_root,
        coord_branch,
        start_ref=coord_branch_tracking_ref,
        local_head=_coord_branch_is_local_head,
    )


def coord_branch_has_committed_artifact(
    repo_root: Path,
    coord_branch: str,
    mission_slug: str,
    kind: MissionArtifactKind,
    *,
    mid8: str | None = None,
) -> bool:
    """Return whether *coord_branch* carries a COMMITTED artifact of *kind*.

    The committed-content probe the S-C write gate consults before sanctioning a
    self-materialization write (FR-006 / #4970). A ``CoordState.UNMATERIALIZED``
    local-head coordination branch that ALREADY carries committed matrix content is
    a *stale* head, not a virgin first-write window: materializing over it would
    fork from the primary branch and clobber committed coordination state.

    The probe scans the WHOLE coordination Mission-dir subtree of *coord_branch*
    (``git ls-tree -r``) and matches on the artifact BASENAME, so a path-drifted
    committed matrix (one that migrated to a non-default sub-path) is still
    detected rather than mis-read as "absent" (post-plan F2). Both
    ``issue-matrix.json`` and ``issue-matrix.md`` map to ``ISSUE_MATRIX``, so a
    not-yet-migrated legacy mission is protected too.

    ``mid8`` (coord-artifact-single-home-01M3V4BE WP04, D4 "naming fix" binding
    correction): when given, the subtree is the REAL coordination Mission dir,
    composed via the single verbatim grammar
    (:func:`~specify_cli.lanes.branch_naming.coord_mission_dir_name`) — not the
    bare ``kitty-specs/<mission_slug>/`` this probe used before, which silently
    MISSED a mission whose slug does not already embed its own mid8 suffix (the
    common case). ``mid8=None`` preserves the pre-WP04 composition for a caller
    that has not threaded its ``mid8`` through yet.

    Fail-closed (mirrors :func:`_coord_branch_is_local_head`'s posture), but the
    git-error arm is now EXPLICIT rather than a bare silent ``True`` (binding
    correction): an unreadable git context — a missing/foreign ref, or the git
    binary absent, i.e. anything other than a CLEAN, readable "subtree absent" —
    logs a ``WARNING`` naming the failure, then returns ``True`` (treated as
    present ⇒ the caller REFUSEs), so a genuine infrastructure problem is
    observable rather than indistinguishable from a quiet, correct refusal. The
    pathspec form ``git ls-tree -r --name-only <branch> -- <subtree>`` returns
    exit 0 with EMPTY output for a readable branch whose subtree simply holds no
    such file (⇒ ``False``, a genuine first-write) and a non-zero exit for an
    unresolvable ref (⇒ fail-closed ``True`` + warning), so the two cases never
    collapse together.
    """
    basenames = mission_file_basenames_for_kind(kind)
    if not basenames:
        return False
    mission_dir_name = mission_slug
    if mid8:
        from specify_cli.lanes.branch_naming import coord_mission_dir_name

        mission_dir_name = coord_mission_dir_name(mission_slug, mid8=mid8)
    subtree = f"{KITTY_SPECS_DIR}/{mission_dir_name}/"
    try:
        committed = tree_paths(repo_root, coord_branch, pathspecs=(subtree,))
    except GitCommandError as exc:
        # Explicit git-error arm (binding correction): either the git BINARY is
        # unavailable/unrunnable or the REF is unresolvable (a missing/foreign
        # branch). ``ls-tree`` exits 0 with empty output for a readable branch
        # whose subtree simply holds nothing, so a failure here is never a
        # legitimate "absent" result. Both fail closed to "present" since
        # neither can prove the subtree empty -- but observably, not silently.
        logger.warning(
            "coord_branch_has_committed_artifact: could not list %r on branch %r for mission %r (%s); failing closed to present.",
            subtree,
            coord_branch,
            mission_slug,
            exc,
        )
        return True
    return any(path.name in basenames for path in committed)


def resolve_for_write(
    repo_root: Path,
    mission_slug: str,
    kind: MissionArtifactKind,
    *,
    owned: OwnedCheckout | None = None,
) -> CommitTarget:
    """Fail-closed WRITE-surface resolution — the thin write-side entry point (D1 / S-C).

    The companion of the loud-primary-fallback READ path
    (:func:`resolve_status_surface_with_anchor`, unchanged): one authority, two
    postures. Reads may degrade to the primary checkout; a terminus WRITE must
    NOT — on an unresolved/unmaterialized coordination surface it refuses rather
    than overwrite committed coordination state (#4970).

    Deliberately THIN (RN-F1): it does not re-implement resolution or the
    materialization decision. It delegates BOTH to the real degrade point,
    :func:`mission_runtime.resolve_write_target_or_degrade` in its
    ``terminus_write`` mode (which resolves via the ONE placement authority and
    then consults :func:`mission_runtime.assert_coord_write_materialized`), so the
    write chain and this helper can never drift.

    Returns the resolved :class:`~mission_runtime.CommitTarget`.

    Raises:
        ActionContextError: the mission cannot be resolved, or (code
            ``COORD_WRITE_SURFACE_UNMATERIALIZED``) a coord-routing write's
            coordination surface is unmaterialized/unresolved on this checkout.
    """
    return resolve_write_target_or_degrade(repo_root, mission_slug, kind, degrade_ref=None, terminus_write=True, owned=owned)


def _raise_unmaterialized(
    repo_root: Path,
    mission_slug: str,
    mid8: str,
    coordination_branch: str,
    *,
    cause: BaseException | None = None,
) -> None:
    """Build and raise the ONE #5113 write-gate payload (S1192: one construction site).

    Mirrors :meth:`CoordinationWorktreeUnmaterialized.for_mission`'s payload shape;
    factored out so :func:`materialize_coord_surface_for_write`'s two raise sites
    (remote-only branch, and ``resolve`` re-probe exhaustion) never drift apart.
    """
    error = CoordinationWorktreeUnmaterialized.for_mission(
        repo_root=repo_root,
        mission_slug=mission_slug,
        mid8=mid8,
        coordination_branch=coordination_branch,
        primary_candidate=_compose_primary_feature_dir(repo_root, mission_slug),
    )
    if cause is not None:
        raise error from cause
    raise error


def materialize_coord_surface_for_write(
    repo_root: Path,
    mission_slug: str,
    *,
    coordination_branch: str | None = None,
    mid8: str | None = None,
) -> None:
    """Materialize an absent coordination worktree BEFORE a coordination write (FR-013).

    The ONE seam every coordination-routed write (``decision open`` / ``resolve``
    / ``defer`` / ``cancel``, and any future writer) calls before touching a
    ledger, so a fresh coordination Mission (branch present, worktree never
    materialized — :attr:`~specify_cli.missions._read_path_resolver.CoordState.
    UNMATERIALIZED`) gets its coordination surface materialized up front instead
    of a half-recorded write followed by an uncaught
    :class:`CoordinationWorktreeUnmaterialized` (#5113).

    Reuses the canonical materializer
    (:meth:`~specify_cli.coordination.workspace.CoordinationWorkspace.resolve`)
    rather than re-implementing worktree creation — this helper only decides
    WHETHER and WHEN to call it (D1):

    1. No declared ``coordination_branch`` (flat / ``SINGLE_BRANCH`` / ``LANES``
       Missions): no-op.
    2. Not :attr:`~...CoordState.UNMATERIALIZED` (``MATERIALIZED`` / ``EMPTY``):
       no-op — nothing to materialize, and ``DELETED`` is left to raise
       downstream exactly as it does today.
    3. A branch that is not a local head gets one from this clone's
       remote-tracking ref (:func:`ensure_coord_branch_local_head`, #5936).
       With no such ref it is never auto-materialized before a write (#4970
       parity, S-C) — raises BEFORE any write.
    4. Otherwise materializes via the canonical resolver. A concurrent CLI race
       that materializes the worktree between this function's probe and its own
       ``resolve`` call (plan Risk 4) is tolerated: on a narrowed materialization
       failure, this function re-probes ONCE, and only raises if the surface is
       still not materialized/empty.

    Never called on a read path (D2): reads must stay side-effect free.

    ``coordination_branch`` / ``mid8`` (review cycle 2, coord-artifact-single-
    home-01M3V4BE WP09, B1-residual / Decision ``plan.design.undeclared-coord-
    branch``): an optional override for the AUTHORITATIVE identity the CALLER
    already resolved -- declared, or deterministically DERIVED when
    ``meta.json`` carries no ``coordination_branch`` key. Passing both bypasses
    this function's own ``read_primary_meta`` re-derivation, which only ever
    sees a DECLARED branch and would otherwise no-op (case 1 above) for a
    genuinely coordination-routed Mission whose branch is merely undeclared --
    silently leaving its worktree UNMATERIALIZED instead of proceeding exactly
    as if the branch had been declared. ``None`` (every pre-existing caller,
    including the coordination doctor's ``--fix``, which pre-filters to
    missions that DO declare the field) preserves the historical meta-derived
    behavior byte-for-byte. Passing one without the other is a caller error.
    """
    if coordination_branch is None:
        # Review cycle 3 nit: a caller passing ``mid8`` alone (no
        # ``coordination_branch``) would otherwise fall straight into the
        # re-derivation branch below, which silently OVERWRITES that ``mid8``
        # with meta's own derivation -- contradicting the docstring's
        # "passing one without the other is a caller error". Guarded
        # symmetrically with the ``mid8 is None`` check below.
        if mid8 is not None:
            raise ValueError("materialize_coord_surface_for_write: coordination_branch must accompany an explicit mid8 override")
        meta, _ = read_primary_meta(repo_root, mission_slug)
        raw_coordination_branch = meta.get("coordination_branch")
        if not raw_coordination_branch:
            return
        coordination_branch = str(raw_coordination_branch)
        mid8 = resolve_declared_mid8(meta, mission_slug)
    if mid8 is None:
        raise ValueError("materialize_coord_surface_for_write: mid8 must accompany an explicit coordination_branch override")

    state = probe_coord_state(repo_root, mission_slug, mid8, coordination_branch=coordination_branch)
    if state is not CoordState.UNMATERIALIZED:
        return

    # #5936: a branch this clone holds only as a remote-tracking ref (a teammate's
    # clone / pull) gets its local head from that ref first, as rc5 did. With no
    # such ref nothing local proves the branch's content, so the write refuses.
    if not ensure_coord_branch_local_head(repo_root, coordination_branch):
        _raise_unmaterialized(repo_root, mission_slug, mid8, coordination_branch)

    from specify_cli.coordination.workspace import (  # noqa: PLC0415
        CoordinationWorkspace,
        CoordinationWorkspaceBranchMismatch,
        CoordinationWorkspaceIdentityUnresolved,
    )

    try:
        CoordinationWorkspace.resolve(repo_root, mission_slug, mid8)
    except (
        OSError,
        subprocess.SubprocessError,
        CoordinationWorkspaceBranchMismatch,
        CoordinationWorkspaceIdentityUnresolved,
    ) as exc:
        # Plan Risk 4 — a concurrent CLI process may have materialized (or
        # emptied) the surface between the probe above and this call. Re-probe
        # exactly once before failing loud.
        re_probed = probe_coord_state(repo_root, mission_slug, mid8, coordination_branch=coordination_branch)
        if re_probed in (CoordState.MATERIALIZED, CoordState.EMPTY):
            return
        _raise_unmaterialized(repo_root, mission_slug, mid8, coordination_branch, cause=exc)


@dataclass(frozen=True)
class ResolvedStatusSurface:
    """Single-pass product of the canonical status-surface resolution.

    Carries both halves consumers need so neither re-derives the path (FR-005 /
    #1821):

    * ``surface_path`` — the canonical ``status.events.jsonl`` path (identical
      to :func:`resolve_status_surface`).
    * ``primary_anchor`` — the canonical primary feature-dir anchor
      (``candidate_feature_dir_for_mission``), the CWD-invariant authority the
      transaction-identity logic anchors on (#1737). Resolved exactly once and
      shared, so the historical validate-then-re-derive double resolution is
      gone.
    """

    surface_path: Path
    primary_anchor: Path

    @property
    def read_dir(self) -> Path:
        """Directory containing the resolved ``status.events.jsonl``."""
        return self.surface_path.parent


def resolve_declared_mid8(meta: dict[str, object], mission_slug: str) -> str:
    """Run the ONE sanctioned mid8 cascade; return ``""`` on exhaustion (no raise).

    This is the single canonical mid8-derivation seam (NFR-005, #1868): both
    :func:`_coord_mid8` and the orchestrator's ``_resolve_mission_dir`` consume it
    instead of re-deriving the tier logic. The *raise-on-exhaustion* decision is
    intentionally NOT made here — it belongs to each caller's topology gate (a
    coord-declared topology fails closed; a legacy non-coord mission keeps its
    primary-read path), so this helper returns ``""`` rather than raising.

    Cascade of declared sources (post-083 ``meta.json`` is authoritative):

    1. ``meta.mid8`` — an explicit declared disambiguator, used verbatim.
    2. :func:`resolve_mid8` keyed on the declared ``meta.mission_id`` — derives
       the mid8 from the declared identity (NOT a local ``[:8]`` slice, #1918) and
       trusts the slug's embedded tail only when it provably matches that declared
       identity.
    3. :func:`mid8_from_slug` — the seam's sanctioned best-effort heuristic, used
       ONLY as the final fallback once every *declared* source is exhausted. This
       layer fires for a mission whose canonical ``<slug>-<mid8>`` name embeds the
       real disambiguator but never persisted ``mid8`` / ``mission_id`` (e.g. a
       coord-only-with-tail topology).

    Returns:
        The 8-char mid8 when any tier resolves it, else ``""``.
    """
    # Tiers 1-2 are the declared-only core the directory-alias authority shares
    # (``missions._read_path_resolver._declared_mid8``): one derivation, never a copy (#5751).
    declared: str = _declared_mid8(meta, mission_slug)
    if declared:
        return declared
    # Final fallback: no DECLARED source carries the disambiguator. The seam's
    # sanctioned heuristic reads the mid8 embedded in the canonical
    # ``<slug>-<mid8>`` name — the legitimate coord-topology mid8 for a mission
    # that declared a coordination_branch but never persisted mid8/mission_id.
    slug_mid8: str = mid8_from_slug(mission_slug)
    return slug_mid8


def _coord_mid8(meta: dict[str, object], mission_slug: str, repo_root: Path) -> str:
    """Derive the coord-worktree mid8 from declared authority, or fail closed.

    Runs the single sanctioned cascade (:func:`resolve_declared_mid8`) and applies
    THIS surface's own fail-closed contract: when every tier is exhausted the
    disambiguator is genuinely lost, and composing a coord path would mis-route to
    a wrong-but-plausible surface. Per the 3.x execution invariant ("raises rather
    than silently falling back on unresolvable context"; F-001), this raises
    :class:`StatusReadPathNotFound` instead of fabricating a mid8. (The
    orchestrator's read path makes its OWN topology-gated decision — see
    ``_resolve_mission_dir`` — so the raise lives here, not in the shared helper.)
    """
    mid8 = resolve_declared_mid8(meta, mission_slug)
    if mid8:
        return mid8
    # Cascade exhausted: no declared source carries the disambiguator. Fail
    # closed rather than fabricate a wrong-but-plausible mid8 (FR-005 / F-001).
    # ``coord_candidate`` here is diagnostic-only (never used to touch git), so
    # it is composed directly rather than via ``CoordinationWorkspace.worktree_path``
    # (#2091, invariant M-1): that seam now REQUIRES a non-empty mid8 and would
    # raise ``CoordinationWorkspaceIdentityUnresolved`` before this more specific
    # ``StatusReadPathNotFound`` could be raised with its own diagnostic message.
    raise StatusReadPathNotFound(
        repo_root=repo_root,
        mission_slug=mission_slug,
        mid8="",
        coord_candidate=repo_root / ".worktrees" / f"{mission_slug}-coord" / KITTY_SPECS_DIR / mission_slug,
        primary_candidate=repo_root / KITTY_SPECS_DIR / mission_slug,
    )


def _husk_is_authoritative_surface(repo_root: Path, mission_slug: str) -> bool:
    """True when a ``.worktrees`` husk MAY be the authoritative read surface.

    Gates the ``.worktrees`` short-circuit in
    :func:`resolve_status_surface_with_anchor` against the mission's STORED
    topology (FR-006, the structural #2062 surface read-leg close). The husk's own
    ``meta.json`` must NOT be trusted over the mission's stored shape:

    * a coord-less stored topology (``SINGLE_BRANCH`` / ``LANES``) → ``False``: the
      mission is flattened, so a lingering registered ``-coord`` husk is stale and
      structurally not consulted (the surface re-anchors on PRIMARY);
    * a coord-routing stored topology (``COORD`` / ``LANES_WITH_COORD``) → ``True``:
      a real coord worktree IS the authoritative read (C-006 preservation);
    * NO stored topology (un-backfilled legacy mission) → ``True``: preserve the
      historical husk-consulting behaviour exactly once (FR-003 shell contract),
      so legacy missions whose status genuinely lives on the coord worktree still
      resolve there.

    Reads the stored topology from the PRIMARY ``meta.json`` via the SAME
    :func:`read_primary_meta` / :func:`stored_topology_from_meta` seam the guarded
    read path uses (NFR-004 — one stored-topology authority, no re-inference). A
    malformed / unreadable primary meta degrades to ``True`` (the historical
    husk-consulting behaviour), since without a stored topology the husk short-
    circuit cannot be safely overridden — the downstream primary re-anchor still
    surfaces the malformed-meta diagnostic.
    """
    from specify_cli.core.paths import MissionMetaReadError

    try:
        primary_meta, _ = read_primary_meta(repo_root, mission_slug)
    except (ValueError, OSError, MissionMetaReadError):
        # MissionMetaReadError (FR-007 / #3162): read_primary_meta is routed
        # through the ONE fail-closed reader, so a corrupt/non-object primary
        # meta now emits the typed error instead of a raw ValueError -- the
        # documented degrade-to-True arm below must keep absorbing it.
        return True
    stored = stored_topology_from_meta(primary_meta)
    if stored is None:
        return True
    return _topology_uses_coord_surface(stored)


def _primary_mission_is_completed(primary_dir: Path) -> bool:
    """Return whether the Mission has landed (merge evidence makes PRIMARY authoritative).

    Delegates to the placement seam's one "landed" reader
    (:func:`mission_runtime.mission_has_landed`, ADR 2026-11-06-2/-3), so this resolver and the
    status read door never read two signals. Non-raising.
    """
    from mission_runtime import mission_has_landed

    return mission_has_landed(primary_dir)


def _effective_surface_topology(
    threaded: MissionTopology | None,
    meta: dict[str, object],
    coord_branch: str | None,
) -> MissionTopology:
    """Resolve the surface-SHAPE topology, preferring the STORED value (randy #2).

    The single disposal of the PRIMARY-vs-coordination surface shape for
    :func:`resolve_status_surface_with_anchor`. Precedence (FR-004 / SC-001):

    1. the ``threaded`` topology the caller supplied (the WP02 stored value the
       coord-aware read path already read) wins when present;
    2. otherwise the stored ``topology`` is READ from the in-hand PRIMARY ``meta``
       via the canonical :func:`stored_topology_from_meta` seam — so the relocated
       two-arg call sites READ the stored shape rather than relaying a parallel
       ``classify_topology(coord_branch, …)`` inference (the non-adoption randy
       flagged: a value-derivation surviving as a second inference);
    3. only an un-backfilled legacy mission (no stored ``topology``) derives the
       shape ONCE via WP01's :func:`classify_topology` SSOT from the value-read.

    Every arm lands on the same single topology authority; no arm re-implements
    the 2×2 grid.
    """
    if threaded is not None:
        return threaded
    stored: MissionTopology | None = stored_topology_from_meta(meta)
    if stored is not None:
        return stored
    derived: MissionTopology = classify_topology(coord_branch, has_lanes=False)
    return derived


def resolve_status_surface(
    repo_root: Path,
    mission_slug: str,
    topology: MissionTopology | None = None,
    *,
    for_write: bool = False,
) -> Path:
    """Return the canonical status.events.jsonl path for the given mission.

    Thin wrapper over :func:`resolve_status_surface_with_anchor` that discards
    the carried primary anchor. Retained as the canonical surface-path accessor;
    consumers that also need the CWD-invariant primary anchor (transaction
    identity, #1737) should call :func:`resolve_status_surface_with_anchor`
    instead of re-deriving it.

    ``topology`` (WP02 stored value) decides the PRIMARY-vs-coordination surface
    SHAPE when supplied (FR-004 / SC-001). It is optional only so the historical
    two-arg call sites keep resolving; when omitted the surface defaults to
    coord-routing (matching the legacy ``coordination_branch is not None``
    behaviour) and the per-state transient arms still discriminate via the probe.

    Raises FileNotFoundError when meta.json is absent.
    Raises ValueError when meta.json is malformed.
    """
    return resolve_status_surface_with_anchor(repo_root, mission_slug, topology, for_write=for_write).surface_path


def locate_status_mission(repo_root: Path, mission: str) -> tuple[Path, str, Path]:
    """Locate a Mission for the status read door: ``(candidate dir, dir name, PRIMARY dir)``.

    One canonicalization (F-001): the coord-aware candidate resolution lands a mid8 / ULID /
    numeric-prefix handle on the real Mission directory, whose NAME is the canonical Mission
    dir name; a fail-closed not-found re-anchors on its primary candidate (the coord-empty
    ``<slug>-<mid8>`` handle case). *repo_root* must already be normalized.
    """
    try:
        candidate: Path = candidate_feature_dir_for_mission(repo_root, mission)
    except StatusReadPathNotFound as exc:
        candidate = exc.primary_candidate
    dir_name = candidate.name
    primary_dir: Path = _compose_primary_feature_dir(repo_root, _canonicalize_primary_read_handle(repo_root, dir_name))
    return candidate, dir_name, primary_dir


def resolve_status_surface_with_anchor(
    repo_root: Path,
    mission_slug: str,
    topology: MissionTopology | None = None,
    *,
    for_write: bool = False,
) -> ResolvedStatusSurface:
    """Resolve the status surface's legacy path form and its primary anchor.

    The source decision is the one read door's
    (:func:`specify_cli.status.read_surface.decide_status_read`, ADR 2026-11-06-2); this
    function projects it for callers that still read a path (WP06/WP07 move them onto
    :func:`~specify_cli.status.read_surface.resolve_status_read`):

    * ``WRITE_CHECKOUT`` / ``COORD_WORKTREE`` / ``CONSOLIDATED_TARGET``: the surface's own
      ``status.events.jsonl``;
    * ``COORD_BRANCH_REF`` (empty or unmaterialized coordination worktree): the composed
      coordination path (the ref has no path; the door reads the committed branch);
    * the declared pre-seed fallback: the repository root checkout's log.

    ``primary_anchor`` is the canonical PRIMARY Mission dir (a husk surface anchors on itself).

    ``for_write`` keeps the placement callers' commit-ref orientation
    (coord-artifact-single-home-01M3V4BE WP04, FR-017): no landed check, no ref probe, never a
    fallback to the write checkout, and no side effect.

    Raises FileNotFoundError when meta.json is absent.
    Raises ValueError when meta.json is malformed.
    Raises CoordinationBranchDeleted when the coordination branch was deleted without landing.
    Raises StatusReadPathNotFound when the coord-worktree mid8 cannot be derived.
    """
    from specify_cli.coordination.status_service import StatusSurfaceRefUnreadable
    from specify_cli.status import decide_status_read

    # The one read door decides the source (ADR 2026-11-06-2, WP05): root normalization
    # (lane and coordination worktree roots re-anchor; an unreadable registry fails closed),
    # the landed check before any coordination probe, the husk rule, the stored topology,
    # the coordination state and the declared pre-seed fallback. This function only projects
    # that decision to the legacy path form its callers read until WP06/WP07 move them onto
    # the door. The loud repository-root fallback for an EMPTY coordination worktree is gone
    # (reverses coord-artifact-single-home-01M3V4BE#C-002 / #FR-017): an empty or
    # unmaterialized coordination worktree whose branch holds the log projects to the composed
    # coordination path, never to the repository root checkout's copy.
    try:
        decision = decide_status_read(repo_root, mission_slug, topology, for_write=for_write)
    except StatusSurfaceRefUnreadable:
        # The door fails closed on an unreadable coordination ref; this legacy projection
        # keeps the path it always returned (the composed coordination path) and lets its
        # path reader see what is on disk, until its callers migrate (WP06/WP07).
        decision = decide_status_read(repo_root, mission_slug, topology, for_write=True)
    return ResolvedStatusSurface(surface_path=decision.legacy_path, primary_anchor=decision.primary_anchor)
