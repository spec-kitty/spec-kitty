---
doc_status: draft
updated: '2026-11-28'
---

# 13. Event-sourced Mission state and the coordination model

Consolidator K6, profile `architect-alphonso` (its verb "decide" yields to the envelope: this file recommends). Inputs: E1, E2 (`state/`), the challenge CH2 (`challenge/`), the first edition (`04`, `07`, `09`). `EV:` is `spec-kitty-events`, `ORC:` is `spec-kitty-orchestrator`; other references are to core at head `48e0e58cf0`, whose `src`, `packs` and `tests` equal the inputs' head [executed: `git diff --stat 17a511ad83 HEAD -- src packs tests`, empty]. Tags: [read], [executed], [inferred], [relayed X] (checked by input X). My experiments X1 to X5: `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-K6/` (`tools/x.sh`, `out2.txt`), git 2.43.0.

## 1. Conclusion

1. **Feasible, in two unequal parts.** For work packages the ledger is already the authority and is sufficient. For everything at Mission level the ledger holds nothing that is read; that part needs new events and a move of authority.
2. **One correction makes the design hold together: git facts are observed, never recorded as state.** Whether accepted work is in the target ("landed") and whether an approved commit is in the Mission branch ("integrated") are derived from git. The ledger records decisions: verdicts, acceptance, cancellation. Checked against a forge landing in three modes [executed: X1]. It closes "landed has two sources", and removes E2's intent events, its `mission.landed` and the per-work-package `done` write.
3. **The relation between the ledger and the Mission ref is not settled.** One ledger ref per repository, written only by the Events write service, leaves one authority where participants can push that ref. It does not cover a fork, and a forge rule or an agent sandbox may refuse the push. Section 5 gives the answer per case, the named alternative and the decision that remains.
4. **The lifecycle documents leave the code-carrying branch.** Review feedback, both matrices and the retrospective become attachments in the ledger's tree, written in the same commit as the event that names them [executed: X3]. This changes E2's four-category table.
5. **The state machines stay as concepts (R24)**: two lifecycles as data, one generic interpreter at the writer. Guards fall into three classes, not two; the third is only as strong as an identity model that does not exist yet.
6. **The vocabulary needs dispositions before additions** (section 3).

Confidence: high on 1 and 4; medium-high on 2 (checked mechanically, not built); medium on 5; point 3 is open.

## 2. What the ledger holds today

Figures are [relayed E1], from core's own corpus (skewed to one mission type; R5, R15): they locate problems and rank no need.

| Class | Fields |
|---|---|
| In the ledger, and read from it | work-package lane history, claim, verdict, approval stamp, force, subtask completion, the work-package window, Mission reopened, decision points (some also copied to `status.json` and frontmatter) |
| In the ledger and elsewhere; **the other copy is read** | Mission identity, type, name, target (`meta.json`); work-package existence and title (task files); planned dependencies (frontmatter); landing (`meta.json` `merged_at`) |
| Only outside the ledger | topology and settlement; `mission_number`; acceptance; discard; retention; step position of `next`; research gate facts; lane membership; workspace binding; review lock; the consolidation run journal; six `refs/spec-kitty/*` namespaces; Op records |

**The reconstruction experiment.**

| Result | Meaning |
|---|---|
| Lanes rebuilt from the log alone: 816 of 817 Missions agree; 148 of 817 committed `status.json` files are not what the log reduces to | the fold is sufficient; a committed projection drifts |
| `status.json` deleted: no lane, readiness or `next` answer changes. Log deleted, snapshot kept: every answer wrong, and the validator passes | the snapshot is disposable and never a fallback |
| Frontmatter runtime fields removed: no answer changed | legacy, removable now |
| `WPCreated.depends_on` differs from frontmatter for 105 of 2,338 work packages | the event copy is unread and stale |
| A completed `plan`-type Mission answers `not_started` in a clone of the same commit | step position is clone-local |
| 341 Missions are all `done` with no landing marker | "landed" already has two definitions |
| 268 logs hold a row whose `from_lane` is not the previous `to_lane`; 798 of 3,705 approvals carry a commit stamp | legacy history is not a chain a strict writer accepts |

### E2's statements that depended on E1

