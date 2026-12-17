"""Canonical JSON response envelope and policy metadata for orchestrator-api.

Responsibilities:
- Build a consistent envelope for all orchestrator-api command outputs.
- Parse and validate the --policy JSON required on run-affecting commands.
- Define banned flag constants used by the CI guardrail scan.
"""

from __future__ import annotations

import dataclasses
import re
import uuid
from dataclasses import dataclass
from typing import Any

from kernel.clock import now_utc_iso

# 1.1.0: start-implementation now allocates the real lane worktree and its
# response carries lane_id / lane_branch / lane_base_ref; workspace_path now
# means that lane worktree (previously a bare legacy path). Additive + a
# bugfixed field meaning → minor bump.
# 1.2.0: added read-only ``resolve-workspace`` (#2337) — resolves a WP's lane
# workspace_path / prompt_path / lane_branch WITHOUT allocating or transitioning,
# so an external orchestrator can resume a for_review WP. Purely additive.
# 1.3.0: ``transition`` accepts structured ``--review-result-json`` so normal
# in_review exits satisfy host guards without using the recovery-only force flag.
# 1.4.0: added 11 new verbs -- design-phase scaffolding (``specify``, ``plan``,
# ``tasks``, ``check-prerequisites``, ``record-analysis``); decision-resolution
# (``open-decision``, ``resolve-decision``, ``defer-decision``,
# ``cancel-decision``, ``answer-decision``); plus the read-only ``design-status``
# query verb. Purely additive.
# 1.5.0: the ``tasks`` verb's pass-through data gained the ``planning_commit``
# object (action / previous_sha / branch_tip / resolved sha) from the delegate
# finalize-tasks ``--json`` payload (#4141 -- the --refresh-planning-commit
# re-point affordance). Purely additive.
# 1.6.0: the ``planning_commit.action`` vocabulary gains ``"repinned"`` --
# finalize-tasks's new ``--refresh-planning-commit --allow-orphaned`` re-pins
# an ORPHANED (mid-mission-rebase) recorded SHA to the target-branch tip
# (#4827). Purely additive; no consumer contract test pins the action
# vocabulary (contracts/finalize-repin-contract.md).
# 1.7.0: ``accept-mission`` now APPLIES the host readiness verdict (#4934) --
# it calls ``collect_feature_summary(..., strict_metadata=True)`` and refuses
# with ``MISSION_NOT_READY`` (carrying ``outstanding`` / ``activity_issues`` /
# ``skipped_checks`` / ``blocked_checks``, plus mission identity) whenever
# ``summary.ok`` is False, and records acceptance only through the same
# FR-010 locked pre-stamp verdict guard the host ``accept`` CLI uses.
# Behavioural tightening (a previously-accepting call can now refuse), so a
# minor bump rather than additive-only; no field is removed or renamed.
# 1.8.0: the ``tasks`` verb's pass-through ``data`` gains three keys --
# ``parsed_spec_ids``, ``rejected_requirement_refs``, ``success_criteria_
# coverage`` -- from the delegate finalize-tasks ``--json`` payload
# (requirement-id-grammar-01M3NRCA WP02, FR-010/FR-011). The ``plan`` verb's
# pass-through ``data`` gains ``requirement_id_warnings`` and remaps every
# previously-unregistered delegate error code onto the closed
# ``PLAN_SETUP_FAILED`` envelope with ``data.reason`` naming the concrete
# failure, e.g. ``SPEC_REQUIREMENT_IDS_INVALID`` (WP05, FR-016). The remap
# also closes a latent leak: ``SPEC_FILE_MISSING``, ``TEMPLATE_CONFIGURATION_
# ERROR`` and ``PLAN_CONTEXT_UNRESOLVED`` previously passed through verbatim
# as ``error_code`` (none of the three was contract-registered); they now
# surface as ``PLAN_SETUP_FAILED`` too, with the real code in ``data.reason``.
# Additive keys plus a closed-envelope remap on ``plan``'s previously-leaking
# codes, so a minor bump rather than purely additive; no field is removed.
# 1.9.0: the ``consolidate-mission`` failure envelope's ``data`` gains
# ``teardown_error_code`` when the landing succeeded and only the cleanup after
# it refused (``COORD_MOVED_AFTER_LANDING``, #5613). The envelope ``error_code``
# stays ``PREFLIGHT_FAILED`` and ``data.errors`` is unchanged. Purely additive:
# the key is absent on every other failure.
# 1.10.0: ``consolidate-mission`` can newly refuse a mission before it merges any
# lane (#5668): a lane holding content committed after review approved it, or an
# approved work package whose approval records no usable lane head. The envelope
# ``error_code`` stays ``PREFLIGHT_FAILED`` and the failure ``data`` gains
# ``preflight_error_code`` carrying ``LANE_MOVED_AFTER_APPROVAL``,
# ``APPROVAL_STAMP_MISSING`` or ``APPROVAL_STAMP_NOT_ON_LANE``. A call that used
# to succeed can now refuse, so a minor bump; the key is absent on every other
# failure and no field is removed or renamed. The failure ``data`` also carries
# ``preflight_error_codes`` (#5720): every distinct code the refusal text names,
# the first one equal to ``preflight_error_code``. Several codes appear when lanes
# refuse for different reasons in one run. Both keys are absent on every other failure.
# 1.11.0: ``accept-mission`` and ``consolidate-mission`` take ``--origin-check
# [enforce|warn]`` and can newly refuse when the mission's status evidence (and, for
# ``consolidate-mission``, its approved lane branches) is behind or unreachable on its
# remote. The envelope ``error_code`` stays ``MISSION_NOT_READY`` / ``PREFLIGHT_FAILED``;
# the failure ``data`` gains ``preflight_error_code`` / ``preflight_error_codes``
# (``ORIGIN_STATUS_STALE``, ``ORIGIN_LANE_STALE``, ``ORIGIN_UNREACHABLE``,
# ``ORIGIN_REMOTE_AMBIGUOUS``, ``ORIGIN_COMPARE_FAILED``) and
# ``origin_freshness`` (one ``{branch, remote, state, behind, ahead, scope, detail}`` row per
# failing branch), and a successful warn-mode run gains ``origin_warnings``. A call
# that used to succeed can now refuse, so a minor bump; every key is absent otherwise
# and no field is removed or renamed.
# 1.12.0: added ``artifact-read``, ``artifact-submit``, ``design-validate``,
# ``design-context``, ``interview-record`` and ``next`` for governed planning.
# Existing envelope/verbs remain; the Python delivery profile explicitly lists
# translated semantics and unavailable Go guarantees. Through orchestrator-api,
# API-authored stage completion/finalization now refuses stale or unfinished
# content (native ``next --result success`` and the agent lifecycle commands do
# not run that check). New ``error_code`` values:
# DESIGN_ARTIFACT_UNSUPPORTED, DESIGN_BOUNDS_EXCEEDED, DESIGN_COMMIT_FAILED,
# DESIGN_CONTEXT_FAILED, DESIGN_CONTEXT_STALE, DESIGN_FINALIZED,
# DESIGN_INTERVIEW_FAILED, DESIGN_INTERVIEW_INCOMPLETE,
# DESIGN_INTERVIEW_INVALID, DESIGN_IO_FAILED, DESIGN_LOCK_TIMEOUT,
# DESIGN_PARENT_STALE, DESIGN_PATH_REFUSED, DESIGN_PREREQUISITES_FAILED,
# DESIGN_RECEIPT_UNREADABLE, DESIGN_REQUEST_INVALID, DESIGN_REVISION_CONFLICT,
# DESIGN_STATUS_EVENT_LOG_UNREADABLE, RUNTIME_NEXT_FAILED, RUNTIME_BLOCKED and
# UNSUPPORTED_CAPABILITY.
# Behaviour change: ``plan`` now fails when its delegate payload result is
# ``blocked`` or ``error`` (or ``success`` is false) instead of emitting success.
# 1.13.0: ``start-implementation`` can newly fail with ``STATUS_LOCK_HELD`` (#5819):
# the single_branch write-checkout claim lock stayed held by another claimant past its
# bound. It used to escape as a traceback. The
# failure ``data`` carries the mission identity, ``wp_id`` and ``message`` (and
# ``lock_timeout_seconds`` for a timeout). A new ``error_code`` on an existing verb, so
# a minor bump; no field is removed or renamed.
# 1.14.0: ``append-history`` (the safe-commit verbs) can newly fail with three ``error_code``
# values (#5443): ``SAFE_COMMIT_PATH_LOOP`` (a requested path is a symlink loop),
# ``SAFE_COMMIT_INDEX_DELETION_CONFLICT`` (an index deletion conflicts with the commit) and
# ``SAFE_COMMIT_INDEX_RESIDUE`` (the commit DID land -- ``commit_sha`` names it -- but the real
# index still stages a committed path; a refinement of ``SAFE_COMMIT_RECOVERY_FAILED``, which
# keeps meaning the commit may not have landed). New ``error_code`` values on existing verbs,
# so a minor bump; no field is removed or renamed.
# 1.15.0: ``append-history`` (the safe-commit verbs) can newly fail with
# ``SAFE_COMMIT_UNREQUESTED_PATHS`` (#5903): a pre-commit hook that runs ``git add -u`` swept the
# operator's other modified tracked files into the commit, so the commit DID land -- ``commit_sha``
# names it -- but it carries paths the operation never requested; the operator's real index is
# re-synced for those paths before it is raised. Like ``SAFE_COMMIT_INDEX_RESIDUE`` it refines
# ``SAFE_COMMIT_RECOVERY_FAILED`` (the commit landed). A new ``error_code`` on an existing verb,
# so a minor bump; no field is removed or renamed.
# 1.16.0: ``answer-decision`` now surfaces decision-log commit warnings in its
# ``data`` under the ``warnings`` key when the decision record's ``safe_commit``
# is refused (#6222, follow-up to #3930 which fixed the host ``next --answer
# --json`` surface only). The key is present only when non-empty, mirroring the
# host; a clean commit leaves the payload byte-identical. A new optional,
# additive field on an existing verb, so a minor bump; no field is removed or
# renamed.
# 1.17.0: ``resolve-decision``, ``defer-decision`` and ``cancel-decision`` can newly fail with
# ``DECISION_EVENT_REPAIR_FAILED`` (#5681), and ``DESIGN_STATUS_EVENT_LOG_UNREADABLE`` (already
# returned there for an unreadable decision index) gains a new trigger on them, an unreadable
# event log: an idempotent retry of an interrupted terminal call now re-writes the missing
# ``DecisionPointResolved`` event, and reports its ``event_lamport`` (previously always null on
# an idempotent call). A newly reachable ``error_code`` on existing verbs and a non-null
# ``event_lamport`` on idempotent calls, so a minor bump; no field is removed or renamed.
# 1.18.0: ``consolidate-mission`` now skips a fully-canceled-with-provenance lane at parity
# with host ``consolidate`` (#5814): a lane whose every work package is an acceptable
# canceled-with-provenance ending is no longer merged, so its committed content never lands on
# the target and its work packages are neither gate-evaluated nor marked merged/done. A call
# that used to answer ``success: true`` while shipping that canceled content now still answers
# ``success: true`` but with the canceled lane left off the target (the approved survivor lanes
# land unchanged). A behaviour change to the shipped tree of a previously-``success`` call, so a
# minor bump; no envelope field or ``error_code`` is added, removed or renamed.
# 1.19.0: ``resolve-decision``, ``defer-decision`` and ``cancel-decision`` can newly fail with
# ``DECISION_LOCK_TIMEOUT`` (#4848): the bounded wait on the decisions lock ran out. It used to
# escape as a traceback with an empty stdout. Nothing is written; the failure ``data`` carries
# ``decision_id``, ``mission_slug``, ``lock_path`` and ``timeout_seconds``, and the call can be
# retried. ``open-decision`` now waits on that lock without a bound, so it does not return this
# code. The same three verbs now record a decision's missing ``DecisionPointOpened`` event (an
# interrupted open) before the terminal event, so ``DECISION_EVENT_REPAIR_FAILED`` gains a trigger
# on a first (non-idempotent) call: that opening could not be written, and nothing else was. A new
# ``error_code`` on existing verbs, so a minor bump; no field is removed or renamed.
# 1.20.0: host owned-checkout refusals embedded by ``check-prerequisites``, ``next``, ``plan``,
# ``tasks`` and ``specify`` now use the CLI's C2 error contract, ``{ok: false, error: {code,
# message}}`` (ADR ``2026-10-27-2``, #6353). Each verb reads the code and plain-text message
# from that ``error`` object, so the owned ``error_code`` is unchanged (``plan`` still reports an
# unregistered code as ``PLAN_SETUP_FAILED`` with ``data.reason``). The embedded host payload in
# ``data`` changes shape, so a minor bump; no ``error_code`` is added, removed or renamed.
# 1.21.0: ``consolidate-mission`` and ``accept-mission`` now run the implementation-evidence and
# review-independence axis on EVERY topology (#6715; it covered ``single_branch`` only, #5939).
# ``consolidate-mission`` fails with the existing ``PREFLIGHT_FAILED`` envelope, carrying
# ``data.preflight_error_code(s)``, before it consolidates its first lane; ``accept-mission`` fails
# with the existing ``MISSION_NOT_READY`` and a new optional ``data.evidence_error_codes``. The codes are
# ``IMPLEMENTATION_MISSING``, ``REVIEW_NOT_INDEPENDENT``, ``IMPLEMENTATION_UNREADABLE`` and
# ``EVIDENCE_WINDOW_UNCOMPUTABLE`` (``single_branch`` keeps emitting its ``SINGLE_BRANCH_*``
# aliases). A call that used to answer ``success: true`` while landing a work package approved with
# no owned-file change, or approved by its own implementer, now refuses. A behaviour change on
# previously-``success`` calls plus one additive optional field, so a minor bump; no field or
# ``error_code`` is removed or renamed.
# 1.22.0: the declared ``allowed_error_codes`` set now admits ``SAFE_COMMIT_DIRECTORY_ARGUMENT``
# (#6997), the ``error_code`` of ``SafeCommitDirectoryArgument``: the code has been emitted by
# the safe-commit path since the #6750 fix, which refuses a directory pathspec in
# ``preflight_commit`` BEFORE any HEAD, ref or index mutation (so nothing was committed and the
# refusal carries ``offending_path``), but the contract never registered it. This is a
# completeness fix to the declared set, not a new failure mode -- no behaviour changes -- but
# the contract-visible error-code set grows, so a minor bump; no field or ``error_code`` is
# removed or renamed.
# 1.23.0: the implementation-evidence refusal of ``consolidate-mission`` and ``accept-mission``
# (``data.preflight_error_code(s)`` / ``data.evidence_error_codes``) gains the code
# ``OWNERSHIP_UNRESOLVED`` (``single_branch`` keeps its alias ``SINGLE_BRANCH_OWNERSHIP_UNRESOLVED``,
# #7149). An approved work package whose ``owned_files`` cannot be read (its task file, or the
# ``tasks/`` directory, is missing or unreadable) used to be refused as ``IMPLEMENTATION_MISSING``;
# it is now refused with the new code, and no attestation lifts it. A new ``error_code`` value on
# existing verbs and a changed code on previously-refused calls, so a minor bump; no field is
# removed or renamed.
# 1.24.0: the ``planning_commit.action`` vocabulary of the ``tasks`` verb gains ``"derived"``:
# finalize-tasks records a planning commit read from git for a ``lanes.json`` with none (#7210).
# Purely additive.
# 1.25.0 (Mission lane-worktree-model-hardening, one bump for three additive fields):
# ``consolidate-mission`` success ``data`` gains ``lane_cleanup`` (one object per code lane:
# ``removed`` / ``kept`` / ``retained_by_policy`` with code, remedy, command and recreate hint,
# S5 #7280); a lane the cleanup cannot remove after the landing is reported there and no longer
# fails the envelope or fills ``teardown_error_code`` (coordination-only now). ``specify`` gains
# ``topology_source`` / ``topology_provisional`` and ``tasks`` gains ``topology_decision``
# (provisional topology settled at the first finalize). Additive fields plus a previously-failing
# call that now succeeds, so a minor bump; no field or ``error_code`` is removed or renamed.
# 1.26.0: ``start-implementation``, ``start-review`` and ``transition`` can newly fail with
# ``BOOKKEEPING_FAILED`` (#5642). Their status write goes through the transactional shell, whose
# ``BookkeepingError`` family (policy refusal, lock timeout, unresolvable worktree, diverged or
# unreadable coordination status surface) is NOT a ``TransitionError``, so it escaped every
# ``except`` arm as a raw traceback with an empty stdout. The envelope carries the exception's own
# code in ``data.bookkeeping_error_code``, so a retryable lock timeout stays distinguishable from a
# refusal that needs an operator. A new ``error_code`` on existing verbs, so a minor bump; no field
# or ``error_code`` is removed or renamed.
# 1.27.0: ``answer-decision`` success ``data`` (``Decision.to_dict()``) gains an optional
# ``remediation`` object, ``{"kind": "materialized_coordination_worktree", "path": <worktree>}``,
# present only when the advancing run materialized or restored the Mission's coordination worktree
# (Mission runtime-status-read-door, FR-003). Absent otherwise, so every other payload stays
# byte-identical. Purely additive.
# 1.28.0: ``consolidate-mission`` can newly refuse a ``--target`` retarget before it consolidates
# any lane when the Mission's recorded target cannot be written in this run (#5783): its ``done``
# and flatten bookkeeping still go to the recorded target, from a checkout on the ``--target``
# branch. The envelope ``error_code`` stays ``PREFLIGHT_FAILED``; ``data.preflight_error_code`` /
# ``preflight_error_codes`` carry ``TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE``. A call that
# could answer ``success: true`` with the bookkeeping uncommitted now refuses, so a minor bump;
# no field or ``error_code`` is removed or renamed.
# 1.29.0: ``consolidate-mission`` can newly refuse before it consolidates any lane when a checkout
# holding the target or the Mission branch marks a file the run writes as skip-worktree (#7692):
# the run's status commit could not stage it (with the bit on ``status.events.jsonl`` the command
# landed, then crashed in its ``done`` commit with no rollback). ``PREFLIGHT_FAILED`` with
# ``data.preflight_error_code`` / ``preflight_error_codes`` = ``CHECKOUT_SKIP_WORKTREE_ENTRIES``.
# A call that could answer ``success: true`` (the bit on a file this path never writes, such as
# ``meta.json``) now refuses too, so a minor bump; no field or ``error_code`` is removed or renamed.
# 1.30.0: the ``tasks`` verb's pass-through ``data`` gains ``kind_normalised`` (#7829), the
# finalize-tasks record of the work packages it recorded as ``code_change`` in a lane topology
# (#7809): a list of ``{wp_id, from, to, paths_outside_kitty_specs}``, empty when none. Present on
# every successful run and on ``--validate-only``. Purely additive; no field or ``error_code`` is
# removed or renamed.
# 1.31.0: ``consolidate-mission`` can newly refuse before it consolidates any lane when a merge on
# an approved code lane carries content of its own and no review approval of that lane reaches it
# (#5604): a hand resolution of a conflict, or a merge made inside a canceled work package's window.
# ``PREFLIGHT_FAILED`` with ``data.preflight_error_code`` / ``preflight_error_codes`` =
# ``RESOLUTION_MERGE_UNREVIEWED``. The stale-lane failure text in ``data.errors`` for an approved
# lane now prints the re-review route (reopen, ``implement --incorporate <sibling lane>``, resolve,
# ``for_review``, an independent approval, re-run); text only, no new field. A call that could
# answer ``success: true`` now refuses, so a minor bump; no field or ``error_code`` is removed or
# renamed.
# 1.32.0 (#7860): a repo-root-lane WP's workspace resolution on ``start-implementation`` and
# ``resolve-workspace`` (and the ``transition`` / ``start-review`` stamp path) never puts an
# unregistered code in the envelope ``error_code`` (#5642 / PR-CONTRACT-002): a refusal whose code
# the contract does not register (``PLANNING_CHECKOUT_MISSING``, ``WRITE_CHECKOUT_WRONG_BRANCH`` /
# ``_OCCUPIED`` / ``_DIRTY``, which used to leak on ``start-implementation``) is reported under the
# existing ``LANE_ALLOCATION_FAILED`` (``TRANSITION_REJECTED`` on the stamp path) with the real code
# in the new optional ``data.workspace_error_code``; a failure with no code (an unreadable
# ``meta.json``, a WP that cannot be resolved) is named in the new optional ``data.error_type``.
# ``resolve-workspace`` on a planning-lane WP now resolves the workspace and can fail with these.
# For a default Mission's planning WP before it lands, ``workspace_path`` / ``lane_branch`` now name
# the Mission-branch checkout and the Mission branch (values, not keys), and the ``execution_mode``
# stamp of a planning-lane WP is ``direct_repo`` on every topology. Additive optional keys plus a
# changed ``error_code`` on previously-leaking refusals, so a minor bump; no key is removed or
# renamed.
# 1.34.0 (#7940): ``consolidate-mission`` keeps the mission branch when a commit another writer made
# during the call is on it, instead of deleting it at the tip read at cleanup. ``PREFLIGHT_FAILED``
# with ``data.teardown_error_code`` = ``COORD_MOVED_AFTER_LANDING`` (an existing code); the landing
# stays. A call that could answer ``success: true`` now refuses, so a minor bump; no field or
# ``error_code`` is removed or renamed.
# 1.35.0: an orchestrator-claimed Mission can be accepted, and a descoped one too (#5781, #5818,
# #7644). ``start-implementation`` and ``transition --to claimed`` record ``agent`` = ``--actor``
# in the claim's ``policy_metadata`` beside the ``--policy`` keys (no ``--policy`` key can
# override it), so the snapshot names an owner and the host ``move-task`` ownership guard applies
# to API-claimed work packages. ``transition --to planned`` releases the runtime claim
# (``agent``/``shell_pid``/``shell_pid_created_at``) and clears the review override, as
# ``move-task --to planned`` does. ``accept-mission`` lists in ``incomplete_wps`` only work
# packages that are not at an acceptable ending (a WP canceled with operator provenance is no
# longer listed; a synthetic cancellation still is), and its readiness gate reads the
# implementer from the event log, never demanding one for a WP canceled with operator
# provenance before any claim (a synthetic cancellation still is asked, #7936). A call that
# refused ``MISSION_NOT_READY`` can now succeed, and its success payload gains ``canceled_wps``
# (the descoped work packages), so a minor bump; no field or ``error_code`` is removed or
# renamed.
# 1.36.0 (R-7, operator decision 2026-12-10): ``consolidate-mission`` refuses, before its first
# merge, a landing that changes another Mission's files (beyond its status pair, which 1.33.0
# covers) outside the owned_files of the approved work packages whose work carries the change.
# ``PREFLIGHT_FAILED`` with ``data.preflight_error_code`` = ``OTHER_MISSION_CHANGE_UNAUTHORIZED``
# (a new code). A call that could answer ``success: true`` now refuses, so a minor bump; no field or
# ``error_code`` is removed or renamed.
# 1.37.0 (DL10, B6'): experimental verbs are explicit and contained. ``consolidate-mission``
# refuses ``UNSUPPORTED_CAPABILITY`` before any repository read unless
# ``SPEC_KITTY_ORCHESTRATOR_EXPERIMENTAL`` is truthy (``data``: ``capability``, ``experimental``,
# ``opt_in_env``, ``host_command``). ``delivery_profile.supported`` omits it unless opted in, and
# ``--require-capability consolidate-mission`` refuses likewise; ``delivery_profile`` gains
# ``experimental`` (``opt_in_env``, ``opted_in``, ``refused``, ``labelled``). ``accept-mission``
# is labelled experimental and still runs. A call that ran can now refuse, so a minor bump; no
# field or ``error_code`` is removed or renamed.
# 1.38.0 (#5197): the declared ``allowed_error_codes`` set admits ``COMMIT_SIGNING_UNAVAILABLE``,
# the ``error_code`` of ``SafeCommitSigningUnavailable``. Safe commit now honours the user's
# ``commit.gpgsign``; when it is true and the signer cannot sign without a prompt, the commit is
# refused BEFORE anything is staged or committed (the index and every ref are unchanged). A new
# ``error_code`` value on existing verbs, so a minor bump; no field or ``error_code`` is removed
# or renamed.
# 1.39.0 (#8176): ``accept-mission`` and ``consolidate-mission`` can newly refuse in their origin
# gate, before they read evidence or move a branch, when the repository root checkout holds no
# ``meta.json`` for the Mission: the placement seam no longer answers with the checked-out
# branch. The envelope ``error_code`` stays ``MISSION_NOT_READY`` / ``PREFLIGHT_FAILED``;
# ``data.preflight_error_code`` / ``data.preflight_error_codes`` carry ``PLANNING_CHECKOUT_MISSING``,
# ``MISSION_METADATA_NOT_CHECKED_OUT``, ``MISSION_METADATA_UNRECORDED``,
# ``PLANNING_WRITE_REF_UNAVAILABLE`` or ``MISSION_AMBIGUOUS_SELECTOR`` (``data.origin_freshness`` is
# then empty). The same refusal
# reaches the verbs that write for the Mission, each under its existing envelope ``error_code``:
# ``transition``, ``start-implementation`` and ``start-review`` answer ``TRANSITION_REJECTED`` and
# ``record-analysis`` answers ``PLACEMENT_RESOLUTION_REQUIRED``, each with the refusal's code in
# the new ``data.preflight_error_code``; ``plan`` answers ``PLAN_SETUP_FAILED`` with the code in
# ``data.error_code`` and ``data.reason``; ``check-prerequisites`` answers
# ``CHECK_PREREQUISITES_FAILED`` with the code only as the prefix of ``data.message`` (it has no
# field for it). ``record-analysis`` also carries ``data.mission_slug``. ``append-history`` is an
# exception: it does not refuse, and for a Mission folder no branch records it still returns
# success and appends its annotation row to the uncommitted status files in the repository root
# checkout. A call that used to succeed can now refuse, so a minor bump; no field or
# ``error_code`` is removed or renamed.
# 1.40.0 (#8241): ``consolidate-mission`` refuses, before any branch moves, a Mission whose
# acceptance was never recorded (``meta.json`` has no non-empty ``accepted_at``; ``accept-mission``
# records it), unless a merge record for the Mission already exists: ``PREFLIGHT_FAILED`` with
# ``data.preflight_error_code`` = ``ACCEPTANCE_NOT_RECORDED`` (a new code). A call that could answer
# ``success: true`` now refuses, so a minor bump; no field or ``error_code`` is removed or renamed.
# 2.0.0 (ADR 2026-12-17-1): the ``specify`` verb's success ``data`` no longer carries
# ``origin_binding`` (``{attempted, succeeded, error}``). The pending-origin binding it reported
# was retired with the tracker integration; since #6164 it could only read ``attempted: false``.
# A declared removal of a field, so a major bump; no ``error_code`` is added, removed or renamed.
CONTRACT_VERSION = "2.0.0"
MIN_PROVIDER_VERSION = "0.1.0"

