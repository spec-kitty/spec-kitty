"""Bridge between CLI ``decide_next()`` and the CLI-internal ``_internal_runtime`` engine.

The runtime is now internalized as part of mission
``shared-package-boundary-cutover-01KQ22DS``; production code no longer imports
the standalone ``spec-kitty-runtime`` PyPI package.

This module owns the advance path of ``spec-kitty next``
(``decide_next_via_runtime`` and its ``_dn_*`` phases):

1. Starting or loading a mission run (persisted under .kittify/runtime/)
2. Delegating step planning to the runtime DAG planner
3. Handling WP-level iteration within "implement" and "review" steps
4. Enforcing CLI-level guards (artifact checks, WP status)
5. Preserving the existing JSON output contract

The read path (query mode, answer mode) lives in ``runtime_bridge_query``; the
public names CLI callers read here are plain re-exports of the seams' own
objects (see the re-export block below).

Underscore-prefixed functions in the ``runtime_bridge_*`` seam modules that the
bridge calls are a package-internal seam API, not module-private.

Run state is stored locally under ``.kittify/runtime/runs/<run_id>/``.
A tracked-mission-to-run compatibility index currently lives at
``.kittify/runtime/feature-runs.json``.
"""

# ─────────────────────────────────────────────────────────────────────────────
# Seam map (#2531 decomposition, #2561 delegate retirement, #2560 split).
#
# This module keeps the advance path, the CLI guard composition
# (``_check_cli_guards``) and the owned-coordination workspace helpers
# (``_resolve_owned_coordination_workspace`` /
# ``_is_transient_git_worktree_contention``, imported from here by
# ``specify_cli.coordination.coord_seed``). Everything else lives in one
# owning seam under ``runtime/next/``; the bridge calls each name on its seam
# (``_<seam>.<name>``) and keeps no forwarder, so a test patches a name on
# the seam that owns it:
#
#   runtime_bridge_query.py             query mode (read) + answer mode (write)
#   runtime_bridge_decision_mapping.py  NextDecision -> Decision mapping, the
#                                       WP-board / WP-iteration selector, the
#                                       merged / finalized-board short-circuits
#   runtime_bridge_decision_log.py      the coordination-aware decision-log
#                                       wrapper (_wrap_with_decision_git_log)
#   runtime_bridge_guards.py            guard facts + the WP-advance guard
#   runtime_bridge_engine.py            sole home of _internal_runtime engine /
#                                       planner private access (FR-013)
#   runtime_bridge_composition.py       composition dispatch + composed guard
#   runtime_bridge_io.py                narrow I/O ports (run index, template
#                                       discovery, run lifecycle, fact port)
#   runtime_bridge_identity.py          coord-branch / mission-ULID / feature-dir
#                                       resolution (leaf)
#   runtime_bridge_retrospective.py     retrospective / learning capture
#   runtime_bridge_cores.py             pure leaves: tasks.md parse family,
#                                       guard inversion, DecisionEnvelope
#
# RULES (do NOT regress):
#   * No ``runtime_bridge_*`` seam imports this module, at module scope or
#     deferred (tests/runtime/test_runtime_bridge_query_seam_layout.py), and
#     the bridge defines, exposes and loads no seam-owned name
#     (tests/runtime/test_bridge_no_compat_delegates.py).
#   * Never reach into ``_internal_runtime.engine`` / ``.planner`` directly
#     from this module — go through ``runtime_bridge_engine`` (arch-guarded,
#     see ``tests/runtime/test_bridge_engine.py``).
#   * ``__all__`` (below) covers the 8 public names only (governs
#     ``import *``).
#
# De-godding effort: https://github.com/spec-kitty/spec-kitty/issues/2531
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

import dataclasses
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from kernel.clock import now_utc_iso

from runtime.next._internal_runtime import (
    MissionRunRef,
    NextDecision,
    next_step as runtime_next_step,
)
from runtime.next import runtime_bridge_composition as _composition
from runtime.next import runtime_bridge_cores as _cores
from runtime.next import runtime_bridge_decision_log as _decision_log
from runtime.next import runtime_bridge_decision_mapping as _mapping
from runtime.next import runtime_bridge_engine as _engine_adapter
from runtime.next import runtime_bridge_guards as _guards
from runtime.next import runtime_bridge_identity as _identity_seam
from runtime.next import runtime_bridge_io as _io_seam

# Public names kept for callers outside this package (CLI modules look them up
# here); they are the very same objects the owning seams define. Runtime-internal
# calls go through the owning seam (``_io_seam.get_or_start_run(...)``), so patch
# the seam to intercept the runtime's own calls; patching these names here only
# affects the CLI callers that import them from the bridge.
from runtime.next.runtime_bridge_decision_log import DecisionGitLogUnavailable
from runtime.next.runtime_bridge_io import build_operational_context_for_claim, get_or_start_run, read_runtime_acceptance_facts
from runtime.next.runtime_bridge_query import (
    MissionNotFoundError,
    QueryModeValidationError,
    answer_decision_via_runtime,
    query_current_state,
)
from runtime.next import runtime_bridge_retrospective as _retrospective_seam

# The bridge keeps no forwarders or self-aliases for names the seams own: a
# parse-family, retrospective or composition-input helper is called on its
# owning seam (``_cores`` / ``_retrospective_seam`` / ``_composition``) at each
# call site below, and a test patches it there.

