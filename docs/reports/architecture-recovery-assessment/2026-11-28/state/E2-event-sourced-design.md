---
doc_status: draft
updated: '2026-11-28'
---

# E2: event-sourced Mission state, the target

Assessor E2, profile `architect-alphonso`; its verb "decide" yields to the envelope: this file recommends. `Mx §n` is `A/mechanisms/Mx.md`; `04`, `07`, `09` are first-edition deliverables. `EV:` is `/home/user/spec-kitty-events`; other references are to core at head. Tags: [read], [executed], [inferred], [relayed] (checked by the named input, not by me). **(E1)** marks a statement that depends on part E1's inventory. Experiments: `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-E2/` (`append.sh`), git 2.43.0. The Java was read, not built.

## 1. Conclusion

1. **Fully event-derived operational state is feasible.** It needs four things that are absent today: a complete vocabulary, one order, one stream key, and one write path that validates before it records. None needs new technology.
2. **The Mission ref is the ledger, not a record beside it.** The authoritative ledger of a repository is the content of one git ref. The Events write service is its only writer; git fetch and push are its transport; nothing else stores operational state. This is the accepted `EV:` ADR-0007, generalised from a coordination branch per Mission to one ledger ref per repository.
3. **The state machines are data owned by the Mission coordination layer; the writer enforces them.** Events interprets a lifecycle definition and never names a state. Today the write service holds a hand port of core's machine and parses core's task files: incomplete extraction, to be corrected without removing the service.
4. **Wall-clock ordering ends.** Order is append order on the ref. An event is provisional until it is shared; a shared prefix is final.
5. **The first edition's D4 default (a Python writer in process) is withdrawn** under R22. D5 ("six states") is withdrawn as posed; three smaller rulings replace it.
6. **Roadmap:** T7 and T8 merge. Guards are not moved into the Python package and then moved again.

Confidence: high on points 1, 2 and 4; medium on 3 and on the join rule between clones (not built, `07` P9).

## 2. Feasibility and consequences

### What it requires

| Requirement | Today | Target |
|---|---|---|
| **Vocabulary** | The registry has 36 types [executed: listing of `EV:src/spec_kitty_events/producer_contract/registry.json`]. It covers lane transitions, Mission creation, phase events, decisions, retrospective and run steps. It has no type for acceptance, landing, an override, a check result, or a step completion with evidence. **(E1)** | Every operational fact has a type. Additions: `mission.accepted`, `mission.landed`, `mission.step.completed`, `wp.override.recorded`, `check.reported`, and intent pairs for git operations (section 8). `wp.created` already carries `depends_on` [executed: schema listing]; it is written at finalize |
| **Ordering** | Writer wall clock, then id, with an approved-departure lift (`CLAUDE.md`, Status Model; M4 §5.4 [relayed]) | Append order per stream. The writer assigns a sequence and writes it as `lamportclock`, which the write envelope already requires (`EV:…/producer_contract/envelope.schema.json` [executed]). `time` is an attribute, never an ordering input |
| **Identity** | `aggregate_id` is the `mission_id` in one row and the slug in the next (M3 §5.3 [relayed]) | Stream key is `mission_id`. Subject is the work-package id. Event id is caller-supplied and is the idempotency key |
| **Write path** | Validate, append, then materialise and mirror (`src/specify_cli/status/transition_pipeline.py:442`, `status/emit.py:856-872` [read]); the rule set depends on the door (M3 §5.7 [relayed]) | One path: fold the stream at version `v`, judge, append expecting `v`. Never record and then judge |

### What becomes a disposable projection

`status.json`; `.kittify/derived/<slug>/lifecycle.json`; the operational fields of `meta.json` (acceptance, `merged_at`, `status_phase`, topology settlement); runtime fields in work-package frontmatter; the run cursor and run index; the board and progress views. The reconnaissance rebuilt lane state for 12 of 12 sampled Missions (W `hypothesis-assessment.md:330` [relayed]); the other fields are not in the ledger today **(E1)**.

### What readers lose and get

| Reader | Loses | Gets |
|---|---|---|
| A person in a checkout | `status.json` and the event file in the working tree | `spec-kitty status`; `git show spec-kitty/record:missions/<id>.jsonl` |
| `fleet-kitty`, `spec-kitty-planning`, the hosted dossier (`04` §12 [relayed]) | file paths and row shapes | the read service, or the ref; one envelope |
| A forge viewer | status files on the Mission branch | a branch `spec-kitty/record` holding JSONL |

