---
title: "Phase II, stream B: duplicate responsibilities"
description: "What was implemented, what was referred for decision and what was disproved for the five duplicate-responsibility candidates of Operation Unfinished Business Phase II."
doc_status: draft
updated: 2026-12-13
---

# Phase II, stream B: duplicate responsibilities

Operation Unfinished Business Phase II, Custodian Laboratory, 13 December 2026.
Core pin: `origin/main` at `80cb46df`. Events: `main` at `86df4249` (11.5.1);
Core resolves Events 11.5.0. Nothing here is merged or approved.

**Labels.** [HE] historical evidence, [O] source observation, [RV] runtime
verification (I ran it unless marked "delegate"), [I] interpretation,
[H] hypothesis, [R] recommendation.

**Who did what.** I implemented and tested every change myself. Three
read-only research workers (same model family, fresh context, my brief)
covered template precedence, status types and repository roots. Their claims
are marked "delegate" where I did not re-run them. That is not independent
review. No PR here has been reviewed by anyone else yet.

## Outcome in one table

| # | Candidate | Result | Where |
|---|---|---|---|
| 1 | Core/Events transition rules | Semantic decision referred; Option A then prepared as an Events draft on the dispatcher's relayed guidance. **Events push blocked**, so no Events PR exists. No Core change needed. | #8177; Events branch `claude/ub2-unforced-review-rejection` (local only) |
| 2 | Mission template precedence | Resolver pair converged (order agreed). The two discovery walks left alone: documented contract and code conflict. | Draft PR #8190; decision in #8178 |
| 3 | Duplicated status types | Six identical types consolidated. `StatusEvent`, `Lane`, subtask types need decisions. | Draft PR #8182; #8177 |
| 4 | Runtime root | Reconciled with #8167: no duplicate change. One sibling duplicate found and deferred because it would overlap #8167. | this record |
| 5 | Repository roots | The git answer is named in the kernel; three contexts described; consumer census done. Six decisions listed. | Draft PR #8193; #5411 |

## 1. Core/Events transition rules

### What the fork is

Three concerns are mixed under one flag.

- **Domain legality** is Core's: `status/wp_state.py` holds the edges and the
  evidence each needs. [O]
- **Actor authorisation** is Core's: review roles, independence, arbiter,
  force notes. [O]
- **Event admissibility** is Events': `validate_transition()`. [O]

`force` carries all three: in Core it bypasses guards and is counted by the
hollow-review warning; on the wire it marked "deliberate rewind"; in the fold
it skips the `from_lane` continuity check. [O]

### Recovered history

- [HE] Events #32 (May 2026) offered three doctrines and chose force-required;
  #33 added the family guard.
- [HE] Core #3307 (closed 2026-08-22) made `move-task` conform by promoting the
  row to `force=True`. Core's state machine was left accepting the moves
  unforced on evidence ("FSM internals untouched").
- [HE] Core #2267 then discounted documented rejections from the hollow-review
  force count: a compensation for the first compensation.