from specify_cli.core.constants import MISSION_TYPE_SOFTWARE_DEV
from specify_cli.lanes.persistence import CorruptLanesError, MissingLanesError, is_execution_wedged
from specify_cli.mission import get_mission_type
from specify_cli.status import CanonicalStatusNotFoundError, Lane
from runtime.next.decision import (
    AnalysisCurrency,
    Decision,
    DecisionKind,
    _build_prompt_or_error,
    _build_prompt_safe,
    _compute_wp_progress,
    _state_to_action,
)
from runtime.next._internal_runtime.events import RuntimeEventEmitter, runtime_emitter_for_mission, seed_runtime_emitter
from kernel.locks import LockAcquireTimeout
from mission_runtime import (
    ActionContextError,
    MissionSelectorAmbiguous,
    OwnedCheckout,
    OwnedRefusalCode,
    PlacementSeam,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from runtime.next.board_status import BoardStatus
    from specify_cli.status import StatusReadSurface

logger = logging.getLogger(__name__)

# MISSION_RUNTIME_YAML / MISSION_YAML moved to runtime_bridge_io.py (T017 —
# their only residual users, the discovery cluster, moved with them).


def _resolve_owned_coordination_workspace(
    workspace_type: Any,
    repo_root: Path,
    mission_slug: str,
    mid8: str,
) -> Path:
    """Materialize after transient shared git-worktree registry contention.

    Two distinct owned missions may reach ``git worktree add`` concurrently.
    Their filesystem destinations do not overlap, but git serializes updates to
    the shared worktree registry.  Retry only that subprocess failure; durable
    failures still surface unchanged once the bounded window is spent: at
    most 20 attempts with a linear back-off of 0.05 s x 1..19, i.e. a
    worst case of about 9.5 s of sleeping.  This avoids
    a second persistent lock file and therefore cannot leak ownership locks.
    """
    import subprocess
    import time

    attempts = 20
    for attempt in range(attempts):
        try:
            resolved: Path = workspace_type.resolve(repo_root, mission_slug, mid8)
            return resolved
        except subprocess.CalledProcessError as exc:
            if not _is_transient_git_worktree_contention(exc):
                raise
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
    raise AssertionError("unreachable coordination workspace retry tail")


def _is_transient_git_worktree_contention(
    exc: Any,
) -> bool:
    """Recognize Git's shared worktree-registry contention diagnostics.

    Two kinds are transient: lock contention, and a sibling registry entry
    caught mid-mutation by another process (#5894).
    """
    if getattr(exc, "returncode", None) != 128:
        return False
    output = "\n".join(str(value) for value in (getattr(exc, "stderr", ""), getattr(exc, "stdout", "")) if value).casefold()
    return _is_git_lock_contention(output) or _is_sibling_registry_entry_in_flight(output)


def _is_git_lock_contention(output: str) -> bool:
    """Git's lock-file diagnostics (another process holds the lock)."""
    lock_exists = "file exists" in output and ("config.lock" in output or ("unable to create" in output and ".lock" in output))
    return lock_exists or ("could not lock config file" in output and "file exists" in output) or ("another git process" in output and "lock" in output)


# A shared-registry entry path: ``.../worktrees/<id>``. The lookbehind keeps
# this repository's own ``.worktrees/<slug>`` checkouts from matching.
_REGISTRY_ENTRY = r"(?<!\.)/worktrees/[^/'\s]+"
_EMPTY_COMMONDIR = re.compile(_REGISTRY_ENTRY + r"/commondir: success\b")
_VANISHED_ENTRY = re.compile(r"invalid path '[^']*" + _REGISTRY_ENTRY + r"/?'")


def _is_sibling_registry_entry_in_flight(output: str) -> bool:
    """A sibling ``.git/worktrees/<id>`` entry another process is mutating.

    ``git worktree list`` reads every registered entry. ``git worktree add``
    writes the entry's ``commondir`` last (truncate, then write), so a reader
    can find it zero bytes long (``failed to read .../worktrees/<id>/commondir:
    Success``); ``git worktree remove`` deletes the entry directory under a
    reader (``Invalid path '.../worktrees/<id>'``). Both are the normal
    in-flight state of another process's entry. Each wording must name a
    registry entry on the same match: a real read failure (``Permission
    denied``, ``Is a directory``) or a path outside the registry is durable.
    An entry that stays broken still refuses once the bounded retry is spent.
    """
    normalized = output.replace("\\", "/")
    return bool(_EMPTY_COMMONDIR.search(normalized) or _VANISHED_ENTRY.search(normalized))


# ---------------------------------------------------------------------------
# Feature → Run index — owned by runtime_bridge_io.py (T017).
#
# tasks.md parse family — bodies moved to runtime_bridge_cores.py (#2531
# WP06, T021; verbatim, zero-dependency pure leaf). ``TASKS_GLOB`` and the
# WP-iteration step set are owned by runtime_bridge_decision_mapping.py
# (#2560); the guards below read them there.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Guard evaluation (CLI-level, not runtime-level)
# ---------------------------------------------------------------------------


def _check_cli_guards(
    step_id: str,
    feature_dir: Path,
    *,
    mission_family: str | None = None,
    repo_root: Path | None = None,
    analysis_currency: AnalysisCurrency | None = None,
    run_dir: Path | None = None,
    seam: PlacementSeam | None = None,
) -> list[str]:
    """Evaluate the CLI guards for ``step_id`` and return the failures.

    Gathers an :func:`runtime_bridge_io.gather_artifact_presence` snapshot and
    folds it through :func:`runtime_bridge_cores.evaluate_guards_strict`, which
    raises for an unregistered mission family. ``wp_advance_ready`` is not part
    of the gathered snapshot: for ``implement``/``review`` it is read here from
    :func:`runtime_bridge_guards._should_advance_wp_step` and set on the snapshot.

    ``mission_family`` is supplied by runtime paths that already resolved the
    primary-anchored mission type. Direct callers may omit it to preserve the
    legacy feature-dir lookup behavior.

    ``repo_root`` (#3704 WP03, FR-003) is forwarded to
    :func:`runtime_bridge_io.gather_artifact_presence` for org-tier
    ``expected-artifacts.yaml`` resolution (#3704 WP02, FR-008); defaults to
    ``None`` (built-in tree only — today's exact behavior for every existing
    caller that does not yet pass a real ``repo_root``).

    ``analysis_currency`` (WP07) is the injected analysis-report check; it is
    read only for the software-dev ``analyze`` step.

    ``run_dir`` (#6330) feeds the ``wp_driven`` fact and is forwarded verbatim to
    :func:`runtime_bridge_io.gather_artifact_presence`: runtime callers thread the
    run they already resolved, and no path here re-derives a mission handle from
    ``feature_dir.name``.

    ``seam`` (#7310 WP05, FR-010) is the caller's placement seam, forwarded to
    :func:`runtime_bridge_io.gather_artifact_presence` so classified artifacts
    resolve to their canonical home; ``None`` keeps every artifact in
    ``feature_dir``.

    Returns list of failure descriptions; empty list means all guards pass.
    """
    mission_family = mission_family if mission_family is not None else get_mission_type(feature_dir)
    # Forwarded only when injected: no step but ``analyze`` reads it.
    injected: dict[str, AnalysisCurrency] = {} if analysis_currency is None else {"analysis_currency": analysis_currency}
    snapshot = _io_seam.gather_artifact_presence(
        feature_dir,
        mission_family=mission_family,
        step_id=step_id,
        repo_root=repo_root,
        run_dir=run_dir,
        seam=seam,
        **injected,
    )
    if step_id in ("implement", "review"):
        # Intentionally NOT anchored (no repo_root=/mission_slug= forwarded), even
        # though repo_root is in scope above for gather_artifact_presence: this call
        # is reachable only from _dn_dependency_gate's WP-iteration branch (#3884
        # INT-001), and only AFTER that branch's own anchored _should_advance_wp_step
        # call (repo_root=repo_root, mission_slug=mission_slug) already returned
        # True for the identical (step_id, feature_dir) — see the "All WPs done for
        # this step" comment at its call site. Do not "fix" this by anchoring it; if
        # phase ordering ever changes so this can be reached with WPs still pending,
        # this needs a repo_root=/mission_slug= forward of its own, mirroring
        # _dn_dependency_gate's call, not a silent carry-forward assumption.
        snapshot = dataclasses.replace(snapshot, wp_advance_ready=_guards._should_advance_wp_step(step_id, feature_dir))
    return _cores.evaluate_guards_strict(snapshot)


# ---------------------------------------------------------------------------
# Composition dispatch (WP02 / mission software-dev-composition-rewrite-01KQ26CY)
# ---------------------------------------------------------------------------
#
# The cluster lives in ``runtime_bridge_composition.py`` (#2531 WP08) — see
# that module's docstring for the constraints (C-001/C-002/C-003/C-008) that
# govern it. The bridge reaches it as ``_composition.<name>``; it keeps no
# forwarder for any of the cluster's names (#2561).


# Single-dispatch invariant (FR-001 / phase6-composition-stabilization-01KQ2JAS):
# After a composition-backed software-dev action succeeds, run state must still
# advance through the next public step — but the legacy ``runtime_next_step``
# DAG dispatch handler MUST NOT be invoked for the same action attempt. The
# advancement itself is owned by
# ``runtime_bridge_engine.advance_run_state_after_composition``.
#
# ---------------------------------------------------------------------------
# Main bridge functions
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Decision-builder residual (#2531 WP07, FR-011) — every ``Decision(...)``
# construction below is routed through ``runtime_bridge_cores.step_or_
# blocked`` over a ``runtime_bridge_cores.DecisionEnvelope`` by
# ``runtime_bridge_decision_mapping._materialize_decision`` (#2560), which
# supplies the one genuinely I/O-bearing dependency the pure core needs (the
# step branch's on-disk prompt-file check). Callers thread the
# non-deterministic fields (timestamp/run_id/decision_id) — the core itself
# never stamps them (NFR-003).
# ---------------------------------------------------------------------------


def _primary_mission_is_completed(primary_metadata_dir: Path) -> bool:
    """Return whether the PRIMARY checkout proves the mission is MERGED.

    Deliberately gated on the merge marker alone (squad pass 1 on PR #845):
    ``is_mission_completed`` is also True for an unmerged mission whose WPs are
    all terminal, and short-circuiting there skips the final advance that
    appends ``MissionRunCompleted`` and runs the retrospective completion gate.
    Fail-closed and non-raising: a corrupt primary ``meta.json``
    (``MissionMetaReadError``) reads as not-merged.

    Delegates to the placement seam's one "landed" reader
    (:func:`mission_runtime.mission_has_landed`, ADR 2026-11-06-2/-3), so the runtime bridge,
    the surface resolver and the status read door never read two signals.
    """
    from mission_runtime import mission_has_landed

    return mission_has_landed(primary_metadata_dir)


@dataclasses.dataclass(frozen=True)
class DecideNextContext:
    """Frozen value carrier threading ``decide_next_via_runtime``'s shared
    locals through its four-phase early-return chain (FR-010,
    data-model.md §DecideNextContext): bootstrap -> dependency-gate ->
    composition-dispatch -> decision-materialize.

    Populated once by the bootstrap phase; carries no I/O of its own. This
    is an internal residual type — never re-exported, not a new public
    surface (NFR-004) — so the ``decision.py:428`` lazy edge to the
    orchestrator stays lazy (C-007).
    """

    agent: str
    mission_slug: str
    result: str
    repo_root: Path
    feature_dir: Path
    now: str
    mission_type: str
    sync_emitter: RuntimeEventEmitter
    emitter_for_engine: Any
    origin: dict[str, Any]
    progress: dict[str, int | float] | None
    run_ref: MissionRunRef
    run_dir: Path
    current_step_id: str | None
    # owned-checkout-lifecycle-authority WP11 (FR-009): the validated
    # ownership fact, when this call runs under an owned checkout. ``None``
    # for every non-owned mission — the historical, byte-identical path.
    owned: OwnedCheckout | None = None
    # WP07 (FR-016): the injected analysis-currency check. The bridge calls it
    # only on the ``analyze`` step and in the finalized-board override that
    # would hand out ``implement``; ``None`` there fails closed.
    analysis_currency: AnalysisCurrency | None = None
    # runtime-status-read-door WP06 (FR-003): the coordination worktree the decision-log wrap
    # materialized or restored, as the ``Decision.remediation`` entry; ``None`` otherwise.
    remediation: dict[str, str] | None = None
    # #7539 (NFR-002 per decision): the bootstrap's one status read door answer and its board,
    # read after the decision-log wrap, handed to every board reader of this decision. ``None``
    # when the door could not answer there; the board selector then reads the door itself.
    # Invariant (C-003): no status write happens inside a decision, so the carried board cannot go
    # stale; a future composed action that writes status must re-read the door instead.
    status_read: _mapping.StatusBoardRead | None = None


def _with_remediation(decision: Decision, remediation: dict[str, str] | None) -> Decision:
    """Attach the bootstrap's ``remediation`` (FR-003) to ``decision``; unchanged when there is none."""
    if remediation is not None:
        decision.remediation = remediation
    return decision


def _owned_coordination_unavailable_decision(agent: str, mission_slug: str, mission_type: str, now: str, exc: BaseException) -> Decision:
    """The typed ``blocked`` Decision of an unavailable owned coordination workspace."""
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=agent,
            mission_slug=mission_slug,
            mission=mission_type,
            mission_state="unknown",
            timestamp=now,
            reason=(
                f"Coordination worktree registry is unavailable for mission {mission_slug!r} ({exc}). "
                f"Try 'git worktree prune' or 'spec-kitty doctor coordination --fix --mission {mission_slug}'."
            ),
            error_code=OwnedRefusalCode.OWNED_COORDINATION_WORKSPACE_UNAVAILABLE.value,
        )
    )


def _door_unreadable_decision(agent: str, mission_slug: str, mission_type: str, now: str, exc: Exception) -> Decision:
    """The ``blocked`` Decision of a non-owned status read the door cannot make (the cause's own code)."""
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=agent,
            mission_slug=mission_slug,
            mission=mission_type,
            mission_state="unknown",
            timestamp=now,
            reason=f"Status surface for mission {mission_slug!r} is not readable: {exc}",
            error_code=getattr(exc, "error_code", None),
        )
    )


class _OwnedDoorUnavailable(Exception):
    """A bootstrap's door read hit an unreadable ref or worktree registry (``cause``)."""

    def __init__(self, cause: Exception) -> None:
        super().__init__(str(cause))
        self.cause = cause


def _dn_status_board(repo_root: Path, mission_slug: str, *, owned: OwnedCheckout | None) -> _mapping.StatusBoardRead | None:
    """Bootstrap's one status read (#7310 WP05, FR-001): the door's surface and its board.

    The decision carries it to every board reader (#7539), so an advancing decision reads the
    door once.

    ``None`` when the door cannot answer for a reason the board phase reports itself (a
    deleted coordination branch, a Mission the door cannot find): bootstrap then keeps today's
    path progress. An unreadable ref or worktree registry raises
    :class:`_OwnedDoorUnavailable` on every call, for the typed ``blocked`` decision (never stale
    path progress). A corrupt log line raises ``StoreError``, as the path read's lanes step does.
    """
    from runtime.next.board_status import board_status_from_surface
    from specify_cli.coordination.status_service import StatusSurfaceRefUnreadable
    from specify_cli.coordination.surface_resolver import WorktreeRegistryUnavailable
    from mission_runtime import StatusReadPathNotFound
    from specify_cli.status import resolve_status_read

    try:
        surface = resolve_status_read(repo_root, mission_slug, owned=owned)
        return _mapping.StatusBoardRead(surface=surface, board=board_status_from_surface(surface))
    except (StatusSurfaceRefUnreadable, WorktreeRegistryUnavailable) as exc:
        raise _OwnedDoorUnavailable(exc) from exc
    except (StatusReadPathNotFound, FileNotFoundError, MissionSelectorAmbiguous) as exc:
        logger.debug("decide_next bootstrap: no status surface for %s, keeping path progress: %s", mission_slug, exc)
    return None


