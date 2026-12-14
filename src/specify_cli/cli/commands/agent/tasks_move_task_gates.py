"""The ``move-task`` transition-gate seam, extracted from ``tasks_move_task`` (#5629).

The pre-review regression gate and the inverted transition-gate hook — gate
binding resolution, scope/baseline resolution, gate dispatch, verdict
aggregation and translation into a :class:`_TransitionGateEffect`, and the
byproduct enrolment — are gate *policy*, not CLI parsing or presentation. They
moved here VERBATIM out of the 3,786-LOC ``tasks_move_task`` god-module; no
behaviour changed.

**Compat surface.** ``tasks_move_task`` re-imports every public symbol of this
module in the explicit ``as`` re-export form, so ``tasks_move_task.<name>``
(and, through it, ``tasks.<name>``) still resolves. The ``_do_move_task`` call
site still calls ``tasks_move_task._mt_run_pre_review_gate`` by name, so a
monkeypatch on that symbol keeps intercepting. A patch that must intercept a
call made *inside* the gate family targets this module instead.

**Seam bridge.** ``_MoveTaskState`` is imported for typing only, and
``_lane_deliverable_paths`` lazily, so this module never imports
``tasks_move_task`` at module scope (no import cycle).

**Patch-seam rule (stated once for ``tasks_move_task`` and its gates, hops and
executor seams).** A patch must target the module whose globals the call reads.
Three forms exist: (1) a module-scope import (``from x import f``) binds ``f`` in
the importing module, so patch the importing module; (2) a function-local
``from ...tasks_move_task import X`` re-reads ``tasks_move_task.X`` on every call,
so patch ``tasks_move_task``; (3) the lazy in-function
``from specify_cli.cli.commands.agent import tasks as _tasks`` bridge reads
``_tasks.<name>``, so patch ``tasks``. A patch on any other module stays green and
intercepts nothing; ``test_tasks_patch_targets_live`` catches the dead ones.

**One name is not re-exported.** The once-per-process latch
``_pre_review_test_command_deprecation_emitted`` is rebound with ``global`` in
this module, so a re-exported copy would go stale; read and patch it on
``tasks_move_task_gates`` itself.
"""

from __future__ import annotations

import logging
import os
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from kernel.git import GitCommandError, status_entries
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import typer

from specify_cli.review.test_timeout import resolve_review_test_timeout

if TYPE_CHECKING:
    from specify_cli.cli.commands.agent.tasks_move_task import _MoveTaskState
    from collections.abc import Sequence

    from charter.offering.missions.step_contracts import GateBinding

from mission_runtime import MissionArtifactKind, placement_seam
from specify_cli.cli.commands.agent.tasks_materialization import (
    _resolve_wp_slug,
)
from specify_cli.coordination.atomic_write import (
    enroll_subprocess_byproducts,
    restore_generated_artifact_snapshots,
    subprocess_created_paths,
)
from specify_cli.core.env import pre_review_gate_skip_reason
from specify_cli.core.vcs.git import git_merge_base, merge_base_changed_files
from specify_cli.lanes.lane_invocation import (
    EvidenceTree,
    LaneTestInvocation,
    ProbeStatus,
    capture_evidence_tree,
    run_environment,
)
from specify_cli.ownership.models import WorkProductKind
from specify_cli.review import pre_review_gate
from specify_cli.review.baseline import BaselineTestResult
from specify_cli.review.gate_bindings import (
    GateBindingResolution,
    resolve_gate_bindings_for_transition,
    resolve_mission_type,
)
from specify_cli.review.gate_registry import (
    GateHandler,
    TransitionGateContext,
    get_gate_handler,
)
from specify_cli.review.lane_test_invocation import workspace_lane_test_invocation
from specify_cli.review.scope_source import ScopeSource, exposes_scope_breakdown, resolve_scope_source
from specify_cli.review.verdict_aggregation import (
    AggregateDecision,
    aggregate_verdicts,
)
from specify_cli.status import (
    Lane,
)
from specify_cli.task_utils import (
    extract_scalar,
)


# --- phase C.5: pre-review regression gate (WP02 T004/T005, FR-001/FR-004) ---
#
# Mission review-regression-gate-01KWX6DF WP02: wires WP01's engine
# (``review/pre_review_gate.py`` — ``evaluate_pre_review_gate`` +
# ``run_scoped_tests_at_head`` + reused ``review/baseline.py`` JUnit
# parser/``diff_baseline``) into the ``for_review`` transition. Warn by
# default (NFR-001); opt-in block via config
# ``review.fail_on_pre_review_regression``; ``--force`` bypasses the block
# and is recorded on the transition's ``policy_metadata`` (FR-004).
#
# The composition helper below (``_mt_pre_review_gate_with_override_scope``)
# calls ONLY WP01's already-public primitives (``evaluate_with_scope``, the
# ``GateVerdict``/``ScopeResult`` dataclasses) — it lives here, not in
# ``review/pre_review_gate.py``, because that module is WP01's owned surface
# (outside this WP's ``owned_files``): the override-scope tier needs a
# manually-built ``ScopeResult`` that the engine has no seam for, so its tail
# (head-run -> ``diff_baseline``) is mirrored rather than threaded through a
# WP01 signature change. (The sibling census-derived composition helper,
# ``_mt_pre_review_gate_verdict``, was dead code with no production call site
# — retired by mission scopesource-gate-followup-01KY6S9P WP04, FR-002.)

logger = logging.getLogger(__name__)

_PRE_REVIEW_CONFIG_KEY_BLOCK = "fail_on_pre_review_regression"
_PRE_REVIEW_CONFIG_KEY_TEST_COMMAND = "pre_review_test_command"
_PRE_REVIEW_CONFIG_KEY_TEST_COMMAND_REPLACEMENT = "test_command"
_PRE_REVIEW_FRONTMATTER_KEY = "pre_review_test_scope"
#: The refusal code of a foreign evidence tree (#7547, decision 01M7733YYK1615ERKAY41C2M7C).
_EVIDENCE_TREE_MISMATCH = "EVIDENCE_TREE_MISMATCH"
#: Appended to a ``FOREIGN_TREE`` verdict's reason: the metadata notes no test evidence exists.
_FOREIGN_TREE_NO_RUN_SUFFIX = " — no test run happened"
#: Fallback wording when a foreign probe carries no reason of its own.
_FOREIGN_TREE_FALLBACK_REASON = "the lane's tests would load code from another tree"

#: T043 (FR-011): the legacy ``review.pre_review_test_command`` key is aliased to
#: the ``ScopeSource`` single test-command authority (``review.test_command``).
#: Its name always lied about its axis (squad C-C3) — it fed scope *targets*, not
#: a command. Under the inverted, doctrine-resolved gate the ``ScopeSource`` is
#: the single authority, so a config that still sets the old key keeps working
#: but earns a ONE-TIME deprecation warning (guarded by the module flag below) —
#: never a silent break for existing consumer configs.
_PRE_REVIEW_TEST_COMMAND_DEPRECATION = (
    "review.pre_review_test_command is deprecated; the inverted pre-review gate "
    "resolves its test command from the ScopeSource single authority "
    "(review.test_command). The old key is still honored — move the value to "
    "review.test_command to silence this notice."
)
#: One-shot latch so the deprecation warning fires at most once per process, not
#: on every ``for_review`` transition (T043).
_pre_review_test_command_deprecation_emitted = False


def _pre_review_gate_filter_groups() -> Mapping[str, tuple[str, ...]] | None:
    """Compatibility test seam: production always returns ``None``.

    The workflow-derived scope source was retired. The value is still threaded
    through ``_mt_resolve_scope_source`` for call-site compatibility, but
    ``resolve_scope_source`` ignores it and always resolves
    ``DeclaredCommandScopeSource``.
    """
    return None


def _pre_review_gate_composite_routing() -> Mapping[str, pre_review_gate._CompositeRoute] | None:
    """Compatibility seam sibling to :func:`_pre_review_gate_filter_groups`."""
    return None


def _mt_review_config_section(main_repo_root: Path) -> Mapping[str, Any]:
    """Best-effort read of the ``review:`` section of ``.kittify/config.yaml``.

    Mirrors ``review/baseline.py``'s ``_get_test_command`` read pattern
    exactly: a missing file, malformed YAML, or absent section all degrade to
    an empty mapping rather than raising — config lookup must never crash a
    transition.
    """
    config_path = main_repo_root / ".kittify" / "config.yaml"
    if not config_path.exists():
        return {}
    try:
        from ruamel.yaml import YAML

        yaml = YAML()
        config = yaml.load(config_path)
    except Exception:
        return {}
    if not config:
        return {}
    review_section = config.get("review") if hasattr(config, "get") else None
    return dict(review_section) if review_section else {}


def _mt_pre_review_block_enabled(main_repo_root: Path) -> bool:
    """FR-001/NFR-001: opt-in block toggle — ``review.fail_on_pre_review_regression``."""
    return bool(_mt_review_config_section(main_repo_root).get(_PRE_REVIEW_CONFIG_KEY_BLOCK, False))


def _mt_pre_review_gate_declared(scope_source_root: Path) -> bool:
    """#3821: does this repo declare anything for a bound gate to run?

    Asks the SAME activation-selected ``ScopeSource`` the dispatch would use
    (:func:`_mt_resolve_scope_source` — the single test-command authority,
    FR-011): a source with a runnable command means the gate is declared and
    fires normally. A source with NO command is undeclared — the
    ``spec-kitty init`` consumer default — so the built-in
    ``software-dev`` review contract's gate binding must not run there.
    #2598 closed #2534 on the premise that "a consumer repo that has not
    declared it" never activates the binding — but the binding ships built-in
    on that very contract, so every consumer repo activates it (#3821); the
    source's own command is the one signal the join cannot fake.

    A repo that declares the ``review.test_command`` key at all — even
    present-but-empty, or a malformed template the source refuses to render —
    still counts as declared, via a config-key **presence** fallback (NOT the
    FR-011 authority: a raw config read, so a started-but-unconfigured gate is
    not collapsed into "never declared"). Dispatch then surfaces the engine's
    visible ``no test command configured`` warn, which a broken or empty
    declaration deserves — never a quiet skip. Only a truly-absent key (the
    ``spec-kitty init`` consumer default) is undeclared.

    Cost note (squad NOTE on #4803, folded): this probe builds its own
    throwaway ``DeclaredCommandScopeSource``, and any ``test_command()`` call
    that reaches command rendering evaluates that instance's ``_output_file``
    cached_property — an immediate ``mkdtemp`` — so a DECLARED repo pays one
    extra tempdir per ``for_review`` transition on top of the dispatch's own
    instance. Deliberately accepted: the class already documents the tempdir
    as a per-run leak rather than threading teardown through a frozen
    dataclass, and avoiding the second instance would mean re-deriving
    ``review.test_command`` config semantics outside the single FR-011
    authority this probe exists to ask. Undeclared repos — the case #3821
    exists for — return ``None`` before command rendering and pay nothing.
    """
    if _mt_resolve_scope_source(scope_source_root).test_command() is not None:
        return True
    return _PRE_REVIEW_CONFIG_KEY_TEST_COMMAND_REPLACEMENT in _mt_review_config_section(scope_source_root)


