"""Mission read-path resolution (WP08 T037, FR-030).

Read-side CLI commands — ``spec-kitty agent tasks status``,
``agent context resolve``, ``agent decision verify`` — must locate
``status.events.jsonl`` / ``status.json`` / ``decisions/index.json``
regardless of the operator's current working directory.  The truth lives
in one of two places depending on mission topology:

* **New topology** (post-WP03): the coordination worktree at
  ``<repo_root>/.worktrees/<slug>-<mid8>-coord/kitty-specs/<slug>-<mid8>/``.
  All lane processes write through ``BookkeepingTransaction``, which
  commits to that worktree; lanes themselves do not carry the status
  files (sparse-checkout policy excludes them).
* **Legacy mission** (pre-WP03): no coord worktree exists.  The status
  files live in the primary checkout at
  ``<repo_root>/kitty-specs/<slug>[-<mid8>]/``.

The resolver returns the directory containing those files.  It does
**not** assert their presence — the caller decides whether absence is
an error (and surfaces ``STATUS_READ_PATH_NOT_FOUND`` accordingly).

Spec source: FR-030, SC-02.
"""

from __future__ import annotations

from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.core.paths import WorkspaceRootNotFound, resolve_canonical_root
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import enum
from pathlib import Path
from typing import TYPE_CHECKING

from mission_runtime import ActionContextError, MissionArtifactKind

if TYPE_CHECKING:
    from mission_runtime import MissionResolver, MissionTopology, OwnedCheckout


STATUS_READ_PATH_NOT_FOUND_CODE = "STATUS_READ_PATH_NOT_FOUND"
MISSION_AMBIGUOUS_SELECTOR_CODE = "MISSION_AMBIGUOUS_SELECTOR"


class MissionSelectorAmbiguous(Exception):
    """A mission handle (mid8 / numeric prefix / human slug) matched more than
    one mission.

    Carries a stable ``error_code`` (``MISSION_AMBIGUOUS_SELECTOR``) so callers
    route on it without string parsing. This is the C-CTX-4 / C-009
    no-silent-fallback path: an ambiguous selector is an explicit, structured
    error — never a silent pick of a wrong-but-plausible mission directory.
    """

    error_code: str = MISSION_AMBIGUOUS_SELECTOR_CODE

    def __init__(self, *, handle: str, candidates: list[str]) -> None:
        self.handle = handle
        self.candidates = candidates
        super().__init__(
            f"Mission handle {handle!r} matches multiple missions: "
            f"{', '.join(candidates)}. Re-run with a more specific handle "
            f"(full slug or full mission_id)."
        )


class StatusReadPathNotFound(Exception):
    """Neither the coordination worktree nor the primary checkout carries
    the requested mission directory.

    Carries a stable ``error_code`` (``STATUS_READ_PATH_NOT_FOUND``) so
    callers can route on it without string parsing.
    """

    error_code: str = STATUS_READ_PATH_NOT_FOUND_CODE

    def __init__(
        self,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coord_candidate: Path,
        primary_candidate: Path,
    ) -> None:
        self.repo_root = repo_root
        self.mission_slug = mission_slug
        self.mid8 = mid8
        self.coord_candidate = coord_candidate
        self.primary_candidate = primary_candidate
        super().__init__(
            f"Status read path not found for {mission_slug!r} "
            f"(mid8={mid8!r}): checked {coord_candidate} and "
            f"{primary_candidate}"
        )


def _declares_coordination_branch(path: Path) -> bool:
    """True when the primary ``meta.json`` declares a non-empty ``coordination_branch``.

    The narrowed legacy band-aid: FR-006 retires its **topology decision** role for
    any mission whose WP02 stored ``topology`` is present — the husk is then
    structurally not consulted. It survives ONLY on the un-backfilled legacy path
    (``topology is None``), where the read path still falls back to the historical
    declared-coord + materialized-husk fail-closed derivation exactly once
    (FR-003 shell contract).

    Reads via the canonical :func:`mission_metadata.load_meta` seam (FR-006 /
    NFR-004) with ``on_malformed="none"`` so a missing OR malformed/unreadable meta
    both degrade to ``None`` → ``False`` (the historical silent-degrade contract this
    band-aid always had — it must NEVER raise, since it is only the legacy-arm
    declared-coord signal, not the corrupt-meta typed path).
    """
    from specify_cli.mission_metadata import load_meta

    meta = load_meta(path, on_malformed="none")
    branch = meta.get("coordination_branch") if isinstance(meta, dict) else None
    return isinstance(branch, str) and bool(branch.strip())


def stored_topology_from_meta(meta: Mapping[str, object]) -> MissionTopology | None:
    """Extract the WP02 **stored** :class:`MissionTopology` from a primary-meta dict.

    PURE — operates on the already-read ``primary_meta`` mapping the read-path
    boundary (:func:`resolve_handle_to_read_path`) holds; it opens **no** file and
    runs no git (FR-006 / C-004). Returns ``None`` when the ``topology`` key is
    absent or carries an unrecognised value (un-backfilled legacy mission), so the
    caller falls back to the probe-based derivation exactly once (FR-003 shell
    contract). The stored value is authoritative when present.
    """
    from mission_runtime import MissionTopology

    return MissionTopology.from_stored(meta.get("topology"))


def classify_from_meta(
    meta: Mapping[str, object], feature_dir: Path
) -> MissionTopology | None:
    """Acquire a **concrete** :class:`MissionTopology` from an in-hand primary meta.

    The read-path BOUNDARY **absorbing** API (FR-004 / T015): it converts the
    optional :func:`stored_topology_from_meta` read into a concrete topology for any
    **readable** primary meta, so the downstream resolver chain is threaded a
    non-optional value and the ``topology is None`` husk-arms become structurally
    dead for that case (WP17 removes them).

    Precedence (the SAME single authority every leg uses — no parallel 2×2 grid):

    1. the WP02 **stored** ``topology`` is authoritative when present (read via the
       pure :func:`stored_topology_from_meta` seam);
    2. otherwise — the **absent-field** case (un-backfilled legacy / flattened
       mission with a *readable* meta) — the shape is classified ONCE via WP01's
       :func:`mission_runtime.classify_topology` SSOT from the ``coordination_branch``
       value already in the meta + the lanes signal on disk. The flattened mission
       (no ``coordination_branch``) therefore classifies to ``SINGLE_BRANCH`` /
       ``LANES`` → PRIMARY, NOT the stale-coord husk (the #2062 / NFR-002 close).

    **BOUNDARY DISCIPLINE (C-004)**: this absorbs ONLY the absent-``topology``-FIELD
    case. An **empty** ``meta`` (no readable primary ``meta.json`` at all — a genuine
    legacy mission, or a coord-only topology whose meta is not on this surface)
    returns ``None``: there is no ``coordination_branch`` signal to classify against,
    so the caller keeps the historical one-time probe-based husk derivation (FR-003
    shell contract). Absent-field-in-readable-meta ⇒ classify; absent/unreadable meta
    ⇒ ``None`` (legacy probe). The two stay DISTINCT paths.

    PURE except a single ``lanes.json`` ``Path.exists()``/read on the absent-field
    arm (the lanes signal WP01's classifier needs); the stored-value happy path
    touches no disk. The lanes axis never changes the coord-routing answer, so a
    corrupt ``lanes.json`` degrades to "no lanes" rather than failing the read.
    """
    from specify_cli.migration.backfill_topology import topology_from_meta

    stored = stored_topology_from_meta(meta)
    if stored is not None:
        return stored
    if not meta:
        # No readable primary meta (legacy / coord-only): NOT the absent-FIELD case.
        # Without a coordination_branch signal there is nothing to classify, so defer
        # to the caller's historical probe-based husk derivation (C-004 / FR-003).
        return None
    # Absent ``topology`` field in a READABLE meta (un-backfilled legacy / flattened):
    # classify ONCE from the in-hand meta + the disk lanes signal through
    # ``topology_from_meta`` — the SAME runtime derivation ``read_topology`` uses
    # (never a derived ``single_branch``, #5100 FR-013), kept pure (no write) here
    # at the read boundary.
    #
    # ``topology_from_meta`` is typed -> MissionTopology, but mypy widens it to ``Any``
    # through the late-import chain (``follow_imports=skip`` on ``specify_cli.*``);
    # bind explicitly so the return narrows back (the same pattern as
    # ``_compose_mission_dir``'s cast in this module).
    derived: MissionTopology = topology_from_meta(meta, feature_dir)
    return derived


def _compose_mission_dir(mission_slug: str, mid8: str) -> str:
    """Return ``<slug>-<mid8>`` but avoid double-suffixing.

    Delegates the ``<slug>-<mid8>`` grammar to the seam's VERBATIM coordination
    primitive (``lanes.branch_naming.coord_mission_dir_name``) so exactly ONE
    algorithm exists (FR-010). This is a READ path: ``mission_slug`` arrives
    VERBATIM from ``meta.json`` (including any legacy ``NNN-`` prefix), and the
    on-disk mission dir was created without stripping it — so the verbatim
    primitive (no ``NNN-`` strip) reconstructs the EXISTING dir, while the
    canonical, NNN-stripping ``mission_dir_name`` would drift to a path that never
    existed (#1589). The read-path's load-bearing empty-``mid8`` contract is
    preserved locally: a missing mid8 (legacy mission that never minted a
    ``mission_id``) returns the slug VERBATIM — the seam has no empty-mid8 form and
    would emit a spurious trailing ``-``, so the guard stays here.
    """
    from specify_cli.lanes.branch_naming import coord_mission_dir_name

    if not mid8:
        return mission_slug
    # coord_mission_dir_name is typed -> str; mypy loses the annotation
    # through the late import chain — the cast is correct (C-008 fix).
    return str(coord_mission_dir_name(mission_slug, mid8=mid8))


def coord_feature_dir(repo_root: Path, mission_slug: str, mid8: str) -> Path:
    """Compose the coordination-worktree mission dir (paula C1, single grammar).

    The ONE place that builds
    ``CoordinationWorkspace.worktree_path / KITTY_SPECS_DIR / <slug>-<mid8>`` so the
    coord-candidate compose is no longer hand-built across the read path (FR-001 /
    NFR-004). Both read-path probe sites (:func:`_resolve_existing_for_slug`,
    :func:`_resolve_not_found`) route through it; WP04 adopts it for the
    ``surface_resolver.py`` sites that still hand-build the same join.

    Pure-path: no filesystem touch, no git. ``mid8`` must be non-empty — a coord
    topology is only addressable once the disambiguator is known (an empty
    ``mid8`` has no coord worktree to compose); callers gate on ``mid8`` before
    reaching here.
    """
    # Late import breaks the import cycle: ``coordination.__init__`` eagerly
    # imports ``surface_resolver``, which imports ``_compose_mission_dir`` from
    # this module. A module-level import would deadlock whenever this resolver is
    # the first entry point into the coordination package.
    from specify_cli.coordination.workspace import CoordinationWorkspace

    # ``worktree_path`` is typed -> Path, but mypy widens it to ``Any`` through
    # the late-import chain (``follow_imports=skip`` on ``specify_cli.*``); bind
    # explicitly so the join's return narrows back to ``Path`` (the same pattern
    # as ``_compose_mission_dir``'s cast in this module).
    coord_root: Path = CoordinationWorkspace.worktree_path(repo_root, mission_slug, mid8)
    feature_dir: Path = (
        coord_root / KITTY_SPECS_DIR / _compose_mission_dir(mission_slug, mid8)
    )
    return feature_dir


class CoordState(enum.Enum):
    """The coordination-worktree topology state for a mission (paula C2).

    Discriminates the four read-path coord conditions a single probe must
    distinguish, so the read path stops re-deriving them inline (the probe was
    duplicated 3×):

    * ``MATERIALIZED`` — coord worktree root AND its mission dir both exist; the
      coord surface is the authoritative read.
    * ``EMPTY`` — coord worktree root exists but its mission dir is absent
      (#1716 / FR-006). coord-artifact-single-home-01M3V4BE WP04 (FR-017):
      READ — a loud, declared PRIMARY fallback (C-002; the non-owned arm
      keeps resolving the primary checkout, with a ``logging.WARNING`` for a
      ``LANES_WITH_COORD`` or post-fix Mission). WRITE — seeded (a pre-fix
      Mission) or restored from the coordination-branch tip (a post-fix
      regression) via :meth:`~mission_runtime.resolution.PlacementSeam.write_dir`;
      it never silently substitutes the primary checkout. The OWNED read arm
      (:func:`~mission_runtime.resolution._owned_read_dir_for_kind`) is
      STRICTER and unchanged by this WP: it still fails closed with
      ``OWNED_COORDINATION_WORKSPACE_UNAVAILABLE`` rather than falling back.
    * ``UNMATERIALIZED`` — neither the coord root nor a *deleted* branch: the
      declared-but-not-yet-created window (``mission create`` → first coord
      materialization), where the primary checkout stays authoritative.
    * ``DELETED`` — the coord root is absent AND the declared coordination branch
      has been deleted from git (#1889 row R3 / #1848): data-loss, fail closed
      LOUDLY.

    ``NONE`` is reserved for the no-mid8 case (no coord topology to probe).
    """

    NONE = "none"
    MATERIALIZED = "materialized"
    EMPTY = "empty"
    UNMATERIALIZED = "unmaterialized"
    DELETED = "deleted"