# Banned flags: enforced by parse_and_validate_policy() below (a policy whose
# dangerous_flags include any of these is rejected). The CI scan excludes this
# file from the banned-flag grep (this is the allowlist definition itself).
BANNED_FLAGS: frozenset[str] = frozenset(
    [
        "--full-auto",
        "--yolo",
        "--dangerously-bypass-approvals-and-sandbox",
        "--dangerously-skip-permissions",
    ]
)

SECRET_PATTERN = re.compile(r"(token|secret|key|password|credential)", re.IGNORECASE)

_REQUIRED_POLICY_FIELDS = (
    "orchestrator_id",
    "orchestrator_version",
    "agent_family",
    "approval_mode",
    "sandbox_mode",
    "network_mode",
    "dangerous_flags",
)

_STRING_POLICY_FIELDS = (
    "orchestrator_id",
    "orchestrator_version",
    "agent_family",
    "approval_mode",
    "sandbox_mode",
    "network_mode",
)


def _new_correlation_id() -> str:
    return "corr-" + uuid.uuid4().hex


def make_envelope(
    command: str,
    success: bool,
    data: dict[str, Any],
    error_code: str | None = None,
) -> dict[str, Any]:
    """Build a canonical JSON response envelope.

    Args:
        command: Short command name (e.g. "contract-version").
        success: Whether the operation succeeded.
        data: Payload data dict (may be empty on failure).
        error_code: Machine-readable error code string (None on success).

    Returns:
        Envelope dict with 7 required keys.
    """
    return {
        "contract_version": CONTRACT_VERSION,
        "command": f"orchestrator-api.{command}",
        "timestamp": now_utc_iso(),
        "correlation_id": _new_correlation_id(),
        "success": success,
        "error_code": error_code,
        "data": data,
    }