def _dn_progress(
    repo_root: Path,
    mission_slug: str,
    owned: OwnedCheckout | None,
    feature_dir: Path,
    primary_metadata_dir: Path | None,
) -> tuple[dict[str, int | float] | None, Path, _mapping.StatusBoardRead | None]:
    """Bootstrap's ``(progress, feature_dir, status_read)`` from its one door read (#7310 WP05, FR-001).

    Progress counts the PRIMARY ``tasks/`` against the door's board. Without a board
    (:func:`_dn_status_board` returned ``None``) it keeps today's path read of
    ``feature_dir``. An owned call's ``feature_dir`` becomes the door's status directory
    (:func:`_owned_status_dir`); a non-owned one keeps the directory it resolved before the
    decision-log wrap, the one ``sync_emitter`` is built from. Raises
    :class:`_OwnedDoorUnavailable` for a registry or ref failure.
    """
    status_read = _dn_status_board(repo_root, mission_slug, owned=owned)
    if status_read is None:
        return _compute_wp_progress(feature_dir), feature_dir, None
    progress = _compute_wp_progress(primary_metadata_dir if primary_metadata_dir is not None else feature_dir, board=status_read.board)
    if owned is not None:
        feature_dir = _owned_status_dir(status_read.surface, feature_dir)
    return progress, feature_dir, status_read


def _owned_status_dir(surface: StatusReadSurface, identity_dir: Path) -> Path:
    """The status directory an owned call's later phases read: the door's, when it is one on disk.

    A path source (the owned write checkout, a materialized coordination worktree) names the
    directory those phases read today; a ref source has none, so they keep ``identity_dir``,
    the Mission's PRIMARY home (today's fallback when the status directory is absent).
    """
    path = surface.path
    return path if path is not None and path.is_dir() else identity_dir


# ---------------------------------------------------------------------------
# next-lifecycle-integrity IC-02 — advancing ``next`` never rewinds a finalized
# software-dev board (FR-001..FR-007, FR-016; #7553, #5929, #7565).
# ---------------------------------------------------------------------------

#: ``Decision.error_code`` of a board step that names a WP the board cannot dispatch (FR-016).
BOARD_STEP_NOT_DISPATCHABLE_ERROR_CODE = "BOARD_STEP_NOT_DISPATCHABLE"
#: ``Decision.error_code`` of a finalized board whose WP dispatch needs a ``lanes.json`` that is
#: absent (``MissingLanesError``; operator ruling plan.next.missing_lanes_fold).
LANES_MANIFEST_MISSING_ERROR_CODE = "LANES_MANIFEST_MISSING"

#: The DAG's ``tasks`` and ``accept`` step ids (software-dev ``mission-runtime.yaml``).
_TASKS_STEP_ID = "tasks"
_ACCEPT_STEP_ID = "accept"


@dataclasses.dataclass(frozen=True)
class _RewindScope:
    """Which persisted runs a board answer may pre-empt (operator ruling plan.next.authoritative_run_scope).

    A run issued at analyze, implement, review or accept is authoritative for every scope.
    ``includes_tasks`` says whether a run issued at ``tasks`` is still pre-empted: the
    blocked/terminal gate pre-empts it (completing ``tasks`` would record a false analyze row),
    the board dispatch does not (``tasks -> analyze`` is a forward step the engine owns).
    """

    includes_tasks: bool


#: The never-rewind gate's scope: absent, untouched, or issued at a planning step through tasks.
_GATE_SCOPE = _RewindScope(includes_tasks=True)
#: The widened front phase's board-dispatch scope: as the gate, but a run at ``tasks`` goes to the engine.
_BOARD_DISPATCH_SCOPE = _RewindScope(includes_tasks=False)


def _issued_step_is_rewindable(step_id: str | None, scope: _RewindScope) -> bool:
    """True when a touched run issued at ``step_id`` is not authoritative for ``scope``."""
    if step_id is None or _mapping._is_wp_iteration_step(step_id) or step_id in (_cores.ANALYZE_STEP_ID, _ACCEPT_STEP_ID):
        return False
    return scope.includes_tasks or step_id != _TASKS_STEP_ID


def _run_dir_is_rewindable(run_dir: Path, scope: _RewindScope) -> bool:
    """True when the persisted run is not authoritative: untouched, or issued at a pre-empted planning step.

    An unreadable or malformed snapshot is authoritative (False), so the caller keeps its existing path.
    """
    try:
        snapshot = _engine_adapter._read_snapshot(run_dir)
        if not snapshot.completed_steps and not snapshot.pending_decisions and not snapshot.decisions:
            return True
        return _issued_step_is_rewindable(snapshot.issued_step_id, scope)
    except (OSError, ValueError) as exc:  # missing/unreadable file, malformed JSON, or schema-invalid snapshot (pydantic ValidationError is a ValueError)
        logger.debug("never-rewind gate: run snapshot %s unreadable, treating the run as authoritative: %s", run_dir, exc)
        return False


def _gate_run_lookup(mission_slug: str, config_root: Path, mission_type: str, owned: OwnedCheckout | None) -> tuple[bool, str | None]:
    """``(gate applies, run_id)`` from a read-only run lookup (never starts a run).

    No run in the index, an untouched run, or one issued at a planning step through ``tasks``
    lets the gate answer. A ``RunStateMissing`` or any other run-read error does not: the
    bootstrap's run start then reports it ("Failed to start/load runtime run").
    """
    try:
        run_ref = _io_seam._existing_run_ref(mission_slug, config_root, mission_type, owned=owned)
    except Exception as exc:
        logger.debug("never-rewind gate: run lookup failed for %s, falling through: %s", mission_slug, exc)
        return False, None
    if run_ref is None:
        return True, None
    return _run_dir_is_rewindable(Path(run_ref.run_dir), _GATE_SCOPE), run_ref.run_id


@dataclasses.dataclass(frozen=True)
class _GateInputs:
    """What the never-rewind gate's answers carry (all from the bootstrap; no extra read)."""

    agent: str
    mission_slug: str
    mission_type: str
    now: str
    progress: dict[str, int | float] | None
    origin: dict[str, Any]
    run_id: str | None


def _gate_envelope(inputs: _GateInputs, *, kind: str, mission_state: str, reason: str, **fields: Any) -> Decision:
    """A gate answer: never a step, and never pairs a stale ``started`` record (FR-003)."""
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=kind,
            agent=inputs.agent,
            mission_slug=inputs.mission_slug,
            mission=inputs.mission_type,
            mission_state=mission_state,
            timestamp=inputs.now,
            reason=reason,
            progress=inputs.progress,
            origin=inputs.origin,
            run_id=inputs.run_id,
            suppress_step_pairing=True,
            **fields,
        )
    )


def _finished_board_answer(inputs: _GateInputs, resolved: _mapping._FinalizedBoardStep, primary_metadata_dir: Path | None) -> Decision:
    """FR-001/FR-002/FR-007: blocked awaiting acceptance, or terminal once acceptance is fresh."""
    accepted_at = _io_seam.mission_accepted_at(primary_metadata_dir) if primary_metadata_dir is not None else None
    verdict = _cores.finished_board_verdict(
        resolved.board_step,
        accepted=_io_seam.acceptance_is_fresh(accepted_at, _io_seam.board_latest_transition_at(resolved.board)),
    )
    if verdict is _cores.FinishedBoardVerdict.ACCEPTED:
        return _gate_envelope(
            inputs,
            kind=DecisionKind.terminal,
            mission_state="done",
            reason="Every work package has reached an acceptable ending and the Mission is accepted.",
        )
    accept_command = _cores.ACCEPT_COMMAND.format(mission_slug=inputs.mission_slug)
    return _gate_envelope(
        inputs,
        kind=DecisionKind.blocked,
        mission_state=_ACCEPT_STEP_ID,
        reason=(
            "Every work package has reached an acceptable ending; the Mission awaits acceptance "
            f"(no acceptance newer than the board's latest transition). Run `{accept_command}`."
        ),
        error_code=_cores.MISSION_AWAITING_ACCEPTANCE_ERROR_CODE,
        next_command=accept_command,
    )


def _not_dispatchable_answer(inputs: _GateInputs, resolved: _mapping._FinalizedBoardStep, board_action: _mapping._WpBoardAction) -> Decision:
    """FR-016: the board names implement/review but cannot dispatch it (a WP claimed or in progress)."""
    busy = _mapping._board_step_busy_wp(resolved.board_step, resolved.task_board_dir, resolved.board)
    if busy is None:
        command = _mapping._inspect_board_recovery_command(inputs.mission_slug)
        detail = board_action.blocked_reason or "no work package can be dispatched"
        reason = f"The board's next step is {resolved.board_step}, but it cannot be dispatched: {detail}"
    else:
        wp_id, lane = busy
        command = _cores.RESUME_COMMAND.format(action=resolved.board_step, wp_id=wp_id, agent=inputs.agent, mission_slug=inputs.mission_slug)
        reason = f"The board's next step is {resolved.board_step}, but {wp_id} is {lane} and cannot be dispatched again. Resume it: `{command}`."
    return _gate_envelope(
        inputs,
        kind=DecisionKind.blocked,
        mission_state=resolved.board_step,
        reason=reason,
        error_code=BOARD_STEP_NOT_DISPATCHABLE_ERROR_CODE,
        next_command=command,
    )


def _board_execution_has_begun(board: BoardStatus | None) -> bool:
    """True when any WP on the board has left ``planned`` (the finalize gate's own rule, #3311)."""
    if board is None:
        return False
    return any(lane not in (Lane.GENESIS, Lane.PLANNED) for lane in board.lanes.values())


def _history_execution_has_begun(mission_slug: str, repo_root: Path, owned: OwnedCheckout | None) -> bool:
    """#7793 / Tier R N2: a work package that ever left ``planned`` (finalize's and doctor's shared rule).

    Read through the one status door; any failure to read reads as not begun, as the board does.
    """
    from mission_runtime import StatusReadPathNotFound
    from specify_cli.lanes.persistence import any_work_package_left_planned
    from specify_cli.status import StoreError, read_status_stream, resolve_status_read

    try:
        transitions = read_status_stream(resolve_status_read(repo_root, mission_slug, owned=owned)).transitions
    except (OSError, ValueError, RuntimeError, StatusReadPathNotFound, StoreError):
        # A hint for the next command, never a refusal: an unreadable log degrades like an
        # unreadable board (RuntimeError covers an unreadable coordination ref or worktree registry).
        return False
    began: bool = any_work_package_left_planned(transitions)
    return began


