"""The ``move-task`` hop-builder seam, extracted from ``tasks_move_task`` (#5629).

Hop-planning policy builders moved VERBATIM; no behaviour changed.
``tasks_move_task`` re-imports every symbol in the ``as`` re-export form.
``_MoveTaskState`` is imported for typing only (no module-scope import of
``tasks_move_task``). Where a patch must point: see the patch-seam rule in the
``tasks_move_task_gates`` module docstring.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from specify_cli.cli.commands.agent.tasks_move_task import _MoveTaskState

from specify_cli.agent_tasks_ports import (
    TasksPorts,
)
from specify_cli.cli.commands.agent.tasks_transition_core import (
    _is_approved_reopen,
    is_review_rejection_edge,
)
from specify_cli.review.cycle import (
    synthetic_approval_ref,
    synthetic_review_ref,
)
from specify_cli.status import (
    APPROVED,
    IMPLEMENTER_RESUBMISSION_ROLE,
    REJECTED,
    ResolvedBinding,
    Lane,
    ReviewResult,
    StatusEvent,
    _actor_key,
    is_participant,
    actor_from_option,
    build_status_actor,
    emission_event_verdict,
    is_implementer_resubmission_hop,
    resolve_lane_alias,
    role_for_hop,
)


def commits_status_record(st: _MoveTaskState) -> bool:
    """Whether this move commits its status record: the lane hop, its annotation and its verdict (#3933).

    ``resolved_auto_commit`` (an explicit ``--auto-commit`` or a project default of
    ``true``) commits it; so does any run where the operator did not pass
    ``--no-auto-commit`` explicitly, whatever the project default says
    (``status_commit``): the hop itself is always committed, so its annotation and
    verdict must be too. Only an explicit ``--no-auto-commit`` keeps the record
    local, the one sanctioned non-durable path (FR-013). ``getattr`` keeps a state
    stand-in without the field on its old behaviour.
    """
    return bool(st.resolved_auto_commit or getattr(st, "status_commit", False))


def _mt_plan_review_result(st: _MoveTaskState) -> ReviewResult | None:
    """Structured review outcome justifying a force-free exit from ``in_review``.

    SC-007: WP06 owns the two ``in_review -> *`` edges re-scoped from WP02
    (``in_review -> planned`` and ``in_review -> in_progress``). It threads this
    ``ReviewResult`` (reviewer + verdict + reference) into
    :func:`build_transition_plan` (WP02's optional ``review_result`` seam) so the
    FSM accepts the backward edge force-free — the review outcome justifies the
    reverse transition instead of a raw ``force`` flag. Returns ``None`` off the
    in_review exit so every other edge is untouched (WP02 owns the other 3 edges
    and the ``build_transition_plan`` signature — WP06 only consumes them).

    A rejection to ``planned`` already minted a structured result via the review
    cycle (:attr:`rejected_review_result`); reuse it so its ``reference`` matches
    the emitted ``review_ref`` (the ``_check_review_result_consistency`` guard).
    Likewise, an automatic approval that durably verified a review-cycle artifact
    reuses that cycle's canonical result so the event references the exact evidence
    bytes. Local-only and no-cycle approval paths retain their historical caller
    reference because they have no verified durable evidence identity to claim.
    """
    from specify_cli.cli.commands.agent.tasks_move_task import _mt_resolve_reviewer_identity

    if st.old_lane != Lane.IN_REVIEW:
        return None
    if st.rejected_review_result is not None:
        return st.rejected_review_result
    reviewer = _mt_resolve_reviewer_identity(st)
    if st.target_lane in (Lane.APPROVED, Lane.DONE):
        durability_signal = st.pending_verdict_write
        if durability_signal is not None and durability_signal.durably_persisted and durability_signal.review_cycle is not None:
            return durability_signal.review_cycle.review_result
        # FR-005: route through the canonical bridge instead of hardcoding
        # the event-vocabulary literal -- this hop is an approval outcome
        # (the emission-scoped "approved" artifact verdict), so its event
        # verdict is derived the same way any other approval is.
        verdict = emission_event_verdict(APPROVED)
        reference = (st.approval_ref or synthetic_approval_ref(st.task_id)).strip() or synthetic_approval_ref(st.task_id)
    else:
        if not is_review_rejection_edge(st.old_lane, st.target_lane):
            # #5446: only a rework (``-> planned`` / ``-> in_progress``) is a rejection verdict. Any other
            # exit (``blocked``, ``canceled``, ...) must not mint a ``changes_requested`` verdict it never recorded.
            return None
        verdict = emission_event_verdict(REJECTED)
        # #4327: pointer-only — the review-feedback pointer or the synthetic
        # ``review:<WP>`` token, never the operator's ``--note`` prose (which
        # stays whole in ``reason``).
        reference = (st.review_feedback_pointer or synthetic_review_ref(st.task_id)).strip() or synthetic_review_ref(st.task_id)
    return ReviewResult(reviewer=reviewer, verdict=verdict, reference=reference)


def _mt_hop_review_result(
    st: _MoveTaskState,
    event: StatusEvent | None,
    current_event_lane: str,
    target: str,
    hop_actor: str,
) -> ReviewResult | None:
    """Select the authoritative ``ReviewResult`` when a hop leaves review."""
    rejected = st.rejected_review_result
    in_review = (event is not None and event.to_lane == Lane.IN_REVIEW) or (event is None and current_event_lane == Lane.IN_REVIEW)
    durability_signal = st.pending_verdict_write
    if is_review_rejection_edge(st.old_lane, target) and rejected is not None:
        if in_review:
            return rejected
        if durability_signal is not None and durability_signal.durably_persisted and durability_signal.review_cycle is not None:
            # A queued rejection may have resolved its plan from ``in_review``
            # before the preceding writer emits.  By the time this writer owns
            # the status transaction, the canonical lane is then ``planned``
            # and its serialized hop is ``planned -> planned``.  The durable
            # cycle created by *this* invocation remains the verdict authority:
            # preserve that exact verified result on the self-transition rather
            # than dropping it merely because another writer moved the lane.
            return durability_signal.review_cycle.review_result
    if (
        in_review
        and st.plan_review_result is not None
        and durability_signal is not None
        and durability_signal.durably_persisted
        and durability_signal.review_cycle is not None
    ):
        # A verified review-cycle is the evidence identity for this approval.
        # Prefer the canonical plan result over the older DoneEvidence approval
        # token; local-only and no-cycle paths continue through the legacy arm.
        return st.plan_review_result
    if in_review and st.evidence_dict is not None:
        review_section = st.evidence_dict.get("review", {})
        return ReviewResult(
            reviewer=review_section.get("reviewer", hop_actor),
            verdict=review_section.get("verdict", Lane.APPROVED),
            reference=review_section.get("reference", f"auto-forward:{st.task_id}"),
        )
    # SC-007: a force-free ``in_review -> {planned,in_progress}`` exit carries the
    # same structured review outcome threaded into the plan (WP06) so the
    # commit-time FSM guard accepts it without a ``force`` flag.
    if in_review and st.plan_review_result is not None:
        return st.plan_review_result
    return None


def _mt_hop_actor(st: _MoveTaskState, event: StatusEvent | None, current_event_lane: str, target: str) -> str:
    """Resolve the actor for one emit hop.

    Impl handoff preserves the WP agent (``current_agent``, unchanged). #4670/
    FR-004/FR-005 (the load-bearing site: this actor is what actually lands on
    the emitted ``StatusEvent``): a hop LEAVING ``in_review`` with ``--agent``
    omitted resolves the identity that claimed the review from the event log
    (:func:`_mt_resolve_active_reviewer_identity`) instead of silently
    defaulting to the git user -- covering both the approval
    (``in_review -> approved/done``) and rejection (``in_review -> planned``)
    verdict hops alike, since neither carries ``--to rejected`` (no such
    lane). A WP with no recorded review claim keeps the pre-existing
    ``"user"`` fallback (FR-006: never fabricate an unasserted identity).
    """
    from specify_cli.cli.commands.agent.tasks_move_task import _mt_resolve_active_reviewer_identity

    from_lane_for_hop = event.to_lane if event is not None else resolve_lane_alias(current_event_lane)
    if st.agent:
        return st.agent
    if from_lane_for_hop == Lane.IN_PROGRESS and target == Lane.FOR_REVIEW and st.current_agent:
        return st.current_agent
    if from_lane_for_hop == Lane.IN_REVIEW:
        resolved_reviewer = _mt_resolve_active_reviewer_identity(st)
        if resolved_reviewer:
            return resolved_reviewer
    return "user"


def _mt_structured_actor(st: _MoveTaskState, role: str, tool_identity: str) -> dict[str, str | None]:
    """The structured 4-key ``{tool, role, profile, model}`` actor a move-task write records (#6400).

    An explicit ``--agent`` (already refused upfront when it does not parse) is parsed
    strictly (:func:`~specify_cli.status.build_status_actor`), as on mark-status and
    add-history: ``migration:x`` is tool ``migration``, never a seed. Without it,
    ``tool_identity`` is the recorded identity the caller chose (the implementer
    handoff, the recorded reviewer, ``"user"`` or ``"operator"``) and goes through the
    lenient builder (:func:`~specify_cli.status.actor_from_option`) as a recorded value
    (``recorded=True``): a compact string keeps its ``tool:model:profile``; a value that
    does not parse, has more than four segments or is a ``migration:`` seed is kept whole
    as ``tool``. A caller-supplied seed-shaped value is refused by the builder (#6754);
    the recorded path above is the only place a ``migration:`` identity is replayed. The
    dispatch binding (``--invocation-id`` / ``--profile``) wins for ``profile``/``model``.
    No WP file is read: the frontmatter profile is never filled in (phase split, spec C-006).
    """
    # Bound explicitly: mypy widens ``specify_cli.*`` returns to ``Any`` through ``follow_imports=skip``.
    actor: dict[str, str | None]
    if st.agent:
        actor = build_status_actor(role=role, agent=st.agent, fallback_tool=None, binding=st.resolved_binding)
    else:
        # The identity came out of the log, not from a caller flag: replay it verbatim so a
        # recorded reconstruction seed keeps its seed status (#6754, #6400 review F3).
        actor = actor_from_option(tool_identity, role, binding=st.resolved_binding, recorded=True)
    return actor


def _mt_hop_role(st: _MoveTaskState, from_lane: str | Lane | None, target: str | Lane, *, records_review_verdict: bool = False) -> str:
    """The recorded role of one hop: :func:`role_for_hop`, except an ``--as-implementer`` re-submission (#7712).

    ``move-task --to for_review --as-implementer`` out of ``in_review`` records the implementer's own
    act, which ``status.implementer_identities`` reads to complete a profile-less claim. Every other
    hop keeps the role ``role_for_hop`` gives it; a hop whose event records a ``review_result``
    is a reviewer act (#8099).
    """
    # Bound explicitly: mypy widens ``specify_cli.*`` returns to ``Any`` through ``follow_imports=skip``.
    role: str = (
        IMPLEMENTER_RESUBMISSION_ROLE
        if getattr(st, "as_implementer", False) and is_implementer_resubmission_hop(from_lane, target)
        else role_for_hop(from_lane, target, records_review_verdict=records_review_verdict)
    )
    return role


def _mt_hop_structured_actor(
    st: _MoveTaskState,
    from_lane: str | Lane | None,
    target: str | Lane,
    hop_actor: str,
    *,
    records_review_verdict: bool = False,
) -> dict[str, str | None]:
    """The structured actor of one ``from_lane -> target`` hop; ``role`` follows the hop (FR-006/FR-007, #7712, #8099)."""
    return _mt_structured_actor(st, _mt_hop_role(st, from_lane, target, records_review_verdict=records_review_verdict), hop_actor)


def _mt_annotation_actor(st: _MoveTaskState) -> dict[str, str | None]:
    """The paired-note actor: the final hop's structured actor, or one built for an annotation-only move (FR-007)."""
    recorded: dict[str, str | None] | None = st.final_hop_structured_actor
    if recorded is not None:
        return recorded
    return _mt_hop_structured_actor(st, st.old_lane, st.target_lane, st.final_hop_actor or st.actor)


def _mt_shell_pid_baseline(pid: int) -> str | None:
    """Best-effort PID-reuse identity baseline for a claim (D3b / #2580).

    Mirrors ``frontmatter.write_shell_pid_claim``'s baseline capture WITHOUT
    resurrecting a WP-file write — WP07 owns that symbol; WP06 only records the
    baseline alongside ``shell_pid`` in the event stream (claim ``policy_metadata``
    or an ``InnerStateChanged`` delta). Degrades to ``None`` when uncapturable
    (a claim still succeeds; ``stale_detection`` treats an absent baseline as a
    legacy claim, zero regression).
    """
    from specify_cli.core.process_liveness import capture_creation_time_baseline

    baseline: str | None = capture_creation_time_baseline(pid)
    return baseline


def _mt_approval_policy_metadata(st: _MoveTaskState) -> dict[str, Any]:
    """FR-006 (IC-04): the APPROVED/DONE hop's ``policy_metadata`` sidecar.

    Gate-side decision evidence — closes the brownfield gap where an approval
    event carried no ``policy_metadata`` at all. ``tool`` is the effective
    reviewer identity already resolved onto ``st.request`` by
    ``_mt_gather_late_facts`` (``_mt_approval_facts``, auto-detected from git
    when ``--reviewer`` is absent); it falls back through ``st.reviewer`` /
    ``st.agent`` / ``st.actor`` for callers that construct ``_MoveTaskState``
    directly without running the full pipeline (unit tests). ``profile``/
    ``model`` come from ``st.resolved_binding`` — re-resolved with
    ``action="review"`` at ``_mt_resolve_targets`` for an APPROVED/DONE
    target so this never stamps the wrong (IMPLEMENT-action) profile/model
    onto a reviewer's decision. Always returns a non-``None`` dict (SC-006):
    an absent binding still yields explicit ``None`` profile/model fields
    rather than omitting the sidecar entirely.
    """
    tool = (st.request.effective_reviewer if st.request is not None else None) or st.reviewer or st.agent or st.actor or "unknown"
    binding = st.resolved_binding
    metadata: dict[str, Any] = {
        "tool": tool,
        "profile": binding.agent_profile if binding is not None else None,
        "model": binding.model if binding is not None else None,
    }
    if st.shell_pid:
        metadata["shell_pid"] = st.shell_pid
    return metadata


def _mt_hop_policy_metadata(st: _MoveTaskState, target: str) -> dict[str, Any] | None:
    """Resolve the ``policy_metadata`` sidecar for one emit hop.

    FR-004: the claim triple (``shell_pid``/``shell_pid_created_at``/``agent``)
    rides the real ``planned -> claimed`` transition's ``policy_metadata`` — the
    reducer's claim fold extracts those exact keys into the snapshot runtime
    slots (``claim_policy_metadata`` builds it, over the ``build_claim_policy_metadata`` shape authority). The
    pre-review-gate metadata rides the ``* -> for_review`` hop. FR-006: the
    APPROVED/DONE hop carries the gate-side decision-evidence sidecar
    (``_mt_approval_policy_metadata``, IC-04). #7582: the PLANNED hop of a move to
    ``planned`` carries ``rollback_reset`` (computed once by
    ``_mt_prepare_rollback_reset``). ``None`` otherwise.
    """
    if target == Lane.CLAIMED and st.shell_pid:
        from specify_cli.status import claim_policy_metadata

        # The one claim-sidecar shape: an uncapturable baseline OMITS ``shell_pid_created_at`` (C-007).
        claim_metadata: dict[str, Any] = claim_policy_metadata(int(st.shell_pid), st.agent or st.actor or "unknown")
        return claim_metadata
    if target == Lane.FOR_REVIEW and st.pre_review_gate_metadata is not None:
        return {"pre_review_gate": st.pre_review_gate_metadata}
    if target in (Lane.APPROVED, Lane.DONE):
        return _mt_approval_policy_metadata(st)
    if target == Lane.PLANNED and st.target_lane == Lane.PLANNED and st.rollback_reset_summary is not None:
        # #7582 FR-011: the PLANNED hop records the reset (scope, ids, reason). The
        # pipeline merges ``lane_head``/``wp_window`` beside it, never over it.
        return {"rollback_reset": st.rollback_reset_summary.record()}
    return None


def _mt_hop_reason_source(st: _MoveTaskState, target: str) -> str | None:
    """Resolve the ``reason_source`` provenance discriminator for one emit hop.

    FR-001 (mission completion-terminal-state): a cancellation is accept-eligible
    only when the operator authored the reason via ``--note``. Scoped to the
    ``canceled`` target — every other lane hop leaves ``reason_source`` ``None``
    (provenance is not tracked for non-cancel moves; the synthetic default reason
    they carry is unchanged). A non-empty operator note (trimmed, so a
    whitespace-only ``--note`` is not operator-authored, T002) yields
    ``"operator"``; a bare ``--force`` cancel with no note — or a whitespace note
    — yields ``"synthetic"``, which is what makes FR-003's blocker reachable
    through the canonical command.
    """
    if resolve_lane_alias(target) != Lane.CANCELED:
        return None
    note = st.note.strip() if isinstance(st.note, str) else None
    return "operator" if note else "synthetic"


def _binding_role_for_lane(lane: Lane | str) -> str | None:
    """Map a target lane to its resolved-binding role.

    Shared by :func:`_mt_emit_transitions` (in ``tasks_move_task_executor``; the live transition-emit path,
    which needs the ``None`` case to skip binding-role annotation for any
    lane that is neither a claim nor a review-claim) and
    :func:`_mt_reassignment_binding_fields` (the off-transition reassignment
    path, which always wants a role and falls back to ``"implementer"`` at
    its own call site — collapses the previously duplicated role map).

    FR-006 (IC-04): APPROVED/DONE are also reviewer-role decisions — the
    approving/completing actor, never the implementer — so the resolved
    binding's structured actor (``build_status_actor``) and
    annotation delta are stamped there too, symmetric with IN_REVIEW.
    """
    if lane == Lane.CLAIMED:
        return "implementer"
    if lane in (Lane.IN_REVIEW, Lane.APPROVED, Lane.DONE):
        return "reviewer"
    return None


def _mt_hop_review_ref(emit_review_ref: str | None, target: str, hop_review_result: ReviewResult | None) -> str | None:
    """FR-006 (IC-04): resolve one hop's ``review_ref``.

    ``emit_review_ref`` (the plan-level value ``build_transition_plan`` sets
    ONLY for backward/rollback hops) always wins when already populated. For
    a forward APPROVED/DONE hop it is derived from the SAME ``hop_review_
    result`` object this hop already threads onto the request's
    ``review_result`` — never independently recomputed — so
    ``_check_review_result_consistency``'s "review_ref must match
    review_result.reference" guard can never observe a mismatch (an earlier
    approach rebuilt ``st.emit_plan`` with ``st.plan_review_result``
    instead, which is a SEPARATE computation from ``hop_review_result`` on
    the non-durably-persisted approval path — see the note on
    ``_mt_finalize_plan``'s plan-rebuild trigger for the exact divergence
    that tripped).
    """
    if emit_review_ref is not None:
        return emit_review_ref
    if target not in (Lane.APPROVED, Lane.DONE) or hop_review_result is None:
        return None
    candidate = getattr(hop_review_result, "reference", None)
    return candidate if isinstance(candidate, str) and candidate.strip() else None


#: #6630: hops that record a decision about a WP rather than pick it up. The
#: review claim (``in_review``) resolved the binding; the verdict that follows
#: must not overwrite it with explicit-absence sentinels.
_VERDICT_LANES: frozenset[Lane] = frozenset({Lane.APPROVED, Lane.DONE, Lane.CANCELED})


def _mt_hop_records_binding(st: _MoveTaskState, target: Lane | str) -> bool:
    """Whether hop *target* may record ``st.resolved_binding`` as an annotation.

    A pick-up always records it, explicit absence included, so a later bare
    pick-up clears the previous actor's slots (SC-011). A verdict hop is not a
    pick-up (#6630): without ``--profile``/``--invocation-id`` it records no
    binding, and the claim's binding carries forward. With one of those flags
    the caller asked for the binding to be recorded, so it is. A verdict that
    hands the WP to a different ``--agent`` records it too: the claim's binding
    belongs to the previous agent, so explicit absence is the honest value for
    the new one.
    """
    if resolve_lane_alias(target) not in _VERDICT_LANES:
        return True
    if st.profile is not None or st.invocation_id is not None:
        return True
    return bool(st.agent) and _actor_key(st.agent) != _actor_key(st.current_agent)


#: #7588: the backward move out of ``for_review`` a reviewer uses to bounce a
#: submission before claiming its review. ``-> claimed`` is deliberately absent:
#: a move into ``claimed`` is a claim, and the claim hop records ``--agent`` and
#: ``--shell-pid`` as the new owner (``_mt_hop_policy_metadata``).
_FOR_REVIEW_BOUNCE_TARGETS: frozenset[Lane] = frozenset({Lane.IN_PROGRESS})


def _mt_hands_back_work(st: _MoveTaskState) -> bool:
    """Whether this move hands a WP back for (re)work: a rejection or a reopen.

    The review-rejection edges (any move into ``planned``, which releases the
    runtime claim per #2512, and ``in_review -> in_progress``), the approved
    reopen (``approved -> in_progress``), and a bounce out of ``for_review``
    (``-> in_progress``; ``-> claimed`` is a claim and binds the owner).
    """
    if is_review_rejection_edge(st.old_lane, st.target_lane) or _is_approved_reopen(st.old_lane, st.target_lane):
        return True
    return bool(resolve_lane_alias(st.old_lane) == Lane.FOR_REVIEW and resolve_lane_alias(st.target_lane) in _FOR_REVIEW_BOUNCE_TARGETS)


def _mt_agent_binds_owner(st: _MoveTaskState) -> bool:
    """Whether this move's ``--agent`` is recorded as the WP's owner (#7588).

    On a move that hands the WP back for work (:func:`_mt_hands_back_work`)
    ``--agent`` names only who acted, the transition's actor, never a
    reassignment: the slot keeps its holder, or is released on a move into
    ``planned``. Every other move records the acting identity in the
    ownership slot (#3029).
    """
    return bool(st.agent) and not _mt_hands_back_work(st)


def _mt_returning_implementer(st: _MoveTaskState) -> str | None:
    """The implementer of record a hand-back returns ownership to, or ``None``.

    Operator ruling on the #7588 follow-up: a hand-back that does not release the
    claim (any target but ``planned``) gives the WP back to its implementer of
    record (``status.latest_implementer_identity``), not to the reviewer who held
    the review claim. An unknown or generic implementer, or one that already
    holds the slot, returns nothing, so the slot keeps its holder.
    """
    if st.target_lane == Lane.PLANNED:
        return None
    identity = getattr(st, "implementer_identity", None)
    key = _actor_key(identity) if identity else None
    if key is None or not is_participant(identity):
        return None
    holder = getattr(st, "current_agent", None)
    if holder and key == _actor_key(holder):
        return None  # already the holder: keep its richer recorded identity
    return str(identity)


def _mt_ownership_fields(st: _MoveTaskState) -> dict[str, Any]:
    """Off-axis ownership-slot fields for a move outside the claim transition.

    A binding ``--agent`` (see :func:`_mt_agent_binds_owner`) records that agent
    with its resolved binding. On a hand-back the slot goes to an explicit
    ``--assignee`` (#7588), else to the returning implementer of record
    (:func:`_mt_returning_implementer`); a move into ``planned`` with neither
    releases it. Neither agent's binding is known here, so it is recorded as
    explicitly absent with the ``implementer`` role, replacing the previous
    holder's.
    """
    if _mt_agent_binds_owner(st):
        return {"agent": st.agent, **_mt_reassignment_binding_fields(st)}
    if not _mt_hands_back_work(st):
        return {}
    owner = st.assignee or _mt_returning_implementer(st)
    if not owner:
        return {}
    absent: dict[str, Any] = ResolvedBinding().to_delta(role="implementer").to_dict()
    return {**absent, "agent": owner}


def _mt_reassignment_binding_fields(st: _MoveTaskState) -> dict[str, Any]:
    """Resolved actual for an off-transition agent reassignment."""
    if not st.agent or st.resolved_binding is None or not _mt_hop_records_binding(st, st.target_lane):
        return {}
    role = _binding_role_for_lane(st.target_lane) or "implementer"
    delta = st.resolved_binding.to_delta(role=role)
    binding_fields: dict[str, Any] = delta.to_dict()
    return binding_fields


def _build_claim_review_override(st: _MoveTaskState, ports: TasksPorts) -> dict[str, Any]:
    """Compute the rollback-to-``planned`` off-axis field additions.

    #7582 (single authority): the reset map and the operator signal
    (``st.rollback_reset_summary``, read later by :func:`_mt_output`) are computed
    once, by ``_mt_prepare_rollback_reset``, before the PLANNED hop records them;
    this helper reads ``st.rollback_reset_map``. Only a caller that ran no PLANNED
    hop (no stored map) has it computed here, with the same side effect on *st*.
    Either way the completion split reads the PRE-reset snapshot (the reset delta
    is not emitted until :func:`_mt_emit_runtime_state` returns from this helper).

    Campsite extraction (WP02, verdict-seam-boundary-hardening-01KZG179,
    T007/NFR-004): pulled out of :func:`_mt_emit_runtime_state` (cc=14, close
    to the 15 ceiling) so that function keeps headroom.

    - The ``subtasks`` reset (if any) re-blocks the review gate off the
      snapshot (#2513, via the log — not the checkbox).
    - ``#2512`` / partition-authority-residuals (#2960 follow-up): a rollback
      to ``planned`` RELEASES the prior claim so the rolled-back WP exposes no
      live claim marker. Field repro: an agent process was killed (macOS
      idle-sleep) leaving ``agent``/``shell_pid`` behind; the rollback reset
      the lane but not the claim, so the next resume failed
      ``LANE_ALLOCATION_FAILED``. With the god-write cut the claim now lives
      in the reduced snapshot (the claim transition's ``policy_metadata``),
      and it was released in NEITHER surface — so the release is emitted here
      off-axis as an ``InnerStateChanged`` carrying the explicit
      ``release_runtime_claim=True`` marker (see ``WPInnerStateDelta`` /
      ``_apply_annotation_delta``), which the reducer honors as a real clear
      of the claim triple, DISTINCT from a bare ``agent=""`` corruption
      no-op (#2960). Set UNCONDITIONALLY — a SAME-move re-plant of a fresh
      claim (an explicit ``--agent``/``--shell-pid`` override, already staged
      in the caller's ``fields`` dict before this helper's return value is
      merged in) still wins: the reducer applies the release clear BEFORE its
      replace-slot loop, so a concrete value present in the same delta
      overwrites the just-cleared slot. This helper therefore no longer needs
      to inspect the caller's existing fields to decide whether to release —
      the override precedence lives in the reducer, not here.
    - The ``review`` runtime slot records durable evidence that a REJECTED
      review was superseded by an approval override
      (``_persist_review_artifact_override``). A rollback to ``planned`` --
      whether via a fresh rejection (the common case) or any other route
      back to ``planned`` -- means that prior "superseded by approval" note
      no longer describes the WP's state, so it is released here alongside
      the claim triple: an all-empty ``ReviewOverride`` sentinel, which
      ``_apply_annotation_delta`` (reducer) folds to a cleared (``None``)
      snapshot slot rather than persisting an empty override. Without this a
      reader of ``status.json`` could see a withdrawn "approved" verdict on a
      WP that is actually back in ``planned`` awaiting rework.
    """
    from specify_cli.cli.commands.agent.tasks_move_task_executor import _mt_prepare_rollback_reset
    from specify_cli.status import planned_claim_release_fields

    additions: dict[str, Any] = {}
    # #7582: read the map ``_mt_prepare_rollback_reset`` computed before the PLANNED
    # hop (single authority); compute it here only when no hop ran it first.
    reset: dict[str, Lane] | None = getattr(st, "rollback_reset_map", None)
    if reset is None:
        reset = _mt_prepare_rollback_reset(st, ports)
    if reset:
        additions["subtasks"] = reset
    # #7644: the release is defined once (``status.claim_release``) and shared with
    # ``orchestrator-api transition --to planned``.
    additions.update(planned_claim_release_fields())
    # #3578: the operator signal for all three otherwise-silent deltas (subtask
    # reset + claim release + review-override clear) is ``st.rollback_reset_summary``,
    # set with the map -- unconditionally on a rollback-to-``planned``, the siblings
    # apply even for an empty roster.
    return additions