## 3. The four categories

| Category | Owner | Store | Lifetime | Rule |
|---|---|---|---|---|
| **Immutable event history** | Events | the ledger ref | permanent | append only; one writer; one envelope; never rewritten except by the redaction procedure (section 8) |
| **Derived operational state** | Events (fold); core (queries on it) | memory; an optional untracked cache | disposable | a pure function of the history; never authoritative; never committed |
| **Versioned planning artefacts** | authors, through coordination verbs | git, on the Mission branch | with the code | intent only; hold no state; an event that depends on one names its blob id |
| **Transient execution telemetry** | execution infrastructure | untracked local files | bounded retention | outside the ledger's guarantees; nothing derives state from it; no guard reads it |

### M3's seventeen stores

| # | Store | Category or fate |
|---|---|---|
| 1 | `meta.json` | **Split.** Identity, type, target: planning artefact, echoed in `mission.created`. Acceptance, landing, `status_phase`, settlement: events; the fields retire |
| 2 | `status.events.jsonl` | History; moves to the ref under one envelope |
| 3 | `status.json` | Projection; not committed |
| 4 | `mission-events.jsonl` | Retire; its one fact becomes telemetry |
| 5 | `decisions.events.jsonl` | History, in the Mission stream (`decision.opened`, `decision.resolved` exist) |
| 6 | Run state under `.kittify/runtime` | Cursor and index: retire (position is a fold). Run journal: telemetry. Frozen template: planning artefact (`type.lock.yaml`) |
| 7 | `lanes.json` | Retire with execution lanes (`04`). If lanes survive, it is execution configuration computed at finalize, a planning artefact |
| 8 | Work-package frontmatter | Definition fields: planning artefact. Runtime fields (`lane`, `shell_pid`, `reviewed_by`): retire |
| 9 | `tasks.md`, `wps.yaml` | Planning artefact; one manifest |
| 10 | `review-cycle-N.md`; `baseline-tests.json`; `review-lock.json` | Feedback text: planning artefact, named by the verdict event by blob id. Baseline: telemetry. Lock: retire (a claim is an event) |
| 11 | `acceptance-matrix.json`, `issue-matrix.json` | Planning artefacts (evidence documents), named by `mission.accepted` by digest |
| 12 | `.kittify/workspaces/*.json` | Retire as a store; derive from `git worktree list` and the branch name |
| 13 | Consolidation `state.json` | Retire: in-progress operations are intent events (section 8) |
| 14 | `derived/<slug>/lifecycle.json` | Projection |
| 15 | `kitty-ops/*.jsonl` | Op opened and closed, actor, profile, outcome: history, in a repository stream. Traces and durations: telemetry |
| 16 | `canonical-events.jsonl` | Retire; `project.initialized` goes to the repository stream |
| 17 | `retrospective.yaml` | Planning artefact (a deliverable), announced by `retrospective.captured` |

Lane-tip and auto-rebase refs (M3 §4 [relayed]) are execution infrastructure.

## 4. The ledger and the Mission ref

### The statement

> The authoritative ledger of a repository is the tree at `refs/heads/spec-kitty/record` in that repository. It holds `missions/<mission_id>.jsonl`, one stream per Mission, and `repository.jsonl`. The Events write service is the only writer. Each unit of work is one commit built from git objects and published by a compare-and-swap of the ref. No checkout holds the ref.

Where a shared remote exists, the remote ref gives the shared order. A clone's local suffix is provisional until pushed.

### Options

| | (A) File on the ref, written by the Events library in process | (B) Events service writes; the ref is its durable, shareable store | (C) Service-owned store; the ref is an export |
|---|---|---|---|
| Authority | the ref | the ref | the service's store |
| Offline | works | works; the service is local | reads only, from the export |
| Fresh clone | fetch gives the ledger | the same | needs the store, or a stale export |
| Several clones | fetch, replay, push | the same | the service arbitrates; needs a network |
| Service absent | not applicable | reads work from git objects; writes refuse with a named code (core ADR `2026-10-22-1` D-5 [read]) | nothing authoritative is reachable |
| One authority? | yes | yes | only if the ref is never read as truth |
| Fits R22 | no: a Python writer beside the service | yes: ADR-0007, ADR-0008 | yes, as a later alternate deployment (same ADR, D-6) |

