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
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

import yaml
from kernel.clock import UTC, datetime, parse_iso
from kernel.tree_removal import remove_tool_owned_tree
from charter.activation.mission_type_profile_repository import builtin_missions_root
from charter.pack_paths import PackRootNotFound
from mission_runtime import (
    ActionContextError,
    MissionArtifactKind,
    MissionSelectorAmbiguous,
    OwnedCheckout,
    PlacementSeam,
    StatusReadPathNotFound,
    kind_for_mission_file,
)
from runtime.next._internal_runtime import (
    DiscoveryContext,
    MissionPolicySnapshot,
    MissionRunRef,
    NullEmitter,
    start_mission_run,
)
from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME, MissionDefinition, frozen_definition, present_patterns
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
from specify_cli.core.constants import MISSION_TYPE_SOFTWARE_DEV
from specify_cli.core.paths import load_meta_fail_closed
from specify_cli.status import CanonicalStatusNotFoundError, Lane, get_wp_lane
from specify_cli.status import MERGE_ACTOR

if TYPE_CHECKING:
    from charter.activation.invocation_context import OperationalContext as OperationalContextT
    from runtime.next.board_status import BoardStatus

# Local literal duplicates of runtime_bridge's module constants — avoids a
# circular top-level import back into runtime_bridge for four small string
# literals (``runtime_bridge`` imports THIS module at its own top level).
# Mirrors the "small local constant, no cross-module coupling" convention
# already used by the WP03/WP04 seams for their own leaf constants.
KITTIFY_DIR = ".kittify"
MISSION_RUNTIME_YAML = "mission-runtime.yaml"
MISSION_YAML = "mission.yaml"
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


class BuiltinMissionsRootUnavailable(MissionRuntimeError):
    """The built-in pack's ``missions/`` directory cannot be located.

    Fail closed (FR-018, B8): the built-in tier of the runtime-template search
    is ``packs/built-in/missions``; when :func:`builtin_missions_root` cannot
    resolve it the runtime refuses rather than planning from nothing.
    """

    error_code = "BUILTIN_MISSIONS_ROOT_UNAVAILABLE"


def resolve_builtin_missions_root() -> Path:
    """The pack-shipped ``missions/`` directory, or a named refusal.

    The one accessor the runtime's built-in tier and ``mission run`` share
    (``charter.activation.mission_type_profile_repository.builtin_missions_root``).

    Raises:
        BuiltinMissionsRootUnavailable: no built-in pack root can be located.
    """
    try:
        return Path(builtin_missions_root()).resolve()
    except PackRootNotFound as exc:
        raise BuiltinMissionsRootUnavailable(
            f"Cannot locate the built-in pack missions directory ({exc}); reinstall spec-kitty or set SPEC_KITTY_PACKS_ROOT to a pack root."
        ) from exc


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
# Template / pack discovery (T017)
# ---------------------------------------------------------------------------


def build_discovery_context(repo_root: Path) -> DiscoveryContext:
    """Build a DiscoveryContext that finds the runtime mission template.

    The ONE construction site for a repo-rooted discovery context: ``spec-kitty
    next``, query-mode runs and ``mission run <key>`` all call it, so a field added
    here (the org tier, for one) cannot be wired into one caller and missed in
    another. Before #6745 the mission loader kept a byte-identical copy because this
    helper was private, and mission ``up-org-template-fsm-01M06F9K`` had to edit both
    copies by hand (its DEC-006).

    Populates ``org_roots`` (FR-008, DEC-006 site 1 -- the construction site
    that feeds Walk A for both ``spec-kitty next`` and query-mode runs) via
    the lazy ``charter.activation.layer_roots.resolve_pack_chain`` chain
    authority (``strict=False``), mirroring WP03's identical pattern in the
    template resolvers (DEC-004: never a direct ``doctrine.*`` import
    from ``src/runtime/next/**``). No ``try/except`` wraps the call --
    ``OrgPackSubdirEscapeError``/``OrgPackEnvVarUnsetError`` are deliberately
    raised and must propagate (DEC-005, NFR-001). With no org packs
    configured, ``resolve_pack_chain`` returns ``[]`` and this is a verified
    no-op (NFR-005/SC-007). ``strict=False``: this helper backs a lenient
    resolution hot path (``spec-kitty next``, query-mode); a declared pack
    whose root is absent on disk is dropped, not raised (#6012).
    """
    package_root = resolve_builtin_missions_root()

    from charter.activation.layer_roots import resolve_pack_chain  # noqa: PLC0415 — lazy, mirrors existing pattern

    return DiscoveryContext(
        project_dir=repo_root,
        builtin_roots=[package_root],
        org_roots=list(resolve_pack_chain(repo_root, strict=False, quiet=True)),
    )


