"""Narrow I/O ports for ``runtime.next.runtime_bridge`` (IC-04, #2531 WP05).

**Sole home of the narrow, near-mechanical I/O ports** IC-04 identifies: the
``feature-runs.json`` tracked-mission-to-run index (``load_feature_runs`` /
``save_feature_runs``), mission-runtime template/pack discovery, run
lifecycle (start / lookup), and the OperationalContext (OC) builder cluster.
Also hosts the port-shaped addition this WP introduced:

- ``gather_artifact_presence`` (T018, FR-009) — the fact-gathering counterpart
  of the guard inversion WP06 completes. It reads the SAME filesystem /
  status / bulk-edit / requirement-mapping facts ``_check_cli_guards``
  (still defined on ``runtime_bridge``, unmoved by this WP) /
  ``_check_composed_action_guard`` (moved to ``runtime_bridge_composition``
  by #2531 WP08; the bridge keeps no forwarder for it) read today, packaged as an
  :class:`ArtifactPresenceSnapshot`, so a future pure ``evaluate_guards``
  (WP06) can decide pass/fail without doing I/O itself. This function
  GATHERS ONLY — it makes no pass/fail decisions, and nothing in the current
  production call graph invokes it yet (wiring it in is WP06's job).

``resolve_commit_target`` (T019) -- the pure commit-target selection lifted out
of ``_wrap_with_decision_git_log`` -- lives with its only caller in
``runtime_bridge_decision_log`` (#2560), which keeps this module free of any
dependency on it.

This module owns the names it defines. Callers inside ``src/runtime/next/``
look a seam-owned name up on this module (``runtime_bridge`` does so through
its ``_io_seam`` alias); a seam calls its own functions directly. The bridge
keeps no forwarder for any of them. Three names are public and reached from
outside the package, so the bridge re-exports them as the very same objects
(``from runtime.next.runtime_bridge_io import get_or_start_run,
build_operational_context_for_claim, read_runtime_acceptance_facts``): CLI modules look them up on the
bridge. A test replaces a seam-owned function by patching THIS module; a patch
on the bridge's re-export intercepts only the callers that look the name up
on the bridge.

``_feature_runs_path`` / ``save_feature_runs`` and the handful of helpers
nothing patches are plain internal helpers.

This module never reads a name off ``runtime_bridge`` (#2560): the guard facts
``gather_artifact_presence`` needs (``_has_raw_dependencies_field``,
``_check_requirement_mapping_ready``, ``_check_bare_prose_requirements_ready``,
``_occurrence_gate_failures``) are owned by ``runtime_bridge_guards`` and
``_resolve_runtime_feature_dir`` by ``runtime_bridge_identity``; both sit below
this module and are imported at the top level.
Names owned by ``runtime_bridge_composition`` (``_resolve_step_agent_profile``,
``_count_source_documented_events``, ``_publication_approved``,
``_has_generated_docs``) are looked up on the composition seam through a
deferred import, because composition imports this module at top level.
"""

from __future__ import annotations

import logging
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from kernel.clock import UTC, datetime, parse_iso
from kernel.tree_removal import remove_tool_owned_tree
from mission_runtime import (
    ActionContextError,
    MissionArtifactKind,
    MissionSelectorAmbiguous,
    OwnedCheckout,
    PlacementSeam,
    StatusReadPathNotFound,
    kind_for_mission_file,
    placement_seam,
)
from runtime.next._internal_runtime import (
    MissionPolicySnapshot,
    MissionRunRef,
    NullEmitter,
    start_mission_run,
)
from runtime.next.mission_definition import (
    FROZEN_DEFINITION_DIRNAME,
    MissionDefinition,
    MissionDefinitionNotFoundError,
    frozen_definition,
    present_patterns,
)
from runtime.next._internal_runtime.schema import (
    MissionRuntimeError,
    MissionTemplate,
    load_mission_template_file,
)
from runtime.next import run_index
from runtime.next import runtime_bridge_guards as _guards
from runtime.next import runtime_bridge_identity as _identity
from runtime.next.decision import AnalysisCurrency
from runtime.next.runtime_bridge_cores import (
    ANALYSIS_CURRENCY_FACT,
    ANALYZE_STEP_ID,
    TASKS_ARTIFACT,
    TASKS_INDEX_ARTIFACT,
)
from runtime.next.run_index import FEATURE_RUNS_FILENAME
from runtime.next.run_index import RunDirOutsideRepoError as RunDirOutsideRepoError  # re-export
from kernel.mission_runtime_shape import step_ids_declare_wp_iteration
from specify_cli.status import CanonicalStatusNotFoundError, Lane, get_wp_lane
from specify_cli.status import MERGE_ACTOR

if TYPE_CHECKING:
    from runtime.invocation_context import OperationalContext as OperationalContextT
    from runtime.next.board_status import BoardStatus

# Local literal duplicates of runtime_bridge's module constants — avoids a
# circular top-level import back into runtime_bridge for four small string
# literals (``runtime_bridge`` imports THIS module at its own top level).
# Mirrors the "small local constant, no cross-module coupling" convention
# already used by the WP03/WP04 seams for their own leaf constants.
KITTIFY_DIR = ".kittify"
# Single-homed in ``run_index`` (the RunIndex port owns the literal); aliased
# here so this module's diagnostics/paths keep their existing names.
_FEATURE_RUNS_FILE = FEATURE_RUNS_FILENAME
STATE_FILE = "state.json"

# WP06 (FR-010/FR-011, IC-06): named diagnostics for Walk B's previously
# swallowed template-load and sidecar-co-presence failures. A real
# ``logging.Logger`` -- not ``warnings.warn`` -- because ``warnings.warn``
# deduplicates per call site by default: a long-running process (`spec-kitty
# next` driving many mission resolutions) would see an identical malformed
# org-tier fixture warned about once, then silently lose the signal on every
# later resolution of the same broken file. ``logging.warning`` fires every
# time, matching the always-visible behavior Walk A's `DiscoveryWarning`
# channel already gives operators.
_logger = logging.getLogger(__name__)


class _FeatureRunEntry(TypedDict, total=False):
    """Shape of one ``feature-runs.json`` index entry.

    ``run_id`` / ``run_dir`` are always real strings once persisted (the
    ``Path(entry["run_dir"])`` / ``_build_run_ref(run_id=..., run_dir=...)``
    call sites below rely on that); ``mission_id`` is genuinely ``str | None``
    because :func:`_resolve_mission_ulid` (fail-closed) returns ``None`` when
    no ULID is declared yet.
    """

    run_id: str
    run_dir: str
    mission_type: str
    mission_key: str
    mission_id: str | None
    mission_slug: str


class RunIdentityMigrationRequired(MissionRuntimeError):
    """A legacy run has no identity proving that it belongs to this mission."""

    error_code = "RUN_IDENTITY_MIGRATION_REQUIRED"