- [HE] Events ruling D4 (2026-11-09, #237, 11.5.0) aligned the validator with
  Core's edge graph and kept the guard. Its own promise
  `PR-EVENTS-STATUS-TRANSITION-004` says the package requires force "although
  core acknowledges it unforced".
- [O] The Events write-service parity corpus (oracle: Core) acknowledges
  unforced `in_progress|in_review|approved -> planned` (cases edge-11, edge-20,
  edge-25). **This disproves stream C's hypothesis** that the write service
  would refuse such rows. The disagreement is inside Events: its write-authority
  contract against its wire validator.
- [O] The Java write service has no force rule for these edges and already
  requires `reason` / `review_ref` (`Guards.java`).
- [O] Core writers that pass the caller's `force` through: `agent status emit`,
  `orchestrator-api` transition, any direct `emit_status_transition`. Only
  `move-task` asks Events.

[I] So the intended semantics were not established. I referred the decision
and implemented nothing in the status pipeline. A pipeline check that promoted
or refused would have contradicted the parity corpus.

### Option A, prepared as a draft

The dispatcher relayed that the Custodian recommends Option A for operator
ratification, not yet approved. Prepared in the Events clone:

- `validate_transition()` requires force only for `for_review -> planned`,
  which is not a Core edge. The three edge members are valid unforced on their
  evidence (`reason`; `review_ref`). Nothing is copied from Core: the rule reads
  Events' own mirrored edge set.
- Three conformance fixtures move from `invalid/` to `valid/` under new ids
  (`...-to-planned-valid`, `min_version` `11.6.0`: the number is the release
  PR's call).
- Module docstring, consumer dossier section 7, `work-and-status.md`, promise
  004 and its scenario step rewritten. A changelog fragment states the widened
  accept boundary.
- `diary.reduce` is not touched.

Tests [RV]: `make test-fast` 5,609 passed, 134 skipped; packaged conformance
gate 1,360 passed; `ruff check` and `ruff format --check` clean; changelog
`check` and `guard` pass. Actual sequence: validator change, 12 expected
failures, tests and fixtures updated, then one new fold test. Not run: the
Gradle build, `npm run validate`, the cross-repo harness.

**Blocked.** The push to `spec-kitty-events` was refused by this session's
permission layer. The commit (`018be501`) exists only in the session's clone;
a patch was exported to the session scratchpad, which is not durable. The
operator must allow the push or have the change re-applied. I did not work
around the refusal.

### Compatibility assessment

| Surface | Effect | Evidence |
|---|---|---|
| Wire validation | Accept boundary widens: three unforced moves become valid. Forced forms stay valid. | [RV] |
| Consumers that rejected these events | Must stop. Routing substrings `force=True` and `review-rejection` now appear only for `for_review -> planned`. | [O] |
| `reduce_status_events` (Lamport path) | No longer records a `TransitionAnomaly` for these events. Not on Core's status path. | [O] |
| Java write service | None. No force rule; evidence guards already match. | [O] |
| Parity corpus | None. It already acknowledges the three edges unforced. | [O] |
| Recorded history and replay | Forced rejection rows stay valid and fold as before. Unforced rows written before #3307 or by the generic doors become valid. No event is rewritten. | [RV] |
| Core `move-task` | Follows by itself: with the draft Events on the path it stops promoting force for the three edges and still forces `for_review -> planned`. | [RV] |
| Core `agent status emit`, `orchestrator-api` | Already write these unforced; their rows become admissible. | [O] |
| Core tests | Three files pin `force=True` for rejections (`test_tasks_backward_emit.py`, `test_2684_force_provenance.py`, `test_tasks_transition_core.py`); re-pin with the lockfile bump. | [O], not run |
| Core readers of rejections | `rejection_signal`, `arbiter` and the #2267 discount key on lanes and review pointers, not on force. `review_roles` reads `force` in several predicates and was not traced. | [O], partly unverified |
| Versioning | D4 precedent: minor with a recorded exception to the versioning contract. A widened boundary is less risky than D4's narrowing. Operator's call. | [I] |

No temporary Core implementation was added. Core needs no code change, only
the stale SaaS rationale in `tasks_transition_core.py` reworded and the tests
re-pinned, both with the Events bump.

### Delayed rejection and completed work

Fold on Events 11.5.0, a rejection arriving after `approved -> done` [RV]:

| Stale event | Unforced | Forced |
|---|---|---|
| `approved -> planned` | dropped, WP stays `done` | applied, WP reopens |
| `in_progress -> planned` | dropped | applied |
| `in_review -> planned` | **applied, WP reopens** | applied |

Ordinary rejection stays possible [RV]: unforced with evidence it validates
and folds. Option A closes the first two rows. It does **not** close the third:
the fold exempts rejection rollbacks out of `in_review` from continuity, forced
or not. That is existing behaviour and belongs with the separate
forced-transition investigation ("force must not mean authority to apply stale
transitions").

### Overlap with Legacy

- #8164 (#8099): edits `move-task` hop and actor code; its issue calls
  `force: true` on a `for_review` rejection expected. That edge stays forced.
- #8169 (#5744): edits `tasks_move_task.py` for the `kitty-specs` rule. No
  overlap with transition legality.
- #8096: lost committed events on a status write. Different code, same family
  as the stale-state question.

### Also observed

[O] Core's `REVIEW_REF_REQUIRED_EDGES` (`wp_state.py:61`) is a hand copy of
Events' private review-ref rewind set (#6514, #6955, #7080). Left alone. [R]
After the decision, Core should ask Events for admissibility in one place
instead of copying rule sets edge by edge.

## 2. Mission template precedence

### Implemented: the two asset resolvers (draft PR #8190)

`charter.offering.resolver` and `specify_cli.runtime.resolver` had the same
order and separate bodies. They now iterate one walk
(`asset_tier_candidates`, `mission_config_tier_candidates`). Each still
supplies its own org roots, home and package tier. A parity test compares
them at every shared tier; before, only the org tier.

Tests [RV]: 211 resolver tests; `tests/charter tests/charter_offering
tests/runtime tests/next` 12,447 passed, 33 skipped; layer and terminology
gates 176 passed; fast tier 3,287 passed. A planted tier swap fails 3 tests.
One boundary gate failed until its table gained the two new facade names.

### Not implemented: the two discovery walks

| Pair | Walk A (`_build_tiers`) | Walk B (`_runtime_template_key`) | Documented |
|---|---|---|---|
| `mission_packs` vs user-global | user-global wins | pack wins | `docs/api/missions.md`, CHANGELOG 2.0.0: user-global wins |
| built-in vs user-global, `software-dev` | user-global | built-in | not stated |
| built-in vs user-global, other built-ins | user-global | user-global | `mission.py` re-pins to the package |

Recovered intent [HE, delegate]:

- Walk B matched Walk A until `16c29cce28` (2026-04-25, PR #795). That PR moved
  `mission_packs` above user-global while grouping "project tiers" to stop
  stale user-global `software-dev` packs. No changelog entry, no test, no
  requirement about tier order.
- One mission (PR #799) states both orders in its own documents.
- No ADR lists the tiers. ADR `2026-02-17-2` (Proposed) says the CLI "does not
  maintain parallel precedence logic".
- `~/.kittify/missions` is a managed copy of package assets, not an authoring
  surface (ADR `2026-04-08-1`).
- [RV, delegate] `mission run` validates with Walk A and starts with Walk B,
  so one key can be validated against one file and run from another.

The operator's relayed order (explicit selection, project configuration,
user-global, distribution) is Walk B's order. The only published contract says
the opposite for `mission_packs`. I therefore changed no walk behaviour.

[R] Reconciliation, in this order:

1. Correct `docs/api/missions.md` and add a changelog entry stating the order
   `next` has used since 2026-04-25, as a recorded contract correction.
2. Make Walk A use that order and make Walk B iterate Walk A's tier builder,
   keeping only its file probe. Extend the parity test to both walks.
3. Decide the binding restriction: whether built-in keys beat user-global for
   every reserved key (today: `software-dev` only in Walk B, all built-ins in
   `get_mission_by_name`, none elsewhere).
4. Decide one behaviour for a malformed `.kittify/config.yaml` (Walk A raises,
   Walk B ignores).

Residuals named for the record [O, delegate]: `next` reports
`origin.mission_tier` from the resolver while running Walk B's file;
`mission.yaml` vs `mission-runtime.yaml` preference is #5960; the walks read
`Path.home()/.kittify` while the resolvers honour `SPEC_KITTY_HOME`.

## 3. Duplicated status types

### Implemented (draft PR #8182)

`specify_cli.status.models` imports `RepoEvidence`, `VerificationResult`,
`ReviewApproval`, `DoneEvidence`, `ReviewResult` and `ReviewOverride` from
`spec_kitty_events.diary`. Import paths in Core are unchanged.

- [RV] The six were equal as docstring-stripped AST, with equal fields and
  dataclass parameters, on Events 11.5.0. Equality on Events `main` is a
  delegate result.
- [RV] An identity test fails on `main` (6 failures) and passes with the change.
- Tests [RV]: `tests/status tests/specify_cli/status` 2,868 passed; 60 other
  files naming the types plus three boundary gates 1,602 passed; fast tier
  3,293 passed.

Stream C counted five identical types; `ReviewOverride` is a sixth.
`InnerStateChanged` and `WPInnerStateDelta` are **not** identical, contrary to
the earlier reading.

### The one conversion point

[O, delegate] `status/reducer.py` already converts on the way out
(`_state_to_snapshot`). On the way in, Core events are passed duck-typed into
the fold, which compares lanes by string-enum equality. [R] Any further
consolidation should put the inbound conversion beside the outbound one, not
in a new module.

### Needs a decision

1. **`StatusEvent`.** Core writes and reads `reason_source`; the Events class
   drops it on a round trip [RV, delegate]. Either Events adds the field, or
   Core's class stays a superset with an explicit conversion.
2. **`Lane`.** Same members and values; different base class. A swap is
   repo-wide (four identity checks, 63 constructor sites).
3. **Subtask types.** The packages chose different vocabularies, and `Status`
   means different things. A subtask value `uninitialized` parses in Core and
   raises in the Events parser.
4. **Parser strictness.** Events 11.5.1 refuses floats and non-string `wp_id`
   only in its own parser. When Core resolves 11.5.1, a row Core's store
   accepts can fail `materialize_snapshot`. [H] No such rows exist.

## 4. Runtime root

#8167 makes `specify_cli.paths.get_runtime_root()` delegate to the kernel
resolver. I prepared nothing that overlaps it.

One sibling duplicate remains [RV]: `specify_cli.runtime.home.get_kittify_home`
beside `kernel.paths.get_kittify_home` (the asset home, a different root from
the state root). They agree on POSIX, with `SPEC_KITTY_HOME`, and on Windows.
They differ when the Windows directory lookup fails: the CLI copy falls back
to `~/.spec-kitty`, the kernel copy raises.

[R] After #8167 lands: the kernel function's Windows branch should return the
kernel state root (one body, with the fallback), and the CLI function should
delegate. Not prepared now because it edits `kernel/paths.py` beside #8167's
change, and the home tests patch a private name that would have to move.

## 5. Repository roots

### Three contexts

| Context | Question | Owner today |
|---|---|---|
| Git repository | Which repository owns this path; its main working tree and shared git directory | `kernel.git_topology` |
| Execution worktree | Which checkout is the command running in | `kernel.git_topology.git_toplevel`; `core.paths.get_status_read_root` |
| Spec Kitty project | Which directory holds `.kittify/` | `core.paths.locate_project_root`, re-implemented in four lower-layer places |

### Implemented (draft PR #8193)

- `kernel.git_topology.git_main_worktree(path)` holds the rule "main working
  tree of the repository that owns the path". It was the body of
  `charter.resolution.resolve_canonical_repo_root`, which contained nothing
  about charters.
- The charter function keeps its signature and error types and delegates. Its
  docstring no longer calls the result a "project root".
- One real-git test: a submodule without `.kittify/` inside a project that has
  one resolves to the submodule, because this is a git answer.

No behaviour change. Tests [RV]: 45 targeted tests; `tests/kernel tests/charter` plus other files naming the resolver 7,031 passed, 28 skipped, 3 xfailed; layer gates 86 passed; fast tier 3,287 passed.

### What each consumer asks [delegate unless marked]

- **Agreement** [RV]: on a main checkout, a linked worktree and a plain
  repository every resolver gives the same root.
- **Submodule without `.kittify/` inside a project**: the file walkers give the
  superproject; the git resolver gives the submodule. No test, document or
  issue rules on this case. PR #5416 deferred it to #5411, which is open.
- **Charter callers ask a project question through a git function.** Four of
  the five callers of the charter resolver read `.kittify/charter` under the
  result; none needs the submodule's own repository. Most pass an already
  resolved project root, so they read the superproject's charter. `charter
  bundle validate` passes the raw working directory, so it looks in the
  submodule. The two commands disagree. [O; end to end not run]
- **`resolve_charter_write_root`** refuses writes from any submodule, even one
  with its own `.kittify/` (#5411). [RV]
- **`get_status_read_root`** returns the start directory from inside a
  submodule subdirectory. [RV]
- **A linked worktree of a submodule** is not recognised by the file walkers
  (they return nothing or raise); the git resolver handles it. [RV]
- **Census**: about 97 call sites of `locate_project_root`, 95 of
  `get_main_repo_root`, 37 of `find_repo_root`, 17 of `resolve_canonical_root`.
  The clean pattern exists in `invocation/op_custody.py`: resolve the project,
  then compare the git checkout against it.

### Proposed separation [R]

1. Git repository and execution worktree: `kernel.git_topology` (done for the
   main worktree).
2. Project: one kernel function for "nearest ancestor holding `.kittify/`",
   replacing the four lower-layer copies; `locate_project_root` stays the CLI
   adapter with its environment override and plain-git fallback.
3. Rule for a command that needs both: resolve the project first, then take
   the git answer of the project root. Never read project files under the git
   answer of the raw working directory.
4. Glossary entries for the three contexts in `docs/context/execution.md`,
   whose "repository root checkout" entry merges two of them.

Not recommended: one universal resolver. Epic #2624's "one resolver decides
project root and checkout" should be reworded if this separation is adopted.

## Disproved or abandoned

- **Stream C's write-service hypothesis** (unforced rejection rows would be
  refused): disproved by the parity corpus and the Java guards.
- **A pipeline-wide force promotion in Core**: abandoned. It would contradict
  the write-authority contract and spread a continuity override.
- **Replacing Core's review-ref edge copy with a probe of Events**: not done.
  Small, and it depends on the same decision.
- **Converging the two discovery walks**: not done. Documented contract and
  code conflict.
- **`InnerStateChanged` / `WPInnerStateDelta` consolidation**: disproved as
  safe; they differ.
- **Delegating `runtime.home.get_kittify_home` now**: deferred, overlaps #8167.
- **Mocked kernel tests for the main-worktree rule**: written, then removed.
  They asserted call counts; the existing real-git charter tests already cover
  the rule through the facade.
- **A characterization test pinning every resolver's answer for the undecided
  submodule case**: not written. It would fix an answer nobody has chosen.

## Housekeeping

- Remote branch `claude/ub2-status-value-types` duplicates #8182's change with
  a model name in its commit trailer. Rewriting it was refused, so #8182 was
  opened from `claude/ub2-status-evidence-types`. The stale branch should be
  deleted.

## Decisions for the operator

1. **Ratify Option A** (Events contract change) and its version; allow the
   Events push or have the draft re-applied.
2. **Stale transitions and force**: should a rejection out of `in_review`
   reopen a completed work package, and should force ever override continuity
   against a terminal lane.
3. **Mission precedence**: confirm `mission_packs` above user-global as the
   contract and correct the published order; decide the built-in restriction
   and the malformed-config behaviour.
4. **`StatusEvent.reason_source`**: Events carries it, or Core keeps a superset.
5. **`Lane` and subtask vocabulary ownership.**
6. **Events 11.5.1 parser strictness**: conform Core's parser before or with
   the lockfile bump.
7. **Project answer for a submodule without `.kittify/`**: member of the
   enclosing project, or a boundary that reads "not initialised".
8. **Charter reads and writes from a submodule** (#5411): which context they
   use; whether a submodule's main working tree may be written.
9. **`get_status_read_root` inside a submodule**: defect or out of scope.
10. **Landing order** for #8182, #8190 and #8193 against RC9, and #8167 first
    for the deferred home resolver.

## Limits

- No independent review of any change here.
- Linux only. No Windows, macOS, full architectural suite or `make test-full`.
- The Events Gradle build, docs validation and cross-repo harness were not run.
- Core was not run end to end against the draft Events; one function was.
- Delegate findings not re-run are marked. History before 2026-03-20 was not
  available.