def _lanes_missing_answer(
    inputs: _GateInputs,
    board_step: str | None,
    board: BoardStatus | None,
    exc: MissingLanesError,
    *,
    repo_root: Path | None = None,
    owned: OwnedCheckout | None = None,
) -> Decision:
    """Ruling plan.next.missing_lanes_fold: the board's WP dispatch needs a ``lanes.json`` that is absent.

    The reason is the error's own message (it names both remedies); ``next_command`` is the one
    that applies: ``finalize-tasks`` before execution has begun, ``doctor mission-state --fix``
    after (finalize refuses then, #4758: :func:`~specify_cli.lanes.persistence.is_execution_wedged`).
    """
    began = _board_execution_has_begun(board) or (repo_root is not None and _history_execution_has_begun(inputs.mission_slug, repo_root, owned))
    wedged = is_execution_wedged(execution_has_begun=began, lanes_present=False)
    template = _cores.REBUILD_LANES_COMMAND if wedged else _cores.FINALIZE_TASKS_COMMAND
    return _gate_envelope(
        inputs,
        kind=DecisionKind.blocked,
        mission_state=board_step or "blocked",
        reason=str(exc),
        error_code=LANES_MANIFEST_MISSING_ERROR_CODE,
        next_command=template.format(mission_slug=inputs.mission_slug),
    )


def _board_blocked_floor_decision(inputs: _GateInputs, reason: str, *, suppress_step_pairing: bool) -> Decision:
    """The board's named ``blocked:*`` verdict (#5310), as the front phase and the gate return it."""
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=inputs.agent,
            mission_slug=inputs.mission_slug,
            mission=inputs.mission_type,
            mission_state="blocked",
            timestamp=inputs.now,
            reason=reason,
            progress=inputs.progress,
            origin=inputs.origin,
            run_id=inputs.run_id,
            suppress_step_pairing=suppress_step_pairing,
        )
    )


#: The errors a WP workspace resolution raises besides ``MissingLanesError`` (which the gate
#: answers itself): a corrupt manifest, an unassigned/unknown WP, an unreadable file, no context.
_UNRESOLVABLE_DISPATCH_ERRORS: tuple[type[Exception], ...] = (CorruptLanesError, ValueError, OSError, ActionContextError)


def _gate_board_action(
    resolved: _mapping._FinalizedBoardStep,
    mission_slug: str,
    repo_root: Path,
    owned: OwnedCheckout | None,
) -> _mapping._WpBoardAction | None:
    """The board step's action (:func:`_board_step_action`, unchanged), or ``None`` when it cannot be resolved.

    A dispatch the gate cannot resolve (a corrupt ``lanes.json``, a WP no lane holds, an
    unreadable task file, an unresolvable Mission context) is not the gate's to judge: it falls
    through to the path that owns it (the front phase, which answers it with a named ``blocked``
    reason, or the engine for a run at ``tasks``). ``MissingLanesError`` propagates: the gate answers it
    (``LANES_MANIFEST_MISSING``). Any other error is a defect and propagates too.
    """
    try:
        return _mapping._board_step_action(
            resolved.board_step,
            mission_slug=mission_slug,
            repo_root=repo_root,
            task_board_dir=resolved.task_board_dir,
            board=resolved.board,
            owned=owned,
        )
    except _UNRESOLVABLE_DISPATCH_ERRORS as exc:
        logger.debug("never-rewind gate: board dispatch for %s not resolvable, falling through: %s", mission_slug, exc)
        return None


def _dn_never_rewind_gate(
    inputs: _GateInputs,
    *,
    repo_root: Path,
    config_root: Path,
    owned: OwnedCheckout | None,
    status_read: _mapping.StatusBoardRead | None,
    primary_metadata_dir: Path | None,
) -> Decision | None:
    """Bootstrap's never-rewind gate (IC-02): answer a finalized software-dev board before any run start.

    Applies only to ``software-dev`` (the #3407 precedent), with a finalized board, and a run
    that is not authoritative (:data:`_GATE_SCOPE`). Answers:

    * a finished board -> ``blocked`` ``MISSION_AWAITING_ACCEPTANCE`` or ``terminal``;
    * a ``blocked:*`` board -> the board's own blocked decision;
    * implement/review the board cannot dispatch -> ``blocked`` ``BOARD_STEP_NOT_DISPATCHABLE``;
    * implement/review with no ``lanes.json`` -> ``blocked`` ``LANES_MANIFEST_MISSING``;
    * a dispatchable board step -> ``None`` (the widened front phase dispatches it).

    Every answer leaves the run unstarted and unadvanced and sets ``suppress_step_pairing``.
    It reads the board from the bootstrap's one door read (``status_read``) and the run index
    read-only. ``orchestrator-api`` shares ``decide_next`` and reports a ``blocked`` gate answer
    as ``RUNTIME_NEXT_FAILED`` (its existing mapping, spec Assumptions).
    """
    if inputs.mission_type != MISSION_TYPE_SOFTWARE_DEV:
        return None
    resolved = _mapping._resolve_finalized_board_step(mission_slug=inputs.mission_slug, repo_root=repo_root, owned=owned, status_read=status_read)
    if not isinstance(resolved, _mapping._FinalizedBoardStep) or resolved.board_step is None:
        return None
    applies, run_id = _gate_run_lookup(inputs.mission_slug, config_root, inputs.mission_type, owned)
    if not applies:
        return None
    inputs = dataclasses.replace(inputs, run_id=run_id)
    if resolved.board_step in _cores.FINISHED_BOARD_STEPS:
        return _finished_board_answer(inputs, resolved, primary_metadata_dir)
    try:
        board_action = _gate_board_action(resolved, inputs.mission_slug, repo_root, owned)
    except MissingLanesError as exc:
        return _lanes_missing_answer(inputs, resolved.board_step, resolved.board, exc, repo_root=repo_root, owned=owned)
    if board_action is None or board_action.action is not None:
        return None
    if resolved.board_step.startswith("blocked:") and board_action.blocked_reason is not None:
        return _board_blocked_floor_decision(inputs, board_action.blocked_reason, suppress_step_pairing=True)
    return _not_dispatchable_answer(inputs, resolved, board_action)


def _dn_bootstrap(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root: Path,
    *,
    owned: OwnedCheckout | None = None,
) -> tuple[DecideNextContext | None, Decision | None]:
    """Phase 1/4 of ``decide_next_via_runtime`` (FR-010) — resolve
    feature/mission/run and build the shared :class:`DecideNextContext`.

    Unlike the other three phases this one cannot accept a
    ``DecideNextContext`` as input (there is nothing to thread yet), so its
    signature is the raw entry params in, ``(ctx, decision)`` out: exactly
    one of the pair is non-``None``. A non-``None`` ``Decision`` means
    bootstrap itself short-circuited (feature dir missing / run failed to
    start) and the caller must return it immediately without running the
    remaining phases.
    """
    is_owned_call = owned is not None

    if not is_owned_call:
        feature_dir = _identity_seam._resolve_runtime_feature_dir(repo_root, mission_slug)
        primary_metadata_dir: Path | None = _identity_seam._primary_runtime_feature_dir(repo_root, mission_slug)
    else:
        from mission_runtime import MissionArtifactKind, mission_context_for

        try:
            mission_context = mission_context_for(
                repo_root,
                mission_slug,
                owned=owned,
                tolerate_unmaterialized_coord=True,  # FR-022: a declared-but-not-yet-created coordination worktree is read/materialised, not refused
            )
        except ActionContextError as exc:
            if not _decision_log._is_owned_coordination_unavailable(exc):
                raise
            return None, _owned_coordination_unavailable_decision(agent, mission_slug, "unknown", now_utc_iso(), exc)
        # The Mission directory identity is the PRIMARY metadata home (#7310 WP05); the status
        # source is read through the door after the decision-log wrap (``_dn_status_board``).
        primary_metadata_dir = mission_context.artifact(MissionArtifactKind.PRIMARY_METADATA).read_dir
        feature_dir = primary_metadata_dir
    now = now_utc_iso()

    if not feature_dir.is_dir():
        return None, _mapping._materialize_decision(
            _cores.DecisionEnvelope(
                kind=DecisionKind.blocked,
                agent=agent,
                mission_slug=mission_slug,
                mission="unknown",
                mission_state="unknown",
                timestamp=now,
                reason=f"Feature directory not found: {feature_dir}",
            )
        )

    # ``meta.json`` (the mission-type source) lives on the topology-BLIND PRIMARY
    # checkout; the coordination worktree's sparse policy excludes it. Reading the
    # type off the coord-aware ``feature_dir`` yields an empty meta -> the neutral
    # ``""`` from ``get_mission_type`` (post-#883 no software-dev default), which
    # then breaks runtime template resolution. Anchor the type read on the primary
    # dir, mirroring ``runtime_bridge_decision_log._mission_routes_through_coordination`` (FR-001).
    from mission_runtime import MissionArtifactKind, placement_seam  # noqa: PLC0415

    mission_type = get_mission_type(
        placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA) if primary_metadata_dir is None else primary_metadata_dir
    )
    if primary_metadata_dir is not None and _primary_mission_is_completed(primary_metadata_dir):
        return None, _mapping._materialize_decision(
            _cores.DecisionEnvelope(
                kind=DecisionKind.terminal,
                agent=agent,
                mission_slug=mission_slug,
                mission=mission_type,
                mission_state="done",
                timestamp=now,
                reason="Mission is already completed",
            )
        )
    sync_emitter = runtime_emitter_for_mission(
        feature_dir=feature_dir,
        mission_slug=mission_slug,
        mission_type=mission_type,
    )
    # Root discipline (contracts/owned-checkout-carrier.md §7): callees that
    # are not yet owned-aware receive ``owned.owned_root`` in the root
    # argument they already have — the run store, the lifecycle store,
    # composition policy and git cwd all stay at P for an owned mission,
    # preserving today's owned behaviour.
    config_root = owned.owned_root if owned is not None else repo_root

    # Wrap with DecisionGitLog so decision events are durably committed to
    # the coordination branch (spec-kitty #1546, FR-001–FR-005).
    from specify_cli.coordination.workspace import CoordinationWorkspaceUnavailable

    try:
        if not is_owned_call:
            emitter_for_engine: Any = _decision_log._wrap_with_decision_git_log(sync_emitter, mission_slug, repo_root)
        else:
            emitter_for_engine = _decision_log._wrap_with_decision_git_log(
                sync_emitter,
                mission_slug,
                repo_root,
                owned=owned,
            )
    except (CoordinationWorkspaceUnavailable, ActionContextError) as exc:
        # #4867 / FR-012 / O8: an owned caller gets a typed ``blocked``
        # decision instead of an opaque ``fatal: ... commondir: Success``
        # escaping as a Python traceback. The transient-lock retry already
        # ran inside ``_resolve_owned_coordination_workspace`` — reaching
        # here means the failure is durable. WP04's
        # ``ActionContextError(OWNED_COORDINATION_WORKSPACE_UNAVAILABLE)`` (an
        # unmaterialized surface read) maps identically; any other
        # ``ActionContextError`` is not ours to translate.
        if not _decision_log._is_owned_coordination_unavailable(exc):
            raise
        return None, _owned_coordination_unavailable_decision(agent, mission_slug, mission_type, now, exc)
    remediation = _decision_log.materialization_remediation(emitter_for_engine)

    # Resolve origin info
    origin: dict[str, Any] = {}
    try:
        from specify_cli.runtime.resolver import resolve_mission as resolve_mission_path

        mission_result = resolve_mission_path(mission_type, config_root)
        origin = {
            "mission_tier": getattr(mission_result.tier, "value", str(mission_result.tier)),
            "mission_path": str(mission_result.path.parent),
        }
    except FileNotFoundError:
        origin = {"mission_tier": "unknown", "mission_path": "unknown"}

    # #7310 WP05 (FR-001): the status is read through the door AFTER the decision-log wrap,
    # so a coordination worktree the wrap restored or materialized is already there, and an
    # empty or unmaterialized one reads the committed coordination branch.
    try:
        progress, feature_dir, status_read = _dn_progress(repo_root, mission_slug, owned, feature_dir, primary_metadata_dir)
    except _OwnedDoorUnavailable as exc:
        # An owned call: the same O8 typed ``blocked`` decision as the wrap's (FR-006). A
        # non-owned call: a ``blocked`` decision carrying the cause's own stable code, as the
        # board and query mode do.
        if owned is None:
            return None, _with_remediation(_door_unreadable_decision(agent, mission_slug, mission_type, now, exc.cause), remediation)
        return None, _with_remediation(_owned_coordination_unavailable_decision(agent, mission_slug, mission_type, now, exc.cause), remediation)

    gate_decision = _dn_never_rewind_gate(
        _GateInputs(agent=agent, mission_slug=mission_slug, mission_type=mission_type, now=now, progress=progress, origin=origin, run_id=None),
        repo_root=repo_root,
        config_root=config_root,
        owned=owned,
        status_read=status_read,
        primary_metadata_dir=primary_metadata_dir,
    )
    if gate_decision is not None:
        return None, _with_remediation(gate_decision, remediation)

    started = _dn_start_run_and_snapshot(
        agent,
        mission_slug,
        mission_type=mission_type,
        config_root=config_root,
        feature_dir=feature_dir,
        sync_emitter=sync_emitter,
        emitter_for_engine=emitter_for_engine,
        owned=owned,
        now=now,
        progress=progress,
        origin=origin,
    )
    if isinstance(started, Decision):
        return None, _with_remediation(started, remediation)
    run_ref, run_dir, current_step_id = started

    return (
        DecideNextContext(
            agent=agent,
            mission_slug=mission_slug,
            result=result,
            repo_root=repo_root,
            feature_dir=feature_dir,
            now=now,
            mission_type=mission_type,
            sync_emitter=sync_emitter,
            emitter_for_engine=emitter_for_engine,
            origin=origin,
            progress=progress,
            run_ref=run_ref,
            run_dir=run_dir,
            current_step_id=current_step_id,
            owned=owned,
            remediation=remediation,
            status_read=status_read,
        ),
        None,
    )


