---
doc_status: draft
updated: '2026-11-29'
---

# Part 1. Direction and boundaries

This part consolidates what the product owner and architect decided about the architecture, and what the record holds beside those decisions. It is reference evidence for Wayfinder's inception, not a design. Wayfinder's design baseline is the architect's own system description, which is not in this repository (S4 §4).

## 0. Reading guide

Governing documents, oldest first: DIR, the direction debrief ([direction-2026-11-29.md](../direction/direction-2026-11-29.md)); S1, the planning reset steer ([steer-2026-11-29.md](../direction/steer-2026-11-29.md)); S2 ([steer-2026-11-29b.md](../direction/steer-2026-11-29b.md)); S3 ([steer-2026-11-29c.md](../direction/steer-2026-11-29c.md)); S4, the final steer ([steer-2026-11-29d.md](../direction/steer-2026-11-29d.md)). CL is [20-closure.md](../20-closure.md). Files 17, 18 and 19 are [the reconciliation](../17-direction-reconciliation.md), [the planning reset](../18-planning-reset.md) and [the dialectic record](../19-dialectic-record.md). Where documents differ, the later prevails: S4, CL, 19, 18, 17.

Each statement carries its kind. **Decided**: stated by the product owner and architect. **Recorded**: held by an authoritative record in a repository. **Found**: reported by the investigation, with the grade its source gives ([read], [executed], [checked], [inferred], [relayed]). **Open**: nobody answered.

"Q1" to "Q41" are the questions of [17-questions.csv](../17-questions.csv), triaged in [18-questions-triage.csv](../18-questions-triage.csv). "19 Q" and "D3-" numbers are from file 19. Neither service was built or run (CL §3). No usage figures exist (S4 §5).

## 1. Who is authoritative for what

All rows are **Decided**.

| Concern | Authority | Source |
|---|---|---|
| Governance, doctrine, mission definitions, lifecycle definitions, assets | The Charter repository: documentation, contracts, decisions, tracker | S1 §3 |
| Event contracts, persistence, replay, projections, event communication | The Events repository, likewise | S1 §3 |
| Mission coordination and progression | Mission Engine (a logical responsibility; section 3) | S1 §3 |
| Workspace and version-control operations | Workspace infrastructure | S1 §3 |
| Harness-specific translation | Harness adaptation | S1 §3 |
| User interaction and presentation | The relevant interaction surface | S1 §3 |
| Cross-component responsibilities and product guarantees | Ecosystem architectural direction and product-owner decisions | S1 §3 |
| Ecosystem-level architectural knowledge | `spec-kitty/wayfinder`, once established | S4 §4 |
| Component contracts and internal designs | Each component's own repository | S4 §4 |
| Core and the CLI | Consumers. Their historical decisions, structures, tests and tracker entries "must not silently override" a component's authority | S1 §3 |
| Architectural decisions | The human in charge | S4 §4 |
| Historical records | Kept as history; no automatic normative authority | S1 §3 |
| Existing tests | Evidence of past intent and behaviour, not requirements on the successor | S1 §8; S4 §3 |
| This investigation | Reference evidence | S4 §4 |

**Decided** (S1 §3): component authority stays subject to the product direction. Conflicts go through five steps: identify the decisions and their scopes; determine which authority owns the concern; establish whether the older decision still applies; bring unresolved cross-component conflicts to the architect or product owner; supersede obsolete decisions explicitly.

**Found** (19 §3.2, §7): both advocates in the Wayfinder dialectic placed Wayfinder as the home of the seventh row only, changing no component's authority. An agreement between advocates, not a decision.

**Found** (18 §F; [18-authority-conflicts.csv](../18-authority-conflicts.csv) [relayed; two rows re-read]): sixteen candidate conflicts between rulings across repositories; seven supersessions recommended, none performed.

## 2. Vision

**Decided**

- Spec Kitty is "a domain-agnostic system for effective work coordination and execution". Software development is one application, not the defining domain (DIR §1).
- "Coordinate through contracts, collaborate through events, specialise through configuration" (DIR §2).
- DIR establishes intended direction and authorises no implementation (DIR §10).