class RunStateMissing(MissionRuntimeError):
    """A live ``feature-runs.json`` entry points at a run whose ``state.json`` is gone.

    FR-016 (mission fsm-write-path-integrity-01M1TZV6, WP05): resolving such an
    entry used to fall through to "start a new run", silently orphaning the
    run's journal and cursor history. It is now loud and structured so the
    operator can repair the index or the run directory deliberately.
    """

    error_code = "RUN_STATE_MISSING"

    def __init__(self, *, mission_id: str | None, mission_slug: str, run_id: str, run_dir: Path) -> None:
        self.mission_id = mission_id
        self.mission_slug = mission_slug
        self.run_id = run_id
        self.run_dir = run_dir
        super().__init__(
            f"Run {run_id!r} for mission {mission_slug!r} (mission_id={mission_id!r}) is indexed in "
            f"{_FEATURE_RUNS_FILE} but {run_dir / STATE_FILE} is missing. Restore the run directory "
            f"or remove the stale index entry (`spec-kitty doctor`); the run will not be silently restarted."
        )

    def to_dict(self) -> dict[str, Any]:
        # Local annotation re-narrows the specify_cli.* base's result from Any
        # (follow_imports = "skip" mypy override for the runtime layer).
        payload: dict[str, Any] = super().to_dict()
        payload.update(
            {
                "mission_id": self.mission_id,
                "mission_slug": self.mission_slug,
                "run_id": self.run_id,
                "run_dir": str(self.run_dir),
            }
        )
        return payload


# ---------------------------------------------------------------------------
# Feature -> Run index (T017)
# ---------------------------------------------------------------------------


def _feature_runs_path(repo_root: Path) -> Path:
    """Untracked helper (no test binds this name) — repo_root -> index path.

    Delegates to the RunIndex port so the path is constructed in exactly one place.
    """
    return run_index.feature_runs_path(repo_root)


# WP05 / FR-016 / C-003: the index is keyed by the canonical ULID ``mission_id``
# (083 identity model). A mission with no ``mission_id`` yet is keyed under the
# ``legacy-<slug>`` precedent already used for the transactional status lock
# (``coordination/status_transition.py``). The bare slug is NEVER a key any more
# (decision ``01M1V8J842E7CJR6MGZ0MW3DQF``; ``design-notes/WP05-run-state.md``).
_LEGACY_RUN_KEY_PREFIX = "legacy-"


def run_index_key(mission_slug: str, mission_id: str | None) -> str:
    """Return the canonical ``feature-runs.json`` key for a mission."""
    if mission_id:
        return mission_id
    return f"{_LEGACY_RUN_KEY_PREFIX}{mission_slug}"


def _canonicalize_run_index(
    index: dict[str, _FeatureRunEntry],
) -> tuple[dict[str, _FeatureRunEntry], bool]:
    """Rekey pre-WP05 slug-keyed entries under their canonical key (Q9: in-place, on touch).

    Idempotent and lossless: an entry already under its canonical key is left
    alone, and an entry whose canonical slot is already occupied stays where it
    is rather than overwriting the occupant. The second element reports whether
    anything moved, so callers persist only when there is something to persist.
    """
    rekeyed: dict[str, _FeatureRunEntry] = {}
    changed = False
    for key, entry in index.items():
        slug = entry.get("mission_slug") or key
        canonical = run_index_key(slug, entry.get("mission_id"))
        target = key if canonical == key or canonical in index or canonical in rekeyed else canonical
        if target != key:
            entry = {**entry, "mission_slug": slug}
            changed = True
        rekeyed[target] = entry
    return rekeyed, changed


def _load_run_index(repo_root: Path) -> tuple[dict[str, _FeatureRunEntry], bool]:
    """Load the index through the canonical view; report whether it needed rekeying."""

    return _canonicalize_run_index(load_feature_runs(_feature_runs_path(repo_root)))


def _is_unbound_run_of(candidate: _FeatureRunEntry, mission_slug: str) -> bool:
    """The ONE predicate for "this slug's unbound legacy run": no ``mission_id``
    AND an explicit ``mission_slug`` equal to the slug. An entry that does not
    name its slug is never presumed to be this mission's (it could be a foreign
    pre-identity, slug-keyed entry). Shared by the migration guard and adoption."""
    return not candidate.get("mission_id") and candidate.get("mission_slug") == mission_slug


def _entry_for_mission(index: dict[str, _FeatureRunEntry], *, mission_slug: str, mission_id: str | None) -> _FeatureRunEntry | None:
    """Resolve identity without treating an unbound legacy run as absent.

    Identity backfill updates mission metadata, not the runtime index. A
    no-ID entry cannot distinguish that upgrade from reuse of the same slug,
    so require explicit ownership repair instead of restarting or adopting it.
    """
    entry = index.get(run_index_key(mission_slug, mission_id))
    if entry is None and mission_id:
        for candidate in index.values():
            if _is_unbound_run_of(candidate, mission_slug):
                raise RunIdentityMigrationRequired(
                    f"Legacy run {candidate['run_id']!r} for mission {mission_slug!r} has no mission_id, "
                    f"but mission metadata now identifies {mission_id!r}. Verify ownership before resuming: "
                    f"in .kittify/runtime/{_FEATURE_RUNS_FILE}, move the verified run entry to key "
                    f"{mission_id!r} and set its mission_id to that value. If it belongs to a different "
                    "mission, preserve it under that mission's verified identity. No new run was started."
                )
    return entry


def _run_mission_id(mission_slug: str, repo_root: Path, owned: OwnedCheckout | None) -> str | None:
    """The canonical ``mission_id`` a run is keyed by.

    For an owned call it is read from the VALIDATED fact's own mission dir on
    P: the identity seam folds a worktree root to the main checkout, so
    ``_resolve_mission_ulid(slug, P)`` would read R -- where a stale copy of
    the mission (possibly a different mission's, FR-007) must never be
    consulted. Non-owned callers keep the identity SSOT unchanged."""
    if owned is not None:
        from specify_cli.mission_metadata import resolve_mission_identity  # noqa: PLC0415

        owned_mission_id: str | None = resolve_mission_identity(owned.mission_dir).mission_id
        return owned_mission_id
    return _identity._resolve_mission_ulid(mission_slug, repo_root)


def _adopt_verified_unbound_run(index: dict[str, _FeatureRunEntry], *, mission_slug: str, mission_id: str | None) -> bool:
    """Re-key the slug's unbound (legacy, ``mission_id``-less) run under the
    fact-verified ``mission_id``; ``True`` when the index changed.

    :class:`RunIdentityMigrationRequired` asks for a human to verify ownership
    before an unbound run is resumed. A validated ``OwnedCheckout`` IS that
    verification -- it proves the slug <-> ``mission_id`` <-> P binding, and
    the run store it lives in is P's own -- so an owned call adopts the run
    instead of wedging on it. Never invoked without a fact."""
    if not mission_id:
        return False
    key = run_index_key(mission_slug, mission_id)
    if key in index:
        return False
    for legacy_key, entry in list(index.items()):
        if _is_unbound_run_of(entry, mission_slug):
            del index[legacy_key]
            index[key] = {**entry, "mission_id": mission_id, "mission_slug": mission_slug}
            return True
    return False