def probe_coord_state(
    repo_root: Path,
    mission_slug: str,
    mid8: str,
    *,
    coordination_branch: str | None = None,
) -> CoordState:
    """Classify the coordination-worktree topology state (paula C2 shared probe).

    The single probe body the read path uses instead of re-deriving the coord
    root/mission-dir/branch checks inline. WP04 (coord-empty) and WP05
    (coord-deleted) adopt THIS body rather than adding a 4th copy.

    The git/``DELETED`` arm reuses the existing
    :func:`surface_resolver._coord_branch_exists` (one ``git rev-parse``) VERBATIM
    — it is the only signal that splits a not-yet-materialized coord (branch
    still present) from a DELETED one (alphonso §3.3); it is NOT collapsed away.
    The ``DELETED`` verdict is only reachable when a ``coordination_branch`` is
    supplied (the read path supplies it from the primary ``meta.json``); without
    it the absent-coord case stays ``UNMATERIALIZED`` (no branch to interrogate).

    An existing real worktree with a supplied branch must have that branch
    checked out; otherwise it raises ``CoordinationWorkspaceBranchMismatch``.
    The absent-root, branch-supplied path uses ``git rev-parse``.

    Raises:
        CoordinationWorkspaceBranchMismatch: a materialized coordination worktree
            exists but does not have ``coordination_branch`` checked out (another
            branch, or a detached HEAD).
    """
    if not mid8:
        return CoordState.NONE
    feature_dir = coord_feature_dir(repo_root, mission_slug, mid8)
    coord_root = feature_dir.parent.parent
    if coord_root.exists():
        if coordination_branch is not None and (coord_root / ".git").exists():
            # A real, materialized worktree must still be on its declared ref.
            # Keep the path-only probe available for legacy synthetic directories
            # and callers that have no branch identity to compare.
            from specify_cli.coordination.workspace import require_coord_worktree_branch

            require_coord_worktree_branch(coord_root, coordination_branch)
        return CoordState.MATERIALIZED if feature_dir.exists() else CoordState.EMPTY
    # Coord root absent. A supplied branch lets us split UNMATERIALIZED (branch
    # still in git) from DELETED (branch gone) — the single git rev-parse arm.
    if coordination_branch is not None:
        from specify_cli.coordination.surface_resolver import _coord_branch_exists

        if not _coord_branch_exists(repo_root, coordination_branch):
            return CoordState.DELETED
    return CoordState.UNMATERIALIZED


def compose_meta_json_path(base: Path, mission_slug: str) -> Path:
    """Return ``base / KITTY_SPECS_DIR / <slug-mid8-dir> / meta.json``.

    Centralises mission ``meta.json`` path construction so callers outside
    semantic-constructor files do not need to build the path inline.
    """
    from specify_cli.lanes.branch_naming import mid8_from_slug

    dir_name = _compose_mission_dir(mission_slug, mid8_from_slug(mission_slug))
    meta_path: Path = base / KITTY_SPECS_DIR / dir_name / "meta.json"
    return meta_path


def _resolve_existing_for_slug(
    repo_root: Path,
    mission_slug: str,
    mid8: str,
    *,
    topology: MissionTopology | None = None,
) -> Path | None:
    """Return the on-disk mission directory for a *literal* slug, or ``None``.

    The surface decision is driven by the **stored** :class:`MissionTopology`
    (FR-006 / C-004 — the structural #2062 read-leg close), NOT by an on-disk
    ``stat`` of a ``-coord`` worktree. A mission whose stored topology is
    ``SINGLE_BRANCH`` / ``LANES`` resolves PRIMARY **regardless** of a stale
    ``-coord`` husk on disk — the husk is structurally not consulted, so a prior
    flatten that left a husk cannot re-open #2062. Only a coord-routing stored
    topology (``COORD`` / ``LANES_WITH_COORD``) consults the materialized coord
    worktree as the authoritative read.

    The ``topology`` arrives as a PARAMETER (read ONCE from ``primary_meta`` at the
    :func:`resolve_handle_to_read_path` boundary); this helper stays **PURE-PATH**
    — it opens no ``meta.json`` / ``load_meta`` / disk read for topology (only
    ``Path.exists()`` stats). When ``topology`` is ``None`` — now reached ONLY for a
    corrupt/unreadable primary meta (C-004), since every boundary absorbs the absent
    ``topology`` FIELD into a concrete shape (WP06/WP17) — the helper falls back ONCE
    to the historical probe-based coord-existence derivation (FR-003 shell contract).

    Returns ``None`` when neither candidate exists OR when the legacy fail-closed
    condition holds (no stored topology, coord worktree materialised + the
    coord dir absent) — in that case the caller's main path re-raises
    :class:`StatusReadPathNotFound` rather than handing back a stale primary view
    (#1718). Pure-path: no git, no subprocess.
    """
    mission_dir_name = _compose_mission_dir(mission_slug, mid8)
    primary_candidate: Path = repo_root / KITTY_SPECS_DIR / mission_dir_name

    # FR-006 (structural #2062 read-leg): a stored coord-less topology resolves
    # PRIMARY before any on-disk husk probe can fire — the husk is not the
    # deciding signal. When the primary dir is absent the caller falls through to
    # the not-found / canonicalization path with the same stored-topology gate.
    # FR-005: the coord-routing decision flows through the ONE canonical predicate
    # (``routes_through_coordination``); ``topology`` is already non-``None`` here
    # (a concrete value the boundary absorbed), so no second local predicate exists.
    from mission_runtime import routes_through_coordination

    if topology is not None and not routes_through_coordination(topology):
        return primary_candidate if primary_candidate.exists() else None

    # Coord-routing stored topology, OR an un-backfilled legacy mission (topology
    # is None → the one-time probe-based fallback): the materialized coord
    # worktree is the authoritative read.
    coord_worktree_materialized = False
    has_coord_candidate = bool(mid8)
    if mid8:
        # Shared probe (paula C2): MATERIALIZED → the coord mission dir IS the
        # read; EMPTY → coord root exists but the dir does not (defer to the
        # caller's fail-closed path).
        coord_state = probe_coord_state(repo_root, mission_slug, mid8)
        coord_worktree_materialized = coord_state in (
            CoordState.MATERIALIZED,
            CoordState.EMPTY,
        )
        if coord_state is CoordState.MATERIALIZED:
            return coord_feature_dir(repo_root, mission_slug, mid8)
    if primary_candidate.exists():
        if (
            topology is None
            and has_coord_candidate
            and coord_worktree_materialized
            and _declares_coordination_branch(primary_candidate)
        ):
            # Corrupt-meta fail-closed (C-004): ``topology is None`` is now reached
            # ONLY for a corrupt/unreadable primary meta (WP06/WP17 absorb the absent
            # FIELD into a concrete shape at every boundary). Without a classifiable
            # topology we cannot decide PRIMARY-vs-coord, so we defer to the caller's
            # StatusReadPathNotFound path on the historical probe-derived signal. With
            # a concrete stored topology the husk is never the deciding signal, so
            # this arm is bypassed entirely.
            return None
        return primary_candidate
    return None


def _canonicalize_bare_modern_handle(
    repo_root: Path, handle: str, *, resolver: MissionResolver | None = None
) -> str:
    """Rewrite a bare human slug to its composed ``<slug>-<mid8>`` dir name.

    The shared FR-004 bare-human-slug fold: when the operator typed a bare human
    slug whose on-disk primary dir actually carries the canonical
    ``<slug>-<mid8>`` name (e.g. a mission addressed before any coord worktree
    materialized), the literal-slug compose misses the real directory and the
    stored topology / declared-coord signals are lost — the bare-slug read leg
    would then leak a stale ``-coord`` husk. Both the existence-gated resolver
    (:func:`_resolve_mission_read_path`, feeding the surface leg via
    :func:`candidate_feature_dir_for_mission`) and the guarded seam
    (:func:`resolve_handle_to_read_path`) canonicalize through THIS one fold so
    every read leg converges on the composed name (the SAME bare-modern primitive
    the aggregate's ``_find_meta_path`` consumes — NFR-004).

    Returns the composed dir name when (a) the literal primary dir lacks
    ``meta.json``, (b) the identity resolver resolves the handle to NOTHING (so
    bare-modern is a genuine last resort — it never overrides a resolvable handle),
    AND (c) :func:`resolve_bare_modern_mission_dir_name` finds exactly one composed
    primary dir whose name carries a valid mid8 tail; otherwise the ``handle`` is
    returned unchanged.

    **No-silent-fallback (C-CTX-4 / C-009):** an *ambiguous* handle (one the
    identity resolver matches to >1 mission) propagates
    :class:`MissionSelectorAmbiguous` from :func:`_canonicalize_handle` — it is
    NEVER silently collapsed onto one composed candidate. The identity-resolver
    probe runs FIRST precisely so a numeric-prefix / bare-mid8 handle that the
    bare-modern glob would coincidentally match to a single composed dir cannot
    mask a genuine ambiguity (regression guarded by
    ``test_handle_equivalence_matrix``). Pure-path except the identity resolver's
    own lookup (no extra git here).

    ``resolver`` (mission-resolver-port-01KX1C05 WP03, FR-002): optional
    :class:`~mission_runtime.MissionResolver` threaded down to
    :func:`_canonicalize_handle`'s identity probe. ``None`` (the default)
    preserves the historical behaviour exactly — a fresh ``FsMissionResolver``
    is constructed at the free ``resolve_mission`` call site.

    Raises:
        MissionSelectorAmbiguous: When the handle matches more than one mission
            (propagated from :func:`_canonicalize_handle` — no silent pick).
    """
    literal_primary = _compose_primary_feature_dir(repo_root, handle)
    if (literal_primary / "meta.json").exists():
        return handle
    # The identity resolver runs FIRST: it RAISES MissionSelectorAmbiguous for an
    # ambiguous handle (no silent pick) and returns a tuple for a resolvable one —
    # in both cases bare-modern must not override. Only a genuinely-unresolvable
    # handle (``None``) is a candidate for the bare-human-slug fold.
    if _canonicalize_handle(repo_root, handle, resolver=resolver) is not None:
        return handle
    bare_dir_name = resolve_bare_modern_mission_dir_name(repo_root, handle)
    return bare_dir_name if bare_dir_name is not None else handle


def _canonicalize_handle(
    repo_root: Path, handle: str, *, resolver: MissionResolver | None = None
) -> tuple[str, str, Path] | None:
    """Resolve a mission *handle* to its canonical ``(slug, mid8, feature_dir)``.

    A *handle* is whatever the operator typed into ``--mission``: a full
    ``mission_id`` (ULID), an 8-char ``mid8`` prefix, a numeric prefix
    (``083``), a human slug (``foo-bar``), or the canonical ``<slug>-<mid8>``
    directory name. This is the single place where the mid8/ULID/numeric →
    canonical-slug disambiguation happens for the read path, so every read-path
    caller resolves a ``--mission <mid8>`` identically to ``--mission
    <full-slug>`` (F-001 / F-003 / F-004).

    The already-resolved ``feature_dir`` is carried alongside the canonical
    pair (parse, don't re-derive): for backfilled missions whose directory name
    lacks the ``-<mid8>`` suffix, recomposing ``<slug>-<mid8>`` double-suffixes
    and misses the real directory the resolver already located.

    Returns ``None`` when the handle resolves to no identity-bearing mission
    (e.g. a brand-new scaffold whose ``meta.json`` has no ``mission_id`` yet, or
    a legacy mission) so the caller falls back to literal-slug path composition
    without changing pre-existing behaviour (C-004 strangler: additive only).

    ``resolver`` (mission-resolver-port-01KX1C05 WP03, FR-002/FR-003): the
    optional :class:`~mission_runtime.MissionResolver` forwarded to the single
    walk (:func:`~specify_cli.context.mission_resolver.resolve_mission`) — this
    is the ONE call site the whole canonicalizer chain funnels through, so
    threading ``resolver`` here makes every caller of this function (and its
    own callers) injectable without a second resolution path. ``None`` (the
    default) is byte-identical to the pre-WP03 behaviour: ``resolve_mission``
    constructs its own ``FsMissionResolver(repo_root)``.

    Raises:
        MissionSelectorAmbiguous: When the handle matches more than one mission
            (C-CTX-4 / C-009 no-silent-fallback).
    """
    # Late import: ``context.mission_resolver`` pulls in heavier modules and we
    # must not pay that cost on the pure-path happy path (canonical slug already
    # points at an existing directory — handled by the caller before this runs).
    from specify_cli.context.mission_resolver import (
        AmbiguousHandleError,
        MissionNotFoundError,
        resolve_mission,
    )

    try:
        resolved = resolve_mission(handle, repo_root, resolver=resolver)
    except AmbiguousHandleError as exc:
        raise MissionSelectorAmbiguous(
            handle=handle,
            candidates=[c.mission_slug for c in exc.candidates],
        ) from exc
    except MissionNotFoundError:
        return None
    return resolved.mission_slug, resolved.mid8, resolved.feature_dir


