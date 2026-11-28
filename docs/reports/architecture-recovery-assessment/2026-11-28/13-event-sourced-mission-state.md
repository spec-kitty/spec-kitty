---
doc_status: draft
updated: '2026-11-28'
---

# 13. Event-sourced Mission state and the coordination model

Consolidator K6, profile `architect-alphonso`; its verb "decide" yields to the envelope: this file recommends. Inputs: E1 and E2 (`state/`), the challenge CH2 (`challenge/extension-challenge.md`), the first edition (`04`, `07`, `09`). `EV:` is `spec-kitty-events`, `ORC:` is `spec-kitty-orchestrator`; other references are to core at head `48e0e58cf0`, whose `src`, `packs` and `tests` equal the inputs' head [executed: `git diff --stat 17a511ad83 HEAD -- src packs tests`, empty]. Tags: [read], [executed], [inferred], [relayed X] (checked by input X). My experiments X1 to X5: `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-K6/` (`tools/x.sh`, `out2.txt`), git 2.43.0.

Labels used: **target** (intended), **current**, **transitional** (with its end), **legacy** (to retire).

## 1. Conclusion

1. **Feasible, in two unequal parts.** For work packages the ledger is already the authority and is sufficient: lanes rebuilt from the log alone match the committed snapshot in 816 of 817 Missions [relayed E1]. For everything at Mission level the ledger holds nothing that is read; that part needs new events and a move of authority.
2. **One correction makes the design hold together: git facts are observed, never recorded as state.** Whether accepted work is in the target ("landed"), and whether an approved commit is in the Mission branch ("integrated"), are derived from git. The ledger records decisions: verdicts, acceptance, cancellation. I checked this against a forge merge in three modes [executed: X1]. It closes the "two sources for landed" finding, removes E2's intent events and the proposed `mission.landed`, and makes a per-work-package `done` write unnecessary.
3. **The relation between the ledger and the Mission ref is not settled.** The recommended option, one ledger ref per repository written only by the Events write service, leaves one authority in one repository whose participants can push that ref. It does not by itself cover a fork, and it depends on a push the forge or an agent sandbox may refuse. Section 5 gives a design answer per case, what I checked, the named alternative, and the decision that remains.
4. **The lifecycle documents leave the code-carrying branch.** Review feedback, both matrices and the retrospective are written by lifecycle operations. They become attachments in the ledger's tree, written in the same commit as the event that names them [executed: X3]. This changes E2's four-category table.
5. **The state machines stay as concepts (R24).** One work-package lifecycle and one Mission lifecycle, as data, interpreted by one generic engine at the writer. Guards split into three classes, not two; the third (reported checks) is only as strong as the identity model, which does not exist yet.
6. **The vocabulary needs dispositions before additions.** The registry has 36 types; core writes four row shapes that are none of them. Section 3 disposes of each existing kind and gives a home to the facts the challenge found homeless.

Confidence: high on 1 and 4; medium-high on 2 (checked mechanically, not built into a writer); medium on 5; point 3 is open by statement.

## 2. What the ledger holds today

All figures [relayed E1], measured on core's own corpus, which is skewed to one mission type (R5, R15): they locate problems and rank no need.

| Class | Fields |
|---|---|
| Only in the ledger | work-package lane history, force, subtask completion, the work-package window, Mission reopened, decision points |
| In the ledger and elsewhere; the ledger is read | lane (also `status.json`, frontmatter `lane`), claim, review verdict, notes, approval stamp |
| In the ledger and elsewhere; **the other copy is read** | Mission identity, type, name, target (`meta.json`); work-package existence and title (task files); planned dependencies (frontmatter); landing (`meta.json` `merged_at`) |
| Only outside the ledger | topology and settlement; `mission_number`; acceptance; discard; retention; step position of `next`; research gate facts; lane membership; workspace binding; review lock; the consolidation run journal; six `refs/spec-kitty/*` namespaces; Op records |

**The reconstruction experiment.**