def _mt_pre_review_gate_env_disable_reason() -> str | None:
    """#3980: the gate's own opt-out env, or ``None`` if not set.

    The gate reads ``SPEC_KITTY_SKIP_PRE_REVIEW_GATE`` — its own name — and
    no longer the sync-disable vocabulary: disarming sync must not silently
    skip a review gate. See ``core.env.pre_review_gate_skip_reason``.
    """
    # ``pre_review_gate_skip_reason`` surfaces as ``Any`` under this quarantined
    # module's ``follow_imports = "skip"``; pin the known concrete return type via
    # an annotated local rather than a suppression (mirrors the workspace resolver).
    reason: str | None = pre_review_gate_skip_reason()
    return reason


def _mt_pre_review_gate_skip_reason(st: _MoveTaskState) -> str | None:
    """#2573 FR-002: why the gate should be skipped this move, or ``None`` to run it.

    The ``--skip-pre-review-gate`` flag is checked first (an explicit, per-
    invocation opt-out); ``SPEC_KITTY_SKIP_PRE_REVIEW_GATE`` is checked
    second (the gate's own process-wide opt-out, #3980 — it no longer reads
    the sync-disable vocabulary). Either one skips
    the gate WITHOUT ever resolving a workspace or spawning the scoped
    pytest subprocess — the default (neither set) still runs/enforces the
    gate exactly as before this fix.
    """
    if st.skip_pre_review_gate:
        return "--skip-pre-review-gate flag"
    return _mt_pre_review_gate_env_disable_reason()


def _mt_pre_review_scope_override(wp_frontmatter: str, main_repo_root: Path) -> tuple[str, ...] | None:
    """FR-004 override precedence: frontmatter > config > ``None`` (auto-scope).

    Precedence is frontmatter ``pre_review_test_scope`` > config
    ``review.pre_review_test_command`` > ``None`` (WP01's census-derived
    auto-scope). Both override surfaces hold a whitespace-separated list of
    pytest target arguments — the SAME shape
    ``pre_review_gate.run_scoped_tests_at_head`` already consumes — so only
    WHICH targets run is overridable; the runner mechanics (head-side pytest
    + ``diff_baseline``) stay WP01's regardless of precedence tier.
    """
    frontmatter_value = extract_scalar(wp_frontmatter, _PRE_REVIEW_FRONTMATTER_KEY)
    if frontmatter_value:
        return tuple(frontmatter_value.split())
    config_value = _mt_review_config_section(main_repo_root).get(_PRE_REVIEW_CONFIG_KEY_TEST_COMMAND)
    if config_value:
        return tuple(str(config_value).split())
    return None


def _mt_resolve_pre_review_workspace(st: _MoveTaskState) -> Path | None:
    """Resolve the on-disk worktree the WP's code changes live in.

    Returns ``None`` when no genuine workspace is resolvable (planning-lane
    WP, missing ``lanes.json``, a worktree husk, ...) — the gate then
    degrades cheaply to a ``no_coverage`` warn without ever diffing or
    running tests. Mirrors ``_mt_commit_lane_deliverables``'s own resolution
    + exception handling.
    """
    from specify_cli.cli.commands.agent import tasks as _tasks
    from specify_cli.lanes.persistence import CorruptLanesError, MissingLanesError

    # #7547: the lane identity of THIS resolution, read back by
    # :func:`_mt_lane_test_evidence` so the workspace is never resolved twice.
    st.pre_review_lane_id = None
    st.pre_review_resolution_kind = None
    if st.owned is not None:
        # ``st.owned.owned_root`` surfaces as ``Any`` under this quarantined module's
        # ``follow_imports = "skip"``; pin it to the concrete ``Path`` via an
        # annotated local (same idiom as the ``workspace.worktree_path`` return).
        owned_root: Path = st.owned.owned_root
        return owned_root
    try:
        workspace = _tasks.resolve_workspace_for_wp(st.main_repo_root, st.mission_slug, st.task_id)
    except (ValueError, FileNotFoundError, MissingLanesError, CorruptLanesError):
        return None
    if not workspace.exists:
        return None
    # Annotated local: mypy runs with ``follow_imports = "skip"`` on this
    # quarantined module, so ``workspace`` (and ``ResolvedWorkspace`` itself)
    # surface as ``Any`` here; pinning the FIELD access to the stdlib ``Path``
    # type re-establishes the known concrete return type without a
    # suppression (mirrors ``RealFsReader``'s own idiom in
    # ``agent_tasks_ports.py``, which pins against a non-quarantined type).
    resolved_worktree_path: Path = workspace.worktree_path
    st.pre_review_lane_id = workspace.lane_id
    st.pre_review_resolution_kind = workspace.resolution_kind
    return resolved_worktree_path


def _mt_pre_review_changed_files(worktree_path: Path, base_branch: str) -> tuple[str, ...]:
    """Merge-base diff of the WP's worktree HEAD vs. its target branch.

    Routes through the canonical merge-base/diff surface
    (``core.vcs.git.merge_base_changed_files``, mission
    merge-base-diff-ssot-01KX44SD) rather than an inline ``git merge-base`` /
    ``git diff --name-only`` pair, generalized to every changed file rather
    than a ``kitty-specs/`` subset — the gate scopes tests off the WP's FULL
    changed-file set, not just spec docs. Any git failure degrades to an
    empty tuple (folds into a cheap ``no_coverage`` warn), never a crash.
    """
    # FR-013 advisory: a git failure only narrows the test scope, so () is acceptable.
    changed = set(merge_base_changed_files(worktree_path, base_branch))
    # Advisory: these paths only widen the test scope; an unknown snapshot adds none.
    changed.update(_mt_pre_review_dirty_paths(worktree_path) or ())
    return tuple(sorted(changed))


def _mt_pre_review_dirty_paths(worktree_path: Path) -> tuple[str, ...] | None:
    """Relevant staged, unstaged, and untracked deliverable paths, or ``None`` when unknown.

    ``None`` (a failed probe) is distinct from ``()`` (provably clean): the
    byproduct enrolment must not read an unknown snapshot as an empty one, or
    every pre-existing dirty file would look like a subprocess byproduct. The
    advisory test-scope caller (:func:`_mt_pre_review_changed_files`) degrades
    ``None`` to "no extra paths".
    """
    from specify_cli.cli.commands.agent import tasks as _tasks
    from specify_cli.cli.commands.agent.tasks_move_task import _lane_deliverable_paths

    try:
        # #6750: the same expansion the auto-commit collector uses -- an untracked
        # directory is not a deliverable path, its files are.
        status = status_entries(worktree_path, untracked="all")
    except GitCommandError:
        return None
    filtered = _tasks._filter_runtime_state_paths(status)
    paths = _lane_deliverable_paths(worktree_path, filtered)
    return tuple(sorted(str(path.relative_to(worktree_path)) for path in paths if path.is_relative_to(worktree_path)))


def _mt_pre_review_gate_with_override_scope(
    test_targets: tuple[str, ...],
    *,
    repo_root: Path,
    baseline: BaselineTestResult | None,
    timeout: int | None = None,
    progress_callback: Callable[[float], None] | None = None,
    status_observer: pre_review_gate.GateStatusObserver | None = None,
    run_env: Mapping[str, str] | None = None,
) -> pre_review_gate.GateVerdict:
    """Compose a verdict for an EXPLICIT override scope (FR-004).

    An override IS the test scope, by definition — the resolved scope source
    never runs for this precedence tier. The non-empty
    tail (head-run -> ``diff_baseline`` -> verdict) is NOT hand-mirrored here
    (pre-merge finding, #572/#1979/#2283: the mirrored copy left its
    ``NEW_FAILURES``/block/force + ``UNVERIFIED_BASELINE`` branches with zero
    coverage) — it REUSES ``pre_review_gate.evaluate_with_scope``, the exact
    same tested body ``evaluate_pre_review_gate`` itself drives. Only the
    empty-scope branch stays local: an override's empty list isn't a census
    exclusion, so ``ScopeResult.describe_empty_reason()``'s catch-all/
    composite-dir wording would be misleading — this keeps its own literal
    "override test scope is empty" reason instead.

    No ``SOURCE_MISMATCH`` here by design (#2894): this tier calls
    ``evaluate_with_scope`` with ``scope_source=None``, so it runs the legacy
    hardcoded pytest/JUnit path and never computes a ``source_identity`` to
    compare against the baseline's. That is intentional — an operator-pinned
    override IS the authoritative scope, so a baseline captured under a
    different source is not a reason to distrust it; the tier fails toward
    ``NEW_FAILURES``/``UNVERIFIED_BASELINE``, never a hard block.

    ``run_env`` (#7547) is the lane test invocation's environment, the same one
    the bound handler receives; ``None`` inherits this process's environment.
    """
    scope = pre_review_gate.ScopeResult.from_override(test_targets)
    if scope.is_empty:
        return pre_review_gate.GateVerdict(
            outcome=pre_review_gate.GateOutcome.NO_COVERAGE,
            scope=scope,
            reason="override test scope is empty",
        )
    return pre_review_gate.evaluate_with_scope(
        scope,
        timeout=timeout,
        repo_root=repo_root,
        baseline=baseline,
        progress_callback=progress_callback,
        status_observer=status_observer,
        run_env=run_env,
    )


def _mt_empty_scope_verdict(reason: str, *, excluded_scope_files: tuple[str, ...] = ()) -> pre_review_gate.GateVerdict:
    """A ``no_coverage`` verdict built without deriving/running anything."""
    return pre_review_gate.GateVerdict(
        outcome=pre_review_gate.GateOutcome.NO_COVERAGE,
        scope=pre_review_gate.ScopeResult(
            test_targets=(),
            matched_shard_groups=(),
            matched_composite_dirs=(),
            empty_cone_composite_dirs=(),
            excluded_scope_files=excluded_scope_files,
        ),
        reason=reason,
    )


#: The incumbent empty-diff reason (#2573/#2739 wording, unchanged by #6792).
_PRE_REVIEW_NO_CHANGED_FILES_REASON = "no changed files detected for this WP — skipping the gate cheaply"