def _require_run_state(entry: _FeatureRunEntry, *, mission_slug: str, mission_id: str | None, repo_root: Path) -> Path:
    """Return the entry's ABSOLUTE run directory, resolving the stored token against
    the INVOKING ``repo_root`` (containment-checked), or raise
    :class:`RunStateMissing` when its cursor is gone.

    A run_dir that resolves outside ``repo_root`` raises
    :class:`RunDirOutsideRepoError` (the #5390 copy/move containment refusal) via
    :func:`run_index.resolve_run_dir` — a nonportable reference is never followed.
    """
    run_dir = run_index.resolve_run_dir(entry["run_dir"], repo_root)
    if not (run_dir / STATE_FILE).exists():
        raise RunStateMissing(
            mission_id=mission_id,
            mission_slug=mission_slug,
            run_id=entry["run_id"],
            run_dir=run_dir,
        )
    return run_dir


def load_feature_runs(path: Path) -> dict[str, _FeatureRunEntry]:
    """Textbook narrow port: read the feature->run index JSON file at ``path``.

    ``data-model.md`` §Ports names this the canonical path-based port
    signature; callers that hold a ``repo_root`` resolve the path with
    :func:`_feature_runs_path` first. See :class:`_FeatureRunEntry` for why
    ``mission_id`` alone is ``str | None``.

    Thin delegate over the RunIndex port's sole file reader (the port owns the
    only open site); kept under this name so a test can patch
    ``runtime_bridge_io.load_feature_runs``.
    """
    loaded: dict[str, _FeatureRunEntry] = run_index.read_index_file(path)
    return loaded


def save_feature_runs(path: Path, index: dict[str, _FeatureRunEntry]) -> None:
    """Textbook narrow port: durably persist the feature->run index JSON file.

    Thin delegate over the RunIndex port's raw writer. NOTE: this raw path does
    NOT tokenize ``run_dir``; index writes on the ``get_or_start_run`` path go
    through :func:`run_index.save_index` (which tokenizes + locks). Retained for
    any external caller and for test symmetry.
    """
    run_index.write_index_file(path, index)


def _mission_key_for_run_ref(run_ref: MissionRunRef, default: str) -> str:
    """Read the mission key from either runtime field name."""
    mission_key = getattr(run_ref, "mission_key", None)
    if isinstance(mission_key, str) and mission_key.strip():
        return mission_key
    mission_type = getattr(run_ref, "mission_type", None)
    if isinstance(mission_type, str) and mission_type.strip():
        return mission_type
    return default


def _build_run_ref(
    *,
    run_id: str,
    run_dir: str,
    mission_type: str,
    run_ref_cls: Callable[..., MissionRunRef] = MissionRunRef,
) -> MissionRunRef:
    """Construct MissionRunRef across runtime versions.

    ``run_ref_cls`` defaults to this module's own :class:`MissionRunRef` import.
    The default is bound when the function is defined, so patching
    ``runtime_bridge_io.MissionRunRef`` afterwards is never seen here: a test
    that wants a substitute class passes it as ``run_ref_cls=`` explicitly.

    Typed as ``Callable[..., MissionRunRef]`` rather than ``type[MissionRunRef]``
    deliberately: the ``except TypeError`` fallback below calls it with a
    ``mission_type=`` keyword that the *current* ``MissionRunRef`` field
    (``mission_key``) does not accept — that branch exists for legacy/fake
    run-ref constructors from other runtime versions (pinned by
    ``test_build_run_ref_falls_back_when_runtime_uses_mission_type``), so
    pinning the parameter to the exact present-day field shape would make
    mypy correctly reject a call this function must support duck-typed.
    """
    try:
        return run_ref_cls(
            run_id=run_id,
            run_dir=run_dir,
            mission_key=mission_type,
        )
    except TypeError:
        return run_ref_cls(
            run_id=run_id,
            run_dir=run_dir,
            mission_type=mission_type,
        )


# ---------------------------------------------------------------------------
# Run lifecycle (T017: start / lookup)
# ---------------------------------------------------------------------------


def _existing_run_ref(
    mission_slug: str,
    repo_root: Path,
    mission_type: str,
    *,
    owned: OwnedCheckout | None = None,
) -> MissionRunRef | None:
    """Return an existing run without creating a new one.

    Read-only: the canonical (rekeyed) view of the index is computed in
    memory and never persisted here, so query mode stays non-mutating for
    ``feature-runs.json``. A live entry with a missing cursor raises
    :class:`RunStateMissing` (FR-016) rather than masquerading as "no run".
    """

    mission_id = _run_mission_id(mission_slug, repo_root, owned)
    index, _rekeyed = _load_run_index(repo_root)
    if owned is not None:
        _adopt_verified_unbound_run(index, mission_slug=mission_slug, mission_id=mission_id)  # in memory only: query mode never persists
    entry = _entry_for_mission(index, mission_slug=mission_slug, mission_id=mission_id)
    if entry is None:
        return None
    run_dir = _require_run_state(entry, mission_slug=mission_slug, mission_id=mission_id, repo_root=repo_root)

    stored_mission_type = entry.get("mission_type") or entry.get("mission_key") or mission_type
    return _build_run_ref(
        run_id=entry["run_id"],
        run_dir=str(run_dir),
        mission_type=stored_mission_type,
    )


def _start_ephemeral_query_run(
    mission_slug: str,
    repo_root: Path,
    owned: OwnedCheckout | None = None,
) -> tuple[MissionRunRef, Path]:
    """Start a fresh query-only run outside the repository.

    This keeps fresh query mode non-mutating for the project working tree and
    `.kittify/runtime/feature-runs.json` while still using the runtime's own
    snapshot/bootstrap behavior. The temp run store is cleaned up if any
    bootstrap step raises so we never leak directories on failure paths.
    """

    template, template_path = _recorded_run_template(mission_slug, repo_root, owned)
    run_store = Path(tempfile.mkdtemp(prefix="spec-kitty-query-run-"))
    try:
        run_ref = start_mission_run(
            template,
            template_path,
            inputs={"mission_slug": mission_slug},
            policy_snapshot=MissionPolicySnapshot(),
            run_store=run_store,
            emitter=NullEmitter(),
        )
    except Exception:
        remove_tool_owned_tree(run_store, tool_root=run_store, reason="run store of a failed run start", best_effort=True)
        raise
    return run_ref, run_store


def _run_ref_for_entry(
    entry: _FeatureRunEntry,
    *,
    mission_slug: str,
    mission_id: str | None,
    mission_type: str,
    repo_root: Path,
) -> MissionRunRef:
    """Build a :class:`MissionRunRef` from a live index entry.

    The cursor is verified and the stored ``run_dir`` token is resolved to an
    ABSOLUTE, containment-checked path against ``repo_root`` (adversarial review
    C1: consumers always see an absolute ``run_ref.run_dir``)."""

    run_dir = _require_run_state(entry, mission_slug=mission_slug, mission_id=mission_id, repo_root=repo_root)
    stored_mission_type = entry.get("mission_type") or entry.get("mission_key") or mission_type
    return _build_run_ref(run_id=entry["run_id"], run_dir=str(run_dir), mission_type=stored_mission_type)