| Result | Meaning |
|---|---|
| Lanes rebuilt from the log: 816 of 817 Missions agree | the work-package fold is sufficient |
| 148 of 817 committed `status.json` files are not what the log reduces to | a committed projection drifts |
| `status.json` deleted: every lane, readiness and `next` answer unchanged. Log deleted, snapshot kept: every answer wrong, and the validator passes | the snapshot is disposable and never a fallback |
| Frontmatter runtime fields removed: no answer changed; frontmatter `lane` is wrong in 27 of 102 files | legacy, removable now |
| `WPCreated.depends_on` differs from frontmatter for 105 of 2,338 work packages | the event copy is unread and stale |
| A `plan`-type Mission completed in one checkout answers `not_started` in a clone of the same commit | step position is clone-local |
| 341 Missions are all `done` with no landing marker | "landed" already has two definitions |
| 268 logs have a row whose `from_lane` is not the previous `to_lane`; 798 of 3,705 approvals carry a commit stamp | legacy history is not a chain a strict writer accepts |

### E2's statements that depended on E1

| E2 statement | E1 and the challenge found | Reconciled |
|---|---|---|
| "No type for acceptance, landing, an override, a check result, or a step completion" | Acceptance and landing: confirmed absent. Step and end-of-Mission kinds exist and are unwritten or unread: `run.step.issued`, `run.step.autocompleted`, `run.completed`, `mission.completed`, `mission.closed`, `mission.cancelled`, `mission.phase.entered` [executed: listing of `EV:src/spec_kitty_events/producer_contract/registry.json`, 36 types]. Override is a `force` flag on 4,256 lane rows; a check result is a `pre_review_gate` key in `policy_metadata` | **Narrowed.** Two kinds are missing, not five. The rest need a disposition (section 3) |
| "The other fields are not in the ledger today" | Confirmed, and stronger: the creation-time copies that are in the ledger are unread and stale (`target_branch` differs in 36 Missions) | Stands |
| "Whether any state exists only in git refs" | Six `refs/spec-kitty/*` namespaces; the approval stamp is also the lane-tip ref | They are execution infrastructure; none is needed as authority once evidence names commits |
| "Whether Op records are read as state" | Read by the invocation commands only | Opened and closed are history; traces are telemetry. Stands |
| "If E1 finds state no event can carry, the verdict narrows" | None found that no event can carry. One found that no event **should** carry: landing (section 5) | Verdict stands, with that exception |

## 3. The vocabulary

**Sufficient for work packages; insufficient and disordered for Missions.** Core writes four row shapes into one file, with two aggregate keys for the same Mission in 551 of 856 logs [relayed E1]. The target is one envelope, one stream per Mission keyed on `mission_id`, one order (append order; the writer assigns the sequence).

### Disposition of every existing kind

| Existing kind | Today | Disposition |
|---|---|---|
| `lane.transitioned` (flat row) | written, read | **Keep** as the work-package transition; under the one envelope; `force` leaves it |
| `wp.innerstate.changed` | written, read | **Split.** Subtask completion and binding: keep. Notes, `shell_pid`: telemetry |
| `mission.created`, `wp.created` | written, unread | **Keep, make authoritative**: identity, type, target; the work-package set and dependencies |
| `mission.specify/plan/tasks.started/completed` (6) | written, unread; absent for 338 to 471 Missions with the artefact present | **Retire.** Named for one mission type's steps; replaced by the generic step kind |
| `run.step.issued`, `run.step.autocompleted`, `run.completed`, `run.started` | registered; core writes its own clone-local journal | **Reuse `run.step.*` as the step events** in the Mission stream, in place of E2's new `mission.step.completed`. `run.started`, `run.completed`: retire (a run is a fold) |
| `run.decision.*` (5), `decision.opened`, `decision.resolved` | two families for one concept | **Keep one** (`decision.*`); fold the other in |
| `mission.started`, `mission.phase.entered` | registered, unwritten | **Retire**: derived from step events |
| `mission.completed`, `mission.closed`, `mission.cancelled` | registered, unwritten; "discard" is a `meta.json` marker | **Keep `mission.closed` and `mission.cancelled`** (discard is `cancelled`); **retire `mission.completed`** (derived: accepted and landed) |
| `mission.reopened`, `mission.followup.recorded` | written, read | Keep |
| `wp.reviewer.selfapproved` | written, read | **Keep, and use it**: a self-approval is a different fact from an independent verdict (section 7) |
| `wp.review.rolledback` | registered, unwritten | Retire unless the lifecycle definition names it |
| `retrospective.*` (3) | own flat shape | Keep under the envelope; the document is an attachment |
| `project.initialized` | separate file | Repository stream |
| `run.significance.evaluated`, `harness.observed`, `work.observed` | hosted and observation vocabulary | Outside Mission state; telemetry or the owner's call |
| `MissionNextInvoked`, `source_documented`, `gate_passed` (second log) | written; two read by the research guards | First: telemetry. The other two: `check.reported` |