| E2 statement | E1 and the challenge found | Reconciled |
|---|---|---|
| "No type for acceptance, landing, an override, a check result, or a step completion" | Acceptance and landing: absent. Seven step and end-of-Mission kinds exist, unwritten or unread (`run.step.*`, `run.completed`, `mission.completed`, `mission.closed`, `mission.cancelled`, `mission.phase.entered`) [executed: listing of `EV:src/spec_kitty_events/producer_contract/registry.json`, 36 types]. Override is a `force` flag on 4,256 lane rows | **Narrowed.** Two kinds are missing, not five; the rest need a disposition |
| "The other fields are not in the ledger today" | Confirmed; the creation-time copies in the ledger are unread and stale | Stands |
| "Whether any state exists only in git refs"; "whether Op records are read as state" | Six `refs/spec-kitty/*` namespaces; Op records are read by the invocation commands only | Execution infrastructure and telemetry; neither is an authority |
| "If E1 finds state no event can carry, the verdict narrows" | None that no event can carry. One that no event **should** carry: landing | Stands, with that exception |

## 3. The vocabulary

**Sufficient for work packages; insufficient and disordered for Missions.** Core writes four row shapes into one file, with two aggregate keys for one Mission in 551 of 856 logs [relayed E1]. Target: one envelope, one stream per Mission keyed on `mission_id`, append order.

### Disposition of every existing kind

| Existing kind | Today | Disposition |
|---|---|---|
| `lane.transitioned` (flat row) | written, read | **Keep** as the work-package transition, under the envelope; `force` leaves it |
| `wp.innerstate.changed` | written, read | **Split**: subtask completion and binding stay; notes and `shell_pid` are telemetry |
| `mission.created`, `wp.created` | written, unread | **Keep, make authoritative** |
| `mission.specify/plan/tasks.started/completed` (6) | written, unread; absent for 338 to 471 Missions that have the artefact | **Retire**: named for one type's steps |
| `run.step.issued`, `run.step.autocompleted` | registered; core writes a clone-local journal instead | **Reuse as the step events**, in place of E2's new `mission.step.completed` |
| `run.started`, `run.completed`, `mission.started`, `mission.phase.entered`, `mission.completed`, `wp.review.rolledback` | registered, unwritten | **Retire**: each is a fold, or unused |
| `run.decision.*` (5), `decision.opened`, `decision.resolved` | two families for one concept | **Keep `decision.*`**, fold the other in |
| `mission.closed`, `mission.cancelled`; `mission.reopened`, `mission.followup.recorded` | first two unwritten (discard is a `meta.json` marker); last two written, read | **Keep**; discard is `cancelled` |
| `wp.reviewer.selfapproved` | written, read | **Keep and use**: a self-approval is not an independent verdict (section 7) |
| `retrospective.*` (3) | own flat shape | Keep under the envelope; the document is an attachment |
| `project.initialized`; `run.significance.evaluated`, `harness.observed`, `work.observed` | separate file; observation vocabulary | Repository stream; outside Mission state |
| `MissionNextInvoked`; `source_documented`, `gate_passed` (second log) | written; two read by research guards | Telemetry; `check.reported` |

**Additions:** `mission.accepted` (actor, commit, mode, the commit ids listed as unreviewed); `mission.retargeted`; `mission.amended`; `wp.plan.revised`; `wp.override.recorded`; `check.reported`; `evidence.recorded` (section 6); `stream.adopted` (section 10); `ledger.redacted`. **Not added:** `mission.landed`, `mission.step.completed`, intent pairs.

### Facts the challenge found without a home

| Fact | Home |
|---|---|
| Landing | observed from git (section 5); no event |
| Retarget; rename and purpose edit | `mission.retargeted`, `mission.amended`; the `meta.json` copy stops being read |
| Dependencies or the work-package set changed after finalize | `wp.plan.revised`; a started work package is not withdrawn without an override. Frontmatter stays intent. **Finalize and re-finalize are the only operations that turn it into events**; a difference reads as "plan edited, not finalized" on every read |
| `mission_number` | cannot be allocated when a forge lands the Mission with no tool run. **Retire as stored state**, or derive a display number from the order of landing commits |
| Discard; legacy order; feedback reachability | `mission.cancelled`; section 10; section 6 |

## 4. The four categories, with every store placed