**Recommended: (B).** The events repository already accepted it for coordination Missions: a commit built from objects and published by `update-ref <new> <old>` (`EV:docs/adr/0007-…-by-ref.md` D-1 [read]); the read service reads the blob at the ref tip (`EV:docs/adr/0008-…` D-1 [read]). The target changes two things. The destination is one ledger ref, not a per-Mission coordination branch that also carries artefacts. And it serves every Mission, so `checkout_append`, `WriteSurface` and the placement checks (`EV:contracts/mission-write/schemas/WriteSurface.yaml` [read]) retire.

(C) stays possible behind the storage port; it then **replaces** the ref as authority for that deployment.

### Checked by experiment [executed]

- **Concurrent writers, one clone.** Six processes, 20 appends each, compare-and-swap with blind retry: 120 distinct rows, 120 commits, per-writer order kept, clean working tree, 440 retries. Correctness holds without a lock; a serialising writer saves cost.
- **Plain `git push` does not push the ref.** A fresh clone receives it as `origin/spec-kitty/record`; a ref outside `refs/heads/` is not cloned.
- **`git push --atomic`** of ledger and work-package branch moves both or neither; without it the branch arrived and the ledger was refused.

### The optimistic token

ADR-0007 D-3 refuses any lost compare-and-swap, because the caller has not seen the new tip. With one ref for all Missions that is too coarse. The expected version is the **stream's** row count. If the ref moved but the Mission's blob did not, the service rebuilds the commit on the new tip. If the stream moved, it re-judges or refuses. This changes an accepted record, before `mission-write` 1.0.

### Decisions revisited

| Id | Verdict | Why |
|---|---|---|
| D1 record leaves the target tree | **Stands, sharpened** | The ref is the ledger's storage. "Record" and "ledger" are one thing |
| D2 the tool pushes | **Stands** | Sharing the ledger is still a push nobody makes by default. Push stays in core's `sync`; the service never contacts a network |
| D4 the record writer | **Changes** | R22 and core ADR `2026-10-22-1` D-1 settle the writer: the service. What remains open is new: where the machine definition lives (section 5) and when the Python appenders end (section 10). The cost stays the architect's: a native process on writes, and refusal when neither binary nor JDK is present |
| D16 granularity | **Stands, refined** | One ref per repository; contention is handled by the per-stream token. `07` P1 still measures refused pushes |
| D19 committed bundle | **Stands, grows** | `type.lock.yaml` must carry the Mission lifecycle definition and its guard list, since the engine interprets only that |
| D21 produce seam | **Disappears as a decision** | Core ADR `2026-10-13-2` D-2 (Accepted [read]) already makes the ledger the publication seam. Removal becomes a sequencing step after the read service reads the ref. The registrants' owner is still asked (`07` P10) |
| D5 six states | **Withdrawn as posed** | Section 5 |

## 5. State machines and events

### The rule

A lifecycle event is produced only by a transition of an explicit machine. There are two machines.

- **Work-package lifecycle.** One definition for all mission types.
- **Mission lifecycle.** Steps and their order come from the mission type, as data in `type.lock.yaml`; the outer states (created, accepted, landed, canceled, reopened) are fixed.

### Who owns what

| Concern | Owner | Form |
|---|---|---|
| Ledger, envelope, sequence, idempotence, integrity | Events | code |
| Lifecycle definition: states, edges, guards per edge, required evidence | Mission coordination layer (work package); Charter compiles the Mission one from the pack | **data** |
| Enforcement at the write | Events | one generic interpreter of that data |
| Facts outside the ledger | coordination, with execution infrastructure | evaluated before the write; recorded as evidence |

Guards fall into two classes.

- **Ledger-pure.** Edge legality, `from` continuity, dependency readiness, exclusive claim, reviewer differs from implementer, required evidence present and well formed. Each is computable from the stream and the definition. The writer enforces them, so no door and no second client can bypass them.
- **Fact guards.** A commit exists, a file is present, a check passed. Coordination evaluates them and records what it observed (commit, tree, artefact blob). The writer checks presence and shape only. Re-observable facts are re-checked at `accept` and `land`, so no later reader re-interprets history.

**Order.** Command, fold at version `v`, ledger-pure guards, evidence present, append expecting `v`, acknowledge after durability. The fold never judges: with one order, a work package's state is the target of its last transition. The read side needs no machine; the read service and the Python binding share one trivial, fixture-pinned fold.

### What this corrects