**Additions:** `mission.accepted` (actor, commit, mode, the commit ids listed as unreviewed); `mission.retargeted`; `mission.amended` (name, purpose); `wp.plan.revised` (work packages added, withdrawn, dependencies changed after finalize); `wp.override.recorded`; `check.reported`; `evidence.recorded` (an attachment, section 6); `stream.adopted` (the baseline of an old-format Mission, section 10); `ledger.redacted`. **Not added:** `mission.landed`, `mission.step.completed`, intent pairs.

### Facts the challenge found without a home

| Fact | Home |
|---|---|
| Landing | observed from git (section 5); no event |
| Retarget; rename and purpose edit | `mission.retargeted`, `mission.amended`. The writer judges from the event, so the `meta.json` copy stops being read |
| Dependencies or the work-package set changed after finalize | `wp.plan.revised`, with the rule that a started work package cannot be withdrawn without an override. Frontmatter stays intent; **finalize and re-finalize are the only operations that turn it into events**, so the two cannot differ silently: a difference is "plan edited, not finalized", shown on every read |
| `mission_number` | cannot be allocated when a forge lands the Mission with no tool run. **Retire as stored state**; if a display number is wanted, derive it from the order of landing commits on the target. Architect's call (section 12) |
| Discard | `mission.cancelled` |
| Legacy order and discontinuity | section 10 |
| Review feedback reachability | section 6 |

## 4. The four categories, with every store placed

| Category | Owner | Store | Rule |
|---|---|---|---|
| **Immutable event history** | Events | the ledger: streams **and attachments** | append only; one writer; never rewritten except by redaction |
| **Derived operational state** | Events (fold); core (queries; observation of git) | memory; an optional untracked cache | a pure function of the history **and of git objects**; never committed; never authoritative |
| **Versioned planning artefacts** | authors, through coordination operations | git, on the Mission branch | intent only; written before the operation that consumes them; hold no state |
| **Transient execution telemetry** | execution infrastructure | untracked local files | nothing derives state from it; no guard reads it |

Changes against E2 are in bold.

| Store today | Category or fate |
|---|---|
| `meta.json` | identity, type, policy chosen at creation: planning artefact, echoed in `mission.created`. Target after a retarget, acceptance, discard, `status_phase`, settlement: events. `merged_at`, `merged_commit`: **derived from git**. `mission_number`: retire or derive |
| `status.events.jsonl` | history; moves under one envelope |
| `status.json`, `.kittify/derived/*/lifecycle.json`, `decisions/index.json`, the `tasks.md` status block | projections; not committed |
| `mission-events.jsonl`, `.kittify/canonical-events.jsonl` | retire; gate facts become `check.reported` |
| `decisions.events.jsonl` | history, in the Mission stream |
| Run state under `.kittify/runtime` | cursor and index retire (a fold); journal is telemetry; the frozen template is a planning artefact (`type.lock.yaml`) |
| `lanes.json` | retires with execution lanes; otherwise computed execution configuration, not state |
| Work-package frontmatter | definition fields: planning artefact. Runtime fields: retire |
| `tasks.md`, `wps.yaml` | planning artefact |
| `review-cycle-N.md` | **history: attachment of the verdict event** (E2: planning artefact) |
| `acceptance-matrix.json`, `issue-matrix.json` | **history: attachments of `evidence.recorded`, named by `mission.accepted`** (E2: planning artefacts) |
| `retrospective.yaml` | **history: attachment of `retrospective.captured`** (E2: planning artefact). It is written after landing, when no Mission branch exists |
| `baseline-tests.json`; `review-lock.json` | telemetry; retire (a review claim is an event) |
| `.kittify/workspaces/*.json` | retire; derive from `git worktree list` |
| Consolidation `state.json` | **retire with no successor** (E2: intent events); section 10 |
| `kitty-ops/*.jsonl` | opened and closed: history, repository stream. Traces: telemetry |
| `refs/spec-kitty/lane-tip/*`, auto-rebase refs, locks | execution infrastructure |

## 5. The ledger and the Mission ref

### The options