def _resolve_mission_read_path(
    repo_root: Path,
    mission_slug: str,
    mid8: str,
    *,
    require_exists: bool = False,
    coordination_branch: str | None = None,
    topology: MissionTopology | None = None,
    resolver: MissionResolver | None = None,
) -> Path:
    """Return the directory containing this mission's status read surface.

    Priority:

    1. Coordination worktree (new topology) — chosen when its directory
       exists on disk.  This is the canonical reader path for any
       mission whose ``meta.json`` carries ``coordination_branch``.
    2. Primary checkout view — chosen when no coord worktree exists.
       This serves legacy missions and the transitional window between
       ``mission create`` and the first coord-worktree materialisation.

    The function is **pure-path on the happy path**: it does not touch
    git, does not spawn subprocesses, and does not invoke any heavy
    lookup that would meaningfully extend the cost of a status read.
    It performs at most one filesystem stat per candidate.

    Args:
        repo_root: Absolute repository root (primary checkout).
        mission_slug: Mission slug, either bare human form or
            ``<human>-<mid8>`` (post-WP03).  The resolver normalises.
        mid8: 8-character mission disambiguator; may be empty for
            legacy missions that never minted a ``mission_id``.
        require_exists: When ``True``, raise
            :class:`StatusReadPathNotFound` if neither candidate exists
            on disk.  Defaults to ``False`` so the caller can decide
            how to render the diagnostic.
        topology: The WP02 **stored** :class:`MissionTopology`, read ONCE from
            ``primary_meta`` at the :func:`resolve_handle_to_read_path` boundary
            and threaded down (FR-006). A coord-less stored topology resolves
            PRIMARY regardless of a stale ``-coord`` husk; ``None`` falls back to
            the legacy probe-based derivation once.
        resolver: Optional :class:`~mission_runtime.MissionResolver` forwarded to
            the canonicalizer chain's identity probe (WP03, FR-002). ``None``
            preserves historical behaviour (a fresh ``FsMissionResolver``).

    Returns:
        Absolute path to the mission directory containing
        ``status.events.jsonl`` / ``status.json``.

    Raises:
        ValueError: When ``mission_slug`` is not a safe path segment
            (traversal guard — FR-001 / NFR-002).
        StatusReadPathNotFound: When ``require_exists`` is ``True`` and
            neither the coord worktree nor the primary checkout carries
            the mission directory.
        MissionSelectorAmbiguous: When ``mission_slug`` is a handle (mid8 /
            numeric prefix / human slug) that matches more than one mission
            (C-CTX-4 / C-009 — structured error, never a silent wrong path).
    """
    # Guard FIRST — before any path composition (NFR-002 / FR-001).
    # Function-local import: ``core.paths`` → ``_read_path_resolver`` is safe
    # (no cycle), but the existing ``get_main_repo_root`` import at ~:413 also
    # uses a local import as a deliberate cycle-break pattern; matching that
    # style keeps the two primitives consistent.
    from specify_cli.core.paths import assert_safe_path_segment
    from specify_cli.lanes.branch_naming import mid8_from_slug

    assert_safe_path_segment(mission_slug)

    # Bare human slug → composed ``<slug>-<mid8>`` dir name (#2050 read mirror,
    # FR-004): a bare slug whose on-disk primary dir carries the canonical
    # ``<slug>-<mid8>`` name is rewritten ONCE through the shared bare-modern fold
    # so the surface leg (via ``candidate_feature_dir_for_mission``) and the guarded
    # seam converge on the composed name. When the slug is rewritten, re-derive the
    # mid8 from the composed name so the empty bare-slug mid8 does not persist.
    canonical_bare = _canonicalize_bare_modern_handle(
        repo_root, mission_slug, resolver=resolver
    )
    if canonical_bare != mission_slug:
        mission_slug = canonical_bare
        if not mid8:
            mid8 = mid8_from_slug(mission_slug)

    # First attempt: treat ``mission_slug`` as a literal directory name. This is
    # the pure-path happy path — when the canonical ``<slug>-<mid8>`` directory
    # exists we never touch the (heavier) handle resolver.
    literal = _resolve_existing_for_slug(
        repo_root, mission_slug, mid8, topology=topology
    )
    if literal is not None:
        return literal

    # Nothing on disk for the literal slug. The slug may actually be a *handle*
    # the operator typed (a bare mid8 like ``01KTPKST``, a full ULID, a numeric
    # prefix, or a human slug). Resolve it canonically so ``--mission <mid8>``
    # locates the same directory as ``--mission <full-slug>`` (F-001/F-003/F-004).
    # Ambiguity raises MissionSelectorAmbiguous (no silent fallback, C-CTX-4).
    canonical = _canonicalize_handle(repo_root, mission_slug, resolver=resolver)
    if canonical is not None:
        canonical_slug, canonical_mid8, canonical_dir = canonical
        if (canonical_slug, canonical_mid8) != (mission_slug, mid8):
            resolved = _resolve_existing_for_slug(
                repo_root, canonical_slug, canonical_mid8, topology=topology
            )
            if resolved is not None:
                return resolved
        if (
            _compose_mission_dir(canonical_slug, canonical_mid8) != canonical_dir.name
            and canonical_dir.exists()
        ):
            # Backfilled mission: the directory name lacks the ``-<mid8>``
            # suffix, so the recomposed ``<slug>-<mid8>`` candidate above
            # double-suffixes and misses. The handle resolver already located
            # the real directory — trust it (parse, don't re-derive). When the
            # composed name MATCHES the directory name, ``canonical_dir`` is
            # the same primary candidate ``_resolve_existing_for_slug`` just
            # evaluated, so returning it here would bypass the fail-closed
            # coord check — fall through to the diagnostic path instead.
            return canonical_dir
        mission_slug, mid8 = canonical_slug, canonical_mid8

    # Neither the literal slug nor a canonical handle resolved to an existing
    # directory. Fall through to the diagnostic / not-found path below using the
    # best-known (possibly canonicalised) slug + mid8. ``coordination_branch`` (when
    # the caller read it from the primary ``meta.json``) lets the fail-closed tail
    # split UNMATERIALIZED from DELETED (WP05 / T022).
    return _resolve_not_found(
        repo_root,
        mission_slug,
        mid8,
        require_exists=require_exists,
        coordination_branch=coordination_branch,
        topology=topology,
    )


def _resolve_not_found(
    repo_root: Path,
    mission_slug: str,
    mid8: str,
    *,
    require_exists: bool,
    coordination_branch: str | None = None,
    topology: MissionTopology | None = None,
) -> Path:
    """Handle the not-found / fail-closed / diagnostic tail of resolution.

    ``_resolve_existing_for_slug`` has already returned any *safely-existing*
    directory; reaching here means either (a) nothing exists for the (possibly
    canonicalised) slug, or (b) the coord worktree root is materialised but its
    mission dir is absent (the EMPTY state) / the declared coord branch has been
    DELETED from git. The read-path coord discriminator (WP05 / T022) folds those
    last two conditions onto WP01's shared :func:`probe_coord_state` so the read
    path converges with the canonical surface for the whole fail-closed family:

    * ``DELETED`` (coord root absent AND the declared ``coordination_branch`` is
      gone from git) — data loss; hard-fail :class:`CoordinationBranchDeleted`
      (``COORDINATION_BRANCH_DELETED``), the same loud verdict the surface raises
      (#1848 / FR-005). The branch signal is required, so ``DELETED`` is only
      reachable when ``coordination_branch`` is supplied by
      :func:`resolve_handle_to_read_path` (which read it from the primary
      ``meta.json``).
    * ``EMPTY`` (coord root materialised, mission dir absent — #1716) — adopt
      WP04's Option B: the PRIMARY checkout is authoritative, so return the
      primary candidate instead of failing closed. This inverts the historical
      #1718 stale-surface guard for the materialised-but-empty case and drains
      the read-path leg of the ``coord-empty`` equivalence cells. The surface
      already returns PRIMARY here (with a loud warning); the read path now
      agrees.
    * ``UNMATERIALIZED`` / ``NONE`` — the declared-but-not-yet-created window
      (#1718): the primary checkout stays authoritative, so a genuine absence
      under ``require_exists`` still raises :class:`StatusReadPathNotFound`.

    FR-006 (structural #2062): when the **stored** ``topology`` is coord-less
    (``SINGLE_BRANCH`` / ``LANES``) the husk-derived arms below (the DELETED
    hard-fail, the EMPTY probe, the legacy fail-closed band-aid) are structurally
    not consulted — the primary checkout is authoritative, so a stale ``-coord``
    husk cannot re-open #2062. A genuine absence under ``require_exists`` still
    raises.
    """
    mission_dir_name = _compose_mission_dir(mission_slug, mid8)
    primary_candidate: Path = repo_root / KITTY_SPECS_DIR / mission_dir_name

    # FR-006 (structural #2062 read-leg): a stored coord-less topology never
    # consults the on-disk coord husk — the primary checkout is authoritative.
    # FR-005: routed through the ONE canonical ``routes_through_coordination``
    # predicate (the absorbed boundary topology is already concrete here).
    from mission_runtime import routes_through_coordination

    if topology is not None and not routes_through_coordination(topology):
        if require_exists and not primary_candidate.exists():
            raise StatusReadPathNotFound(
                repo_root=repo_root,
                mission_slug=mission_slug,
                mid8=mid8 or "",
                coord_candidate=primary_candidate,
                primary_candidate=primary_candidate,
            )
        return primary_candidate

    coord_candidate: Path = primary_candidate
    coord_state = CoordState.NONE
    if mid8:
        # Shared compose + probe (paula C1/C2 + WP05 fold): build the coord
        # candidate via the single grammar and classify the topology state. The
        # branch (when supplied) splits UNMATERIALIZED from DELETED via the single
        # ``git rev-parse`` arm inside the probe — no 4th copy of the check.
        coord_candidate = coord_feature_dir(repo_root, mission_slug, mid8)
        coord_state = probe_coord_state(
            repo_root,
            mission_slug,
            mid8,
            coordination_branch=coordination_branch,
        )

    # #1848 / FR-005 (DELETED): a declared coord branch deleted from git carries
    # unmerged status — data loss, never a silent primary fallback. Hard-fail with
    # the SAME loud, distinct error the canonical surface raises so all legs
    # converge on ``CoordinationBranchDeleted`` / ``COORDINATION_BRANCH_DELETED``.
    # Only reachable when a ``coordination_branch`` was supplied (the git arm splits
    # UNMATERIALIZED from DELETED), which only ``resolve_handle_to_read_path`` does —
    # the lenient ``candidate_feature_dir_for_mission`` path supplies no branch, so
    # its behaviour is unchanged.
    if coord_state is CoordState.DELETED and coordination_branch is not None:
        # Late import breaks the cycle: ``coordination.surface_resolver`` imports
        # ``_compose_mission_dir`` / ``probe_coord_state`` from THIS module, so a
        # module-level import would deadlock when this resolver is the first entry
        # into the coordination package.
        from specify_cli.coordination.surface_resolver import (
            CoordinationBranchDeleted,
        )

        # #4403: the payload is built by the ONE ``for_mission`` factory — the
        # coord candidate it composes is the same ``coord_feature_dir`` value
        # composed above (``DELETED`` is only reachable with a non-empty
        # ``mid8``, i.e. exactly the arm that composed it).
        raise CoordinationBranchDeleted.for_mission(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8 or "",
            coordination_branch=coordination_branch,
            primary_candidate=primary_candidate,
        )

    # WP05 Option B (EMPTY) under the EXISTENCE-gated read: a materialised coord
    # root with no mission dir → PRIMARY is authoritative (the loud warning lives at
    # the surface). This inverts the #1718 stale-surface guard for the
    # materialised-but-empty case ONLY for ``require_exists=True`` — the contract the
    # equivalence gate and ``resolve_handle_to_read_path`` exercise. The lenient,
    # non-gated path keeps the historical fail-closed raise below so existing
    # ``candidate_feature_dir_for_mission`` callers (e.g. the ``mission run``
    # boundary's raw-passthrough on ``StatusReadPathNotFound``) are unchanged.
    if (
        require_exists
        and coord_state is CoordState.EMPTY
        and primary_candidate.exists()
    ):
        return primary_candidate

    # Fail-closed: primary exists but declares a coord branch whose materialised
    # worktree lacks the mission dir — reading primary would expose stale status.
    # (Preserves the historical non-gated behaviour for ``require_exists=False``.)
    # FR-006 / C-004: ``topology is None`` is now reached ONLY for a corrupt/
    # unreadable primary meta (every boundary absorbs the absent FIELD into a
    # concrete shape — WP06/WP17), so only THAT corrupt-meta arm still consults the
    # ``_declares_coordination_branch`` husk read; a concrete stored topology has
    # ALREADY decided the shape, so the husk is not the deciding signal.
    fail_closed = (
        topology is None
        and primary_candidate.exists()
        and bool(mid8)
        and coord_state is CoordState.EMPTY
        and _declares_coordination_branch(primary_candidate)
    )
    if fail_closed or require_exists:
        raise StatusReadPathNotFound(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mid8=mid8 or "",
            coord_candidate=coord_candidate,
            primary_candidate=primary_candidate,
        )

    # Default: return the primary candidate so the caller can render its
    # own diagnostic (e.g. "Mission directory not found: <path>").
    return primary_candidate


def read_primary_meta(
    repo_root: Path, handle: str, *, resolver: MissionResolver | None = None
) -> tuple[dict[str, object], bool]:
    """Return ``(primary_meta, declares_coordination)`` from the primary mission meta.

    Shared read-side primitive (FR-001): ``meta.json`` lives on the **primary
    checkout** (the coordination worktree's sparse policy excludes it), so the
    canonical identity is read there before the topology-aware read path is
    resolved. The primary dir is constructed via the sanctioned
    :func:`primary_feature_dir_for_mission` path primitive (it owns
    ``KITTY_SPECS_DIR`` assembly — ``test_no_raw_mission_spec_paths``).

    The returned ``primary_meta`` is the raw meta dict (empty when no primary meta
    exists — legacy mission, or a coord-only topology whose meta is not on this
    surface). It is fed verbatim to the shared :func:`resolve_declared_mid8`
    cascade, which treats an absent ``mid8`` / ``mission_id`` as "identity
    unproven" and DECLINES (returns ``""``) rather than seeding an empty identity
    (FR-011 / M3). The caller's ``declares_coordination`` topology gate then
    decides fail-closed vs. primary-read.

    Lifted from the orchestrator prototype ``orchestrator_api/_common.py``
    so the seam and the orchestrator share ONE primitive (NFR-004) rather
    than two parallel cascades.

    ``resolver`` (#6788): optional :class:`~mission_runtime.MissionResolver`
    threaded into the raw-miss canonicalization below, so a caller that holds
    a request-scoped resolver does not pay a fresh ``kitty-specs/`` walk here.
    ``None`` preserves the historical behaviour exactly.
    """
    from specify_cli.core.paths import load_meta_fail_closed

    primary_dir = _compose_primary_feature_dir(repo_root, handle)
    # FR-061 (WP14): a settled default Mission's PRIMARY meta lives in the checkout that
    # holds its topic branch, not in the repository root checkout.
    primary_dir = default_mission_topic_dir(repo_root, primary_dir) or primary_dir
    if not (primary_dir / "meta.json").is_file():
        # #7980: an explicit ``lanes_with_coord`` Mission with no root copy reads its meta in
        # the checkout holding its planning branch (the coordination write location reads its
        # ``coordination_branch`` here). Non-raising when no checkout holds it.
        from specify_cli.missions.planning_branch_holder import held_dir

        primary_dir = held_dir(repo_root, primary_dir) or primary_dir
    # FR-007 / #3162: routed through the ONE fail-closed reader — a missing
    # primary meta still reads as the empty mapping (the legacy/coord-only
    # arm below); a corrupt or non-object one raises the typed
    # MissionMetaReadError instead of a raw ValueError.
    meta = load_meta_fail_closed(primary_dir) or {}
    if not meta:
        # Non-composed handle: the raw handle does NOT name the on-disk
        # ``<slug>-<mid8>`` directory, so the topology-blind compose above
        # misses the primary meta. Canonicalize the handle to locate the real
        # primary dir and re-read. Without this, a coord-topology mission
        # addressed by a non-composed ``--mission`` handle yields empty meta →
        # ``coordination_branch``/``topology`` is never learned → the caller's
        # coord gates (the M5 fail-closed gate, the DELETED hard-fail, and the
        # coord-artifact-single-home-01M3V4BE WP09 cycle-2 undeclared-branch
        # topology gate) are silently skipped and the leg leaks a STALE
        # PRIMARY read of a mission whose coord branch is gone, or never
        # learns it is coord-routed at all (#1848 data-loss DIVERGENCE from
        # the surface leg, which canonicalizes first).
        #
        # Review cycle 2 (same-family B1-residual fix, coord-artifact-single-
        # home-01M3V4BE WP09): this previously called ONLY
        # ``_canonicalize_handle`` (the identity-form cascade: bare ``mid8`` /
        # full ULID / numeric prefix) — missing the BARE HUMAN SLUG fold
        # ``_canonicalize_primary_read_handle`` already composes for the
        # surface leg (``resolve_planning_read_dir``). A Mission addressed by
        # its plain bare human slug (no identity form) therefore read EMPTY
        # meta here while the surface leg correctly resolved the SAME
        # Mission's real primary dir — a split-brain between the two
        # canonicalizers. Routing through the ONE shared canonicalizer
        # (``_canonicalize_primary_read_handle``, which itself tries the
        # bare-modern fold FIRST, falling through to the identity-form
        # cascade) closes the split: both legs now agree for every handle
        # shape. ``MissionSelectorAmbiguous`` still propagates unchanged (no
        # silent pick) -- the SAME contract the old ``_canonicalize_handle``
        # call already had. Paid only on the raw-miss path, so the
        # composed-handle happy path keeps its pure-path cost.
        canonical_name = _canonicalize_primary_read_handle(repo_root, handle, resolver=resolver)
        if canonical_name != handle:
            meta = load_meta_fail_closed(_compose_primary_feature_dir(repo_root, canonical_name)) or {}
    branch = meta.get("coordination_branch")
    declares_coordination = isinstance(branch, str) and bool(branch.strip())
    return meta, declares_coordination


