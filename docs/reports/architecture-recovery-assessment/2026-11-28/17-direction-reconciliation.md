---
doc_status: draft
updated: '2026-11-29'
---

# 17. Reconciliation of the architectural direction of 2026-11-29

Profile `synthesizer-sam`: I consolidate and recommend; the architect decides. A reconciliation, not a design, of five independent papers: ENG (engine), EVT (Events), WSP (workspace, harness, presentation), PRM (promises, plan), CHL (challenge).

Companion files: `17-plan-against-direction.csv` (139 rows) and `17-questions.csv` (41 questions, Q1 to Q41).

Prefixes: `core:` spec-kitty, `CH:` spec-kitty-charter, `EV:` spec-kitty-events, `OP:` spec-kitty-open-packs, `ORC:` spec-kitty-orchestrator, `QA:` spec-kitty-qa, `A/` the recovery assessment. Tags: [read], [executed] (a read-only grep or listing), [inferred], [relayed]; "re-checked" means I repeated the check at head.

Four views are kept apart: the direction (intended), records (rulings, accepted decision records), the implementation (at head), and proposals of this exercise (each a question).

## 0. In one page

1. **The declaring half of the direction exists and core does not read it.** Charter has a `lifecycle` kind (states, `initial`, `terminal`, transitions with `event` and `guard`), a `guard` kind and an `executable` block on assets. The foundation pack ships the nine-state lifecycle and five guards as data (`CH:contracts/packs/schemas/lifecycle.schema.json`; `OP:packs/foundation/lifecycles/work-package.lifecycle.yaml`, `OP:packs/foundation/guards/` [executed, re-checked]). ENG, PRM and CHL found this independently. The direction needs a reader before it needs a design. The reader is plan step T7a, held by the pin freeze (Q12).
2. **The executing half exists nowhere.** No component runs an asset; `handler_kind: asset` is inert in core (`core:src/charter/offering/missions/step_contracts.py:100-117` [read, re-checked]); all five shipped guards are `builtin:` [executed, re-checked]; no request is recorded; Events delivers nothing to anyone. ENG, EVT and CHL agree.
3. **Three sentences of the direction do not survive as written. The intent survives a narrower reading of each.** "Executable code in any language" and "simple commands" (an accepted Charter record allows one runtime, `python`, and refuses a shell); "dispatches execution requests through Events and awaits" (no listener, no transport, no clock); "the mechanics remain fundamentally identical across levels" (a Mission and a WP are different things). Section 6.
4. **Names are configuration; meanings are essential.** The nine names are fixed in Events in nine places and in 71 core source files. That is history. But several rules hang on a name: a dependency is satisfied at `approved`; the landing gate reads the `approved` stamp; reviewer and implementer must differ. A custom lifecycle has nowhere to say which of its states carry those meanings; the schema has only `terminal`. ENG, EVT and CHL each name this as the real obstruction (Q2, Q11).
5. **Today's guarantees are not engine properties.** "Only reviewed work lands" belongs to one lifecycle plus one workspace provider. Once both are configuration, nothing says which guarantees a custom mission type gives, and R8 (Human in Charge) is not in the direction (Q11).
6. **Three contracts are about to freeze the software-development configuration.** `mission-status` (closed nine-value `StatusLane`, five fixed phases, a `Topology` enum; `1.0.0-SNAPSHOT`), `mission-write`, and the events package major (EG-8, T6b). All five papers say: do not freeze them. The protection is seven decisions and one schema edit; no new component (Q5, section 3.5).
7. **The plan is not largely unnecessary. Its critical path is misplaced.** Of 139 rows: 37 support the direction, 52 are neutral, 28 need revision, 19 should stop or wait, 2 become unnecessary, 1 contradicts in part. The 19 include the plan's own critical path, T8b-2 → T9 → T11 → T14: every step reshapes git storage and none changes what the engine is (Q6). Defect repair stands and must not stop.
8. **Stop now:** the Java ports of lane guards and of accept and consolidate into Events (`EV:` #166 to #168); D40 (a git rule in the Events fold); T7b until the judge is named; any bus, queue, subscriber or daemon for dispatch; a separate ref or repository for `kitty-specs` as a product option.
9. **Three standing rulings and the direction disagree.** The read service stays CI-only and the CLI reads in Python (core #6915, #5532) against direction 7; write-core owns accept and consolidate (core #6117) against directions 2 and 8; ADR-0054's closed built-in list and runtime allowlist against directions 3 and 4. This paper asks (Q7, Q8, Q10, Q18). It does not choose.
10. **Eight questions gate the rest:** Q1 to Q8. Hardest first: is this a requirement of 4.0.0 or a direction 4.0.0 must not obstruct (Q1).

**Where the papers agree independently** (treat as evidence): items 1, 2, 4, 6; recursion as delegation with the child's outcome as evidence (ENG, EVT, CHL; WSP from the acceptance wording); identity as the end of every trust question (ENG, EVT, WSP, CHL); the PR-diff complaint is about diffs, not location (WSP, CHL); the readout is not presentation-independent (EVT, WSP, PRM, CHL, each with the same enum).

**Where they disagree:**

| Point | Positions | This paper |
|---|---|---|
| Is a request recorded for a check run in the caller's own process? | ENG, EVT: a durable request before any executor starts. CHL: no; record the outcome only | Q14 |
| D38 | PRM: becomes unnecessary. ENG, EVT: half answered | needs revision: names are ruled data; "one lifecycle in 4.0" stays open |
| D40 | PRM: becomes unnecessary, conditionally. ENG, EVT: stop | stop; it lapses under Q20 |
| EG-12 | PRM: supports. EVT: intent stands, blocked. ENG: stop the git port | wait |
| EG-10, T7b | PRM: supports, revise. EVT: changes materially. CHL: do not start | T7b waits; EG-10 revised |
| P11b, P11c | PRM: supports. WSP: engineering around friction. CHL: wait for them | wait for Q30 |

**Corrections to the inputs.** The earlier brief's "27 promise pages" is wrong: the store holds 2 (section 5). ENG dates the asset hardening 2026-09-27; that is an earlier amendment ADR-0054 cites, and the ADR was accepted on 2026-11-02 (`CH:docs/adr/0054-…:32`, `:68` [read, re-checked]). PRM counted 138 plan rows; I added one (`A1-16`, the Java ports) and changed 13 classifications; the CSV records each.

## 1. Existing capabilities that already support this direction

| Direction | Exists | Reference | Read by core? |
|---|---|---|---|
| §3 WP lifecycle as a declared machine; "a type may pick a lighter one" | `lifecycle` kind; one instance per WP as a submachine | `CH:docs/adr/0050-…:305-328` [read]; schema [executed, re-checked] | no |
| §3 nine states as a reference configuration | the lifecycle file and five guard files | `OP:packs/foundation/…` [executed, re-checked] | no (pin freeze) |
| §4 verifications from pack assets | `guard` kind, `implemented_by: asset:<id>`, interface `guard/1` | `CH:docs/adr/0054-…:79-121` [read] | no; nothing runs one |
| §4 verification failure apart from infrastructure failure | exit 1 fail, exit 2 could not evaluate; `on_indeterminate` | `CH:docs/adr/0054-…:109-121`, `:146-158` [read] | no |
| §4 actions on transitions | `on_enter`, `on_exit`, `on_transition` decided in the record; not yet in either schema | `CH:` ADR-0050 decisions 15, 16; ADR-0053 decision 17 [read]; schema listing [executed, re-checked] | no |
| §4 request and answer correlated by id | `run.decision.requested / answered / timeoutexpired`, with a fold of pending decisions | `EV:src/spec_kitty_events/mission_next.py:273-295,478-522` [read] | registered, unwritten |
| §2 "collaborate through events" | "A subscriber learns about events by reading the ledger, never by being called by the CLI" | `core:docs/adr/4.x/2026-10-13-2-*.md:104-108` [read] | accepted record |
| §7 state readout | `mission-status`: ten paths, a resumable change stream, a released binary | `EV:contracts/mission-status/openapi.yaml:24-43`; `EV:…/EventsController.java:44-52` [read] | **no**: "the CLI never launches read-service" (`core:src/specify_cli/services/policies.py:52-60` [read, re-checked]) |
| §5 thin prompt composition | 30 `prompt.md` files, plain string replacement, no templating library | `core:src/specify_cli/template/asset_generator.py:147-164` [read]; grep [executed] | yes |
| §5 "not silently discarded" | a capability matrix with a `research_gap` value, for one capability | `core:src/specify_cli/tool_surface/profiles/capability_matrix.py:53-121` [read] | yes |
| §8 kind-to-location lookup | the placement seam: artefact kind → surface | `core:src/mission_runtime/artifacts.py:56-135` [read] | yes; keyed by topology, not configuration |

Also: standing delegation (D12) and a `human-in-charge` profile; non-software mission types as packs (`documentation`, `research`, `plan`, `qa`; `OP:packs/*/missions` [executed]), two of which cannot finish today.

## 2. Implementation mechanisms that obstruct it

| # | Mechanism | Where | Sentence obstructed | Kind |
|---|---|---|---|---|
| 1 | State names as closed enums and edge tables | `EV:src/spec_kitty_events/status.py:236,605`; `lane.transitioned.v1.schema.json:7-31`; Java `Lane`, `LaneMachine`; `StatusLane.yaml:9-19` [read, re-checked]; 71 core files [executed] | §3 "no intrinsic knowledge of … states" | historical |
| 2 | Five fixed phase names; phase status derived from named lanes | `EV:contracts/mission-status/schemas/MissionPhase.yaml:17-23` [read, re-checked] | §3 "mission phases … configurable" | historical |
| 3 | Meanings bound to a name: dependency readiness, claim holder, progress weight, the `approved` departure lift in the fold | `EV:…/DependencyVerdict.java:23-29`; `ClaimRules.java:18,65-66`; `ProgressCalculator.java:15-28`; `diary.py:1155-1187` [read] | §3 "stable execution semantics do not require stable lifecycle definitions" | **essential** meaning, historical binding |
| 4 | The lifecycle schema has one marker, `terminal` | schema [executed, re-checked]; core separates terminal, acceptable and cancel provenance (`core:src/specify_cli/status_lanes.py:52-74` [read]) | §3, §6 | essential gap |
| 5 | Guards keyed by mission-type name; six built-ins as a closed list in the client | `core:src/runtime/next/runtime_bridge_cores.py:859-861`; `CH:…/guard.schema.json:77`; ADR-0054 decision 6 [read] | §3 "domain-specific verification activities" | a ruling (Q10) |
| 6 | Asset runtime: `python` only, no shell string | `CH:…/asset.schema.json:9-13` [read, re-checked] | §4 "simple commands", "any language" | a ruling, made for safety (Q18) |
| 7 | A transition is judged and appended in one call; no request, no outcome type; 36 event types, none for an execution | `EV:…/WriteRefusalCode.yaml:11-12,25-26` [read]; registry [executed] | §4 "awaits correlated outcomes"; §9 "recover pending progression" | historical |
| 8 | No correlation or causation on the row core writes, nor in the CloudEvents write envelope | `core:src/specify_cli/status/models.py:586-625` [read; grep re-checked, no hit]; `envelope.schema.json` [executed] | §4 "correlated" | historical |
| 9 | No delivery: no addressing, no consumer position; the produce seam has no handler | `core:src/specify_cli/status/adapters.py:6-15` [read, re-checked] | §4 "dispatches … through Events" | historical; and a hidden assumption of the direction |
| 10 | Identity is one string; one bearer token per service instance | `EV:…/RequestContext.yaml:30-36`; `openapi.yaml:8-10,25-31` [read] | §4 "executors report"; §7 "enforced through governance" | **essential** |
| 11 | A Mission is repository-scoped and mints a branch and a directory; no parent or child link in any repository | `core:src/specify_cli/core/mission_creation_roots.py:91-96` [read]; grep, no hit [executed, re-checked] | §6 | repository scope historical; cross-repository authority essential |
| 12 | Git words in the contracts: `checkout`, `destinationRef`, `lane_head`, required `laneBranch`, `worktreePresent`, `Topology` | `EV:…/mission-write/schemas/RequestContext.yaml:11-16`; `mission-status/schemas/Workspace.yaml:9`, `Topology.yaml:9-14` [read] | §8 "not an intrinsic requirement" | historical |
| 13 | Evidence is "a changed file on a branch": commit count at review, `owned_files` at acceptance | `core:src/specify_cli/lanes/for_review_gate.py:21`; `wp_evidence.py:24` [read] | §1 "equally legitimate applications" | historical |
| 14 | Landing verifies after acting and restores on refusal | `core:src/specify_cli/consolidation/rollback.py:1352` [read] | §4 "does not imply automatic reversal" | **essential** for the git provider (Q19) |
| 15 | Governance dropped without a record: profile fields, model choice, executor confinement | `core:…/tool_surface/profiles/_render_helpers.py:42-72`; `invocation/executor.py:547-549` [read] | §5 "must not be silently discarded" | historical |
| 16 | No execution-provider contract; the one executor protocol is private and software-shaped | `ORC:src/spec_kitty_orchestrator/agents/base.py:20-76` [read] | §2 "coordinate through contracts" | missing |
| 17 | The readout cannot be called by a user-facing surface | core #6915 decision 2, #5532 [relayed]; `policies.py:59-60` [read] | §7 | a ruling (Q7) |

Essential, in short: what a state means to its dependants; who is entitled to report; effects outside the workspace cannot be taken back; the definition the work started under; two clones agreeing on what was decided. The rest is naming and placement. Rows not listed: the wall-clock fold order (Q16), `kitty-specs` with no location key (357 files), and restrictions that exist because one door lacks a flag.

## 3. Decisions in the recovery plan requiring revision

Full classification: `17-plan-against-direction.csv`.

| Kind | supports | neutral | needs revision | stop or wait | unnecessary | contradicts |
|---|---|---|---|---|---|---|
| step (37) | 14 | 9 | 7 | 7 | 0 | 0 |
| probe (21) | 8 | 8 | 1 | 4 | 0 | 0 |
| gate item (24) | 5 | 11 | 6 | 2 | 0 | 0 |
| decision (44) | 6 | 21 | 12 | 3 | 1 | 1 |
| transitional (12) | 4 | 3 | 2 | 2 | 1 | 0 |
| amendment item (1) | 0 | 0 | 0 | 1 | 0 | 0 |

### 3.1 Becomes unnecessary

| Item | Why |
|---|---|
| D5 (state names) | it asked how many states; the count is data |
| TA-2 (both-shapes test parameter) | exists only between T8b-2 and T11 |
| D40, TA-10, the git port in EG-12 | lapse if a landing is a reported outcome (Q20); stopped meanwhile |
| The parity corpus of EG-5 and T7b | two hand-written lane tables held equal are moot once both read one artefact |
| Separate "check reported" and "witness" event kinds; `implementationEvidencePresent`; the six step-named kinds; the fixed phase list | each is an outcome, or a name (EVT) |
| Half of T4b; the debate on the size of the `builtin:` list; any lifecycle format of core's own | declared guards beside Python tables give way to reading the pack (CHL) |

Also only under ledger option (B): D16, P1, the ref adapter of T8b-2. I did not strike more: most of the plan is consolidation and defect repair, which the direction neither asks for nor forbids.

### 3.2 Should stop or wait

| Item | What it would cement or redo | Waits for |
|---|---|---|
| T6b, EG-8 | the one vocabulary major, with nine lanes closed and no request, outcome or definition reference | Q2, Q5, Q14, Q24 |
| T9, D3, P4, P12 | branch per WP, verdicts that name a commit and tree equality written as engine transitions and API 2.0 | Q6, Q29 |
| T11, TA-11 | irreversible; deletes the placement seam and the produce seam | Q31, Q36 |
| T8b-2 | moves ledger and artefacts as one thing to one location | Q31 |
| T7b | freezes the closed built-in list as the writer's vocabulary; presumes two interpreters | Q4, Q10 |
| T19c | engine enforcement of a rule the direction places in governance | Q11 |
| T21, D25 | a last release with `consolidate` presumes a retirement nobody asked for; core #7881 says consolidate is a must | Q6 |
| D40, TA-10, EG-12 | a git rule in the generic reader; a readout no surface may call | Q7, Q20, Q26 |
| A1-16: Java ports (`EV:` #166 to #168) | software-dev landing moving into the generic component | Q8, Q10 |
| P11b, P11c | probes to rescue one storage layout after the friction was already measured | Q30 |

This is where friction is a sign. `A/15` §7 already reports that a default clone does not fetch a non-branch ref and that an atomic push refuses the work with it [relayed]. A branch or a display setting may meet the need.

### 3.3 Needs revision

| Item | Revision |
|---|---|
| T17 (startable) | the driver's verbs name what an engine does: request a transition, report an outcome, read state; the seven software verbs become data (Q27) |
| T16a (startable) | mark each guarantee universal or reference-configuration before the catalogue is merged (Q40) |
| T5d | do it for the defect; strike "guards that need git stay in core in every design" as a target |
| T6a, TA-7 | say whether `accept` and `retarget` are engine events or events of the reference type (Q9) |
| T19b, TA-6, D34 | independence as a declared guard of a lifecycle with a review state (Q11) |
| T4b, D27 | the closed built-in list is a standing ruling the direction contradicts unless the built-ins are domain-neutral (Q10) |
| EG-5 | derive the corpus from the lifecycle artefact; do not grow it in nine-lane terms |
| EG-9 | add attempt, outcome and their correlation; the definition version |
| EG-10, D36 | the writer checks state and edge and judges recorded outcomes; name the judge (Q4) |
| EG-7, EG-11, D32 | a git ref and a commit become a location and a version (Q29) |
| D1 | two questions: the ledger in the reference provider; artefact arrangements and their default (Q31) |
| D11 | no 2.0 that fixes software verbs as the general surface (Q27) |
| D18 | reword: "a human accepted a named version, unreviewed changes listed" |
| D35 | the witness event is the first reported outcome; design the two as one (Q20) |
| D38 | names are data, ruled; one lifecycle in 4.0 stays open (Q1) |
| D42, CG-2, P9 | add the do-not-foreclose set; say how transitions and guards reach the Charter contract (Q25); add a pending execution to the join prototype |
| T18, D12, D14 | see the CSV: label git guarantees; who accepts a child's result; `--commit-to-target` is the no-isolation baseline |
| D20 (contradicts in part) | AC-05 and AC-24 fix software transitions in the engine; sound for the reference configuration only. AC-27 against "terminology is presentation" |

### 3.4 The earlier rulings

| Ruling | Direction | Note |
|---|---|---|
| R1, R3, R7, R10, R14, R17, R23 | confirms | |
| R5, R15 | confirms and goes further | software is one application |
| R25 | confirms, strengthens | adds pending transition execution, which no event holds |
| R24 | refines | "nine states preserved" becomes a reference configuration; R24's own text already asked for a generic engine (`A/00:81` [read, re-checked]) |
| R18 | refines | lanes, worktrees, consolidation, topology become provider questions |
| R22, R29 | **ask** (Q37) | services "intended direction" against "packaging … to be determined" |
| R8 | **silent** (Q11) | Human in Charge is not in the direction |
| `A/13` E-6 "no intent events" | **contradicted** where git cannot show the outcome (Q14) | `A/13:227,242` [read, re-checked] |

Operator rulings from the trackers ([relayed], `A/15` Amendment 1, `A/16` §3):

| Ruling | Against the direction |
|---|---|
| Read service CI-only (core #6915 d.2); CLI read path Python (core #5532) | **disagrees** with §7. Ask: Q7 |
| Write-core owns accept and consolidate (core #6117) | **disagrees** with §2 and §8. Ask: Q8 |
| ADR-0054: closed built-in list; allowlist of one runtime; scripts rejected (2026-11-02) | **disagrees** with §3 and §4 in words. Ask: Q10, Q18 |
| Pin freeze (core #7610, #6987); Charter #338 to #342, #434 parked | not contradicted; keeps core from the one artefact the direction rests on. Ask: Q12, Q25 |
| Conformance is a GA gate (`EV:` #121) | the corpus is nine-lane parity; as a gate it fixes nine lanes for 4.0 |
| "Consolidate is a must" (core #7881) | consistent; it is the plan (T11, T21) that disagrees |

### 3.5 What 4.0 must not foreclose (PRM §7.1; proposal)

| # | About to freeze | Cheapest action |
|---|---|---|
| 1 | `StatusLane`, `StatusLaneCounts`, `MissionPhase` as closed sets in `mission-status` | before 1.0.0, state and phase names are open strings; one schema edit |
| 2 | `mission-write` 1.0.0 | stay pre-final; extend D37's condition |
| 3 | the events package major | no major until Q2 and Q14 are in it |
| 4 | Charter contract 1.0.0 (CG-2) | record that transitions and guards arrive additively, or hold |
| 5 | orchestrator API (`CONTRACT_VERSION = "1.31.0"`, `core:…/orchestrator_api/envelope.py:244` [read]) | no 2.0 on software verbs |
| 6 | `guard/1` ("repository root", "changed files" in its input) | leave open; name it the interface of the reference executor |
| 7 | the first Mission promises | each says general or reference configuration |
| 8 | the test driver's verbs (T17) | reword before starting |

## 4. Missing or inadequate service contracts

| Responsibility | Contract today | Lacks for the direction | Do not freeze yet |
|---|---|---|---|
| **Mission Engine** | none of its own. The orchestrator API (eight verbs, 1.31.0) and the CLI are its surfaces; the legal moves live in four hand-written copies | which component it is (Q4); an operation to request a transition and one to report an outcome; the state roles (Q2) | API 2.0; T17's verbs; AC-05, AC-24 |
| **Charter** | pack schemas for `lifecycle`, `guard`, `asset`, `mission-type`; `guard/1` | state roles beyond `terminal`; action points in either schema; `transitions` and `submachine` on a mission type (`CH:` #434); who may report an outcome; an action interface (ADR-0053 d.17 left it open); an aggregated read that serves as a lock (CG-9, TA-9); a trust policy (`CH:` #157) | contract 1.0.0 without a statement on additivity; the `builtin:` list; `guard/1` inputs |
| **Events** | `mission-write` (pre-final), `mission-status` (1.0.0-SNAPSHOT), producer registry, lane vocabulary ("durable") | state ids as strings; a definition reference; attempt, outcome and closing records; correlation on the write envelope; an ordering rule for those rows; a parent reference; pending and refused transitions in the readout | all three; the "durable" status of the lane contract; `WriteOperation` (already marked unsettled, `WriteOperation.yaml:19-23` [read]) |
| **Workspace infrastructure** | none as a contract. Git calls in 140 source files; `VCSProtocol` with one backend and one outside caller | nothing to build (WSP: the abstraction was tried, the second provider was deleted, commit `c2b10ce05d` [executed, re-checked]). A wording rule: versions and locations as opaque values, branch and lane fields optional (Q29) | git words as required fields in `mission-write` and API 2.0 |
| **Harness adaptation** | typed surface kinds; one capability matrix for one capability | a stated behaviour per governed semantic a tool cannot express, and where that is recorded (Q28) | T13's row schema before Q28 |
| **Execution providers** | **missing entirely.** The orchestrator API runs the other way (the provider calls core) | whether one is needed at all: which of start, liveness, stop and attach the engine must request and hear back about (Q21) | nothing exists to freeze |
| **Presentation** | `mission-status`; the tracker's six-state mapping | a readout a surface is allowed to call (Q7); neutral content (Q26); a rule that a surface issues a transition only through the one operation | `mission-status` 1.0.0 |

Contracts missing entirely, named without design: an execution-provider contract; a cross-repository read of a child Mission's outcome; a record of what a pack will execute that a human can consent to.

## 5. Existing Product Promises requiring extension or clarification

### 5.1 The inventory as it is

| Set | Where | Count | Status |
|---|---|---|---|
| `PP-0001`, `PP-0002` | `QA:product_promises/` at 705778f (`ids.txt` [read, re-checked]) | **2 pages** | candidate; no ratifier; both about `init` |
| `PR-CHARTER-GOVERNANCE / REFUSAL / SHARING-*` | `core:tests/scenarios/charter/PROMISES.md:16-35` [read] | 10 | tagged in core; no page |
| `PR-CHARTER-ACTIVATION-001..017` | `core:tests/scenarios/charter-activation/PROMISES.md:46-62` [read] | 17 | "PROPOSED, NOT RATIFIED" |
| `PR-EVENTS-*` | six `EV:tests/scenarios/*/PROMISES.md` [read] | 43 | local; conformance statements for an integrator |
| `PR-PACK-*` | tags in `CH:contracts/charter/scenarios/` [executed] | 17 | no index, no page |

The store holds two pages. The "27" are core's 10 tagged and 17 proposed identifiers. 87 identifiers live outside the store. No promise exists for a Mission, a WP, a transition, a review or a landing. Of core's 112 scenarios, 10 cite a promise, all charter [executed, PRM]. Four identifiers have two verdicts (bound in core, retired in Charter).

What stands in for promises is the catalogue GP-01 to GP-41: 14 stated on git, 6 general in git or nine-lane wording, 20 candidates for universal guarantees (`A/11:29-74` [read]; classification [inferred, PRM]).

### 5.2 Promises that assume software, git or the nine lanes; proposed readings (questions to the product owner)

| Promise | Assumes | Proposed reading |
|---|---|---|
| `PP-0002` "Init never touches git" | git | "Setting up a project never changes the history or state of the place where its work is kept; in a git-backed project that is the repository." (Q41) |
| `PR-EVENTS-STATUS-TRANSITION-004..007`, `ENVELOPE-004`, `-008` | nine lanes | split: (a) "a move the Mission's declared lifecycle does not allow is refused with a stated reason"; (b) "the reference software lifecycle has these states and moves" |
| `PR-EVENTS-STATUS-TRANSITION-002` | closed refusal codes | add a class for "could not be evaluated" |
| `PR-EVENTS-REPLAY-*` | recorded state only | add "a transition requested and not yet decided is still pending after replay" |
| `PR-CHARTER-ACTIVATION-011` | steps only | "adopting a mission type makes it usable with the phases, lifecycle and checks its pack declares, on an unchanged installation" |
| `PR-CHARTER-REFUSAL-001` | composition | "governance in force that a tool cannot express is reported for that tool, by name" (Q28) |
| `PR-CHARTER-SHARING-004`, `PR-PACK-TRUST-*` | assets do not run | containment and source trust become safety promises once an asset runs code |
| GP-12 "a refused landing leaves every branch where it was" | git | still promised, for the reference provider? (Q19) |

### 5.3 Commitments of the direction with no promise and no scenario

| Fitness criterion | Promise | Nearest evidence |
|---|---|---|
| 1 mission type without engine change | `ACTIVATION-011`, proposed, steps only | none bound |
| 2 non-software Mission | none | creation only; research and documentation Missions cannot finish (core #4034, #4906 [relayed]) |
| 3 hierarchy and terminology | **none anywhere**; AC-27 pulls the other way | none |
| 4 recursive delegation | **none anywhere** | none |
| 5 pending progression from events | replay promises for recorded state | no event records a pending transition |
| 6 surface without a competing model | none | S-26; AC-10, AC-29 |
| 7 storage arrangement | none | no test changes the arrangement |

Also without a promise: governance not silently discarded at the adapter; no competing authoritative store. Open first: Q38, Q39, Q40.

## 6. Architectural contradictions, hidden assumptions, and credible failure scenarios

The challenge paper is carried unsoftened.

| # | Sentence of the direction | Scenario | Survives narrower? | Q |
|---|---|---|---|---|
| F1 | §4 "Executable code in any language"; "simple commands"; "Charter's existing asset kind" | A writing pack ships a shell one-liner around `aspell` and a Node formatter. Charter refuses both at load: one runtime, no shell (`asset.schema.json:9-13`). Nothing says a human sees what a pack will run; the sandbox is the client's and "the charter cannot verify it" (`0054:232`) | yes: "any runtime on a governed allowlist, run to one fixed interface". "Any language" and "simple commands" do not | Q18 |
| F2 | §4 "dispatches execution requests through Events and awaits" | A WP asks for review. Three requests are appended: a script, a formatter, a human editor. Nobody runs a command for two days. Nothing expires, because expiry is appended only by whoever looks. If the same command runs the check right after writing the request, the request bought nothing | yes: "pending is recorded; the next command by any actor re-evaluates". Then say it, or "event-driven" will be built | Q3, Q14 |
| F3 | §4, §8 "committed/pushed" | Clone A requests; a reviewer answers on clone B three days later; an agent on C never pushed its request. A reads pending, B decided, C requests again. 21 of 23 status events were absent from the shared branch (core #5327 [relayed]) | open; P9 does not cover it | Q3, Q15 |
| F4 | §4 "awaits correlated outcomes" | The executor's clock is 20 s behind. Its outcome is stamped before the request; the fold sorts by `at`; the pair never joins | yes, with an ordering rule set first | Q16 |
| F5 | §4 "Executors report outcomes. The FSM determines" | An agent implements a WP and reports "spellcheck: pass" for work it did not do, or "human approved" under the human's name. Any process in the repository holds the write token. The FSM counts assertions: today's evidence flag, generalised | yes: three kinds of evidence (engine-observed, re-observable, asserted by a named identity), recorded as such | Q17 |
| F6 | §4 "Refusing a transition does not imply automatic reversal" | Autoformat rewrites forty files, deliver-to-reviewer runs, validation fails. Refused; the tree is dirty; a retry formats an edited tree and the reviewer gets a second copy | yes: verifications read-only and first; effects after; "no reversal" covers effects outside the workspace | Q19 |
| F7 | the same sentence, against landing | A landing merges, a later check refuses, nothing restores `main`. Today that refusal restores every branch (GP-12) | only if the workspace provider keeps its own atomicity | Q19 |
| F8 | §3 "no intrinsic knowledge of … states"; "stable execution semantics" | A cooking type has `todo`, `cooking`, `served`, `binned`. WP02 depends on WP01. The engine cannot tell whether `binned` unblocks WP02 | yes, if states carry roles | Q2 |
| F9 | §3, against today's guarantees | A lifecycle `draft`, `checked`, `shipped` on git. The landing gate reads the `approved` stamp; there is none. It refuses every custom lifecycle or lands unreviewed work. A lifecycle `planned → done` with no guard lands an agent's work with no human, by design | **the largest hidden assumption.** Stable semantics hold for progression, not for guarantees | Q11 |
| F10 | §4 "no domain states … for infrastructure" against §7 "authoritative state" | A board built on `StatusLane` shows a WP in progress while it waits on a sign-off. The team adds a `waiting` state: the state the direction forbids | yes, if the readout carries pending and refused transitions | Q26 |
| F11 | §7 "Events already provides mission state readout" | A board-game Mission has `drafted`, `playtested`, `balanced`. The read service rejects its rows; the Jira adapter folds the ledger file itself. The readout contract caused the competing model. And no surface may call the service under the standing rulings | true of a contract and a binary; false of anything a user's surface can call, and of any type but one | Q5, Q7, Q26 |
| F12 | §6 "The mechanics remain fundamentally identical across levels" | A PI Mission has fifty WPs, each a child Mission in another team's repository under that team's charter. Child 17 is accepted under weaker rules, or with three WPs cancelled. Is the parent WP approved? The parent cannot read child 17's ledger; cancelling the PI tells nobody | yes: "a WP may be fulfilled by a Mission; the parent sees the outcome as evidence on one transition". That is delegation, not identical mechanics | Q22, Q23 |
| F13 | §6 "Both must be supportable by the same engine" | "Rocket sofa" spans six repositories. The PI Mission has no repository to live in; fifty epics are fifty branches before any work | open | Q23 |
| F14 | §6 "The terminology is presentation"; §7 "enforced through governance" | A Jira view folds three states into one column; a manager drags a card to Done; the surface forces the transition. Or it hides "approve" from juniors and a junior approves through the CLI: the guard checks a string the caller supplied | yes: state ids are governance, labels and grouping presentation; needs identity | Q17, Q26 |
| F15 | §8 "next to the code" against "separate refs, and separate repositories" | Records on a separate ref: a fork has the code and none of the records; a lost laptop loses committed history a plain push never carried. Records in a separate repository: the forge squash-merges, the commit the record names is unreachable | the complaint is about diffs; a display setting may meet it with no storage change | Q30, Q33, Q34 |
| F16 | §9 "change artefact storage … without changing mission coordination semantics" | Guards read storage. Records move; a status change and its review file are no longer one commit; a crash leaves an approval whose review file does not exist | open | Q31 |
| F17 | §3 configurable FSMs; §9 "derivable from the … ledger" | A Mission is at `in_review`; the pack removes that state, or adds a fourth verification while three are pending. Replay refuses rows that were legal when written | yes: pin by digest; replay does not re-judge | Q24 |
| F18 | §5 "must not be silently discarded" | A directive is delivered as context text; the tool compacts its context mid-task; nothing records the loss | say whether the sentence covers expression only | Q28 |
| F19 | §8 "Git as the reference … provider"; §1 writing, cooking | The independent author is told to run `git init`, pick a target branch and resolve a "write checkout" refusal | only if git is hidden from that user, which nobody has scoped | Q35 |
| F20 | the whole | A configurable FSM, pluggable executors, a bus, correlation, timeouts and recursion is a workflow engine: the seventh generation after four copies of the lane machine. The product is governed guidance per step, evidence bound to transitions, and delegation with a human in charge; the engine should be the smallest part | only a rule stops it | Q13 |

Under several rows: "record and communication" in one capability. A record wants few, final rows; a channel wants many, disposable ones. A ledger used as a bus makes every progress message a commit (EVT §7, §9).

## 7. Questions requiring product owner or architectural judgement

Full text, reasons and sources: `17-questions.csv`. A = architect, P = product owner, E = either.

**Answer first. Nothing else is worth doing before these.**

| Q | Question, short | Blocks | Kind |
|---|---|---|---|
| Q1 | A requirement of 4.0.0, or a direction 4.0.0 must not obstruct? | D42, D38, every "wait" row | E |
| Q2 | Which meanings of a state does the engine fix without knowing its name? | lifecycle schema, T2, T6b | A |
| Q3 | Does "dispatches and awaits" mean "recorded as pending; the next command re-evaluates", with no listener, daemon or clock? Who appends "expired"? | any dispatch contract, T7b | A |
| Q4 | Which component is the engine that judges: core, the Events writer, both? Must reporter differ from judge? | D36, T7b, EG-10 | A |
| Q5 | May the lane, phase and topology enums leave the Events contracts before any goes final? Approve the do-not-foreclose set? | three contract freezes | A |
| Q6 | Does T8b-2 → T9 → T11 → T14 stay, become provider work, or stop? Is the unit of isolation the WP or a policy that may be "none"? | 13 rows | A |
| Q7 | The readout for surfaces, or "read service CI-only" and "CLI reads in Python"? | EG-12, criterion 6 | A |
| Q8 | Does the direction overrule core #6117? Do the Java ports stop? | `EV:` #166 to #168 | A |

**Engine and lifecycle.** Q9 Mission-level states the engine fixes (A). Q10 the six built-ins: engine, parameterised, or pack assets (A). Q11 a floor every lifecycle keeps; who certifies a custom type's guarantees (E). Q12 the pin-freeze exception (A). Q13 the rule "one non-software Mission end to end first" (A).

**Transition execution.** Q14 is a request recorded, also in-process (A). Q15 two open attempts; do cancel and block win (A). Q16 append order or logical clock (A). Q17 what makes a report count (A). Q18 "any language" against the allowlist; sandbox; consent (E). Q19 side effects, order, undo, GP-12 (E). Q20 landing as reported outcome or re-verified git fact (A). Q21 start, liveness, stop, attach; `guard/1` (A).

**Recursion.** Q22 delegation with evidence, or one machine (A). Q23 a Mission without a repository; a child elsewhere (A).

**Versioning.** Q24 pin by digest, per Mission or per attempt, amendment in flight (A). Q25 Charter 1.0.0 and the missing schema fields (A).

**Readout, presentation, harness.** Q26 a neutral readout; ids governance, labels presentation (A). Q27 verb names in API 2.0 and T17 (A). Q28 unsupported governance: record, refuse, promise (E).

**Workspace and storage.** Q29 opaque versions and locations, no provider abstraction (A). Q30 does a display setting meet the diff complaint (P). Q31 ledger and artefacts ruled apart (A). Q32 which records must be in the code tree (E). Q33 is "separate repositories" a candidate (A). Q34 what "pushed" obliges (E). Q35 a user who never types git (P). Q36 the two seams: seed or obstacle (A). Q37 R22 against "packaging to be determined" (A).

**Promises.** Q38 who ratifies, for what unit (P). Q39 are the 87 local identifiers promises (P). Q40 two tiers (P). Q41 `PP-0002` (P).

## 8. The eight topics

| Topic | Exists | Essential | Open | Q |
|---|---|---|---|---|
| **Recursive delegation and acceptance** | WP dependencies in one Mission; standing delegation (D12); `ProgrammeLink` in the observation vocabulary only (`EV:…/work_observation.py:424-433` [read]). No parent or child link in core, Events or Charter [executed, re-checked]; Charter parked recursive substeps (`CH:` #513) | each level's requester and reviewers are its own; only the ending crosses; someone entitled reports it | a Mission is repository-scoped and not cheap; no event crosses repositories. Three papers recommend: the child is an executor, its acceptance is evidence, the parent's lifecycle decides. Then recursion needs nothing beyond row 3 | Q22, Q23 |
| **Identity and authority** | one `actor` string per unit; D28 and T19a (principal and agent, additive); a richer model in the observation vocabulary whose trust anchor, a hosted server, is gone (`EV:contracts/durable-work-observation.md:32-52` [read]) | all of it: a report is worth what its reporter's identity is worth | who may report and where that is declared; may an asserted pass satisfy a blocking guard; is asserted identity acceptable for 4.0 | Q17, Q11, Q4 |
| **Transition correlation and concurrent requests** | `event_id` idempotence; stale `from_lane` refused; the expected stream version (EG-11); `correlation_id` on the transport model only | attempt opened, an outcome per required execution, a closing record; one rule for a second request; cancel and block win | every rule in ENG §4's table is unimplied: a transition is atomic today, so no window exists. Pending is "opened, not closed", the pending-decision fold with other keys; no new store | Q14, Q15, Q16 |
| **Event durability and recovery** | append with `fsync` under the Mission lock; torn tail refused; commit by compare-and-swap on the coordination branch (`EV:service/command-cli/README.md:9-19` [read]) | another clone sees an outcome only after commit and push; "expired" can be derived at read time, but acting on it must be an event | nobody is obliged to look; two clones may each append an outcome; a crash before an outcome is recorded needs a repeatable or re-derivable execution, and nothing declares which. Precedents without a daemon: a timeout event; a sweep a person runs (`core:src/specify_cli/doctor/ops.py:243,308` [read]) | Q3, Q16, Q34 |
| **Side effects, retries, cancellation** | `guard/1` on a read-only repository with a timeout; landing restores from a snapshot | an effect outside the workspace cannot be undone; a retry repeats it unless the executor recognises the repeat | no action interface; a formatter cannot run under the only sandbox; no order rule; no stop or attach anywhere (W matrix X07, X13 [relayed]). Landing is the counterexample to the direction's sentence | Q19, Q21 |
| **Configuration versioning** | pack digests pinned in the activation file (CG-8); T10a's type lock; `meta.json` records the type's name only (`core:src/specify_cli/mission_metadata.py:281` [read]) | legality is judged once, at the write, under a named definition; replay does not re-judge (the `approved` lift breaks this today) | asset bytes are not pinned per reference (`CH:docs/adr/0054-…:170-171` [read]); no Charter record plans the read as a lock (TA-9, rated high risk) | Q24, Q25 |
| **Presentation-independent readout** | a contract, a service, a binary, a change stream, a CLI tail | per subject: state id, definition reference, open attempts, history, links | the contract is the software-development presentation with its git layout; no surface may call it; three folds exist. The tracker's six-state mapping is legitimate while never written back | Q5, Q7, Q26 |
| **Configurable artefact persistence** | the placement seam; the coordination branch as a middle arrangement; lane checkouts without status files | a specification findable from the code version it describes; a status change and its evidence kept together | the plan entangles ledger and artefacts; a separate ref does not reach forks or default clones; a separate repository loses atomicity. Build no provider abstraction; first learn whether a display setting meets the complaint | Q29 to Q36 |

## 9. Close

### What to stop

1. The Java ports of lane guards and of accept and consolidate into the Events service (A1-16).
2. D40, TA-10 and the git port of EG-12.
3. Final releases of `mission-status`, `mission-write` and the events package major while they carry closed lane and phase enums.
4. T9, T11, T8b-2, T21 and what hangs on them, until Q6 and Q31.
5. T7b and T19c until the judge and the floor are named.
6. Any bus, queue, subscriber, scheduler, registry or daemon for dispatch. No paper found a need the ledger tail and the existing stream do not meet.
7. A separate ref or repository for `kitty-specs` as a product option; a provider abstraction in core; recursion as an engine feature.

### What must not be stopped

1. Defects users meet: T4a (a research Mission cannot pass gathering), T5a (the API landing verb skips the checks), T5b to T5d, the type-lock fix (core #5456), consolidation hotfixes.
2. The landing guarantees GP-05 to GP-16 and their boundary tests (T18), labelled as the reference provider's.
3. One writer (T8b-1, EG-1 to EG-4), one operation per transition (T5), the charter seam (T3), fewer copies of state (T1, T1b).
4. Principal and agent on every transition (T19a, D28).
5. T7a and T10a, which are the direction; they need Q12.
6. EG-7 and D41: ruled and in flight.

### The smallest experiments (no new infrastructure)

From CHL §7 (1 to 6) and WSP (7).

| # | Experiment | Answers | Cost |
|---|---|---|---|
| 1 | Fix T4a; take a research and a `documentation` Mission to the end in a disposable clone; record every step that assumes code, a diff, a branch or a landing | criterion 2, from a run | a day |
| 2 | Write a three-state lifecycle and one `python` asset guard for "write chapter 5" in a scratch pack; validate against Charter's schemas | does the declared half express the writing example today | hours |
| 3 | P18 extended: every literal and enum of a lane or phase name across core, Events and the contracts | the size of "no intrinsic knowledge" | a day |
| 4 | Paper walk of one transition with three checks (a lint, an agent review, a human sign-off): who writes what, who reads it, what the next command sees | Q3, Q14 | hours |
| 5 | Three guarantees written as domain-neutral promises; tried on software, writing, cooking | which guarantees travel (Q11, Q40) | hours |
| 6 | Paper walk of a PI with one child Mission in a second repository | whether recursion needs a contract nobody has | hours |
| 7 | Ask the users who complained whether collapsed paths in the PR diff are enough | Q30 | a conversation |

If experiments 1 and 2 fail, stop: no engine work is justified. If 4 shows no local need for a request event, "collaborate through events" narrows to delegated work. If 7 says yes, configurable storage is not needed for that complaint.

### Limits

- Nothing was built or run. Every [executed] is a grep, a listing or a schema read at head on 2026-11-29.
- Tracker rulings (core #6117, #6915, #5532, #7610, #7881, #7276; `EV:` #121; `CH:` #157, #338 to #342, #434, #513) are relayed from `A/15` and `A/16`. Nobody re-read the issues.
- Only references marked "re-checked" were repeated; the others are carried from the input papers.
- Nobody opened each scenario body, searched Charter for a "mandatory" mark, verified forge diff collapsing, or examined fleet-kitty, spec-kitty-mcp or the hosted consumer.
