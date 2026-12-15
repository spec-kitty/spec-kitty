---
title: 'ADR: Terminus-Safety Invariant — gate-then-mutate-with-rollback across merge, accept, and mission close'
description: 'Terminus-safety invariant: completion commands gate-then-mutate with rollback on failure, enforced by one shared terminal-readiness authority.'
status: Accepted
doc_status: active
kind: ADR
date: '2026-09-19'
updated: '2026-12-13T00:00:00Z'
---

## Context and Problem Statement

> **Operator-ratified (agentic-framework-core-team, Stijn Dejongh, 2026-09-19)** for the
> milestone-#11 Slice C mission `terminus-safety-invariant` (`01M2XFT756GZDJR08HS1QZ1XJY`),
> parented under epic [#3897](https://github.com/spec-kitty/spec-kitty/issues/3897).
> Decisions D1–D3 were made by the operator via a scope-fork question before the spec;
> D4–D5 are consequent design decisions made under that mandate and flagged for veto.
> Mechanism claims carry `file:line` verified at HEAD `207bbc1307` (v4.0.0rc4); the
> implementing WPs re-verify exact lines as `main` advances.

Spec Kitty's completion commands — `spec-kitty merge`, `spec-kitty accept`, and
`spec-kitty mission close` — share a latent **defect class**, not four independent bugs:

> A completion/terminus command mutates (or destroys) durable mission state **past a
> precondition it never hard-enforced**, and when a later step fails there is **no
> rollback** — leaving the mission wedged, split-brain, or falsely completed.

Four issues are the same shape:

- **#4764 (anchor)** — with the default `policy.merge_gates.mode: warn`, a missing-approval
  gate is emitted as a *non-blocking warning* (`policy/merge_gates.py:121` `is_blocking =
  mode=="block"`; `overall_pass` at `:53-54`), so the stop at `merge/executor.py:380-382`
  never fires. Merge then consolidates the lane (`_phase_merge_lanes`, `executor.py:1816`
  → `consolidate_lane_into_mission` `:443`) and bakes `mission_number` into the coordination
  `meta.json` (`_bake_mission_number_into_mission_branch` `:506` → `ordering.py:463/485`)
  **before** the post-merge backstop discovers no approval and exits 1
  (`done_bookkeeping.py:392`→`:497-503`) with no rollback. The lane is left with 0 commits
  beyond coordination, so the `for_review` gate rejects it forever; coordination vs primary
  `meta.json` split-brain on `mission_number`; unreviewed code is now on the mission branch
  a later squash carries to the mainline.
- **#4765 (anchor)** — `mission close` (non-discard, `mission_type.py:639-645`) tears down
  the coordination worktree and commits a `runtime_post_completion` retrospective to the
  mainline with **no** merged/terminal precondition, contradicting its own `--help`
  (`:514`).
- **#4474 (fold)** — the `mission_number` bake fail-opens on the coordination path (the exact
  bake step #4764 also mutates).
- **#2745 (fold)** — the general statement of terminus half-termination across merge + accept
  + mission-close, including the direct-on-target fallback path.

A point fix on any one reopens the others, and each command today computes "is this mission
terminally ready" a *different* way (an evidence-gate loop, an acceptance matrix, a
reopen-style completion reader, and ~9 hand-inlined `is_acceptable_ending` loops). So this is
one ADR, one invariant, one shared authority — not four patches.

## Decision

### D1 — Scope: one cross-cutting invariant (operator)

Establish a single **terminus-safety invariant**: every completion command must
**gate-then-mutate-with-rollback**. Fold #4764 + #4765 + #4474 + #2745 into one mission
rather than shipping isolated point-fixes. Sibling clusters (merge cleanup/abort
#4753/#4754/#4762; finalize-tasks #4075/#4758/#3874; `next` FSM #4161; view-consistency
#3967) stay separate.

### D2 — `warn` softens evidence-quality only (operator)

`policy.merge_gates.mode: warn` softens **evidence-quality** gates only (review verdict,
risk, hollow-review). The **terminal-lane invariant** — "every non-cancelled work package is
at an acceptable ending (approved/done)" — is enforced **HARD regardless of mode**.
Consequence: merge gets an **unconditional merge-ready precondition** placed *before* lane
consolidation, hoisted out of the mode-softened evidence gate — **not** a rollback-only fix
that would keep the fail-open and merely make it recoverable.

### D3 — Parent under epic #3897 (operator)

Parent the mission under epic #3897 (Mission-lifecycle robustness — preflight +
abandon/clean-partial), whose charter already owns "preflight before mutating" and "failed
attempts left mission in debris". (#2745 keeps its existing epic #1795 lane-mechanics parent;
it is folded for the fix, not reparented.)

### D4 — Per-command predicates through one shared authority (agent; flagged for veto)

**Reject** reusing a single `is_mission_completed` predicate across all three commands. It is
semantically wrong in opposite directions: it returns **False** for a normal merge-ready
mission (merge is what bakes `approved`→`done`; pre-merge WPs are `approved`, not `done`) so
it would *false-block every ordinary merge*, and it short-circuits **True** on `merged_at`
(`status/lifecycle.py:344`) so on `--resume` (baseline stamped mid-flight,
`executor.py:960`→`baseline.py:199`) it would *pass vacuously*. Instead:

- **merge** → a **merge-ready** predicate = every non-excluded WP ∈ {approved, done} ∪
  acceptably-cancelled, evaluated **unconditionally** (never routed through the mode-softened
  gate).
- **mission close** (non-discard) → **`is_mission_merged`** (merged baseline present,
  reopen-aware) — *not* `is_mission_completed`. An all-terminal-but-**unmerged** mission (e.g.
  all-cancelled) must be abandoned via `--discard`, not torn down as a completion; this
  matches the command's `--help`.
- **accept** → already gate-then-mutate (`accept.py:991` `if not summary.ok: raise Exit(1)`,
  all mutating writes strictly after) — the **canonical precedent** the other two are brought
  up to.

All three route their terminal-readiness check through **one shared authority** built on the
already-canonical per-lane reader `status_lanes.is_acceptable_ending` (+ `has_operator_provenance`)
and `status_lanes.TERMINAL_LANES`. The missing piece is a single aggregate
("is every non-cancelled WP at an acceptable ending?"), added in the orchestration-free
`status_lanes` module — **not** a 6th divergent definition. Adoption is scoped to
`specify_cli` in this mission; the runtime-side inline loops are **not** rewired here.

*Placement caveat (post-review correction).* `status_lanes` is a pure, I/O-free vocabulary
(stdlib-only imports) that today lives in the top `specify_cli` layer, so `runtime` already
reaches it **upward** (`runtime/next/committed_authority.py`, `runtime_bridge.py`) through the
shrink-only `runtime → specify_cli` ledger. That top-layer placement is the *cause* of the
ledger entry, not a reason to leave it alone: relocating this leaf vocabulary to a lower shared
layer (`kernel`/`mission_runtime`) is the direction that lets both `runtime` and `specify_cli`
depend on it **downward** and would *shrink* the ledger. The relocation is deliberately out of
scope for this safety mission (it touches the `runtime` layer) and is named as future-architecture
debt rather than justified away by an inverted ledger argument.

### D5 — Direct-on-target rollback scoping (agent; flagged for veto)

The invariant has two halves. The **abort-before-mutation precondition** (D2/D4) closes
#4764, #4765, #4474 and the entry points of #2745, and is fully in scope. The
**rollback-after-target-advance on the direct-on-target path** (SINGLE_BRANCH / LANES-without-coord;
done is marked *after* the target ref advanced, `executor.py:971-985`) is a **distinct, harder
seam with no existing machinery** — the rollback scope must include the target ref
(`ordering.py:485`), not just the coordination ref. It is planned as its own work package with
a red-first test; if it proves mission-sized, only that sub-part is deferred as a tracked
#3897 follow-up, with the direct-on-target path still made safe by a *refuse-before-advance*
guard. Because the terminal precondition runs before the target ref advances, the **unsafe**
interim — unreviewed code promoted to target, or a mission falsely recorded complete — is
unreachable. A *benign* under-marked state (an approved mission whose target advanced but whose
`done`/bake bookkeeping did not finish) remains reachable but is resume-recoverable; full
target-ref rollback on this path is exactly the deferred #3897 seam. "Unreachable" is scoped to
the unsafe class, not to all half-completion.

### D6 — Fold #2745's completion affordances (operator, post-spec)

The post-spec squad found #2745 is a 3-facet bundle: (1) direct-on-target half-termination
(safety); (1-affordance) no way to *complete* a direct-on-target mission with no lane branch;
(2) `accept` guidance (appears already fixed — the protected-primary hard-reject was removed,
`accept.py`); (3) `mission close` chokes on an orphaned `coordination_branch` (doubled slug, no
`--json`). The operator ruled to fold the **completion affordances** too, not just the safety
facet: add `merge --skip-lanes`/`--no-lanes` (a transactional completion path for direct-on-target
missions that still enforces the terminal precondition — no bypass), and fix mission-close orphan
tolerance / doubled-slug / `--json`. This mission therefore **fully closes #2745**; facet-2 is a
liveness confirmation.

### D7 — #4474 gets a delivering requirement (agent, post-spec repair)

#4474 was initially folded in name only: the merge-ready precondition (D2/D4) prevents baking a
*not*-merge-ready mission, but #4474's defect is a *merge-ready* coord mission whose `mission_number`
bake reads meta.json from the mission-branch tree (`merge/ordering.py:398-414`) and **fail-opens**
(`return False`, number lost, `doctor` stuck at `pending`) when it is absent there. That is the
opposite failure mode from #4764 (which bakes too early → split-brain). A distinct delivering
requirement (topology-aware write-back, or operator-visible surfacing of the unbaked field) closes
#4474's real defect so its red-first test is genuinely green-after.