def literal_primary_dir_has_meta(repo_root: Path, mission_slug: str) -> bool:
    """Return whether the LITERAL (uncanonicalized) primary dir for *handle* carries its own ``meta.json``.

    coord-artifact-single-home-01M3V4BE WP09 (review cycle 3, C3-B1). A
    narrow, PUBLIC sibling of :func:`read_primary_meta` for callers that need
    the genuinely-literal answer -- no bare-human-slug fold, no identity-form
    cascade -- to distinguish "``mission_slug`` IS ALREADY the on-disk
    canonical dir name" from "it needs composing" (the two-shape ambiguity
    :func:`~specify_cli.coordination.transaction._canonical_coord_mission_slug`
    resolves). Composes through the SAME sanctioned leaf
    (:func:`_compose_primary_feature_dir`) ``read_primary_meta`` itself uses
    for its own literal-first probe, so there is still only ONE join grammar
    (FR-004) -- but as a function OF ITS OWN in this sanctioned module, a
    cross-module caller imports THIS name rather than reaching past it to
    call the module-private leaf directly (which
    ``tests/architectural/test_no_read_side_bypass.py`` forbids outside the
    read-sanctioned module set, FR-005/IC-06).

    Pure: a single ``Path.exists()`` check, no coordination probing, no
    topology awareness.
    """
    return (_compose_primary_feature_dir(repo_root, mission_slug) / "meta.json").exists()


def _read_literal_primary_meta(repo_root: Path, mission_slug: str) -> Mapping[str, object]:
    """Read ``kitty-specs/<mission_slug>/meta.json`` of the LITERAL directory; ``{}`` when it proves nothing.

    One metadata read, no handle canonicalisation, no coordination probing. An absent file, a
    malformed or non-object file, and a file the OS refuses to read all mean "no recorded
    identity here" (``{}``); nothing is raised (the silent adapter ``load_meta_or_empty``).
    """
    from specify_cli.mission_metadata import load_meta_or_empty

    # ``load_meta_or_empty`` widens to ``Any`` through the late import (``follow_imports=skip``); bind it.
    meta: Mapping[str, object] = load_meta_or_empty(_compose_primary_feature_dir(repo_root, mission_slug))
    return meta


def literal_primary_meta(repo_root: Path, dir_name: str) -> Mapping[str, object]:
    """The ``meta.json`` of the LITERAL primary directory ``kitty-specs/<dir_name>/``; ``{}`` when it proves nothing.

    The public, read-only sibling of :func:`_read_literal_primary_meta` for the Mission write
    lock key (mission-writer-followups WP01, plan A4): the key is read from the canonical
    primary copy and never from a lane worktree's copy. One metadata read, no handle
    canonicalisation, no coordination probing and no Git. An absent, malformed or unreadable
    file, and a *dir_name* that is not one safe path segment, yield ``{}``.
    """
    if not _is_safe_segment(dir_name):
        return {}
    return _read_literal_primary_meta(repo_root, dir_name)


def _declared_mid8(meta: Mapping[str, object], mission_slug: str) -> str:
    """The mid8 a ``meta.json`` DECLARES, or ``""``: ``mid8`` first, then ``mission_id``.

    The ONE declared-only core of the mid8 cascade: ``surface_resolver.resolve_declared_mid8``
    calls it for its first two tiers and adds the heuristic ``mid8_from_slug`` guess from the
    slug's tail as its final tier, and :func:`mission_dir_aliases` calls it and never adds that
    tier, because a directory name proposes an identity and recorded identity disposes (#5751).
    """
    from specify_cli.lanes.branch_naming import resolve_mid8

    raw_mid8 = meta.get("mid8")
    if raw_mid8:
        return str(raw_mid8)
    raw_mission_id = meta.get("mission_id")
    declared_mission_id = str(raw_mission_id) if raw_mission_id else None
    resolved: str = resolve_mid8(mission_slug, mission_id=declared_mission_id)
    return resolved


def _is_safe_segment(name: str) -> bool:
    """True when ``name`` passes the path-segment guard every primary-directory join uses."""
    from specify_cli.core.paths import assert_safe_path_segment

    try:
        assert_safe_path_segment(name)
    except ValueError:  # UnsafePathSegmentError is a ValueError
        return False
    return True


def mission_dir_aliases(repo_root: Path, mission_slug: str) -> frozenset[str]:
    """The exact directory names under ``kitty-specs/`` that belong to one Mission (#5651).

    A coordination Mission whose primary directory is the bare slug keeps its coordination
    directory under the composed ``<slug>-<mid8>`` name. This is the ONE authority that pairs
    the two: the set holds ``mission_slug`` as passed plus, when the Mission's recorded identity
    proves a ``mid8``, the composed name built through the seam's verbatim composer.

    **Exact, never inferred.** The extra name exists only when the literal primary directory
    ``kitty-specs/<mission_slug>/`` carries a ``meta.json`` that declares ``mid8`` or
    ``mission_id``. There is no prefix or suffix matching and no guess from the shape of the
    slug. A slug that already ends in ``-<mid8>`` yields a one-element set (the composer does not
    double-suffix), so a canonical Mission's bare stem is never an alias. A handle that is not
    itself a directory name has no literal directory and yields the one-element set; the handle
    is not canonicalised here.

    **Byte for byte what the composer writes.** No writer normalises or shape-checks the recorded
    identity (the seed names the coordination directory from ``resolve_declared_mid8``'s first two
    tiers verbatim, no strip, no case folding), so neither does this. The only gate is the
    path-segment guard the primary-directory join applies: an unsafe ``mission_slug``, or a recorded
    identity whose composed name is not one safe segment (a separator, traversal, padding, a
    newline), yields the one-element set, so a consumer that later joins these names cannot be
    steered out of ``kitty-specs/``. The recorded identity disposes: a directory whose record disagrees with
    its own tail still gains the recorded composition, because excluding it would take a guess
    from the slug's tail.

    **Cost and failure.** One ``meta.json`` read of the literal primary directory per call. It
    never raises: an unsafe slug, absent, malformed or unreadable metadata yields the
    one-element set.

    The result holds names, never joined paths: composing a path from a name stays with the
    read-path leaves in this module.
    """
    names = frozenset({mission_slug})
    if not _is_safe_segment(mission_slug):
        return names
    mid8 = _declared_mid8(_read_literal_primary_meta(repo_root, mission_slug), mission_slug)
    if not mid8:
        return names
    composed = _compose_mission_dir(mission_slug, mid8)
    return names | {composed} if _is_safe_segment(composed) else names


def _is_git_directory(git_dir: Path) -> bool:
    """git's own shape test (``is_git_directory``): ``HEAD`` plus ``objects`` and ``refs``.

    ``objects`` and ``refs`` are looked up in the directory a ``commondir`` file names
    (a linked worktree's admin directory), else in *git_dir* itself.
    """
    if not (git_dir / "HEAD").is_file():
        return False
    common = git_dir
    commondir = git_dir / "commondir"
    if commondir.is_file():
        try:
            common = git_dir / commondir.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return False
    return (common / "objects").is_dir() and (common / "refs").is_dir()


def _is_git_entry(dot_git: Path) -> bool:
    """True for a ``.git`` directory, or a ``.git`` file's ``gitdir:`` target, that git accepts.

    A ``.git`` directory without ``HEAD``, ``objects`` or ``refs`` is not a repository to git
    either (``git`` answers "not a git repository"), so it has no registry to read (#7282).
    """
    if dot_git.is_dir():
        return _is_git_directory(dot_git)
    if not dot_git.is_file():
        return False
    try:
        text = dot_git.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return False
    if not text.startswith("gitdir:"):
        return False
    target = Path(text.removeprefix("gitdir:").strip())
    return _is_git_directory(target if target.is_absolute() else dot_git.parent / target)


def _inside_git_repository(path: Path) -> bool:
    """True when *path* or one of its ancestors carries a git entry (shape only, no git)."""
    return any(_is_git_entry(candidate / ".git") for candidate in (path, *path.parents))


_NORMALIZED_STATUS_READ_ROOTS: ContextVar[frozenset[Path]] = ContextVar("_NORMALIZED_STATUS_READ_ROOTS", default=frozenset())
"""Roots already normalized in the current call (WP05 memo; see :func:`normalized_status_read_root`)."""


@contextmanager
def normalized_status_read_root(repo_root: Path) -> Iterator[Path]:
    """Normalize *repo_root* once and let nested status reads in this call reuse it.

    The status read door and the surface resolver normalize and then call primitives that
    normalize again (``candidate_feature_dir_for_mission``). Inside this scope
    :func:`canonical_status_read_root` returns an already-normalized root unchanged without a
    second ``git worktree list`` (WP04 review nit, Mission lane-worktree-model-hardening WP05).
    The memo is scoped to the ``with`` block, so a later call re-reads the registry.
    """
    root = canonical_status_read_root(repo_root)
    token = _NORMALIZED_STATUS_READ_ROOTS.set(_NORMALIZED_STATUS_READ_ROOTS.get() | {root.resolve(strict=False)})
    try:
        yield root
    finally:
        _NORMALIZED_STATUS_READ_ROOTS.reset(token)


def canonical_status_read_root(repo_root: Path) -> Path:
    """Return the repository root a status read must be anchored at (#6466, FR-002).

    The ONE root normalization every root-taking status entry point applies
    first (ADR 2026-11-06-2 "Root normalization"; carried forward from PR #6884).

    A lane worktree carries a fork-time *copy* of ``kitty-specs/<mission>/``
    (``status.events.jsonl``, and the derived ``status.json`` once the fork
    post-dates the first snapshot). That copy is never a status surface: the
    authority is the resolved surface. Answering a read from the copy is the
    split-brain #6466 reports: the work package reads as its fork-time lane
    (``planned``) while the Mission has moved on (``in_progress``).

    So a root that the worktree registry *disposes* as a lane worktree is
    re-anchored to the repository's main worktree root before any surface is
    composed. The classification is the single existing authority
    (:func:`classify_worktree_topology`, C-SEAM-1); path shape never decides.

    Fail closed (Rules and Invariants rule 1, research R-1): when the worktree
    registry cannot be read, :class:`WorktreeRegistryUnavailable` propagates
    for EVERY caller, repository root callers included, because without the
    registry a lane root cannot be told from the repository root. This
    deliberately tightens #6884, which kept the caller's root. The cost is one
    ``git worktree list`` per normalization, repository-rooted reads included.

    Returned unchanged: the repository root checkout, the coordination worktree
    (the authority on a coordination Mission), an independent clone, a husk
    (under ``.worktrees`` but unregistered), a linked checkout outside
    ``.worktrees``, and a directory in no git repository at all (it has no
    registry to read and cannot be a lane worktree). A lane root is never
    returned.

    Raises:
        WorktreeRegistryUnavailable: the root lives in a git repository whose
            worktree registry git cannot read.
    """
    from specify_cli.coordination.surface_resolver import (
        WorktreeTopology,
        classify_worktree_topology,
        read_worktree_registry,
    )
    from specify_cli.core.paths import get_main_repo_root

    # Judged on the resolved path: a caller may hand in a relative root
    # (``Path(".")`` from inside the lane worktree).
    resolved_root = repo_root.resolve(strict=False)
    if resolved_root in _NORMALIZED_STATUS_READ_ROOTS.get():
        return repo_root
    if not _inside_git_repository(resolved_root):
        return repo_root
    registry = read_worktree_registry(resolved_root)
    if classify_worktree_topology(resolved_root, registry=registry) is not WorktreeTopology.LANE_WORKTREE:
        return repo_root
    return get_main_repo_root(resolved_root)