def _dn_start_run_and_snapshot(
    agent: str,
    mission_slug: str,
    *,
    mission_type: str,
    config_root: Path,
    feature_dir: Path,
    sync_emitter: RuntimeEventEmitter,
    emitter_for_engine: Any,
    owned: OwnedCheckout | None,
    now: str,
    progress: dict[str, int | float] | None,
    origin: dict[str, Any],
) -> tuple[MissionRunRef, Path, str | None] | Decision:
    """Bootstrap's run segment: get or start the run, read its snapshot, seed the emitter.

    Returns ``(run_ref, run_dir, current_step_id)``, or the ``blocked`` Decision of a run
    that cannot be started or loaded (the caller attaches the bootstrap's remediation).
    Also builds the read-only ``OperationalContext`` at the decision boundary (FR-017).
    """
    # Get or start runtime run (before result handling so failed/blocked
    # decisions include canonical run_id, step_id, and mission_state)
    try:
        run_ref = _io_seam.get_or_start_run(mission_slug, config_root, mission_type, emitter=emitter_for_engine, owned=owned)
    except Exception as exc:
        return _mapping._materialize_decision(
            _cores.DecisionEnvelope(
                kind=DecisionKind.blocked,
                agent=agent,
                mission_slug=mission_slug,
                mission=mission_type,
                mission_state="unknown",
                timestamp=now,
                reason=f"Failed to start/load runtime run: {exc}",
                progress=progress,
                origin=origin,
            )
        )

    run_dir = Path(run_ref.run_dir)

    # Read current run state
    try:
        snapshot = _engine_adapter._read_snapshot(run_dir)
        current_step_id = snapshot.issued_step_id
    except Exception:
        current_step_id = None
    else:
        seed_runtime_emitter(sync_emitter, snapshot)

    # FR-017: populate the runtime OperationalContext at the `next` decision
    # boundary via the extracted helper (keeps the bootstrap phase flat). The
    # builder is read-only — it never allocates a worktree or emits a status
    # event (NFR-004).
    operational_context = _io_seam._build_operational_context_for_decision(
        agent=agent,
        run_ref=run_ref,
        feature_dir=feature_dir,
        repo_root=config_root,
        step_id=current_step_id,
        mission_state=current_step_id,
    )
    logger.debug(
        "decide_next operational context: model=%s profile=%s role=%s activity=%s",
        operational_context.active_model,
        operational_context.active_profile,
        operational_context.active_role,
        operational_context.current_activity,
    )

    return run_ref, run_dir, current_step_id


def _run_is_untouched(run_dir: Path) -> bool:
    """True when the persisted run has never advanced: no completed step and no
    decision, pending or answered (query mode's initial-step predicate). An
    unreadable or malformed snapshot is NOT untouched, so the caller keeps its existing path."""
    try:
        snapshot = _engine_adapter._read_snapshot(run_dir)
        return not snapshot.completed_steps and not snapshot.pending_decisions and not snapshot.decisions
    except Exception:
        return False


def _front_phase_applies(ctx: DecideNextContext) -> bool:
    """Whether the finalized-board front phase may pre-empt this run (T022, ruling plan.next.authoritative_run_scope).

    Software-dev: any ``--result`` against a run that is not authoritative for the board
    dispatch (:data:`_BOARD_DISPATCH_SCOPE`: untouched, or issued at a planning step before
    ``tasks``; a run at ``tasks`` advances to ``analyze`` through the engine). Every other
    family keeps the #5310 first-contact rule byte-identical: ``success`` against an untouched run.
    """
    if ctx.mission_type == MISSION_TYPE_SOFTWARE_DEV:
        return _run_dir_is_rewindable(ctx.run_dir, _BOARD_DISPATCH_SCOPE)
    return ctx.result == "success" and _run_is_untouched(ctx.run_dir)


def _dn_finalized_board_override(ctx: DecideNextContext) -> Decision | None:
    """Front phase of ``decide_next_via_runtime`` (#5310) — advance first-contact
    parity with query mode.

    Query mode applies the finalized-board override at the top of
    ``_query_dispatch_decision``; advance used to reach the board only once the
    persisted run already sat on a WP-iteration step, so a first-contact advance
    against a finalized board booted ``discovery`` and walked the DAG from its
    first step. This phase consults the SAME board authority
    (:func:`_resolve_wp_board_action`; never a re-derived claimability) before
    the DAG phases, for an advancing ``success`` result against an *untouched*
    run (nothing completed, no decisions: the same "never advanced" predicate
    query mode uses for its initial-step branch). A run that already walked the
    DAG owns its own progression (``_dn_dependency_gate`` /
    ``_dn_composition_dispatch``); pre-empting it would leave the run state
    behind the decision it issued.

    A board dispatch (``implement``/``review``) or a named ``blocked:*`` verdict
    is materialized the way the WP-iteration path does; every other board answer
    (decline for accept/done/no finalized board, coord/task-surface errors) falls
    through unchanged so pre-finalize and terminal behaviour stay byte-identical.

    next-lifecycle-integrity T022 (FR-016): for a software-dev Mission the phase applies to
    any run that is not authoritative for the board dispatch (:func:`_front_phase_applies`),
    for any ``--result``. With ``--result failed|blocked`` against a board-dispatched WP step
    the board re-dispatches, and the result is not applied to the non-authoritative run
    (#4898-adjacent). Other families keep the first-contact rule (untouched run, ``success``).
    """
    if not _front_phase_applies(ctx):
        return None
    try:
        board = _mapping._resolve_wp_board_action(mission_slug=ctx.mission_slug, repo_root=ctx.repo_root, owned=ctx.owned, status_read=ctx.status_read)
    except MissingLanesError as exc:
        return _front_phase_lanes_missing(ctx, exc)
    except _UNRESOLVABLE_DISPATCH_ERRORS as exc:
        # The gate fell through on these (:func:`_gate_board_action`); this phase owns them: a
        # named blocked reason, never a traceback out of ``decide_next``.
        reason = f"The board's next work package cannot be dispatched: {exc}. Inspect the board: `{_mapping._inspect_board_recovery_command(ctx.mission_slug)}`."
        return _board_blocked_floor_decision(_front_phase_inputs(ctx), reason, suppress_step_pairing=False)
    if board.action is not None and board.board_step is not None:
        # B3: the board hands out implement as if the DAG had walked through
        # analyze; check the analysis report first, like the analyze step does.
        if board.action == _mapping._STEP_IMPLEMENT and _io_seam.mission_declares_analyze_step(ctx.run_dir):
            analysis_failures = _cores.evaluate_analysis_currency(_io_seam.gather_analysis_currency(ctx.analysis_currency))
            if analysis_failures:
                return _dn_reissue_step_decision(ctx, _cores.ANALYZE_STEP_ID, analysis_failures)
        return _mapping._build_wp_iteration_decision(
            board.board_step,
            ctx.agent,
            ctx.mission_slug,
            ctx.mission_type,
            ctx.feature_dir,
            ctx.repo_root,
            ctx.now,
            ctx.progress,
            ctx.origin,
            ctx.run_ref,
            owned=ctx.owned,
            status_read=ctx.status_read,
        )
    if board.blocked_reason is not None and board.board_step is not None and board.board_step.startswith("blocked:"):
        return _board_blocked_floor_decision(_front_phase_inputs(ctx), board.blocked_reason, suppress_step_pairing=False)
    return None


def _front_phase_inputs(ctx: DecideNextContext) -> _GateInputs:
    """The envelope inputs of a front-phase answer (the run the bootstrap started or loaded)."""
    return _GateInputs(
        agent=ctx.agent,
        mission_slug=ctx.mission_slug,
        mission_type=ctx.mission_type,
        now=ctx.now,
        progress=ctx.progress,
        origin=ctx.origin,
        run_id=ctx.run_ref.run_id,
    )