#: The honest empty-diff reason for a PLANNING-lane WP (#6792).
#:
#: A ``planning_artifact`` WP commits its deliverables in the repository root
#: checkout, and that is also the workspace the gate resolves for it. The gate
#: diffs that workspace against the branch the move-task command resolved,
#: which is the branch checked out there (the Mission topic branch of a default
#: Mission until it lands, or the target branch of a Mission that commits to
#: it; ADR 2026-11-06-3). The merge-base diff is therefore empty by
#: construction, and a committed-but-clean tree adds no dirty paths. The gate is
#: right to skip cheaply — but "no changed files detected" contradicts
#: the commit on disk. #2741 asked for at minimum "committed-diff not inspected"
#: rather than a misleading ``no_coverage``; this is that record. Reached ONLY
#: from the empty-diff short-circuit, so a planning-lane WP with uncommitted
#: deliverables keeps today's dispatch behaviour.
_PRE_REVIEW_PLANNING_LANE_REASON = (
    "planning-lane WP — committed diff not inspected (a planning_artifact WP commits in the repository root checkout, "
    "on the branch the gate diffs against, so no workspace diff exists)"
)


def _mt_declared_execution_mode(st: _MoveTaskState) -> str:
    """The WP's declared ``execution_mode`` from its authored frontmatter, or ``""``.

    The declared mode is the first-class signal the workspace resolver itself
    routes on (``workspace.context._resolve_planning_artifact_arm`` compares it
    against :data:`WorkProductKind.PLANNING_ARTIFACT`), so it also wins here: a
    ``single_branch`` mission's repo-root ``lane-planning`` may legitimately hold
    CODE work packages, and lane membership alone would mislabel them.
    """
    wp = getattr(st, "wp", None)
    frontmatter = getattr(wp, "frontmatter", None)
    if not isinstance(frontmatter, str) or not frontmatter:
        return ""
    return (extract_scalar(frontmatter, "execution_mode") or "").strip()


def _mt_lanes_manifest_marks_planning_artifact(st: _MoveTaskState) -> bool:
    """True when ``lanes.json`` records this WP as a planning-artifact WP.

    The fallback for a WP whose frontmatter declares no ``execution_mode``
    (older missions). Reads through the placement seam and
    :func:`~specify_cli.lanes.persistence.read_lanes_json`, the same reader and
    the same location rule the workspace resolver uses, so there is exactly one
    ``lanes.json`` authority.

    Two conditions, not one: the WP must sit in a lane ``is_planning_lane`` owns
    **and** the manifest's KIND view must name it in ``planning_artifact_wps``.
    Lane membership alone is not enough — a ``single_branch`` mission puts every
    WP in the one repo-root ``lane-planning`` lane, code WPs included (see
    :func:`~specify_cli.lanes.compute.compute_single_branch_lanes`), and calling
    such a WP a planning artifact would be the same false audit claim in reverse.
    ``planning_artifact_wps`` is the kind-derived view in every topology; a
    manifest too old to carry it answers ``False``, which keeps today's wording.

    An unknown lane state (missing/corrupt manifest, unreadable identity, ...)
    also answers ``False``: a failed probe must keep the incumbent wording rather
    than turn a non-blocking skip into a resolution failure, and it must never
    fabricate a planning-lane claim on evidence it could not read.
    """
    from kernel.errors import GuardedReadError
    from specify_cli.lanes.compute import is_planning_lane
    from specify_cli.lanes.persistence import read_lanes_json

    repo_root = getattr(st, "main_repo_root", None)
    mission_slug = getattr(st, "mission_slug", "")
    wp_id = getattr(st, "task_id", "")
    if repo_root is None or not mission_slug or not wp_id:
        return False
    try:
        lanes_read_dir = placement_seam(repo_root, mission_slug, owned=getattr(st, "owned", None)).read_dir(MissionArtifactKind.LANE_STATE)
        manifest = read_lanes_json(lanes_read_dir)
    except (GuardedReadError, OSError, ValueError):
        return False
    if manifest is None:
        return False
    lane = manifest.lane_for_wp(wp_id)
    return lane is not None and is_planning_lane(lane) and wp_id in manifest.planning_artifact_wps


def _mt_pre_review_planning_lane_wp(st: _MoveTaskState) -> bool:
    """True when the WP whose empty diff we are explaining is a planning-lane WP."""
    # Annotated local: ``WorkProductKind`` surfaces as ``Any`` under this
    # quarantined module's ``follow_imports = "skip"``, so pinning the enum's
    # string value re-establishes the concrete ``str`` comparison (same idiom as
    # the ``Path`` locals elsewhere in this module).
    planning_artifact_mode: str = WorkProductKind.PLANNING_ARTIFACT.value
    declared_mode = _mt_declared_execution_mode(st)
    if declared_mode:
        return declared_mode == planning_artifact_mode
    return _mt_lanes_manifest_marks_planning_artifact(st)


def _mt_empty_changed_files_reason(st: _MoveTaskState) -> str:
    """The reason recorded for an EMPTY changed-file set (#6792).

    Returns the planning-lane reason only for a planning-lane WP; every other WP
    keeps the incumbent literal byte-for-byte, so the change cannot widen or
    narrow the gate's policy (C-001).
    """
    if _mt_pre_review_planning_lane_wp(st):
        return _PRE_REVIEW_PLANNING_LANE_REASON
    return _PRE_REVIEW_NO_CHANGED_FILES_REASON


#: #3821: the calm, consumer-facing reason recorded when a bound gate does not
#: fire because the repo has not declared one. Deliberately names NO internal
#: concept (no ``ScopeSource``, no authorities module) — an operator in a
#: ``spec-kitty init`` consumer repo has never heard of those, and the absence
#: is expected, not a defect. Distinct from the escape hatch's visible yellow
#: ``SKIPPED`` line (#2573): an explicit opt-out is surfaced, an undeclared
#: repo's default is recorded in transition metadata only.
_PRE_REVIEW_GATE_NOT_DECLARED_REASON = (
    "pre-review regression gate not declared by this repo — skipped (non-blocking; configure review.test_command in .kittify/config.yaml to declare one)"
)


def _mt_not_declared_skip_verdict() -> pre_review_gate.GateVerdict:
    """The quiet ``SKIPPED`` verdict for a repo that has not declared the gate (#3821).

    Deliberately NOT a ``NO_COVERAGE`` warn: an undeclared repo has no coverage
    gap to surface — nothing was declared to verify against — so #2598's
    acceptance criterion ("the pre-review gate does not fire/leak in a consumer
    repo that has not declared it") makes this a metadata-only skip.
    """
    return pre_review_gate.GateVerdict(
        outcome=pre_review_gate.GateOutcome.SKIPPED,
        scope=pre_review_gate.ScopeResult(
            test_targets=(),
            matched_shard_groups=(),
            matched_composite_dirs=(),
            empty_cone_composite_dirs=(),
            excluded_scope_files=(),
        ),
        reason=_PRE_REVIEW_GATE_NOT_DECLARED_REASON,
    )


def _mt_cancelled_verdict() -> pre_review_gate.GateVerdict:
    """The terminal ``CANCELLED`` verdict a ``KeyboardInterrupt`` degrades to (T041/C-003).

    Single construction shared by every fail-open envelope (gate execution AND
    the pre-dispatch resolution phase) so a ``Ctrl-C`` anywhere in the hook lands
    on the sanctioned terminal-``CANCELLED`` hard-stop, never an unhandled
    ``BaseException`` that escapes ``move-task`` as exit 130 (FR-013 invariant).
    """
    return pre_review_gate.GateVerdict(
        outcome=pre_review_gate.GateOutcome.CANCELLED,
        scope=pre_review_gate.ScopeResult.from_override(()),
        reason="scoped test run cancelled",
        run_state=pre_review_gate.HeadRunState.CANCELLED,
    )


def _mt_pre_review_gate_metadata(
    verdict: pre_review_gate.GateVerdict,
    *,
    block_enabled: bool,
    blocked: bool,
    force_bypassed: bool,
    evidence_tree: EvidenceTree | None = None,
    bypassed_refusal: str | None = None,
) -> dict[str, Any]:
    """The FR-004 transition-evidence payload recorded via ``policy_metadata``.

    #7547: ``evidence_tree`` (the tree the verdict was produced in) is recorded
    only when the hook built a lane test invocation, and ``bypassed_refusal`` only
    when ``--force`` passed a refusal; every other key is unchanged.
    """
    scope = verdict.scope
    metadata: dict[str, Any] = {
        "outcome": verdict.outcome.value,
        "reason": verdict.reason,
        "new_failure_count": len(verdict.new_failures),
        "new_failure_nodeids": [failure.test for failure in verdict.new_failures],
        "pre_existing_failure_count": len(verdict.pre_existing_failures),
        "affected_shard_count": len(scope.matched_shard_groups) + len(scope.matched_composite_dirs),
        "matched_shard_groups": list(scope.matched_shard_groups),
        "matched_composite_dirs": list(scope.matched_composite_dirs),
        "test_targets": list(scope.test_targets),
        "block_enabled": block_enabled,
        "blocked": blocked,
        "force_bypassed": force_bypassed,
        "run_state": verdict.run_state.value,
    }
    assessment = verdict.budget_assessment
    if assessment is not None:
        metadata.update(
            {
                "budget_classification": assessment.classification.value,
                "scope_identity": assessment.scope_identity.value,
                "effective_budget_seconds": assessment.effective_budget_seconds,
                "matched_budget_rule": assessment.matched_rule_id,
                "classification_candidate": verdict.classification_candidate,
                "observed_elapsed_seconds": verdict.observed_elapsed_seconds,
                "classification_guidance": assessment.guidance,
            }
        )
        if verdict.outcome is pre_review_gate.GateOutcome.SCOPE_OVERSIZED:
            metadata["recovery_choices"] = [
                "Select a bounded pre_review_test_scope",
                "Use --skip-pre-review-gate explicitly",
            ]
    if evidence_tree is not None:
        metadata["evidence_tree"] = evidence_tree.to_dict()
    if bypassed_refusal is not None:
        metadata["bypassed_refusal"] = bypassed_refusal
    return metadata