def resolve_handle_to_read_path(
    repo_root: Path,
    handle: str,
    *,
    require_exists: bool = False,
    resolver: MissionResolver | None = None,
) -> Path:
    """Resolve a mission *handle* to its topology-aware read-surface directory.

    THE single guarded read-side seam (IC-01; FR-001, FR-004, FR-005-invariant),
    lifted from the working orchestrator prototype
    (``orchestrator_api/_common.py:_resolve_mission_dir`` + ``_read_primary_meta``).
    Every read-side migration consumes this so exactly ONE definition exists
    (NFR-004).

    Body (the prototype pattern, in order):

    0. ``canonical_status_read_root(repo_root)`` — a lane worktree is never a
       status-surface root (#6466): its fork-time copy of the mission directory
       would answer every step below from stale state, so the root is normalized
       to the repository's main worktree root FIRST.
    1. ``assert_safe_path_segment(handle)`` — the traversal guard fires FIRST,
       before any ``KITTY_SPECS_DIR`` join (FR-004 / NFR-002).
    2. Read the primary ``meta.json`` (:func:`read_primary_meta`) to learn the
       declared identity and whether the topology declares a coordination branch.
    3. ``resolve_declared_mid8(meta, handle)`` — the ONE sanctioned mid8 cascade
       (NFR-005): ``meta.mid8`` → ``resolve_mid8(meta.mission_id)`` →
       ``mid8_from_slug(handle)``. Returns ``""`` on exhaustion (no raise).
    4. Fail-closed coord-declared gate (M5): a coord topology whose primary
       declares ``coordination_branch`` while identity CANNOT be proven (empty
       ``mid8``) cannot be addressed against the coord worktree; reading primary
       would expose stale status, so raise the typed read-path error rather than
       silently fall back.
    5. Return :func:`_resolve_mission_read_path` — the **existence-gated** topology
       resolver.

    ROUTING INVARIANT (FR-005, #1718 trap — binding): step 5 routes through
    :func:`_resolve_mission_read_path`, which selects the coord surface ONLY when
    the coord worktree directory EXISTS on disk. It MUST NOT route through
    ``resolve_status_surface_with_anchor`` (or any composing surface): that
    composes and returns the coord path for an *unmaterialised* coord, so a
    declared-but-not-yet-created coord (the ``mission create`` → first
    coord-materialisation window) would regress to a non-existent coord path
    instead of the correct PRIMARY read. Deriving a non-empty ``mid8`` is
    ORTHOGONAL to the create-window→primary contract — a declared-but-unmaterialised
    coord with a perfectly good ``mid8`` still resolves PRIMARY because no worktree
    dir is on disk.

    ``require_exists`` is forwarded UNCHANGED to :func:`_resolve_mission_read_path`.
    Under ``require_exists=True`` the read-path leg adopts WP01's
    :func:`probe_coord_state` discriminator for the whole coord fail-closed family
    (WP05 / T022): ``DELETED`` hard-fails :class:`CoordinationBranchDeleted`
    (converging with the surface), ``EMPTY`` returns PRIMARY (WP04 Option B), and
    ``UNMATERIALIZED`` keeps the #1718 create-window primary read.

    Args:
        repo_root: Repository root. Normalized by
            :func:`canonical_status_read_root` when it is a lane worktree; the
            primary checkout, a coordination worktree and an independent clone
            are used as handed in. An unreadable worktree registry raises
            :class:`WorktreeRegistryUnavailable` (fail closed).
        handle: Mission handle — bare slug, ``<slug>-<mid8>``, full ``mission_id``,
            bare ``mid8``, or numeric prefix.
        require_exists: Forwarded to :func:`_resolve_mission_read_path`; when
            ``True``, a genuine absence raises :class:`StatusReadPathNotFound`.
        resolver: Optional :class:`~mission_runtime.MissionResolver` threaded
            through the bare-modern fold and the existence-gated resolver's own
            identity probe (WP03, FR-002) — this is THE guarded read-side seam,
            so every shell caller (``_resolve_mission_slug`` et al.) that injects
            a resolver here reaches the single walk with no bypass. ``None``
            preserves historical behaviour.

    Returns:
        Absolute path to the mission directory containing the status read surface.

    Raises:
        ValueError: When ``handle`` is not a safe path segment (traversal guard).
        StatusReadPathNotFound: Coord-declared topology with an unprovable
            identity (fail-closed gate), or — when ``require_exists`` is ``True`` —
            a genuine absence.
        CoordinationBranchDeleted: When ``require_exists`` is ``True`` and the
            declared ``coordination_branch`` has been DELETED from git while the
            coord worktree is absent (#1848 data-loss — never a silent stale
            primary read; converges with the canonical surface).
        MissionSelectorAmbiguous: When ``handle`` matches more than one mission
            (propagated unchanged — no silent first-match, C-CTX-4 / C-009).
    """
    from specify_cli.coordination.surface_resolver import resolve_declared_mid8
    from specify_cli.core.paths import assert_safe_path_segment

    # 1. Guard FIRST — before any KITTY_SPECS_DIR join / primary-meta probe.
    assert_safe_path_segment(handle)

    # 1a. A lane worktree is never a status-surface root (#6466): its
    #     ``kitty-specs/<mission>/`` copy is fork-time, so anchoring here would
    #     answer every downstream read — primary-meta probe, mid8 cascade,
    #     topology classification and the composed surface — from that stale
    #     copy. Normalise to the repository's main worktree root once, before
    #     anything is composed. The coordination worktree and an independent
    #     clone are returned untouched; an unreadable registry fails closed.
    repo_root = canonical_status_read_root(repo_root)

    # 1b. Bare human slug → composed ``<slug>-<mid8>`` dir name (#2050 read mirror,
    #     FR-004 bare-human-slug quirk): when the operator typed a bare human slug
    #     whose on-disk primary dir carries the canonical ``<slug>-<mid8>`` name,
    #     the downstream literal-slug compose AND the primary-meta probe would miss
    #     the real dir (so the stored topology would be lost and the husk leak back).
    #     Canonicalize the handle ONCE here (the SAME bare-modern primitive the
    #     aggregate's ``_find_meta_path`` uses — NFR-004) so every downstream leg
    #     (primary-meta probe, mid8 cascade, topology read, existence-gated
    #     resolver) operates on the composed name.
    handle = _canonicalize_bare_modern_handle(repo_root, handle, resolver=resolver)

    # 2-3. Primary-meta probe → the ONE sanctioned mid8 cascade (returns "" on
    #      exhaustion; the raise decision is the topology gate below).
    primary_meta, declares_coordination = read_primary_meta(repo_root, handle)
    mid8 = resolve_declared_mid8(primary_meta, handle)

    # FR-004 (T015 — the read-path BOUNDARY absorption): acquire a **concrete**,
    # non-optional :class:`MissionTopology` from the SAME ``primary_meta`` dict
    # already in hand (no second meta.json read). The stored ``topology`` is
    # authoritative when present; the absent-field case (un-backfilled legacy /
    # flattened mission) is ABSORBED — classified ONCE via WP01's single authority
    # from ``coordination_branch`` + the lanes signal — so the downstream resolver
    # chain is threaded a concrete value and the ``topology is None`` husk-arms are
    # structurally dead (WP17 removes them). A flattened mission (no
    # ``coordination_branch``) classifies to SINGLE_BRANCH/LANES → PRIMARY, NOT the
    # stale-coord husk (the #2062 / NFR-002 close, extended to un-backfilled
    # missions). C-004 boundary discipline: only the absent FIELD is absorbed here;
    # the corrupt/unreadable-meta arm stays the callers' separate typed path.
    stored_topology = classify_from_meta(
        primary_meta, _compose_primary_feature_dir(repo_root, handle)
    )
    # A concrete coord-routing topology consults the coord husk; an absorbed
    # coord-less topology resolves PRIMARY (the #2062 close). ``None`` is the
    # absent/unreadable-meta legacy arm — preserve the historical husk-consulting
    # probe fallback (C-004 / FR-003). FR-005: the coord-routing decision flows
    # through the ONE canonical ``routes_through_coordination`` predicate (None-
    # guarded here, since the legacy ``None`` arm is the corrupt-meta fallback, not
    # a stored coord-routing classification).
    from mission_runtime import routes_through_coordination

    consults_coord_husk = stored_topology is None or routes_through_coordination(
        stored_topology
    )

    # 4. M5 fail-closed: a coord-declared topology with an unprovable identity
    #    must not silently read a stale primary view. FR-006: only a stored
    #    coord-routing topology (or un-backfilled legacy) consults the declared-
    #    coord signal; a stored coord-less topology resolves PRIMARY, so a residual
    #    ``coordination_branch`` husk does not fail it closed (the husk is
    #    structurally not consulted — #2062 cannot re-open).
    if not mid8 and declares_coordination and consults_coord_husk:
        primary_candidate = _compose_primary_feature_dir(repo_root, handle)
        raise StatusReadPathNotFound(
            repo_root=repo_root,
            mission_slug=handle,
            mid8="",
            coord_candidate=primary_candidate,
            primary_candidate=primary_candidate,
        )

    raw_coord_branch = primary_meta.get("coordination_branch")
    coordination_branch = (
        str(raw_coord_branch).strip()
        if isinstance(raw_coord_branch, str) and raw_coord_branch.strip()
        else None
    )

    # 4b. DELETED hard-fail (WP05 / T022, FR-005): the coord worktree is absent AND
    #     the declared coordination branch has been DELETED from git. Probe the
    #     shared discriminator BEFORE the existence-gated resolver — for a
    #     coord-deleted topology the PRIMARY mission dir still exists on disk, so
    #     :func:`_resolve_mission_read_path` would otherwise hand back that stale
    #     primary view before the fail-closed tail runs. Hard-fail with the SAME
    #     loud, distinct error the canonical surface raises so every leg converges
    #     on ``CoordinationBranchDeleted`` / ``COORDINATION_BRANCH_DELETED`` — never
    #     a silent stale-primary read of a mission whose coord branch (carrying
    #     unmerged status) is gone (#1848 data-loss carve-out). Gated on
    #     ``require_exists`` so the lenient ``candidate_feature_dir_for_mission``
    #     diagnostic path keeps its primary-candidate return.
    if (
        require_exists
        and mid8
        and coordination_branch is not None
        and consults_coord_husk
    ):
        from specify_cli.coordination.surface_resolver import (
            CoordinationBranchDeleted,
        )

        if (
            probe_coord_state(
                repo_root, handle, mid8, coordination_branch=coordination_branch
            )
            is CoordState.DELETED
        ):
            # #4403: the payload is built by the ONE ``for_mission`` factory
            # (it composes the coord candidate; the primary candidate stays
            # this site's composed primary dir).
            raise CoordinationBranchDeleted.for_mission(
                repo_root=repo_root,
                mission_slug=handle,
                mid8=mid8,
                coordination_branch=coordination_branch,
                primary_candidate=_compose_primary_feature_dir(repo_root, handle),
            )

    # 5. Existence-gated topology resolver — NEVER resolve_status_surface_with_anchor
    #    (#1718: that composes the coord path for an unmaterialised coord). The
    #    require_exists flag is forwarded unchanged (WP04 depends on it). The
    #    declared ``coordination_branch`` is threaded down so the EMPTY fail-closed
    #    tail can adopt Option B (PRIMARY) and the DELETED tail can hard-fail when a
    #    direct ``_resolve_mission_read_path`` caller supplies the branch (WP05 /
    #    T022 — converges with the surface).
    return _resolve_mission_read_path(
        repo_root,
        handle,
        mid8,
        require_exists=require_exists,
        coordination_branch=coordination_branch,
        topology=stored_topology,
        resolver=resolver,
    )


def resolve_surface_dir_or_typed_error(
    repo_root: Path,
    mission_slug: str,
    *,
    on_missing_meta: Path,
) -> Path:
    """Resolve the authoritative status-surface DIRECTORY, or raise the typed error.

    The single **resolve-dir-or-typed-error delegator** (FR-009/T4): wraps the
    canonical :func:`resolve_status_surface` so the two historically-duplicated
    wrappers — ``status.aggregate.MissionStatus._resolve_read_dir`` (WP04) and
    ``mission_runtime.resolution._resolve_status_surface_dir`` (WP05) — collapse
    onto ONE resolution body. Both wrappers re-point here in their owning WPs.

    Reconciled fallback / exception policy (the two old wrappers DIFFERED; this
    is the chosen union, documented per the WP03 DoD):

    * **Surface fail-closed** — ``resolve_status_surface`` raises
      :class:`StatusReadPathNotFound` (coord worktree materialised but its
      mission dir is absent, #1718/#1589): this is propagated UNCHANGED. Each
      caller translates it to its own boundary type (aggregate →
      ``CoordAuthorityUnavailable``; mission_runtime → ``ActionContextError``)
      — the delegator does NOT pick one translation, because the typed-error
      convergence is WP06's job (the equivalence matrix's ``coord-empty`` /
      ``coord-deleted`` cells stay RED until then). Propagating the raw
      ``StatusReadPathNotFound`` keeps the ``error_code`` intact for either
      translation.
    * **Meta absent / malformed** — ``resolve_status_surface`` raises
      :class:`FileNotFoundError` (no ``meta.json`` yet: the create→first-write
      window) or :class:`ValueError` (malformed slug/meta). The UNION of the two
      old wrappers caught both; this delegator catches both and returns the
      caller-supplied ``on_missing_meta`` directory. The two old wrappers
      differed only in HOW they spelled that primary fallback (aggregate passed
      a pre-computed ``primary_candidate``; mission_runtime recomputed
      ``candidate_feature_dir_for_mission``) — the ``on_missing_meta`` parameter
      lets each caller keep its own spelling while sharing this body.
    * **Success** — returns ``surface.parent`` (the directory containing
      ``status.events.jsonl``), the value both old wrappers returned.

    The unmaterialised-coord gate that ``aggregate._resolve_read_dir`` applies
    (``is_under_worktrees_segment(dir) and not dir.exists()`` →
    ``primary_candidate``) is intentionally NOT folded in here: it is a second,
    aggregate-specific authority decision layered ON TOP of resolution, so it
    stays at the aggregate call site (WP04) where ``on_missing_meta`` already
    carries the primary candidate.

    Args:
        repo_root: Absolute repository root (primary checkout).
        mission_slug: Mission slug or handle (resolved by the surface authority).
        on_missing_meta: Directory to return when no identity-bearing
            ``meta.json`` exists yet (the primary checkout is authoritative in
            the create→first-write window).

    Returns:
        Absolute path to the mission directory containing the status surface.

    Raises:
        StatusReadPathNotFound: When the surface authority fails closed (coord
            worktree materialised without its mission dir). Propagated unchanged
            so each caller applies its own typed-error translation.
        MissionSelectorAmbiguous: When ``mission_slug`` is an ambiguous handle
            (propagated unchanged — no silent first-match, C-CTX-4 / C-009).
    """
    from specify_cli.coordination.surface_resolver import resolve_status_surface

    repo_root = canonical_status_read_root(repo_root)
    try:
        surface: Path = resolve_status_surface(repo_root, mission_slug)
    except (FileNotFoundError, ValueError):
        return on_missing_meta
    return surface.parent