### Transactional rollback: unify, don't fork

The coordination-path rollback **unifies** the existing fragmentary machinery
(`_capture_pre_target_coord_ref_sha` `:553`, `_restore_and_guard_coord_coherence` `:788`,
`_revert_coord_done_commit` `:644`) into one coord-transaction primitive with **named
checkpoints** (a new *pre-mutation* checkpoint captured before consolidation, plus the
existing *pre-done* checkpoint), rather than adding a second capture/restore authority. The
rollback must run before worktree teardown and must keep committed coordination `done`
markers and worktree bytes mutually coherent so `--resume` reads a consistent state.

**Guarantee framing (post-review correction).** The **precondition** (D2/D4), not the rollback,
is the load-bearing guarantee that closes #4764: it runs before the first mutation regardless of
gate mode, so an unapproved mission never consolidates. The rollback is **best-effort
defense-in-depth**, and its strength varies by path — atomic for a single-lane (or first-lane)
consolidation failure and for the mission→target step (coordination ref, target ref, and any
orphan `mission_number` bake all reset), but it **degrades** to abort-and-mark-for-reconcile-heal
on a multi-lane *partial* consolidation (a landed lane-merge commit cannot be `git revert`-ed
across a range without an explicit `-m`), and a consolidation-*success*-then-later-failure leans
on `_phase_merge_lanes` resume-idempotency rather than a rewind. None of these degradations reopen
#4764 — the precondition does the closing — but the rollback should not be read as a peer atomic
transaction across the whole merge.

### Amendment 2026-09-29 — one pre-mutation snapshot, one CAS rollback authority (slice 10)

> **Operator-ratified** in mission `consolidation-claim-rollback-integrity-01M3PD1T`
> (Decision Moments `01M3PD3NAECRSVPYZ6J5KWDTDW` scope, `01M3PD3VP1YTQ4D17HT96JA0T2`
> CAS ref restore, `01M3PJWGGKTRT9W03MJHFV44Q2` planning self-heal). Issues #5338, #5318,
> #5332, #5296 under epic #5001.

The "unify, don't fork" rule above is kept and extended; on the rollback path it is
**superseded** in one respect — rollback is a compare-and-swap ref restore, not a forward
`git revert`:

- **A1 — Refuse before the first mutation.** A claim that fails its integrity check
  (explicit claim refusal, unresolved coordination surface, empty claim against a non-empty
  manifest) exits non-zero in `_capture_reconciliation_claim`, inside the pre-mutation
  fresh-record guard, using the same predicate the gate uses
  (`reconciliation.claim_integrity_refusal`). A resume whose reconciliation already passed for
  the current target tip is exempt (#5021).
- **A2 — One snapshot.** Before the first mutation the run persists
  `ConsolidationState.pre_mutation_refs` (target, mission branch, coordination branch when
  present, every lane branch). `--resume` never recaptures it; a snapshot first captured when an
  older record (no snapshot) was resumed lists its live-captured entries in
  `resume_seeded_refs`, and the report calls them "snapshot taken when this record was resumed",
  not pre-consolidation. **Lane branches are report-only** (`snapshot_lane_branches`):
  consolidation never moves them, so they are snapshotted for the report but never recorded and
  never restored (amended 2026-11-26, see below: the run's own recorded auto-rebase move of a lane
  is restored). After every mutating phase the run records `post_mutation_refs` — the
  compare-and-swap expected value — **only for the target/mission/coordination branches whose tip
  changed during that phase** (entry tips captured before the phase), except when the phase
  failed on a compare-and-swap refusal (`RefAdvanceError`/`RefRestoreError`: that tip belongs to
  another actor). A `RefResyncError` (the CAS write succeeded, only a checkout resync failed) IS
  recorded: the ref holds this run's tip. Per attempt, `restore_targets` keeps an operator's own
  change made between attempts.
- **A3 — One rollback authority.** `consolidation/rollback.py::rollback_to_snapshot` restores
  each snapshotted branch only while it is still at this run's recorded post tip, resyncs every
  checkout of it (dirty-checked first, via the shared `ref_advance._resync_checkouts`), reports
  per branch (restored / already at snapshot / lane kept / lane missing / NOT restored with
  observed vs expected), and clears the bake/completed/passed bookkeeping only after a full
  restore. A run-movable branch that moved with **no** recorded post tip (a kill inside a phase
  before its recorder ran) is NOT restored — never reported untouched — so `--abort` keeps the
  record and exits 1. A **missing** snapshotted branch never blocks the rest: a missing lane
  branch is reported with a `git branch <b> <sha>` recreate hint; a missing target/mission/
  coordination branch is NOT restored with the same hint. It is called by the gate/projection
  wrapper in the driver and by `consolidate --abort` (before the record is cleared, under the
  consolidation lock); an AST pin keeps the caller set closed. A landing verified by an earlier
  attempt (anchor == live target tip) is never rolled back.
- **A4 — Truthful text.** Refusal and failure output is followed by the rollback report; no
  message in these paths claims that nothing was mutated when a branch moved.
- **A5 — No dependency self-heal onto the target checkout.** A planning-lane claim whose
  repository root checkout is on the target branch waives code-lane ancestry instead of merging
  code lanes there; the code reaches the target only through consolidation's attribution window.

**Remaining authorities (deprecated, retirement condition: routed through A3).**
`_reset_coord_to_checkpoint`, `_revert_orphan_target_bake_commit`,
`_rollback_target_after_failed_reconciliation` (now a redundant backstop that the authority
reports as already-at-snapshot) and `coordination/coherence.py::repair_coord_strand`, plus the
other in-phase exits between the first mutation and the gate — tracked as #5385. Resume-side
residuals #5371 and #5372 are out of scope.

**Residuals of A2/A3 (pre-PR squad, not closed here).**

- *Same-phase foreign commit.* Recording compares tips at phase entry and exit, so a foreign
  commit that lands on a run-movable branch inside the same phase, after this run's own CAS
  advance of that branch and before the phase's recorder runs, is recorded as this run's and a
  later rollback restores over it. The window is one phase long.
  *Closed by Amendment 2026-12-08 (#8030): the recorder also requires the intent-chain proof.*
- *Same-mission `--abort` racing a live run (F7).* `--abort` takes the global consolidation lock
  owner-gated by the mission id, which a live run of the SAME mission also holds; an abort issued
  while that run is still mutating is not excluded by the lock. This is the pre-existing
  owner-token scheme, unchanged by this amendment.

### Follow-up 2026-09-30 — every post-mutation exit goes through A3 (#5385)

Mission `single-rollback-authority-01M3RCP4`, issue #5385. The A3 "remaining authorities" list
above is superseded by this follow-up.

- **One door.** One `try` in `_run_lane_based_consolidation_locked` covers every phase from
  `_phase_merge_lanes` through `_phase_reconcile_before_teardown`. A non-zero `typer.Exit`, any
  exception, or an interrupt (`BaseException`) calls `_report_rollback` →
  `rollback_to_snapshot`, then re-raises the original error. `typer.Exit(0)` passes through. If
  the rollback itself fails, or is interrupted by a second Ctrl-C, it prints "Rollback could
  not complete" and the original error still propagates. After a full rollback the merge record
  claims no completed WPs and no bake.
- **Retired.** `_reset_coord_to_checkpoint`, `_revert_coord_done_commit`,
  `_rollback_to_pre_mutation_checkpoint`, `_revert_orphan_target_bake_commit` and
  `_capture_pre_mutation_coord_checkpoint` are deleted. `_heal_pending_coord_reconcile` runs
  only at resume start. Remaining second restore paths: `_rollback_target_after_failed_reconciliation`
  (the gate FAIL/REFUSE target CAS restore) and `coordination/coherence.py::repair_coord_strand`.
- **Pin.** `tests/consolidation/test_single_rollback_authority.py` requires all 11 span phase
  calls inside the door (whose reporting handlers end in a bare `raise`, and whose `typer.Exit`
  handler reports only under an `exit_code` guard), forbids a `revert` argv in `executor.py`, and
  forbids the retired names in `src/`.
- **Protected-target preflight.** Before any branch moves (pre-lock), consolidate refuses a
  mission whose pending done bookkeeping the workflow mutation policy would refuse (for example
  a LANES mission recorded for protected `main`), with the policy's own code
  `PROTECTED_BRANCH_REFUSED`, message and remedy. It reads the recorded meta target, not
  `--target` (the retarget itself is judged separately since 2026-10-31, below); it applies only
  while some WP still needs its done write (an all-done resume is not refused); it honours `SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS`; `--dry-run` reports the same
  code. It reuses the transaction's own gate (`BookkeepingTransaction.preflight_refusal`,
  `status_write_refusal`), so there is no second protected-branch list. A
  `BookkeepingPolicyRefused` that reaches the command layer is printed readably, exit 1. When
  a merge record for the mission already exists (a `--resume`, or a re-run after a crash), the
  refusal does not claim that no branch moved; it names `spec-kitty consolidate --abort` to
  restore what an earlier attempt moved. A mission the probe cannot resolve (unresolvable
  context, unreadable `meta.json`) is an `Error:` line and exit 1, not a traceback.
- **orchestrator-api.** `orchestrator-api consolidate-mission` has its own lane consolidation
  path (`_execute_lane_merge`). It runs the same preflight before any gate or merge, on both its
  code-lane path and its planning-artifact-only closeout, and puts the policy's code, message
  and next step in its failure envelope.
- **Residuals (named, not closed).**
  - A `BookkeepingPolicyRefused` can still escape unrendered from `_record_operator_attestations`
    (inside the lock, before the snapshot, with `--attest-*`) and from post-gate phases.
  - The orchestrator-api path has no rollback door: a failure the preflight does not foresee
    (for example a legacy mission, which is not probed) still leaves its target advanced.
  - Legacy missions are not probed by the preflight.
  - A coord mission with a missing coord branch still fails closed after squashing (the door
    rolls it back).
  - A stale lane auto-rebased during lane consolidation keeps its merge commit after a rollback
    (lanes are report-only). (Closed 2026-11-26, see the amendment below.)
  - The resume-start heal is a forward revert that runs before the attempt; a later rollback
    treats it as the restore floor.
  - A checkout whose resync failed after its branch moved looks dirty and is reported NOT
    restored.
  - On a protected `single_branch` landing, the write checkout switched to the target stays there
    after a rollback.
  - Out of scope: #3536, #5371, #5372.

### Follow-up 2026-10-04 — presence axis, status-write guard, wider lag recovery (#5613)

Issue #5613, a hardening follow-up to #5569, #5570, #5571 and #5572. The rollback authority
is unchanged; this follow-up adds two refusals in front of it, widens the resume recovery and
names one teardown refusal.

- **Presence axis.** The reconciliation gate FAILs with `APPROVED_CONTENT_MISSING` and rolls
  back through `rollback_to_snapshot` when an approved code lane's own net change to a path is
  not on the target, the target left that path alone since the lane was cut, and no later
  approved lane built atop it superseded the path
  (`MergeOutcomeVerifier._approved_content_divergence`). It is strategy-independent. The
  typical cause is an operator who committed the staged deletions of a lagging checkout and
  then resumed. A lane built atop another is judged against what it started from, so a target
  that holds only the dependency's state still reports the dependent lane's change as dropped.
  It does not judge a path the target also changed.
- **Status-write guard.** A coordination status write refuses before it writes
  (`coordination/status_surface_guard.py`, called by `BookkeepingTransaction`):
  `COORD_STATUS_SURFACE_DIVERGED` when the worktree's `status.events.jsonl` lost events its
  HEAD has committed, `COORD_STATUS_SURFACE_UNREADABLE` when the committed log is malformed,
  repeats an event id or cannot be read. Extra uncommitted lines are tolerated.
- **Lag recovery.** `consolidate --resume` recovers in place a coordination worktree, a mission
  worktree and a lane worktree that provably only lags its own HEAD, as it already did for the
  repository root checkout. Each is proven against its own entry in `pre_mutation_refs`
  (`pre_mutation_coord_sha` for the coordination worktree, `pre_mutation_target_sha` for the
  root). A resume-only preflight leg refuses a dirty worktree on the mission branch only when a
  lane remains to be consolidated or the worktree actually lags. A lag plus an operator edit in
  a non-root worktree is never reset; it gets patch-based advice.
- **`COORD_MOVED_AFTER_LANDING`, exit 75.** When the coordination branch (or the mission branch
  of a mission without coordination topology) moved after the landing was verified and the
  compare-and-swap delete kept it, `consolidate` renders the code as a message suffix and exits
  75. The landing is not rolled back. `orchestrator-api consolidate-mission` reports the code in
  `data["teardown_error_code"]` under its unchanged `PREFLIGHT_FAILED` envelope.
- **Remaining second restore paths.** The list of the 2026-09-30 follow-up gains one entry:
  resume recovery still performs a raw `git reset --hard HEAD`
  (`_recover_behind_head_primary_on_resume`), now on four checkout roles: repository root
  checkout, coordination worktree, mission worktree and lane worktree.
- **Residuals (named, not closed).**
  - ~~The rollback's byte-restore leaves the coordination worktree's status files dirty; the
    status-write guard refuses on them, the rollback does not clean them.~~ Closed by #5638:
    `rollback_to_snapshot` brings the checkout of a coordination branch it leaves in place
    back to that branch's tip (`ref_advance.resync_checkouts_to_tip`, toolchain residue only);
    the guard stays as the backstop. A non-residue edit in that checkout refuses the resync;
    the report then names the change and the remedy (commit or stash it, re-run `--resume` or
    `--abort`). Residue is `is_toolchain_generated_churn`, which counts
    `kitty-specs/*/status.events.jsonl` and `status.json`: an uncommitted status-log line there
    (for example from an interrupted write) is reset by the resync. Those bytes were already
    overwritten by the rollback's own byte-restore, so no operator-authored work is lost, but
    the reset is silent. The predicate is unchanged.
  - Lane-branch deletes still use `git branch -D`.
  - A corrupt `state.json` falls back to the generic dirty-checkout advice.
  - The repository root checkout with a lag plus an operator edit keeps the stock "Commit,
    stash, or revert" remedy.
  - The presence axis does not judge (i) a path the target also changed since the lane was cut
    (by design: that is a merge resolution, which the blob axes judge); (ii) two independent
    lanes that changed the same path when the target holds one lane's state; or (iii) a path an
    independent sibling lane changed and then reverted, when the target holds that reverted
    state. A whole lane that was dropped is still caught when at least one of its paths is
    exclusive to it.
  - Resume lag recovery does not recognise a pure lag when the interruption happens on the
    second or later lane of a multi-lane merge. It refuses safely, but its patch advice is
    wrong (#5643).
  - Out of scope: legacy and foreign strand-marker refusal codes; unwrapped remediation
    printing.

### Follow-up 2026-10-05 — the record is the only rollback anchor (#5686 / #5666)

Mission `rollback-anchor-authority-01M45VSA`, issues #5686 and #5666, with the deadlock part of
#5687. Operator decision (2026-10-05): adopt a move when this run provably made it, refuse
otherwise, and let the operator release a branch explicitly. A3 is narrowed: every restore
target and every compare-and-swap expectation now comes from the persisted record, never from a
live tip the record cannot explain.

- **One door for the gate (#5666).** `_rollback_target_after_failed_reconciliation` is deleted.
  A reconciliation FAIL or REFUSE moves no ref itself; its `typer.Exit(1)` lands in the A3 door,
  whose `rollback_to_snapshot` compare-and-swaps against the post tip this run recorded. A
  commit another actor landed on top of the landing is kept and reported `NOT restored ...
  moved by another actor`, never discarded. The AST pin
  (`tests/consolidation/test_single_rollback_authority.py`) now lists the helper among the
  retired names and forbids any `restore_branch_ref` call in the consolidation executor family
  outside `consolidation/rollback.py`, not only the resyncing ones.
- **Unsettled branches.** The record persists `unsettled_refs`. `begin_attempt` marks every
  run-movable branch unsettled when it opens an attempt. A rollback outcome of restored, already
  at snapshot or kept by operator settles a branch; a reconciliation PASS (after the squash
  projection proof) settles the target. A `NOT restored` outcome leaves it unsettled, and so
  does any exit without a rollback: an orderly exit does not settle a branch. This supersedes
  the A2 rule "per attempt, `restore_targets` keeps an operator's own change made between
  attempts": that rule now applies only to a settled branch. On an unsettled branch, a tip that
  is neither its restore target nor this run's effective post tip is *unexplained*.
  `begin_attempt` then returns it and changes nothing in the record. A restore target fixed by
  an earlier attempt stays in force across later attempts.
- **Advance intents.** Inside the door's span, `advance_branch_ref` and
  `advance_branch_ref_for_commit` report `(branch, old, new)` to a sink installed with
  `git/ref_advance.py::reporting_advance_intents`, after their precondition checks and before
  the compare-and-swap write. The executor's sink persists the pair in `advance_intents` as a
  per-branch chain `[base, new1, new2, ...]`; a failed save fails the advance closed.
  `ref_advance` stays plumbing and never imports consolidation state. A live tip in the chain
  counts as this run's post tip (it is *adopted*) only when the chain's base equals the tip the
  record expected for that branch: the recorded post tip, else the restore target. The report
  marks such a restore `adopted interrupted advance`. A phase recorder clears a moved branch's
  chain, whether it recorded the branch or rejected it; `begin_attempt` and a full restore clear
  all chains.
- **Recorder taint (FR-011).** A phase recorder captures, per branch, the entry tip and the tip
  the record expected at phase entry. It records a post tip only when the branch moved during
  the phase and its entry tip was the expected tip (`rollback.phase_records_branch`). A foreign
  commit that lands between two phases is therefore never recorded as this run's, even when the
  next phase commits on top of it. A nested recorder keeps its own entry expectations.
- **`UNEXPLAINED_BRANCH_MOVE`.** A re-run or `--resume` refuses with this code (exit 1) when a
  branch is unexplained. A read-only pre-check in the executor runs before the operator
  attestations and the coord-strand heal; `begin_attempt` in the claim refuses with the same
  text for a branch this process moved after the pre-check without explaining it. The message
  names each branch with its restore target and live SHA, says nothing was changed and the
  record is kept, and offers only non-destructive remedies, in order: inspect
  `git log <target>..<live>`; if the commits should not stay, move the branch by hand; to keep
  them, `consolidate --abort --release-branch`, with a warning that a release keeps every listed
  commit. A repeat refuses identically. This process's own pre-claim moves (the operator
  attestations, the coord-strand heal) are measured across those steps, on the one branch each
  step writes (the status-surface branch for the attestations, the marker's `coord_ref` for the
  heal): that branch counts as moved by the step only when its tip changed across it, and the
  claim accepts that only while the branch is still where the step left it. A commit another
  actor lands after the pre-check on any other branch, or on the step's branch after the step,
  is judged like any other move. Exemptions: while the live target equals the anchor of an earlier
  reconciliation PASS, neither check refuses the target or the coordination branch (FR-011
  already forbids a rollback then, and a late coordination commit is landed by
  `_land_late_coordination_commits` and compare-and-swap guarded by the teardown, so the #5570
  `--resume` finishes the teardown). The mission branch is not exempt: the teardown deletes a
  mission branch without a coordination topology against its live tip, so an unexplained move
  there still refuses. A heal that clears its `pending_coord_reconcile` marker settles the
  coordination branch it names, and the pre-check leaves that branch to the heal.
- **The PASS anchor is the verified tip.** The gate reads the target tip before `verify()`. A
  PASS over a target that moved during verification, or during the squash projection proof
  (re-checked right before the anchor is written), refuses (exit 1) into the door, which keeps
  the new commit (reported `NOT restored`). Otherwise the anchor is exactly that verified SHA,
  persisted only after the squash projection proof passed. A rollback that restores the target
  clears the anchor, even when another branch stays `NOT restored`. When a restore went to a
  record restore target other than the snapshot, the report header and the `--abort` line say
  "restored to the record's restore targets", not "pre-consolidation".
- **`--abort --release-branch <b> --release-reason "<why>"`.** Repeatable. It binds a release to
  the branch's live tip, read under the abort's lock, and saves it before the rollback runs. A
  branch that would be `NOT restored` and still sits at the bound SHA is left untouched and
  reported `kept ... (released by operator: <reason>; at <sha>; may contain this
  consolidation's unverified changes)`. Every other branch is restored as usual, and the record
  clears only when every other branch is restored. A release never keeps a branch the authority
  can restore, and it lapses when the branch moves. The success line names every kept branch
  and says "restored" only when a branch was restored. `RELEASE_BRANCH_INVALID` (exit 2, nothing
  changed) refuses `--release-branch` without `--abort` or without `--release-reason`, a branch
  that is not one of the record's run-movable branches (a lane branch, an unknown name), and a
  branch that does not resolve to a commit.
- **Restore over a lagging checkout (FR-012).** `restore_branch_ref` accepts a checkout whose
  index and tracked working tree already equal the restore target, which is what a kill between
  `update-ref` and the checkout resync leaves; it does not reset that checkout, so a live
  `index.lock` there cannot fail the restore. Untracked obstructions still refuse.
- **Atomic record.** `save_state` writes `state.json` through `kernel.atomic.atomic_write`. A
  record written before this follow-up loads with nothing unsettled, no intents and no
  releases; a malformed `unsettled_refs` loads as every branch unsettled, a malformed intent map
  as no proof.
- **Remaining second restore paths.** `coordination/coherence.py::repair_coord_strand`, plus the
  raw `git reset --hard HEAD` of resume recovery on four checkout roles (2026-10-04 follow-up).
- **Residuals (named, not closed).**
  - The same-phase foreign commit of the A2/A3 residuals is unchanged. *Closed by Amendment
    2026-12-08 (#8030).*
  - In-span moves that report no intent: a plain `safe_commit`
    (`git/commit_helpers.py::_run_commit_capture_sha`, for example the LANES done bookkeeping
    commit on the target) and the primary-tree `git commit` in
    `consolidation/mission_number/bake.py`. A kill right after one leaves an unprovable move,
    which refuses with `UNEXPLAINED_BRANCH_MOVE`. *Stale since #5931, which sent both through
    the intent path; noted and gated by Amendment 2026-12-08 (#8030).*
  - No tool-mediated undo of an unprovable landing: the operator keeps it with a release or
    moves the branch by hand (follow-up #5784).
  - Resume recovery (`_recover_behind_head_primary_on_resume`) may reset a provably
    behind-HEAD checkout to its HEAD before the `UNEXPLAINED_BRANCH_MOVE` refusal. That is a
    checkout resync, not a ref move.
  - Decided residual: the heal settle stays unguarded. A heal that clears its marker settles
    the coordination branch it names, which preserves the #2786 resume recovery. That settle
    can move this run's own coordination or mission-branch content from before the strand's
    `captured_sha` into that branch's restore target. That content reaches the target only
    through the reconciliation-gated squash, so no unverified content ships. A guard that
    settles only when `captured_sha` equals the restore target was evaluated and rejected: it
    makes the #2786 resume refuse and breaks that recovery.
  - When the only unexplained branch is the coordination branch a `pending_coord_reconcile`
    marker names, the pre-check skips it, so a requested `--attest-canceled-superseded` status
    commit can land before the claim refuses.
  - After a PASS, this run's own coordination-branch commits outside the span (teardown
    bookkeeping) are not recorded; a resume after the target moves off the anchor refuses with
    `UNEXPLAINED_BRANCH_MOVE`.
  - A release saved by an `--abort` that then fails on another branch stays in the record; a
    later plain `--abort` still honours it while the branch sits at the bound SHA.
  - A killed run's global merge lock is not reclaimed (unchanged).
  - Closed (#5788): a released mission branch whose kept commit dropped a work package's
    approved code no longer ships at exit 0. The presence axis measures each approved code
    lane's content over its first-parent spine from the target's pre-mutation tip (the base
    the #5668 approved-bound check measures a lane's own range from), less every commit the
    mission branch already carries that the lane's own base also reaches. The lane's own base
    is the lane head at its first governed claim (the closed world's first anchor). So a lane
    commit made after that claim and merged into the mission branch by an earlier attempt is
    still judged, and the next consolidation refuses with `APPROVED_CONTENT_MISSING`; a
    mission-branch commit made outside every lane before the lane was cut is never read as
    the lane's content (#5792 review). Without a readable first-claim stamp every carried
    commit is dropped, the pre-#5788 reading. The fully-canceled lanes' commits are subtracted
    as measured from that same base. Residual: a lane the released mission branch already
    carries never lands, even with its code intact, under either strategy, because the
    authorship axes still measure from the mission-branch tip and find it attributable to no
    approved WP (refused, fail closed: under squash by file attribution, under merge by the
    closed world). Content committed on the mission branch outside every lane is refused the
    same way. Measuring authorship from the target tip would attribute such commits to a lane;
    that is a design decision left open.
  - A foreign commit that lands on a step's own branch inside that step's window (the
    status-surface branch during the operator attestations, the `coord_ref` during the heal)
    and is still the tip at the claim is taken as this process's own move. In a mission with no
    coordination topology (`single_branch` / `lanes`) the status-surface branch *is* the target,
    so this window can fold a concurrent foreign commit on the target itself into the run's own
    move; it requires both an explicit `--attest-*` and a writer landing inside one `safe_commit`
    window. *Closed by Amendment 2026-12-08 (#8030): an attestation move counts only when its
    intents prove it, and the heal is never folded in.*
  - A `git pull` (or any other commit) on an unsettled target after a hard kill makes the next
    re-run or `--resume` refuse with `UNEXPLAINED_BRANCH_MOVE` until the operator releases or
    moves that commit.
  - `orchestrator-api`'s planning-closeout path reports these refusals as `PREFLIGHT_FAILED`
    without the `UNEXPLAINED_BRANCH_MOVE` code.
  - `consolidate --dry-run` does not forecast `UNEXPLAINED_BRANCH_MOVE`.
  - A phase that started at an unexpected tip records no post tip for that branch (taint), so a
    later gate FAIL reports the target `NOT restored` instead of restoring it. Safer by design:
    the record cannot prove the content under the phase is this run's.
  - `begin_attempt` writes no bookkeeping on a resume whose unexplained rows a verified landing
    exempts (it refuses nothing and records nothing new); harmless, since the resume only
    finishes the teardown.
  - Out of scope: #5372 (stale flags adopted from an auto-resumed record), the window-base half
    of #5667 (C-003, PR #5724), #5638 (coordination status files dirty after a rollback),
    #5048(a) (PASS-anchor re-arm), and the #5687 resume that re-bases its window after
    `git pull` and then pushes.

### Follow-up 2026-10-31 — a rollback that restored everything re-baselines the record (#6770)

Issue #6770, PR #6867, a recurrence of #5667 on 4.0.0rc8. A reconciliation FAIL whose door restored
every branch left the record on disk. The next plain `consolidate` auto-resumed it and reused
attempt 1's `pre_mutation_target_sha` as the window base, so commits landed on the target between
the attempts were offered as un-attributable and rolled back over, and a plain `--abort` refused
with "no post-mutation tip was recorded".

- **Rule.** When `RollbackReport.rebaselineable` holds, the door calls
  `rollback.rebaseline_after_full_restore`. **Dropped:** `pre_mutation_target_sha`,
  `pre_mutation_refs` (the snapshot), `restore_targets`, `post_mutation_refs`, `advance_intents`,
  the releases, `snapshot_lane_branches`, `resume_seeded_refs`, `unsettled_refs`, the PASS anchor
  and the per-attempt progress. The next run or `--resume` recaptures from live tips. **Kept:**
  the record and its marker, `wp_order`, the strategy and cleanup flags.
- **Coordination anchor rule.** `pre_mutation_coord_sha`, `pre_mutation_coord_ref` and
  `pre_interrupt_lane_tips` stay only on a coordination topology, where they are the
  reconciliation claim's authorship base (#5001, #4982, #5051) and the H5 resume guard needs a tip
  for every lane. When `pre_mutation_coord_ref` is unset or equals the target (LANES,
  SINGLE_BRANCH), the "anchor" is a second copy of the dead attempt's target tip and is dropped.
  Lanes are report-only: one that moved during the failed attempt is accepted by the per-lane CAS
  unless it diverged, which refuses closed. (Amended 2026-11-26, see below: a lane the rollback
  restored from its own recorded auto-rebase move is back at its pre-run tip.)
- **`rebaselineable` is stricter than `fully_restored`.** It also refuses `KEPT_BY_OPERATOR` (the
  record is the only place that holds the release and its reason) and `LANE_MISSING` (the record
  holds the last copy of the deleted lane's snapshot SHA). An unsettled run-movable branch with
  no recorded post tip that moved is `NOT_RESTORED`, so it never re-baselines.
- **Lock widening.** `--abort` took the global merge lock only for a record with a snapshot. A
  snapshot-less record is now the normal post-failure shape, and one that still names
  coordination state (anchor or `pending_coord_reconcile`) can tear the coordination worktree
  and marker down, so that shape takes the lock too. A bare legacy record still does not.
- **Residuals (named, not closed).** `LANE_MISSING` (a lane branch deleted mid-run) reaches the
  door and blocks the re-baseline, so the #5667 shape persists for that Mission until `--abort`.
  `orchestrator-api consolidate-mission` has no rollback door and never re-baselines. `--abort`
  tears down the coordination worktree only (never the branch) and takes no tip compare-and-swap,
  so a coordination commit made after the rollback survives it.

### Amendment 2026-11-06 — what the late teardown window proves, and on which tip (#7265)

Issues #7198 and #7199, design issue #7265, one pull request superseding PRs #7228 and #7226. The
late window (#5570, #6791, #6871) carried residual fixes one at a time. Operator decision
(2026-11-06): one statement for both run kinds, then the two fixes land together.

- **Tip.** The teardown reads the coordination tip ONCE (`T`, `git rev-parse` with the exit code
  kept: exit 1 is a no-op, any other failure refuses with the triple kept). The projection and the
  proof read `T`, never the live branch name. A commit that lands after `T` was read is not in the
  window: its branch content is neither projected nor judged under a late-projection refusal kind.
  The status union is the one exception by construction: it folds the coordination worktree's
  working-tree log, so events committed from inside that worktree after `T` can be unioned onto the
  target before the gate refuses. That is additive, and the next `--resume` proves them.
- **Base.** First run: `coord_tip_after_projection`, the anchor captured after the bookkeeping
  phase. Resume: `state.pre_mutation_coord_sha`. The 2026-10-31 re-baseline (#6770) keeps that
  anchor on a coordination topology and drops it where no coordination branch exists, so a resume
  after a full restore still has its base. A first run with no anchor builds no window (#7121,
  unchanged). *Amended 2026-12-13 (#8051), see below: the run that follows a full restore, and a
  resume of it, no longer count from `pre_mutation_coord_sha`.*
- **Proof.** Over the tree delta `B → T` of the Mission directory (plus the existing check for paths
  outside it), against the TARGET REF's committed blobs, never the working tree. Blob reads tell
  absence from failure; a read failure refuses. Renames are judged as delete + add. Each changed
  path gets exactly one disposition: **landed** (byte-equal); **landed by the union**
  (`status.events.jsonl`: every event id at `T` is in the target's committed log, after the
  canonical event union, which refuses one id with two payloads); **derived** (`status.json`, only
  while the target's committed snapshot is the reduction of its committed log); **carried by the
  target's copy** (a target-authored JSON document whose `B → T` delta is on the target, a removed
  key absent); **refused** (anything else, and a deletion the target still holds). No path in the
  judged directory is exempt by filename.
- **Every directory of the Mission (#7271).** A bare-slug coordination Mission keeps its coordination
  directory under the composed `<slug>-<mid8>` name (#5651), and the outside-directory check skips it as
  the Mission's own. The proof therefore judges every directory `mission_dir_aliases` returns, plus the
  primary directory's own name, mapping each path to the target's copy. Not advancing the tip would not
  protect such a commit: a short-circuited resume's gate falls back to the live checkpoint.
- **Approval.** Only a fully proven `T` becomes `coord_tip_after_projection`, on BOTH run kinds,
  and only by a guarded read (the live ref still equals `T`). The projection teardown gate and
  the compare-and-swap branch delete anchor on that value, so a commit after `T` is never
  approved: the gate refuses and keeps the triple. The resume advance (#7199) is sound only
  because the proof exempts nothing it approves (#7198, #7271); that is why
  the two land together.
- **Refusal and rollback.** An unproven path refuses with `COORD_LATE_PROJECTION_REFUSED` (exit 1),
  one refusal kind per remedy (three added: `STATUS_EVENTS_NOT_LANDED`,
  `STATUS_LOG_NOT_RECONCILABLE`, `NON_COORDINATION_RECORD_NOT_LANDED`), and keeps the branch,
  worktree and marker. It never rolls back: teardown runs after the gate PASS, the late projection
  commit is additive and carried over the PASS anchor, and the next `--resume` re-proves it
  idempotently. Teardown calls no restore path, so the single rollback authority stays the only one.
  No CLI flag, exit code or error code is added.
- **Sequencing (epic #7276, operator rulings 2026-11-06).** This is slice S10 of the lane and
  worktree hardening epic. The order inside the consolidation phase is: landing and the
  reconciliation gate PASS, then this late window (projection, proof, guarded advance), then the
  projection teardown gate and the compare-and-swap branch delete, both anchored on the approved
  tip. Worktree and branch cleanup is the final step of the consolidation phase (ruling 6, slice S5
  #7280). It runs after the late window, anchors on the tip this window approved, and does not wait
  for the pull request to merge. `doctor workspaces --prune` stays the proof-based backstop. This
  amendment adds no deletion of its own. Routing the existing teardown delete through the #7264
  proof list and `git/destructive_guard.py` (ruling 7, slice S4) is left to S5. The proof reads
  the resolved status surface only: the target ref's committed log, and the coordination worktree's
  log the union folds. It reads no lane-branch status copy (ruling 3, slice S6 #7281; #6466,
  #6884).
- **Residuals (named, not closed).** #7300 (a first run loses a commit made between the target advancing and the anchor capture), #7121 (a first run with no anchor), #5460 (primary artifacts are judged, never
  projected), #7201 (the retrospective commit's target, PR #7233, separate).

## Consequences

- **Positive.** A default-config command can no longer wedge an in-flight mission or push
  unreviewed code toward the mainline; `mission close` can no longer fabricate a completion
  record; one authority means a future fix in one command cannot silently diverge from the
  others. Closes the class, not the symptoms.
- **Cost / risk.** Merge now imports a status reader (via the `specify_cli.status` facade —
  battery-only `test_status_module_boundary` gate); preconditions must raise `typer.Exit(1)`
  in-executor to stay inside the fixed CLI error-translation chains (`merge.py:545-554`); a
  new pre-merge coord reset interacts with the resume-coherence and split-brain revert tests
  (`test_issue_2711_*`, `test_issue_2786_*`); new helpers/shifted lines may require an
  arch-battery re-pin (os-detect exemption, dead-symbol allowlist) in the same PR.
- **ATDD.** Each defect gets an issue-pinned `@pytest.mark.regression` test that is red
  through the pre-existing CLI entry point before the fix and green after.

### Follow-up 2026-10-31 — the branch-integration target is judged too (#6464)

Issue #6464, mission `kitty-specs/protected-target-override-refusal-01M68JPV/`. The 2026-09-30
follow-up left one residual above: the protected-target preflight reads the RECORDED target. The
branch-integration step, however, commits to the EFFECTIVE target (`--target` > persisted record >
`meta.json` > repo default) — and it does so with a raw `git commit` in an ephemeral worktree
(`lanes/consolidation.py::_merge_branch_into` → `conclude_in_progress_op`), so the workflow mutation
policy that gates every status commit never saw it. `spec-kitty consolidate --target main` on a
mission recorded for `develop` therefore landed the squash on `main` and only unwound because the
next bookkeeping phase tripped `SafeCommitHeadMismatch` against the recorded target.

- **One refusal for the retarget.** `consolidation/preflight.py::refuse_protected_target_override`
  returns the policy's `Refused` when the effective target is NOT the recorded target and
  `ProtectionPolicy.is_protected` says that branch is protected. It reuses the policy's own decision
  (`resolve_for_mission`, so the operator hatch and a mission-scoped `commit_to_target` apply exactly
  as everywhere else) and the existing `PROTECTED_BRANCH_REFUSED` code; there is no new code, no
  second protected-branch list and no GitHub branch-protection call.
- **Scope is the override, deliberately.** `#5385` keeps the recorded-target decision, including the
  landings it allows by design (a coordination-topology mission on `main`, an all-done mission, a
  `single_branch` mission created with `--commit-to-target`). A run that restates the recorded target
  with `--target` is not a retarget and is not refused. The guard runs AFTER the recorded-target probe
  so that refusal's pinned text is unchanged.
- **All three entries.** Pre-lock in the CLI door
  (`entry_preflight._refuse_protected_target_override_or_continue`, before the merge lock, so nothing
  is written and the refusal points at `consolidate --abort` when an earlier attempt may have moved a
  branch), in the `--dry-run --json` payload (`forecast`, same code and remedy) and in
  `orchestrator-api consolidate-mission`'s failure envelope.
- **Pin.** `tests/terminus/test_protected_target_preflight.py` (real CLI, real git, plus the
  in-bounds and operator-hatch controls on the same fixture) and
  `tests/orchestrator_api/test_consolidate_mission_protected_target.py`.
- **Residual (named, not closed).** An override onto an UNPROTECTED branch other than the recorded
  target is not refused: the squash lands there and the run then fails its `done` bookkeeping on the
  checkout HEAD mismatch, rolling back through the one door. That is a coherence defect, not a
  protection bypass, and it is out of this follow-up's scope.

### Amendment 2026-11-17 — a retarget is a recorded run mutation inside the one door (#7692)

Issue #7692, mission `kitty-specs/consolidate-retarget-01M7M5JA/`. #5783 (#7688) refuses a plain
`--target` whose recorded target cannot be written, with `TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE`.
That left no way to move a Mission to a new target in one run. `spec-kitty consolidate --target <b>
--retarget` (with an optional `--retarget-reason`) makes `<b>` the recorded target, and every write
of the run follows it. Naming the recorded target again is not a retarget.

- **The record.** `meta.json` gets `target_branch = <b>` and one `retarget_history` entry
  (`from`, `to`, `actor`, `at`, `reason`), bounded by the shared `meta.json` history cap. It is
  committed on every branch whose tree carries the Mission's `meta.json`
  (`preflight_retarget.retarget_record_holders`, the one owner of that rule): the Mission branch, which for
  a default-topology Mission is its topic branch and is where the landing reads the record from,
  and `<b>` when it carries the file, from the repository root checkout. `lanes.json` is not
  rewritten. The commit is the run's first mutation: `phase_advance._phase_retarget_record` runs
  inside the rollback door and records its post tips like every other phase. The AST pin's
  `_SPAN_PHASES` (`tests/consolidation/test_single_rollback_authority.py`) gained it. No gate
  allowlist was added. On a default-topology Mission the record commit is made on the topic
  branch, and the default squash landing folds it in. `<b>` then shows no separate retarget
  commit; `retarget_history` holds exactly one entry
  (`tests/integration/test_default_mission_consolidate_retarget.py`).
- **The run record.** `ConsolidationState.retarget` is `{from, to, actor, at, reason, committed}`.
  It is created with the record, before the claim, with `committed=False`, and set to `True` right
  after the `meta.json` commits. A full-restore re-baseline (#6770) keeps it and sets
  `committed=False`, so a bare `--resume` or a re-run applies it again. A loaded record with no
  snapshot adopts a new retarget: its `target_branch` moves to `<b>` and the anchors that name the
  old target are dropped (the target tip, a coordination anchor that is the old target, and the
  reconciliation PASS anchor). A record with a snapshot never adopts one. `--abort` clears the
  record and the retarget with it. While the record holds a retarget, a run whose target is not
  the persisted `to` refuses with `RETARGET_RESUME_MISMATCH`, with or without `--retarget`
  (`preflight_retarget.retarget_mode`, read by the entry preflight and `--dry-run`). `--target <old
  target>` is included: before the mission review it passed the entry preflight, and the locked
  run then applied the persisted retarget anyway.
- **Undo.** The retarget commits are undone ONLY by the one rollback authority
  (`rollback.rollback_to_snapshot`), which restores `<b>` and the Mission branch to their snapshot
  tips. There is no second undo path. On a Mission without a coordination branch, the `--attest-*`
  status events a retarget run records on `<b>` before the claim are part of the run (mission
  review RISK-2): the executor marks that move as an undoable own move (`rollback.OwnMove.undo`),
  the snapshot takes `<b>`'s tip from before the attestations (`capture_pre_mutation_snapshot`'s
  `seed`), and `begin_attempt` carries the attested tip as this run's post tip. The move is also
  persisted in the record's `retarget` (`attestation_undo`) as soon as the record is loaded or
  created, and the seeded snapshot records the attested tip as the post tip in the same save, so
  after a SIGKILL before the snapshot or before `begin_attempt`, a `--resume` or re-run that then
  fails restores `<b>`, and so does `--abort` once the killed run had taken its snapshot (review
  R2-a). A re-run that attests again continues the persisted move (its `before` is the persisted
  `after`), so `persist_attestation_undo` chains it to the first attestation's origin and both are
  undone (re-review MEDIUM-1). A rollback or `--abort` leaves `<b>` at its pre-run tip,
  and a re-run with the same `--attest-*` flags records the attestation once (a bare `--resume`
  records none and fails the same claim check). A plain run's attestations still re-anchor and
  survive, as before. Residuals: a claim-time refusal, which comes before the snapshot, still
  keeps them (F4); a kill between the attestation commit and the record save (the review-artifact
  gate in between is read-only) keeps them; `--abort` after a kill before the snapshot finds no
  snapshot (`_NO_SNAPSHOT_REASON`), restores nothing and clears the record, so it keeps them too.
- **Status surface.** The claim's status surface follows the effective target: on a retarget run
  the old recorded target maps to `<b>` (`run_state`, `status_surface`). The #5385 status-write
  probe is re-pointed at `<b>`, never skipped. `--attest-*` flags follow the retarget too: on a
  Mission without a coordination branch, their status events land on `<b>`.
- **Refusals, all before any branch moves.** `RETARGET_RECORD_UNWRITABLE`: neither the Mission
  branch nor `<b>` carries `meta.json`; or `<b>` carries it but the root checkout cannot take the
  commit (not on `<b>`, or `meta.json` untracked or dirty there); or `<b>` carries it and
  `meta.json` carries the skip-worktree or assume-unchanged bit in the root checkout, even with no
  edit (`preflight._index_bit`); or `<b>` does not carry it and the root checkout, on `<b>`, holds
  untracked `kitty-specs/<slug>/` copies the landing would overwrite
  (`preflight._untracked_mission_copies_refusal`).
  `RETARGET_WRITE_BRANCH_IS_RECORDED_TARGET`: a commit-to-target `single_branch` Mission, whose
  write branch is the recorded target; the run would land that branch and then delete it.
  `PROTECTED_BRANCH_REFUSED`: `<b>` is protected (#6464), or the re-pointed #5385 probe refuses.
  `RETARGET_RESUME_MISMATCH` (above). A retarget away from a protected recorded target onto an
  unprotected branch is admitted: the old target receives nothing. A plain `--target` keeps
  `TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE`; its next step now names `--retarget`.
- **Scope.** Explicit `lanes` and `lanes_with_coord` Missions, and default-topology Missions
  settled to `lanes_with_coord` or `single_branch`. `orchestrator-api consolidate-mission` cannot
  retarget, because it has no rollback door (#7361). It keeps refusing a differing target with
  `PREFLIGHT_FAILED` and `TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE`. While the run record holds
  a retarget, it refuses any target with `PREFLIGHT_FAILED` and `RETARGET_RESUME_MISMATCH`
  (`preflight_retarget.persisted_retarget_refusal`), so it never finishes or overrides a retarget. `CONTRACT_VERSION` is
  unchanged.
- **The kill window is not a residual.** The plan named a kill between the record commits and the
  `committed` persist as a residual that would refuse with `UNEXPLAINED_BRANCH_MOVE`. The
  end-to-end test does not confirm it. A hard kill at `phase_advance._persist_retarget_committed`,
  then `consolidate --resume`, exits 0 and lands with exactly one record. The record commits ran
  inside the door's advance intents, so the resume adopts both moves, and the deduplicating record
  write leaves both copies unchanged (`tests/terminus/test_consolidate_retarget_resume.py`). No
  `--release-branch` is needed.

#### Follow-up 2026-11-17 — a skip-worktree entry the run writes is refused up front

Found while building the retarget refusals, on every `consolidate`, not only a retarget: with the
skip-worktree bit set (no edit) on the root checkout's `kitty-specs/<slug>/meta.json`, a plain run
landed, and the forward resync succeeded. The run's own post-merge bookkeeping then wrote
`meta.json` on disk, the bit left that write out of the commit ("No post-merge bookkeeping changes
to commit"), the baseline validation failed (`baseline_merge_commit` missing), and the rollback's
resync back to the snapshot failed on the now-edited file (git refuses to reset the entry). The branch tips were
restored, but the root checkout's index kept the landing and the merge record stayed. The resync
contract and the rollback authority are unchanged. Instead the run refuses before the lock and
before any snapshot, with `CHECKOUT_SKIP_WORKTREE_ENTRIES` (`preflight_skip_worktree.skip_worktree_landing_refusal`,
read by the entry preflight, `--dry-run` and `orchestrator-api consolidate-mission`), when a
checkout holding the target or the Mission branch has an entry tagged `S` or `s` whose path is
present (`lexists`; never a sparse-checkout exclusion) under the Mission directory or on a path
the Mission and lane branches change. Refusing Mission-directory entries is the real fix. Entries
on changed code paths are refused conservatively: an edited skip-worktree file is invisible to
`git status` and the dirty-checkout gate, so the resync would overwrite or trip on it; an unedited
one would land and is refused anyway. An assume-unchanged bit alone landed fine and is not
refused; the retarget's stricter rule for its record commit (`RETARGET_RECORD_UNWRITABLE`, either
bit) stays. `orchestrator-api consolidate-mission` never writes `meta.json`, so with the bit there
it landed cleanly, but with the bit on `status.events.jsonl` it landed and then crashed in its
`done` status commit with no rollback door; it now refuses with `PREFLIGHT_FAILED` and the same
`data.preflight_error_code`, and `CONTRACT_VERSION` moves to 1.29.0. The index listing expands a
sparse index in memory: `ls-files --sparse` needs git 2.35, above the supported floor
(`tests/terminus/test_consolidate_skip_worktree_checkout.py`,
`tests/consolidation/test_skip_worktree_landing_refusal.py`).

### Amendment 2026-11-26 — the rollback restores the run's own auto-rebase lane moves (#7767)

Issue #7767, Mission `approved-lane-resolution-route-01M7WW0Z` (#5604). Lane consolidation
auto-rebases a stale lane (`lanes.auto_rebase.attempt_auto_rebase`, a `git merge --no-ff` of the
Mission branch into the lane). When the run then failed and rolled back, A2's "lane branches are
report-only" left that merge on the lane. Red first at the base (WP03): after a rollback, the
lane still carried the run's own merge; the next run exited 0, but its cleanup line named the
first run's own merge, which had stayed on the lane. Nothing refused it: the per-lane CAS accepts
a descendant tip.

- **A narrow reversal of A2.** Lanes are no longer purely report-only. A lane is restored only
  from this run's own recorded and verified auto-rebase move,
  `ConsolidationState.lane_rebase_moves[branch] = [before, after]`. `phase_advance` now records
  that entry after every lane consolidation attempt, successful or not, and only when the lane
  moved by exactly the auto-rebase merge (`lane_cleanup.own_auto_rebase_move`). The entry is used
  only when `before` is the lane's restore target (`rollback._own_lane_move`), and only when the
  move is verified (`rollback._unverified_move_reason`): `after` is a two-parent merge whose first
  parent is `before`, and the durable auto-rebase record (`refs/spec-kitty/auto-rebase/<lane>/<sha>`,
  ADR `2026-10-04-5` Amendment 2026-11-26) names it. The restore is a compare-and-swap
  `after -> before` through `restore_branch_ref` (with `resync_checkouts=True`, which refuses a
  dirty checkout before the CAS and resyncs every checkout of the lane, #5638) inside
  `rollback.py`, so the single rollback authority holds and the AST pin
  (`tests/consolidation/test_single_rollback_authority.py`) is unchanged. After the restore, the
  lane work-tip ref (`refs/spec-kitty/lane-tip/<branch>`, `lanes/lane_tip.py::tip_ref`) is reset to
  `before` and the auto-rebase record is deleted; a failed follow-up keeps `RESTORED` and names the
  residue in the outcome's reason. Every other lane move stays report-only (`UNCHANGED_BY_RUN`),
  and `post_mutation_refs` never records a lane or makes one restorable.
- **Outcomes.** An unverified move is reported `UNCHANGED_BY_RUN` with its reason and nothing is
  moved. A probe error (the parents or the record cannot be read) is `NOT_RESTORED`
  (`RESTORE_REFUSED`), keeping the record. A dirty checkout or a lost CAS is `NOT_RESTORED` as for
  any branch.
- **The new outcome `LANE_MOVED_SINCE_AUTO_REBASE`.** A lane no longer at `after` (commits on top
  of the run's merge) is never reset. The report line reads `kept <lane> (moved since this run's
  auto-rebase merge <after>, now at <live>; not restored)`, and the next step reads "<lane>: it
  holds this run's auto-rebase merge <after> under later commits (git log --oneline
  <before>..<live>); nothing was reset. The next consolidate judges those commits as it does
  today." It counts as OK for `fully_restored`, so `--abort` can finish and reports it (a lane has
  no release), but it is not re-baselineable (`RollbackReport.rebaselineable`, beside
  `KEPT_BY_OPERATOR` and `LANE_MISSING`): its `lane_rebase_moves` entry is the only record that the
  lane still carries this run's merge, and the re-baseline keeps the entries of every lane it did
  not restore (`rollback._kept_lane_moves`: `LANE_MOVED_SINCE_AUTO_REBASE`, `NOT_RESTORED`,
  `LANE_MISSING`).
- **Resume.** `begin_attempt` keeps a lane's restore target when the lane is still at the `after`
  of its own recorded move from that target, so a `--resume` of an interrupted run can still undo
  the move; any other between-attempt move re-anchors the lane at its live tip.
- **The residual "A stale lane auto-rebased during lane consolidation keeps its merge commit after
  a rollback" (Follow-up 2026-09-30) is closed** for the run's own recorded move. On the
  coordination-anchor rule of Follow-up 2026-10-31: a lane the rollback restored is back at its
  pre-run tip, so the per-lane CAS no longer meets the left-over merge.

**Residuals.**

- A rollback killed between a lane restore and saving the record leaves a stale
  `lane_rebase_moves` entry. A second `--abort` clears it, and lane cleanup keeps the lane (fails
  closed).
- A lane moved by anything other than the run's own recorded auto-rebase merge stays report-only.
- `lane_rebase_moves` holds ONE `[before, after]` move per lane. A second auto-rebase of the same
  lane in one attempt is never restored: the lane is reported (`LANE_MOVED_SINCE_AUTO_REBASE` when
  the entry still holds the first move, report-only when it holds the second) and left where it is
  (fail closed). Today's lane loop rebases a lane once per attempt; a multi-pass change must record
  a chain first. Pinned by
  `test_a_second_auto_rebase_of_one_lane_in_one_attempt_is_reported_not_restored`.
- `orchestrator-api consolidate-mission` has no rollback door and restores no lane.

**Confirmation.** `tests/consolidation/test_rollback_own_lane_moves.py` (restore, checkout resync,
work-tip reset, record delete, `LANE_MOVED_SINCE_AUTO_REBASE`, unverified and probe-error moves,
resume), `tests/consolidation/test_rollback_authority.py` (the truth table; a non-recorded lane
move is still report-only, and `post_mutation_refs` never makes a lane restorable) and
`tests/terminus/test_approved_lane_resolution_route_three_lane.py`
(`test_next_run_after_rollback_is_not_refused_by_own_auto_rebase_merge`,
`test_foreign_commit_after_rollback_is_judged_not_reset`).

### Amendment 2026-12-08 — a rollback restores only what this run proved it wrote (#8030)

Issue #8030, Mission `rollback-never-overwrites-foreign-commit-01M9AFY1`, sibling of #8028 and
#8029. Before this amendment the phase recorder proved only *when* a branch moved (entry tip
equals the expected tip, tip changed by the phase exit), not *who* moved it. A foreign commit
that landed inside a phase, after this run's last advance of a branch or on a branch the phase
never moves (the target during `_phase_merge_lanes`), was recorded as this run's post tip, and
the next rollback restored over it. The overwritten commit stayed in the branch's reflog, so
the pre-fix loss was recoverable by hand (context: #8029, issuecomment-7512754916); the tool
still discarded a commit it did not write.

- **Decision: one proof predicate for the rollback record.** `rollback.intent_chain_proves(chain,
  base, live)` is true only when the persisted advance-intent chain starts at `base` and names
  `live` as one of this run's writes. It is the one proof the rollback record uses; the
  pre-landing window's own chain check (`pre_landing_window._advances_chain`, #7954) is separate
  and unchanged. The phase recorder (`record_post_mutation_tips` through `_phase_exit_tips` and
  `_phase_proves`) records a moved run-movable branch only when the FR-011 entry taint passes
  (`phase_records_branch`) AND the chain proves the live tip from the record's expected tip at
  phase exit. The kill-window adoption (`_effective_post`) and the attestation step use the same
  predicate. `record_post_mutation_tips` now returns the moved branches it did not record and
  refuses `entry_tips` without `expected_tips`; the call without `entry_tips` (record every live
  tip, no proof) is for test setup only and pinned unreachable from production.
  `note_advance_intent` normalises a `refs/heads/<b>` spelling to `<b>`.
- **Decision: one chain-building rule.** The persisted intents (`note_advance_intent`) and the
  attestation step's in-memory chains (`executor._chains_from_reports`) grow by the same pure
  helper, `rollback.extend_intent_chain(chain, old, new)` (keyed by `rollback.intent_branch_name`).
  When `old` is an entry `chain[i]` (the last such entry) the chain becomes `chain[:i+1] + [new]`;
  any other `old` starts `[old, new]`. Before, only an advance from the chain's last entry
  extended it, so an intent whose compare-and-swap never landed (a best-effort write whose error
  is swallowed, such as `phase_bookkeeping._commit_coord_seed_events`) left a phantom tail and the
  next honest advance restarted the chain at a tip the record did not expect: its move was
  unproven and reported `NOT restored`. Dropping the tail keeps `chain[0]` the base and every
  entry a SHA this run intended to write.
- **Consequence.** A move the chain does not prove is not recorded, so every rollback door
  (`--abort`, a reconciliation-gate FAIL or REFUSE, a squash-projection refusal, an exception or
  interrupt) reports that branch `NOT restored` and keeps the record. The in-process doors stop
  there; `--abort` and the next run's `UNEXPLAINED_BRANCH_MOVE` refusal offer
  `consolidate --abort --release-branch <b> --release-reason "<why>"`. A foreign commit is never
  restored over. The FR-011 entry taint is kept as an independent defence.
- **In-span movers.** #5931 had already sent every in-span move of a run-movable branch
  through the intent path (`safe_commit` inside a span builds on `_in_span_parent` and advances
  with `advance_branch_ref_for_commit`; the mission-number bake commits through
  `advance_branch_ref` or `safe_commit`), so the proof costs no legitimate restore. The Follow-up
  2026-10-05 residual "In-span moves that report no intent" was stale. A gate now keeps it so:
  `tests/consolidation/test_in_span_intent_gate_8030.py` installs a git `reference-transaction`
  hook and fails on any in-span ref update of a run-movable branch that reported no intent
  before the update (each report carries the hook log's position, so a report made after the
  ref moved does not count),
  across LANES and coordination topologies under squash and merge, a second attempt after a gate
  FAIL rollback, the retarget record commit and the attestation window on a re-run. Each case
  asserts an observed-move floor, and negative controls (a raw commit in an undecorated step, a
  bookkeeping commit forced down the porcelain route, a commit inside the nested recorder, a move
  reported only after git committed it) show the gate goes red.
- **Pre-claim step windows.** The operator attestations run under a step-scoped in-memory
  collector (`reporting_advance_intents`); their move on the status-surface branch counts as this
  process's own only when the collected chain proves it (`executor._chains_from_reports`,
  `_own_moves_after_step`). A commit another writer lands inside that step is not proven, so
  `begin_attempt` judges the branch as unsettled and, on a re-run or `--resume` that has a
  record, the claim refuses with `UNEXPLAINED_BRANCH_MOVE`. On a first run the pre-mutation
  snapshot is taken after the step, so such a commit becomes the baseline and is kept (never
  restored over). The attestations now commit inside a span, so they take `safe_commit`'s
  in-span expected-parent path (`commit_helpers._in_span_parent`), which is stricter than the
  porcelain path: a pre-commit hook that rewrites a requested path refuses instead of being
  committed, and the status-surface branch must be checked out in the `worktree_root` the
  commit runs in. The coord-strand heal is no longer folded into the own moves at all
  (squad S9): a heal that clears its `pending_coord_reconcile` marker settles its branch, which
  re-anchors at the live tip and keeps any other commit (A2); a partial heal leaves the branch
  unsettled, so the claim refuses any move on it (`UNEXPLAINED_BRANCH_MOVE`).
  `coordination/coherence.py` is unchanged.
- **Heal-specific refusal text.** When the unexplained branch is the coordination branch a
  still-set `pending_coord_reconcile` marker names, the `UNEXPLAINED_BRANCH_MOVE` refusal
  (`phase_claim._exit_unexplained_branch_move`) explains that the commits are most likely this
  consolidation's own partial strand revert, not another actor's, and names
  `spec-kitty doctor coordination --mission <slug> --fix` (which finishes the heal and clears the
  marker) as the first remedy. The doctor does not settle the branch, so the heal's revert
  commits are then kept with the `--abort --release-branch` remedy that follows. The verdict is
  unchanged.
- **Closed.** The A2/A3 residual "Same-phase foreign commit" and the Follow-up 2026-10-05
  residuals "The same-phase foreign commit of the A2/A3 residuals is unchanged", "In-span moves
  that report no intent" (stale since #5931) and "A foreign commit that lands on a step's own
  branch inside that step's window".

**Residuals (named, not closed).**

- A nested recorder that moves a branch the enclosing phase already advanced clears that
  branch's chain, so the enclosing phase's later advance is unproven and reported `NOT restored`
  (fail closed; pinned by `test_nested_recorder_moving_a_branch_the_outer_phase_advanced_fails_closed`).
  The only nested recorder (`coord_strand._restore_and_guard_coord_coherence`) moves no ref.
- A chain proves a SHA the run intended, not a SHA the run's own compare-and-swap wrote. An
  operator who fast-forwards a branch to exactly a SHA in the chain (or rewinds it to an earlier
  chain entry) is therefore adopted as this run's move. The run never adopts a commit it did not
  name.
- A persisted `attestation_undo` record written before #8030 is still trusted as written.
- The attestation step's intents are held in memory only. A kill between the attestations and
  the claim leaves an unproven move, and the `--resume` refuses with `UNEXPLAINED_BRANCH_MOVE`
  (fail closed).
- A partial heal now needs the heal finished (`doctor coordination --fix`) or an operator
  release (`--abort --release-branch`) where the earlier rule folded the heal's move into the
  run's own.
- The in-span intent gate does not cover a `single_branch` landing or a planning-only Mission.
  An intent-less mover there would be reported `NOT restored`, not restored over.
- The moved branches the recorder leaves unproven are logged at DEBUG level only.
- The same-Mission `--abort` racing a live run (F7) is unchanged.

**Confirmation.** `tests/consolidation/test_rollback_intent_proof_8030.py` (the predicate, the
recorder, the unchecked path pinned to test setup),
`tests/consolidation/test_rollback_foreign_commit_8030.py` (a foreign commit landed after the
run's last advance is kept by the gate FAIL, gate REFUSE, squash-projection refusal, exception,
interrupt and `--abort`-after-kill doors, each with a positive control that still restores the
run's own move), `tests/consolidation/test_step_window_intent_proof_8030.py` and
`tests/consolidation/test_step_window_foreign_commit_8030.py` (attestation and heal windows), and
`tests/consolidation/test_in_span_intent_gate_8030.py` (the in-span gate).

### Amendment 2026-12-13 — the re-run after a full restore starts its coordination windows itself (#8051)

Issue #8051, PR #8210. The 2026-11-06 **Base** rule above gave a resume after a full restore the
kept anchor `pre_mutation_coord_sha`, which is the FAILED attempt's coordination tip. The rework an
operator commits on the coordination branch between the two attempts then sat inside the late
window, and the re-run refused `COORD_LATE_PROJECTION_REFUSED` over the Mission's own planning
file after its landing had verified.

- **New record field `coord_window_sha`.** The coordination tip the attempt that follows a
  full-restore re-baseline started at. The claim phase writes it while that attempt has no
  pre-mutation snapshot yet (read again on each such claim, so a claim-time refusal does not freeze
  it); `rollback.rebaseline_after_full_restore` clears it. `None` on every other record.
- **Base, amended.** The run that starts that attempt takes first-run bases: its landing tip for
  the late teardown window, its own checkpoint for the topic PRIMARY comparison and for the gate's
  pre-landing containment, which it records as a first run does. A `--resume` of that attempt is an
  ordinary resume that counts from `coord_window_sha`. A resume of a record that was never
  re-baselined is unchanged, and `pre_mutation_coord_sha` stays the claim's base.
- **Windows only.** The run is still a resume elsewhere (the already-merged-lane and no-op-landing
  tolerances of the advance phase), so it is not equivalent to `--abort` followed by a fresh run.
- **The trade.** A change committed on the coordination branch between the two attempts is judged
  as before the re-run's checkpoint: the landing integration carries it like any commit made before
  a first run, and the late window no longer judges it. A fresh run after `--abort` has the same
  exposure. A commit after the re-run's landing tip is still projected and proven, or refused.

**Confirmation.** `tests/integration/test_rerun_after_gate_fail_rollback_8051.py` (real CLI),
`tests/coordination/test_projection_teardown.py` (`test_rebaselined_rerun_*`: the real projection
still refuses or lands a commit made after the landing tip),
`tests/consolidation/test_late_window_base_resume.py` and `test_pre_landing_window.py` (base
selection, the field's write and clear).

## Alternatives Considered

- **Two independent point-fixes for #4764 and #4765 only.** Rejected (D1): leaves #4474/#2745
  and the broader non-transactional-completion tail open, and invites a future 6th "done"
  definition.
- **Rollback-only fix for #4764 (treat warn as intentionally permitting unapproved merges).**
  Rejected (D2): keeps the fail-open; unreviewed code still consolidates onto the mission
  branch. The operator ruled the terminal-lane invariant is hard regardless of mode.
- **Single `is_mission_completed` predicate for all three commands.** Rejected (D4):
  false-blocks normal merges and passes vacuously on `--resume`.

## References

- Issues: #4764, #4765, #4474, #2745; epic #3897 (parent), #1795 (#2745's lane-mechanics epic).
- Amendment 2026-09-29: #5338, #5318, #5332, #5296 (epic #5001); mission `kitty-specs/consolidation-claim-rollback-integrity-01M3PD1T/`; residuals #5385, #5371, #5372.
- Follow-up 2026-09-30: #5385; mission `kitty-specs/single-rollback-authority-01M3RCP4/`; out-of-scope follow-ups #3536, #5371, #5372.
- Follow-up 2026-10-04: #5613 (hardening of #5569, #5570, #5571, #5572).
- Follow-up 2026-10-31: #6770 (PR #6867), a recurrence of #5667.
- Follow-up 2026-10-05: #5686, #5666, the deadlock part of #5687; mission `kitty-specs/rollback-anchor-authority-01M45VSA/`; out-of-scope follow-ups #5372, #5667, #5638, #5048, #5784.
- Follow-up 2026-10-31: #6464; mission `kitty-specs/protected-target-override-refusal-01M68JPV/`; residual: an override onto an unprotected non-recorded branch. Context-only: #3132 (PR-required delivery policy, not implemented here), #5100 (mission-scoped `commit_to_target`), #3080 (`merge` → `consolidate`).
- Amendment 2026-11-06: #7265 (design, slice S10 of epic #7276), #7198, #7199; sequencing with #7280 (S5), #7264 (S4), #7281 (S6); supersedes PRs #7228 and #7226 (author Ivan-Melck); closes #7271; residuals #7300, #7121, #5460; separate: #7201 / PR #7233.
- Amendment 2026-11-17: #7692; mission `kitty-specs/consolidate-retarget-01M7M5JA/`; builds on #5783 (#7688) and #6464; orchestrator-api rollback door: #7361; kill window between the record commits and the `committed` persist: resumes once, `tests/terminus/test_consolidate_retarget_resume.py`.
- Amendment 2026-12-08: #8030; siblings #8028, #8029 (context: issuecomment-7512754916, reflog recovery of the pre-fix overwrite); builds on #5931 and #5686; mission `kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/`.
- Amendment 2026-12-13: #8051 (PR #8210); builds on #6770, #7265 and #7300.
- Mission: `kitty-specs/terminus-safety-invariant-01M2XFT7/spec.md`; Decision Moments
  `01M2XFVSK8JCCXMXCJNTBB0X5V` (scope), `01M2XFW9B71WKJ4XPCDCH8VYCQ` (warn semantics).
- Related (separate): #3967 (shared integration view, epic #3894), #4161 (`next` FSM),
  #4474-adjacent cleanup cluster #4753/#4754/#4762.
- Charter: DIRECTIVE_040 (structural intervention on recurring bugs), DIRECTIVE_044 /
  canonical-source-unification (single authority), DIRECTIVE_003 (decision documentation),
  DIRECTIVE_043 (close defect classes by construction).