def _recorded_run_template(mission_slug: str, repo_root: Path, owned: OwnedCheckout | None = None) -> tuple[MissionTemplate, str]:
    """The run template of ``mission_slug``'s recorded definition, and where it came from.

    A Mission runs only from the definition recorded in it at create (FR-003); a
    Mission that recorded none is refused, never resolved from anywhere else.
    """
    feature_dir = _definition_home(repo_root, mission_slug, owned)
    definition = frozen_definition(feature_dir)
    if definition is None:
        raise MissionDefinitionNotFoundError(
            f"Mission {mission_slug!r} records no mission-type definition ({feature_dir / FROZEN_DEFINITION_DIRNAME} is absent); it cannot be run."
        )
    return definition.to_template(), f"{feature_dir / FROZEN_DEFINITION_DIRNAME}#{definition.digest}"


def _definition_home(repo_root: Path, mission_slug: str, owned: OwnedCheckout | None = None) -> Path:
    """The directory holding ``mission_slug``'s recorded definition: its PRIMARY metadata home.

    The definition is recorded beside ``meta.json`` at create, so a coordination
    topology reads it from the planning surface, not from the status surface.
    """
    return placement_seam(repo_root, mission_slug, owned=owned).read_dir(MissionArtifactKind.PRIMARY_METADATA)


def _recorded_definition(feature_dir: Path) -> MissionDefinition | None:
    """The definition ``feature_dir``'s Mission was created with, if any."""
    return frozen_definition(feature_dir)


def _start_new_run(
    mission_slug: str,
    repo_root: Path,
    emitter: Any | None,
    owned: OwnedCheckout | None = None,
) -> MissionRunRef:
    """Start a fresh run in the repo-local run store (no index write here)."""

    template, template_path = _recorded_run_template(mission_slug, repo_root, owned)
    return start_mission_run(
        template,
        template_path,
        inputs={"mission_slug": mission_slug},
        policy_snapshot=MissionPolicySnapshot(),
        run_store=run_index.runs_root(repo_root),
        emitter=emitter or NullEmitter(),
    )


def get_or_start_run(
    mission_slug: str,
    repo_root: Path,
    mission_type: str,
    *,
    emitter: Any | None = None,
    owned: OwnedCheckout | None = None,
) -> MissionRunRef:
    """Load existing run or start a new one, through the locked RunIndex port.

    Run mapping stored in .kittify/runtime/feature-runs.json, keyed by the
    canonical ``mission_id`` (``legacy-<slug>`` for a mission without one):
    { "01HULID...": { "run_id": "abc", "run_dir": "<repo-relative token>", ... } }

    The index's single writer. ``run_dir`` is persisted as a repo-relative token
    resolved against the INVOKING ``repo_root`` at read time (#5390: a copied or
    moved project uses its OWN runtime, never the original's). Every read-modify-
    write is serialized under the index lock, re-reading and merging inside the
    lock so concurrent starts of distinct missions never lose each other's
    registration (#5389); a pre-WP05 slug-keyed index is rekeyed in place on the
    first touch (Q9). A live entry whose ``state.json`` is gone raises
    :class:`RunStateMissing`; a ``run_dir`` outside the invoking repo raises
    :class:`RunDirOutsideRepoError` — neither is silently replaced by a fresh run.
    """

    resolved_mission_id = _run_mission_id(mission_slug, repo_root, owned)
    index_key = run_index_key(mission_slug, resolved_mission_id)

    # Phase 1 — reuse an existing run under the lock (fresh, merge-safe view).
    with run_index.index_lock(repo_root):
        index, rekeyed = _load_run_index(repo_root)
        if owned is not None:
            rekeyed = _adopt_verified_unbound_run(index, mission_slug=mission_slug, mission_id=resolved_mission_id) or rekeyed
        entry = _entry_for_mission(index, mission_slug=mission_slug, mission_id=resolved_mission_id)
        if entry is not None:
            run_ref = _run_ref_for_entry(entry, mission_slug=mission_slug, mission_id=resolved_mission_id, mission_type=mission_type, repo_root=repo_root)
            if rekeyed:
                run_index.save_index(repo_root, index)
            return run_ref

    # Phase 2 — start a new run OUTSIDE the lock (unique run_id; slow template /
    # bootstrap I/O must not hold the lock — adversarial review C3 / NFR-002).
    run_ref = _start_new_run(mission_slug, repo_root, emitter, owned)

    # Phase 3 — commit under the lock, re-reading fresh and re-checking the mission
    # still absent. A same-mission racer that won reuses its entry; our just-started
    # run is the orphan and is removed (adversarial review C3).
    with run_index.index_lock(repo_root):
        index, _rekeyed = _load_run_index(repo_root)
        if owned is not None:
            _adopt_verified_unbound_run(index, mission_slug=mission_slug, mission_id=resolved_mission_id)
        existing = _entry_for_mission(index, mission_slug=mission_slug, mission_id=resolved_mission_id)
        if existing is not None:
            # We lost a same-mission race. Remove our just-started orphan FIRST so
            # it is cleaned even if resolving the winner raises (e.g. the winner's
            # cursor is missing / out-of-repo), then reuse the winner's run.
            orphan_dir = Path(run_ref.run_dir)
            remove_tool_owned_tree(orphan_dir, tool_root=orphan_dir, reason="orphan run of a lost same-mission race", best_effort=True)
            return _run_ref_for_entry(existing, mission_slug=mission_slug, mission_id=resolved_mission_id, mission_type=mission_type, repo_root=repo_root)
        resolved_mission_type = _mission_key_for_run_ref(run_ref, mission_type)
        index[index_key] = {
            "run_id": run_ref.run_id,
            "run_dir": run_ref.run_dir,
            "mission_type": resolved_mission_type,
            "mission_key": resolved_mission_type,
            "mission_id": resolved_mission_id,
            "mission_slug": mission_slug,
        }
        run_index.save_index(repo_root, index)

    return run_ref


# ---------------------------------------------------------------------------
# OperationalContext wiring (T017; FR-017, NFR-004)
# ---------------------------------------------------------------------------


def _resolve_run_dir_for_mission(repo_root: Path, mission_slug: str) -> Path | None:
    """Return the persisted run directory for ``mission_slug``, read-only.

    Looks the run up in the durable ``feature-runs.json`` index without
    starting a new run (unlike :func:`get_or_start_run`). Returns ``None`` when
    no run has been recorded yet. This keeps OC construction at the claim sites
    free of any run-start side effect (NFR-004). The canonical (rekeyed) view
    is computed in memory only; nothing is persisted here.
    """
    mission_id = _identity._resolve_mission_ulid(mission_slug, repo_root)
    index, _rekeyed = _load_run_index(repo_root)
    entry = _entry_for_mission(index, mission_slug=mission_slug, mission_id=mission_id)
    if not entry:
        return None
    run_dir_raw = entry.get("run_dir")
    if not run_dir_raw:
        return None
    # Resolve the stored token against the INVOKING repo root (containment-checked);
    # a run_dir outside the repo raises RunDirOutsideRepoError rather than being followed.
    return run_index.resolve_run_dir(run_dir_raw, repo_root)