def _front_phase_lanes_missing(ctx: DecideNextContext, exc: MissingLanesError) -> Decision:
    """The front phase's ``LANES_MANIFEST_MISSING`` answer (when the gate fell through to it).

    Re-reads the board step from the bootstrap's door read (no second door read when carried).
    """
    resolved = _mapping._resolve_finalized_board_step(mission_slug=ctx.mission_slug, repo_root=ctx.repo_root, owned=ctx.owned, status_read=ctx.status_read)
    finalized = resolved if isinstance(resolved, _mapping._FinalizedBoardStep) else None
    return _lanes_missing_answer(
        _front_phase_inputs(ctx),
        finalized.board_step if finalized is not None else None,
        finalized.board if finalized is not None else None,
        exc,
        repo_root=ctx.repo_root,
        owned=ctx.owned,
    )


def _dn_reissue_step_decision(ctx: DecideNextContext, step_id: str, guard_failures: list[str]) -> Decision:
    """Re-issue ``step_id`` as a ``kind=step`` decision carrying ``guard_failures``.

    Shared by the non-WP guard refusal in ``_dn_dependency_gate`` and the
    finalized-board override's analysis refusal (B3). An analyze-step refusal
    carries its typed ``error_code``; a prompt-resolution error code wins over
    it (B5), and the decision then degrades to ``blocked`` as before.
    """
    action, wp_id, workspace_path = _state_to_action(
        step_id,
        ctx.mission_slug,
        ctx.feature_dir,
        ctx.repo_root,
        ctx.mission_type,
        owned=ctx.owned,
    )
    prompt_file: str | None = None
    prompt_error: str | None = None
    prompt_error_code: str | None = None
    if action:
        prompt_file, prompt_error, prompt_error_code = _build_prompt_or_error(
            action,
            ctx.feature_dir,
            ctx.mission_slug,
            wp_id,
            ctx.agent,
            ctx.repo_root,
            ctx.mission_type,
            owned=ctx.owned,
        )
    else:
        prompt_error = f"no action mapped for step '{step_id}'; cannot resolve prompt"
    # WP06 (FR-006/FR-013) / WP07 (FR-011): step_or_blocked never
    # issues kind=step with an unresolvable prompt_file — it falls
    # back to kind=blocked using this pre-computed reason (matches
    # the original "prompt_file is None" branch's literal exactly;
    # the "resolved-but-vanished-by-construction-time" race uses the
    # core's own hard-coded literal — see DecisionEnvelope's
    # docstring for why that is safe to share across sites).
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.step,
            agent=ctx.agent,
            mission_slug=ctx.mission_slug,
            mission=ctx.mission_type,
            mission_state=step_id,
            timestamp=ctx.now,
            reason=prompt_error or "prompt_file_not_resolvable",
            action=action,
            wp_id=wp_id,
            workspace_path=workspace_path,
            prompt_file=prompt_file,
            progress=ctx.progress,
            origin=ctx.origin,
            run_id=ctx.run_ref.run_id,
            step_id=step_id,
            error_code=prompt_error_code or _cores.analysis_error_code(guard_failures),
        ),
        guard_failures,
    )


def _dn_dependency_gate(ctx: DecideNextContext) -> Decision | None:
    """Phase 2/4 of ``decide_next_via_runtime`` (FR-010) — the
    dependency/guard gate: the WP-iteration stay-in-step check (plus its
    on-advance guard check), and the non-WP-step guard check. Returns a
    blocked/step ``Decision`` when a guard holds the run in place, else
    ``None`` to fall through to composition-dispatch.
    """
    agent = ctx.agent
    mission_slug = ctx.mission_slug
    mission_type = ctx.mission_type
    feature_dir = ctx.feature_dir
    repo_root = ctx.repo_root
    owned = ctx.owned
    now = ctx.now
    progress = ctx.progress
    origin = ctx.origin
    run_ref = ctx.run_ref
    current_step_id = ctx.current_step_id

    # WP iteration check: if we're on a WP step and WPs remain, don't advance runtime
    if ctx.result == "success" and current_step_id and _mapping._is_wp_iteration_step(current_step_id):
        try:
            should_advance = _guards._should_advance_wp_step(current_step_id, feature_dir, repo_root=repo_root, mission_slug=mission_slug, owned=owned)
        except CanonicalStatusNotFoundError as exc:
            return _mapping._materialize_decision(
                _cores.DecisionEnvelope(
                    kind=DecisionKind.blocked,
                    agent=agent,
                    mission_slug=mission_slug,
                    mission=mission_type,
                    mission_state=current_step_id,
                    timestamp=now,
                    reason=str(exc),
                    progress=progress,
                    origin=origin,
                    run_id=run_ref.run_id,
                    step_id=current_step_id,
                ),
                [str(exc)],
            )
        except MissionSelectorAmbiguous as exc:  # NEW — FR-010 (#3884)
            return _mapping._materialize_decision(
                _cores.DecisionEnvelope(
                    kind=DecisionKind.blocked,
                    agent=agent,
                    mission_slug=mission_slug,
                    mission=mission_type,
                    mission_state=current_step_id,
                    timestamp=now,
                    reason=str(exc),
                    progress=progress,
                    origin=origin,
                    run_id=run_ref.run_id,
                    step_id=current_step_id,
                ),
                [str(exc)],
            )
        if not should_advance:
            # Stay in current step, return WP-level action
            return _mapping._build_wp_iteration_decision(
                current_step_id,
                agent,
                mission_slug,
                mission_type,
                feature_dir,
                repo_root,
                now,
                progress,
                origin,
                run_ref,
                owned=owned,
                status_read=ctx.status_read,
            )
        # All WPs done for this step — check guards before advancing.
        #
        # Unlike the non-WP pre-check below (deliberately scoped to
        # ``software-dev`` only, #3407), this WP-iteration branch runs for
        # every mission family whose current step is ``implement``/``review``
        # (``_WP_ITERATION_STEPS``) — including ``software-dev`` and
        # ``plan``, both of which ARE registered in ``_GUARD_TABLES``, but
        # also any custom mission family that has no guard-table entry at
        # all (#3627). ``_check_cli_guards`` -> ``evaluate_guards_strict``
        # fails closed with ``UnregisteredMissionFamilyError`` for such a
        # family by design (see its own docstring); that is correct for the
        # scoped non-WP pre-check, but here it must degrade to "no guard
        # failures" instead of crashing the WP-iteration advance decision —
        # composition-dispatch's own tolerant ``evaluate_guards`` remains the
        # authority for those custom families, exactly as it already is for
        # every non-WP-iteration step of theirs.
        try:
            guard_failures = _check_cli_guards(
                current_step_id,
                feature_dir,
                mission_family=mission_type,
                repo_root=repo_root,
                run_dir=ctx.run_dir,
                seam=_io_seam.presence_seam(repo_root, mission_slug, owned=owned),
            )
        except _cores.UnregisteredMissionFamilyError:
            logger.warning(
                "Unregistered mission_family %r reached the CLI guard path; returning a neutral (empty) guard result.",
                mission_type,
            )
            guard_failures = []
        if guard_failures:
            return _mapping._build_wp_iteration_decision(
                current_step_id,
                agent,
                mission_slug,
                mission_type,
                feature_dir,
                repo_root,
                now,
                progress,
                origin,
                run_ref,
                guard_failures=guard_failures,
                owned=owned,
                status_read=ctx.status_read,
            )

    # Check guards for non-WP steps before advancing.
    #
    # This CLI-native pre-check (#3407 M3) is scoped to the ``software-dev``
    # mission family only. Its ``kind=step`` "re-issue the current step"
    # semantic belongs to software-dev's linear specify → plan → tasks CLI
    # vocabulary; it must NOT pre-empt composition dispatch for the other
    # families. For ``documentation`` / ``research`` / ``plan`` and every
    # custom mission type, the composed-action guard (Phase 3) is the
    # authority — it surfaces the same missing-artifact failure as a
    # ``kind=blocked`` decision (the fail-CLOSED contract, spec.md AC of the
    # documentation/research runtime walks) and, unlike ``_check_cli_guards``
    # here, degrades gracefully for guard-table-unregistered custom families
    # instead of raising ``UnregisteredMissionFamilyError``. Gating on the
    # family keeps software-dev byte-identical to its pre-#3407 behavior
    # (AC-14) while restoring the correct blocked decision for the composed
    # families (WP06 wrongly routed them through this ``kind=step`` path).
    # A Mission created from a recorded definition is checked here too, against the
    # blocking outputs its own definition declares (gather_artifact_presence).
    checked_here = mission_type == MISSION_TYPE_SOFTWARE_DEV or _io_seam.has_recorded_definition(feature_dir)
    if ctx.result == "success" and current_step_id and not _mapping._is_wp_iteration_step(current_step_id) and checked_here:
        guard_failures = _check_cli_guards(
            current_step_id,
            feature_dir,
            mission_family=mission_type,
            repo_root=repo_root,
            analysis_currency=ctx.analysis_currency,
            seam=_io_seam.presence_seam(repo_root, mission_slug, owned=owned),
        )
        if guard_failures:
            return _dn_reissue_step_decision(ctx, current_step_id, guard_failures)

    return None


def _dn_composition_blocked_decision(
    ctx: DecideNextContext,
    current_step_id: str,
    composition_failures: list[str],
) -> Decision:
    """Build the blocked ``Decision`` for a composition-dispatch guard
    failure — the ``_state_to_action`` -> ``_build_prompt_safe`` prompt
    resolution the composition-dispatch phase needs when the executor
    reports guard failures instead of advancing (FR-008 composition
    guard-failure surface). Split out of ``_dn_composition_dispatch`` to
    keep that phase's own complexity down; it re-extracts nothing WP06-08
    already own — it is pure orchestration plumbing local to this phase.
    """
    action, wp_id, workspace_path = _state_to_action(
        current_step_id,
        ctx.mission_slug,
        ctx.feature_dir,
        ctx.repo_root,
        ctx.mission_type,
        owned=ctx.owned,
    )
    prompt_file = (
        _build_prompt_safe(
            action,
            ctx.feature_dir,
            ctx.mission_slug,
            wp_id,
            ctx.agent,
            ctx.repo_root,
            ctx.mission_type,
            owned=ctx.owned,
        )
        if action
        else None
    )
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=ctx.agent,
            mission_slug=ctx.mission_slug,
            mission=ctx.mission_type,
            mission_state=current_step_id,
            timestamp=ctx.now,
            reason=composition_failures[0],
            action=action,
            wp_id=wp_id,
            workspace_path=workspace_path,
            prompt_file=prompt_file,
            progress=ctx.progress,
            origin=ctx.origin,
            run_id=ctx.run_ref.run_id,
            step_id=current_step_id,
        ),
        composition_failures,
    )