**Evidence**

- 17 §1: existing capabilities that support the direction, and whether core reads each.
- 17 §0 item 3 and §6: three sentences of DIR found not to hold as written; S1 §4.2 to §4.4 then gave the reading of each.

**Open**

- Whether DIR binds sentence by sentence (19 D3-2, 19 Q14).

## 3. System boundaries and responsibilities

**Decided**

- Seven logical responsibilities (DIR §2): Mission Engine (coordination and progression); Charter (governance, guidance, behavioural definitions); Events (historical record and communication); Workspace infrastructure (persistence, isolation, versioning, integration); Harness adaptation (translation and materialisation); Execution providers (delegated execution); Presentation (interpretation and interaction). "Their packaging and deployment boundaries remain to be determined."
- The engine interprets state machines without intrinsic knowledge of mission types, phases, states or domain verifications (DIR §3).
- Charter determines what applies; the adapter how to express it; the harness executes it (DIR §5).
- Interaction surfaces are not alternative authoritative domain models. Organisational restrictions are enforced through governance, not presentation alone (DIR §7).
- Git is the reference infrastructure provider, not an intrinsic requirement of the Mission domain (DIR §8).
- Hierarchy is policy, terminology is presentation; the engine holds no fixed hierarchy levels (DIR §6; S1 §4.4).
- A work package may delegate its fulfilment to a child Mission. The child's outcome is evidence to the parent, whose own lifecycle and governance decide (S1 §4.4).
- Core creates no competing lifecycle-definition format or governance mechanism (S1 §4.1).
- For execution, four things are kept apart: what the contract can express, what a provider supports, what a deployment permits, what governance authorises. No unrestricted shell or arbitrary code is authorised (S1 §4.2).
- Event-mediated execution requires no broker, scheduler, queue or daemon (S1 §4.3).

**Evidence**

- 17 §2: mechanisms that obstruct the direction.
- 17 §8: eight topics, each with what exists, what is essential, what is open.
- 18 §I: a first candidate for the smallest coordination semantics (a question to the architect).

**Open**

- Which component judges a transition (Q4).
- The smallest stable set of coordination semantics, which S1 §5 asks to be identified (Q2).
- What a neutral state readout contains and which readout a surface consumes (Q7, Q26).

## 4. Approved current architecture

**Decided**

- Wayfinder will describe the "approved current architecture" (S2; S4 §4).
- Explicit architectural approval establishes authority (S4 §4). This investigation does not carry it (S4 §4).

**Evidence**

- 19 §3.2: both advocates read the phrase as responsibilities, authorities and decisions in force, with no description of a component as built. Not a decision.
- Part 2 of this writeup, and the first reconnaissance (414 findings; CL §3): the system as found.

**Open**

- Whether it includes a description of components as built (19 Q12).
- Which single act makes a page approved, and who performs it (19 Q13).

## 5. Intended architecture and evolution

**Decided**

- The intended architecture is not constructed "by aggregating historical objections, implementation constraints, existing ADRs and outstanding tracker issues" (S4 §4).
- Mission phases and work-package lifecycles are configurable state machines defined through Charter mission types (DIR §3).
- Transitions can require actions and verifications, provisioned through Charter's "asset" kind. Waiting is a logical condition. Lifecycle state is distinct from a pending transition execution; verification failure from infrastructure failure. A refusal does not imply reversal of side effects (DIR §4).
- Physical storage of Mission records is configurable; records stay durable, shared and traceable. Colocated directories, separate refs and separate repositories are candidates, not selected (DIR §8).
- Mission progression stays derivable from the authoritative event ledger; no competing authoritative operational state store (DIR §9).
- Contracts that would foreclose the direction are not finalised; six areas are named for review, among them closed lane, phase and topology enumerations (S1 §7).
- A failed experiment shows a limit of the implementation or contracts, not that the generic engine is unjustified (S1 §4.5).
- No decision to rewrite core, and no commitment to indefinite incremental remediation. A bounded comparative implementation needs separate authorisation (S1 §11).
- The 4.x sequence of S4 §6 is provisional; Part 3 covers it.