| Category | Owner | Store | Rule |
|---|---|---|---|
| **Immutable event history** | Events | the ledger: streams **and attachments** | append only; one writer; rewritten only by redaction |
| **Derived operational state** | Events (fold); core (queries, observation of git) | memory; an optional untracked cache | a pure function of the history **and of git objects**; never committed |
| **Versioned planning artefacts** | authors, through coordination operations | git, on the Mission branch | intent only; written before the operation that consumes them |
| **Transient execution telemetry** | execution infrastructure | untracked local files | no state derives from it; no guard reads it |

Changes against E2 are in bold.

| Store today | Category or fate |
|---|---|
| `meta.json` | identity, type, creation-time policy: planning artefact, echoed in `mission.created`. Target after a retarget, acceptance, discard, `status_phase`, settlement: events. `merged_at`, `merged_commit`: **derived from git** |
| `status.events.jsonl`, `decisions.events.jsonl` | history, in the Mission stream |
| `status.json`, `.kittify/derived/*/lifecycle.json`, `decisions/index.json`, the `tasks.md` status block | projections; not committed |
| `mission-events.jsonl`, `.kittify/canonical-events.jsonl` | retire |
| Run state under `.kittify/runtime` | cursor and index retire; journal is telemetry; the frozen template is a planning artefact (`type.lock.yaml`) |
| `lanes.json` | retires with execution lanes; otherwise computed execution configuration |
| Work-package frontmatter; `tasks.md`, `wps.yaml` | definition fields: planning artefact. Runtime fields: retire |
| `review-cycle-N.md` | **history: attachment of the verdict event** (E2: planning artefact) |
| `acceptance-matrix.json`, `issue-matrix.json` | **history: attachments named by `mission.accepted`** (E2: planning artefacts) |
| `retrospective.yaml` | **history: attachment of `retrospective.captured`**; it is written after landing, when no Mission branch exists |
| `baseline-tests.json`; `review-lock.json`; `.kittify/workspaces/*.json` | telemetry; retire (a claim is an event; workspaces derive from `git worktree list`) |
| Consolidation `state.json` | **retire with no successor** (E2: intent events); section 10 |
| `kitty-ops/*.jsonl` | opened and closed: history. Traces: telemetry |
| `refs/spec-kitty/*`, locks | execution infrastructure |

## 5. The ledger and the Mission ref

### The options

| | (B) the Events write service writes one ledger ref per repository | (C) service-owned store, the ref an export | (D) tracked file on the Mission branch |
|---|---|---|---|
| Authority | the ref | the service's store | the file at the Mission tip, then in the target tree |
| Fits R22 | yes (`EV:docs/adr/0007-*`, Accepted [read]) | yes, as a later deployment | the service can be the writer |
| Travels with a pull request | no | no | **yes** |
| Bookkeeping commits on the code branch | none | none | **one per event** |
| Needs a push nobody makes by default | yes | n/a | no |

E2's option (A), a Python writer in process, is excluded by R22.

E2 recommends (B) and states "the Mission ref is the ledger". The challenge shows two gaps. They have different answers.

### Gap 1: "landed" has two sources. Answer: observe it. Checked.

**Rule L.** A Mission is landed when a commit `T` reachable from the target tip contains the accepted commit `A` named by the newest `mission.accepted`. "Contains" is ancestry; where the landing rewrote history it is absorption: merging `A` into `T` changes nothing (`git merge-tree --write-tree T A` equals the tree of `T`). The ledger never asserts landing. A work package is `done` when it is approved in a landed Mission.

[executed: X1] A Mission branch landed in a plain clone, with no tool, in three forge modes, with unrelated work on the target in between:

| Forge mode | `A` ancestor of the target | Absorbed at `T` | Later, after another edit of the same line |
|---|---|---|---|
| merge commit | yes | yes | ancestry still yes |
| squash | no | yes | absorbed at the **tip**: no. Witness `(A, T)`: `T` is an ancestor and `A` is absorbed at `T`: yes |
| rebase | no | yes | as squash |

For squash and rebase the observation must be anchored to `T`. A **witness** `(A, T)` may be cached as an event; it counts only when re-verified, and both commits are immutable, so any reader can re-verify it. A false witness (`T` before the landing) fails [executed]. E2 states this rule and does not apply it: re-observable facts are observed, not recorded.