def _advance_failed_decision(ctx: DecideNextContext, composed_action: str, exc: Exception) -> Decision:
    """EDGE-003 contract: any advancement-helper failure must surface as a
    structured ``blocked`` Decision, not as a Python traceback, and MUST NOT
    silently fall through to the legacy DAG dispatch handler."""
    logger.exception(
        "advancement helper failed after composition for %s/%s",
        ctx.mission_type,
        composed_action,
    )
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=ctx.agent,
            mission_slug=ctx.mission_slug,
            mission=ctx.mission_type,
            mission_state=ctx.current_step_id,
            timestamp=ctx.now,
            reason=(f"Run-state advancement after composition failed for {ctx.mission_type}/{composed_action}: {type(exc).__name__}: {exc}"),
            progress=ctx.progress,
            origin=ctx.origin,
            run_id=ctx.run_ref.run_id,
            step_id=ctx.current_step_id,
        )
    )


def _dn_plan_composition_advance(ctx: DecideNextContext, composed_action: str) -> tuple[Any, _mapping._WpIterationResolution | None] | Decision:
    """Plan (pure; the engine's own :func:`plan_advance`, #2562) the run-state
    advance after a successful composed action and resolve a planned WP step's
    workspace BEFORE anything is persisted (FR-008).

    Returns ``(plan, wp_resolution)`` for :func:`_dn_composition_dispatch` to
    commit, or the EDGE-003 ``blocked`` Decision when the plan itself cannot be
    computed. The resolution runs OUTSIDE any ``except``: a typed failure
    propagates unwrapped, and because nothing has been written the run stays
    untouched."""
    try:
        plan = _engine_adapter.plan_advance(ctx.run_ref, ctx.agent, "success", expected_issued_step=ctx.current_step_id)
    except Exception as exc:  # noqa: BLE001 — EDGE-003: a planning failure is a structured blocked Decision
        return _advance_failed_decision(ctx, composed_action, exc)
    wp_resolution = _resolve_planned_wp_workspace(
        plan.decision,
        mission_slug=ctx.mission_slug,
        mission_type=ctx.mission_type,
        feature_dir=ctx.feature_dir,
        repo_root=ctx.repo_root,
        owned=ctx.owned,
        status_read=ctx.status_read,
    )
    return plan, wp_resolution


def _dn_composition_dispatch(ctx: DecideNextContext) -> Decision | None:
    """Phase 3/4 of ``decide_next_via_runtime`` (FR-010) — composition
    dispatch (mission `software-dev-composition-rewrite-01KQ26CY`).

    For the built-in `software-dev` mission's five public actions, route the
    just-completed step through `StepContractExecutor.execute` BEFORE we let
    the runtime planner advance run state. The composition produces the
    invocation_id chain (host harness interprets it); a structured guard
    failure surface (Decision.kind=blocked, guard_failures populated) is
    used in lieu of a Python traceback when the executor raises
    `StepContractExecutionError`. C-008 gates this on `action_sequence`
    membership for the resolved mission type -- any mission type, not just
    `software-dev`; a step outside its own sequence falls through (returns
    ``None``) to composition unchanged so decision-materialize runs the
    runtime planner next.
    """
    agent = ctx.agent
    mission_type = ctx.mission_type
    feature_dir = ctx.feature_dir
    current_step_id = ctx.current_step_id
    # Root discipline (FR-009): composition policy and task-board resolution
    # are P-local governance reads for an owned mission.
    config_root = ctx.owned.owned_root if ctx.owned is not None else ctx.repo_root

    if (
        ctx.result == "success"
        and current_step_id
        and _composition._should_dispatch_via_composition(
            mission_type,
            current_step_id,
            run_dir=ctx.run_dir,
            repo_root=config_root,
        )
    ):
        composed_action = _composition._normalize_action_for_composition(current_step_id)
        # R-005: for custom missions, the active step's ``agent_profile`` is
        # the source of truth for ``profile_hint``. For built-in missions
        # (e.g., ``software-dev``), built-in templates do NOT set
        # ``agent_profile``, so this resolves to ``None`` and the executor's
        # ``_resolve_profile_hint`` falls back to ``_ACTION_PROFILE_DEFAULTS``
        # — preserving byte-identical built-in dispatch behavior (FR-010).
        resolved_profile, runtime_contract = _composition._composition_dispatch_inputs(
            repo_root=config_root,
            run_dir=ctx.run_dir,
            mission=mission_type,
            step_id=current_step_id,
            action=composed_action,
        )
        composition_failures = _composition._dispatch_via_composition(
            repo_root=config_root,
            mission=mission_type,
            action=composed_action,
            actor=agent,
            profile_hint=resolved_profile,
            request_text=None,
            mode_of_work=None,
            feature_dir=feature_dir,
            # Thread the original step_id so the post-action guard can branch
            # on substep semantics for legacy tasks_outline/tasks_packages/
            # tasks_finalize. Without this, the collapsed guard demands the
            # terminal post-finalize state on every substep and blocks the
            # live tasks_outline → tasks_packages → tasks_finalize flow.
            legacy_step_id=current_step_id,
            contract=runtime_contract,
            owned=ctx.owned,
            run_dir=ctx.run_dir,
            seam=_io_seam.presence_seam(ctx.repo_root, ctx.mission_slug, owned=ctx.owned),
        )
        if composition_failures:
            return _dn_composition_blocked_decision(ctx, current_step_id, composition_failures)
        # Composition succeeded; advance run state via the
        # composition-specific advancement helper and short-circuit the
        # legacy ``runtime_next_step`` fall-through (FR-001/FR-002). Plan and
        # resolve first (FR-008), then commit. The helper emits the same
        # lane / state events the legacy path emits, through the
        # decision-log-wrapped engine emitter so a ``DecisionInputRequested``
        # it raises is durably recorded (ADR 2026-09-06-2 (c)); any error from
        # it surfaces through the existing ``Decision`` ``blocked`` shape
        # (EDGE-003) — the legacy DAG dispatch handler is **not** entered as a
        # fallback.
        planned = _dn_plan_composition_advance(ctx, composed_action)
        if isinstance(planned, Decision):
            return planned
        plan, wp_resolution = planned
        # Commit the composition advance through the decision-log-wrapped engine
        # emitter (``ctx.emitter_for_engine``) so a ``DecisionInputRequested`` it
        # raises is durably recorded (ADR 2026-09-06-2 (c)). An abort-only
        # retrospective-gate refusal (B6) reads exactly as on the legacy path;
        # any other advancement-helper failure surfaces as the EDGE-003
        # ``blocked`` Decision (the legacy DAG dispatch handler is never entered
        # as a fallback).
        try:
            return _engine_adapter.advance_run_state_after_composition(
                run_ref=ctx.run_ref,
                agent=agent,
                mission_slug=ctx.mission_slug,
                mission_type=mission_type,
                repo_root=ctx.repo_root,
                feature_dir=feature_dir,
                timestamp=ctx.now,
                progress=ctx.progress,
                origin=ctx.origin,
                sync_emitter=ctx.emitter_for_engine,
                owned=ctx.owned,
                plan=plan,
                wp_resolution=wp_resolution,
                status_read=ctx.status_read,
            )
        except _retrospective_seam.RetrospectiveGateRefused as refusal:
            return _retrospective_gate_refused_decision(ctx, refusal)
        except Exception as exc:  # noqa: BLE001 — EDGE-003: any advancement-helper failure surfaces as a blocked Decision
            return _advance_failed_decision(ctx, composed_action, exc)

    return None


def _retrospective_gate_refused_decision(ctx: DecideNextContext, refusal: _retrospective_seam.RetrospectiveGateRefused) -> Decision:
    """The one ``blocked`` Decision of a refused terminal advance, on the legacy
    and the composition path alike. The engine's ``before_run_completed`` guard
    raised before anything was written, so the run is exactly as other writers
    left it."""
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=ctx.agent,
            mission_slug=ctx.mission_slug,
            mission=ctx.mission_type,
            mission_state=ctx.current_step_id or "unknown",
            timestamp=ctx.now,
            reason=f"Retrospective gate refused completion: {refusal.cause}",
            progress=ctx.progress,
            origin=ctx.origin,
        ),
        [],
    )


def _resolve_planned_wp_workspace(
    decision: NextDecision,
    *,
    mission_slug: str,
    mission_type: str,
    feature_dir: Path,
    repo_root: Path,
    owned: OwnedCheckout | None,
    status_read: _mapping.StatusBoardRead | None = None,
) -> _mapping._WpIterationResolution | None:
    """THE single place a planned WP-iteration step's board action + workspace
    is resolved BEFORE the advance is persisted (FR-008 / R-06), shared by the
    legacy ``runtime_next_step`` path (:func:`_dn_decision_materialize`) and
    the composition path (``advance_run_state_after_composition``).

    ``None`` unless ``decision`` is a WP-iteration step. A resolution failure
    PROPAGATES -- typed, carrying its ``error_code`` -- before anything is
    written, so the run stays at the issued step instead of being advanced
    into a step whose workspace cannot be resolved (the wedge). It is
    deliberately never wrapped into a ``blocked`` Decision (FR-008). ``status_read`` is the
    bootstrap's one door read (#7539), handed to the board selector."""
    if decision.kind != "step" or not decision.step_id or not _mapping._is_wp_iteration_step(decision.step_id):
        return None
    return _mapping._wp_iteration_action_and_state(
        decision.step_id,
        mission_slug,
        mission_type,
        feature_dir,
        repo_root,
        owned=owned,
        status_read=status_read,
    )


def _dn_preresolve_wp_workspace(ctx: DecideNextContext) -> tuple[Any, _mapping._WpIterationResolution | None]:
    """Plan the advance (the engine's own pure :func:`plan_advance`) and resolve
    the step it will issue BEFORE anything is persisted. Returns ``(plan,
    resolution)``; ``(None, None)`` when no plan can be previewed. The plan is
    then COMMITTED by :func:`_dn_advance_engine` -- the engine plans once."""
    try:
        plan = _engine_adapter.plan_advance(ctx.run_ref, ctx.agent, ctx.result, expected_issued_step=ctx.current_step_id)
    except _engine_adapter.PLAN_UNAVAILABLE_ERRORS:
        logger.debug("advance preview unavailable for %s; advancing without pre-resolution", ctx.mission_slug, exc_info=True)
        return None, None
    resolution = _resolve_planned_wp_workspace(
        plan.decision,
        mission_slug=ctx.mission_slug,
        mission_type=ctx.mission_type,
        feature_dir=ctx.feature_dir,
        repo_root=ctx.repo_root,
        owned=ctx.owned,
        status_read=ctx.status_read,
    )
    return plan, resolution