#: Pre-merge finding (#572/#1979/#2283): the opt-in block
#: (``review.fail_on_pre_review_regression``) can ONLY ever fire on a
#: ``NEW_FAILURES`` verdict (see ``_mt_run_pre_review_gate``'s ``would_block``
#: below), which itself needs a computed baseline. ``baseline.py``'s
#: ``capture_baseline`` returns ``None`` (no artifact ever written) when
#: ``review.test_command`` is unset — so an operator who opts in to the block
#: WITHOUT also configuring ``review.test_command`` gets a block that can
#: NEVER engage: every for_review move degrades to ``NO_COVERAGE`` or
#: ``UNVERIFIED_BASELINE`` (never ``NEW_FAILURES``), silently. That silence is
#: itself a defect, so this hint is surfaced as an EXPLICIT, non-dim warning
#: rather than folded into the routine dim advisory line below.
_PRE_REVIEW_BLOCK_UNENFORCEABLE_HINT = (
    "block requested via review.fail_on_pre_review_regression but COULD NOT be enforced — "
    "no verified new-failure verdict exists to block on. A baseline must be captured "
    "(on the first for_review move; configure review.test_command in .kittify/config.yaml) before this "
    "block can ever take effect."
)


#: Outcomes rendered as one red line carrying the verdict's reason.
_RED_REASON_OUTCOMES = (
    pre_review_gate.GateOutcome.TIMED_OUT,
    pre_review_gate.GateOutcome.CANCELLED,
    pre_review_gate.GateOutcome.FOREIGN_TREE,
)


def _mt_pre_review_gate_console_warning(verdict: pre_review_gate.GateVerdict, *, block_enabled: bool) -> str | None:
    """Human-readable (non-JSON) console line surfacing the verdict, or ``None``
    when the verdict renders no line at all.

    ``block_enabled`` does not change the warn-vs-block semantics here (the
    transition still proceeds — you cannot block on data that doesn't
    exist) — it only decides whether the ``NO_COVERAGE``/``UNVERIFIED_BASELINE``
    line escalates from a routine dim advisory to an explicit block-inert
    warning naming the ``review.test_command`` prerequisite.

    ``SKIPPED`` (#3821) renders NO line by default — the gate "does not
    fire/leak" in a repo that never declared it — with the one exception of
    ``block_enabled``: an operator who opted into the block deserves to hear
    it cannot engage, exactly like the other can't-enforce outcomes.
    """
    outcome = verdict.outcome
    if outcome is pre_review_gate.GateOutcome.NEW_FAILURES:
        shard_count = len(verdict.scope.matched_shard_groups) + len(verdict.scope.matched_composite_dirs)
        nodeids = ", ".join(failure.test for failure in verdict.new_failures[:5])
        more = f" (+{len(verdict.new_failures) - 5} more)" if len(verdict.new_failures) > 5 else ""
        return f"[yellow]Pre-review regression gate:[/yellow] {len(verdict.new_failures)} new failure(s) across {shard_count} affected shard(s) — {nodeids}{more}"
    if outcome in (pre_review_gate.GateOutcome.NO_COVERAGE, pre_review_gate.GateOutcome.UNVERIFIED_BASELINE):
        if block_enabled:
            return (
                f"[yellow]Pre-review regression gate:[/yellow] {_PRE_REVIEW_BLOCK_UNENFORCEABLE_HINT} (outcome={outcome.value}: {verdict.reason or 'unverified'})"
            )
        return f"[dim]Pre-review regression gate: {outcome.value} — {verdict.reason or 'unverified'}[/dim]"
    if outcome is pre_review_gate.GateOutcome.SKIPPED:
        if block_enabled:
            return (
                f"[yellow]Pre-review regression gate:[/yellow] {_PRE_REVIEW_BLOCK_UNENFORCEABLE_HINT} (outcome={outcome.value}: {verdict.reason or 'gate skipped'})"
            )
        return None
    if outcome is pre_review_gate.GateOutcome.SOURCE_MISMATCH:
        # FR-009/FR-011 (mission scopesource-gate-followup-01KY6S9P WP04):
        # warn-shaped, fail-open by construction (absent from
        # ``verdict_aggregation``'s terminal/block member allowlists) — names
        # both identities so an operator can see WHY the diff is untrustworthy.
        return f"[yellow]Pre-review regression gate: {outcome.value} — {verdict.reason or 'unverified'}[/yellow]"
    if outcome in _RED_REASON_OUTCOMES:
        # Interruptions and (#7547) a foreign evidence tree: the reason says why no verdict exists.
        return f"[red]Pre-review regression gate: {outcome.value} — {verdict.reason or 'interrupted'}[/red]"
    if outcome is pre_review_gate.GateOutcome.SCOPE_OVERSIZED:
        targets = ", ".join(verdict.scope.test_targets) or "(empty)"
        return (
            "[red]Pre-review regression gate: scope_oversized — validation did not start; "
            f"targets={targets}; {verdict.reason or 'scope exceeds the effective budget'}. "
            "The work package remains in its prior lane. Recovery choices: select a bounded "
            "pre_review_test_scope or use --skip-pre-review-gate explicitly.[/red]"
        )
    if outcome is pre_review_gate.GateOutcome.NO_NEW_FAILURES:
        # Issue #6751: a baseline-relative verdict carries its own reason (the
        # candidate's observed exit status and counts). Append it only when it is
        # present, so a reason-less verdict — every base-captured parity fixture —
        # still renders this exact line.
        if verdict.reason:
            return f"[dim]Pre-review regression gate: no new failures — {verdict.reason}[/dim]"
        return "[dim]Pre-review regression gate: no new failures[/dim]"
    # Defensive: a future ``GateOutcome`` member must never silently render as
    # a clean pass (mission scopesource-gate-followup-01KY6S9P WP04, T023) —
    # this branch is unreachable for today's exhaustive member set but closes
    # the silent-clean-pass class for whatever comes next.
    return f"[dim]Pre-review regression gate: {outcome.value}[/dim]"


def _mt_pre_review_gate_block_message(verdict: pre_review_gate.GateVerdict) -> str:
    """The refusal message when the opt-in block engages (FR-001)."""
    nodeids = ", ".join(failure.test for failure in verdict.new_failures[:5])
    more = f" (+{len(verdict.new_failures) - 5} more)" if len(verdict.new_failures) > 5 else ""
    return (
        "Pre-review regression gate BLOCKED this for_review move: "
        f"{len(verdict.new_failures)} new failure(s) introduced — {nodeids}{more}. "
        "Fix the regression, or re-run with --force to override (recorded in the transition evidence)."
    )


def _mt_foreign_tree_refusal_message(verdict: pre_review_gate.GateVerdict) -> str:
    """The refusal message for a foreign evidence tree (#7547, ``EVIDENCE_TREE_MISMATCH``)."""
    detail = (verdict.reason or _FOREIGN_TREE_FALLBACK_REASON).removesuffix(_FOREIGN_TREE_NO_RUN_SUFFIX)
    return (
        f"Pre-review gate refused ({_EVIDENCE_TREE_MISMATCH}): {detail}. "
        "Make this workspace's environment load its own source (an install of another checkout, "
        "or a non-editable copy of this one, does not count), or re-run with --force to record a bypass."
    )


def _mt_foreign_tree_verdict(evidence: EvidenceTree) -> pre_review_gate.GateVerdict:
    """The ``FOREIGN_TREE`` verdict for a probe that proved another tree's code would load (#7547).

    Built without dispatching any handler or running any test, so its scope is
    empty and its run never started.
    """
    probe_reason: str = evidence.probe.reason or _FOREIGN_TREE_FALLBACK_REASON
    return pre_review_gate.GateVerdict(
        outcome=pre_review_gate.GateOutcome.FOREIGN_TREE,
        scope=pre_review_gate.ScopeResult.from_override(()),
        reason=probe_reason + _FOREIGN_TREE_NO_RUN_SUFFIX,
        run_state=pre_review_gate.HeadRunState.NOT_STARTED,
    )


@dataclass
class _LaneEvidence:
    """The probed lane test invocation and its evidence tree, filled only when a run tier is reached (#7547).

    Mutable on purpose: the arms that run no test (empty diff, no active
    binding, undeclared gate) never probe, so the hook builds this lazily from
    :func:`_mt_collect_transition_gate_verdicts` instead of up front. Both
    fields stay ``None`` when no run tier was reached, there is no workspace,
    the WP is a planning-lane WP, or the build failed open.
    """

    invocation: LaneTestInvocation | None = None
    evidence_tree: EvidenceTree | None = None


@dataclass(frozen=True)
class _TransitionGateInputs:
    """The shared, per-transition I/O the gate resolves once before dispatch.

    The changed-files SSOT (``_mt_pre_review_changed_files`` → ``:927``) is
    resolved here, then handed to the doctrine-resolved dispatch and the
    aggregation. Reused, never re-derived (contract "What the hook does NOT
    change"). The dirty-path baseline used to enrol subprocess byproducts
    (:func:`_mt_resolve_transition_gate_verdicts`) is resolved alongside these
    inputs but returned separately — it is transient bookkeeping, not part of
    the shared per-transition surface.

    ``gate_repo_root`` and ``scope_source_root`` are deliberately DIFFERENT
    roots (issue #3611 fix): ``gate_repo_root`` is where the scoped test
    subprocess actually RUNS (the worktree, when one exists — the run must
    execute against the code under review); ``scope_source_root`` is where
    ``ScopeSource`` SELECTION happens. Flagless calls keep ``st.main_repo_root``
    — the SAME root ``capture_and_commit_baseline`` uses — while explicit owned
    calls use the selected owned checkout where their planning inputs live.
    Resolving selection from ``gate_repo_root`` (the worktree) instead let a
    lane worktree whose checked-out ``.kittify/config.yaml`` lacks
    ``review.test_command`` silently diverge from the planning root's
    selection — capture picks ``DeclaredCommandScopeSource``, the head gate
    picks ``GateCoverageScopeSource`` for the SAME WP — which defeats the
    ``SOURCE_MISMATCH`` safety check before it ever gets a chance to compare
    identities. Splitting the two roots keeps selection stable while still
    running the tests where the changes actually live.
    """

    worktree_path: Path | None
    changed_files: tuple[str, ...]
    gate_repo_root: Path
    scope_source_root: Path
    #: #7547: the lane test evidence, built lazily by a run tier (see :class:`_LaneEvidence`).
    lane_evidence: _LaneEvidence = field(default_factory=_LaneEvidence, compare=False, hash=False)

    @property
    def invocation(self) -> LaneTestInvocation | None:
        """The probed lane test invocation, once a run tier built it."""
        return self.lane_evidence.invocation

    @property
    def evidence_tree(self) -> EvidenceTree | None:
        """The evidence tree captured before the run, once a run tier built it."""
        return self.lane_evidence.evidence_tree

    @property
    def probe_is_foreign(self) -> bool:
        """True when the probe proved the lane's tests would load another tree's code."""
        if self.evidence_tree is None:
            return False
        # Annotated locals: ``follow_imports = "skip"`` surfaces both sides as ``Any``.
        status: str = self.evidence_tree.probe.status
        foreign: str = ProbeStatus.FOREIGN.value
        return status == foreign

    def run_env(self) -> dict[str, str] | None:
        """The environment the gate's test run uses: the invocation's, or ``None`` to inherit."""
        if self.invocation is None:
            return None
        env: dict[str, str] = run_environment(self.invocation, os.environ)
        return env