Limits: absorption is identity of content, not provenance; an empty change is absorbed everywhere [executed]; finding `T` is a search along the target's first-parent history, its cost unmeasured; a landed Mission later reverted stays landed. A forge landing of a tip nobody accepted reads "in the target, not accepted": reported, not refused. Core has this shape for one case: `accept --mode pr --merge-commit <sha>` (`CLAUDE.md` [read]).

**Rule L is recommended under every option, (D) included.** Confidence medium-high.

### Gap 2: the ledger does not travel with the work. Not closed.

**Rule A.** Each repository has one authority: its own ledger ref. A fork's ledger stands to it as a clone's unshared suffix does: provisional until joined by replay.

| Flow | With (B), Rule L and Rule A | Status |
|---|---|---|
| One remote; participants may push `spec-kitty/record` | `sync` pushes the ledger with the Mission branch (`--atomic` [relayed E2, executed]); a forge landing is observed | **one authority, if the push is allowed**. A forge rule on every branch, or agent credentials limited to one branch prefix, refuse it [inferred]. Not measured |
| The same, push refused | events stay local; `accept` refuses while the ledger is unshared (`04` F2) | unusable in that setting |
| Fork; the contributor cannot push upstream | upstream has the code and no record | three answers below |

| Fork answer | Mechanism | Checked | Cost |
|---|---|---|---|
| **F-i. Import by replay** | a maintainer runs `sync` with the fork as source: fetch its ledger ref, replay the Mission's rows on the upstream tip through the writer, push | mechanically [executed: X2]: three rows imported; a second import imports none (event id); the two ledger histories share no commit; upstream alone then derives accepted and landed. Judging on replay is not built | a maintainer act; the fork must exist; the same unbuilt join as `07` P9 |
| **F-ii. A sealed copy travels in the branch** | before acceptance the tool commits the stream once as a file in the Mission directory, labelled a copy; upstream imports from its tree | not built. Tree content survives every forge mode. It cannot hold the acceptance that names its own commit | one tool-authored commit on the code branch; a file never to be read in place as state |
| **F-iii. Not supported in 4.0** | upstream reads "in the target, no record" | follows from Rule L | external contributors' Missions leave no record upstream |

**The named alternative is (D)**, the first edition's D1 option (b). It closes Gap 2 and needs no push decision. It reopens what the first edition's rule R-a removed: a Mission tip that moves on every event, a definition of bookkeeping paths at acceptance, a checked-out branch that lags its own head, and a join of the file between clones by git, which is today's merge-driver arrangement.

**Recommendation, and what decides.** (B) with Rules L and A, F-iii as the floor and F-i as the fork mechanism, on one condition I cannot establish from code: that the ledger ref can be pushed where the product is meant to run. One probe decides: `sync` against a remote with a rule on every branch, from an agent sandbox with restricted credentials, and against a fork. If the push fails in ordinary settings, (B) cannot share state in the repository's own way of working, and (D) with Rule L is the coherent choice. **D1 and D2 stay open, as one decision.** Deliverable 14 must not treat "the Mission ref is the ledger" as settled.

E2's dual write (E-2) names no winner on a crash between the two writes: the event wins, and the `meta.json` field is written from it.

## 6. Lifecycle documents: attachments