@dataclass(frozen=True)
class RuntimeAcceptanceFacts:
    """Read-only facts from a mission's existing run and frozen workflow."""

    mission_family: str
    wp_driven: bool
    step_ids: tuple[str, ...]
    completed_step_ids: tuple[str, ...]
    issued_step_id: str | None
    blocked_reason: str | None
    pending_decision_ids: tuple[str, ...]


def read_runtime_acceptance_facts(repo_root: Path, mission_slug: str) -> RuntimeAcceptanceFacts | None:
    """Never start, advance or repair a run while gathering acceptance facts."""
    from kernel.content_digest import sha256_digest
    from runtime.next import runtime_bridge_engine as engine

    run_dir = _resolve_run_dir_for_mission(repo_root, mission_slug)
    if run_dir is None:
        return None
    snapshot = engine._read_snapshot(run_dir)
    bound_slug = snapshot.mission_slug or snapshot.inputs.get("mission_slug")
    if bound_slug != mission_slug or snapshot.run_id != run_dir.name:
        raise MissionRuntimeError("Runtime snapshot does not belong to the requested mission/run")
    frozen_bytes = (run_dir / "mission_template_frozen.yaml").read_bytes()
    if sha256_digest(frozen_bytes).removeprefix("sha256:") != snapshot.template_hash:
        raise MissionRuntimeError("Frozen runtime template does not match its recorded hash")
    template = engine._load_frozen_template(run_dir)
    if template.mission.key != snapshot.mission_key:
        raise MissionRuntimeError("Frozen runtime type does not match its recorded run")
    step_ids = tuple(step.id for step in template.steps)
    return RuntimeAcceptanceFacts(
        mission_family=snapshot.mission_key,
        wp_driven=step_ids_declare_wp_iteration(step_ids),
        step_ids=step_ids,
        completed_step_ids=tuple(snapshot.completed_steps),
        issued_step_id=snapshot.issued_step_id,
        blocked_reason=snapshot.blocked_reason,
        pending_decision_ids=tuple(snapshot.pending_decisions),
    )


def mission_accepted_at(primary_metadata_dir: Path) -> str | None:
    """The ``accepted_at`` a Mission's ``meta.json`` records, or ``None`` (FR-002, IC-01).

    Read through ``load_meta_or_empty``, which never raises: a missing or malformed
    ``meta.json`` reads as not accepted. A non-string or empty value is not an acceptance.
    """
    from specify_cli.mission_metadata import load_meta_or_empty

    accepted_at = load_meta_or_empty(primary_metadata_dir).get("accepted_at")
    return accepted_at if isinstance(accepted_at, str) and accepted_at else None


def parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp to an aware datetime, or ``None`` when absent or unparsable.

    Goes through ``kernel.clock.parse_iso`` (the clock door). A naive timestamp is read as
    UTC, so naive and offset-bearing values compare safely.
    """
    if not value:
        return None
    try:
        parsed = parse_iso(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def acceptance_is_fresh(accepted_at: str | None, latest_transition_at: str | None) -> bool:
    """True iff the acceptance is newer than the board's latest WP transition (FR-002).

    - A missing or unparsable ``accepted_at`` is not an acceptance.
    - A missing ``latest_transition_at`` (a board with no recorded transition) counts as fresh.
    - An unparsable ``latest_transition_at``, or an acceptance at or before it, is not fresh:
      the verdict fails toward ``AWAITING_ACCEPTANCE``, never toward a wrong ``terminal``.
    """
    accepted = parse_iso_timestamp(accepted_at)
    if accepted is None:
        return False
    if latest_transition_at is None:
        return True
    latest = parse_iso_timestamp(latest_transition_at)
    return latest is not None and accepted > latest


def board_latest_transition_at(board: BoardStatus | None) -> str | None:
    """The newest WP transition timestamp of a board snapshot, or ``None`` when it has none (FR-002).

    Reads each reduced WP state's ``last_transition_at`` from the board the status door
    already returned (no second read). Timestamps are compared as parsed datetimes, never as
    strings, so offset-bearing values order correctly. An unparsable timestamp is returned
    as-is, so the freshness verdict fails closed on it instead of ignoring the transition.

    A WP whose latest transition is consolidation's own ``done`` bookkeeping (system actor
    :data:`~specify_cli.status.actor.MERGE_ACTOR`) is skipped: that write lands after
    ``accepted_at`` and before the landing is recorded, and is no new work to accept. The
    snapshot keeps only the latest transition per WP, so that WP's earlier one is not read.
    """
    if board is None:
        return None
    newest: tuple[datetime, str] | None = None
    for state in board.wp_states.values():
        raw = state.get("last_transition_at")
        if not isinstance(raw, str) or not raw:
            continue
        if state.get("lane") == str(Lane.DONE) and state.get("actor") == MERGE_ACTOR:
            continue
        parsed = parse_iso_timestamp(raw)
        if parsed is None:
            return raw
        if newest is None or parsed > newest[0]:
            newest = (parsed, raw)
    return newest[1] if newest is not None else None


def build_operational_context_for_claim(
    *,
    wp_id: str,
    actor: str | None,
    active_model: str | None,
    active_role: str | None,
    current_activity: str = "implement",
    active_profile: str | None = None,
) -> OperationalContextT:
    """Build the ``OperationalContext`` of a WP claim from what the caller states.

    Shared by the two claim entry points (``implement`` and ``agent action
    implement``) so OC construction is not forked between them. A profile is the
    one the caller names, as stated: Core resolves no profile and derives no tech
    stack from one (no profile repository exists without a provider). Read-only:
    no worktree allocation and no status event (NFR-004).
    """
    from runtime.invocation_context import build_operational_context  # noqa: PLC0415

    return build_operational_context(
        active_model=active_model,
        active_profile=active_profile,
        active_role=active_role or actor,
        current_activity=current_activity or wp_id,
    )


def _build_operational_context_for_decision(
    *,
    agent: str,
    step_id: str | None,
    mission_state: str | None = None,
) -> OperationalContextT:
    """Build the ``OperationalContext`` of the ``next`` decision boundary.

    The agent is the model and role; the issued step (or the Mission state) is the
    current activity. Read-only; no side effects (NFR-004).
    """
    from runtime.invocation_context import build_operational_context  # noqa: PLC0415

    return build_operational_context(
        active_model=agent,
        active_role=agent,
        current_activity=step_id or mission_state,
    )


# ---------------------------------------------------------------------------
# T018 — gather_artifact_presence fact-port (FR-009)
# ---------------------------------------------------------------------------


def _presence_filenames_for(homes: _ArtifactPresenceHomes) -> frozenset[str]:
    """The artifact path patterns the Mission's recorded definition expects (FR-003).

    The definition recorded in the Mission at create is the only vocabulary: no
    manifest is looked up by mission-type name. A Mission that recorded no
    definition expects nothing here.
    """
    definition = homes.definition()
    return definition.artifact_patterns() if definition is not None else frozenset()


@dataclass(frozen=True)
class ArtifactPresenceSnapshot:
    """FR-009 guard fact-port output (data-model.md §ArtifactPresenceSnapshot).

    A plain, I/O-free value object carrying the filesystem/status facts the
    CLI-level guards (``_check_cli_guards``, still defined on
    ``runtime_bridge``; ``_check_composed_action_guard``, moved to
    ``runtime_bridge_composition`` by #2531 WP08; the bridge keeps no
    forwarder for it) read today, gathered
    ONCE by :func:`gather_artifact_presence` so the pure
    ``runtime_bridge_cores.evaluate_guards(snapshot)`` (WP06) can decide
    pass/fail without doing I/O itself.

    ``wp_advance_ready`` (WP06, T022) is deliberately NOT populated by
    :func:`gather_artifact_presence` — it defaults to ``None`` here and is
    set by ``_check_cli_guards`` (and ``_check_composed_action_guard``) from
    ``runtime_bridge_guards._should_advance_wp_step`` for ``step_id``/``action``
    in ``{"implement", "review"}`` via
    ``dataclasses.replace(snapshot, wp_advance_ready=...)``, so this port's
    already-green ``tests/runtime/test_bridge_io.py`` (which does not stub
    ``_should_advance_wp_step``) stays intact.

    ``blocking_artifact_names`` (WP01, FR-001/FR-002/FR-006, #3704 Part 1)
    IS populated by :func:`gather_artifact_presence` — ``None`` when no
    expected-artifacts manifest is reachable for ``mission_family`` at any
    tier, or a real (possibly empty) ``frozenset`` naming the blocking
    artifacts for ``step_id`` when a manifest was resolved. Consumed by
    ``runtime_bridge_cores.evaluate_guards_strict`` for its dispatch-miss
    branch. This WP populates the field via a **minimal test-only stub**
    that only distinguishes "no manifest" from "manifest present" — WP02
    replaces the stub with real org-tier-aware resolution; the default of
    ``None`` keeps every existing construction call site (including test
    fixtures) compiling unchanged.
    """

    present_artifacts: frozenset[str]
    status_facts: Mapping[str, Any]
    mission_family: str
    step_id: str
    legacy_step_id: str | None = None
    wp_advance_ready: bool | None = None
    blocking_artifact_names: frozenset[str] | None = None
    # Plain fact (never read from disk by the cores leaf): the run's DAG declares ``implement``.
    wp_driven: bool = False


#: The seam failures a per-artifact presence read degrades on (to the supplied
#: directory). ``ActionContextError`` is the seam refusing explicit placement
#: outside ``single_branch``;
#: ``StatusReadPathNotFound`` (incl. ``CoordinationBranchDeleted``) is a
#: coord-partition probe failing on coordination-branch liveness;
#: ``MissionSelectorAmbiguous`` is the seam's declared selector failure on
#: ``feature_dir.name``. None is a fact about the PRIMARY artifact being asked
#: for, so none may escape a fact port whose two production callers invoke it
#: outside their ``try``.
_PRESENCE_SEAM_DEGRADES = (ActionContextError, StatusReadPathNotFound, MissionSelectorAmbiguous)


def presence_seam(repo_root: Path, mission_slug: str, *, owned: OwnedCheckout | None = None) -> PlacementSeam | None:
    """The placement seam a runtime caller hands the presence API (#7310 WP05, FR-010).

    The non-owned seam for ``owned=None``, else the owned seam built from the caller's
    validated fact. A seam that cannot be built (one of :data:`_PRESENCE_SEAM_DEGRADES`)
    is ``None``: every artifact then resolves to the supplied directory, as a degraded
    per-artifact read does. Never raises those failures, so a fact port stays total.
    """
    from mission_runtime import placement_seam  # noqa: PLC0415 -- the one seam constructor; tests patch it on mission_runtime

    try:
        return placement_seam(repo_root, mission_slug, owned=owned)
    except _PRESENCE_SEAM_DEGRADES as exc:
        _logger.debug("artifact presence: no seam for %s, keeping supplied directory: %s", mission_slug, exc)
        return None


#: The file beside which the recorded definition lives.
_META_JSON = "meta.json"


class _ArtifactPresenceHomes:
    """Per-``gather_artifact_presence`` memo of artifact kind -> read directory.

    One seam resolution per kind per call (the module's one-read-per-call
    discipline, cf. ``_presence_filenames_for``), instead of one per filename.
    Classified inputs read from their canonical home; unclassified/custom
    filenames, callers that pass no seam, and any degraded seam read keep the
    supplied directory.

    The seam is the caller's own (#7310 WP05, FR-010): a runtime caller already
    knows its Mission and ownership, so it hands the seam over instead of a
    status directory this class would have to map back to one.
    """

    def __init__(self, feature_dir: Path, seam: PlacementSeam | None) -> None:
        self._feature_dir = feature_dir
        self._seam = seam
        self._by_kind: dict[MissionArtifactKind, Path] = {}

    def read_dir(self, name: str) -> Path:
        kind = kind_for_mission_file(self._feature_dir / name)
        if self._seam is None or kind is None:
            return self._feature_dir
        home = self._by_kind.get(kind)
        if home is None:
            try:
                home = self._seam.read_dir(kind)
            except _PRESENCE_SEAM_DEGRADES as exc:
                _logger.debug("artifact presence: read of %s degraded to supplied directory: %s", kind, exc)
                home = self._feature_dir
            self._by_kind[kind] = home
        return home

    def definition(self) -> MissionDefinition | None:
        """The Mission's recorded definition, read beside its ``meta.json`` (its PRIMARY home)."""
        return _recorded_definition(self.read_dir(_META_JSON))


def artifact_search_paths(
    feature_dir: Path,
    *,
    repo_root: Path | None = None,
    names: Iterable[str] | None = None,
    seam: PlacementSeam | None = None,
) -> dict[str, str]:
    """Where a guard looked for each expected artifact (#3883).

    A blocked decision that says an artifact is missing without saying which
    directory it read is not diagnosable without a source read — that is what
    turned the reported disagreement between the query and advance paths into
    a dead end for the operator. This resolves the same
    :class:`_ArtifactPresenceHomes` seam :func:`gather_artifact_presence` uses
    for its own reads, so the reported path is the path that was actually
    checked rather than a second, drifting reconstruction of it.

    Paths are repo-relative when ``repo_root`` contains them (what an operator
    can paste into ``ls``), absolute otherwise. ``names`` narrows the result to
    the artifacts a caller cares about — normally the ones that failed.

    ``seam`` is the caller's placement seam (WP05, FR-010); ``None`` resolves every
    artifact to ``feature_dir``.
    """
    homes = _ArtifactPresenceHomes(feature_dir, seam)
    wanted = set(names) if names is not None else set(_presence_filenames_for(homes))
    resolved: dict[str, str] = {}
    for tag in sorted(wanted):
        candidate = homes.read_dir(tag) / tag
        if repo_root is not None:
            try:
                resolved[tag] = str(candidate.relative_to(repo_root))
                continue
            except ValueError:
                pass  # outside the repo (worktree/absolute home): report it whole
        resolved[tag] = str(candidate)
    return resolved


def guard_failure_artifact_paths(
    feature_dir: Path,
    *,
    repo_root: Path | None = None,
    guard_failures: Iterable[str],
    seam: PlacementSeam | None = None,
) -> dict[str, str]:
    """Map each *genuinely missing-artifact* guard failure to the real path
    a presence check would read, keyed by the real artifact tag (#3883, #4390).

    ``guard_failures`` mixes two shapes depending on the mission family:

    * An **unregistered custom family**'s fail-closed dispatch branch
      (:func:`runtime_bridge_cores.evaluate_guards_strict`'s ``sorted(missing)``)
      returns bare artifact filenames directly -- #3883's own reported
      scenario.
    * Every **registered family**'s guard table (software-dev / research /
      documentation / plan, ``runtime_bridge_cores._GUARD_TABLES``) returns
      human-readable MESSAGES. A genuine artifact-presence failure there is
      always produced by the shared ``_check_artifact_present`` helper as
      ``"Required artifact missing: {name}"``
      (:data:`runtime_bridge_cores.MISSING_ARTIFACT_MESSAGE`); every other
      failure (WP-status, source-count, dependency-field, occurrence-gate,
      ...) is free-form prose that names no real artifact at all.

    #4390's bug was treating BOTH shapes as literal filenames uniformly --
    fabricating a "looked for <feature_dir>/<free-form message text>" path
    for non-artifact failures on every registered family, the common case.
    This resolves the real tag instead of guessing from the message: a
    candidate (the message's ``"Required artifact missing: "`` suffix, or
    the bare failure string itself) is only trusted when it names one of the
    mission family's OWN real artifact tags
    (:func:`_presence_filenames_for`) -- never a second, drifting parse of
    arbitrary guard prose. Failures that resolve to no real tag (e.g. a
    WP-status or source-count message, or the documentation family's
    docs-glob message, which names a glob pattern rather than a single
    checkable file) contribute no entry at all.
    """
    from runtime.next.runtime_bridge_cores import ANALYSIS_STALE_MESSAGE, MISSING_ARTIFACT_MESSAGE  # noqa: PLC0415

    # WP07: a stale-analysis failure names the input artifact that moved, so it
    # resolves to that artifact's path exactly like a missing-artifact failure.
    artifact_prefixes = (MISSING_ARTIFACT_MESSAGE.format(name=""), ANALYSIS_STALE_MESSAGE.format(name=""))
    # Invariant: *mission_family* here must be the family whose guards produced
    # *guard_failures*. The presence vocabulary is resolved per family, so if the
    # path-resolution family ever diverges from the guard-evaluation family, a
    # genuinely missing artifact whose tag is absent from this family's vocab
    # would silently drop its ``looked for`` line. Keep the per-family artifact
    # manifest aligned with the runtime action vocabulary.
    known_tags = _presence_filenames_for(_ArtifactPresenceHomes(feature_dir, seam))
    tags: set[str] = set()
    for failure in guard_failures:
        candidate = next((failure[len(prefix) :] for prefix in artifact_prefixes if failure.startswith(prefix)), failure)
        if candidate in known_tags:
            tags.add(candidate)
    if not tags:
        return {}
    return artifact_search_paths(feature_dir, repo_root=repo_root, names=tags, seam=seam)


def gather_analysis_currency(analysis_currency: AnalysisCurrency | None) -> dict[str, Any]:
    """Gather (never decide) the analysis-currency fact of the ``analyze`` guard (WP07, B5).

    Runs the injected callable once. No callable, or one that raises, gathers
    ``unavailable`` so the guard fails closed (``ANALYSIS_CURRENCY_UNAVAILABLE``)
    instead of passing as "not evaluated".
    """
    if analysis_currency is None:
        return {"status": "unavailable", "stale_inputs": ()}
    try:
        verdict = analysis_currency()
    except (OSError, ValueError, RuntimeError) as exc:  # the check's own failure families (I/O, malformed inputs, ActionContextError)
        _logger.warning("analysis-currency check failed; treating the analysis report as unevaluable: %s", exc)
        return {"status": "unavailable", "stale_inputs": ()}
    return {"status": verdict.status, "stale_inputs": tuple(verdict.stale_inputs)}


def mission_declares_analyze_step(run_dir: Path) -> bool:
    """True when the run's frozen runtime DAG declares an ``analyze`` step.

    Keys on the DAG step set, never on ``action_sequence`` (built-in software-dev
    has an ``analyze`` DAG step yet no ``analyze`` in its action sequence). Lives
    here, not in ``runtime_bridge_cores``, because it reads the frozen template
    from disk (cores is a pure, import-bounded leaf). A missing or unreadable
    template means "no analyze step", so no caller crashes on it.
    """
    try:
        template = load_mission_template_file(run_dir / "mission_template_frozen.yaml")
    except (OSError, MissionRuntimeError, ValueError):
        return False
    return ANALYZE_STEP_ID in {step.id for step in template.steps}


def mission_declares_wp_iteration(run_dir: Path) -> bool:
    """True when the run's frozen runtime DAG declares the ``implement`` step (WP-driven).

    The rule itself is ``kernel.mission_runtime_shape.step_ids_declare_wp_iteration``.
    Like :func:`mission_declares_analyze_step` it reads the frozen template from
    disk, so it lives here and not in the pure cores leaf. A missing or
    unreadable template still means "not WP-driven" (fail-closed), but the
    downgrade is observable (#6330): skipping the WP-advance guard is a decision
    a maintainer must be able to see in the log, not a silent ``False``.
    """
    try:
        template = load_mission_template_file(run_dir / "mission_template_frozen.yaml")
    except (OSError, MissionRuntimeError, ValueError) as exc:
        _logger.warning(
            "wp_driven fact cannot read the frozen runtime template under %s; treating the run as not WP-driven: %s",
            run_dir,
            exc,
        )
        return False
    return step_ids_declare_wp_iteration(step.id for step in template.steps)


def _wp_driven_fact(step_id: str, run_dir: Path | None) -> bool:
    """The plain ``wp_driven`` fact for an ``implement``/``review`` snapshot.

    ``run_dir`` -- the run the caller already resolved -- is the only input
    (#6330). ``feature_dir.name`` is deliberately not consulted (AGENTS.md: a
    directory name is not a mission handle), so a caller holding no run gets
    ``False``, not a guess. Any other step is not WP-driven.
    """
    if step_id not in ("implement", "review"):
        return False
    return run_dir is not None and mission_declares_wp_iteration(run_dir)


def gather_artifact_presence(
    feature_dir: Path,
    *,
    mission_family: str,
    step_id: str,
    legacy_step_id: str | None = None,
    analysis_currency: AnalysisCurrency | None = None,
    run_dir: Path | None = None,
    seam: PlacementSeam | None = None,
) -> ArtifactPresenceSnapshot:
    """Gather (never decide) the facts the two CLI-level guards read today.

    Mirrors the exact set of filesystem/status/bulk-edit/requirement-mapping
    reads ``_check_cli_guards`` / ``_check_composed_action_guard`` perform
    across all four mission families (software-dev / research /
    documentation / plan), so a downstream pure ``evaluate_guards(snapshot)`` can
    reproduce identical ``guard_failures`` content and ordering (SC-007)
    without touching disk again. The guard-helper calls below
    (``_check_requirement_mapping_ready``, ``_occurrence_gate_failures``,
    ``_has_raw_dependencies_field``) are owned by
    ``runtime_bridge_guards`` (#2560); ``_count_source_documented_events``,
    ``_publication_approved`` and ``_has_generated_docs`` are owned by
    ``runtime_bridge_composition`` and looked up there (#2561).

    Presence is checked with ``Path.is_file()`` uniformly — the stricter of
    the two predicates the guards mix today (research/documentation branches
    already use ``is_file()``; software-dev's ``exists()`` checks are
    equivalent for every artifact name here since none is expected to collide
    with a same-named directory in practice). Flagged for WP06 to
    cross-check against each guard branch's exact predicate before this
    snapshot replaces the guards' own reads.

    ``seam`` (the caller's placement seam, #7310 WP05, FR-010) enables kind-aware
    artifact placement; ``repo_root`` enables org-tier manifest resolution.
    Classified planning inputs use their canonical home; lifecycle facts
    continue to use ``feature_dir`` (the STATUS authority). Unclassified/custom
    filenames and callers that pass no seam retain their supplied directory; no
    alternate copies are searched. This is a total
    function: a seam refusal or a coordination-branch liveness failure while
    resolving a home degrades to the supplied directory rather than raising
    (:class:`_ArtifactPresenceHomes`).

    ``run_dir`` feeds the ``wp_driven`` fact (#6330). The caller that resolves a
    run threads it and it is authoritative. ``feature_dir.name`` is never used as
    a mission handle -- a caller that supplies no ``run_dir`` gets
    ``wp_driven=False``, not a guess. A ``run_dir`` that belongs to a different
    mission than ``feature_dir`` is the caller's contract to keep; it is not
    cross-checked here.
    """
    from runtime.next import runtime_bridge_composition as _composition  # noqa: PLC0415 — deferred; composition imports this module at top level

    homes = _ArtifactPresenceHomes(feature_dir, seam)
    present: set[str] = set()
    # The tasks guards decide on these two files whatever the resolved manifest
    # lists: an org/project whole-file override written before ``wps.yaml``
    # existed would otherwise never gather it and deadlock the outline (#2642).
    guard_required = {TASKS_ARTIFACT, TASKS_INDEX_ARTIFACT}
    for tag in _presence_filenames_for(homes) | guard_required:
        if (homes.read_dir(tag) / tag).is_file():
            present.add(tag)

    planning_dir = homes.read_dir("spec.md")
    tasks_dir = homes.read_dir("tasks") / "tasks"
    tasks_dir_is_dir = tasks_dir.is_dir()
    wp_files = sorted(tasks_dir.glob("WP*.md")) if tasks_dir_is_dir else []
    if wp_files:
        present.add("tasks_wp_files")

    # WP18 (#2561): _has_generated_docs lives in runtime_bridge_composition and is
    # reached directly on that seam; runtime_bridge carries no re-export of it.
    has_generated_docs = bool(_composition._has_generated_docs(feature_dir))
    if has_generated_docs:
        present.add("generated_docs")

    wp_lane_raw: dict[str, str] = {}
    wp_dependencies_present: dict[str, bool] = {}
    # Ordered (full file stem, has_dependencies_field) pairs, in the same
    # sorted-glob order the pre-extraction guards iterated wp_files in —
    # WP06's evaluate_guards needs the FULL stem (e.g. "WP03-foo") for its
    # break-on-first-missing failure message, which `wp_dependencies_present`
    # (keyed by the short "WP03"-style id) cannot reconstruct.
    wp_dependency_records: list[tuple[str, bool]] = []
    for wp_file in wp_files:
        wp_match = re.match(r"(WP\d+)", wp_file.stem)
        wp_id = wp_match.group(1) if wp_match else wp_file.stem
        try:
            wp_lane_raw[wp_id] = get_wp_lane(feature_dir, wp_id)
        except CanonicalStatusNotFoundError:
            # No canonical status.events.jsonl yet (e.g. WP files scaffolded
            # ahead of `finalize-tasks`/status bootstrap in a unit-test
            # fixture, or a real mission mid-scaffold). None of the CLI-level
            # guards this snapshot feeds (evaluate_guards, WP06) read
            # `wp_lane_raw` for their decision — `wp_advance_ready` (also
            # threaded through this snapshot, but computed separately by the
            # residual via `runtime_bridge_guards._should_advance_wp_step`) is what
            # implement/review actually consult — so this fact is gathered
            # best-effort and a missing event log must not turn a narrow
            # tasks_packages/tasks_finalize dependency-field check into an
            # unrelated crash (regression guard:
            # tests/next/test_runtime_bridge_unit.py::TestAtomicTaskSteps,
            # tests/next/test_occurrence_gate_next_loop.py).
            wp_lane_raw[wp_id] = ""
        has_dependencies_field = bool(_guards._has_raw_dependencies_field(wp_file))
        wp_dependencies_present[wp_id] = has_dependencies_field
        wp_dependency_records.append((wp_file.stem, has_dependencies_field))

    status_facts: dict[str, Any] = {
        "tasks_dir_is_dir": tasks_dir_is_dir,
        "wp_ids": tuple(sorted(wp_lane_raw)),
        "wp_lane_raw": wp_lane_raw,
        "wp_dependencies_present": wp_dependencies_present,
        "wp_dependency_records": tuple(wp_dependency_records),
        "requirement_mapping_failures": tuple(_guards._check_requirement_mapping_ready(planning_dir)),
        "bare_prose_requirement_failures": tuple(_guards._check_bare_prose_requirements_ready(planning_dir)),
        "occurrence_gate_failures": tuple(_guards._occurrence_gate_failures(planning_dir)),
        "source_documented_count": _composition._count_source_documented_events(feature_dir),
        "publication_approved": bool(_composition._publication_approved(feature_dir)),
        "has_generated_docs": has_generated_docs,
    }
    if step_id == ANALYZE_STEP_ID:
        # B5: the verdict is computed only for the analyze step (issued only when
        # the resolved runtime DAG declares it, so any family that does gets it), so every other
        # step's snapshot is byte-identical and the cores module stays pure.
        status_facts[ANALYSIS_CURRENCY_FACT] = gather_analysis_currency(analysis_currency)

    blocking_artifact_names: frozenset[str] | None = None
    definition = homes.definition()
    if definition is not None:
        # A Mission is checked against what its recorded definition declares, never
        # against a manifest looked up by mission-type name.
        present |= present_patterns(definition.artifact_patterns(), planning_dir)
        blocking_artifact_names = definition.blocking_outputs(step_id)

    return ArtifactPresenceSnapshot(
        present_artifacts=frozenset(present),
        status_facts=status_facts,
        mission_family=mission_family,
        step_id=step_id,
        legacy_step_id=legacy_step_id,
        blocking_artifact_names=blocking_artifact_names,
        wp_driven=_wp_driven_fact(step_id, run_dir),
    )