def _split_env_paths(value: str) -> list[Path]:
    if not value.strip():
        return []
    return [Path(chunk) for chunk in value.split(os.pathsep) if chunk.strip()]


def _project_config_pack_paths(repo_root: Path) -> list[Path]:
    config_file = repo_root / KITTIFY_DIR / "config.yaml"
    if not config_file.exists():
        return []
    try:
        raw = yaml.safe_load(config_file.read_text(encoding="utf-8")) or {}
    except Exception:
        return []
    mission_packs = raw.get("mission_packs", [])
    if not isinstance(mission_packs, list):
        return []
    return [repo_root / pack for pack in mission_packs if isinstance(pack, str)]


def _candidate_templates_for_root(root: Path, mission_type: str) -> list[Path]:
    candidates: list[Path] = []

    if root.is_file():
        if root.name in {MISSION_RUNTIME_YAML, MISSION_YAML}:
            candidates.append(root)
    elif root.exists() and root.is_dir():
        candidates.extend(
            [
                root / mission_type / MISSION_RUNTIME_YAML,
                root / mission_type / MISSION_YAML,
                root / "missions" / mission_type / MISSION_RUNTIME_YAML,
                root / "missions" / mission_type / MISSION_YAML,
                root / MISSION_RUNTIME_YAML,
                root / MISSION_YAML,
            ]
        )

    # De-duplicate while preserving order.
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _builtin_missions_root() -> Path:
    """The pack-shipped ``missions/`` directory (``packs/built-in/missions``).

    Same accessor ``build_discovery_context`` uses for ``builtin_roots``, so the
    two cannot disagree about where the built-in tier lives.
    """
    return resolve_builtin_missions_root()


def _is_builtin_missions_dir(parent: Path) -> bool:
    """True when ``parent`` is a direct child of the package's ``missions/``
    directory (FR-011 Acceptance Scenario 2) — i.e. one of the four built-in
    mission directories (``plan``, ``research``, ``documentation``,
    ``software-dev``) that already legitimately ship both sidecar files.
    Structural (parent-of-parent identity against the one canonical built-in
    root), not a hardcoded name list, so it stays correct if a fifth
    built-in mission is ever added.
    """
    try:
        resolved_parent = parent.resolve()
    except OSError:
        return False
    return resolved_parent.parent == _builtin_missions_root()