The challenge is right. These four documents are written by lifecycle operations after work is submitted. On the Mission branch each write is a commit on the branch that carries code; core routes review-cycle evidence to the coordination branch today for that reason (`CLAUDE.md`, #7861 [read]).

**Rule D.** A document written **by** a lifecycle operation is an attachment of the event that operation records, stored in the ledger's tree at `missions/<mission_id>/attachments/<event_id>-<name>`, in the same commit as the event. A document written by an author **before** an operation and consumed by it (specification, plan, task files) is a planning artefact; an event that depends on one names its commit.

[executed: X3] One commit on the ledger ref added the row and the attachment; the Mission branch tip did not move and the working tree stayed clean. After the Mission branch was deleted and `git gc --prune=now` run, the attachment was present, and a blob named only by id in a row was gone. A fresh clone read the attachment from the ledger ref.

Named alternative: the text inline in the payload; it enlarges the stream blob, which is rewritten whole on each append [relayed E2]. Recommended: inline under a size limit, attachment above it.

Costs: feedback is no longer a file in the implementer's worktree, so prompts that name `review-cycle-N.md` call a read command; it becomes permanent history, removable only by redaction. Under option (D) there is no ledger tree, and the documents return to the code branch with the record.

## 7. The state machines (R24)

A lifecycle event is produced only by a transition of an explicit machine.

| Machine | Definition | Owner of the definition |
|---|---|---|
| Work-package lifecycle | one for all mission types: states, edges, guards per edge, required evidence | Mission coordination layer (core), as **data** |
| Mission lifecycle | steps and their order from the mission type, in `type.lock.yaml`; fixed outer states (created, accepted, cancelled, closed, reopened). **Landed is an observation, not a transition** | Charter compiles it from the pack |

The state names stay: `claimed`, `blocked`, `in_review` and the rest. The sentinels `genesis` and `uninitialized` go. Force becomes `wp.override.recorded`, so a forced approval is a different fact from a reviewed one. The first edition's "six states" (D5) is withdrawn: its argument was the cost of porting each state twice, which one definition removes [relayed E2; CH2 4.3 agrees].

**Current (historical duplication):** core `status/wp_state.py`; the Python package's table; Java `LaneMachine.java`, a hand port, with `DiskMissionFacts.java` reading task frontmatter [relayed E2, CH2 S-03]. **Target:** one definition, one interpreter in the write service, one corpus of (definition, stream, command, verdict) owned by Events.

**Three classes of guard.** E2 has two; the second hides two different things.

| Class | Examples | Who can verify | Rule |
|---|---|---|---|
| Ledger-pure | edge legality, continuity, dependency readiness, exclusive claim, independence of identities, evidence present | the writer | enforced at the writer; no door bypasses it |
| Git-observable | a named commit exists, changes owned files, is an ancestor of a tip | anyone holding the repository, at any time | computed inside the one core operation, never taken as a caller's flag; re-observed at `accept`. The writer, which runs in the repository, checks that a named commit exists |
| Reported | a check passed | nobody afterwards | `check.reported` is an assertion by an identity; the definition names who may report a check. Until identities are more than strings it is as weak as today's flag |

"No door and no second client can bypass them" is true of the first class only. For R23 the second and third classes live in one core operation that the programmatic API calls and cannot pre-empt (deliverable 12). A second client that writes to the service directly is outside the contract until an identity model exists.

**Independence needs identity first.** The one predicate (`src/specify_cli/status/models.py:411` [read]) compares `tool:model:profile`. The one external client sends one actor for a whole run (`ORC:src/spec_kitty_orchestrator/host/client.py:98-118` [read]) while it holds the implementing and reviewing agent ids separately (`ORC:.../loop.py:265` [read]). The event actor becomes two fields: the **principal** that delegates and the **agent** that acted. Independence compares agents; equal principals are allowed. A configured self-review (`ORC:.../config.py:79-80` [read]) is recorded as `wp.reviewer.selfapproved`: not refused, not counted as independent. Identities stay asserted: the guard catches mis-wiring, not a lying caller.

## 8. The generic engine; coordination and execution infrastructure

`decide(type lock, artefact index at the Mission tip, ledger projection, git observations)` returns the legal next actions per actor and stores nothing. Position is a fold of step events. Mission-specific progression is data: the table of Python guard functions keyed by four type names (`src/runtime/next/runtime_bridge_cores.py:859-864` [relayed E2]) is replaced by guard lists in the lock, drawn from E2's closed set of nine kinds, of which `check_passed` is the open one. An unknown kind fails when the type is compiled. Removing the `plan` entry alone fails 15 tests: the two present guard paths differ in message form [relayed CH2 X-01].

**Coordination** decides and records: legal moves, guards, verdicts, acceptance. Its state is the ledger. **Execution infrastructure** makes it happen: branches, worktrees, agents, tools, the git mechanics of integration and landing, checks, pushes. It has no state; what it did is visible in git. On the wrong side today [relayed E2]: approval stamps probed inside the recorder; the run cursor; the consolidation run record holding `done` bookkeeping; `shell_pid` in task files; topology and placement in the write contract.

## 9. Responsibilities

| Owner | Holds |
|---|---|
| **Events** | envelope and registry; storage; append with an expected stream version; idempotence; sequence; the generic interpreter for ledger-pure guards; existence of named commits; attachments; the fold and the read API; upcasting; repair; redaction |
| **Mission coordination layer (core)** | the work-package lifecycle definition; the operations; git-observable guards; observation of landing and integration; finalize as the one bridge from planning intent to events; `decide`; `sync`; the acceptance listing |
| **Charter** | mission-type content: steps, guards per step, named checks and who may report them; compiling `type.lock.yaml` |
| **Nobody yet** | the identity model; the join at `sync` (recommended: core drives, Events judges); the schema of the lifecycle definition; compaction; the telemetry store |

## 10. Hard cases

| Case | Rule | Status |
|---|---|---|
| Concurrent writers, several clones | the loser of a push fetches and replays its local-only events as commands; one no longer legal is recorded as rejected-on-join, never dropped | mechanical replay checked; judging not built (`07` P9) |
| **A provisional event has already moved a branch** (CH2 4.4 a) | integration is observed: an approved commit is integrated when it is an ancestor of the Mission tip. If an approval is rejected on join, its integration is found from git as the unshared commit whose second parent is the commit the rejected event names [executed: X4], and is listed at `accept` among the unreviewed commits (`04` F1 point 4). No run record is needed. **Limit:** after a revert the commit is still an ancestor though its content is gone [executed: X4]; "integrated" means approved in the ledger and an ancestor, and the listing carries the rest | detection is workable. Whether an unshared approval may integrate at all is the architect's (D3 with D2) |
| **Interrupted operation that moves a ref** (CH2 4.4 b) | no intent events. In the target each such operation moves one ref by one compare-and-swap and its outcome is observed. An interruption leaves the ref moved or not; a foreign move makes the swap refuse with nothing half done [executed: X5]; the operation is re-run from a fresh observation | holds only while landing is one ref update. Today's landing moves several refs and needs its run record: current implementation, removed by `07` T9. Medium confidence; settled by building T9 |
| A named commit is rebased or never pushed | ancestry is the test; a rebased work package is reviewed again. `mission.accepted` pins the accepted commit as a second parent of its ledger commit [relayed E2, executed] | the pin makes the commit undeletable without redaction: architect's call |
| Legacy logs | read through an upcaster in the order of today's reducer, the order their state was judged in. A strict writer does not continue a discontinuous stream: the first write to an old Mission appends `stream.adopted`, holding the folded state, and judges from there. An approval with no stamp authorises no landing after adoption (CH2 N09) | proposed; strict replay of the 268 logs is a safe experiment |
| Concurrent writers in one clone; evidence without its commit; ledger against the checked-out revision; replay, idempotence, damage, schema evolution, redaction, clock skew | as E2 section 8; in addition the writer refuses a named commit that does not exist | unchanged |

## 11. Transition

E2's steps E-1 to E-6 stand (E-1 unchanged), with these changes.

| Step | Change against E2 | Transitional arrangement and its end |
|---|---|---|
| E-2 | the vocabulary is disposed of first; no `mission.landed` | the `meta.json` fields are written **from** the event; ends at E-3 |
| E-3 | landing is read by Rule L | none |
| E-4 | the identity model precedes it | core's Python interpreter; ends at E-5 |
| E-5 | its storage waits for the decision of section 5 | old-format Missions through the upcaster and `stream.adopted`; ends at `07` T11 |
| E-6 | no intent events | Python and declarative guards side by side; one release candidate |

E-1 to E-3, Rule L and Rule D's inline form do not depend on the decision of section 5. `07` T7 and T8 merge, as E2 says.

## 12. What remains open

| # | Open | Kind |
|---|---|---|
| 1 | Ledger ref (B) or record on the Mission branch (D); with it D1, D2 and the fork answer | **decision**, informed by the `sync` probe of section 5 |
| 2 | May an unshared approval integrate work into the Mission branch | decision (D3 with D2) |
| 3 | The identity model: principal and agent on every event; who may report a check; whether a second direct client of the write service is in contract | decision; precedes E-4 and deliverable 12's S6 |
| 4 | `mission_number`: retire, or derive from landing order | decision |
| 5 | The acceptance pin | decision |
| 6 | Join by replay with judging; the cost of the search for `T`; whole-blob appends; strict replay of legacy logs; coverage of the closed guard set | safe experiments |

What would change the recommendation: a documented journey that needs state readable in a working tree without a tool; forks as the normal way of working (favours (D) or F-ii); mission types whose guards no closed kind and no reported check can express.
