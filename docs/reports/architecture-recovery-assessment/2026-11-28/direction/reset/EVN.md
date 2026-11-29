---
doc_status: draft
updated: '2026-11-29'
---

# EVN. Events integration: scope, prerequisites and what must not be foreclosed meanwhile

Response item D of the steer of 2026-11-29. Profile `java-jenny`: I assess; I decide and implement nothing.

Prefixes: `EV:` spec-kitty-events (clone at `646e330b`, 2026-11-27; live `main` is the same commit [read]), `core:` spec-kitty, `CH:` spec-kitty-charter, `OP:` spec-kitty-open-packs. Tags: [read] now, [relayed] from an earlier paper, [inferred]. Tracker entries were read live through `gh api` (GET) on 2026-11-29.

## 0. Conclusion

1. **Nothing that would foreclose the direction is in flight in Events.** The only open pull request is the CI canary (`EV:` #129 [read]). The ports of accept, consolidate and the native front door (`EV:` #166, #167, #168) have no comment, no branch and no change since 2026-11-05 [read]. Pausing them costs no work. It needs one explicit statement, because a ratified scope still assigns them.
2. **No service contract is final.** `mission-status` is `1.0.0-SNAPSHOT`, `mission-write` is `1.0.1-SNAPSHOT` (`EV:contracts/mission-*/openapi.yaml:4` [read]). The repository's own rule keeps a module on the pre-final line `1.0.Z` until a first final release (`EV:contracts/README.md:532-536` [read]). The safeguard is: cut no `1.0.0` of either during the Charter leg. Release candidates may continue.
3. **One freeze already happened.** The lane vocabulary is a "durable" contract of the PyPI package, "every release", and a lane change is a major (`EV:contracts/lane-vocabulary.md:3,63-64` [read]). A pause cannot prevent that; it is superseded once, in one planned major.
4. **The restriction on the readout is narrower than the reconciliation said.** The ruling keeps the read service out of the CLI and off user machines. The same record says consumers "fetch it from spec-kitty-events themselves" (`core:docs/adr/4.x/2026-10-29-1-…:129-133` [read]). No ruling forbids a surface from reading it.
5. **The real blocker of the Events leg is one question: which component judges a transition.** The write core already holds a hand-ported lane machine and guards (`EV:service/command-cli/…/domain/authority/`, 30 classes [read]; `EV:` #161 closed 2026-11-09 [read]). Binding it makes a second interpreter authoritative. After the Charter leg the lifecycle is read from Charter. Both cannot stand.
6. **Proposed first Events increment:** one writer for every row at today's location, with the judge named.

**Two corrections to my brief.** (a) `EV:` #121 is not the write-core epic. It is "4.x rework D: tech-agnostic BDD/Gherkin black-box suite" [read]. The write-core epic is core #6117; its Events half is `EV:` #163, with children #164 to #168 [read]. (b) The "`mission-write` pre-final line ruling" is recorded in the Events repository only (`contracts/README.md`, `mission-write/CHANGELOG.md`), citing core #7284. Core #7284 itself does not carry that sentence [read].

## 1. What the Events repository says

**Decision records** (`EV:docs/adr/` [read]):

| Record | Status | Decides |
|---|---|---|
| ADR-0001 | Accepted 2026-10-27 | CloudEvents 1.0 is the envelope; older rows are upcast at read, never rewritten |
| ADR-0002 | Accepted 2026-10-29, operator with the CEO | Events is canonical for the events domain, both Java services and both contracts. "Consumers, core included, adapt to it." |
| ADR-0007 | Accepted 2026-11-08 | The write service commits coordination status onto the coordination branch by compare-and-swap. Its own boundary: "Java service internals and the `mission-write` contract are decided here; the CLI's placement, topology, gates and launcher stay core decisions" |
| ADR-0008 | Accepted 2026-11-08 | The read service reads that ledger from git objects. "Nothing here builds the adapter" |

No Events record decides who judges a transition, what a lifecycle is, or what identity means.

**Contracts** [read]:

| Contract | Version, stability | Shape |
|---|---|---|
| `mission-status` (read) | `1.0.0-SNAPSHOT`, "not yet released" | ten paths; `StatusLane` "Exactly nine values"; `StatusLaneCounts`, nine required keys; `MissionPhase`, five names; `Topology` enum; `Workspace`, marked "a proposal of this contract" |
| `mission-write` | `1.0.1-SNAPSHOT`, "Not yet released" | transitions, batch, annotations, status-log repair. `RequestContext` requires `actor`, `checkout`, `missionDirectory`, `writeSurface`, `destinationRef`. `WriteOperation`'s closure is marked unsettled |
| Lane vocabulary | "durable" | ten lanes; a change is a package major |
| Coordination message | "volatile (live relay frame)" | transient messages; no durable receipt |

**Release lines** (ADR-0003, ADR-0004; [read, live]): PyPI `v11.3.0` (2026-10-27) is the last tag; head declares `11.5.0`. Services: `service-v0.1.0-rc.1` and `rc.2`, both pre-releases of 2026-11-01. `rc.2` predates the lane authority (`EV:` #160, #161 closed 2026-11-09), so no released binary judges a transition [inferred from dates].

**Milestones and tracker** [read, live]: milestone "4.0", 4 open (#117, #121, #122, #196), 5 closed; 74 open issues. Rulings recorded there: "the BDD suite is a GA gate" (`EV:` #121, operator, 2026-11-07); "GA needs the read routes, so #169 and #158 stay P1" (`EV:` #169, operator, 2026-11-07).

**In flight**: nothing. Merged in November: the write core (#160, #161, #155), cut-over readiness (#236), the BDD suite (to #303, 2026-11-27). Queued and not started: read routes (#169), three core robustness Missions tracked from Events (#240 to #242), a core-pin bump (#243), #164 to #168, and migration step 4 (`coordination_ref_commit` is refused `422` at head, `EV:service/command-cli/README.md:18` [read]).

## 2. Generic event capabilities versus software-development-specific operations

G = generic; R = reference configuration (the software-development lifecycle or the git provider); I = implementation detail.

| Capability or item | Class | Where it lives | Fixed by a contract? |
|---|---|---|---|
| Append with integrity: one unit, full lines, synced before the answer, idempotent by `event_id`, torn tail refused | G | `EV:service/event-log`, `command-cli`; `TransitionUnit`, `DurabilityAck` [read] | pre-final |
| Envelope, type registry, schemas | G | ADR-0001; `EV:src/spec_kitty_events/producer_contract/` [read] | yes, package 11.x |
| Upcasting at read | G | Python package; Java binding (`upcast/` scenarios bound on the JVM) [read] | yes, package |
| Ordering | G, unsettled | wall clock `at`, then id; `total-order.md` is "proposed"; Lamport-primary is post-GA (`EV:` #159 [read]) | no |
| Replay and fold | G in intent, R in content | three folds: Python `diary`, Java `StatusReducer`, write-side `WriteFold`; two Java copies of one ordering clause (`EV:` #249 [read]); open parity gaps (`EV:` #298) | conformance corpus |
| Readout and projections | G in intent, R in content | `mission-status`; the read service | pre-final |
| Tailing: resumable change stream | G | `GET /events`, three event names, byte-offset cursor [read] | pre-final |
| Delivery to a participant | absent | none | no |
| Request and correlated outcome | absent for transitions | `correlation_id`, `causation_id` on the transport model only (`EV:src/spec_kitty_events/models.py:128-139` [read]) | no |
| Lane names, lane machine, guards | R | package `status.py:236,605`; two Python `Lane` enums (`EV:` #114); Java `LaneMachine`, `Guards`, `ClaimGate`, `DependencyGate` [read] | **yes**: durable lane contract; `StatusLane` |
| Mission phases (five) | R | `MissionPhase.yaml` [read] | pre-final |
| Topology | R, git provider | `Topology.yaml`, sourced from core's `MissionTopology` [read] | pre-final |
| `Workspace`: lane branch, worktree present | R, git provider | `Workspace.yaml`, provisional [read] | pre-final |
| `destinationRef`, `checkout`, `WriteSurface`, about ten git-named refusal codes | R, git provider | `mission-write` [read] | pre-final; `destinationRef` is a required key |
| `implementationEvidencePresent`, `wp_window`, `start_implementation`, `start_review`, refusal reasons naming lanes | R | `mission-write` [read] | pre-final |
| Accept, consolidate | R, git provider | core Python only; planned for Events in #166, #167 | no |
| Native front door | I | planned, #168 | no |
| Action-gate plugin host (stdio, JSON-RPC) | new infrastructure | planned, #164 [read] | no |
| Identity: one `actor` string; a five-key structured actor in rows | G, thin | `RequestContext.actor`; `EV:src/spec_kitty_events/diary.py:266` [read] | package |

The software-specific half mirrors core by design: most schemas carry an `x-source` naming a core Python symbol [read].

## 3. Safeguards now (steer section 7)

| Item | Driven by | State today [read] | "Pause" concretely | Cost | Keep |
|---|---|---|---|---|---|
| Closed lane, phase, topology enumerations | `mission-status`; durable lane contract; core ADR 2026-10-01-2 | pre-final in the service contract; final in the package | no `mission-status` `1.0.0`; mark the four schemas `x-provisional`, the repository's own mechanism; no package major until state ids are in it | consumers stay on a snapshot | the nine lanes as the reference lifecycle |
| Software-specific operations in a generic contract | `WriteOperation`; `WriteRefusalReason`; `implementationEvidencePresent` | pre-final; closure already marked unsettled | no `mission-write` `1.0.0`; add no operation named after a software step | none: nothing is planned | the claim rules and the handoff guard |
| Git-specific required fields | ADR-0007; core #7276 ruling 4 | `destinationRef` required and nullable; step 4 not built | keep pre-final; do not add a second git field as required | none | the compare-and-swap commit and its refusals: a git-provider guarantee |
| Java ports of guards, accept, consolidate | core #6117, ruling of 2026-10-26; `EV:` #163, #166, #167, #168 | lane guards already ported and unreleased; accept, consolidate, front door not started | state that #166 to #168 do not start; do not grow the lane authority | Python keeps writing consolidation rows; #6117 foresaw it: "Until `consolidate` moves, its Python writer stays and appends through the step-3 bridge" | one writer for every row: consolidation appends through the service without moving into it |
| Competing interpreters and projections | parity against core at `512567ee` (`EV:service/core-pin.json`); "Validation: the service is authoritative; parity via the #6194 corpus" (core #6117, operator, 2026-10-25) | three folds, four lane tables [relayed], held equal by corpus | do not bind the judging writer in core (core #6195) before the judge is named; do not extend the parity corpus in nine-lane terms | the one-writer step waits for one decision | the corpus as evidence; the write fold's integrity checks |
| Surfaces kept from the readout | core ADR 2026-10-29-1 D-6; core #6915 decision 2; core #5532 | see below | nothing to pause; clarify | none | the single read seam in core (#5532) |
| A new gate mechanism | `EV:` #164 | not started | do not start: it is a second governance mechanism beside Charter guards, and new infrastructure | none | allow, deny or not gated as the answer of a gate |
| "GA gate" rulings | `EV:` #121, #169 (2026-11-07) | suite on `main`; routes not served | with no GA commitment they gate nothing | none | the scenario suite; its `status/` area pins nine-lane edges: label it reference configuration |

### The rulings, read at the source

| Ruling | Deciding sentence | Who owns it under the steer |
|---|---|---|
| core #6117, 2026-10-22, recorded "from a session with the operator" | "The event write side is a Java service, and this epic is that service." "No Python fallback writer: one implementation of the format, lock and fold." | **Events.** Restated in ADR-0002. Stands |
| same comment, item 2 | "The CLI decides *when* and *what* to write. The service decides *how* and *where*" | **Cross-component.** Note it leaves the judgement with the caller |
| core #6117, 2026-10-25, "operator" | "Validation: the service is authoritative; parity via the #6194 corpus." | **Cross-component**: names the judge. In tension with the sentence above and with a lifecycle read from Charter. Product owner or architect |
| core #6117, 2026-10-26, "Operator ruling (triage)" | "It owns the Java command core: … the lane/lifecycle/decision cut-overs, accept, consolidate, the native front door and the #6159 plugin point." | **Cross-component**: it places a workspace operation and a software acceptance in Events. Product owner. Until superseded explicitly it stays the ratified scope |
| core #6915 decision 2, 2026-10-31 | "The read service stays CI-only (ADR `2026-10-29-1` D-6). For users, the full stack is the CLI, the events package, the write service and the charter service." | **Core as consumer** for what core launches; **product owner** for what an installation contains. D-6: "Consumers (mission-ui, the pack composer) fetch it from spec-kitty-events themselves." It restricts distribution, not consumption |
| core #5532, 2026-10-03 | "the CLI read path stays native Python for now, behind one seam"; "once the Java service has proven itself, the native implementation behind the seam is swapped for one that calls the service API … a separate, future decision" | **Core as consumer.** It anticipates the direction. The swap is the Events leg's decision to take |
| core #7276 ruling 2, 2026-11-06 | "The coordination branch stays the lifecycle home for coordination topologies." | **Cross-component**: the ledger's location for the git provider |
| core #7276 ruling 4; `EV:` ADR-0007 | "Write the ADR set for the Java write service writing coordination status without a coordination worktree" | the direction is cross-component and ruled; the mechanics are **Events** and decided |
| pre-final line, 2026-11-06 | "Before the first final release … a module stays on the initial line `1.0.Z`" (`EV:contracts/README.md:532`) | **Events.** Stands; it is the safeguard. No entry says when the line ends |
| `EV:` #121, 2026-11-07 | "the BDD suite is a GA gate" | content: **Events**; "gate": product owner, lapsed with the GA commitment |

## 4. Scope of the integration

For the product owner to accept or cut. "First" means the first Events increment after the Charter-integrated pre-release.

| Item | Exists | Prerequisite | When |
|---|---|---|---|
| **One writer** for every ledger row | write core for lane transitions and annotations; launcher policy in core; no write-service pin in core; binding open (core #6195) [read] | the judge named (D-A); a release candidate carrying the authority and the repair operation; the pin; history, lifecycle and decision rows accepted as plain appends (#165 without its stdout-parity clause) | **first** |
| Coordination Missions under that writer | ADR-0007 accepted; refused at head | step 4 built; core's drain of coordination worktrees (core records 2026-11-06-4 to -6) | first, if coordination Missions are in the increment; else second |
| **Lifecycle-agnostic vocabulary**: state ids as data, a definition reference on each row | none; nine places fix the names [relayed] | the lifecycle read from Charter in core; D-B; one package major | the rule first, the major later. The first increment must not write anything that makes the major harder |
| **Readout for surfaces** | contract, service, two release candidates, change stream; detail routes not served (#169) | D-F; what a neutral readout carries | later. The first increment can leave core's Python read path as it is |
| **Core's Python status path retires** | one read seam (core #5532); Python appenders | writes: with one writer. Reads: the swap behind the seam, after the readout is neutral | writes first; reads later |
| **Identity**: principal and agent | one `actor`; a structured actor; `EV:` #261 proposes `agent` and `model`, no comment since 2026-11-12 [read] | D-C | fields additive and first; what a report is worth, later |
| **Ledger location** | Mission directory in the repository root checkout, or the coordination branch | D-D | later; today's locations serve the first increment |
| **Request and correlated outcome** (steer 4.3) | correlation on the transport model only; a pending-decision pattern in the package [relayed] | D-E; the ordering rule; the judge | later. No broker, queue or daemon is part of this scope |

## 5. Prerequisites

Before the Events leg starts:

**From the Charter leg.**
1. Core reads the work-package lifecycle and its guards from the Charter pack, not from its own table. The artefact exists (`OP:packs/foundation/lifecycles/work-package.lifecycle.yaml`, five files in `OP:packs/foundation/guards/` [read]). Without this, Events is integrated against a table about to go.
2. The lifecycle schema is left able to grow. Today a state has `id`, `title`, `description`, `terminal` and nothing else (`CH:contracts/packs/schemas/lifecycle.schema.json` [read]). If the Charter contract is finalised in the Charter leg, it must say that state meanings arrive additively. This is the one Events prerequisite that can be lost during the Charter leg.
3. A Mission records which definition it runs under, in a form an event row can cite.

**From decisions.** D-A before anything is bound. D-B's direction before the Charter contract is final. D-C to D-F before the corresponding contract is final, not before the leg starts.

**From the Events repository.**
1. A statement in the Events repository that #166 to #168 and #164 are paused, and the superseding record once the product owner rules.
2. A release candidate carrying the `1.0.1-SNAPSHOT` content. Core's checklist already requires the repair operation "in a `service-v*` rc before this issue lands" (core #6195, 2026-11-09 [read]).
3. Which of its own folds is the reference (`EV:` #249, #298, #114).
4. A trusted `main`: `EV:` #293, "`suite` concludes success while its [ci] verdict is red" [read title].

## 6. Decisions before finalising contracts

| # | Decision | Owner under the steer | Blocks | Needed before |
|---|---|---|---|---|
| D-A | **Which component judges a transition.** Today: the caller decides "when and what" (2026-10-22) and "the service is authoritative" for validation (2026-10-25). After the Charter leg a third party holds the definition. Options, not designed here: the writer checks integrity only and the engine judges; or the writer judges from the same Charter definition | Mission Engine is the concern; no repository owns it. Architect and product owner | binding the writer (core #6195); the growth of `command-cli`'s authority; `WriteRefusalReason`; the parity corpus | the Events leg. Not the Charter pre-release: nothing binds meanwhile |
| D-B | **The smallest stable set of coordination semantics.** Evidence from the code: the write core needs to know an initial state, an ended state, ended well as against abandoned ("approved, done or canceled with operator provenance" satisfies a dependency, `WriteRefusalCode.yaml` [read]), and who holds a claim. Four meanings, not nine names. Whether "satisfies a dependant" differs from "ended well" is open | the set: architect. Its expression in the lifecycle schema: Charter | the package major; `StatusLane`; `StatusLaneCounts`; progress in the readout | **the direction before the Charter contract is final**; the detail before the Events leg |
| D-C | **Identity.** Principal and agent as fields; then what makes a report count | product guarantee: product owner. Field shape: Events (#261) | `mission-write` final; the envelope; every "delegated human activity" | the Events leg. Fields can be additive at once |
| D-D | **Where the ledger lives**, as a location the provider supplies or as git words in the contract | workspace infrastructure with Events persistence: cross-component, architect | `RequestContext`; `WriteSurface`; step 4; ADR-0008's adapter | `mission-write` final |
| D-E | **Durable coordination records versus transient communication.** Events already separates "durable" from "volatile" contracts. Open: is a transition request a ledger row, also for a local check | Events, for the classes; architect, for whether a request is a record | the vocabulary major; ledger volume (one commit per unit on a coordination branch) | the increment that adds request and outcome |
| D-F | **What the readout must carry** so that no surface keeps its own state model: state id, definition reference, pending and refused transitions, history; labels and grouping left to the surface | contract: Events. The rule that surfaces hold no model: product owner | `mission-status` `1.0.0`; #169; #227; the swap behind core's read seam | `mission-status` final |

Only D-B reaches into the Charter leg. The rest can wait for the Events leg, provided no contract is cut final meanwhile.

## 7. What the Events repository can usefully do during the Charter leg

The steer authorises no new implementation. This lists what is harmless and useful if the product owner allows work there, and what should not start in any case.

**Useful, forecloses nothing.**
- Record the pause and the state of each ruling in its own tracker and records.
- Mark `StatusLane`, `StatusLaneCounts`, `MissionPhase` and `Topology` `x-provisional`, with the open decision named. An annotation, not a change of shape.
- Label the `status/` scenario area and the `PR-EVENTS-STATUS-TRANSITION` statements as reference-configuration, and the envelope, ledger, replay and upcast areas as generic. That is steer section 8, applied by the owner of the tests.
- Describe the generic core as it is, in one page: append, integrity, idempotence, upcasting, stream, cursor.
- Defects of the generic half (`EV:` #297, #300, #293).
- A table of which contracts are durable and which transient (D-E, first half).

**Should not start.**
- #166, #167, #168, #164.
- A `1.0.0` of `mission-status` or `mission-write`; a package major.
- More parity cases that port a core rule into Java (the pattern of #161), including guards that read git or files.
- Service-side interpretation of a pack lifecycle, before D-A.
- An MCP surface (#227) or more read routes (#169) on the present schema, unless a named consumer needs them during the Charter leg. They build on the shape D-F will change.
- Any bus, queue, subscriber or delivery mechanism.

**Ask first.** Step 4 (`coordination_ref_commit`): ruled, accepted, not built. A git-provider guarantee, not a foreclosure while the contract is pre-final; still new implementation.

## 8. Decisions for the product owner

| # | Decision | Blocks | Default if not taken |
|---|---|---|---|
| 1 | Supersede explicitly the scope of core #6117 of 2026-10-26 for accept, consolidate, the native front door (`EV:` #166 to #168) and the plugin point (#164); record it in the Events repository | a clean statement of what the write service is; D-A | the ratified scope stands; a later planning pass may start the ports in good faith |
| 2 | No final release of `mission-status` or `mission-write`, and no events package major, until D-A, D-B and D-F are ruled; release candidates continue | three contract freezes | the pre-final line holds by an Events rule with no stated end; a release commit could cut `1.0.0` without a further ruling |
| 3 | Name the judge (D-A), or name who decides it and by when | the first Events increment; core #6195 | the 2026-10-25 sentence governs: the hand-ported Java lane machine is the authority at binding, beside a lifecycle core reads from Charter |
| 4 | Require that the Charter leg leaves the lifecycle schema open to state meanings (D-B's direction) | the vocabulary major; the neutral readout | a Charter contract finalised with `terminal` as the only marker; the Events leg then needs a Charter major first |
| 5 | Confirm the reading of the readout rulings: core does not ship or launch the read service, and that restricts no surface from consuming it; the swap behind core's read seam is decided in the Events leg | the readout for surfaces | the wider reading ("no surface may call it") persists, and a surface folds the ledger itself |
| 6 | The first Events increment is "one writer, judge named, today's locations"; coordination Missions in or out | section 4's order; whether step 4 is prerequisite work | the increment is defined by core #6117's nine steps, of which three are paused |
| 7 | The two "GA gate" rulings of 2026-11-07 (`EV:` #121, #169) gate nothing now | whether #169 is integration work or deferred | they read as obligations of a release nobody is committed to |

## Limits

- Nothing was built or run. The Java was read by listing and by its README, not class by class.
- Read live, with comments: `EV:` #92, #114, #121, #157, #159, #163 to #169, #227, #240 to #243, #249, #261, #262; core #6117, #6915, #5532, #7276, #7284, #6195. By title and state only: core #6608, #6609; `EV:` #231, #293, #297, #298, #300.
- The four lane tables, the nine places that fix lane names and the pending-decision fold are relayed from the reconciliation.
- Of the Charter repository I read the lifecycle schema only, not its plan for a final contract.