def _engine_advance_refused_decision(ctx: DecideNextContext, exc: Exception) -> Decision:
    """EDGE-003 ``blocked`` Decision for an engine-path advance the run cursor
    would not accept: a stale plan (:class:`StaleAdvancePlan`, a peer advanced
    the run since this caller evaluated its step, #5682) or a contended
    run-cursor lock (:class:`LockAcquireTimeout`). Mirrors the composition
    path's refusal shape -- a named reason, never a silent re-apply of
    ``success`` through ``next_step`` (#5854)."""
    logger.debug("engine-path advance refused for %s: %s", ctx.mission_slug, type(exc).__name__, exc_info=True)
    if isinstance(exc, LockAcquireTimeout):
        reason = f"Run is busy (another advance holds the run cursor); nothing was advanced, re-query and retry: {exc}"
    else:
        reason = f"Run cursor advanced concurrently; refusing to re-apply a stale result: {type(exc).__name__}: {exc}"
    return _mapping._materialize_decision(
        _cores.DecisionEnvelope(
            kind=DecisionKind.blocked,
            agent=ctx.agent,
            mission_slug=ctx.mission_slug,
            mission=ctx.mission_type,
            mission_state=ctx.current_step_id or "unknown",
            timestamp=ctx.now,
            reason=reason,
            progress=ctx.progress,
            origin=ctx.origin,
            run_id=ctx.run_ref.run_id,
            step_id=ctx.current_step_id,
        )
    )


def _dn_advance_engine(
    ctx: DecideNextContext,
    plan: Any,
    engine_emitter: Any,
    before_run_completed: Callable[[], None] | None = None,
) -> NextDecision | Decision:
    """Persist the advance by committing the previewed ``plan`` (the engine
    plans once; no second planning), else the engine's own ``next_step``.

    ``before_run_completed`` (the abort-only retrospective gate, #5884/FR-010)
    goes to whichever commit runs, so the gate runs -- under the engine's
    run-cursor lock -- before anything is appended on every terminal path
    (FR-009/FR-011, including the no-plan fallback). A refusal raises
    :class:`RetrospectiveGateRefused`, which propagates past this function
    untouched; nothing was written, so no capture, buffer or rollback exists.

    When the run moved past the plan (:class:`StaleAdvancePlan`) -- a peer
    advanced it since this caller evaluated its step (#5682) -- or the
    run-cursor lock cannot be acquired within its bounded wait
    (:class:`LockAcquireTimeout`, a busy run), the advance is REFUSED with a
    ``blocked`` Decision and a named reason (#5854), exactly as the composition
    path does. It is never re-planned through ``next_step``: re-applying
    ``success`` could complete a step this caller never ran."""
    if plan is None:
        return runtime_next_step(
            ctx.run_ref,
            agent_id=ctx.agent,
            result=ctx.result,
            emitter=engine_emitter,
            before_run_completed=before_run_completed,
        )
    try:
        return _engine_adapter.commit_advance(ctx.run_ref, plan, ctx.agent, engine_emitter, before_run_completed=before_run_completed)
    except (_engine_adapter.StaleAdvancePlan, LockAcquireTimeout) as exc:
        return _engine_advance_refused_decision(ctx, exc)


def _dn_decision_materialize(ctx: DecideNextContext) -> Decision:
    """Phase 4/4 of ``decide_next_via_runtime`` (FR-010) — advance via the
    runtime planner and materialize the terminal/step/query ``Decision``
    through WP07's Decision-builder. Always returns a ``Decision`` (never
    ``None``): this is the chain's terminal phase.

    The retrospective gate is the engine's abort-only ``before_run_completed``
    guard, passed to whichever commit runs (FR-009, FR-011): a refusal raises
    before anything is appended to ``run.events.jsonl`` or ``state.json``, so
    nothing is captured, buffered or rolled back. The default post-completion
    policy is best-effort and runs after the commit, once, on the transition
    into terminal only.
    """
    # Root discipline (FR-009): retrospective policy is a P-local governance
    # read for an owned mission.
    config_root = ctx.owned.owned_root if ctx.owned is not None else ctx.repo_root
    terminal_retrospective = _engine_adapter.TerminalRetrospective(
        config_root=config_root,
        mission_slug=ctx.mission_slug,
        feature_dir=ctx.feature_dir,
    )

    # T061 step 3: resolve a WP-iteration step's workspace BEFORE anything is
    # persisted; a failure propagates here with the run directory untouched.
    preview_plan, preresolved = _dn_preresolve_wp_workspace(ctx)
    preview_step_id = preview_plan.decision.step_id if preview_plan is not None else None

    # Decision-log emitter disposition (ADR 2026-09-06-2 (c)): the engine emits
    # into a buffer during the advance and we replay it into the
    # DecisionGitLog-wrapped ``ctx.emitter_for_engine`` only once the advance has
    # returned and the abort-only ``before_run_completed`` gate has passed, so
    # decision events are durably committed to the coordination branch in
    # original order. The buffer performs NO file capture/truncation/rollback
    # (FR-009/FR-010/FR-011): the gate raises before the completion write, and a
    # refused or engine-rejected advance discards the buffer, flushing nothing.
    buffer = _retrospective_seam._BufferingRuntimeEmitter()
    try:
        runtime_decision = _dn_advance_engine(
            ctx,
            preview_plan,
            buffer,
            terminal_retrospective.before_run_completed,
        )
    except _retrospective_seam.RetrospectiveGateRefused as refusal:
        buffer.discard()
        return _retrospective_gate_refused_decision(ctx, refusal)
    except Exception as exc:
        buffer.discard()
        return _mapping._materialize_decision(
            _cores.DecisionEnvelope(
                kind=DecisionKind.blocked,
                agent=ctx.agent,
                mission_slug=ctx.mission_slug,
                mission=ctx.mission_type,
                mission_state=ctx.current_step_id or "unknown",
                timestamp=ctx.now,
                reason=f"Runtime engine error: {exc}",
                progress=ctx.progress,
                origin=ctx.origin,
            )
        )

    # The engine path refused a stale / lock-contended advance (#5854): it
    # already returned the mapped ``blocked`` Decision. Discard the buffered
    # emits and surface it directly -- it is not a ``NextDecision`` to re-map,
    # and no completion occurred so the after-completion capture must not run.
    if isinstance(runtime_decision, Decision):
        buffer.discard()
        return runtime_decision

    # The advance landed (the abort-only ``before_run_completed`` gate did not
    # raise): replay the buffered emits into the decision-log wrap (ADR
    # 2026-09-06-2 (c)). This is a best-effort replay that runs AFTER the engine
    # released the run-cursor lock, so it is not atomic with the advance: a crash
    # between the engine write and this flush loses the buffered events, and
    # concurrent advances can interleave their replays out of order.
    buffer.flush(ctx.emitter_for_engine)

    # Run the best-effort, non-blocking post-completion capture once, on the
    # transition into terminal only. ``after_run_completed`` self-guards on
    # whether the terminal guard was reached, so it is a no-op on a
    # non-terminal advance.
    terminal_retrospective.after_run_completed()

    return _mapping._map_runtime_decision(
        runtime_decision,
        ctx.agent,
        ctx.mission_slug,
        ctx.mission_type,
        ctx.repo_root,
        ctx.feature_dir,
        ctx.now,
        ctx.progress,
        ctx.origin,
        owned=ctx.owned,
        # Reuse the pre-persist resolution only for the very step it was
        # computed for; any other outcome resolves normally in the mapper.
        wp_resolution=preresolved if runtime_decision.step_id == preview_step_id else None,
        status_read=ctx.status_read,
    )


def decide_next_via_runtime(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root: Path,
    *,
    owned: OwnedCheckout | None = None,
    analysis_currency: AnalysisCurrency | None = None,
) -> Decision:
    """Main entry point replacing old decide_next().

    A linear four-phase early-return chain over :class:`DecideNextContext`
    (FR-010): bootstrap builds the context (and may itself short-circuit —
    feature dir missing / run failed to start); dependency-gate,
    composition-dispatch, and decision-materialize each take ``ctx`` and
    return ``Decision | None``, the first non-``None`` short-circuiting.
    decision-materialize is the terminal phase and always resolves.

    Flow:
    0. Committed-authority pre-check (#2947, D13) — a merged mission
       (``mission_terminal_verdict`` is ``terminal``/``blocked_conflict``)
       short-circuits BEFORE workspace selection / run start, returning
       ``kind: terminal`` (no run created) or ``kind: blocked``. A ``"none"``
       verdict falls through unchanged (F5).
    1. Resolve mission_type from meta.json
    2. get_or_start_run() to obtain MissionRunRef
    3. Check if current step is a WP-iteration step
       a. If yes and WPs remain: skip runtime advance, build WP prompt, return step
       b. If yes and all WPs done: call next_step(result="success") to advance
    4. For non-WP steps: call next_step(run_ref, agent, result) directly
    5. Map NextDecision -> Decision (preserving JSON contract)
    """
    merged_short_circuit = _mapping._merged_mission_short_circuit(
        repo_root=repo_root,
        mission_slug=mission_slug,
        agent=agent,
        now=now_utc_iso(),
        terminal_kind=DecisionKind.terminal,
        owned=owned,
    )
    if merged_short_circuit is not None:
        return merged_short_circuit

    ctx, early_decision = _dn_bootstrap(
        agent,
        mission_slug,
        result,
        repo_root,
        owned=owned,
    )
    if early_decision is not None:
        return early_decision
    assert ctx is not None  # _dn_bootstrap always pairs a ctx with None (or vice versa)
    if analysis_currency is not None:
        ctx = dataclasses.replace(ctx, analysis_currency=analysis_currency)

    for phase in (_dn_finalized_board_override, _dn_dependency_gate, _dn_composition_dispatch, _dn_decision_materialize):
        decision = phase(ctx)
        if decision is not None:
            return _with_remediation(decision, ctx.remediation)

    raise AssertionError(  # pragma: no cover — decision-materialize always resolves
        "decide_next_via_runtime: no phase produced a Decision"
    )


# ---------------------------------------------------------------------------
# Public surface (FR-007 / #2531 WP03). Governs ``from runtime_bridge import *``
# ONLY. It lists the 8 public names; seam-owned private names are not
# re-exported here.
# ---------------------------------------------------------------------------
__all__ = [
    "DecisionGitLogUnavailable",
    "MissionNotFoundError",
    "QueryModeValidationError",
    "answer_decision_via_runtime",
    "build_operational_context_for_claim",
    "decide_next_via_runtime",
    "get_or_start_run",
    "query_current_state",
    "read_runtime_acceptance_facts",
]