| | (A) file on a ref, Python writer in process | (B) the Events write service writes one ledger ref per repository | (C) service-owned store, the ref an export | (D) tracked file on the Mission branch |
|---|---|---|---|---|
| Authority | the ref | the ref | the service's store | the file at the Mission tip, then in the target tree |
| Fits R22 | no | yes (`EV:docs/adr/0007-*`, Accepted [read]) | yes, as a later deployment | writer can be the service |
| Travels with a pull request | no | no | no | **yes** |
| Bookkeeping commits on the code branch | none | none | none | **one per event**; acceptance needs a definition of bookkeeping paths |
| Needs a push nobody makes by default | yes | yes | n/a | no |

E2 recommends (B) and states: "the Mission ref is the ledger". The challenge shows two gaps. I take them apart, because they have different answers.

### Gap 1: "landed" has two sources. Answer: observe it. Checked.

**Rule L.** A Mission is landed when a commit `T` reachable from the target tip contains the accepted commit `A`, where `A` is named by the newest `mission.accepted`. "Contains" is ancestry; where the landing rewrote history, it is absorption: merging `A` into `T` changes nothing (`git merge-tree --write-tree T A` equals the tree of `T`). The ledger never asserts landing. `done` for a work package is derived: approved, in a landed Mission.

[executed: X1] A Mission branch landed in a plain clone, with no tool, in three forge modes, with unrelated work on the target in between:

| Forge mode | `A` ancestor of the target | Absorbed at `T` | At a later tip, after another edit of the same line |
|---|---|---|---|
| merge commit | yes | yes | ancestry still yes |
| squash | no | yes | absorption at the **tip**: no. Witness `(A, T)`: `T` is an ancestor, absorbed at `T`: yes |
| rebase | no | yes | the same as squash |

So ancestry is permanent for a merge commit. For squash and rebase the observation must be anchored to `T`. A **witness** `(A, T)` may be cached as an event; it is counted only when re-verified, and both commits are immutable, so any reader can re-verify it. A false witness (`T` before the landing) fails the check [executed]. This is the rule E2 states and does not apply: "re-observable facts are observed, not recorded".

Limits, stated: absorption is identity of content, not provenance; an empty change is absorbed everywhere [executed]; finding `T` is a search along the target's first-parent history whose cost is unmeasured; a landed Mission that is later reverted stays landed, and the revert is new history. A forge merge of a tip that was never accepted reads as "in the target, not accepted". That is true, and is reported, not refused. Core already has the same shape for one case: `accept --mode pr --merge-commit <sha>` (`CLAUDE.md`, #6780 [read]).

Consequences: `mission.landed` is not added. No landing completion is written, so no interrupted landing can leave the ledger and git apart. E1's 341 Missions stop being a class. The squash option keeps its `Accepted-Commit` trailer only as a hint for the search.

**Rule L is recommended in every option below, including (D).** Confidence medium-high.

### Gap 2: the ledger does not travel with the work. Not closed.

**Rule A.** Each repository has one authority: its own ledger ref. Another repository's ledger (a fork's) stands to it as a clone's unshared suffix does: provisional until joined by replay.

| Flow | With (B), Rule L and Rule A | Status |
|---|---|---|
| One remote; participants may push `spec-kitty/record` | `sync` pushes the ledger with the Mission branch (`--atomic` [relayed E2, executed]). A forge merge is observed. One authority | **works, if the push is allowed**. A forge rule on every branch, or agent credentials limited to one branch prefix, refuse it [inferred]. Not measured |
| The same, push refused | events stay local; `accept` refuses while the ledger is unshared (`04` F2) | the design stops at `accept`. Honest, and unusable in that setting |
| Fork; contributor cannot push upstream | upstream has the code and no record | three answers below |

| Fork answer | Mechanism | Checked | Cost |
|---|---|---|---|
| **F-i. Import by replay** | a maintainer runs `sync` with the fork as source: fetch the fork's ledger ref, replay the Mission's rows on the upstream tip through the writer, push | mechanically [executed: X2]: three rows imported, a second import imports none (event id), the two ledger histories share no commit, and upstream alone then derives accepted and landed. Judging on replay is not built | a maintainer act; needs the fork to exist; the same unbuilt join as `07` P9 |
| **F-ii. A sealed copy travels in the branch** | before acceptance the tool commits the stream once as a file in the Mission directory, labelled a copy; upstream imports from the tree | not built. It survives every forge mode because it is tree content. It cannot contain the acceptance that names its own commit | one tool-authored commit on the code branch; a file that must never be read in place as state |
| **F-iii. Not supported in 4.0** | upstream sees "in the target, no record"; the record stays in the fork | follows from Rule L | external contributors' Missions leave no record upstream |