The write service holds `LaneMachine`, "the 11-lane, 29-edge machine ported from core's WPState.check_transition" (`EV:service/command-cli/…/domain/authority/LaneMachine.java:10` [read]), and reads dependencies and subtask rosters "from task frontmatter" (`…/adapter/out/mission/DiskMissionFacts.java:11` [read]). Core keeps `wp_state.py`; the Python package has a third table (M4 §5.2 [relayed]). The service is the intended writer (R22); its copy of the rule is historical duplication, kept equal by parity against a pinned core commit. One definition and one interpreter remove that parity estate. Dependencies arrive as `wp.created.depends_on`, so the service stops parsing core's files.

**Alternative.** Core validates everything; Events appends with an expected version and checks the envelope only. Cheaper, and the brief's split taken literally; it gives up enforcement for any client other than core. I recommend the interpreter at the writer; a ruling that no second writing client exists before 5.0 would change that. Core ADR `2026-10-22-1` open question 1 defaults to a "ported" machine in the service; this design keeps the service authoritative and makes the machine interpreted.

### "Six states" against R24

R24 keeps the lifecycle as a concept. Once the state set is content of one definition, its size is no longer an architectural cost; the first edition's argument was that every state is ported twice (M3 §8). Three rulings replace D5.

| Ruling | Recommendation |
|---|---|
| Sentinel states `genesis`, `uninitialized` | Remove. A work package exists when `wp.created` is in the stream; before that the Mission is "not finalized" |
| `done` | Keep the name, **derive** it: approved, in a Mission with `mission.landed`. No per-work-package write at landing, so the pending-bookkeeping preflight has no subject |
| Force | A separate `wp.override.recorded` event with actor and reason. A forced approval is then a different fact from a reviewed one |

`claimed`, `blocked` and the other names stay. A claim is an explicit, observable reservation, as R24 asks.

## 6. A generic engine

`decide(type lock, artefact index at the Mission tip, ledger projection)` returns the legal next actions per actor. It stores nothing.

- **No cursor.** A step is complete when `mission.step.completed` is in the stream; `next` appends it through the write path when the step's guards pass. Position is a fold. A fresh clone has it with the ledger; today a second clone has none (M3 §5.4 [relayed]). The transition stays observable and governed, which a function of files present would not be.
- **Step kinds:** `once`, `per-work-package`, `human-decision` (`04` §7).
- **No type names.** `_GUARD_TABLES` maps four type names to Python functions (`src/runtime/next/runtime_bridge_cores.py:859-864` [read]). It is replaced by guard lists in the lock.

### The closed guard set

| Kind | Reads | Present form |
|---|---|---|
| `artefact_present` | Mission tree | `_check_artifact_present` (`runtime_bridge_cores.py:552` [read]) |
| `artefact_valid` (schema, minimum rows, required section) | Mission tree | requirement-mapping and substantiveness checks (`:395`, `:468` [read]) |
| `ledger_count` (type, filter, minimum) | ledger | research's three `source_documented` events (`:576-587`), which have no producer today (M2 §5.4 [relayed]) |
| `work_items_in` (states, all or any) | ledger | work-package iteration guard (`:757` [read]) |
| `dependencies_satisfied` | ledger | `core/dependency_graph.py:35` [read] |
| `actors_independent` | ledger | review independence, in five places (M3 §6 [relayed]) |
| `commit_evidence` (exists, ancestor of, tree equals) | git | approval stamps; landing check |
| `decision_resolved` | ledger | decision points |
| `check_passed` (check id) | ledger | the pre-review gate in `tasks_move_task_gates.py` |

**Extension without editing core.** `check_passed` is the open kind. A mission type names a check; any executor (a pack skill, a script, CI) runs it and appends `check.reported` with the check id, verdict, subject and the commit it ran on. The engine never runs a tool; it requires the event. An unknown guard kind fails when the type is compiled.

## 7. Coordination and execution infrastructure

**Coordination** decides and records what should happen: legal moves, guards, verdicts, acceptance, the landing decision. **Execution infrastructure** makes it happen: branches, worktrees, agents, tools, merges, pushes, checks.