def candidate_feature_dir_for_mission(
    repo_root: Path, mission_slug: str, *, resolver: MissionResolver | None = None
) -> Path:
    """Return the topology-aware mission-dir candidate without requiring it exist.

    This is the **single read primitive** (C-005 / FR-002): it delegates to
    :func:`_resolve_mission_read_path`, deriving ``mid8`` once from the slug. The
    historical ``missions.feature_dir_resolver`` shim that re-exported this
    function was retired in WP07 (FR-007); every caller now imports it from this
    canonical module directly.

    Because it routes through :func:`_resolve_mission_read_path`, a bare ``mid8``
    handle (e.g. ``01KTPKST``) resolves to the same directory as the full slug
    (F-001/F-003/F-004) for every one of the 30+ callers, not just the read-side
    CLI commands.

    FR-006 (structural #2062 — the surface/aggregate read-leg close): this
    primitive feeds the canonical surface resolver
    (:func:`coordination.surface_resolver.resolve_status_surface_with_anchor`)
    AND the aggregate's ``MissionStatus._find_meta_path``. Both legs are the ones
    ``agent status`` / kanban / dep-gate / review-claim actually use. So this
    primitive reads the WP02 **stored** ``topology`` from the primary ``meta.json``
    ONCE (via the SAME :func:`read_primary_meta` / :func:`stored_topology_from_meta`
    seam the guarded :func:`resolve_handle_to_read_path` leg uses — NOT a fresh
    ``coordination_branch is None`` re-inference) and threads it into the
    existence-gated resolver. A mission whose stored topology is coord-less
    (``SINGLE_BRANCH`` / ``LANES``) therefore resolves PRIMARY **regardless** of a
    stale, registered, meta-bearing ``-coord`` husk on disk — the husk is
    structurally not consulted, so a prior flatten that left a husk cannot re-open
    #2062 on these legs. A coord-routing stored topology (or an un-backfilled
    legacy mission, ``topology is None``) keeps its historical husk-consulting
    behaviour (C-006), so a genuine coord mission still reads the coord worktree.

    In the ordinary missing-directory case it does not raise — it returns the
    best-known primary candidate so the caller can render its own diagnostic.
    The one exception is the corrupt-meta fail-closed window (``topology is
    None`` and ``primary_candidate.exists()`` and ``mid8`` set and
    ``coord_state is EMPTY`` and ``_declares_coordination_branch(...)`` all
    true): that arm still raises ``StatusReadPathNotFound``, deliberately, even
    though ``require_exists=False`` here. See :func:`_resolve_not_found`, whose
    ``if fail_closed or require_exists`` guard triggers on ``fail_closed``
    independently of ``require_exists``. It DOES propagate
    :class:`MissionSelectorAmbiguous` (C-CTX-4 / C-009 — an ambiguous selector is
    a structured error, never a silent wrong-but-plausible directory).

    ``resolver`` (WP03, FR-002): optional :class:`~mission_runtime.MissionResolver`
    threaded through the bare-modern fold and the existence-gated resolver's own
    identity probe, so this 30+-caller read primitive reaches the single walk
    the same way the guarded seam does. ``None`` preserves historical behaviour.
    """
    from specify_cli.lanes.branch_naming import mid8_from_slug

    # FR-002: a lane root is never a status-surface root (#6466).
    repo_root = canonical_status_read_root(repo_root)

    # FR-006: read the WP02 stored topology ONCE from primary meta so a coord-less
    # mission resolves PRIMARY before any on-disk husk probe can land on the
    # registered ``-coord`` husk (the surface/aggregate read-leg #2062 close). This
    # mirrors how :func:`resolve_handle_to_read_path` already reads it. T015 absorbs
    # the absent ``topology`` FIELD into a concrete value at this boundary too, so a
    # flattened mission resolves PRIMARY even un-backfilled (FR-004). The read stays
    # resilient: a malformed/unreadable meta → ``None`` → the legacy probe fallback
    # (the C-004 corrupt-meta path), preserving the historical contract that this
    # primitive never raised on a bad ``meta.json`` (the diagnostic belongs to each
    # caller, not to dir resolution).
    stored_topology = _stored_topology_best_effort(
        repo_root, mission_slug, resolver=resolver
    )

    return _resolve_mission_read_path(
        repo_root,
        mission_slug,
        mid8_from_slug(mission_slug),
        topology=stored_topology,
        resolver=resolver,
    )


def _stored_topology_best_effort(
    repo_root: Path, mission_slug: str, *, resolver: MissionResolver | None = None
) -> MissionTopology | None:
    """Read the WP02 **stored** topology from primary meta, degrading on error.

    The resilient topology read for :func:`candidate_feature_dir_for_mission` (the
    surface/aggregate read primitive): it canonicalizes the handle through the SAME
    bare-modern fold first (so the bare-human-slug whose on-disk primary dir carries
    the composed ``<slug>-<mid8>`` name lands on the real dir for EVERY handle form,
    rather than a bare-slug miss that would lose the stored topology and leak the
    husk), then reads the stored ``topology`` via the canonical
    :func:`read_primary_meta` / :func:`stored_topology_from_meta` seam.

    T015 (FR-004): the **absent** ``topology`` field is ABSORBED into a concrete
    topology here via :func:`classify_from_meta` (the read-path boundary discipline)
    — a flattened mission classifies SINGLE_BRANCH/LANES → PRIMARY even un-backfilled,
    so the surface/aggregate leg no longer leaks the husk on the legacy arm.

    A malformed / unreadable ``meta.json`` (where the meta cannot be READ at all) is
    mapped to ``None`` (the C-004 corrupt-meta path — the historical probe-based husk
    derivation runs once), NOT a raise: this primitive must preserve its historical
    contract of never raising on a bad meta, leaving the malformed-meta diagnostic to
    each caller. Since the #3162 routing, ``read_primary_meta`` emits the typed
    :class:`~specify_cli.core.paths.MissionMetaReadError` (a ``RuntimeError``, NOT a
    ``ValueError``) for a corrupt/non-object meta — caught here alongside the
    canonicalizer's own path-guard ``ValueError`` and ``OSError`` for an unreadable
    file. The absent FIELD (classify) and the corrupt META (degrade to ``None``) stay
    DISTINCT paths (C-004). :class:`MissionSelectorAmbiguous` is NOT caught — an
    ambiguous handle must propagate as the structured no-silent-fallback error
    (C-CTX-4 / C-009).
    """
    from specify_cli.core.paths import MissionMetaReadError

    try:
        canonical_handle = _canonicalize_bare_modern_handle(
            repo_root, mission_slug, resolver=resolver
        )
        primary_meta, _ = read_primary_meta(repo_root, canonical_handle, resolver=resolver)
    except (ValueError, OSError, MissionMetaReadError):
        return None
    primary_dir = _compose_primary_feature_dir(repo_root, canonical_handle)
    return classify_from_meta(primary_meta, primary_dir)


def _compose_primary_feature_dir(repo_root: Path, mission_slug: str) -> Path:
    """Module-private leaf: the pure ``KITTY_SPECS_DIR``-rooted primary-dir join.

    read-side-seam-primary-primitive-closure-01KYKMMT WP03 (T015): the terminal
    assembler extracted out of the (now-deleted, WP08 T035) public wrapper
    ``primary_feature_dir_for_mission`` so :func:`resolve_planning_read_dir`'s
    PRIMARY leg and the resolver-internal callers (this module +
    :mod:`mission_runtime.resolution`) can reach the assembly WITHOUT going
    through the wrapper's seam delegation. That distinction is load-bearing,
    not stylistic: the (former) wrapper delegated to the placement seam
    (T019), whose PRIMARY leg calls back into :func:`resolve_planning_read_dir`
    — and *that* is exactly what calls this assembler, so a caller routed
    through the wrapper would have recursed forever (Ledger M16). Every caller
    re-pointed at this leaf breaks that cycle before it can exist.

    Pure: no coordination probing, no topology awareness, no seam import — an
    L3 leaf. Permanent (C-004): never delete it, even now the public wrapper
    is gone — this stays the sanctioned owner of the ``KITTY_SPECS_DIR`` join
    enforced by ``tests/architectural/test_single_mission_surface_resolver.py``.

    Private by convention, not unreachable (SC-001): kept out of ``__all__``
    (module-private), but WP08 (T035) re-pointed the cross-module callers at
    this leaf once the public wrapper they used to import was deleted — so it
    stays importable for exactly those named-sanctioned callers. The
    authoritative, machine-checked census of who may import this leaf lives in
    ``tests/architectural/test_no_read_side_bypass.py`` — its
    ``_FOUNDATION_SANCTION_SEED`` (per-site foundation sanctions:
    ``core/paths.py`` x2, ``core/git_ops.py``, ``retrospective/writer.py``,
    ``status/aggregate.py``) plus ``_READ_SANCTIONED_MODULES`` (whole-module
    sanctions: ``coordination/surface_resolver.py``,
    ``mission_runtime/resolution.py`` — 4 internal call sites) — rather than a
    hand count here, which drifts every time a new site is sanctioned.

    Raises:
        ValueError: When ``mission_slug`` is not a safe path segment
            (traversal guard — FR-001 / NFR-002).
    """
    # Function-local import: ``core.paths`` is a dependency of this module
    # (already imported at module-top for ``get_main_repo_root`` in the
    # ``get_feature_target_branch`` helper in paths.py). Using a local import
    # here matches the existing ``get_main_repo_root`` local-import pattern
    # at this call site, keeping both primitives consistent (T003).
    from specify_cli.core.paths import assert_safe_path_segment, get_main_repo_root

    assert_safe_path_segment(mission_slug)
    primary_dir: Path = get_main_repo_root(repo_root) / KITTY_SPECS_DIR / mission_slug
    return primary_dir


def _canonicalize_primary_read_handle(
    repo_root: Path, handle: str, *, resolver: MissionResolver | None = None
) -> str:
    """Fold a mission *handle* to its canonical on-disk dir NAME for a PRIMARY read.

    The caller-side companion that keeps :func:`primary_feature_dir_for_mission`
    handle-blind (FR-011 / #2136). A PRIMARY-partition read of
    :func:`resolve_planning_read_dir` must land on the durable
    ``kitty-specs/<slug>-<mid8>/`` home for EVERY handle form the operator may type,
    but the topology-blind primitive composes the literal name verbatim — so a bare
    ``mid8`` / full ULID / numeric prefix / bare human slug would diverge onto a
    wrong literal dir.

    This composes the TWO existing read-path canonicalizers (NO parallel resolver —
    C-006), mirroring the live :func:`_resolve_mission_read_path` cascade:

    1. :func:`_canonicalize_bare_modern_handle` rewrites a bare *human slug* whose
       on-disk dir actually carries the composed ``<slug>-<mid8>`` name (the FR-004
       bare-human-slug fold). When it already embeds a ``mid8`` (the present-leg /
       unresolvable-leg short-circuits) the handle is returned unchanged.
    2. :func:`_canonicalize_handle` resolves the *identity* forms (bare ``mid8`` /
       ULID / numeric prefix) to the canonical ``(slug, mid8, feature_dir)`` and
       carries the already-located directory — so its NAME is the canonical dir name
       (parse, don't re-derive: a backfilled dir whose name lacks the ``-<mid8>``
       tail would double-suffix on recompose).

    Returns the canonical dir name when an identity form resolves, otherwise the
    bare-modern-folded handle (unchanged for an already-canonical or genuinely
    unresolvable handle — the back-compat no-op leg, NFR-005).

    ``resolver`` (WP03, FR-002): optional :class:`~mission_runtime.MissionResolver`
    threaded through both canonicalizers below. This is the seam
    ``mission_runtime.resolution``'s ``_resolve_mission_id`` /
    ``_resolve_coordination_branch`` / ``_resolve_topology`` inject through — a
    PRIMARY-anchored meta.json read needs the SAME injected resolver to fold a
    handle to its canonical dir name, or the shell's ``resolver`` would stop at
    this boundary and the port would be a parallel path rather than the trunk.
    ``None`` preserves historical behaviour.

    Raises:
        MissionSelectorAmbiguous: When the handle matches more than one mission —
            propagated unchanged from :func:`_canonicalize_handle`; NEVER a silent
            pick (C-006 / C-009 / WP07 no-silent-fallback).
    """
    bare_folded = _canonicalize_bare_modern_handle(repo_root, handle, resolver=resolver)
    if bare_folded != handle:
        # A bare *human slug* was folded to its composed ``<slug>-<mid8>`` dir name.
        return bare_folded
    # Identity forms (bare mid8 / ULID / numeric prefix): the resolver carries the
    # already-located dir, so its NAME is the canonical dir name (parse, don't
    # re-derive). An ambiguous handle RAISES here (no silent pick).
    resolved = _canonicalize_handle(repo_root, handle, resolver=resolver)
    if resolved is not None:
        _, _, canonical_dir = resolved
        return canonical_dir.name
    # A covered explicit Mission with no root copy (#7980, C2): its directory name when held,
    # the PRIMARY-read refusal (a MissionMetaReadError) when no checkout holds its planning branch.
    from specify_cli.missions.planning_branch_holder import HolderKind, PlanningMetaNotCheckedOutError, root_less_match

    root_less = root_less_match(repo_root, handle)
    if root_less is not None:
        dir_name, verdict = root_less
        if verdict.kind is HolderKind.UNHELD:
            raise PlanningMetaNotCheckedOutError(repo_root / KITTY_SPECS_DIR / dir_name / "meta.json", dir_name, verdict)
        return dir_name
    # Genuinely unresolvable (no matching mission, no meta) — the back-compat no-op
    # leg: literal compose, byte-identical to the pre-FR-011 behaviour (NFR-005).
    return bare_folded