@dataclass(frozen=True)
class _TransitionGateEffect:
    """The observable surface the aggregate decision maps onto (hook performs it).

    ``metadata`` is the ``policy_metadata`` payload; ``console_lines`` are the
    per-handler warn lines (≤1 per handler, NFR-002 — a ``SKIPPED`` verdict
    renders none, #3821); ``representative`` is the
    single verdict the metadata/block message render from; ``blocked`` /
    ``terminal`` / ``refused`` / ``should_exit`` drive the three hard-stops
    (T041; ``refused`` is the #7547 foreign evidence tree).
    """

    metadata: dict[str, Any]
    console_lines: tuple[str, ...]
    representative: pre_review_gate.GateVerdict
    blocked: bool
    terminal: bool
    should_exit: bool
    refused: bool = False


def _mt_config_authority_root(st: _MoveTaskState) -> Path:
    """Root that owns command/config authority for this transition.

    The validated owned checkout root when one is selected, otherwise the
    primary repository root. Single source of this rule for the gate bindings,
    the review-budget resolution and scope selection (the executor's
    ``capture_and_commit_baseline`` derives the same value from
    ``owned.owned_root``).
    """
    # Annotated local: ``owned_root`` surfaces as ``Any`` under this module's
    # ``follow_imports = "skip"``.
    root: Path = st.owned.owned_root if st.owned is not None else st.main_repo_root
    return root


def _mt_declared_command_runs_in_full(scope_source_root: Path) -> bool:
    """Does the activation-selected scope source run its command in full (#6865)?

    Asks the SAME ``ScopeSource`` selection the dispatch uses
    (:func:`_mt_resolve_scope_source`). A source that exposes the
    ``ScopeBreakdownSource`` refinement can derive a bounded target list per
    changed file; anything else — production today:
    ``DeclaredCommandScopeSource`` — contributes no per-file scope at all and
    runs its declared command whole. That is the shape the review budget has to
    bound, and it is derived from the source's own capability predicate rather
    than from file names, timings or a second configuration surface.
    """
    return not exposes_scope_breakdown(_mt_resolve_scope_source(scope_source_root))


def _mt_review_test_timeout(st: _MoveTaskState) -> int:
    """The review test budget, resolved once per transition and memoised on ``st``.

    Baseline capture, the baseline-receipt match and the head run all read this
    value, so a config edit mid-transition cannot give them different budgets.
    The first call (pre-validation, before the fail-open seams) raises
    ``InvalidReviewTestTimeout`` for an invalid declaration.

    #6865: the number is resolved for the shape the gate actually runs, which is
    determined from the config ScopeSource only (see _mt_declared_command_runs_in_full).
    A WP's pre_review_test_scope override is decided later but does not affect this
    budget, as the budget must be WP-independent for receipt identity to work.
    A source that contributes no per-file narrowing runs its declared command in full,
    so the whole-command default applies; a narrowing source keeps the scoped
    default. One number per transition is load-bearing: capture, the receipt
    match and every head leg compare it, so a shape-divergent value would
    silently discard a valid baseline receipt.
    """
    # ``getattr``: gate tests drive these helpers with a bare ``SimpleNamespace`` state.
    cached: int | None = getattr(st, "review_test_timeout", None)
    if cached is None:
        authority_root = _mt_config_authority_root(st)
        cached = resolve_review_test_timeout(
            authority_root,
            whole_command=_mt_declared_command_runs_in_full(authority_root),
        )
        st.review_test_timeout = cached
    return cached


def _mt_warn_pre_review_test_command_deprecated(main_repo_root: Path) -> None:
    """T043 (FR-011): one-time deprecation warning for ``review.pre_review_test_command``.

    The legacy key is aliased to the ``ScopeSource`` single authority
    (``review.test_command``) and STILL honored — never a silent break — but a
    config that sets it earns exactly one process-wide deprecation warning
    (guarded by the module latch), routed through the standard ``warnings``
    surface so it never pollutes ``--json`` output.
    """
    global _pre_review_test_command_deprecation_emitted
    if _pre_review_test_command_deprecation_emitted:
        return
    if _mt_review_config_section(main_repo_root).get(_PRE_REVIEW_CONFIG_KEY_TEST_COMMAND) is None:
        return
    _pre_review_test_command_deprecation_emitted = True
    warnings.warn(_PRE_REVIEW_TEST_COMMAND_DEPRECATION, DeprecationWarning, stacklevel=2)


def _mt_resolve_scope_source(gate_repo_root: Path) -> ScopeSource:
    """Build the activation-selected ``ScopeSource`` for the pre-review handler.

    FR-014 (mission scopesource-gate-followup-01KY6S9P WP04, post-plan squad
    finding priti-M1 — load-bearing): delegates to WP02's
    ``resolve_scope_source`` factory — the SAME selection authority
    ``baseline.py``'s write-side capture already uses — instead of
    constructing a source independently. Independent construction could let
    the head and baseline drift, producing a false ``SOURCE_MISMATCH``.

    The two compatibility seams (:func:`_pre_review_gate_filter_groups` /
    :func:`_pre_review_gate_composite_routing`) are threaded through as
    ``resolve_scope_source``'s ``*_override`` parameters; the factory ignores
    them after the workflow-derived source's retirement. ``resolve_scope_source``
    lives in ``scope_source.py`` and never imports back into this module, so
    no import cycle forms.
    """
    return resolve_scope_source(
        gate_repo_root,
        filter_groups_override=_pre_review_gate_filter_groups(),
        composite_routing_override=_pre_review_gate_composite_routing(),
    )


def _mt_resolve_active_gate_bindings(st: _MoveTaskState) -> GateBindingResolution:
    """Resolve which doctrine-bound handlers gate this lane edge (FR-007/008).

    The impure orchestration seam: resolves the mission type from identity
    (never hardcoded) and delegates to
    :func:`resolve_gate_bindings_for_transition` (one graph load + one filter +
    one contract-bindings load, NFR-005). Kept a named module function so the
    escape-hatch / observability tests can inject a canned resolution without a
    full activated-doctrine repo fixture.
    """
    edge_key = f"{st.old_lane.value}->{st.target_lane.value}"
    # Status may live in a coord husk without the PRIMARY mission identity.
    identity_dir = placement_seam(
        st.main_repo_root,
        st.mission_slug,
        owned=st.owned,
    ).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    mission = resolve_mission_type(st, feature_dir=identity_dir)
    return resolve_gate_bindings_for_transition(_mt_config_authority_root(st), mission, edge_key)


def _baseline_artifact_path(baseline_dir: Path, wp_slug: str) -> Path:
    """The ONE place the ``tasks/<wp>/baseline-tests.json`` join lives."""
    return baseline_dir / "tasks" / wp_slug / "baseline-tests.json"


def _mt_baseline_artifact_location(st: _MoveTaskState) -> tuple[Path, str, Path]:
    """Resolve ``(baseline_dir, wp_slug, artifact_path)`` for the WP's baseline artifact.

    The SINGLE authority both the gate's LOAD side
    (:func:`_mt_resolve_gate_baseline`) and the #6062 capture-if-missing WRITE
    side (:func:`_mt_capture_baseline_if_missing`) resolve through, so the two
    can never drift onto different artifact paths.

    C-008 (coord-commit-integrity-01KY5JS8): baseline-tests.json is a
    WORK_PACKAGE_TASK-kind (PRIMARY-partition) artifact. Under coord topology
    ``st.feature_dir`` is the kind-blind coord husk where the PRIMARY-authored
    baseline does NOT exist — resolving it there silently loses
    pre-existing-failure suppression. Route through the SAME kind-aware seam the
    review gate uses (workflow.py ``_resolve_workflow_read_dir(kind=
    WORK_PACKAGE_TASK)``), not the husk. The owned checkout keeps its own
    ``st.feature_dir``.
    """
    if st.owned is not None:
        assert st.wp is not None
        return st.feature_dir, st.wp.path.stem, _baseline_artifact_path(st.feature_dir, st.wp.path.stem)
    wp_slug = _resolve_wp_slug(st.main_repo_root, st.mission_slug, st.task_id)
    from specify_cli.cli.commands.agent.workflow import _resolve_workflow_read_dir

    baseline_dir = _resolve_workflow_read_dir(
        repo_root=st.main_repo_root,
        mission_slug=st.mission_slug,
        kind=MissionArtifactKind.WORK_PACKAGE_TASK,
    )
    return baseline_dir, wp_slug, _baseline_artifact_path(baseline_dir, wp_slug)


def _mt_resolve_gate_baseline(st: _MoveTaskState) -> BaselineTestResult | None:
    """Load the WP's captured baseline (``None`` when never captured).

    Shared by the doctrine-bound handler context and the FR-004 override tier so
    both diff against the SAME baseline artifact. The artifact path is resolved
    by the single :func:`_mt_baseline_artifact_location` authority.
    """
    _baseline_dir, _wp_slug, artifact_path = _mt_baseline_artifact_location(st)
    baseline = BaselineTestResult.load(artifact_path)
    if baseline is not None and baseline.test_timeout_seconds != _mt_review_test_timeout(st):
        return None  # A failed recapture must never resurrect a stale clean receipt.
    return baseline


def _mt_baseline_capture_ref(st: _MoveTaskState, base_ref: str) -> str:
    """Return the ref the baseline is captured at: the lane/base merge-base.

    On a busy Mission the base branch advances between the claim and the
    ``for_review`` move. Capturing at the base TIP would suppress a sibling WP's
    merged failure as "pre-existing" (fail-open) and report a since-fixed base
    failure as a new regression. The fork point is the code the lane actually
    started from. Local refs only (no fetch). When the lane workspace or the
    merge-base cannot be resolved this falls back to ``base_ref`` (the base tip)
    and logs a warning.
    """
    fork_point: str | None
    try:
        worktree = _mt_resolve_pre_review_workspace(st)
        fork_point = git_merge_base(worktree, "HEAD", base_ref) if worktree is not None else None
    except Exception as exc:  # noqa: BLE001 — fail-open: merge-base trouble degrades to the base tip, never refuses the move
        logger.warning("Baseline fork-point lookup failed for %s (%s)", st.task_id, exc)
        fork_point = None
    if fork_point is None:
        logger.warning(
            "Could not resolve the merge-base of %s's lane with %s; capturing the baseline at the base branch tip.",
            st.task_id,
            base_ref,
        )
        return base_ref
    return str(fork_point)