def _warn_non_builtin_sidecar_pairs(candidates: list[Path], mission_type: str) -> None:
    """FR-011: name a diagnostic when a non-built-in tier ships both
    ``mission.yaml`` and ``mission-runtime.yaml`` for the same mission key.

    Built-in mission directories already legitimately ship both and MUST
    stay silent (Acceptance Scenario 2) — filtered via
    ``_is_builtin_missions_dir``. Purely observational: does not raise, and
    does not change which file the existing sidecar preference (C-005, the
    ``candidate.name == MISSION_YAML`` branch in
    ``_resolve_runtime_template_in_root`` below) resolves to. Runs once, up
    front, over the already-computed candidate list, independent of which
    candidate the main resolution loop happens to match first — the
    mission-runtime.yaml candidate is checked ahead of mission.yaml in
    ``_candidate_templates_for_root``'s ordering and resolves (and returns)
    before the loop ever reaches the mission.yaml candidate, so a
    diagnostic hook placed only inside that loop would never fire for a
    directory-shaped root.
    """
    seen_parents: set[Path] = set()
    for candidate in candidates:
        parent = candidate.parent
        if parent in seen_parents:
            continue
        mission_yaml = parent / MISSION_YAML
        mission_runtime_yaml = parent / MISSION_RUNTIME_YAML
        if not (mission_yaml.is_file() and mission_runtime_yaml.is_file()):
            continue
        seen_parents.add(parent)
        if _is_builtin_missions_dir(parent):
            continue
        _logger.warning(
            "Walk B: non-built-in tier at %s ships both %s and %s for mission %r; %s wins (existing sidecar preference unchanged).",
            parent,
            MISSION_YAML,
            MISSION_RUNTIME_YAML,
            mission_type,
            MISSION_RUNTIME_YAML,
        )


def _template_key_for_file(path: Path, *, tier: str = "unknown") -> str | None:
    """Load a mission key from ``path``, or ``None`` on any load failure.

    FR-010: a load failure is also routed into a named
    :func:`logging.Logger.warning` naming the offending path (and, when the
    caller supplies one, the resolution tier/root it was found under) so a
    malformed org-tier (or any-tier) ``mission.yaml``/``mission-runtime.yaml``
    is diagnosable instead of silently discarded. The return-value contract
    is unchanged — callers that depend on ``None`` meaning "skip this
    candidate" (``_resolve_runtime_template_in_root``) keep working exactly
    as before; only the caller-invisible logging side channel is new.
    """
    try:
        template = load_mission_template_file(path)
        return template.mission.key
    except Exception as exc:
        _logger.warning(
            "Walk B: failed to load mission template at %s (tier=%s): %s",
            path,
            tier,
            exc,
        )
        return None


def _resolve_runtime_template_in_root(root: Path, mission_type: str) -> Path | None:
    candidates = _candidate_templates_for_root(root, mission_type)
    _warn_non_builtin_sidecar_pairs(candidates, mission_type)

    for candidate in candidates:
        if not candidate.exists() or not candidate.is_file():
            continue

        paths_to_try = [candidate]
        # Prefer mission-runtime.yaml sidecar when candidate is mission.yaml.
        if candidate.name == MISSION_YAML:
            runtime_sidecar = candidate.with_name(MISSION_RUNTIME_YAML)
            if runtime_sidecar.exists() and runtime_sidecar.is_file():
                paths_to_try = [runtime_sidecar, candidate]

        for path in paths_to_try:
            template_key = _template_key_for_file(path, tier=str(root))
            if template_key == mission_type:
                return path.resolve()

    return None


def _runtime_template_key(mission_type: str, repo_root: Path) -> str:
    """Resolve the runtime template path for a mission key.

    Uses deterministic runtime discovery precedence for mission-runtime YAML:
    explicit -> env -> project override -> project legacy -> org (FR-009) ->
    project config -> user global -> built-in.

    For the built-in ``software-dev`` mission, the packaged runtime template is
    canonical after this composition rewrite. Stale user-global mission packs
    from earlier installs must not reintroduce the legacy tasks_* DAG, while
    explicit, env, and project-scoped overrides remain honored.
    """

    context = build_discovery_context(repo_root)
    env_value = os.environ.get(context.env_var_name, "")
    # Org tier (FR-009) sits immediately after the project-legacy entry
    # (`.kittify/missions`) and before the project-config/global/builtin
    # tiers below -- the same relative position Walk A's `_build_tiers`
    # gives the org tier. Reuses `context.org_roots`, already populated by
    # `build_discovery_context` above, rather than calling
    # `resolve_pack_chain` a second time.
    project_tiers: list[list[Path]] = [
        list(context.explicit_paths),
        _split_env_paths(env_value),
        [repo_root / KITTIFY_DIR / "overrides" / "missions"],
        [repo_root / KITTIFY_DIR / "missions"],
        list(context.org_roots),
        _project_config_pack_paths(repo_root),
    ]
    global_tier = [context.user_home / KITTIFY_DIR / "missions"]
    builtin_tier = list(context.builtin_roots)
    tiers = project_tiers + [builtin_tier, global_tier] if mission_type == MISSION_TYPE_SOFTWARE_DEV else project_tiers + [global_tier, builtin_tier]

    for roots in tiers:
        for root in roots:
            resolved = _resolve_runtime_template_in_root(root, mission_type)
            if resolved is not None:
                return str(resolved)

    # Fallback: let runtime resolve mission key via mission.yaml discovery.
    return mission_type