def resolve_planning_read_dir(
    repo_root: Path,
    mission_slug: str,
    *,
    kind: MissionArtifactKind,
    resolver: MissionResolver | None = None,
) -> Path:
    """Resolve a mission dir for a *read* of one artifact ``kind`` (per-kind split).

    The kind-aware read seam (FR-006 / INV-4-5, WP04 — the #2062 stale-coord
    read-side close). After WP01 re-partitioned the planning + identity kinds onto
    the PRIMARY surface for BOTH read and write (INV-5 full symmetry), a planning
    artifact (``spec.md`` / ``tasks.md`` / ``tasks/WP*.md`` / ``data-model.md`` /
    ...) of a coordination-topology mission physically lives on the PRIMARY feature
    dir. The kind-blind lenient resolver
    (:func:`candidate_feature_dir_for_mission`) returns ONE dir by topology — for a
    coord-topology mission it returns the materialized ``-coord`` husk, where a
    stale pre-mission copy would SHADOW the real primary planning truth.

    This seam splits the read by the artifact's partition — the SAME single
    authority the write side uses, queried through the package-root public
    predicate :func:`mission_runtime.is_primary_artifact_kind` (NO parallel
    classification, NO private-submodule import — shared-package-boundary /
    C-006 / NFR-004):

    * a **PRIMARY-partition** kind (``is_primary_artifact_kind`` True) resolves
      PRIMARY regardless of topology, via the topology-blind
      :func:`_compose_primary_feature_dir` leaf (called directly below, never
      the public :func:`primary_feature_dir_for_mission` wrapper — see that
      function's body for why) — mirroring the write-side INV-5 symmetry, so a
      stale ``-coord`` husk can never shadow it (#2062 close);
    * every other (STATUS-partition) kind keeps the topology-aware seam
      (:func:`candidate_feature_dir_for_mission`) and ALL its C-005 KEEP transients
      (#1718 create-window, #1848 coord-deleted) — the append-only event log stays
      on coordination for coord-topology missions (C-001), so a STATUS read still
      resolves the coord worktree.

    The classification is the single partition the write side already owns;
    flipping a kind across the partition is a one-line move in
    ``mission_runtime.artifacts`` (NFR-004), never a code change here.

    Args:
        repo_root: Absolute repository root (primary checkout).
        mission_slug: Mission slug or handle (resolved by the underlying primitive).
        kind: The artifact kind being READ — decides the partition.
        resolver: Optional :class:`~mission_runtime.MissionResolver` threaded to
            both underlying primitives (WP03, FR-002). ``None`` preserves
            historical behaviour.

    Returns:
        Absolute mission directory for that kind's read surface.

    Raises:
        ValueError: When ``mission_slug`` is not a safe path segment (traversal
            guard — propagated from the underlying primitive).
        MissionSelectorAmbiguous: When ``mission_slug`` is an ambiguous handle —
            propagated unchanged from the PRIMARY-leg caller-canonicalization
            (:func:`_canonicalize_primary_read_handle`, FR-011) or, for a
            STATUS-partition kind, from the topology-aware seam. No silent pick.
    """
    # Single partition authority (C-006 / NFR-004): the SAME partition the write
    # side keys on, queried through the package-root public predicate (NOT the
    # private ``_PRIMARY_ARTIFACT_KINDS`` submodule symbol — shared-package-boundary,
    # tests/architectural/test_mission_runtime_surface.py). Late import keeps the
    # read-path module's cold-start cost low and breaks any import cycle through
    # ``mission_runtime``.
    from mission_runtime import is_primary_artifact_kind

    if is_primary_artifact_kind(kind):
        # PRIMARY-partition read → topology-blind primary dir (INV-5 symmetry).
        # Caller-canonicalization (FR-011 / #2136): a bare ``mid8`` / human slug
        # does NOT name the on-disk ``<slug>-<mid8>`` dir, so passing the RAW handle
        # to the topology-blind primitive would literal-compose a DIVERGENT dir.
        # Fold the handle to its canonical dir NAME HERE — mirroring the live
        # caller-canonicalization exemplars ``:1204``/``:1208`` and ``:820`` — and
        # pass the canonical NAME DOWN to the blind compose. The primitive
        # ``primary_feature_dir_for_mission`` STAYS handle-blind by contract: folding
        # canonicalization into ITS body recurses forever (the shared canonicalizers
        # call the primitive). An ambiguous handle propagates ``MissionSelectorAmbiguous``
        # unchanged from :func:`_canonicalize_handle` — no silent pick (C-006 / C-009).
        #
        # WP03 T016 (read-side-seam-primary-primitive-closure-01KYKMMT): calls the
        # module-private leaf DIRECTLY, never the public wrapper
        # ``primary_feature_dir_for_mission``. Once T019 makes that wrapper
        # delegate to ``placement_seam(...).read_dir(...)``, the seam routes a
        # PRIMARY-partition kind back through THIS function — so calling the
        # wrapper here would recurse forever (Ledger M16 — the exact cliff this
        # WP's Half A/Half B split exists to cross safely).
        canonical = _canonicalize_primary_read_handle(
            repo_root, mission_slug, resolver=resolver
        )
        composed = _compose_primary_feature_dir(repo_root, canonical)
        # ADR 2026-11-06-3 Amendment 2026-12-03 (#7980): an explicit ``lanes_with_coord``
        # Mission's PRIMARY partition is in the checkout holding its planning branch, root
        # copy or not; no holder refuses PLANNING_CHECKOUT_MISSING (a MissionMetaReadError).
        from specify_cli.missions.planning_branch_holder import explicit_primary_dir

        explicit = explicit_primary_dir(repo_root, composed)
        if explicit is not None:
            return explicit
        return default_mission_topic_dir(repo_root, composed) or composed
    # STATUS-partition read → topology-aware seam (C-001 / C-005 transients intact).
    return candidate_feature_dir_for_mission(repo_root, mission_slug, resolver=resolver)


def resolve_subtasks_gate_dir(
    feature_dir: Path,
    repo_root: Path | None,
    mission_slug: str,
    *,
    owned: OwnedCheckout | None = None,
) -> Path:
    """Resolve the PRIMARY mission dir the subtask-completeness gate reads ``tasks.md`` from.

    The single canonical seam (closes #2574) for the "resolve PRIMARY
    TASKS_INDEX dir for the subtask gate" adapter, previously triplicated
    across ``status/emit.py::_resolve_primary_subtasks_dir``,
    ``status/aggregate.py::_resolve_review_gate_inputs``'s inline resolver, and
    the weak inline fallback in
    ``coordination/status_transition.py::_prepare_event`` (which used to read
    ``feature_dir`` directly, unrecovered, whenever ``repo_root`` was
    ``None``). On a coord-topology mission ``feature_dir`` at these call sites
    may be the coordination-branch husk rather than the primary planning
    surface where ``tasks.md`` actually lives — every call site now routes
    through this seam, which threads :func:`resolve_planning_read_dir` (the
    TASKS_INDEX-partition resolver) so the gate always reads the PRIMARY
    surface.

    Contract (the superset of the three prior sites — plan D1):

    1. ``repo_root`` when supplied is used directly (the two already-strong
       sites' behavior — NFR-001).
    2. Otherwise :func:`~specify_cli.core.paths.resolve_canonical_root` derives
       it from ``feature_dir``'s git ancestry (the fallback the weak site now
       gains — FR-002).
    3. When neither yields a root (``WorkspaceRootNotFound`` — e.g. a bare
       ``tmp_path`` fixture with no git ancestry), ``feature_dir`` is returned
       unchanged, preserving pre-existing non-repo test behavior.

    ``owned`` (the validated owned checkout, when present) makes the answer
    the owned checkout's own ``TASKS_INDEX`` directory.
    """
    primary_root = repo_root
    if primary_root is None:
        try:
            primary_root = resolve_canonical_root(feature_dir)
        except WorkspaceRootNotFound:
            return feature_dir
    if owned is not None:
        from mission_runtime import placement_seam

        return placement_seam(primary_root, mission_slug, owned=owned).read_dir(
            MissionArtifactKind.TASKS_INDEX
        )
    # resolve_planning_read_dir is defined in this same module, so its
    # declared `-> Path` return type is visible to mypy directly (no
    # follow_imports=skip boundary crossed here) — a cast was redundant
    # (#2675 WP07 T062).
    return resolve_planning_read_dir(
        primary_root, mission_slug, kind=MissionArtifactKind.TASKS_INDEX
    )


def resolve_bare_modern_mission_dir_name(
    repo_root: Path, mission_slug: str
) -> str | None:
    """Resolve a *bare* modern slug to its on-disk ``<slug>-<mid8>`` dir NAME.

    The canonical home for the "bare human slug names a composed primary dir"
    resolution (#2050 read-side mirror). The operator may type a bare human slug
    (``demo-feature``) for a mission whose on-disk primary directory carries the
    canonical ``<slug>-<mid8>`` name (``demo-feature-01ABCDEF``) — e.g. before the
    coord worktree is materialized, when only the composed primary dir exists.
    The identity resolver (:func:`context.mission_resolver.resolve_mission`) keys
    on the directory NAME and so cannot map a bare slug onto a composed dir name;
    this primitive bridges that gap by scanning ``kitty-specs/<slug>-*/meta.json``
    for the single directory whose name carries a valid mid8 tail.

    Returns ``None`` when the handle already embeds a mid8 (not a bare slug),
    when ``kitty-specs/`` is absent, or when zero composed dirs match (a
    genuinely unknown handle — the caller keeps its existing not-found
    behaviour). Pure-path: no git, one ``glob``.

    Raises:
        MissionSelectorAmbiguous: When the bare slug matches MORE THAN ONE
            composed ``<slug>-<mid8>`` directory (#4723 — C-CTX-4 / C-009). Before
            this fix, the multi-match case shared the same ``return None`` as the
            zero-match case, so an operator whose bare slug collided with two or
            more missions was told ``MISSION_NOT_FOUND`` instead of being shown
            the candidates to disambiguate between. ``candidates`` carries the
            composed dir names (e.g. ``payment-01M2TM6J``), which are themselves
            valid, unambiguous handles the operator can re-run with.

    Shared seam (NFR-004): both ``status.aggregate.MissionStatus._find_meta_path``
    and the ``agent status`` CLI helper consume this one definition rather than
    re-implementing the glob.
    """
    from specify_cli.lanes.branch_naming import mid8_from_slug

    # A handle that already embeds a mid8 is NOT a bare slug — decline so the
    # caller's literal/canonical resolution stays authoritative.
    if mid8_from_slug(mission_slug):
        return None

    specs_dir = repo_root / KITTY_SPECS_DIR
    if not specs_dir.is_dir():
        return None

    matches: list[str] = [
        meta_path.parent.name
        for meta_path in sorted(specs_dir.glob(f"{mission_slug}-*/meta.json"))
        if mid8_from_slug(meta_path.parent.name)
    ]
    if len(matches) > 1:
        # #4723: never collapse >1 match onto the same ``None`` the 0-match case
        # returns — that silent collapse is exactly the no-silent-fallback
        # violation the ``MissionSelectorAmbiguous`` contract exists to forbid.
        raise MissionSelectorAmbiguous(handle=mission_slug, candidates=sorted(matches))
    if not matches:
        return None
    # ``Path.name`` is typed ``str``; the annotation above re-narrows the value
    # mypy widens to ``Any`` through the comprehension so this return is a plain
    # ``str`` (matches the ``_compose_mission_dir`` cast pattern in this module).
    return str(matches[0])


def resolve_feature_dir_for_slug(repo_root: Path, mission_slug: str) -> Path:
    """Resolve a mission directory **without** asserting it exists.

    This is the canonical, topology-aware, dir-only resolver for callers that
    already hold a mission slug and only need the read-side directory path —
    never raises on a missing directory (unlike
    :func:`resolve_feature_dir_for_mission`). It delegates to the single
    coord-aware path primitive (:func:`_resolve_mission_read_path`), so
    coordination topology is honoured exactly once.

    Relocated here from the retired ``missions.feature_dir_resolver`` shim
    (WP07/FR-007). The late imports keep importing this module from pulling in
    heavier modules during cold ``spec-kitty next`` startup.

    read-surface-ssot-closeout-01KWZV91/WP09 (FR-001, NFR-001): the last four
    production call sites (``materialize.py``, ``research.py``,
    ``validate_encoding.py``, ``workspace/context.py``) were routed onto
    ``placement_seam(...).read_dir(kind)`` — the kind-aware seam, not this
    kind-blind primitive. This function stays a genuine, still-exercised
    coord-aware primitive (dozens of tests call it directly to prove the
    coord-vs-primary split — see ``tests/retrospective/``,
    ``tests/integration/test_coord_loop_*``,
    ``tests/architectural/_gate_read_callshape.py``), so it is NOT
    deleted — only dropped from ``__all__`` (below) since it no longer has a
    cross-module ``src/`` importer (the symbol-level dead-code gate,
    ``tests/architectural/test_no_dead_symbols.py``, requires one for an
    exported name). Direct qualified imports (``from ... import
    resolve_feature_dir_for_slug``) are unaffected by ``__all__`` membership.

    FR-004 (T015 boundary absorption, WP17): like
    :func:`candidate_feature_dir_for_mission`, this leg reads the WP02 stored
    topology ONCE and threads it down so the absent-``topology``-field case is
    ABSORBED to a concrete shape — a flattened mission resolves PRIMARY even
    un-backfilled, and the resolver's ``topology is None`` arm is reached ONLY for a
    corrupt/unreadable meta (the C-004 legacy probe fallback), never for a readable
    no-topology meta. The read stays resilient (the best-effort reader degrades a
    malformed meta to ``None``), preserving the never-raise contract.
    """
    from specify_cli.lanes.branch_naming import mid8_from_slug

    feature_dir: Path = _resolve_mission_read_path(
        repo_root,
        mission_slug,
        mid8_from_slug(mission_slug),
        topology=_stored_topology_best_effort(repo_root, mission_slug),
    )
    return feature_dir