| On the wrong side today | Why | Target |
|---|---|---|
| `lane_head` and `wp_window` stamped into lifecycle rows by the status pipeline (`status/transition_pipeline.py:47-48`, `:181-205` [read]); ADR-0007 D-4 moves that probe into the service | an execution fact gathered inside the recorder | execution reports a commit; coordination records it as evidence |
| Topology, write surface and placement in the write contract | execution layout inside Events | one ledger ref; none of it |
| The write service parsing task frontmatter | Events reads planning artefacts | facts arrive as events |
| The run cursor, overridden from the board and from `meta.json` | state in execution storage | fold |
| Consolidation's run record and `done` bookkeeping | a git operation holding lifecycle state | intent events; `done` derived |
| `shell_pid` in work-package files | telemetry in a planning artefact | telemetry store |
| The read service serves artefacts and reads `meta.json` from a working tree while the ledger comes from a ref tip (ADR-0008 D-1 [read]) | two revisions in one answer | section 9, "nobody yet" |

## 8. Hard cases

| Case | Rule |
|---|---|
| **Concurrent writers, one clone** | One service per git common dir serialises. Under it, the compare-and-swap makes a lost update impossible [executed]. The stream version decides between retry and re-judge |
| **Concurrent writers, several clones** | Push is a compare-and-swap on the remote. The loser fetches and **replays** its local-only events as commands on the fetched tip. One no longer legal is recorded as a rejected-on-join event naming the original id; never dropped, never applied. Mechanical replay works [executed; `04` §5 F2 relayed]; re-judging is not built |
| **Interrupted between a git change and its event** | *Evidence events* (a submit naming a commit): git first, then the event; an interruption leaves no event and a retry is idempotent. *Operations that move a ref* (integration, landing): an intent event with the expected tips, the compare-and-swap, a completion event. Recovery reads ledger and ref: at the expected result, append the completion; at the old tip, retry or append an abort. No local run record |
| **Event without its git change** | Only an intent can be in that position, and it is an open operation, not a state |
| **Replay and idempotence** | The event id is the key. All rows present and identical: acknowledged as replayed. Partly present or different: `EVENT_ID_CONFLICT` (ADR-0007 D-2a [read]) |
| **Damaged or truncated ledger** | Each append is a whole blob in a commit, so a torn tail cannot occur as with a file append. A lost ref is restored from the reflog (ADR-0007 D-1 writes one) or a remote. An unparseable row refuses writes with a named code; repair is an explicit operator operation (the present `status-log-repairs` route) |
| **A named commit is rebased** | After a rebase the old commit is not an ancestor; the patch id is equal, the tree differs [executed]. Evidence records commit and tree. Ancestry is the test; a rebased work package is submitted and reviewed again. Patch-id equality is shown as a hint, never as proof |
| **A named commit is reverted** | The event stays true. The acceptance listing shows the revert as an unreviewed commit (`04` §5 F1) |
| **A named commit is never pushed, or its branch is deleted** | Unpinned, the commit was absent from the remote and gone locally after `gc` [executed]. Two rules. `sync` pushes the ledger and the Mission's branches with `--atomic`. `mission.accepted` **pins**: its ledger commit takes the accepted commit as a second parent; pushing the ledger alone then transferred that commit, and it survived branch deletion and `gc` [executed]. First-parent history stays the append order. A guard needing a missing commit refuses by name; state still reads |
| **Ledger against the checked-out revision** | The ledger is not versioned with the code; state is "as of the ledger tip". The engine reads artefacts from git objects at the Mission branch tip, not a working tree. A checkout behind that tip is reported |
| **Schema evolution** | Type names carry a major version; rows are never rewritten; Events upcasts on read (`EV:` ADR-0001); writers write the latest only. An unknown type is preserved and skipped |
| **Deletion and privacy** | Events carry actor handles and references, a short reason, no telemetry. Once shared, true deletion is impossible. Redaction is an operator procedure: rewrite the ref, record the prior tip in a `ledger.redacted` event, force-push. A pinned commit cannot be dropped without it: the price of the pin |
| **Clock skew** | No ordering input is a clock. The total-order contract (`EV:contracts/total-order.md`, proposed [read]) remains for old logs and multi-source ingest; with the sequence in `lamportclock` its key agrees with append order |

## 9. Responsibilities