**The named alternative is (D)**, the first edition's D1 option (b). It closes Gap 2 completely and needs no push decision. It reopens what R-a removed: a Mission tip that moves on every event, a definition of bookkeeping paths at acceptance, a checked-out Mission branch that lags its own head, and a join of the file between clones by git, which is today's merge-driver arrangement.

**Recommendation, and what decides.** (B) with Rules L and A, F-iii as the floor and F-i as the fork mechanism, on one condition that I cannot establish from code: that the ledger ref can be pushed in the settings the product is meant for. One probe decides it: `sync` against a remote with a rule on every branch, from an agent sandbox with restricted credentials, and against a fork. If the push fails in ordinary settings, (B) cannot share state in the repository's own way of working, and (D) with Rule L is the coherent choice. **D1 and D2 therefore stay open, as one decision**; deliverable 14 must not treat "the Mission ref is the ledger" as settled.

Two smaller points. E2's dual write (E-2) names no winner if a crash falls between the two writes: the event is the winner, and the `meta.json` field is written from the event, never beside it. And the per-stream token replaces ADR-0007 D-3's refusal of any lost compare-and-swap; that changes an accepted record and needs the events owner [relayed E2].

## 6. Lifecycle documents: attachments, not artefacts on the code branch

The challenge is right: review feedback, both matrices and the retrospective are written by lifecycle operations after work is submitted. On the Mission branch each write is a commit on the branch that carries code, which is the bookkeeping-path problem again; core routes review-cycle evidence to the coordination branch today for that reason (`CLAUDE.md`, #7861 [read]). A blob named only by id is lost.

**Rule D.** A document written **by** a lifecycle operation is an attachment of the event that operation records. It is stored in the ledger's tree at `missions/<mission_id>/attachments/<event_id>-<name>`, in the same commit as the event. A document written by an author **before** an operation and consumed by it (the specification, the plan, the task files) is a planning artefact; an event that depends on one names its commit.

[executed: X3] One commit on the ledger ref added the row and the attachment. The Mission branch tip did not move and the working tree stayed clean. After the Mission branch was deleted and `git gc --prune=now` run, the attachment was present; a blob named only by id in a row was gone. A fresh clone read the attachment from the ledger ref.

Named alternative: the text inline in the event payload. Simpler for short feedback; it enlarges the stream blob, which is rewritten whole on each append (ADR-0007, Negative [relayed E2]). Recommended: inline under a size limit, attachment above it.

Costs: a reviewer's feedback is no longer a file in the implementer's worktree, so the prompts that name `review-cycle-N.md` call a read command instead. Feedback text becomes permanent history, removable only by redaction. Under option (D) Rule D has no ledger tree to use, and the documents return to the code branch with the record: one more cost of (D).

## 7. The state machines (R24)

**Preserved as concepts.** A lifecycle event is produced only by a transition of an explicit machine.

| Machine | Definition | Owner of the definition |
|---|---|---|
| Work-package lifecycle | one for all mission types: states, edges, guards per edge, required evidence | Mission coordination layer (core), as **data** |
| Mission lifecycle | steps and their order from the mission type, in `type.lock.yaml`; fixed outer states (created, accepted, cancelled, closed, reopened). **Landed is not a state transition; it is an observation** | Charter compiles it from the pack |

The state names stay: `claimed`, `blocked`, `in_review` and the rest. The sentinels `genesis` and `uninitialized` go: a work package exists when `wp.created` is in the stream. Force becomes `wp.override.recorded`, so a forced approval is a different fact from a reviewed one. The first edition's "six states" (D5) is withdrawn: its argument was the cost of porting each state twice, which one definition removes [relayed E2; CH2 4.3 agrees].

**Where the rules live today (current, historical duplication):** core `status/wp_state.py`; the Python package's own table; Java `LaneMachine.java`, "ported from core's WPState.check_transition", with `DiskMissionFacts.java` reading task frontmatter [relayed E2, CH2 S-03]. **Target:** one definition document, one interpreter in the write service, one corpus of (definition, stream, command, verdict) owned by Events.

**Three classes of guard.** E2 has two; the challenge shows the second hides two different things.

| Class | Examples | Who can verify | Rule |
|---|---|---|---|
| Ledger-pure | edge legality, `from` continuity, dependency readiness, exclusive claim, independence of identities, evidence present | the writer, from the stream and the definition | enforced at the writer; no door bypasses it |
| Git-observable | a named commit exists; it changes owned files; it is an ancestor of a tip | anyone holding the repository, at any time. The writer runs inside the repository and can check that a named commit exists | computed inside the one core operation, never accepted as a caller's flag; re-observed at `accept` |
| Reported | a check passed; a test baseline held | nobody afterwards | `check.reported` is an assertion by an identity. The definition names who may report a check. Until identities are more than strings, this guard is as weak as today's flag |

So "no door and no second client can bypass them" is true of the first class only. For R23 the consequence is in deliverable 12: the second and third classes live in one core operation, and the programmatic API cannot assert them. A second client writing to the service directly is outside the contract until an identity model exists.

**Independence needs identity first.** The one predicate (`status/models.py:411` [read]) compares `tool:model:profile` identities. The one external client sends one actor for a whole run (`ORC:src/spec_kitty_orchestrator/host/client.py:98-118` [read]) while holding the implementing and reviewing agent ids separately (`ORC:.../loop.py:265` [read]). The event actor therefore becomes two fields: the **principal** that delegates, and the **agent** that acted. Independence compares agents; equal principals are allowed. A configured self-review (`ORC:.../config.py:79-80`, single-agent mode [read]) is recorded as `wp.reviewer.selfapproved`, not refused and not counted as an independent verdict. All identities remain asserted (E2, "nobody yet" 4): the guard catches mis-wiring, not a lying caller.

## 8. The generic engine; coordination and execution infrastructure

`decide(type lock, artefact index at the Mission tip, ledger projection, git observations)` returns the legal next actions per actor and stores nothing. Position is a fold of step events. Mission-specific progression is data: the table of Python guard functions keyed by four type names (`src/runtime/next/runtime_bridge_cores.py:859-864` [relayed E2]) is replaced by guard lists in the lock, drawn from E2's closed set of nine kinds; `check_passed` is the open one. An unknown kind fails when the type is compiled. One cost is measured: removing the `plan` entry fails 15 tests, because the two present guard paths differ in message form [relayed CH2 X-01].

**Coordination** decides and records: legal moves, guards, verdicts, acceptance. Its state is the ledger. **Execution infrastructure** makes it happen: branches, worktrees, agents, tools, the git mechanics of integration and landing, checks, pushes. It has no state of its own; what it did is visible in git. On the wrong side today [relayed E2]: approval stamps probed inside the recorder; the run cursor; the consolidation run record holding `done` bookkeeping; `shell_pid` in task files; topology and placement in the write contract.

## 9. Responsibilities

| Owner | Holds |
|---|---|
| **Events** | envelope and registry; storage; append with an expected stream version; idempotence; sequence; the generic interpreter for ledger-pure guards; existence of named commits; attachments; the fold and the read API; upcasting; repair; redaction |
| **Mission coordination layer (core)** | the work-package lifecycle definition; the operations; git-observable guards and observation of landing and integration; finalize as the one bridge from planning intent to events; `decide`; `sync` (fetch, replay, push); the acceptance listing |
| **Execution infrastructure (core, separate)** | workspaces, dispatch, tool surfaces, running and reporting checks, git mechanics, telemetry |
| **Charter** | mission-type content: steps, guards per step, named checks, who may report them; compiling `type.lock.yaml` |
| **Nobody yet** | the identity model; the join at `sync` (core drives, Events judges: recommended); the schema of the lifecycle definition; serving planning artefacts at one revision to readers without the CLI; compaction; the telemetry store |

## 10. Hard cases

| Case | Rule | Status |
|---|---|---|
| Concurrent writers, one clone | one service per git common directory; compare-and-swap; the stream version decides between retry and re-judge | checked: 120 appends by six processes, none lost [relayed E2, executed] |
| Concurrent writers, several clones | the loser of a push fetches and replays its local-only events as commands; one no longer legal is recorded as rejected-on-join, never dropped | mechanical replay checked; judging not built (`07` P9) |
| **A provisional event has already moved a branch** (CH2 4.4 a) | integration is observed, not recorded: an approved commit is integrated when it is an ancestor of the Mission tip. If an approval is rejected on join, its integration is found from git as the unshared commit whose second parent is the commit the rejected event names [executed: X4], and is listed at `accept` among the unreviewed commits (`04` F1 point 4 already lists it). No run record is needed to find it. **Limit:** after a revert the commit is still an ancestor although its content is gone [executed: X4]; "integrated" therefore means approved in the ledger and an ancestor, and the listing carries the rest | workable for detection. Whether an unshared approval may integrate at all is the architect's (D3 with D2) |
| **Interrupted operation that moves a ref** (CH2 4.4 b) | no intent events. In the target each such operation moves one ref by one compare-and-swap, and its outcome is observed. An interruption leaves the ref moved or not; a foreign move makes the swap refuse with nothing half done [executed: X5]; the operation is re-run from a fresh observation | holds only while landing is a single ref update. Today's landing moves several refs and needs its run record; that is the current implementation, removed by `07` T9, not a property of the target. Cleanup after landing is idempotent and derivable. Medium confidence; settled by building T9 |
| Evidence event without its commit | git first, then the event; the writer refuses a named commit that does not exist | rule |
| Replay, idempotence, a damaged ledger, schema evolution, redaction, clock skew | as E2 section 8: the event id is the key; whole-blob commits; upcast on read; no clock orders anything | rules, unchanged |
| A named commit is rebased or never pushed | ancestry is the test; a rebased work package is reviewed again. `mission.accepted` pins the accepted commit as a second parent of its ledger commit [relayed E2, executed] | the pin makes the commit undeletable without redaction; architect's call |
| Squash landing against "ancestry is the test" (CH2 minor) | Rule L: absorption at `T` | checked: X1 |
| Legacy logs | read through an upcaster in the order of today's reducer, which is the order their state was judged in. A strict writer does not continue a discontinuous stream: the first write to an old Mission appends a `stream.adopted` baseline holding the folded state, and judges from there. An approval with no stamp authorises no landing after adoption (CH2 N09) | proposed; strict replay of the 268 logs is a safe experiment |
| Ledger against the checked-out revision | state is "as of the ledger tip"; artefacts are read from git objects at the Mission tip; a checkout behind is reported | rule |

## 11. Transition

E2's steps E-1 to E-6 stand, with these changes.

| Step | Change against E2 | Transitional arrangement and its end |
|---|---|---|
| E-1 | none | export command for outside readers of `status.json`; one release candidate |
| E-2 | the vocabulary is disposed of first (section 3); no `mission.landed` | the `meta.json` fields are written **from** the event, never beside it; ends at E-3 |
| E-3 | landing is read by Rule L | none |
| E-4 | the identity model precedes it | core's Python interpreter; ends at E-5 |
| E-5 | its storage waits for the decision of section 5 | old-format Missions through the upcaster and `stream.adopted`; ends at `07` T11 |
| E-6 | no intent events | Python and declarative guards side by side; one release candidate |

E-1 to E-3, Rule L and Rule D's inline form do not depend on the open decision of section 5. `07` T7 and T8 merge, as E2 says.

## 12. What remains open

| # | Open | Kind | What decides |
|---|---|---|---|
| 1 | Ledger ref (B) or record on the Mission branch (D); with it D1, D2 and the fork answer F-i, F-ii or F-iii | **decision**, informed by one probe | the `sync` probe of section 5 in three settings |
| 2 | May an unshared approval integrate work into the Mission branch | decision (D3 with D2) | whether offline approval is a need |
| 3 | The identity model: principal and agent on every event; who may report a check; whether a second direct client of the write service is in contract | decision; precedes E-4 and deliverable 12's S6 | |
| 4 | `mission_number`: retire, or derive from landing order | decision; touches display and documents | |
| 5 | The acceptance pin | decision | whether undeletable accepted commits are acceptable |
| 6 | Join by replay with judging; cost of the search for `T`; whole-blob appends on long streams; strict replay of legacy logs; coverage of the closed guard set | experiments, safe in disposable clones | |
| 7 | The write service required for every write (R22 says yes; the cost is a native process and a refusal when it is absent) | confirmation | |

What would change the recommendation: a documented journey that needs operational state readable in a working tree without a tool; forks as the normal way of working, which favours (D) or F-ii; mission types whose guards no closed kind and no reported check can express.