def _workflow_runtime_template(
    mission_slug: str,
    mission_type: str,
    repo_root: Path,
    template_key: str,
) -> tuple[MissionTemplate | None, str | None]:
    """Compose a runtime template when mission meta selects a workflow.

    Untracked (no test binds this name on ``runtime_bridge``).
    """
    del mission_type
    mission_dir = _identity._resolve_runtime_feature_dir(repo_root, mission_slug)
    # FR-007 / #3162: routed through the ONE fail-closed reader — a missing
    # meta.json still absorbs to None; a corrupt or non-object one raises the
    # typed MissionMetaReadError instead of a raw ValueError.
    meta = load_meta_fail_closed(mission_dir)
    if meta is None:
        return None, None

    workflow_id = meta.get("workflow_id")
    if workflow_id is None:
        return None, None

    from runtime.next._internal_runtime.discovery import load_mission_template
    from runtime.next._internal_runtime.planner import compose_template_with_workflow
    from runtime.next._internal_runtime.workflow_registry import get_workflow

    context = build_discovery_context(repo_root)
    base_template = load_mission_template(template_key, context=context)
    workflow = get_workflow(str(workflow_id), project_root=repo_root)
    template = compose_template_with_workflow(base_template, workflow)
    template_path = f"{template_key}#workflow:{workflow.workflow_id}"
    return template, template_path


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
    mission_type: str,
    repo_root: Path,
) -> tuple[MissionRunRef, Path]:
    """Start a fresh query-only run outside the repository.

    This keeps fresh query mode non-mutating for the project working tree and
    `.kittify/runtime/feature-runs.json` while still using the runtime's own
    snapshot/bootstrap behavior. The temp run store is cleaned up if any
    bootstrap step raises so we never leak directories on failure paths.
    """

    run_store = Path(tempfile.mkdtemp(prefix="spec-kitty-query-run-"))
    try:
        template_override, template_path_override = _frozen_definition_template(mission_slug, repo_root)
        if template_override is not None:
            template_key = template_override.mission.key
        else:
            template_key = _runtime_template_key(mission_type, repo_root)
            template_override, template_path_override = _workflow_runtime_template(mission_slug, mission_type, repo_root, template_key)
        context = build_discovery_context(repo_root)

        run_ref = start_mission_run(
            template_key=template_key,
            inputs={"mission_slug": mission_slug},
            policy_snapshot=MissionPolicySnapshot(),
            context=context,
            run_store=run_store,
            emitter=NullEmitter(),
            template_override=template_override,
            template_path_override=template_path_override,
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


def _frozen_definition_template(mission_slug: str, repo_root: Path) -> tuple[MissionTemplate | None, str | None]:
    """The run template of a Mission created with a recorded definition, or ``(None, None)``."""
    feature_dir = _identity._resolve_runtime_feature_dir(repo_root, mission_slug)
    definition = frozen_definition(feature_dir)
    if definition is None:
        return None, None
    return definition.to_template(), f"{feature_dir / FROZEN_DEFINITION_DIRNAME}#{definition.digest}"


def _recorded_definition(feature_dir: Path) -> MissionDefinition | None:
    """The definition ``feature_dir``'s Mission was created with, if any."""
    return frozen_definition(feature_dir)


def has_recorded_definition(feature_dir: Path) -> bool:
    """True when ``feature_dir``'s Mission was created from a recorded definition."""
    return (feature_dir / FROZEN_DEFINITION_DIRNAME).is_dir()


def _start_new_run(
    mission_slug: str,
    mission_type: str,
    repo_root: Path,
    emitter: Any | None,
) -> MissionRunRef:
    """Start a fresh run in the repo-local run store (no index write here)."""

    run_store = run_index.runs_root(repo_root)
    template_override, template_path_override = _frozen_definition_template(mission_slug, repo_root)
    if template_override is not None:
        template_key = template_override.mission.key
    else:
        template_key = _runtime_template_key(mission_type, repo_root)
        template_override, template_path_override = _workflow_runtime_template(mission_slug, mission_type, repo_root, template_key)
    context = build_discovery_context(repo_root)
    return start_mission_run(
        template_key=template_key,
        inputs={"mission_slug": mission_slug},
        policy_snapshot=MissionPolicySnapshot(),
        context=context,
        run_store=run_store,
        emitter=emitter or NullEmitter(),
        template_override=template_override,
        template_path_override=template_path_override,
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
    run_ref = _start_new_run(mission_slug, mission_type, repo_root, emitter)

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


def _resolve_tech_stack_for_profile(repo_root: Path, profile_id: str | None) -> frozenset[str]:
    """Best-effort resolution of the in-scope tech stack for ``profile_id``.

    The tech stack is sourced from the resolved agent profile's
    ``applies_to_languages`` / specialization-context languages (charter/meta
    per data-model §7). This is best-effort: any resolution failure yields an
    empty frozenset rather than raising, so populating an
    :class:`~charter.activation.invocation_context.OperationalContext` never blocks a
    claim or decision. The lookup is read-only and creates no worktree or
    status side effects (NFR-004).
    """
    if not profile_id:
        return frozenset()
    try:
        # WP02 (charter-sole-door-bypass-closure-01KZ3WAA, FR-001): route
        # through the charter-mediated factory's lineage/mutation accessor
        # rather than constructing ``AgentProfileRepository`` directly.
        # ``resolve_profile()`` (lineage composition via ``specializes_from``)
        # is not available on the gated ``agent_profiles`` dict — a dict has
        # no such method — so this call site needs the raw accessor, not the
        # filtered property (contracts/charter-doctrine-service-contract.md
        # "Lineage/mutation accessor semantics").
        from charter.activation.active_charter_service_builder import (  # noqa: PLC0415
            build_active_charter_service,
        )

        service = build_active_charter_service(repo_root)
        repo = service.agent_profile_repository
        profile = repo.resolve_profile(profile_id)
    except Exception:
        return frozenset()
    if profile is None:
        return frozenset()
    languages: list[str] = list(getattr(profile, "applies_to_languages", []) or [])
    spec_ctx = getattr(profile, "specialization_context", None)
    if spec_ctx is not None:
        languages.extend(getattr(spec_ctx, "languages", []) or [])
    return frozenset(lang for lang in languages if lang)


def build_operational_context_for_claim(
    *,
    repo_root: Path,
    feature_dir: Path,  # noqa: ARG001 — accepted for call-site symmetry; OC fields derive from run state/profile
    mission_slug: str,
    wp_id: str,
    actor: str | None,
    active_model: str | None,
    active_role: str | None,
    current_activity: str = "implement",
    active_profile: str | None = None,
) -> OperationalContextT:
    """Build a populated ``OperationalContext`` for a WP-claim call site.

    Shared by the two claim entry points (``implement.py`` and
    ``agent/workflow.py``) so OC-construction logic is not forked between them
    (T062/T063). Resolves the active profile from the frozen mission template
    step (via :func:`_resolve_step_agent_profile`) when the caller does not
    supply one explicitly, and derives ``tech_stack`` from that profile.

    This builder is read-only: it consults durable run state and profile
    definitions but performs no worktree allocation and emits no status event,
    so callers may invoke it before or after their own precondition checks
    without violating NFR-004.

    Args:
        repo_root: Repository root.
        feature_dir: Feature directory for the mission.
        mission_slug: Mission slug (used to locate the run directory).
        wp_id: Work package being claimed (current activity scope).
        actor: Claim actor — becomes ``active_role`` when ``active_role`` is
            not supplied.
        active_model: The ``--agent`` value for the claim.
        active_role: Explicit active role; falls back to ``actor``.
        current_activity: Activity label (defaults to ``"implement"``).
        active_profile: Explicit profile id; resolved from the template step
            when ``None``.

    Returns:
        A populated :class:`~charter.activation.invocation_context.OperationalContext`.
    """
    from charter.activation.invocation_context import build_operational_context  # noqa: PLC0415
    from runtime.next import runtime_bridge_composition as _composition  # noqa: PLC0415 — deferred; composition imports this module at top level

    resolved_profile = active_profile
    if resolved_profile is None:
        try:
            run_dir = _resolve_run_dir_for_mission(repo_root, mission_slug)
            if run_dir is not None:
                resolved_profile = _composition._resolve_step_agent_profile(run_dir, current_activity)
        except Exception:
            resolved_profile = None

    return build_operational_context(
        active_model=active_model,
        active_profile=resolved_profile,
        active_role=active_role or actor,
        current_activity=current_activity or wp_id,
        tech_stack=_resolve_tech_stack_for_profile(repo_root, resolved_profile),
    )


def _build_operational_context_for_decision(
    *,
    agent: str,
    run_ref: MissionRunRef,
    feature_dir: Path,  # noqa: ARG001 — part of the R-011-E helper contract; OC fields derive from run_ref/step_id
    repo_root: Path,
    step_id: str | None,
    mission_state: str | None = None,
) -> OperationalContextT:
    """Build a populated ``OperationalContext`` for the ``next`` decision boundary.

    Extracted helper (T064) so ``decide_next_via_runtime`` — already flagged
    ``# noqa: C901`` — does not grow in complexity. Resolves the active profile
    from the issued step via :func:`_resolve_step_agent_profile`, uses
    ``step_id`` / ``mission_state`` as the current activity, and derives the
    tech stack from the resolved profile. Read-only; no side effects (NFR-004).
    """
    from charter.activation.invocation_context import build_operational_context  # noqa: PLC0415
    from runtime.next import runtime_bridge_composition as _composition  # noqa: PLC0415 — deferred; composition imports this module at top level

    activity = step_id or mission_state
    resolved_profile: str | None = None
    if step_id is not None:
        try:
            resolved_profile = _composition._resolve_step_agent_profile(Path(run_ref.run_dir), step_id)
        except Exception:
            resolved_profile = None

    return build_operational_context(
        active_model=agent,
        active_profile=resolved_profile,
        active_role=agent,
        current_activity=activity,
        tech_stack=_resolve_tech_stack_for_profile(repo_root, resolved_profile),
    )


# ---------------------------------------------------------------------------
# T018 — gather_artifact_presence fact-port (FR-009)
# ---------------------------------------------------------------------------


def _presence_filenames_for(mission_family: str, repo_root: Path | None = None) -> frozenset[str]:
    """Resolve the per-type presence filename set for *mission_family* (FR-011, #3597).

    Sources filenames from the single per-type ``expected-artifacts.yaml``
    ``path_pattern`` authority (WP04's seam, #3599) -- the same authority
    :func:`specify_cli.runtime.resolver.required_artifacts_for` /
    :func:`~specify_cli.runtime.resolver.resolve_configured_artifact_name`
    draw from -- instead of the previously-closed 10-tuple literal this
    function replaces (``_PRESENCE_FILE_TAGS``).

    **Retired mirror (WP02, #3770, FR-005):** this function used to duplicate
    the org->built-in precedence + ``model_validate`` load logic locally. It
    now delegates to :func:`charter.activation.manifest_loader.load_manifest`
    (WP01's relocated, cached authority) for the manifest, and keeps ONLY the
    :func:`~charter.offering.missions.step_projection.project_artifact_name_set`
    -> ``frozenset`` projection step below.

    Family-scoped (every step's ``required_always`` + ``required_by_step``
    + ``optional_always`` path_patterns, unioned via
    ``project_artifact_name_set``), deliberately NOT filtered to the
    caller's ``step_id`` (byte-compat, NFR-003): the guard vocabulary
    calling this port is not uniform across mission families or dispatch
    paths. Software-dev's own manifest keys (mission.yaml state ids:
    specify/plan/tasks_outline/tasks_packages/tasks_finalize/...) match its
    CLI-native guard's ``step_id`` 1:1, but neither the *composed* ``"tasks"``
    action (no such manifest key -- disambiguated only by
    ``legacy_step_id``) nor the ``plan`` mission family's composed action
    names (``specify``/``plan``, vs. its own manifest's ``goals``/``draft``
    step keys) resolve correctly if this port filtered to one
    caller-supplied ``step_id``. Scanning the whole family set instead --
    exactly what the old global 10-tuple effectively did for every family
    it was blindly reused across -- avoids silently turning either mismatch
    into a spurious block. (A step-scoped design was tried during the WP04
    implementation and reverted after it red
    ``tests/runtime/test_bridge_parity.py::test_coverage_floor_is_met`` by
    incorrectly blocking the software-dev composed ``tasks`` guard and the
    ``plan``-family ``specify``/``plan`` guards even when their artifacts
    were present.)

    A custom mission family gates on its own filenames (AC-10) as long as
    it ships an ``expected-artifacts.yaml`` -- present -> passes, absent ->
    blocks -- regardless of which step is being gathered for; a family
    with no manifest resolves to an EMPTY ``frozenset()`` (never ``None`` --
    that is this projection's own absence output, distinct from the
    ``blocking_artifact_names`` tri-state :func:`_expected_artifacts_manifest_resolves`
    governs; see that function's docstring). The distinct guard-table
    *dispatch* fail-closed concern for a genuinely unregistered family is a
    separate, retained mechanism: ``runtime_bridge_cores.evaluate_guards_strict``
    still raises ``UnregisteredMissionFamilyError`` when ``_GUARD_TABLES``
    has no entry for the family (per the ADR).

    Every one of the 10 built-in filenames the old tuple hardcoded still
    resolves identically (NFR-003) -- see
    ``tests/specify_cli/runtime/test_configured_artifact_name.py`` for the
    per-(family, artifact_key) byte-compat characterization.

    FR-008: when *repo_root* is given and resolves to 1+ existing configured
    org roots, an org-pack ``<org_root>/missions/<mission_family>/expected-artifacts.yaml``
    takes precedence over the built-in file, whole-file -- never field-merged
    with it -- exactly as the authority implements (contract C-4). *repo_root*
    defaults to ``None`` (today's exact behavior: no org lookup, built-in
    tree only).

    Raises:
        ManifestSchemaError: A *found*, syntactically-valid manifest that
            fails schema validation (``extra="forbid"``) -- propagated
            unchanged from the authority, for BOTH tiers. Not caught here:
            this projection must not re-swallow it.
        MalformedManifestError: A *found* manifest that fails to parse as
            YAML at all -- propagated unchanged from the authority
            (built-in tier only, today).
    """
    from charter.activation.manifest_loader import load_manifest  # noqa: PLC0415
    from charter.offering.missions.step_projection import project_artifact_name_set  # noqa: PLC0415

    manifest = load_manifest(mission_family, repo_root=repo_root)
    if manifest is None:
        return frozenset()
    name_set = project_artifact_name_set(manifest) or {}
    return frozenset(name_set.values())


def _expected_artifacts_manifest_resolves(mission_family: str, repo_root: Path | None) -> bool:
    """True when an expected-artifacts manifest resolves for *mission_family*
    at either tier -- org first (FR-008), built-in fallback.

    The single per-:func:`gather_artifact_presence`-call source for
    ``ArtifactPresenceSnapshot.blocking_artifact_names``'s ``None`` vs. real
    ``frozenset`` distinction (SPEC-FRESH-001, C-002).

    **WP-dedup (#3847) note:** this used to re-read the manifest itself via
    its own uncached ``_resolve_org_manifest_mapping`` (org tier) plus a bare
    built-in-tier presence check -- independent of, and redundant with,
    :func:`_presence_filenames_for`'s manifest load earlier in the same
    :func:`gather_artifact_presence` call. It now reuses the SAME cached
    authority :func:`_presence_filenames_for` already delegates to
    (:func:`charter.activation.manifest_loader.load_manifest`), so the org
    file (and the built-in tier) is read at most once per call instead of
    twice. The tri-state contract is unchanged: ``load_manifest`` returns
    ``None`` for genuine absence at both tiers (-> ``False`` here), a real
    manifest for a valid, present manifest (-> ``True``), and raises
    ``ManifestSchemaError``/``MalformedManifestError`` for a present-but-bad
    manifest -- identical to the exceptions the old org/built-in reads
    raised, just surfaced here instead of (redundantly) re-derived.
    """
    from charter.activation.manifest_loader import load_manifest  # noqa: PLC0415

    return load_manifest(mission_family, repo_root=repo_root) is not None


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


def artifact_search_paths(
    feature_dir: Path,
    *,
    mission_family: str,
    repo_root: Path | None = None,
    names: Iterable[str] | None = None,
    owned: OwnedCheckout | None = None,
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
    # Root discipline: the mission family's presence vocabulary is a P-local
    # governance read for an owned mission.
    config_root = owned.owned_root if owned is not None and repo_root is not None else repo_root
    wanted = set(names) if names is not None else set(_presence_filenames_for(mission_family, repo_root=config_root))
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
    mission_family: str,
    repo_root: Path | None = None,
    guard_failures: Iterable[str],
    owned: OwnedCheckout | None = None,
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
    known_tags = _presence_filenames_for(
        mission_family,
        repo_root=owned.owned_root if owned is not None and repo_root is not None else repo_root,
    )
    tags: set[str] = set()
    for failure in guard_failures:
        candidate = next((failure[len(prefix) :] for prefix in artifact_prefixes if failure.startswith(prefix)), failure)
        if candidate in known_tags:
            tags.add(candidate)
    if not tags:
        return {}
    return artifact_search_paths(feature_dir, mission_family=mission_family, repo_root=repo_root, names=tags, owned=owned, seam=seam)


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
    repo_root: Path | None = None,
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
    for tag in _presence_filenames_for(mission_family, repo_root=repo_root) | guard_required:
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
    definition = _recorded_definition(feature_dir)
    if definition is not None:
        # A Mission created from a recorded definition is checked against what that
        # definition declares, not against a manifest looked up by mission-type name.
        present |= present_patterns(definition.artifact_patterns(), planning_dir)
        blocking_artifact_names = definition.blocking_outputs(step_id)
    elif _expected_artifacts_manifest_resolves(mission_family, repo_root):
        from specify_cli.runtime.resolver import required_artifacts_for  # noqa: PLC0415

        blocking_artifact_names = frozenset(required_artifacts_for(step_id, mission_family, repo_root=repo_root))

    return ArtifactPresenceSnapshot(
        present_artifacts=frozenset(present),
        status_facts=status_facts,
        mission_family=mission_family,
        step_id=step_id,
        legacy_step_id=legacy_step_id,
        blocking_artifact_names=blocking_artifact_names,
        wp_driven=_wp_driven_fact(step_id, run_dir),
    )