def _mt_capture_baseline_if_missing(st: _MoveTaskState) -> None:
    """#6062: lazily capture-and-commit the WP's baseline on the
    ``in_progress -> for_review`` edge when it was not captured yet.

    Baseline capture moved OFF the ``agent action implement`` claim path (a
    claim must return promptly and never run the project's suite) to here — the
    point where the pre-review gate consumes the baseline. Because the claim no
    longer captures, the artifact is ABSENT on the first ``for_review`` of a WP,
    so the configured suite runs synchronously here then; the step is a no-op on
    re-entry (a rework → ``for_review`` cycle finds the committed artifact) and
    when ``review.test_command`` is unconfigured. It runs AFTER the
    skip-escape-hatch check in :func:`_mt_run_transition_gates`, so a skipped
    gate also skips capture.

    The baseline is captured at the lane's merge-base with its base branch
    (:func:`_mt_baseline_capture_ref`), not the base's current tip; the SHA it
    was taken at is the artifact's ``base_commit``.

    Serialization: the capture is LOCK-FREE (``_run_raw_command(serialize=False)``
    in an isolated detached worktree), so concurrent captures from different
    lanes do not queue on ``pre-review-gate-run.lock``. What stays serialized is
    the ``for_review`` HEAD run that follows in the gate (#2493): it still takes
    that machine-wide lock, so a ``for_review`` move can wait on another lane's
    head run, but never because of a baseline capture.

    Fail-open (FR-013, mirroring :func:`_mt_fail_open_gate`): a fault — an
    ambiguous ``_resolve_wp_slug``, a malformed ``meta.json`` in the placement
    seam, a capture error — NEVER refuses the ``for_review`` move. It degrades to
    no baseline, and the gate's own LOAD side then yields ``UNVERIFIED_BASELINE``
    (a warn). ``KeyboardInterrupt`` is deliberately NOT caught.
    """
    if st.old_lane != Lane.IN_PROGRESS or st.target_lane != Lane.FOR_REVIEW:
        return
    try:
        baseline_dir, wp_slug, artifact_path = _mt_baseline_artifact_location(st)
        if artifact_path.exists():
            baseline = _mt_resolve_gate_baseline(st)
            if baseline is not None:
                return
        from specify_cli.cli.commands.agent.workflow_executor import capture_and_commit_baseline

        capture_and_commit_baseline(
            workspace_path=st.main_repo_root,
            target_branch=_mt_baseline_capture_ref(st, st.review_base_ref or st.target_branch),
            normalized_wp_id=st.task_id,
            mission_slug=st.mission_slug,
            feature_dir=baseline_dir,
            wp_slug=wp_slug,
            main_repo_root=st.main_repo_root,
            # #6062: never let a baseline notice corrupt a --json move-task envelope;
            # the move-task path emits console only when not json_output.
            quiet=st.json_output,
            owned=st.owned,
            test_timeout=_mt_review_test_timeout(st),
        )
    except Exception as exc:  # noqa: BLE001 — #6062 fail-open: a capture-prep fault must never refuse the for_review move (same contract as the LOAD-side three-catch)
        logger.warning(
            "Lazy baseline capture skipped for %s (%s); the pre-review gate will degrade to an unverified baseline.",
            st.task_id,
            exc,
        )


def _mt_build_transition_gate_context(
    st: _MoveTaskState,
    inputs: _TransitionGateInputs,
    *,
    status_observer: pre_review_gate.GateStatusObserver | None = None,
) -> TransitionGateContext:
    """Assemble the ``TransitionGateContext`` handed to every handler (data-model §8)."""
    return TransitionGateContext(
        changed_files=inputs.changed_files,
        scope_source=_mt_resolve_scope_source(inputs.scope_source_root),
        baseline=_mt_resolve_gate_baseline(st),
        repo_root=inputs.gate_repo_root,
        force=st.force,
        from_lane=st.old_lane,
        to_lane=st.target_lane,
        status_observer=status_observer,
        test_timeout_seconds=_mt_review_test_timeout(st),
        run_env=inputs.run_env(),
    )


def _mt_fail_open_gate(
    run: Callable[[], pre_review_gate.GateVerdict],
    *,
    changed_files: tuple[str, ...] = (),
) -> pre_review_gate.GateVerdict:
    """Run a gate-execution callable under the incumbent three-catch fail-open (T041/FR-013).

    Mirrors the incumbent's three-catch verbatim:
    ``KeyboardInterrupt`` → terminal ``CANCELLED``; ``GateAuthoritiesUnavailable``
    → unverified ``NO_COVERAGE`` warn (the erroneous-activation degrade, #2534);
    any other ``Exception`` → unverified ``NO_COVERAGE`` warn. Guarantees a gate
    fault yields exactly ONE verdict and never escapes move-task — whichever
    precedence tier produced the callable (a bound handler OR the FR-004 explicit
    override scope). The override tier is just another gate-execution path, so it
    MUST fail open here too; a bare ``KeyboardInterrupt`` in the override runner
    escaping to exit 130 would breach the terminal-CANCELLED hard-stop invariant.
    """
    try:
        return run()
    except KeyboardInterrupt:
        return _mt_cancelled_verdict()
    except pre_review_gate.GateAuthoritiesUnavailable as exc:
        return _mt_empty_scope_verdict(
            f"gate authorities unavailable — unverified: {exc}",
            excluded_scope_files=changed_files,
        )
    except Exception as exc:  # noqa: BLE001 — FR-013 per-handler fail-open (never break move-task)
        return _mt_empty_scope_verdict(f"pre-review gate evaluation failed — unverified: {exc}")


def _mt_dispatch_one_gate(
    binding: GateBinding,
    ctx: TransitionGateContext,
    handler_lookup: Callable[[str], GateHandler],
) -> pre_review_gate.GateVerdict:
    """Dispatch ONE bound handler under the shared three-catch fail-open (T041).

    Each fault yields exactly ONE verdict and never crosses into another handler.
    """
    return _mt_fail_open_gate(
        lambda: handler_lookup(binding.handler).run(ctx),
        changed_files=ctx.changed_files,
    )


def _mt_dispatch_transition_gates(
    bindings: Sequence[GateBinding],
    ctx: TransitionGateContext,
    *,
    handler_lookup: Callable[[str], GateHandler] = get_gate_handler,
) -> list[pre_review_gate.GateVerdict]:
    """Dispatch each active binding in the resolver's stable order (FR-004/008).

    ``get_gate_handler(b.handler).run(ctx)`` per binding (never a bare
    ``GATE_REGISTRY[name]``); order is the stable sort the resolver already
    applied, so aggregation precedence is deterministic (NFR-001).
    """
    return [_mt_dispatch_one_gate(binding, ctx, handler_lookup) for binding in bindings]


_PRE_REVIEW_GATE_RUNNING_NOTICE = "[cyan]Pre-review regression gate: running scoped tests at head (may take a few minutes)...[/cyan]"


def _mt_human_gate_status_observer(_tasks: Any) -> pre_review_gate.GateStatusObserver:
    """Build the sole human renderer for engine-owned gate status events.

    The callback is presentation-only: it cannot classify a scope, decide a
    verdict, or mutate transition state. JSON callers never construct it.
    """

    def _observe(event: pre_review_gate.GateStatusEvent) -> None:
        if isinstance(event, pre_review_gate.ScopeAssessed):
            assessment = event.assessment
            targets = ", ".join(assessment.scope_identity.normalized_targets) or "(empty)"
            suffix = ""
            if assessment.classification.value == "unknown":
                suffix = "; no reviewed metadata matches, so validation will run under the existing timeout"
            _tasks.console.print(
                "[cyan]Pre-review gate scope assessment: "
                f"{assessment.classification.value}; targets={targets}; "
                f"effective budget={assessment.effective_budget_seconds:g}s{suffix}[/cyan]"
            )
            return

        elapsed = event.observed_elapsed_seconds
        if elapsed <= 0:
            _tasks.console.print(f"[cyan]Pre-review gate validation started; phase={event.phase}; elapsed={elapsed:g}s[/cyan]")
            return
        _tasks.console.print(f"[cyan]Pre-review gate still running; phase={event.phase}; elapsed={elapsed:g}s[/cyan]")

    return _observe


def _mt_collect_transition_gate_verdicts(
    st: _MoveTaskState,
    inputs: _TransitionGateInputs,
    _tasks: Any,
) -> list[pre_review_gate.GateVerdict]:
    """Resolve the FR-004 precedence tier, then the bindings, and return the verdict list.

    Precedence, mirroring the incumbent (NFR-001): an explicit operator override
    (frontmatter ``pre_review_test_scope`` > config ``pre_review_test_command``)
    IS the test scope — it bypasses BOTH the changed-file census AND doctrine
    binding resolution, evaluated through the shared
    :func:`_mt_pre_review_gate_with_override_scope` tier. WP09's first inversion
    dropped this tier (it never consulted the override), silently ignoring every
    operator-pinned scope; restoring it is part of full incumbent fidelity.

    Absent an override: a cheap short-circuit first — an empty changed-file set
    means there is nothing to gate, so it degrades to a single ``NO_COVERAGE``
    warn WITHOUT loading the activation graph (bounded cost, NFR-005). The reason
    that empty-diff arm records is selected by
    :func:`_mt_empty_changed_files_reason`: a planning-lane WP's change is
    committed on the very branch the gate diffs against (the one checked out in
    the repository root checkout), so the gate genuinely has no workspace diff to
    inspect and must SAY that (#6792) rather than claim no files changed.
    #7547: only the two run tiers (the override tier, and dispatch after the
    declared check) build and probe the lane test invocation, just before they
    run; a foreign tree there yields one ``FOREIGN_TREE`` verdict and nothing
    runs. Every arm that runs no test returns exactly what it did before, with
    no probe and no evidence tree.
    A resolution with no active binding (no contract / no binding / not activated)
    returns the resolver's **distinguishable** ``NO_COVERAGE`` reason
    (FR-008/012), never a silent vanish. A resolution WITH active bindings but
    no declared gate command (``review.test_command`` unset and no override
    above) returns one quiet ``SKIPPED`` verdict instead of dispatching (#3821):
    the built-in binding ships with the ``software-dev`` review contract, so
    binding resolution alone cannot tell a declared gate from an undeclared one.
    """
    wp = getattr(st, "wp", None)
    status_observer = None if st.json_output else _mt_human_gate_status_observer(_tasks)
    override_targets = _mt_pre_review_scope_override(wp.frontmatter, st.repo_root) if wp is not None else None
    if override_targets is not None:
        foreign = _mt_probe_lane_before_run(st, inputs)
        if foreign is not None:
            return [foreign]
        if not st.json_output:
            _tasks.console.print(_PRE_REVIEW_GATE_RUNNING_NOTICE)
        return [
            _mt_fail_open_gate(
                lambda: _mt_pre_review_gate_with_override_scope(
                    override_targets,
                    repo_root=inputs.gate_repo_root,
                    timeout=_mt_review_test_timeout(st),
                    baseline=_mt_resolve_gate_baseline(st),
                    status_observer=status_observer,
                    run_env=inputs.run_env(),
                ),
                changed_files=inputs.changed_files,
            )
        ]
    if not inputs.changed_files:
        return [_mt_empty_scope_verdict(_mt_empty_changed_files_reason(st))]
    resolution = _mt_resolve_active_gate_bindings(st)
    if not resolution.active:
        return [_mt_empty_scope_verdict(resolution.reason)]
    if not _mt_pre_review_gate_declared(inputs.scope_source_root):
        # #3821: the binding resolved ACTIVE (it ships built-in with the
        # ``software-dev`` review contract), but this repo has declared no
        # command for any handler to run — the gate does not fire here.
        return [_mt_not_declared_skip_verdict()]
    foreign = _mt_probe_lane_before_run(st, inputs)
    if foreign is not None:
        return [foreign]
    if not st.json_output:
        _tasks.console.print(_PRE_REVIEW_GATE_RUNNING_NOTICE)
    ctx = _mt_build_transition_gate_context(st, inputs, status_observer=status_observer)
    return _mt_dispatch_transition_gates(list(resolution.active), ctx)