**Evidence**

- 17 §3.5: eight contracts or surfaces about to freeze, each with a protective act (a proposal).
- 18 §H: seven small experiments and what a failure of each would show. None was run.

**Open**

- Twenty-two of the 41 questions were triaged as belonging only to later recovery or replacement (18 §E.1); section 13 lists those that bear on Wayfinder.
- Planned design as required or optional content was disputed (19 D3-4); S4 §4 lists "intended architecture and evolution" among what Wayfinder describes.

## 6. Quality attributes

**Decided**

- Wayfinder holds the architectural quality attributes (S2; S4 §4).
- Six principles of operator experience (S1 §9): progressive disclosure; interaction economy; expressive coherence; deliberate friction; interaction continuity; enjoyability, "an independent quality attribute".
- The operator need not understand worktrees, event persistence or service deployment to commission straightforward work (S1 §9).

**Evidence**

- 19 §3.2: both advocates agreed the S1 §9 principles are Wayfinder content.

**Open**

- Whether a user who never types a git command can run a Mission on the reference provider (Q35).

## 7. Higher-level invariants and acceptance criteria

**Decided**

- They are set through Wayfinder before substantial reconstruction of assurance (S4 §3).
- Seven kinds are distinguished: Product Promises; architectural invariants; component contracts; valuable implementation-level properties; replaceable mechanisms; historical workarounds; redundant or obsolete assertions (S4 §3).
- Three categories of assurance: universal promises and guarantees; reference-configuration guarantees; implementation-specific tests (S1 §8).
- An identifier is not a ratified Product Promise (S1 §8).
- Seven candidate fitness criteria (DIR §9): introduce a mission type without modifying the engine; execute a non-software Mission without software-specific lifecycle assumptions; change hierarchy and terminology without changing execution semantics; delegate work-package fulfilment recursively to another Mission; recover pending progression from authoritative events; introduce a presentation surface without a competing state model; change storage arrangements without changing coordination semantics.
- Unsupported governance semantics are not silently discarded (DIR §5).

**Evidence**

- 17 §5.1: the promise inventory. Two pages in the central store; 87 identifiers outside it; none for a Mission, a work package, a transition, a review or a landing [read, re-checked].
- 17 §5.3: each fitness criterion against existing promises; criteria 3 and 4 have none anywhere.
- [11-test-suite-recovery-strategy.md](../11-test-suite-recovery-strategy.md): 41 guarantees, GP-01 to GP-41, inferred from tests. The proposal to place them in Wayfinder was withdrawn (19 D3-1).
- 19 §2.4: nine documented capabilities, a human accepting the Mission among them, have no catalogue entry.

**Open**

- Who ratifies a Product Promise and a cross-component guarantee (Q38; 19 Q11, Q15).
- Whether identifiers outside the promise store are promises (Q39).

## 8. Allocation of expectations to bounded contexts

**Decided**

- Quality attributes and acceptance criteria "can then be distributed to the different repositories, according to their respective responsibilities and bounded contexts" (S2).
- Expectations may be translated and distributed with source and revision provenance, without direct coupling. Design-time consistency verification is desirable where useful. Components stay independently buildable and operable (S3 item 4; S4 §4).
- Distribution does not establish authority (S4 §4).

**Evidence**

- 19 §3.2: both advocates agreed on allocation: an identifier and the repositories that owe a check, no text delivered. Not a decision.
- 19 §3.4: the allocation check does not exist; nothing in doc-kitty fails a stale page [relayed].
- 18 §F, "lightest rule": one home record per cross-repository subject, pointers elsewhere (a proposal).

**Open**

- Whether an authority index is generated or hand-written (19 D3-5).

## 9. What is preserved and what is not

All rows **Decided**.