def resolve_feature_dir_for_mission(
    repo_root: Path,
    mission_slug: str,
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Resolve a mission directory through ``resolve_action_context``.

    Relocated here from the retired ``missions.feature_dir_resolver`` shim
    (WP07/FR-007). The late import of ``mission_runtime`` keeps the
    ``spec-kitty next`` query startup path light.
    """
    from mission_runtime import resolve_action_context

    context = resolve_action_context(
        repo_root=repo_root,
        action="tasks",
        feature=mission_slug,
        cwd=cwd,
        env=env,
    )
    return Path(context.feature_dir)


def resolve_partition_read_dir(feature_dir: Path, kind: MissionArtifactKind) -> Path:
    """Resolve the mission dir that OWNS ``kind`` for the handed ``feature_dir``.

    The single handed-dir partition read authority (#5180): the post-merge
    review-artifact gate, the implement/fix render feedback reads and the
    move-task verdict read all resolve their ``STATUS_STATE`` home here, so the
    guard below cannot drift between private copies again.

    Routed through the one surface→filesystem seam
    (:func:`mission_runtime.resolve_artifact_surface`): a PRIMARY-partition
    ``kind`` resolves the primary mission dir for every topology; a
    COORD-partition ``kind`` resolves the coordination husk when its worktree is
    materialised, PRIMARY on a coord-less topology or an EMPTY coord, and raises
    (``CoordinationBranchDeleted`` / ``CoordinationWorktreeUnmaterialized``)
    when the declared coordination surface is gone or never materialised --
    those fail-loud cells propagate unchanged. ``feature_dir.name`` is the
    mission slug for both the primary ``kitty-specs/<slug>`` and the coord husk
    ``…-coord/kitty-specs/<slug>``, so the answer is the same whichever surface
    the caller holds.

    Two degrades return the handed ``feature_dir`` itself:

    * **No workspace root** (a bare non-git fixture): the mission dir is its
      own sole partition -- the flat self-home answer.
    * **Phantom partition** (#154, #5180): the canonical-root walk found a
      repository that is not this mission's own (an ambient ancestor checkout
      above an ad-hoc mission dir), so the seam recomposed the partition against
      a foreign anchor and handed back a path that does not exist. Reading the
      event log there yields nothing and every reader swallows the absence --
      review feedback and verdicts vanish, gates pass by default. The handed
      dir provably holds the mission (it exists and resolution found its
      partition nowhere real), so it is its own home. When the handed dir does
      not exist either, the resolved path is returned unguessed.

    ``resolve_artifact_surface`` is typed but widened to ``Any`` across the
    ``follow_imports=skip`` boundary on ``specify_cli.*``; the ``.path`` result
    is bound explicitly so the declared ``Path`` narrows back. The import is
    lazy because ``mission_runtime.resolution`` imports this module.

    ``RETROSPECTIVE`` is refused: its home has its own single authority
    (``specify_cli.retrospective.writer.resolve_retrospective_home``), and composing it through
    the generic surface here would mint a second, divergent answer.
    """
    from mission_runtime import MissionArtifactKind, resolve_artifact_surface

    if kind is MissionArtifactKind.RETROSPECTIVE:
        raise ValueError("resolve_partition_read_dir does not resolve RETROSPECTIVE; use specify_cli.retrospective.writer.resolve_retrospective_home")

    try:
        repo_root = resolve_canonical_root(feature_dir)
    except WorkspaceRootNotFound:
        return feature_dir
    resolved: Path = resolve_artifact_surface(repo_root, feature_dir.name, kind).path
    if not resolved.exists() and feature_dir.exists():
        return feature_dir
    return resolved


def mission_write_lock_dir(repo_root: Path, mission_handle: str) -> Path:
    """The Mission directory whose name keys the Mission write lock (#5467, #5819, plan A10).

    The ONE read-only resolution every non-status writer uses to reach the lock
    ``status.emit`` and the commit router's ``coord_status_lock`` take for the
    same Mission: the canonical Mission directory name (the coordination
    worktree's on a coord Mission), under the primary checkout. Nothing is
    materialized and no coordination surface is touched. The resolution may
    consult Git, so resolve it BEFORE entering any status-lock scope. A handle
    that resolves to nothing falls back to the handle itself: there is then no
    Mission content to protect.

    The returned directory is named by ``mission_lock_key`` (plan D1), so a bare-directory
    coordination Mission resolves the coordination name whichever directory the handle named.
    """
    from specify_cli.status import mission_lock_key

    try:
        dir_name = candidate_feature_dir_for_mission(repo_root, mission_handle).name
    except (ActionContextError, StatusReadPathNotFound, FileNotFoundError):
        dir_name = mission_handle
    resolved = repo_root.joinpath(KITTY_SPECS_DIR, dir_name)
    return repo_root.joinpath(KITTY_SPECS_DIR, mission_lock_key(resolved, repo_root=repo_root))


# ``coord_feature_dir``, ``probe_coord_state`` and ``CoordState`` are the WP01
# shared compose/probe helpers (paula C1/C2). They are exported because the
# coord-empty/coord-deleted convergence wired cross-module importers for them
# (``coordination.surface_resolver`` imports all three) — the symbol-level
# dead-code gate (``test_no_dead_symbols``) requires an ``__all__`` entry to have
# a cross-module caller, which now holds.
# ``resolve_feature_dir_for_slug`` is deliberately NOT exported here
# (read-surface-ssot-closeout-01KWZV91/WP09): its last cross-module ``src/``
# callers were routed onto ``placement_seam(...).read_dir(kind)`` (the
# kind-aware seam), so it no longer has a runtime importer outside this
# module — the symbol-level dead-code gate
# (``tests/architectural/test_no_dead_symbols.py``) requires one for any
# ``__all__`` member. The function itself is kept (not deleted): it remains a
# genuine coord-aware primitive that many tests import directly by qualified
# name (unaffected by ``__all__``) to exercise the coord-vs-primary split.
# ``primary_feature_dir_for_mission`` is DELETED (read-side-seam-primary-
# primitive-closure-01KYKMMT WP08, T035, SC-001): the public wrapper is not
# merely dropped from this list, it no longer exists in the module at all --
# ``from ...missions._read_path_resolver import primary_feature_dir_for_mission``
# now raises ``ImportError``. The transitional shim is gone (C-004); the
# terminal ``_compose_primary_feature_dir`` leaf is the PERMANENT, module-
# private assembler every PRIMARY read ultimately funnels through, importable
# only by the seam's own PRIMARY leg and the named-sanctioned cross-module
# callers. The authoritative census of those callers lives in
# ``tests/architectural/test_no_read_side_bypass.py``'s
# ``_FOUNDATION_SANCTION_SEED`` (per-site: ``core/paths.py`` x2,
# ``core/git_ops.py``, ``retrospective/writer.py``, ``status/aggregate.py``)
# and ``_READ_SANCTIONED_MODULES`` (whole-module: ``coordination/
# surface_resolver.py``, ``mission_runtime/resolution.py`` — 4 internal call
# sites) — consult that machine-checked table rather than re-typing a hand
# count here.
__all__ = [
    "BranchOnlyMission",
    "CoordState",
    "MissionSelectorAmbiguous",
    "StatusReadPathNotFound",
    "branch_only_mission_metas",
    "candidate_feature_dir_for_mission",
    "canonical_status_read_root",
    "coord_feature_dir",
    "literal_primary_meta",
    "mission_dir_aliases",
    "mission_write_lock_dir",
    "probe_coord_state",
    "resolve_bare_modern_mission_dir_name",
    "resolve_planning_read_dir",
    "resolve_feature_dir_for_mission",
    "resolve_handle_to_read_path",
    "resolve_partition_read_dir",
    "resolve_subtasks_gate_dir",
    "resolve_surface_dir_or_typed_error",
]


def default_mission_topic_dir(repo_root: Path, composed: Path) -> Path | None:
    """FR-061 / analyze-3 H1: where a ``topology_source: default`` Mission's PRIMARY partition lives.

    The one topic-holder locator: the planning-read resolver, :func:`read_primary_meta` and the
    Mission listing (``context.mission_resolver``) all ask it. Until the Mission lands, its
    PRIMARY partition is on its topic branch (``meta.mission_branch``): the Mission directory in
    the checkout that holds that branch. After a ``lanes_with_coord`` settlement the repository
    root checkout is back on ``create_return_branch`` and carries no Mission directory; the
    coordination worktree (the topic branch's only checkout) then holds it, so its
    ``meta.json`` is read when the root has none. Returns ``None`` -- keep *composed* -- for
    every explicit-topology or legacy Mission, a landed one (the one "landed" signal,
    :func:`mission_runtime.mission_has_landed`), and when no non-lane checkout holding the
    topic branch carries the Mission directory. ``meta.json`` is read through the one
    fail-closed reader (FR-007 / #3162). A corrupt or unreadable coordination-worktree copy raises
    :class:`~specify_cli.core.paths.MissionMetaReadError`: answering ``None`` would hand the caller
    the composed root checkout path, which carries no ``meta.json`` after a settlement, so its own
    read would find nothing and fall back silently to the checked-out primary branch. A corrupt
    ``meta.json`` in *composed* itself answers ``None`` instead (the posture of
    :func:`mission_runtime.mission_has_landed`): the caller's own read of that same file keeps its
    documented fail-closed verdict.

    Raises:
        MissionMetaReadError: When the coordination worktree's ``meta.json`` is corrupt or unreadable.
    """
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed

    meta_dir = composed if (composed / "meta.json").is_file() else _coord_worktree_mission_dir(repo_root, composed.name)
    if meta_dir is None:
        return None
    try:
        meta = load_meta_fail_closed(meta_dir)
    except MissionMetaReadError:
        if meta_dir == composed:
            return None
        raise
    if not meta:
        return None
    from mission_runtime import default_mission_rule_applies, mission_has_landed

    # The one FR-061 predicate (#7860, C-004): a default Mission's own Mission branch, until it lands.
    # The landing is read lazily, and only off the composed copy, as before.
    topic = meta.get("mission_branch")
    if not default_mission_rule_applies(meta.get("topology_source"), topic, False):
        if meta_dir != composed:
            return None
        # ADR 2026-11-06-3 Amendment 2026-12-03 (#7980): an explicit ``lanes_with_coord``
        # Mission's root copy, its planning branch held by another checkout.
        from specify_cli.missions.planning_branch_holder import held_dir_for_root_copy

        return held_dir_for_root_copy(repo_root, composed)
    if meta_dir == composed and mission_has_landed(composed):
        return None
    from specify_cli.status import topic_holder_mission_dir

    held: Path | None = topic_holder_mission_dir(repo_root, str(topic), composed.name)
    if held is None or held.resolve() == composed.resolve():
        return None
    return held


def coord_worktree_mission_names(repo_root: Path) -> list[str]:
    """Mission directory names that only a coordination worktree carries (settled default Missions)."""
    from specify_cli.lanes.branch_naming import coord_worktree_glob

    worktrees = repo_root / ".worktrees"
    if not worktrees.is_dir():
        return []
    return sorted({child.name for coord in worktrees.glob(coord_worktree_glob()) for child in (coord / "kitty-specs").glob("*") if (child / "meta.json").is_file()})


def _coord_worktree_mission_dir(repo_root: Path, dir_name: str) -> Path | None:
    """The coordination worktree's copy of Mission *dir_name*, or ``None`` when it has none."""
    from specify_cli.lanes.branch_naming import coord_worktree_path_for_dir

    candidate = coord_worktree_path_for_dir(repo_root, dir_name) / "kitty-specs" / dir_name
    return candidate if (candidate / "meta.json").is_file() else None


_MISSION_BRANCH_REF_GLOB = "refs/heads/kitty/mission-*"


@dataclass(frozen=True)
class BranchOnlyMission:
    """A Mission whose ``meta.json`` only its own Mission branch carries (#7552).

    ``meta`` is the committed ``meta.json`` read from ``branch`` (``None`` when it
    could not be read, with ``error`` saying why). No checkout holds the Mission
    directory, so there is no path to edit: a caller may report and materialize it,
    never edit its metadata in place.
    """

    dir_name: str
    branch: str
    meta: Mapping[str, object] | None
    error: str | None = None


def _local_mission_branches(repo_root: Path) -> list[str]:
    """Local ``kitty/mission-*`` branches that are not lane branches, sorted."""
    from kernel.git import GitCommandError, run_git
    from specify_cli.lanes.branch_naming import is_lane_branch

    try:
        listed = run_git(repo_root, "for-each-ref", "--format=%(refname:short)", _MISSION_BRANCH_REF_GLOB, check=False)
    except GitCommandError:  # a timeout or an unrunnable git: no branch-only Missions, never an aborted report
        return []
    if listed.returncode != 0:
        return []
    names = listed.stdout.decode("utf-8", errors="replace").split()
    return sorted(name for name in names if not is_lane_branch(name))


def _branch_mission_meta(repo_root: Path, branch: str, dir_name: str) -> BranchOnlyMission | None:
    """Read ``kitty-specs/<dir_name>/meta.json`` from *branch*.

    ``None`` when the directory has no ``meta.json`` there (not a Mission); an
    unreadable or malformed one carries its error.
    """
    from kernel.git import GitCommandError, run_git
    from kernel.meta_decode import MetaDecodeError, decode_meta

    try:
        shown = run_git(repo_root, "cat-file", "blob", f"{branch}:{KITTY_SPECS_DIR}/{dir_name}/meta.json", check=False)
    except GitCommandError as exc:
        return BranchOnlyMission(dir_name=dir_name, branch=branch, meta=None, error=str(exc) or type(exc).__name__)
    if shown.returncode != 0:
        return None
    try:
        # The one meta.json decode authority (NFR-004): bytes as UTF-8, a JSON object or a refusal.
        decoded = decode_meta(shown.stdout)
    except MetaDecodeError as exc:
        return BranchOnlyMission(dir_name=dir_name, branch=branch, meta=None, error=str(exc) or type(exc).__name__)
    return BranchOnlyMission(dir_name=dir_name, branch=branch, meta=decoded)


def _owns_branch(found: BranchOnlyMission) -> bool:
    """FR-007: a Mission branch contributes only the Mission whose meta names that branch."""
    if found.meta is None:
        return True  # unreadable: kept so the caller can report it
    return found.branch in (found.meta.get("mission_branch"), found.meta.get("coordination_branch"))


def branch_only_mission_metas(repo_root: Path, *, known_dir_names: frozenset[str]) -> list[BranchOnlyMission]:
    """Missions that exist only on their own local Mission branch (#7552, FR-006).

    A default Mission settled to ``lanes_with_coord`` keeps its PRIMARY partition on its
    topic branch; once the coordination worktree is gone (``consolidate --abort``, a
    pruned worktree), no checkout carries its directory, so a ``kitty-specs/`` walk
    cannot see it. This reads the committed ``meta.json`` straight from each local
    ``kitty/mission-*`` branch (lane branches skipped) -- read-only git, no checkout.

    *known_dir_names* are the Mission directories some checkout already carries; they
    are skipped, so a Mission is reported from its on-disk copy when it has one. A
    directory a branch merely inherited (its meta names another branch) is skipped
    (FR-007). Cost: one tree listing per Mission branch plus one blob read per
    candidate (NFR-001); nothing when there is no Mission branch.
    """
    from kernel.git import GitCommandError, tree_entries

    found: dict[str, BranchOnlyMission] = {}
    for branch in _local_mission_branches(repo_root):
        try:
            children = tree_entries(repo_root, branch, pathspecs=(f"{KITTY_SPECS_DIR}/",))
        except GitCommandError:
            continue
        for entry in children:
            name = entry.path.parts[-1]
            if entry.type != "tree" or name in known_dir_names or name in found:
                continue
            candidate = _branch_mission_meta(repo_root, branch, name)
            if candidate is not None and _owns_branch(candidate):
                found[name] = candidate
    return [found[name] for name in sorted(found)]