def _mt_resolve_transition_gate_inputs(
    st: _MoveTaskState,
) -> tuple[_TransitionGateInputs, tuple[str, ...] | None]:
    """Resolve the workspace, dirty-path baseline, and changed-files SSOT (unchanged).

    Returns ``(inputs, dirty_before)``: ``dirty_before`` is the transient
    pre-dispatch dirty-path snapshot used later to enrol whatever a gate's
    subprocess creates (:func:`_mt_run_transition_gates`) — it is not part of
    the shared :class:`_TransitionGateInputs` surface.
    """
    worktree_path = _mt_resolve_pre_review_workspace(st)
    dirty_before = _mt_pre_review_dirty_paths(worktree_path) if worktree_path is not None else ()
    changed_files = _mt_pre_review_changed_files(worktree_path, st.review_base_ref or st.target_branch) if worktree_path is not None else ()
    inputs = _TransitionGateInputs(
        worktree_path=worktree_path,
        changed_files=changed_files,
        gate_repo_root=worktree_path or st.main_repo_root,
        scope_source_root=_mt_config_authority_root(st),
    )
    return inputs, dirty_before


def _mt_probe_lane_before_run(st: _MoveTaskState, inputs: _TransitionGateInputs) -> pre_review_gate.GateVerdict | None:
    """Build, probe and record the lane test evidence just before a run tier runs (#7547).

    Returns the ``FOREIGN_TREE`` verdict when the probe proved the run would
    load another tree's code (nothing runs then), else ``None`` and the run
    proceeds with the invocation's environment.
    """
    invocation, evidence_tree = _mt_lane_test_evidence(st, inputs.worktree_path)
    inputs.lane_evidence.invocation = invocation
    inputs.lane_evidence.evidence_tree = evidence_tree
    if evidence_tree is None or not inputs.probe_is_foreign:
        return None
    return _mt_foreign_tree_verdict(evidence_tree)


def _mt_lane_test_evidence(
    st: _MoveTaskState,
    worktree_path: Path | None,
) -> tuple[LaneTestInvocation | None, EvidenceTree | None]:
    """Build and probe the lane test invocation, then capture the evidence tree (#7547).

    Called by :func:`_mt_probe_lane_before_run` only, just before a test run. ``(None, None)`` for no workspace and for a
    planning-lane WP (its workspace is the repository root checkout, which has
    no lane environment to verify); which workspaces get an invocation is
    decided by :func:`workspace_lane_test_invocation`, given this module's
    planning verdict. Fail-open (C-003): any ``Exception`` while
    building, probing or capturing degrades to ``(None, None)`` -- the gate then
    behaves as it did before the probe existed and never refuses.
    ``KeyboardInterrupt`` is left to the resolution phase's terminal
    ``CANCELLED`` envelope.

    The test command comes from the config authority root (the repository root
    checkout or the owned checkout), never the lane, so a lane's stale config
    cannot change it. The lane identity is the one the workspace resolution
    just recorded on ``st`` (``None`` for an owned checkout).
    """
    if worktree_path is None:
        return None, None
    # Annotated local: ``WorkProductKind`` surfaces as ``Any`` under ``follow_imports = "skip"``.
    planning_artifact_mode: str = WorkProductKind.PLANNING_ARTIFACT.value
    try:
        invocation: LaneTestInvocation | None = workspace_lane_test_invocation(
            worktree_path,
            config_root=_mt_config_authority_root(st),
            mission_slug=st.mission_slug,
            lane_id=getattr(st, "pre_review_lane_id", None),
            resolution_kind=getattr(st, "pre_review_resolution_kind", None),
            execution_mode=planning_artifact_mode if _mt_pre_review_planning_lane_wp(st) else None,
        )
        if invocation is None:
            return None, None
        if invocation.probe is None:  # probe=True always attaches one; no probe means no evidence (fail-open)
            return invocation, None
        evidence: EvidenceTree = capture_evidence_tree(worktree_path, invocation.probe, repo_root=st.main_repo_root)
    except Exception as exc:  # noqa: BLE001 — C-003 fail-open: evidence is advisory unless it proves a foreign tree
        logger.warning("Lane test invocation for %s could not be built (%s); recording no evidence tree.", st.task_id, exc)
        return None, None
    return invocation, evidence


def _mt_resolve_transition_gate_verdicts(
    st: _MoveTaskState, _tasks: Any
) -> tuple[_TransitionGateInputs | None, tuple[str, ...] | None, list[pre_review_gate.GateVerdict]]:
    """Run the pre-dispatch resolution phase under the SAME fail-open as :func:`_mt_fail_open_gate`.

    The incumbent (base ``e4ef6e850``) degraded a *resolution* fault to a
    ``NO_COVERAGE`` warn and PROCEEDED. The inverted hook only wrapped the
    dispatch/override tiers, so a fault in the pre-dispatch resolution phase —
    the deprecation warn, input resolution, or binding resolution + context build
    inside :func:`_mt_collect_transition_gate_verdicts` — escaped unwrapped to
    ``_do_move_task``'s outer ``except Exception`` and REFUSED the ``for_review``
    move (a fail-open→fail-closed regression + an unsanctioned third hard-stop),
    while a ``Ctrl-C`` (a ``BaseException``) slipped past that ``except Exception``
    entirely and exited 130 — the exact breach the terminal-``CANCELLED`` path
    exists to prevent. Routing resolution through the same three-catch restores
    C-003 / FR-013: ``KeyboardInterrupt`` → terminal ``CANCELLED``; any other
    ``Exception`` (malformed step-contract, unset org-pack env var, invalid DRG
    graph, malformed ``meta.json``/``"pending"`` sentinel, or ``warnings.warn``
    under ``-W error``) → exactly one visible ``NO_COVERAGE`` warn and PROCEED.

    Returns ``(inputs, dirty_before, verdicts)``; ``inputs`` is ``None`` when
    resolution raised before the workspace inputs were built (no changed/dirty
    paths to reconcile), in which case ``dirty_before`` is empty.
    """
    try:
        _mt_warn_pre_review_test_command_deprecated(st.main_repo_root)
        inputs, dirty_before = _mt_resolve_transition_gate_inputs(st)
        return inputs, dirty_before, _mt_collect_transition_gate_verdicts(st, inputs, _tasks)
    except KeyboardInterrupt:
        return None, (), [_mt_cancelled_verdict()]
    except pre_review_gate.GateAuthoritiesUnavailable as exc:
        return None, (), [_mt_empty_scope_verdict(f"gate authorities unavailable — unverified: {exc}")]
    except Exception as exc:  # noqa: BLE001 — FR-013 fail-open over resolution (never break move-task)
        return None, (), [_mt_empty_scope_verdict(f"pre-review gate resolution failed — unverified: {exc}")]


def _mt_gate_representative(aggregate: Any, verdicts: Sequence[pre_review_gate.GateVerdict]) -> pre_review_gate.GateVerdict:
    """The single verdict the metadata / block message render from.

    Deterministic and, for the half-A single-handler reality, always the one
    dispatched verdict: the terminal verdict if the decision is terminal, else
    the first refusing (``FOREIGN_TREE``, #7547) verdict, refused or forced past,
    else the first blocking (``NEW_FAILURES``) verdict, else the last verdict.
    """
    if aggregate.terminal_verdict is not None:
        return cast(pre_review_gate.GateVerdict, aggregate.terminal_verdict)
    if aggregate.refusing_verdicts:
        return cast(pre_review_gate.GateVerdict, aggregate.refusing_verdicts[0])
    if aggregate.blocking_verdicts:
        return cast(pre_review_gate.GateVerdict, aggregate.blocking_verdicts[0])
    if verdicts:
        return verdicts[-1]
    return _mt_empty_scope_verdict("no active gate bindings for this transition")