| Owner | Holds |
|---|---|
| **Events** | Envelope and type registry. The storage port and its ref adapter. Append with expected version, idempotence, durability. Sequence. Integrity: schema, and the generic interpreter of a lifecycle definition for ledger-pure guards. The fold, the read API and the change stream. Upcasting of old rows. Repair |
| **Mission coordination layer (core)** | The work-package lifecycle definition. The operations (`start`, `submit`, `verdict`, `accept`, `land`, `next`). Fact guards and evidence. `decide`. Declaring work packages and dependencies as events at finalize. Intent and recovery of ref-moving operations. `sync`: fetch, replay, push. The acceptance listing |
| **Execution infrastructure (core, a separate component)** | Branches and worktrees. Agent dispatch. Tool surfaces. Running checks and reporting them. The git mechanics of integration and landing. Telemetry |
| **Charter** | Mission-type content: steps, guards per step, named checks. Compiling `type.lock.yaml`. Refusing an unknown guard kind at compile |
| **Nobody yet** | (1) The join at `sync`; I recommend core drives and Events judges. (2) Serving planning artefacts to non-CLI readers at one revision. (3) The schema and versioning of the lifecycle definition, between Events and Charter. (4) Actor identity; it is asserted everywhere. (5) Redaction. (6) Ledger compaction; each append rewrites the whole stream blob (ADR-0007, Negative). (7) The telemetry store and its retention |

## 10. Transition

Each transitional reader or dual write has an end.

| Step | Does | Transitional arrangement | End |
|---|---|---|---|
| **E-1** | Stop writing the frontmatter lane mirror, `mission-events.jsonl`, `canonical-events.jsonl`. Stop committing `status.json` | export command for outside readers of `status.json` | one release candidate |
| **E-2** | Complete the vocabulary in the Events registry. Core writes acceptance, landing, step completion and overrides as events | **dual write**: the `meta.json` fields and the run cursor are still written | E-3 |
| **E-3** | Every reader of an operational field reads the projection. A fitness check forbids reading those fields from documents | none; the dual write stops here | the same release |
| **E-4** | The work-package lifecycle as a definition document. Core's `wp_state.py` interprets it; the service's `LaneMachine` becomes the generic interpreter. A corpus of (definition, stream, command, verdict), owned by Events, holds them equal | core's Python interpreter | E-5 |
| **E-5** | The service is bound and writes the ledger ref for new Missions; the Python appenders are deleted in the same release (core ADR `2026-10-22-1` D-4: no file with two writers). `sync` and the per-stream token arrive with it | old-format Missions keep their file, read through Events' upcaster | `07` T11 |
| **E-6** | Stateless `decide`; guards as data; intent events for integration and landing | Python and declarative guards side by side | one release candidate (`04` §11) |

### Changes to roadmap steps T6 to T10

| Step | Change |
|---|---|
| **T6** | Loses "six states". Becomes: one envelope, one stream per Mission keyed on `mission_id`, sequence order, the complete vocabulary, sentinels removed, override as an event, `done` derived. Contains E-2 and E-3. `07` P8 (fold by append order) still gates it |
| **T7** | **Replaced.** Not "guards and fold behind `append` in the Python package". Becomes E-4: the definition as data, one interpreter. `07` P2 becomes a comparison of the Java guards with the definition, not with core |
| **T8** | **Merges with the service binding** (E-5). One step avoids finishing what exists only for the strangler: `checkout_append`, location verification, lock interoperation between Python and Java writers. D4 no longer gates it; the definition format does |
| **T9** | Adds evidence fingerprints, the acceptance pin, atomic push, and intent events in place of the consolidation run record |
| **T10** | "No stored cursor" stays; position is a fold of step events, not of files alone. The run journal becomes telemetry. Research's event-count guards get a producer |

## 11. What depends on E1, and what would change my mind

**Depends on E1.** The list of missing event types; which `meta.json` and frontmatter fields are operational; whether any state exists only in git refs or commit messages; whether Op records are read as state. If E1 finds state no event can carry, section 2's verdict narrows to that field.

**Decision-material uncertainty.**
- May the write service be required for every write? A "no" reopens option (A) against R22.
- Is a second writing client foreseen? It decides between the interpreter at the writer and validation in core.
- Is the acceptance pin acceptable, given that pinned commits survive branch deletion?

**Settled safely by experiment.** Replay with re-judging at `sync` (`07` P9); the cost of whole-blob appends on a long stream; service launch latency; whether the nine guard kinds cover every present guard (M2 §11).

**What would change the recommendation.** A documented journey that needs operational state readable in the working tree without a tool (a committed export returns, labelled a copy). Several machines writing one Mission with no shared remote (merging by the total-order contract becomes essential). Mission types needing guards that no closed kind and no reported check can express.
