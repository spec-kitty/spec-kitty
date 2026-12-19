"""CLI command for ``spec-kitty next``.

FR-008 / T031 note: The `next` command dispatches mission-step actions via
``decide_next()``. In the 3.2.x baseline, mission-step invocations (specify,
plan, tasks, implement, review, merge, accept) are opened OUT-OF-PROCESS by
the agent that reads the decision — not by this command directly.

Therefore, this command does NOT open InvocationRecord objects itself.

When a future integration has `next` open an InvocationRecord directly (e.g.
for agent-mode automation), it should use:
    derive_mode(f"next.{action}")  -> ModeOfWork.MISSION_STEP
for any of: next.specify, next.plan, next.tasks, next.implement,
            next.review, next.merge, next.accept

The mapping is registered in _ENTRY_COMMAND_MODE (modes.py).
TODO(future): wire derive_mode(f"next.{action}") when InvocationRecord is
opened directly from the next command.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import io
import importlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from mission_runtime import MissionArtifactKind, placement_seam

# checkout_ownership and owned_mission are only reachable once ownership is
# validated (``--owned-checkout`` or flagless adoption); they stay deferred
# behind ``_owned_checkout``'s own lazy imports so the ``next --help`` no-op
# path never loads them (tests/specify_cli/next/test_next_import_footprint.py).
if TYPE_CHECKING:
    from collections.abc import Iterator

    from mission_runtime import OwnedCheckout
    from runtime.next.next_invocation_lifecycle import MissionNextInvokedWrite
    from runtime.next.decision import AnalysisCurrency, AnalysisVerdict, Decision
    from specify_cli.context.mission_resolver import MissionListing
    from specify_cli.decisions.models import DecisionError

from specify_cli.cli.commands._owned_checkout import (
    OwnedCheckoutOption,
    echo_stale_copy_warning,
    emit_owned_refusal,
    resolve_owned_or_adopt,
    stale_copy_payload,
)
from specify_cli.core.context_validation import require_main_repo
from specify_cli.core.paths import (
    MissionMetaReadError,
    UnsafePathSegmentError,
    get_main_repo_root,
    locate_project_root,
)


def maybe_emit_runtime_pkg_notice() -> None:
    """Lazy forwarder to the runtime-package notice (kept patchable on this module).

    ``runtime.next`` pulls ``charter.activation`` and the runtime schema onto the
    ``--help`` path, so the real import happens only when ``next`` runs (#5991).
    """
    from runtime.next._runtime_pkg_notice import maybe_emit_runtime_pkg_notice as _emit

    _emit()


def _valid_results() -> tuple[str, ...]:
    """The accepted ``--result`` values, imported lazily (#5991)."""
    from runtime.next.decision import VALID_RESULT_VALUES

    return VALID_RESULT_VALUES


def _analysis_verdict(freshness) -> AnalysisVerdict:
    """Reduce an ``AnalysisFreshness`` to the runtime's two-field verdict (WP07, FR-016).

    A stale report names one entry per stale input; when no input is to blame
    (carrier format, unreadable frontmatter, unqualified transaction) the
    freshness reason stands in, so a stale verdict is never nameless.
    """
    from runtime.next.decision import AnalysisVerdict

    if freshness.ok:
        return AnalysisVerdict("current")
    if freshness.missing:
        return AnalysisVerdict("missing")
    stale_inputs = tuple(sorted(freshness.mismatches)) or ((freshness.reason,) if freshness.reason else ())
    return AnalysisVerdict("stale", stale_inputs)


def analysis_currency_for(
    mission_slug: str,
    repo_root,
    *,
    owned: OwnedCheckout | None = None,
) -> AnalysisCurrency:
    """The injected analysis-currency check for ``mission_slug`` (C-001, B4).

    The runtime imports nothing from ``specify_cli``; this closes over the
    mission and wraps ``analysis_report.check_analysis_report_current`` -- the
    same check the implement gate (``agent action implement``) runs, over the
    same PRIMARY-partition directory ``record-analysis`` writes to. The
    directory is resolved when the runtime calls the check, so a step that
    never needs it resolves nothing.
    """

    def _check() -> AnalysisVerdict:
        from specify_cli.analysis_report import check_analysis_report_current

        feature_dir = placement_seam(repo_root, mission_slug, owned=owned).read_dir(MissionArtifactKind.ANALYSIS_REPORT)
        freshness_root = owned.owned_root if owned is not None else repo_root
        return _analysis_verdict(check_analysis_report_current(feature_dir, freshness_root, charter_root=owned.owned_root if owned is not None else None))

    return _check


def decide_next(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root,
    *,
    owned: OwnedCheckout | None = None,
):
    """Patchable lazy wrapper for the next mutation engine.

    The one place the analysis-currency check is injected (B4): every caller
    that advances a software-dev run -- this command and the orchestrator-api
    ``answer-decision`` verb -- goes through here, so none can skip it.
    """
    from runtime.next.decision import decide_next as _decide_next

    analysis_currency = analysis_currency_for(mission_slug, repo_root, owned=owned)
    if owned is None:
        return _decide_next(agent, mission_slug, result, repo_root, analysis_currency=analysis_currency)
    return _decide_next(agent, mission_slug, result, repo_root, owned=owned, analysis_currency=analysis_currency)


def _runtime_bridge_module():
    """Return the patched bridge when tests/consumers installed one."""
    return sys.modules.get("runtime.next.runtime_bridge") or importlib.import_module("runtime.next.runtime_bridge")


def _emit_design_refusal(exc: object, mission_slug: str, json_output: bool) -> None:
    """Surface a design-authoring refusal as the single-JSON error contract.

    In ``--json`` mode the payload is the only document on stdout (native notices
    stay on stderr), so the orchestrator-api projection's single-document decode
    keeps working and maps ``reason`` to the typed ``DesignError`` code. In human
    mode the refusal goes to stderr.
    """
    code = getattr(exc, "code", "DESIGN_REQUEST_INVALID")
    message = getattr(exc, "message", str(exc))
    details = getattr(exc, "details", {})
    if json_output:
        payload: dict[str, object] = {"kind": "error", "error": message, "reason": code, "mission_slug": mission_slug}
        if details:
            payload["details"] = details
        print(json.dumps(payload))
    else:
        print(f"Error: {message} ({code})", file=sys.stderr)


def _refuse_without_governance(project_root: object, mission_slug: str, json_output: bool) -> None:
    """Advancing hands the next step to a performer: consult an established provider first.

    Refuses before any run state moves when the provider refuses, or is unavailable
    under the project's ``on_unavailable: refuse``; under ``report`` it continues and
    says so on stderr. Query mode never asks.
    """
    from pathlib import Path as _Path

    from specify_cli.core.governance_provider import GovernanceRefusal, gap_notice, preflight

    operation = f"spec-kitty next for {mission_slug}"
    try:
        guidance = preflight(_Path(str(project_root)), mission_type=None, action=None, operation=operation)
    except GovernanceRefusal as exc:
        _emit_design_refusal(_Refusal(code=exc.error_code, message=str(exc)), mission_slug, json_output)
        raise typer.Exit(1) from exc
    notice = gap_notice(guidance, operation)
    if notice:
        print(notice, file=sys.stderr)


@dataclass(frozen=True)
class _Refusal:
    code: str
    message: str


@contextlib.contextmanager
def _api_authoring_completion_gate(
    mission_slug: str,
    repo_root: object,
    json_output: bool,
    *,
    result: str | None,
    owned: OwnedCheckout | None,
) -> Iterator[None]:
    """Render ``design.validation.api_authoring_completion_gate`` refusals (#5879).

    Only a ``--result success`` completion is gated. The authority (marker, lock,
    proof) lives in the design seam; a refusal is surfaced here as the
    single-JSON error contract and ``typer.Exit(1)`` BEFORE the body mutates.
    """
    if result != "success":
        yield
        return
    from specify_cli.design.errors import DesignError
    from specify_cli.design.validation import api_authoring_completion_gate

    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(api_authoring_completion_gate(Path(str(repo_root)), mission_slug, owned=owned))
        except DesignError as exc:
            _emit_design_refusal(exc, mission_slug, json_output)
            raise typer.Exit(1) from exc
        yield


def _legacy_main_repo_guard() -> None:
    """The unchanged syntactic ``.worktrees`` guard (US7-AS2/AS3), as a callable fall-through.

    ``require_main_repo`` names the command in its refusal text from the wrapped
    function's ``__name__``; the local function below carries the historical
    ``next_step`` so the refusal stays byte-for-byte identical.
    """

    def next_step() -> None:  # pragma: no cover - body never runs; only its name is used
        return None

    require_main_repo(next_step)()


def _resolve_next_owned(
    owned_checkout: OwnedCheckoutOption,
    mission: str | None,
    ambient_root: Path | None,
    json_output: bool,
) -> OwnedCheckout | None:
    """Mint the ownership fact for ``next`` exactly once, or fall through to the legacy guard.

    FR-002/FR-003/FR-021: the SINGLE call site of ``resolve_owned_or_adopt``
    for ``next`` -- an explicit ``--owned-checkout`` is validated, a flagless
    call from inside a valid owned checkout is adopted, and anything else
    (lane/coordination worktree, a checkout the validator rejects, the
    repository root) yields ``None`` and meets the UNCHANGED legacy
    ``.worktrees`` guard. A refusal exits fail-closed with the typed code in
    the C2 owned refusal ``{ok: false, error: {code, message}}`` (ADR 2026-10-27-2).
    """
    from mission_runtime import ActionContextError
    from specify_cli.core.owned_mission import NEXT_OWNED_TOPOLOGIES, OwnedMissionSelectionRequired

    if ambient_root is None:
        if owned_checkout is None:
            _legacy_main_repo_guard()
        return None
    handle = mission.strip() if isinstance(mission, str) and mission.strip() else None
    try:
        owned = resolve_owned_or_adopt(
            ambient_root,
            owned_checkout,
            handle,
            cwd=Path.cwd(),
            allowed_topologies=NEXT_OWNED_TOPOLOGIES,
            discover_sole=True,
        )
    except OwnedMissionSelectionRequired as exc:
        # Handle-less `next --owned-checkout P`: the minter discovered zero / several
        # missions inside the CLAIMED checkout (after its single claim check).
        _emit_missing_handle_discovery(MissingHandleDiscovery(exc.listings), json_output)
        raise typer.Exit(1) from exc
    except ActionContextError as exc:
        emit_owned_refusal(exc, json_output=json_output)
    if owned is None and owned_checkout is None:
        _legacy_main_repo_guard()
    return owned


def _resolve_slug_or_exit(mission: str | None, repo_root: Path, json_output: bool, *, owned: OwnedCheckout | None) -> str:
    """Resolve the mission slug, rendering every typed resolution failure and exiting non-zero."""
    from runtime.next.runtime_bridge import MissionNotFoundError as _MissionNotFoundError
    from specify_cli.missions._read_path_resolver import (
        StatusReadPathNotFound as _StatusReadPathNotFound,
    )

    try:
        return _resolve_mission_slug(mission, repo_root, owned=owned)
    except MissingHandleDiscovery as _exc:
        # FR-006..FR-012 / C5: 0 -> specify nudge; >1 -> listing. Never a
        # usage error; always a non-zero exit distinct from typer's exit 2.
        _emit_missing_handle_discovery(_exc, json_output)
        raise typer.Exit(1) from _exc
    except _StatusReadPathNotFound as _exc:
        # FR-001 / C-IC02: preserve the typed read-path error (code + checked
        # paths + read-path remediation) instead of collapsing to MISSION_NOT_FOUND.
        _emit_read_path_error(_exc, json_output)
        raise typer.Exit(1) from _exc
    except _MissionNotFoundError as _exc:
        _emit_mission_not_found_error(_exc.handle, json_output)
        raise typer.Exit(1) from _exc
    except UnsafePathSegmentError as _exc:
        # #2878: a traversal-shaped --mission value trips the safe-path-segment
        # guard (assert_safe_path_segment, reached through the placement seam
        # inside _resolve_mission_slug) and raises UnsafePathSegmentError, which the
        # _StatusReadPathNotFound/_MissionNotFoundError handlers above do not
        # cover. Convert it to merge's clean typed-error surface
        # (_resolve_slug_or_exit, cli/commands/merge.py): canonical diagnostic +
        # exit 2, never a raw traceback.
        _emit_unsafe_mission_slug_error(_exc, json_output)
        raise typer.Exit(2) from _exc
    except ValueError as _exc:
        _emit_internal_resolution_error(_exc, json_output)
        raise typer.Exit(2) from _exc


def next_step(
    agent: Annotated[str | None, typer.Option("--agent", help="Agent name (required for advancing mode)")] = None,
    result: Annotated[
        str | None,
        typer.Option(
            "--result",
            help=("Result of previous step: success|failed|blocked. If omitted, returns current state without advancing (query mode)."),
        ),
    ] = None,
    mission: Annotated[str | None, typer.Option("--mission", help="Mission slug")] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Output JSON decision only")] = False,
    answer: Annotated[str | None, typer.Option("--answer", help="Answer to a pending decision")] = None,
    decision_id: Annotated[str | None, typer.Option("--decision-id", help="Decision ID (required if multiple pending)")] = None,
    owned_checkout: OwnedCheckoutOption = None,
) -> None:
    """Decide and emit the next agent action for the current mission.

    Agents call this command repeatedly in a loop.  The system inspects the
    mission state machine, evaluates guards, and returns a deterministic
    decision with an action and prompt file.

    Examples:
        spec-kitty next --mission 034-my-feature --json                            # query mode
        spec-kitty next --agent claude --mission 034-my-feature --result success --json
        spec-kitty next --agent codex --mission 034-my-feature
        spec-kitty next --agent gemini --mission 034-my-feature --result failed --json
        spec-kitty next --agent claude --mission 034-my-feature --answer "yes" --result success --json
        spec-kitty next --agent claude --mission 034-my-feature --answer "approve" --decision-id "input:review" --result success --json
    """
    ambient_root = locate_project_root()
    owned = _resolve_next_owned(owned_checkout, mission, ambient_root, json_output)
    if ambient_root is None:
        print("Error: Could not locate project root", file=sys.stderr)
        raise typer.Exit(1)

    repo_root = owned.repository_root if owned is not None else ambient_root

    _maybe_emit_runtime_notice(json_output)

    # FR-006 caller contract: charter preflight runs BEFORE any state
    # mutation. On failure, print blocked_reason and exit 1 — the runtime
    # decision engine is never entered. Query mode (result is None) is
    # read-only and follows the warn-only "log + warn + continue" path
    # so that operators can inspect mission state in repos whose charter
    # has not yet been synthesized (e.g., fresh clones, test envs).
    from pathlib import Path as _Path

    # The charter ``next`` enforces is the owned checkout's own (P-local governance read).
    charter_root = owned.owned_root if owned is not None else repo_root
    _run_charter_preflight_for_next(_Path(str(charter_root)), advancing=result is not None, json_output=json_output)

    bare_selection = not (isinstance(mission, str) and mission.strip())
    mission_slug = _resolve_slug_or_exit(mission, repo_root, json_output, owned=owned)
    if bare_selection:
        # FR-010: a bare ``next`` that auto-selected a sole *legacy* mission
        # (no ``mission_id``) still proceeds, with an advisory backfill nudge.
        _maybe_emit_backfill_nudge(mission_slug, repo_root, owned=owned)
    _maybe_emit_experimental_notice(mission_slug, repo_root, json_output, owned=owned)
    _validate_result_and_answer(result, answer, json_output)
    if result is not None:
        _refuse_without_governance(charter_root, mission_slug, json_output)
    # #5879: for an API-authored Mission, a ``--result success`` completion first
    # proves the issued stage's content (stale/unfinished refusal) and holds the
    # authoring lock across the completion below, so a refusal leaves no side
    # effect (it precedes the decision-answer persistence and run-start in
    # ``_maybe_handle_answer``) and a concurrent API writer cannot slip in.
    with _api_authoring_completion_gate(mission_slug, repo_root, json_output, result=result, owned=owned):
        # #3930: capture decision-log commit warnings around the answer
        # persistence so a failed Git commit (for example a rejecting pre-commit
        # hook) surfaces in the advancing-mode JSON instead of being swallowed.
        from specify_cli.events.decision_log import capture_commit_warnings

        with capture_commit_warnings() as commit_warnings:
            answered_id = _maybe_handle_answer(
                agent,
                mission_slug,
                answer,
                decision_id,
                repo_root,
                json_output,
                owned=owned,
            )

        # Query mode: bare call without --result remains read-only and does not
        # require agent identity.
        if result is None:
            _dispatch_query_mode(
                agent,
                mission_slug,
                repo_root,
                json_output,
                answered_id,
                answer,
                owned=owned,
            )
            return  # No event emitted, no DAG advancement

        if not agent:
            print("Error: --agent is required when --result is provided", file=sys.stderr)
            raise typer.Exit(1)

        _dispatch_advancing_mode(
            agent,
            mission_slug,
            result,
            repo_root,
            json_output,
            answered_id,
            answer,
            owned=owned,
            commit_warnings=commit_warnings,
        )


def _dispatch_query_mode(
    agent: str | None,
    mission_slug: str,
    repo_root: object,
    json_output: bool,
    answered_id: str | None,
    answer: str | None,
    *,
    owned: OwnedCheckout | None,
) -> None:
    """Run the read-only query-mode call, failing closed on corrupt meta.

    Extracted from ``next_step`` (C901 regression fix, #4642 follow-up):
    keeps the query-mode dispatch and its fail-closed catch in one place so
    ``next_step`` stays a thin router between query and advancing mode.
    """
    try:
        _run_query_mode(
            agent,
            mission_slug,
            repo_root,
            json_output,
            answered_id,
            answer,
            owned=owned,
        )
    except MissionMetaReadError as _exc:
        # #4642 / WP03: the corrupt-meta decode escapes THIS call
        # (query_current_state -> runtime_bridge -> load_meta_fail_closed),
        # not the slug-resolution try/except in next_step -- MissionMetaReadError
        # subclasses RuntimeError, not ValueError, so it never reaches the
        # ``except ValueError`` arm at the top of that function either.
        # Catch the exact type here (never broaden to RuntimeError -- that
        # would swallow the unrelated owned-checkout RuntimeErrors raised
        # at ~L314/324) and fail closed instead of crashing.
        _emit_meta_read_error(_exc, json_output)
        raise typer.Exit(1) from _exc


def _decide_and_pair(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root: object,
    json_output: bool,
    *,
    owned: OwnedCheckout | None,
) -> Decision:
    """Decide the next action, then pair the previous issuance's ``started`` record (WP05, #843).

    The pairing runs AFTER ``decide_next`` so a never-rewind gate answer can skip it
    (``decision.suppress_step_pairing``, #7553): a gate answer leaves a stale planning-step
    ``started`` record unpaired, which is truthful; pairing it would record a completion for a
    step that never ran. A board-dispatched WP step (``implement`` / ``review``) did run, so a
    gate answer still pairs it with the reported result. ``decide_next`` neither reads nor writes lifecycle records, so the move is
    otherwise behaviour-preserving, and when ``decide_next`` raises the pairing still runs
    before the error propagates, so the pair stays observable on the raise path.
    """
    try:
        decision = decide_next(agent, mission_slug, result, repo_root, owned=owned)
    except MissionMetaReadError as _exc:
        # #4642 / WP03: same escape site as the query-mode dispatch above,
        # this time reached via the advancing (``--result``) path.
        _pair_previous_lifecycle_record(agent, mission_slug, result, repo_root, owned=owned)
        _emit_meta_read_error(_exc, json_output)
        raise typer.Exit(1) from _exc
    except BaseException:
        _pair_previous_lifecycle_record(agent, mission_slug, result, repo_root, owned=owned)
        raise
    if not decision.suppress_step_pairing or _latest_issuance_is_board_action(agent, mission_slug, repo_root, owned=owned):
        _pair_previous_lifecycle_record(agent, mission_slug, result, repo_root, owned=owned)
    return decision


def _latest_issuance_is_board_action(agent: str, mission_slug: str, repo_root: object, *, owned: OwnedCheckout | None) -> bool:
    """Whether a gate answer must still pair: the open ``started`` is a board-dispatched WP step (#7553)."""
    from runtime.next.next_invocation_lifecycle import latest_unpaired_started_is_board_action

    return latest_unpaired_started_is_board_action(agent, mission_slug, repo_root, owned=owned)


def _dispatch_advancing_mode(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root: object,
    json_output: bool,
    answered_id: str | None,
    answer: str | None,
    *,
    owned: OwnedCheckout | None,
    commit_warnings: list[str] | None = None,
) -> None:
    """Advance the runtime and emit the resulting decision.

    Extracted from ``next_step`` (C901 regression fix, #4642 follow-up):
    holds the ``--result``-provided path (``decide_next`` plus its fail-closed
    catch and the lifecycle pairing, :func:`_decide_and_pair`; lifecycle write,
    owned-checkout commit, and decision printing) so ``next_step`` stays a thin router.
    """
    decision = _decide_and_pair(agent, mission_slug, result, repo_root, json_output, owned=owned)
    event_row = _emit_mission_next_invoked(
        agent,
        result,
        mission_slug,
        repo_root,
        decision,
        owned=owned,
    )
    if owned is None and event_row is not None and event_row.should_commit:
        # #5938: commit the row where it was written; the owned path commits its own changeset below.
        from specify_cli.mission_v1.events import commit_event_row

        commit_event_row(
            Path(str(repo_root)),
            mission_slug,
            event_row,
            warn=lambda message: print(f"Warning: {message}", file=sys.stderr),
        )

    # WP05 (#843): write the `started` lifecycle record AFTER the decision is
    # finalised but BEFORE returning to the agent, so the record exists iff
    # the agent actually saw the issued action.
    _write_issuance_lifecycle_record(
        agent,
        mission_slug,
        repo_root,
        decision,
        owned=owned,
    )
    if owned is not None:
        from specify_cli.decisions import lock as _decisions_lock
        from specify_cli.decisions.models import DecisionError

        try:
            _commit_owned_next_mutations(owned)
        except DecisionError as _exc:
            # #6763: only the decisions-lock refusal becomes this refusal; any
            # other DecisionError keeps propagating unchanged.
            if not _decisions_lock.is_lock_timeout(_exc):
                raise
            # Refuse in ``next``'s own error contract rather than letting
            # ``LockAcquireTimeout`` escape into the agent loop.
            _emit_decisions_lock_timeout(_exc, json_output)
            raise typer.Exit(1) from _exc

    _print_decision(decision, json_output, answered_id, answer, owned=owned, commit_warnings=commit_warnings)

    if not json_output:
        _print_stalled_wp_interventions(mission_slug, repo_root)

    if decision.kind == "blocked":
        raise typer.Exit(1)


def _commit_owned_next_mutations(owned: OwnedCheckout) -> None:
    """Durably close the explicit-root advancement changeset.

    Runtime advancement writes mission scaffolding/events plus the lifecycle
    records before returning its decision.  The ordinary path retains its
    historical behavior; the opted-in ownership contract must leave the owned
    checkout clean and therefore commits only those two declared surfaces to
    the fact's own validated target branch (the primary-partition commit target).
    Every input is read straight off the fact -- no handle walk, no resolver.

    #6763: the guard is the decisions sidecar lock taken through
    :func:`specify_cli.decisions.lock.decisions_lock`, the single owner of the
    decisions lock and its refusal. A busy lock therefore raises ``DecisionError(LOCK_TIMEOUT)``
    for :func:`_dispatch_advancing_mode` to render as a refusal; the error is
    deliberately not caught here.
    """
    from contextlib import nullcontext

    from specify_cli.decisions import lock as _decisions_lock

    runtime_lock = _decisions_lock.lock_path(owned.mission_dir)
    # The owner lock serialises the ignore provision/rollback with a concurrent
    # owned run or decision write; it only exists once the service created it.
    guard = (
        _decisions_lock.decisions_lock(runtime_lock, timeout_s=_decisions_lock.ACQUIRE_TIMEOUT_S, mission_slug=owned.mission_slug, decision_id=None)
        if runtime_lock.exists()
        else nullcontext()
    )
    with guard:
        _commit_owned_next_changeset(owned, runtime_lock)


def _commit_owned_next_changeset(owned: OwnedCheckout, runtime_lock: Path) -> None:
    """Commit the owned advancement, never the service-owned decision lock."""
    from specify_cli.core.commit_guard import GuardCapability
    from specify_cli.decisions.service import _ensure_runtime_lock_ignore, _restore_runtime_lock_ignore
    from specify_cli.git.commit_helpers import _run_git_text, preflight_commit, safe_commit

    # Seam-derived, not a checkout re-derivation: PRIMARY_METADATA is a
    # primary-partition kind, so the owned arm of write_target() resolves
    # deterministically to CommitTarget(ref=owned.write_branch) -- the SAME
    # value the fact already carries -- via the one placement authority
    # rather than constructing CommitTarget(ref=...) by hand here.
    target = placement_seam(owned.repository_root, owned.mission_slug, owned=owned).write_target(MissionArtifactKind.PRIMARY_METADATA)
    message = f"chore(next): persist {owned.mission_slug} advancement [skip ci]"
    parent = None
    ignore_delta = None
    # Listed before the ignore provisioning below: a failing git probe here
    # must not leave the operator's ignore file edited with no restore.
    lifecycle_records = _uncommitted_lifecycle_records(owned)
    if runtime_lock.exists():
        preflight_commit(
            repo_root=owned.owned_root,
            worktree_root=owned.owned_root,
            target=target,
            message=message,
            paths=(runtime_lock.parent / ".gitignore",),
            owned=owned,
        )
        parent = _run_git_text(owned.owned_root, ["rev-parse", "HEAD"])
        try:
            ignore_delta = _ensure_runtime_lock_ignore(owned)
        except ValueError:
            # The operator's own ignore file is dirty, staged, ignored or
            # unsafe: it is theirs, so provisioning is skipped (the repair
            # command owns that refusal). The lock is still never committed.
            ignore_delta = None
    mission_files = tuple(path for path in sorted(owned.mission_dir.rglob("*")) if path.is_file() and path != runtime_lock)
    paths = mission_files + lifecycle_records
    if not paths:
        return
    try:
        safe_commit(
            repo_root=owned.owned_root,
            worktree_root=owned.owned_root,
            target=target,
            message=message,
            paths=paths,
            capability=GuardCapability.STANDARD,
            owned=owned,
        )
    except Exception as exc:
        # safe_commit's benign no-op sentinel: the staged tree already
        # matches HEAD (e.g. a terminal owned advance that writes no new
        # mission content and appends no lifecycle record). That is a
        # successful no-op here, not a command failure. Any OTHER
        # failure (protection refusal, HEAD mismatch, genuine commit
        # failure, ...) must stay fail-closed and propagate unchanged.
        if not isinstance(exc, RuntimeError) or "empty changeset" not in str(exc):
            if ignore_delta is not None and _run_git_text(owned.owned_root, ["rev-parse", "HEAD"]) == parent:
                _restore_runtime_lock_ignore(*ignore_delta)
            raise


def _uncommitted_lifecycle_records(owned: OwnedCheckout) -> tuple[Path, ...]:
    """The per-record lifecycle files (#7003) the owned checkout has not committed yet.

    Only these are passed to ``safe_commit``: the record directory keeps every
    record ever written on the branch, and listing all of them would grow the
    commit argv without bound. A record left uncommitted by an earlier,
    interrupted run is swept up here, as the single legacy log used to be.
    """
    from kernel.git import status_entries
    from specify_cli.invocation.lifecycle import LIFECYCLE_RECORD_SUFFIX, LIFECYCLE_RECORDS_RELATIVE_DIR

    owned_root = owned.owned_root
    if not (owned_root / LIFECYCLE_RECORDS_RELATIVE_DIR).is_dir():
        return ()
    entries = status_entries(
        owned_root,
        pathspecs=(LIFECYCLE_RECORDS_RELATIVE_DIR.as_posix(),),
        untracked="all",
        ignored=True,
        optional_locks=False,
    )
    candidates = (owned_root / entry.path.as_posix() for entry in entries)
    # A zero-byte stub left by a failed write is not a record; never commit it.
    return tuple(sorted(path for path in candidates if path.suffix == LIFECYCLE_RECORD_SUFFIX and path.is_file() and path.stat().st_size))


def _pair_previous_lifecycle_record(
    agent: str,
    mission_slug: str,
    result: str,
    repo_root: object,
    *,
    owned: OwnedCheckout | None = None,
) -> None:
    """Thin delegating wrapper over the FR-014 shared seam.

    Kept as a private, patchable module-level name (rather than removed) so
    external tests that ``monkeypatch``/``unittest.mock.patch`` this exact
    name (e.g. ``tests/contract/test_next_no_implicit_success.py``,
    ``tests/agent/cli/commands/test_next_preflight.py``,
    ``tests/integration/test_next_lifecycle_records.py``,
    ``tests/integration/test_identity_coord_read.py``,
    ``tests/specify_cli/cli/commands/test_lifecycle_read_seam_migration.py``)
    keep intercepting the real call path — the body itself is the whole
    seam extraction (FR-014, operator ruling SPEC-FRESH2-001): the actual
    logic lives in ``runtime.next.next_invocation_lifecycle``, the ONE
    shared implementation both this CLI and orchestrator-api's WP08
    ``answer-decision`` verb call, never a second copy.
    """
    from runtime.next.next_invocation_lifecycle import (
        pair_previous_lifecycle_record as _seam_pair_previous_lifecycle_record,
    )

    _seam_pair_previous_lifecycle_record(agent, mission_slug, result, repo_root, owned=owned)


def _write_issuance_lifecycle_record(
    agent: str,
    mission_slug: str,
    repo_root: object,
    decision: object,
    *,
    owned: OwnedCheckout | None = None,
) -> None:
    """Thin delegating wrapper over the FR-014 shared seam.

    Kept as a private, patchable module-level name for the same external
    -test-compatibility reason documented on ``_pair_previous_lifecycle_
    record`` above — the real implementation lives in ``runtime.next.
    next_invocation_lifecycle.write_issuance_lifecycle_record``.
    """
    from runtime.next.next_invocation_lifecycle import (
        write_issuance_lifecycle_record as _seam_write_issuance_lifecycle_record,
    )

    _seam_write_issuance_lifecycle_record(agent, mission_slug, repo_root, decision, owned=owned)


def _maybe_emit_runtime_notice(json_output: bool) -> None:
    """Emit the stale-runtime notice only for human-readable output."""
    # FR-020 of mission shared-package-boundary-cutover-01KQ22DS: emit a
    # one-time deprecation notice if the retired spec-kitty-runtime package
    # is still installed in the operator's environment. The check uses
    # importlib.metadata, which does NOT import spec_kitty_runtime, so it
    # does not violate FR-002 / C-001. JSON mode is a machine contract:
    # stdout must be exactly one JSON document, and Typer's CliRunner may
    # combine stderr into result.output.
    if not json_output:
        maybe_emit_runtime_pkg_notice()


def _run_charter_preflight_for_next(repo_root, *, advancing: bool, json_output: bool) -> None:
    """Run charter preflight without letting advisory text contaminate JSON stdout."""
    if advancing:
        from specify_cli.charter_runtime.preflight.hook import run_preflight_or_abort

        if json_output:
            stderr_buffer = io.StringIO()
            error_payload: dict[str, str] | None = None
            advisory_output = ""
            with (
                contextlib.redirect_stdout(sys.stderr),
                contextlib.redirect_stderr(stderr_buffer),
            ):
                try:
                    run_preflight_or_abort(repo_root, consumer="next")
                except typer.Exit:
                    message = stderr_buffer.getvalue().strip() or "charter preflight failed"
                    blocked_reason = message.removeprefix("Error: ").strip()
                    error_payload = {
                        "error_code": "CHARTER_PREFLIGHT_FAILED",
                        "error": message,
                        "blocked_reason": blocked_reason,
                    }
                else:
                    advisory_output = stderr_buffer.getvalue()
            if advisory_output:
                sys.stderr.write(advisory_output)
            if error_payload is not None:
                print(json.dumps(error_payload))
                raise typer.Exit(1)
            return
        run_preflight_or_abort(repo_root, consumer="next")
        return

    from specify_cli.charter_runtime.preflight.hook import (
        emit_advisory_warnings,
        run_preflight_warn_only,
    )

    # Query mode is read-only: warn-and-continue. #4731: the shared helper is
    # told which consumer is running it, so a failed preflight is logged as
    # next's.
    stdout_redirect = contextlib.redirect_stdout(sys.stderr) if json_output else contextlib.nullcontext()
    with stdout_redirect:
        result = run_preflight_warn_only(repo_root, consumer="next")
    # #3971: scope the single surfaced ambient warning to this consumer.
    emit_advisory_warnings(result, consumer="next", repo_root=repo_root)


# ---------------------------------------------------------------------------
# Missing-handle discovery (contract C5, FR-006..FR-012)
# ---------------------------------------------------------------------------

#: Hoisted so the human list and the ``migrate`` nudge share one spelling.
_BACKFILL_REMEDIATION = "spec-kitty migrate backfill-identity"
#: Placeholder rendered for a legacy mission that has no derivable ``mid8``.
_UNMIGRATED_MID8_LABEL = "no mission_id"
#: Ceiling on the human-readable listing so a huge repo does not flood stderr.
_MAX_LISTED_MISSIONS = 10
#: Shared re-run guidance for the ambiguous (>1) missing-handle outcome.
_MISSING_HANDLE_RERUN_HINT = "Re-run with: spec-kitty next --mission <handle>"
#: Human nudge for the zero-mission outcome.
_NO_MISSIONS_NUDGE = "No missions found in this repository.\n  Next: run `spec-kitty specify` (or `/spec-kitty.specify`) to create one."
#: Machine ``next_step`` for the zero-mission JSON envelope.
_NO_MISSIONS_NEXT_STEP = "Run `spec-kitty specify` to create a mission."


class MissingHandleDiscovery(Exception):
    """Signal that ``next`` was invoked without ``--mission`` (FR-006..FR-012).

    Raised by :func:`_resolve_mission_slug` for the *ambiguous* (more than one
    mission) and *empty* (zero missions) populations so the CLI caller can emit
    a listing / nudge and exit non-zero. It is deliberately NOT a
    :class:`typer.BadParameter`: contract C5 forbids a usage error for the
    missing-handle outcome. The sole-mission case never raises this — it is
    auto-selected and returned instead.

    Attributes:
        listings: The discovered mission population (empty for the
            zero-mission case; two or more entries for the ambiguous case),
            legacy-tolerant via :func:`list_missions_for_selection`: a legacy
            mission (no ``mission_id``) counts once git tracks its ``spec.md``
            or ``meta.json``, since an untracked id-less ``meta.json`` is
            read-side residue (#5875, #6798).
    """

    def __init__(self, listings: list[MissionListing]) -> None:
        self.listings = listings
        super().__init__("mission selection required")


def _missing_handle_or_sole_slug(repo_root: Path) -> str:
    """Return the sole mission's slug, or raise :class:`MissingHandleDiscovery`.

    Sole-mission classification goes through WP01's dedicated
    ``sole_mission_for_selection`` seam (the single shared FR-004 definition), and
    the >1 / 0 case reuses ``list_missions_for_selection`` for the render payload.
    Both share the same legacy-tolerant population rule plan/tasks use, so the
    count never disagrees. List building and JSON formatting stay in the caller's
    emitters — this helper only classifies (1 -> return, else -> raise) to keep
    :func:`_resolve_mission_slug` under the complexity ceiling.
    """
    from specify_cli.context.mission_resolver import (
        list_missions_for_selection,
        sole_mission_for_selection,
    )

    main_repo = get_main_repo_root(repo_root)
    sole = sole_mission_for_selection(main_repo)
    if sole is not None:
        return sole
    raise MissingHandleDiscovery(list_missions_for_selection(main_repo))


def _resolve_mission_slug(
    mission: str | None,
    repo_root: Path,
    *,
    owned: OwnedCheckout | None = None,
) -> str:
    if owned is not None:
        # The fact was minted from this very handle (or from the sole mission
        # discovered inside the claimed checkout): its slug IS the canonical
        # directory name. No handle walk, no resolver consultation.
        return owned.mission_slug
    mission_norm = mission.strip() if isinstance(mission, str) else None
    if not mission_norm:
        # FR-006..FR-012 / C5: a missing ``--mission`` is no longer a usage
        # error. Auto-select the sole mission, or raise the discovery signal
        # (0 / >1) for the caller to render + exit non-zero.
        return _missing_handle_or_sole_slug(repo_root)
    mission_slug = mission_norm

    raw_handle = mission_slug
    # F-001: ``--mission`` accepts handles (bare mid8, full ULID, numeric
    # prefix). Canonicalize at this boundary — the same pattern as the agent
    # ``_find_mission_slug`` helpers — so every downstream consumer
    # (``decide_next``, ``get_or_start_run`` keying ``.kittify/runtime/
    # feature-runs.json``, its persisted ``mission_slug``, and the run-scoped
    # event emitter) receives the canonical directory name. A raw mid8 here
    # creates a split-brain duplicate run vs the full-slug invocation.
    # Handles that resolve to no existing directory keep their raw form,
    # preserving the historical not-found behaviour downstream; an ambiguous
    # handle propagates MissionSelectorAmbiguous (C-CTX-4 — structured error,
    # never a silent fallback).
    from specify_cli.missions._read_path_resolver import StatusReadPathNotFound

    try:
        # Ledger WP04: migrate-fail-loud via PRIMARY_METADATA (slug-canon idiom).
        # The except StatusReadPathNotFound branch re-raises. Under the prior
        # candidate_feature_dir_for_mission call this branch WAS reachable, but
        # only in the narrow corrupt-meta fail-closed window (topology is None,
        # primary_candidate.exists(), mid8 set, coord_state EMPTY, and
        # _declares_coordination_branch(...) true) — not dead code. This
        # migration to PRIMARY_METADATA via placement_seam deliberately drops
        # that arm: PRIMARY_METADATA never raises CoordinationBranchDeleted, so
        # the branch is unreachable in the new code path. Kept so a future
        # STATUS-partition regression still surfaces typed.
        candidate = placement_seam(get_main_repo_root(repo_root), raw_handle).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except StatusReadPathNotFound:
        # FR-001 / C-IC02: the read resolver produced a precise typed error
        # (e.g. COORDINATION_BRANCH_DELETED / STATUS_READ_PATH_NOT_FOUND) with the
        # real read-path remediation. Do NOT collapse it into a generic
        # MISSION_NOT_FOUND ("run mission list") — that mis-routes the operator
        # (the mission is not missing; its read path is broken). Re-raise the
        # typed error so the command layer surfaces ``error_code`` + the checked
        # candidate paths verbatim.
        raise
    if candidate.exists():
        return candidate.name
    return raw_handle


def _print_error(message: str, json_output: bool) -> None:
    if json_output:
        print(json.dumps({"error": message}))
    else:
        print(message, file=sys.stderr)


def _emit_mission_not_found_error(handle: str, json_output: bool, next_step: str | None = None) -> None:
    """Emit a structured MISSION_NOT_FOUND error in the appropriate format.

    Human mode writes to stderr; JSON mode writes a structured envelope to
    stdout.  Both paths exit non-zero (FR-004 / WP03).

    ``next_step`` carries the actionable operator remediation lifted from the
    raised :class:`MissionNotFoundError`; it is surfaced in both the JSON
    payload (alongside ``error_code``) and as a ``Next:`` line in human mode,
    restoring the affordance the superseded ``QueryModeValidationError`` gave
    (#1911). It also remains under the legacy ``remediation`` key for
    backward compatibility.
    """
    # #4723: 'spec-kitty mission list' enumerates mission TYPES (software-dev,
    # research, …), never real mission handles — it cannot reveal a colliding
    # pair of missions. 'spec-kitty doctor topology' enumerates every
    # mission's real handle from kitty-specs/.
    remediation = next_step or "Run 'spec-kitty doctor topology' to see available missions."
    if json_output:
        from specify_cli import __version__

        payload = {
            "result": "error",
            "error_code": "MISSION_NOT_FOUND",
            "handle": handle,
            "next_step": remediation,
            "remediation": remediation,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Error: Mission not found: '{handle}'\nNo mission matching '{handle}' exists in this repository.",
            file=sys.stderr,
        )
        print(f"  Next: {remediation}", file=sys.stderr)


def _emit_missing_handle_discovery(exc: MissingHandleDiscovery, json_output: bool) -> None:
    """Render the missing-``--mission`` outcome (contract C5): listing or nudge.

    Mirrors :func:`_emit_mission_not_found_error`'s dual (human + JSON) shape.
    The >1 case lists ``slug (mid8) — friendly_name`` (capped) and, in JSON,
    carries ``available_missions``; the 0 case nudges toward ``specify``.
    """
    if exc.listings:
        _emit_multiple_missions(exc.listings, json_output)
    else:
        _emit_no_missions(json_output)


def _emit_multiple_missions(listings: list[MissionListing], json_output: bool) -> None:
    """Emit the ambiguous (>1) missing-handle listing in the requested mode."""
    unmigrated = sum(1 for m in listings if m.mid8 is None)
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": "MISSION_SELECTION_REQUIRED",
            "available_missions": [
                {
                    "mission_slug": m.mission_slug,
                    "mid8": m.mid8,
                    "friendly_name": m.friendly_name,
                }
                for m in listings
            ],
            "next_step": _MISSING_HANDLE_RERUN_HINT,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
        return
    print("Multiple missions found; pass --mission <handle> to select one:", file=sys.stderr)
    shown = listings[:_MAX_LISTED_MISSIONS]
    for m in shown:
        mid8 = m.mid8 or _UNMIGRATED_MID8_LABEL
        print(f"  {m.mission_slug} ({mid8}) — {m.friendly_name}", file=sys.stderr)
    if len(listings) > len(shown):
        print(f"  … and {len(listings) - len(shown)} more", file=sys.stderr)
    print(_MISSING_HANDLE_RERUN_HINT, file=sys.stderr)
    if unmigrated:
        print(f"{unmigrated} mission(s) need `{_BACKFILL_REMEDIATION}`.", file=sys.stderr)


def _emit_no_missions(json_output: bool) -> None:
    """Emit the zero-mission nudge pointing at ``specify`` (non-zero exit)."""
    if json_output:
        from specify_cli import __version__

        payload = {
            "result": "error",
            "error_code": "NO_MISSIONS_FOUND",
            "next_step": _NO_MISSIONS_NEXT_STEP,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
        return
    print(_NO_MISSIONS_NUDGE, file=sys.stderr)


def _maybe_emit_experimental_notice(mission_slug: str, repo_root: Path, json_output: bool, *, owned: OwnedCheckout | None = None) -> None:
    """Print the experimental Mission type notice (R3, B8) for human output only.

    ``--json`` stays one JSON document. The type is read from the PRIMARY
    metadata, as ``--answer`` reads it; the notice is advisory, so a Mission
    whose metadata cannot be located here prints none and the decision path
    below reports the real problem.
    """
    if json_output:
        return
    from specify_cli.cli.experimental_notice import print_experimental_notice
    from specify_cli.mission import get_mission_type

    try:
        feature_dir = owned.mission_dir if owned is not None else placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except (OSError, RuntimeError, ValueError):
        return
    print_experimental_notice([get_mission_type(feature_dir)])


def _maybe_emit_backfill_nudge(mission_slug: str, repo_root: Path, *, owned: OwnedCheckout | None = None) -> None:
    """Advisory (stderr) nudge when the auto-selected sole mission is legacy.

    Kept off stdout so a ``--json`` query's machine payload stays a single
    clean document. No-op when the resolved mission carries a ``mid8``.
    """
    from specify_cli.context.mission_resolver import list_missions_for_selection

    selection_root = owned.owned_root if owned is not None else get_main_repo_root(repo_root)
    listing = next(
        (m for m in list_missions_for_selection(selection_root) if m.mission_slug == mission_slug),
        None,
    )
    if listing is not None and listing.mid8 is None:
        print(f"1 mission needs `{_BACKFILL_REMEDIATION}`.", file=sys.stderr)


def _emit_unsafe_mission_slug_error(exc: UnsafePathSegmentError, json_output: bool) -> None:
    """Surface a traversal-unsafe ``--mission`` slug as a clean typed error.

    #2878: the safe-path-segment guard inside the read resolver raises
    ``UnsafePathSegmentError`` for traversal-shaped slugs (``../x``, ``a/b``, leading-dot,
    …). Mirrors merge's ``_resolve_slug_or_exit`` handling (the in-repo
    exemplar): the canonical safe-path-segment diagnostic, a single
    ``Error:`` line on stderr in human mode, a structured JSON envelope in
    ``--json`` mode — never an unhandled-traceback dump. The
    ``merge._constants`` import stays function-local so the ``next`` fast path
    (``next --help``, tests/specify_cli/next/test_next_import_footprint.py)
    never pays the merge package's import graph.
    """
    from specify_cli.consolidation._constants import _SAFE_PATH_SEGMENT_DIAGNOSTIC

    message = f"{_SAFE_PATH_SEGMENT_DIAGNOSTIC}: {exc}"
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": "UNSAFE_MISSION_SLUG",
            "error": message,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Error: {message}", file=sys.stderr)


def _emit_internal_resolution_error(exc: ValueError, json_output: bool) -> None:
    """Preserve the CLI error envelope for an unexpected resolver failure."""
    message = str(exc)
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": "INTERNAL_RESOLUTION_ERROR",
            "error": message,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Error: {message}", file=sys.stderr)


def _emit_meta_read_error(exc: MissionMetaReadError, json_output: bool) -> None:
    """Present a corrupt ``meta.json`` as a clean fail-closed error (#4642).

    Mirrors ``_emit_internal_resolution_error``'s dual ``--json``/plain output
    contract. ``MissionMetaReadError`` already carries a fully-formed
    fail-closed message naming the offending file
    (``exc.meta_path``); this adds the ``spec-kitty doctor`` remediation hint
    so the operator -- or the agent control loop calling ``next`` repeatedly
    -- gets an actionable next step instead of an uncaught traceback.
    """
    message = str(exc)
    remediation = "run: spec-kitty doctor"
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": "MISSION_META_READ_ERROR",
            "error": message,
            "meta_path": str(exc.meta_path),
            "next_step": remediation,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Error: {message}", file=sys.stderr)
        print(f"  Next: {remediation}", file=sys.stderr)


def _emit_decisions_lock_timeout(exc: DecisionError, json_output: bool) -> None:
    """Present a decisions-lock timeout as ``next``'s own refusal (#6763).

    The owned advancement commits under the decisions sidecar lock; when the
    bounded wait expires the seam raises ``DecisionError(LOCK_TIMEOUT)``. That
    must reach the agent control loop as a typed, retryable result (the same
    ``result``/``error_code``/``next_step`` envelope ``_emit_meta_read_error``
    uses), never as a traceback. The advancement and its lifecycle record are
    already durable at this point; only the ordered commit did not run. Sending
    the same ``--result`` again would advance the runtime a SECOND time past an
    action the agent never saw, so the ``next_step`` sends the agent to query
    mode instead (read-only, it shows the issued action), and the next advancing
    call commits what this one left (``_uncommitted_lifecycle_records`` sweeps
    up an interrupted run's records).
    """
    remediation = (
        "Do not send --result again: the advancement is already recorded. Re-run the same command without "
        "--result (query mode, read-only) to see the issued action; the next advancing call commits it."
    )
    # The shared refusal ends "retry the command"; here a retry re-sends --result,
    # so state the facts without it and leave the remedy to ``next_step``.
    from specify_cli.decisions.lock import RETRY_REMEDY

    summary = str(exc).removesuffix(RETRY_REMEDY) + "."
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": exc.code.value,
            "error": summary,
            "lock_path": exc.details.get("lock_path"),
            "timeout_seconds": exc.details.get("timeout_seconds"),
            "next_step": remediation,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Error: [{exc.code.value}] {summary}", file=sys.stderr)
        print(f"  Next: {remediation}", file=sys.stderr)


def _read_path_signal(exc: Exception) -> tuple[str, list[str], str | None]:
    """Extract ``(code, checked_paths, next_step)`` from a typed read-path error.

    FR-001 / C-IC02: both the ``StatusReadPathNotFound`` family (raised by the
    read resolver / ``_resolve_mission_slug``) and the ``ActionContextError``
    boundary type (raised by ``query_current_state`` /
    ``answer_decision_via_runtime``) carry the same underlying signal. The
    boundary ``ActionContextError`` flattens the candidate paths into its message,
    so its ``__cause__`` (the original ``StatusReadPathNotFound``) is the
    structured source of ``coord_candidate`` / ``primary_candidate`` /
    ``next_step``. This reads whichever shape is present without inventing a new
    error type (C-001).
    """
    # The structured carrier is either the exception itself (StatusReadPathNotFound
    # family) or its cause (the boundary ActionContextError wraps it).
    carrier = exc if hasattr(exc, "coord_candidate") else exc.__cause__
    code = getattr(exc, "code", None) or getattr(exc, "error_code", None) or "STATUS_READ_PATH_NOT_FOUND"
    checked: list[str] = []
    for attr in ("coord_candidate", "primary_candidate"):
        candidate = getattr(carrier, attr, None)
        if candidate is not None:
            checked.append(str(candidate))
    next_step = getattr(carrier, "next_step", None) or str(exc)
    return code, checked, next_step


def _emit_read_path_error(exc: Exception, json_output: bool) -> None:
    """Surface a typed read-path error verbatim (FR-001 / FR-002 / C-IC02).

    Mirrors the ``QueryModeValidationError`` branch (a typed ``error_code`` +
    actionable ``next_step`` reach the JSON envelope) instead of collapsing the
    error into ``MISSION_NOT_FOUND`` / "run mission list". The remediation is the
    real read-path repair the resolver produced, never a mission-list hint.
    """
    code, checked_paths, next_step = _read_path_signal(exc)
    remediation = next_step or str(exc)
    if json_output:
        from specify_cli import __version__

        payload: dict[str, object] = {
            "result": "error",
            "error_code": code,
            "error": str(exc),
            "checked_paths": checked_paths,
            "next_step": remediation,
            "remediation": remediation,
            "spec_kitty_version": __version__,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Error: {exc}", file=sys.stderr)
        if checked_paths:
            print(f"  Checked: {', '.join(checked_paths)}", file=sys.stderr)
        if remediation:
            print(f"  Next: {remediation}", file=sys.stderr)


def _validate_result_and_answer(result: str | None, answer: str | None, json_output: bool) -> None:
    valid_results = _valid_results()
    if result is not None and result not in valid_results:
        print(f"Error: --result must be one of {valid_results}, got '{result}'", file=sys.stderr)
        raise typer.Exit(1)

    if answer is not None and result is None:
        _print_error("Error: --answer requires --result because query mode is read-only", json_output)
        raise typer.Exit(1)


def _maybe_handle_answer(
    agent: str | None,
    mission_slug: str,
    answer: str | None,
    decision_id: str | None,
    repo_root: object,
    json_output: bool,
    *,
    owned: OwnedCheckout | None = None,
) -> str | None:
    if answer is None:
        return None
    if not agent:
        _print_error("Error: --agent is required when --answer is provided", json_output)
        raise typer.Exit(1)

    from mission_runtime import ActionContextError

    stderr_buffer = io.StringIO() if json_output else None
    redirect = contextlib.redirect_stderr(stderr_buffer) if stderr_buffer is not None else contextlib.nullcontext()
    try:
        with redirect:
            return _handle_answer(
                agent,
                mission_slug,
                answer,
                decision_id,
                repo_root,
                owned=owned,
            )
    except ActionContextError as exc:
        # FR-001 / C-IC02: the decision-answer path must preserve the typed
        # read-path code IDENTICALLY to the query path — not flatten it into a
        # generic ``error`` string. Surface code + checked paths + remediation.
        _emit_read_path_error(exc, json_output)
        raise typer.Exit(1) from exc
    except typer.Exit as exc:
        if json_output:
            message = (stderr_buffer.getvalue().strip() if stderr_buffer is not None else "") or str(exc) or "Answer handling failed"
            print(json.dumps({"error": message}))
            raise typer.Exit(1) from exc
        raise
    except Exception as exc:
        if json_output:
            print(json.dumps({"error": str(exc)}))
            raise typer.Exit(1) from exc
        raise


def _run_query_mode(
    agent: str | None,
    mission_slug: str,
    repo_root: object,
    json_output: bool,
    answered_id: str | None,
    answer: str | None,
    *,
    owned: OwnedCheckout | None = None,
) -> None:
    runtime_bridge = _runtime_bridge_module()
    QueryModeValidationError = runtime_bridge.QueryModeValidationError
    # Import MissionNotFoundError from the canonical module so tests that
    # install a fake ``runtime.next.runtime_bridge`` shim still work.
    from mission_runtime import ActionContextError
    from runtime.next.runtime_bridge import MissionNotFoundError

    try:
        analysis_currency = analysis_currency_for(mission_slug, repo_root, owned=owned)
        if owned is None:
            decision = runtime_bridge.query_current_state(agent, mission_slug, repo_root, analysis_currency=analysis_currency)
        else:
            decision = runtime_bridge.query_current_state(agent, mission_slug, repo_root, owned=owned, analysis_currency=analysis_currency)
    except ActionContextError as exc:
        # FR-001 / C-IC02: the resolver produced a precise typed read-path error
        # (e.g. COORDINATION_BRANCH_DELETED). Surface its code + checked paths +
        # read-path remediation verbatim — never collapse to MISSION_NOT_FOUND.
        _emit_read_path_error(exc, json_output)
        raise typer.Exit(1) from exc
    except MissionNotFoundError as exc:
        _emit_mission_not_found_error(exc.handle, json_output, next_step=getattr(exc, "next_step", None))
        raise typer.Exit(1) from exc
    except QueryModeValidationError as exc:
        # C-ERR-1 / FR-003: emit a structured payload (error_code + next_step)
        # rather than a silent unknown stub when a handle is unresolvable.
        if json_output:
            payload = {
                "error": str(exc),
                "error_code": getattr(exc, "error_code", "QUERY_MODE_VALIDATION_FAILED"),
            }
            next_step = getattr(exc, "next_step", None)
            if next_step is not None:
                payload["next_step"] = next_step
            print(json.dumps(payload, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
            next_step = getattr(exc, "next_step", None)
            if next_step:
                print(f"  Next: {next_step}", file=sys.stderr)
        raise typer.Exit(1) from exc
    _print_decision(decision, json_output, answered_id, answer, owned=owned)


def _emit_mission_next_invoked(
    agent: str,
    result: str,
    mission_slug: str,
    repo_root: object,
    decision,
    *,
    owned: OwnedCheckout | None = None,
) -> MissionNextInvokedWrite | None:
    """Thin delegating wrapper over the FR-014 shared seam.

    Kept as a private, patchable module-level name for the same external
    -test-compatibility reason documented on ``_pair_previous_lifecycle_
    record`` above — the real implementation lives in ``runtime.next.
    next_invocation_lifecycle.emit_mission_next_invoked``.
    """
    from runtime.next.next_invocation_lifecycle import (
        emit_mission_next_invoked as _seam_emit_mission_next_invoked,
    )

    return _seam_emit_mission_next_invoked(agent, result, mission_slug, repo_root, decision, owned=owned)


def _print_decision(
    decision,
    json_output: bool,
    answered_id: str | None,
    answer: str | None,
    *,
    owned: OwnedCheckout | None = None,
    commit_warnings: list[str] | None = None,
) -> None:
    """Emit the decision. Owned runs (only) also report a stale repository-root copy (FR-007).

    ``stale_repository_root_copy`` is ADDITIVE and owned-only: a non-owned
    payload never carries the key and stays byte-identical to the base. In human
    mode the warning goes to stderr, after the decision.
    """
    if json_output:
        d = decision.to_dict()
        if answered_id is not None:
            d["answered"] = answered_id
            d["answer"] = answer
        if owned is not None:
            d.update(stale_copy_payload(owned))
        if commit_warnings:
            d["warnings"] = commit_warnings
        print(json.dumps(d, indent=2))
    else:
        _print_remediation_line(decision)
        if answered_id is not None:
            print(f"  Answered decision: {answered_id}")
        _print_human(decision)
        if owned is not None:
            echo_stale_copy_warning(owned)


def _print_remediation_line(decision: Decision) -> None:
    """Print the one-line report of a coordination worktree the advancing run materialized (FR-003).

    Only when the decision carries a ``remediation`` (an advancing bootstrap that materialized or
    restored the worktree); never in query mode (``contracts/next-materialization-report.md``).
    """
    remediation = getattr(decision, "remediation", None)
    if not remediation or getattr(decision, "is_query", False):
        return
    print(f"Materialized the coordination worktree for {decision.mission_slug} at {remediation['path']}.")


def _handle_answer(
    agent: str,
    mission_slug: str,
    answer: str,
    decision_id: str | None,
    repo_root: object,
    *,
    owned: OwnedCheckout | None = None,
) -> str:
    """Handle the --answer flow for pending decisions.

    Returns the resolved decision_id.
    """
    from pathlib import Path

    repo_root_path = Path(str(repo_root)) if not isinstance(repo_root, Path) else repo_root

    try:
        runtime_bridge = _runtime_bridge_module()
        from specify_cli.mission import get_mission_type

        # FR-004 (#2186): the mission TYPE drives ``get_or_start_run``. Reading it
        # off ``resolve_feature_dir_for_mission`` (the KIND-BLIND, topology-aware
        # resolver) lands on the STATUS-only coord husk (no meta.json) →
        # ``get_mission_type`` returns the default ``software-dev``, starting the
        # run with the WRONG type for a non-default mission — that failure mode is
        # real and stays true of that resolver. It is FALSE of the kind-aware
        # seam below: for a PRIMARY-partition kind (``PRIMARY_METADATA``) the
        # decision layer short-circuits straight to the PRIMARY anchor before any
        # coord probe (read-side-seam-primary-primitive-closure-01KYKMMT WP06,
        # T030 — corrects the prior wording, which conflated the two). Anchor on
        # the PRIMARY dir so the type is read from the real meta.json. WP08
        # (T036): dropped the caller-side canonicalizer fold — redundant with
        # the seam's own internal fold for a PRIMARY-partition kind.
        #
        # Owned-checkout note: ``placement_seam(...).read_dir(...)`` folds a
        # linked-worktree root back to the primary checkout
        # (``get_main_repo_root``) — the "old way" the ADR forbids for
        # opted-in owned layers. An owned ``--answer`` reads the fact's own
        # mission directory (the PRIMARY_METADATA home for every topology), never
        # the repository root's, with no resolver consultation.
        feature_dir = owned.mission_dir if owned is not None else placement_seam(repo_root_path, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
        mission_type = get_mission_type(feature_dir)
        if owned is None:
            run_ref = runtime_bridge.get_or_start_run(mission_slug, repo_root_path, mission_type)
        else:
            run_ref = runtime_bridge.get_or_start_run(mission_slug, repo_root_path, mission_type, owned=owned)

        # If no decision_id provided, try to auto-resolve via the ONE shared
        # seam (PR-BOUNDARY-001): the same zero/one/many branch
        # orchestrator-api's ``answer_decision`` now also calls -- no more
        # independently-maintained duplicate here.
        if decision_id is None:
            from runtime.next.next_invocation_lifecycle import (
                AmbiguousPendingDecisionError,
                NoPendingDecisionError,
                resolve_pending_decision_id,
            )

            try:
                decision_id = resolve_pending_decision_id(Path(run_ref.run_dir), None)
            except (NoPendingDecisionError, AmbiguousPendingDecisionError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                raise typer.Exit(1) from exc

        if owned is None:
            runtime_bridge.answer_decision_via_runtime(mission_slug, decision_id, answer, agent, repo_root_path)
        else:
            runtime_bridge.answer_decision_via_runtime(mission_slug, decision_id, answer, agent, repo_root_path, owned=owned)

        return decision_id

    except typer.Exit:
        raise
    except Exception as exc:
        print(f"Error answering decision: {exc}", file=sys.stderr)
        raise typer.Exit(1) from exc


def _print_human(decision) -> None:
    """Print a human-readable summary."""
    if getattr(decision, "is_query", False):
        _print_query_human(decision)
        return
    _print_standard_human(decision)


def _print_query_human(decision) -> None:
    # SC-003: query mode output must begin with the full verbatim label.
    print("[QUERY \u2014 no result provided, state not advanced]")
    print(f"  Mission: {decision.mission_slug} @ {decision.mission_state}")
    if getattr(decision, "mission", None):
        print(f"  Mission Type: {decision.mission}")
    if getattr(decision, "preview_step", None):
        print(f"  Next step: {decision.preview_step}")
    _print_query_details(decision)
    _print_progress(decision)
    if decision.run_id:
        print(f"  Run ID: {decision.run_id}")


def _print_query_details(decision) -> None:
    if getattr(decision, "question", None):
        print(f"  Question: {decision.question}")
        if getattr(decision, "options", None):
            print(f"  Options: {', '.join(decision.options)}")
        if getattr(decision, "decision_id", None):
            print(f"  Decision ID: {decision.decision_id}")
    elif getattr(decision, "reason", None):
        print(f"  Reason: {decision.reason}")
    _print_next_command(decision)


def _print_next_command(decision) -> None:
    """Print the ``Next:`` line whenever the decision names the command to run next (NFR-002)."""
    next_command = getattr(decision, "next_command", None)
    if next_command:
        print(f"  Next: {next_command}")


def _print_standard_human(decision) -> None:
    """Dispatch the human-readable rendering of an advancing decision (one printer per section)."""
    kind = decision.kind.upper()
    print(f"[{kind}] {decision.mission_slug} @ {decision.mission_state}")
    if getattr(decision, "mission", None):
        print(f"  Mission Type: {decision.mission}")

    _print_action_and_workspace(decision)
    _print_guard_failures(decision)
    if decision.reason:
        print(f"  Reason: {decision.reason}")
    _print_next_command(decision)
    _print_question_and_decision_id(decision)
    _print_progress(decision)
    if decision.run_id:
        print(f"  Run ID: {decision.run_id}")
    _print_prompt_pointer(decision)


def _print_action_and_workspace(decision) -> None:
    if decision.action:
        if decision.wp_id:
            print(f"  Action: {decision.action} {decision.wp_id}")
        else:
            print(f"  Action: {decision.action}")

    if decision.workspace_path:
        print(f"  Workspace: {decision.workspace_path}")


def _print_guard_failures(decision) -> None:
    if not decision.guard_failures:
        return
    print(f"  Guards pending: {', '.join(decision.guard_failures)}")
    # #3883/#4390: name the path each guard read. "missing" without a
    # location is not diagnosable without reading the runtime's source,
    # which is what turned the reported query/advance disagreement into
    # a dead end. ``guard_failure_paths`` is keyed by the real artifact
    # tag (not the raw failure string, which may be a free-form
    # non-artifact message) — iterate its own keys so a non-artifact
    # guard failure (WP status, source count, ...) never grows a
    # fabricated "looked for" line.
    searched = getattr(decision, "guard_failure_paths", None) or {}
    for tag in sorted(searched):
        print(f"    - {tag}: looked for {searched[tag]}")


def _print_question_and_decision_id(decision) -> None:
    if getattr(decision, "question", None):
        print(f"  Question: {decision.question}")
    if getattr(decision, "options", None):
        for i, opt in enumerate(decision.options, 1):
            print(f"    {i}. {opt}")
    if decision.decision_id:
        print(f"  Decision ID: {decision.decision_id}")


def _print_prompt_pointer(decision) -> None:
    if decision.prompt_file:
        print()
        print("  Next step: read the prompt file:")
        print(f"    cat {decision.prompt_file}")


def _print_progress(decision) -> None:
    if decision.progress:
        p = decision.progress
        total = p.get("total_wps", 0)
        done = p.get("done_wps", 0)
        if total > 0:
            pct = int(p.get("weighted_percentage", 0))
            print(f"  Progress: {pct}% ({done}/{total} done)")


def _print_stalled_wp_interventions(mission_slug: str, repo_root: object) -> None:
    """Print intervention commands for any stalled in_review WPs.

    Calls show_kanban_status() in silent mode and surfaces stalled WPs found
    in the return dict.  Failures are swallowed — this is observability only.
    """
    try:
        import io
        import contextlib
        from specify_cli.agent_utils.status import show_kanban_status

        # Suppress board output — we only want the stalled_wps data
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            status_result = show_kanban_status(mission_slug)

        stalled = status_result.get("stalled_wps", [])
        for stall in stalled:
            wp_id = stall["wp_id"]
            age_m = stall["age_minutes"]
            slug = stall.get("mission_slug", mission_slug)
            print(
                f"\n⚠  {wp_id} has been in_review for {age_m}m — reviewer may be stalled.\n"
                f"   Intervention options:\n"
                f"     spec-kitty agent tasks move-task {wp_id} --to approved --force "
                f"--note 'Approved after {age_m}m stall' --mission {slug}\n"
                f"     spec-kitty agent tasks move-task {wp_id} --to planned "
                f"--review-feedback-file <path> --mission {slug}"
            )
    except Exception:  # noqa: BLE001 — stall check is observability only
        pass