@dataclass
class PolicyMetadata:
    """Parsed and validated orchestrator policy metadata."""

    orchestrator_id: str
    orchestrator_version: str
    agent_family: str
    approval_mode: str
    sandbox_mode: str
    network_mode: str
    dangerous_flags: list[str]
    tool_restrictions: str | None = None


def _reject_secret_like_policy_value(field_path: str, value: Any) -> None:
    if isinstance(value, str):
        if SECRET_PATTERN.search(value):
            raise ValueError(
                f"--policy field '{field_path}' appears to contain a secret "
                f"(matched pattern: token|secret|key|password|credential). "
                f"Do not pass secrets via --policy."
            )
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _reject_secret_like_policy_value(f"{field_path}[{index}]", item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            _reject_secret_like_policy_value(f"{field_path}.{key}", item)


def parse_and_validate_policy(raw_json: str) -> PolicyMetadata:
    """Parse --policy JSON, validate structure, reject secret-like values.

    Args:
        raw_json: JSON string from the --policy CLI option.

    Returns:
        Validated PolicyMetadata dataclass.

    Raises:
        ValueError: If required fields are missing, types are wrong,
                    or secret-like values are detected.
    """
    import json

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--policy is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("--policy must be a JSON object")

    # Validate required fields are present
    for field_name in _REQUIRED_POLICY_FIELDS:
        if field_name not in data:
            raise ValueError(f"--policy missing required field: '{field_name}'")

    for field_name in _STRING_POLICY_FIELDS:
        if not isinstance(data[field_name], str):
            raise ValueError(f"--policy.{field_name} must be a string")

    # Validate dangerous_flags is a list
    if not isinstance(data["dangerous_flags"], list):
        raise ValueError("--policy.dangerous_flags must be a JSON array")

    for flag in data["dangerous_flags"]:
        if not isinstance(flag, str):
            raise ValueError("--policy.dangerous_flags entries must be strings")
        if flag in BANNED_FLAGS:
            raise ValueError(f"--policy.dangerous_flags contains a banned flag: {flag!r}. Banned flags must never appear in orchestrator policy payloads.")

    tool_restrictions = data.get("tool_restrictions")
    if tool_restrictions is not None and not isinstance(tool_restrictions, str):
        raise ValueError("--policy.tool_restrictions must be a string or null")

    # Validate all policy values: reject secret-like strings at every depth.
    for field_name, value in data.items():
        _reject_secret_like_policy_value(field_name, value)

    return PolicyMetadata(
        orchestrator_id=data["orchestrator_id"],
        orchestrator_version=data["orchestrator_version"],
        agent_family=data["agent_family"],
        approval_mode=data["approval_mode"],
        sandbox_mode=data["sandbox_mode"],
        network_mode=data["network_mode"],
        dangerous_flags=list(data["dangerous_flags"]),
        tool_restrictions=tool_restrictions,
    )


def policy_to_dict(policy: PolicyMetadata) -> dict[str, Any]:
    """Convert PolicyMetadata to a plain dict for storage in events."""
    return dataclasses.asdict(policy)


__all__ = [
    "CONTRACT_VERSION",
    "MIN_PROVIDER_VERSION",
    # BANNED_FLAGS: demoted — referenced intra-module by parse_and_validate_policy;
    # no cross-module src/ from-import callers (WP01 harden-dead-symbol-gate-01KW0RJR).
    "make_envelope",
    # PolicyMetadata: demoted — return type used only within this module;
    # no cross-module src/ from-import callers (WP01).
    "parse_and_validate_policy",
    "policy_to_dict",
]