def _mt_translate_gate_verdicts(
    verdicts: Sequence[pre_review_gate.GateVerdict],
    *,
    block_enabled: bool,
    force: bool,
    evidence_tree: EvidenceTree | None = None,
) -> _TransitionGateEffect:
    """Aggregate the per-handler verdicts and render the observable effect (FR-014).

    Precedence (terminal > refusal > block > warn) lives in the pure
    :func:`aggregate_verdicts`; this helper only maps the aggregate onto the
    metadata / console / exit surface the incumbent produced, so the
    single-verdict path reproduces the base-captured parity tuple field-by-field
    (NFR-001).

    #7547: ``--force`` past a refusing (``FOREIGN_TREE``) verdict is a bypass
    whatever the block toggle says, and ``bypassed_refusal`` names it;
    ``evidence_tree`` is recorded when the hook captured one.
    """
    aggregate = aggregate_verdicts(verdicts, block_enabled=block_enabled, force=force)
    representative = _mt_gate_representative(aggregate, verdicts)
    blocked = aggregate.decision is AggregateDecision.BLOCK
    terminal = aggregate.decision is AggregateDecision.TERMINAL
    refused = aggregate.decision is AggregateDecision.REFUSE
    refusal_bypassed = force and bool(aggregate.refusing_verdicts)
    force_bypassed = (block_enabled and force and bool(aggregate.blocking_verdicts)) or refusal_bypassed
    metadata = _mt_pre_review_gate_metadata(
        representative,
        block_enabled=block_enabled,
        blocked=blocked,
        force_bypassed=force_bypassed,
        evidence_tree=evidence_tree,
        bypassed_refusal=_EVIDENCE_TREE_MISMATCH if refusal_bypassed else None,
    )
    if terminal or refused:
        metadata["transition_applied"] = False
    # #3821: a ``SKIPPED`` verdict renders NO console line, so the per-verdict
    # lines are filtered for ``None`` (the renderer's quiet-skip signal). The
    # incumbent's representative fallback only ever fired for an EMPTY
    # ``warnings`` sequence (every verdict rendered a line before #3821), so it
    # is preserved for exactly that case — an all-``SKIPPED`` set renders zero
    # lines, never a fallback line.
    rendered_warnings = tuple(_mt_pre_review_gate_console_warning(verdict, block_enabled=block_enabled) for verdict in aggregate.warnings)
    if rendered_warnings:
        console_lines = tuple(line for line in rendered_warnings if line is not None)
    else:
        representative_line = _mt_pre_review_gate_console_warning(representative, block_enabled=block_enabled)
        console_lines = () if representative_line is None else (representative_line,)
    return _TransitionGateEffect(
        metadata=metadata,
        console_lines=console_lines,
        representative=representative,
        blocked=blocked,
        terminal=terminal,
        should_exit=aggregate.should_exit,
        refused=refused,
    )


def _mt_emit_skipped_gate(st: _MoveTaskState, _tasks: Any, skip_reason: str) -> None:
    """Record + announce a skipped gate (escape hatch, #2573 FR-002)."""
    verdict = _mt_empty_scope_verdict(f"gate skipped — {skip_reason}")
    st.pre_review_gate_metadata = _mt_pre_review_gate_metadata(
        verdict,
        block_enabled=False,
        blocked=False,
        force_bypassed=False,
    )
    if not st.json_output:
        _tasks.console.print(f"[yellow]Pre-review regression gate: SKIPPED ({skip_reason})[/yellow]")


def _mt_emit_transition_gate_effect(
    st: _MoveTaskState,
    effect: _TransitionGateEffect,
    _tasks: Any,
) -> None:
    """Emit console + perform the three hard-stops (T041; #7547 refusal) from the aggregate effect."""
    if not st.json_output:
        for line in effect.console_lines:
            _tasks.console.print(line)
    if effect.terminal:
        outcome_value = effect.representative.outcome.value
        _tasks._output_error(
            st.json_output,
            f"Pre-review regression gate {outcome_value}; transition not applied",
            diagnostic={
                "result": "error",
                "error": f"pre-review gate {outcome_value}",
                "transition_applied": False,
                "pre_review_gate": st.pre_review_gate_metadata,
            },
        )
        raise typer.Exit(1)
    if effect.refused:
        refusal_message = _mt_foreign_tree_refusal_message(effect.representative)
        _tasks._output_error(
            st.json_output,
            refusal_message,
            diagnostic={
                "result": "error",
                "error_code": _EVIDENCE_TREE_MISMATCH,
                "error": refusal_message,
                "transition_applied": False,
                "pre_review_gate": st.pre_review_gate_metadata,
            },
        )
        raise typer.Exit(1)
    if effect.blocked:
        block_message = _mt_pre_review_gate_block_message(effect.representative)
        _tasks._output_error(
            st.json_output,
            block_message,
            diagnostic={
                "result": "error",
                "error": block_message,
                "transition_applied": False,
                "pre_review_gate": st.pre_review_gate_metadata,
            },
        )
        raise typer.Exit(1)


def _mt_run_transition_gates(st: _MoveTaskState) -> None:
    """FR-009/013/014: the inverted, doctrine-resolved transition gate.

    Generalizes the incumbent ``_mt_run_pre_review_gate``: instead of a
    hardcoded call to ``evaluate_pre_review_gate``, it resolves WHICH named
    handlers the repo's active doctrine binds to the current lane edge (WP06's
    ``resolve_gate_bindings_for_transition`` + WP04's ``GATE_REGISTRY``),
    dispatches each with per-handler fail-open (T041), and aggregates via WP08's
    pure ``aggregate_verdicts`` (T040). A thin orchestrator: the join and the
    aggregation are the pure functions it merely calls (NFR-006).

    Runs ONLY for ``for_review`` moves, right after ``_mt_run_decision`` in
    ``_do_move_task`` — AFTER every pre-existing guard clears and BEFORE the
    transition is emitted/committed. Purely additive after the guard sequence:
    the two hard-stops (terminal interruption; opt-in ``NEW_FAILURES`` block) are
    the only non-local exits, and every handler-execution error degrades to one
    visible ``NO_COVERAGE`` warn (C-003).
    """
    if st.target_lane != Lane.FOR_REVIEW:
        return
    from specify_cli.cli.commands.agent import tasks as _tasks

    # #2573 FR-002: the opt-out escape hatch — checked BEFORE touching the
    # workspace or WP frontmatter, so a skip never resolves a lane workspace,
    # diffs changed files, or spawns the scoped pytest subprocess.
    skip_reason = _mt_pre_review_gate_skip_reason(st)
    if skip_reason is not None:
        _mt_emit_skipped_gate(st, _tasks, skip_reason)
        return

    # Invalid declared budgets are configuration errors, not fail-open handler faults.
    # Validate before either subprocess and before the broad handler exception seam.
    _mt_review_test_timeout(st)

    # #6062: lazily capture the baseline here (capture-if-missing) now that the
    # claim path no longer does — BEFORE the gate below loads it. Idempotent and
    # best-effort; a no-op when already captured or when the gate will be
    # skipped (handled above).
    _mt_capture_baseline_if_missing(st)

    assert st.wp is not None
    inputs, dirty_before, verdicts = _mt_resolve_transition_gate_verdicts(st, _tasks)
    worktree_path = inputs.worktree_path if inputs is not None else None
    byproduct_snapshots = _mt_enrol_gate_byproducts(worktree_path, dirty_before)
    st.gate_byproducts = _mt_gate_created_paths(worktree_path, dirty_before)
    block_enabled = _mt_pre_review_block_enabled(st.repo_root)
    effect = _mt_translate_gate_verdicts(
        verdicts,
        block_enabled=block_enabled,
        force=st.force,
        evidence_tree=inputs.evidence_tree if inputs is not None else None,
    )
    # IC-07f (WP16): the enrolment above is the compensator's snapshot leg
    # (``{path: None}`` for a subprocess-created path — the pre-transaction
    # state the compensator restores to). Committed on success means simply
    # NOT restoring: the created bytes stay put. On the hard-stops
    # (terminal interruption, #7547 refusal, opt-in block) the step aborts, so the SAME
    # single restore path the merge executor and the coordination transaction
    # use (:func:`restore_generated_artifact_snapshots`) unlinks them —
    # genuinely reverted, not merely detected-and-abandoned.
    if byproduct_snapshots and effect.should_exit:
        restore_generated_artifact_snapshots(byproduct_snapshots)
    st.pre_review_gate_metadata = effect.metadata
    _mt_emit_transition_gate_effect(st, effect, _tasks)


def _mt_gate_created_paths(worktree_path: Path | None, dirty_before: tuple[str, ...] | None) -> dict[str, Path]:
    """The paths that became dirty in the lane while the gate's test run ran: relative path -> lexical absolute path (#7876).

    Lexical on purpose: a symlink the run created names itself, never its target. A test run's
    output is not a deliverable: the ``for_review`` auto-commit takes it only where it matches the
    work package's ``owned_files``, and sets an untracked unowned one aside in the git common directory,
    never deleting it (``_mt_keep_owned_lane_deliverables``): it may be the implementer's own. An unknown snapshot on either side yields nothing.
    """
    if worktree_path is None or dirty_before is None:
        return {}
    dirty_after = _mt_pre_review_dirty_paths(worktree_path)
    if dirty_after is None:
        return {}
    return {rel: worktree_path / rel for rel in sorted(set(dirty_after) - set(dirty_before))}


def _mt_enrol_gate_byproducts(worktree_path: Path | None, dirty_before: tuple[str, ...] | None) -> dict[Path, bytes | None]:
    """Enrol any path a bound gate's subprocess created into the owner (C3).

    A gate handler may spawn a scoped pytest run that creates cache/coverage
    byproducts inside the WP's own worktree. Diffing the post-dispatch dirty
    set against ``dirty_before`` (captured pre-dispatch) yields exactly the
    paths the subprocess created (:func:`subprocess_created_paths`, the SAME
    owner helper the merge executor and the coordination transaction use).
    Enrolling them (:func:`enroll_subprocess_byproducts`) snapshots their
    absent pre-transaction state and returns it — the caller (
    :func:`_mt_run_transition_gates`) routes that snapshot through the single
    restore compensator on the abort/block path, so the byproduct is
    genuinely committed on success and reverted on abort, never merely
    detected and abandoned.
    """
    if worktree_path is None or dirty_before is None:
        return {}
    dirty_after = _mt_pre_review_dirty_paths(worktree_path)
    if dirty_after is None:
        # Fail closed (FR-013): with either snapshot unknown, the byproduct set is
        # unknowable, and the abort compensator UNLINKS what it enrols. Enrol nothing.
        return {}
    created = subprocess_created_paths(
        (worktree_path / rel for rel in dirty_before),
        (worktree_path / rel for rel in dirty_after),
    )
    if not created:
        return {}
    # Annotated local: mypy runs with ``follow_imports = "skip"`` on this
    # quarantined module, so the cross-module call surfaces as ``Any`` here;
    # pinning it re-establishes the known concrete return type without a
    # suppression (mirrors ``_mt_resolve_pre_review_workspace``'s own idiom).
    snapshots: dict[Path, bytes | None] = enroll_subprocess_byproducts(created, trusted_roots=(worktree_path,))
    return snapshots


def _mt_run_pre_review_gate(st: _MoveTaskState) -> None:
    """Thin forwarder onto the inverted hook :func:`_mt_run_transition_gates`.

    Kept as a real, exported symbol (frozen compat surface, squad P-F1) and as
    the ``_do_move_task`` call-site target so the observability monkeypatch that
    binds ``_mt_run_pre_review_gate`` by name keeps intercepting. Do NOT repoint
    the call site at ``_mt_run_transition_gates`` — that would no-op the patch.
    """
    return _mt_run_transition_gates(st)
