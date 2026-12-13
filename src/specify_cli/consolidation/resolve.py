"""Mission-slug / merge-state / target-branch resolution for the merge seam.

Mission #2057 (decompose ``cli/commands/merge.py``) — IC-04 / WP04.

Slug extraction, merge-state load/clear/cleanup, and target-branch resolution
moved byte-for-byte out of the command shim. Consumes ``merge/state.py`` for
``ConsolidationState`` I/O and ``merge/workspace.py`` for runtime cleanup. The shim
re-exports the test-imported resolvers (``_resolve_mission_slug``,
``_resolve_target_branch`` and the state-load helpers) so importers need zero
edits (FR-006, C-002). One-way import: this module never imports the command shim.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from specify_cli.core.constants import KITTIFY_DIR
from specify_cli.core.git_ops import run_command
from specify_cli.core.paths import get_main_repo_root

from specify_cli.consolidation._constants import DEPENDENCY_REF_SET_CHANGED, error_code_suffix, logger
from specify_cli.consolidation.state import (
    ConsolidationState,
    ConsolidationStateReadError,
    clear_state,
    drop_post_fix_marker,
    load_state,
    save_state,
)
from specify_cli.consolidation.reconciliation import write_post_fix_marker
from specify_cli.consolidation.workspace import cleanup_merge_workspace
from specify_cli.mission_metadata import resolve_mission_identity
from mission_runtime import MissionArtifactKind, placement_seam


def _extract_mission_slug(branch_name: str) -> str | None:
    """Infer a Mission slug from a mission or lane branch name.

    Evidence (T018): this function's only
    caller, :func:`_resolve_mission_slug`, falls through to it from
    ``_resolve_slug_or_exit`` (``cli/commands/merge.py``) whenever an
    operator runs ``spec-kitty consolidate`` with no ``--mission`` and the current
    ``git rev-parse --abbrev-ref HEAD`` is a bare ``NNN-slug[-lane-x]`` name
    carrying no ``kitty/mission-`` prefix — the shape
    ``tests/merge/test_resolve_seam.py`` exercises directly. The prefixed
    grammar is covered by :func:`parse_mission_slug_from_branch` above; a
    bare legacy slug is additionally recognized through the worktree-dir
    grammar (:func:`parse_lane_worktree_dir`), which matches the same
    ``<slug>-<lane_id>`` shape without requiring the branch prefix — no new
    hand-rolled regex. The bare-slug BODY is validated against the naming
    authority's :func:`is_valid_bare_slug_body` (the same character class the
    pre-WP05 hand-rolled regex enforced here), so a non-slug-grammar string
    (``"057-Foo_Bar"``, ``"123-WIP branch"``) is still rejected rather than
    returned as a Mission slug (the widening was previously silent).
    """
    from specify_cli.lanes.branch_naming import (
        is_valid_bare_slug_body,
        parse_lane_worktree_dir,
        parse_mission_slug_from_branch,
        strip_numeric_prefix,
    )

    parsed = parse_mission_slug_from_branch(branch_name)
    if parsed:
        # BranchParseResult(slug, mid8_token, lane_id) — return the slug portion
        slug: str = parsed.slug
        return slug

    if strip_numeric_prefix(branch_name) == branch_name:
        # No NNN- numeric prefix: not a bare legacy mission/lane slug.
        return None
    parsed_dir = parse_lane_worktree_dir(branch_name)
    candidate = parsed_dir[0] if parsed_dir is not None else branch_name
    if not is_valid_bare_slug_body(strip_numeric_prefix(candidate)):
        return None
    return candidate


def _resolve_mission_slug(repo_root: Path, mission_slug: str | None) -> str | None:
    if mission_slug:
        # F-001: ``--mission`` accepts handles (bare mid8, full ULID, numeric
        # prefix). Canonicalize at this boundary — the same pattern as the
        # agent ``_find_mission_slug`` helpers — so every downstream
        # composition (merge state, the committed ``kitty-specs/<slug>/
        # meta.json`` read, ``primary_feature_dir_for_mission``, the dry-run
        # payload) consumes the canonical directory name, never the raw
        # operator handle. Handles that resolve to no existing directory keep
        # their raw form, preserving the historical no-lanes / not-found
        # error behaviour downstream.
        from specify_cli.missions._read_path_resolver import StatusReadPathNotFound

        try:
            candidate: Path = placement_seam(get_main_repo_root(repo_root), mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
        except StatusReadPathNotFound:
            # Fail-closed coordination window (coord worktree root
            # materialized, mission dir absent): fall back to the raw handle —
            # ``merge --abort`` relies on slug resolution staying non-raising
            # to clean up exactly that broken state.
            return mission_slug
        if candidate.exists():
            return candidate.name
        return mission_slug

    retcode, current_branch, _stderr = run_command(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if retcode != 0:
        return None
    return _extract_mission_slug(current_branch.strip())


def _merge_state_key_candidates(repo_root: Path, mission_slug: str | None) -> list[str]:
    """Return merge-state keys to try for a resolved mission slug.

    Modern merge state is keyed by mission ULID, while operators usually pass
    the mission directory slug. Legacy interrupted state may still be keyed by
    slug, so callers must try both.
    """
    if not mission_slug:
        return []
    keys: list[str] = []
    try:
        # FR-001 (#2185): the merge-state key is the canonical ``mission_id`` from
        # ``meta.json`` (PRIMARY_METADATA, PRIMARY-partition) — it lives ONLY on the
        # PRIMARY checkout post-#2106. The kind-blind resolver lands on the
        # STATUS-only ``-coord`` husk for a coord-topology mission, where reading
        # identity yields a missing/sentinel id → the wrong merge-state key. Route by
        # kind. This deliberately overturns the earlier documented carve-out that
        # kept the ``:63`` handle→dir-name canonicalization in
        # ``_resolve_mission_slug`` on the kind-blind ``candidate_`` resolver as the
        # no-silent-fallback boundary: that call now also routes through
        # PRIMARY_METADATA. It is safe because PRIMARY_METADATA never routes coord —
        # the old kind-blind call could land on the coord husk for a
        # coord-topology mission, this one always lands on primary — and the
        # ``.exists()`` check plus raw-handle fallback in ``_resolve_mission_slug``
        # preserve the non-raising ``merge --abort`` contract. Note for the next
        # reader: the surviving ``except StatusReadPathNotFound`` arm there is
        # currently unreachable for this kind (PRIMARY_METADATA never raises
        # CoordinationBranchDeleted); it would become live again if the kind
        # this call resolves against ever changed.
        feature_dir = placement_seam(get_main_repo_root(repo_root), mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
        if feature_dir.exists():
            identity = resolve_mission_identity(feature_dir)
            if identity.mission_id:
                keys.append(identity.mission_id)
    except Exception as exc:  # noqa: BLE001 - resume/abort must stay cleanup-safe
        logger.debug("Could not resolve merge state key for %s: %s", mission_slug, exc)
    keys.append(mission_slug)
    return list(dict.fromkeys(keys))


def _iter_merge_states_for_slug(
    repo_root: Path,
    mission_slug: str,
) -> list[tuple[str, ConsolidationState]]:
    runtime_merge_dir = repo_root / KITTIFY_DIR / "runtime" / "merge"
    if not runtime_merge_dir.exists():
        return []

    matches: list[tuple[str, ConsolidationState]] = []
    for candidate in sorted(runtime_merge_dir.iterdir()):
        if not candidate.is_dir():
            continue
        # A corrupt state.json for ONE mission must not abort resolving
        # ANOTHER mission's merge state (#2899 pre-PR squad) -- this scan
        # enumerates every mission's runtime dir, unlike a single explicit
        # ``load_state(repo_root, mission_id)`` call, which stays
        # fail-closed. Mirrors the two scan-all loops in ``merge/state.py``
        # (``load_state``'s own no-``mission_id`` scan and the
        # ``pending_coord_reconcile`` enumeration generator) that already
        # skip a sibling's unreadable state rather than propagating.
        try:
            state = load_state(repo_root, candidate.name)
        except ConsolidationStateReadError:
            continue
        if state is not None and state.mission_slug == mission_slug:
            matches.append((candidate.name, state))
    return matches


def _load_merge_state_for_mission(
    repo_root: Path,
    mission_slug: str | None,
) -> ConsolidationState | None:
    """Load merge state by modern key, legacy key, then stored mission_slug."""
    entry = _load_merge_state_entry_for_mission(repo_root, mission_slug)
    if entry is None:
        return None
    _key, state = entry
    return state


def _load_merge_state_entry_for_mission(
    repo_root: Path,
    mission_slug: str | None,
) -> tuple[str | None, ConsolidationState] | None:
    """Load merge state plus the runtime key used to find it."""
    if not mission_slug:
        state = load_state(repo_root)
        return (None, state) if state is not None else None

    # NOTE (#2899): this candidate-key loop deliberately has NO
    # `except ConsolidationStateReadError: continue` guard, unlike the scan-all loops in
    # `_iter_merge_states_for_slug` (below) and `merge/state.py`. Those scan
    # OTHER missions' state and must skip a sibling's corruption; here
    # `_merge_state_key_candidates` yields only THIS mission's own variant keys
    # (canonical mission_id + slug), so a corrupt candidate IS the target
    # mission's own state — fail-closed (let it raise) is correct. Do NOT
    # "harmonize" this into skip-on-corrupt; that would re-introduce the exact
    # fail-open bug WP07 closed.
    for key in _merge_state_key_candidates(repo_root, mission_slug):
        state = load_state(repo_root, key)
        if state is not None:
            return key, state

    for key, state in _iter_merge_states_for_slug(repo_root, mission_slug):
        return key, state
    return None


def set_changed_message(recorded: Sequence[str], declared: Sequence[str]) -> str:
    """The ``DEPENDENCY_REF_SET_CHANGED`` refusal text, shared by the real run and ``--dry-run``."""
    return (
        f"This consolidation already recorded dependency ref(s) {', '.join(recorded)}; "
        f"--dependency-ref {', '.join(declared)} is a different set, and the record is the audit trail of what the "
        "interrupted run exempted. Re-run with the recorded set (or none), or run `spec-kitty consolidate --abort` "
        f"and start again.{error_code_suffix(DEPENDENCY_REF_SET_CHANGED)}"
    )


class DependencyRefSetChanged(Exception):
    """A ``--dependency-ref`` set differs from the one the loaded record holds (#6771).

    Raised, not printed: this module stays off the CLI console; the executor renders
    the refusal and exits 1.
    """


def _check_declared_set(state: ConsolidationState, declared: tuple[str, ...]) -> None:
    """Refuse a ``--dependency-ref`` set that differs from the one the loaded record holds (#6771)."""
    if not declared or not state.dependency_refs or set(state.dependency_refs) == set(declared):
        return
    raise DependencyRefSetChanged(set_changed_message(state.dependency_refs, declared))


def _load_or_create_merge_state(
    *,
    main_repo: Path,
    mission_slug: str,
    canonical_id: str,
    target_branch: str,
    wp_order: list[str],
    push_requested: bool,
    skip_lanes: bool = False,
    strategy: str | None = None,
    delete_branch: bool | None = None,
    remove_worktree: bool | None = None,
    dependency_refs: Sequence[str] = (),
    retarget: dict[str, Any] | None = None,
) -> tuple[ConsolidationState, bool]:
    """Load canonical/legacy merge state, migrating legacy state to canonical.

    FOLD-F2 (terminus-safety-invariant-01M2XFT7, T021/FR-012): ``skip_lanes``
    is persisted only on a FRESH state (this run's own choice becomes the
    durable record for a genuinely-lanes.json-absent mission). A loaded
    (existing) state's own persisted value is never overwritten here --
    that survives resume exactly as recorded on the run that created it.

    ``strategy`` follows the same fresh-only rule (#5111 landing fold): when
    given, the fresh record is born with the strategy this run executes, so
    its FIRST write is already truthful. Stamping it only in a second save
    left a hard-kill window where a resumable record carried the inert
    ``"merge"`` default instead of the operator's strategy.

    ``dependency_refs`` (#6771) are the operator's ``--dependency-ref`` declarations. A
    fresh record is born with them; a LOADED record keeps its own unless this run
    restates a declaration (``--dependency-ref`` on the resuming command), which replaces
    them only when this run restates the SAME set. A DIFFERENT set over an existing record
    is refused (``DEPENDENCY_REF_SET_CHANGED``, exit 1): the record is the audit trail of
    what the interrupted run exempted, so it is never silently replaced; the remedy is
    ``consolidate --abort`` and a fresh run. Only the LIST is recorded here; each ref is
    verified (and pinned) when the claim is built.

    ``retarget`` (#7692) is this run's retarget record (``{"from", "to", "actor", "at",
    "reason", "committed": False}``), built only for ``--target <b> --retarget``. A fresh
    record is born with it, before the claim. A LOADED record keeps its persisted retarget
    (a ``--resume`` honours it and never commits it twice); a persisted retarget is never
    overwritten, and never with ``None``. A loaded record WITHOUT one adopts this run's only
    while it holds no pre-mutation snapshot (zero progress, or re-baselined after a full
    restore, #6770), so nothing of an earlier attempt is described by another target.
    """
    declared = tuple(dict.fromkeys(ref.strip() for ref in dependency_refs if ref.strip()))
    canonical_state = load_state(main_repo, canonical_id)
    if canonical_state is not None:
        _check_declared_set(canonical_state, declared)
        if declared and not canonical_state.dependency_refs:
            canonical_state.dependency_refs = list(declared)
            save_state(canonical_state, main_repo)
        _adopt_retarget(canonical_state, retarget, main_repo)
        return canonical_state, True

    entry = _load_merge_state_entry_for_mission(main_repo, mission_slug)
    if entry is not None:
        source_key, state = entry
        if state.mission_id != canonical_id:
            state.mission_id = canonical_id
            state.mission_slug = mission_slug
            # #5111 / FR-012: a deliberate provenance strip, not a record clear.
            # Only pre-fix code wrote non-canonical keys, so a migrated state is
            # pre-fix and stays marker-less (its resume is refused, as before);
            # never let an orphan marker already sitting in the canonical dir
            # (e.g. from a pre-#5111 ``--abort``) vouch for it. One post-fix
            # exception: ``migrate backfill-identity`` run mid-merge re-keys an
            # in-flight record, which is then refused as pre-fix -- fail-closed,
            # and recoverable with ``consolidate --abort``.
            drop_post_fix_marker(main_repo, canonical_id)
            save_state(state, main_repo)
            if source_key is not None and source_key != canonical_id:
                clear_state(main_repo, source_key)
        _check_declared_set(state, declared)
        if declared and not state.dependency_refs:
            state.dependency_refs = list(declared)
            save_state(state, main_repo)
        _adopt_retarget(state, retarget, main_repo)
        return state, True

    state = ConsolidationState(
        mission_id=canonical_id,
        mission_slug=mission_slug,
        target_branch=target_branch,
        wp_order=wp_order,
        push_requested=push_requested,
        skip_lanes=skip_lanes,
        delete_branch=delete_branch,
        remove_worktree=remove_worktree,
    )
    state.dependency_refs = list(declared)
    state.retarget = dict(retarget) if retarget is not None else None
    if strategy is not None:
        state.strategy = strategy
    # #5111 / FR-012: the reconciliation marker is part of the fresh transaction
    # record and is written BEFORE ``state.json``, so a state on disk always
    # implies its marker (a crash in between leaves only a harmless orphan
    # marker, which the next fresh run re-stamps). Stamping it later, after the
    # merge gates, let any pre-mutation exit leave a marker-less state that the
    # next plain run then refused as "pre-fix in-flight".
    write_post_fix_marker(main_repo, canonical_id)
    save_state(state, main_repo)
    return state, False


def _adopt_retarget(state: ConsolidationState, retarget: dict[str, Any] | None, main_repo: Path) -> None:
    """Record *retarget* on a LOADED record that has none and holds no snapshot (#7692); else leave it.

    A persisted retarget always wins (never overwritten, never with ``None``). A record that
    already snapshotted an attempt describes that attempt's branches, so it never adopts one.
    Adopting moves the record's ``target_branch`` to the retarget's ``to`` (the executor reseeds
    the landing from it) and drops every anchor that still names the old target: the
    transaction-start target tip, a coordination anchor that is the old target itself (a
    coordination-less topology) with its lane tips, and any reconciliation PASS anchor. A
    coordination branch's anchor stays: it does not depend on the target.
    """
    if retarget is None or state.retarget is not None or state.pre_mutation_refs:
        return
    old_target = state.target_branch
    state.retarget = dict(retarget)
    # Review cycle 1: the record lands where it names; a record left by a plain run on the old
    # target would otherwise reseed the run's landing onto the branch the operator moved away from.
    state.target_branch = str(retarget["to"])
    # Anchors of the old target describe no attempt of the new one (the re-baseline drops them too,
    # #6770; a zero-progress record may still hold the target tip it froze at the claim).
    state.pre_mutation_target_sha = None
    if state.pre_mutation_coord_ref in (None, old_target):
        state.pre_mutation_coord_ref = None
        state.pre_mutation_coord_sha = None
        state.pre_interrupt_lane_tips = {}
    state.clear_reconciliation_pass()
    save_state(state, main_repo)


def _clear_merge_state_for_mission(repo_root: Path, mission_slug: str | None) -> bool:
    """Clear every state file that could belong to *mission_slug*."""
    if not mission_slug:
        return bool(clear_state(repo_root))

    cleared = False
    seen: set[str] = set()
    for key in _merge_state_key_candidates(repo_root, mission_slug):
        seen.add(key)
        cleared = clear_state(repo_root, key) or cleared

    for key, _state in _iter_merge_states_for_slug(repo_root, mission_slug):
        if key in seen:
            continue
        cleared = clear_state(repo_root, key) or cleared
    return cleared


def _cleanup_merge_workspaces_for_state(
    repo_root: Path,
    *,
    mission_slug: str | None,
    state_entry: tuple[str | None, ConsolidationState] | None,
) -> tuple[str, ...]:
    """Clean every runtime workspace key that could belong to a merge state; return the kept-commit lines to print (#7302)."""
    cleanup_keys: list[str] = []
    if state_entry is not None:
        source_key, state = state_entry
        cleanup_keys.append(state.mission_id)
        if source_key:
            cleanup_keys.append(source_key)
        cleanup_keys.append(state.mission_slug)
    if mission_slug:
        cleanup_keys.extend(_merge_state_key_candidates(repo_root, mission_slug))
        cleanup_keys.append(mission_slug)

    kept: list[str] = []
    for key in dict.fromkeys(key for key in cleanup_keys if key):
        if state_entry is None:
            # #5111: no state exists for this mission, so a reconciliation marker
            # left here is an orphaned half of a transaction record (the marker
            # survives workspace cleanup like state.json). Drop it through the
            # single record-clear owner so the runtime dir can be removed.
            clear_state(repo_root, key)
        kept.extend(cleanup_merge_workspace(key, repo_root))
    return tuple(kept)


def _persisted_merge_target(repo_root: Path, mission_slug: str | None) -> str | None:
    """Return the persisted ``ConsolidationState.target_branch`` for a mission, if any.

    terminus-merge-integrity-01M380R6 WP09 (C-1, FR-007, #4985/#4991): the merge
    target lives on ``ConsolidationState`` so a ``--resume`` reads the single persisted
    authority instead of re-deriving it from stale meta. This reads it via the
    same canonical/legacy key resolution used by resume/abort. A blank stored
    value is treated as absent. A corrupt own-state read is left to propagate
    (fail-closed) rather than silently reverting to meta — which would re-open
    the exact #4991 split-brain.
    """
    state = _load_merge_state_for_mission(repo_root, mission_slug)
    if state is None:
        return None
    target = (state.target_branch or "").strip()
    return target or None


def _resolve_target_branch(
    repo_root: Path,
    mission_slug: str | None,
    explicit_target: str | None,
) -> tuple[str, str | None]:
    """Resolve target branch and its provenance.

    Delegates to the shared :func:`resolve_merge_target_branch` so this command
    and ``orchestrator-api consolidate-mission`` resolve the target identically (reading
    the PRIMARY-checkout meta, never silently falling back to main when the
    mission declares a target_branch).

    WP09 (C-1): the persisted ``ConsolidationState.target_branch`` is threaded in as the
    second-precedence source (explicit ``--target`` > persisted > meta.json), so
    a resumed merge honors the branch the interrupted run resolved and never
    re-derives it from stale meta.
    """
    from specify_cli.core.paths import resolve_merge_target_branch

    persisted_target = _persisted_merge_target(repo_root, mission_slug)
    resolved: tuple[str, str | None] = resolve_merge_target_branch(repo_root, mission_slug, explicit_target, persisted_target=persisted_target)
    return resolved


__all__ = [
    "_extract_mission_slug",
    "_resolve_mission_slug",
    "_iter_merge_states_for_slug",
    "_load_merge_state_for_mission",
    "_load_merge_state_entry_for_mission",
    "_load_or_create_merge_state",
    "_clear_merge_state_for_mission",
    "_cleanup_merge_workspaces_for_state",
    "_resolve_target_branch",
]