| Preserved | Not preserved by obligation | Source |
|---|---|---|
| Intended capabilities and guarantees | Their current implementation | S1 §2 |
| The guarantees of the reference Git provider | Their elevation into universal engine semantics | S1 §7 |
| The intent of `kitty-specs` and `kitty-ops`: decisions and documentation next to the code | The fixed physical location | DIR §8 |
| Protection against meaningful failure scenarios | Tests of a previous implementation's internal structure | S1 §8 |
| Historical records, as history | Their normative authority | S1 §3 |
| The intent of the design | Every existing mechanism | DIR §10 |

Also **Decided**: the existing implementation "must earn its place … through its usefulness, not through the cost already incurred" (S1 §11); there is no commitment to the existing 4.0.0 release trajectory (S1 §1).

## 10. The nine-state lifecycle

- **Decided**: the nine-state software-development work-package lifecycle is "a reference configuration, not a universal domain requirement" (DIR §3; S1 §5). It is not recreated through mandatory semantic aliases (S1 §5).
- **Recorded**: Charter's contracts hold a `lifecycle` kind and a `guard` kind; the foundation pack ships the nine-state lifecycle and five guards as data (17 §0 item 1 [executed, re-checked]).
- **Found**: core does not read those definitions (17 §0 item 1). The nine names are fixed in Events in nine places and in 71 core source files; several rules depend on a name, such as a dependency being satisfied at `approved` (17 §0 item 4).
- **Open**: which meanings of a state the engine fixes without knowing its name (Q2); the end state of the six built-in guards (Q10).

## 11. Human in Charge

- **Decided**: Human in Charge "remains a foundational product principle". Human authority, participation and approval are distinct. Humans determine objectives, governance and delegated authority; within it a Mission may be wholly automated. Explicit approval is required where governance demands it, not as a mandatory transition in every lifecycle (S1 §6).
- **Open**: who certifies the guarantees of a custom mission type (Q11, residual per the triage); what makes an executor's report count (Q17).

## 12. Wayfinder's nature

- **Decided**: an authoritative, ecosystem-level architectural knowledge repository on Doc Kitty conventions (S2; S4 §4). A design-time coordination service, not a runtime or code-level dependency (S3 item 4; S4 §4). Approval gives authority; distribution does not. The approval and knowledge lifecycle is set at inception (S4 §4).
- **Found** (19 §3.5): whether `spec-kitty/wayfinder` already exists was not checked. The planning and QA repositories are private; core, Charter, Events, open-packs and doc-kitty are public [checked]. The one earlier architecture site, in the planning repository, had its last commit on 2026-09-27 and is "not binding" until ratified [checked].

## 13. Questions still open for Wayfinder's inception

| Question | Source |
|---|---|
| Which single act makes a page approved, and who performs it? | 19 Q13; S4 §4 |
| Do the founding records bind sentence by sentence? | 19 D3-2, Q14 |
| Does "approved current architecture" include components as built? | 19 Q12 |
| Who ratifies cross-component guarantees; is a user-observable one always a Product Promise? | 19 D3-3, Q15; Q38 |
| Who ratifies the 41 catalogue sentences and their categories? | 19 Q11 |
| Are identifiers outside the promise store promises? | Q39 |
| Is the planning repository's v0.11 architecture marked historical at founding? | 19 Q16 |
| Which investigation files move, and when? | 19 D3-6, Q17 |
| Is the authority index generated or hand-written? | 19 D3-5 |
| How does a public pointer resolve to a promise in a private store? | 19 §3.4 |
| Which component judges a transition? | Q4 |
| Which meanings of a state does the engine fix? | Q2; 18 §I |
| What makes an executor's report count? | Q17 |
| Does a running Mission keep the definition it started with? | Q24 |
| What does a neutral readout contain, and which does a surface use? | Q7, Q26 |
| Are ledger and artefact locations ruled separately; which records stay in the code tree? | Q31, Q32 |
| How are the seven responsibilities packaged and deployed? | DIR §2 |

The other open questions of file 17 are in [18-questions-triage.csv](../18-questions-triage.csv).
