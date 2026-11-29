---
doc_status: draft
updated: '2026-11-29'
---

# Consolidated writeup of the architecture recovery investigation

## 0. What this document is and is not

**What it is.** One self-contained account of the investigation that the product owner and architect closed on 2026-11-29. It consolidates three part papers under [writeup/](writeup/) and the closure, [20-closure.md](20-closure.md). It is for whoever sets up `spec-kitty/wayfinder`, the ecosystem-level architectural knowledge repository.

**What it is not.** It is not a design, a plan or a list of work. Wayfinder's design baseline is the system description from the architect's own discussions with Kira, which is not in this repository (S4 §4). This document is reference evidence beside that baseline. The intended architecture is not to be assembled from historical objections, constraints, existing decision records and tracker issues (S4 §4). No usage figures exist and no proxy metric is used (S4 §5). Nothing here adds to the record.

**The governing documents**, oldest first, all verbatim under [direction/](direction/):

| Short name | Document |
|---|---|
| DIR | The direction debrief, [direction-2026-11-29.md](direction/direction-2026-11-29.md) |
| S1 | The planning reset steer, [steer-2026-11-29.md](direction/steer-2026-11-29.md) |
| S2 | The response to the planning reset, [steer-2026-11-29b.md](direction/steer-2026-11-29b.md) |
| S3 | The answers to the final report's first four decisions, [steer-2026-11-29c.md](direction/steer-2026-11-29c.md) |
| S4 | The final steer, [steer-2026-11-29d.md](direction/steer-2026-11-29d.md) |
| CL | The closure, [20-closure.md](20-closure.md) |

**Which prevails.** Where documents differ, the later prevails: S4, then CL, then `19`, `18`, `17`, then `15` and earlier. `17`, `18` and `19` are [the reconciliation](17-direction-reconciliation.md), [the planning reset](18-planning-reset.md) and [the dialectic record](19-dialectic-record.md). Section 5.2 lists the earlier statements to disregard.

**How statements are marked.** Each statement carries one of four kinds.

| Kind | Meaning |
|---|---|
| **Decided** | Stated by the product owner and architect; the document and section are cited |
| **Recorded** | Held by an authoritative record in a repository; cited as the source paper cites it |
| **Found** | Reported by the investigation; the file is cited |
| **Open** | A question nobody answered |

A found statement carries the grade its source gives: **read** at the source; **checked** by a read-only count, listing, re-run or disposable-clone experiment; **relayed** from an input not re-checked; **estimate**, an inference or extrapolation. Source papers that write "executed" are rendered here as checked, and "inferred" as estimate. An agreement between two advocates in a dialectic is a finding, not a decision.

**Reading aids.** A file number such as `17` means the file of that number in this folder. `W/` is `docs/reports/wayfinder-reconnaissance/2026-11-28/`, the first reconnaissance. "Q1" to "Q41" are the questions of [17-questions.csv](17-questions.csv), triaged in [18-questions-triage.csv](18-questions-triage.csv); "19 Q" and "D1-" to "D3-" numbers are from `19`. Repository prefixes are the sources' own: `core:` spec-kitty, `CH:` spec-kitty-charter, `EV:` spec-kitty-events, `OP:` spec-kitty-open-packs, `QA:` spec-kitty-qa. The domain object is a Mission; a work package is a unit of work inside one.

## 1. What was decided

Everything in this section is **Decided** unless marked. Open points refer to the rows of the table in section 4.

### 1.1 Who is authoritative for what

| Concern | Authority | Source |
|---|---|---|
| Governance, doctrine, mission definitions, lifecycle definitions, assets | The Charter repository: documentation, contracts, decisions, tracker | S1 §3 |
| Event contracts, persistence, replay, projections, event communication | The Events repository, likewise | S1 §3 |
| Mission coordination and progression | Mission Engine (a logical responsibility; section 1.3) | S1 §3 |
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

Component authority stays subject to the product direction. Conflicts go through five steps: identify the decisions and their scopes; determine which authority owns the concern; establish whether the older decision still applies; bring unresolved cross-component conflicts to the architect or product owner; supersede obsolete decisions explicitly (S1 §3).

**Found.** Both advocates in the Wayfinder dialectic placed Wayfinder as the home of the seventh row only, changing no component's authority (`19` §3.2, §7). Sixteen candidate conflicts between rulings across repositories were listed; seven supersessions were recommended and none performed (`18` §F; [18-authority-conflicts.csv](18-authority-conflicts.csv) [relayed; two rows re-read]).

### 1.2 Vision

- Spec Kitty is "a domain-agnostic system for effective work coordination and execution". Software development is one application, not the defining domain (DIR §1).
- "Coordinate through contracts, collaborate through events, specialise through configuration" (DIR §2).
- DIR establishes intended direction and authorises no implementation (DIR §10).

**Found.** `17` §1 lists the existing capabilities that support the direction and whether core reads each. `17` §0 item 3 and §6 found three sentences of DIR not to hold as written; S1 §4.2 to §4.4 then gave the reading of each. **Open:** row 2.

### 1.3 System boundaries and responsibilities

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
- Earlier decisions that stand: the Charter and Events repositories are the primary authorities for their concerns and core is a consumer; contracts that would foreclose the direction are not finalised (CL §1; S1 §3, §7).

**Found.** `17` §2 lists mechanisms that obstruct the direction; `17` §8 gives eight topics, each with what exists, what is essential and what is open; `18` §I holds a first candidate for the smallest coordination semantics, put as a question to the architect. **Open:** rows 11 to 13, 15, 17.

### 1.4 Approved current architecture

- Wayfinder will describe the "approved current architecture" (S2; S4 §4).
- Explicit architectural approval establishes authority (S4 §4). This investigation does not carry it (S4 §4).

**Found.** Both advocates read the phrase as responsibilities, authorities and decisions in force, with no description of a component as built (`19` §3.2). Section 2 holds the system as found. **Open:** rows 1 and 3.

### 1.5 Intended architecture and evolution

- The intended architecture is not constructed "by aggregating historical objections, implementation constraints, existing ADRs and outstanding tracker issues" (S4 §4).
- Mission phases and work-package lifecycles are configurable state machines defined through Charter mission types (DIR §3).
- Transitions can require actions and verifications, provisioned through Charter's "asset" kind. Waiting is a logical condition. Lifecycle state is distinct from a pending transition execution; verification failure from infrastructure failure. A refusal does not imply reversal of side effects (DIR §4).
- Physical storage of Mission records is configurable; records stay durable, shared and traceable. Colocated directories, separate refs and separate repositories are candidates, not selected (DIR §8).
- Mission progression stays derivable from the authoritative event ledger; no competing authoritative operational state store (DIR §9).
- Six contract areas are named for review before they are finalised, among them closed lane, phase and topology enumerations (S1 §7).
- A failed experiment shows a limit of the implementation or contracts, not that the generic engine is unjustified (S1 §4.5).
- No decision to rewrite core, and no commitment to indefinite incremental remediation. A bounded comparative implementation needs separate authorisation (S1 §11).
- The nine-state software-development work-package lifecycle is "a reference configuration, not a universal domain requirement" (DIR §3; S1 §5). It is not recreated through mandatory semantic aliases (S1 §5). Section 2.7 gives what was found about it.
- The 4.x sequence is provisional (S4 §6; section 3.2).

**Found.** `17` §3.5 lists eight contracts or surfaces about to freeze, each with a protective act (a proposal). `18` §H lists seven small experiments and what a failure of each would show; none was run. Planned design as required or optional Wayfinder content was disputed (`19` D3-4); S4 §4 lists "intended architecture and evolution" among what Wayfinder describes. Twenty-two of the 41 questions were triaged as belonging only to later recovery or replacement (`18` §E.1). **Open:** rows 12 to 16.

### 1.6 Quality attributes

- Wayfinder holds the architectural quality attributes (S2; S4 §4).
- Six principles of operator experience (S1 §9): progressive disclosure; interaction economy; expressive coherence; deliberate friction; interaction continuity; enjoyability, "an independent quality attribute".
- The operator need not understand worktrees, event persistence or service deployment to commission straightforward work (S1 §9).

**Found.** Both advocates agreed the S1 §9 principles are Wayfinder content (`19` §3.2). **Open:** row 18.

### 1.7 Higher-level invariants and acceptance criteria

- The first concern is what must be guaranteed; the second is how confidence is established. The objective is architectural freedom with appropriate assurance, neither test deletion nor the preservation of every test (S4 §3).
- Seven kinds are distinguished: Product Promises; architectural invariants; component contracts; valuable implementation-level properties; replaceable implementation mechanisms; historical workarounds; redundant or obsolete assertions (S4 §3).
- Three categories of assurance: universal promises and guarantees; reference-configuration guarantees; implementation-specific tests (S1 §8).
- Higher-level invariants and acceptance criteria are set through Wayfinder before substantial reconstruction of assurance (S4 §3).
- A test may be removed, rewritten, consolidated, relocated or replaced while its implementation exists, once its necessity and the effect on assurance have been considered. Tests and mechanisms need not retire together (S4 §3).
- An identifier is not a ratified Product Promise (S1 §8).
- Seven candidate fitness criteria (DIR §9): introduce a mission type without modifying the engine; execute a non-software Mission without software-specific lifecycle assumptions; change hierarchy and terminology without changing execution semantics; delegate work-package fulfilment recursively to another Mission; recover pending progression from authoritative events; introduce a presentation surface without a competing state model; change storage arrangements without changing coordination semantics.
- Unsupported governance semantics are not silently discarded (DIR §5).
- Capabilities and guarantees are preserved; implementations are not (CL §1; S1 §2).

**Found.** Section 2.8 holds the promise inventory and the guarantee catalogue. Each fitness criterion was set against existing promises; criteria 3 and 4 have none anywhere (`17` §5.3). The proposal to place the 41 catalogue guarantees in Wayfinder was withdrawn (`19` D3-1). **Open:** rows 4 to 6.

### 1.8 Allocation of expectations to bounded contexts

- Quality attributes and acceptance criteria can then be distributed to the different repositories, according to their respective responsibilities and bounded contexts (S2, paraphrased).
- Expectations may be translated and distributed with source and revision provenance, without direct coupling. Design-time consistency verification is desirable where useful. Components stay independently buildable and operable (S3 item 4; S4 §4).
- Distribution does not establish authority (S4 §4).

**Found.** Both advocates agreed on allocation as an identifier plus the repositories that owe a check, with no text delivered (`19` §3.2). The allocation check does not exist; nothing in doc-kitty fails a stale page (`19` §3.4 [relayed]). `18` §F proposes a "lightest rule": one home record per cross-repository subject, pointers elsewhere. **Open:** rows 9 and 10.

### 1.9 Wayfinder's nature, and Human in Charge

- Wayfinder is an authoritative, ecosystem-level architectural knowledge repository on Doc Kitty conventions (S2; S4 §4). It is a design-time coordination service, not a runtime or code-level dependency (S3 item 4; S4 §4). The approval and knowledge lifecycle is set at its inception; the human in charge keeps decision authority (S4 §4).
- Human in Charge "remains a foundational product principle". Human authority, participation and approval are distinct. Humans determine objectives, governance and delegated authority; within it a Mission may be wholly automated. Explicit approval is required where governance demands it, not as a mandatory transition in every lifecycle (S1 §6).
- Decisions rest on qualitative evidence, known usage scenarios, product knowledge and the architect's judgement (S4 §5).
- The investigation is closed. Its artefacts are kept as reference. No further report, dialectic, remediation framework or speculative plan. Branch and lander arrangements are unchanged (S4 §7).

**Found** (`19` §3.5). Whether `spec-kitty/wayfinder` already exists was not checked. The planning and QA repositories are private; core, Charter, Events, open-packs and doc-kitty are public [checked]. The one earlier architecture site, in the planning repository, had its last commit on 2026-09-27 and is "not binding" until ratified [checked]. **Open:** rows 1, 7, 8, 14, 19.

### 1.10 What is preserved and what is not

| Preserved | Not preserved by obligation | Source |
|---|---|---|
| Intended capabilities and guarantees | Their current implementation | S1 §2 |
| The guarantees of the reference Git provider | Their elevation into universal engine semantics | S1 §7 |
| The intent of `kitty-specs` and `kitty-ops`: decisions and documentation next to the code | The fixed physical location | DIR §8 |
| Protection against meaningful failure scenarios | Tests of a previous implementation's internal structure | S1 §8 |
| Historical records, as history | Their normative authority | S1 §3 |
| The intent of the design | Every existing mechanism | DIR §10 |

The existing implementation "must earn its place … through its usefulness, not through the cost already incurred" (S1 §11). There is no commitment to the existing 4.0.0 release trajectory (S1 §1).

## 2. The system as found

Corrections of [14-revisions.md](14-revisions.md), `18` §L and `19` §7 are applied; where an earlier paper was corrected, only the corrected statement appears. Every row is **Found** unless its mark says otherwise.

### 2.1 The repositories and what each holds

| Repository | Holds | Grade | Source |
|---|---|---|---|
| `spec-kitty` (core) | The CLI and the Python of every mechanism: 1,490 files, 524,936 source lines; `specify_cli` holds 77.6% of them | checked | `01` §5; `W/synthesis/component-catalogue.md` |
| `spec-kitty-charter` | The Java charter service, the charter contract and the pack schemas. Java main lines: about 137,000 in one paper, 124,725 in the other | relayed; checked | `01` §5; `W/synthesis/component-catalogue.md` |
| `spec-kitty-events` | A Python package (18.6k lines), two Java services (19.5k main lines), the `mission-status` and `mission-write` contracts | relayed | `01` §5 |
| `spec-kitty-open-packs` | 19 packs: 7 at built-in level, 12 at organisation level; the source of the built-in and internal packs | checked | `W/synthesis/component-catalogue.csv` K23 to K25 |
| `spec-kitty-orchestrator`, `spec-kitty-mcp` | The two known clients of core's orchestrator API (27 verbs, contract 1.31.0) | read | `12` §2, §3.4 |
| `event-router` | The hosted code removed from core, with the registrants of core's status produce seam | relayed | `03` D9.1 |
| `spec-kitty-qa` | The central Product Promise store: two pages | read | `17` §5.1 |

- The records describe core in three different decompositions. Three of five architecture pages say the enforced import chain wins on conflict [read; `W/synthesis/component-catalogue.md`, item 1].
- The read service has no caller in core and the charter service has no client in core [relayed; `01` §5].
- `fleet-kitty` has its own dispatch and workers, and no core document names it. `spec-kitty-go` was not attached [read; same file, item 6; `W/05-status.md`].

Full material: [the W README](../../wayfinder-reconnaissance/2026-11-28/README.md) for the inspected revisions; `W/synthesis/component-catalogue.csv` (47 rows); `W/synthesis/dependency-models.md`.

### 2.2 Capabilities and responsibilities

| Finding | Grade | Source |
|---|---|---|
| The product promise reads as 32 capabilities (C01 to C32); 12 are rated core. Each core capability is carried by three to seven mechanisms today | relayed | `01` conclusion, §2 |
| Of 24 domain rules traced, each is held in 2 to about 40 places; seven are held in more than one repository or language. Three rules were found with one owner that every caller asks | relayed and read | `01` §3 |
| The command layer `src/specify_cli/cli` is 107,407 lines, 20% of core. About a sixth is command wiring | checked | `01` §4 |
| Lifecycle state sits in 17 stores; core's own registry lists 62 state surfaces | relayed | `01` §3 |
| Three documented journeys have no carrier, among them read-only progress for an outsider | relayed | `01` §2 |
| Human in Charge is carried by mechanism at three points: protected-branch refusals, the independence comparison, operator attestations. The actor is a string the caller asserts | relayed | `02` §2, M6 |

Full material: [01](01-capability-and-responsibility-map.md) and its CSV; `needs/needs-and-journeys.md`, `needs/capabilities.csv`.

### 2.3 Essential versus accidental complexity

Essential complexity is what the need requires; accidental complexity is what the implementation adds.

| Finding | Grade | Source |
|---|---|---|
| No assessor found a core capability that should not exist. The problem was placed in the implementation | relayed | `02` conclusion 1 |
| The excess is put at a third to a half of core. The floor: about 110,000 lines that serve no need a simpler mechanism would not meet, plus about 78,000 lines of Python charter that duplicate the Java implementation | estimate | `02` conclusion 2 |
| Each of the eight mechanisms assessed runs three to six generations of its own solution at once | relayed | `02` §3 |
| Seven root causes are named. The first, named independently by four assessors: status and planning artefacts are tracked files on branches that also carry code | relayed | `02` §4 |
| Of 36 proposed removals, the counter-review found 7 where a recorded failure would return | relayed | `02` §5; `challenge/steelman.md` |
| Defects present today: a research Mission cannot pass `gathering`; the programmatic landing door has no claim, gate or rollback | relayed and read | `02` conclusion 4 |

Correction applied: `02` reads the work-package lifecycle as needing about six states. That reading was withdrawn (`14` §1, point 6); the nine-state lifecycle is a reference configuration (section 1.5).

Full material: [02](02-essential-vs-accidental-complexity.md); `mechanisms/M1.md` to `M8.md` with their evidence CSVs.

### 2.4 Duplicated and competing mechanisms

| Finding | Grade | Source |
|---|---|---|
| One shape repeats in every mechanism: a declared, generic mechanism exists, and the older one it was meant to replace still decides on the common path | relayed | `03` conclusion 1 |
| 74 cases fall into ten patterns. The two largest: compensation for the interaction of the tool's own git surfaces (9 cases, five packages, 96,289 lines), and one rule implemented in parallel across languages or repositories (7 cases) | relayed | `03` §1 |
| Parallel implementations: the charter domain (Python 77,725 lines, Java) with no traffic between the two; the lane vocabulary in three to five places; the status fold four times in two languages | relayed | `03` §3 |
| Entry points enforce different rule sets. The source calls this the most dangerous pattern, though small in lines | read | `03` conclusion 3, §5 |
| Built-in mission types bypass the extension mechanism in ten cases | read | `03` §4 |
| The status produce seam has no registrant in core; its registrants are preserved in `event-router` | relayed (corrected in the source) | `03` D9.1 |

Full material: [03](03-duplication-and-competing-mechanisms.md) and its CSV (74 rows); `duplication/catalogue.md`.

### 2.5 What obstructs change

`05` maps obstructions against the candidate architecture of `04`. That candidate was never approved, and the intended architecture is not assembled from this record (S4 §4). The rows remain a list of present arrangements and their dependencies.

**The obstruction map.**

| Finding | Grade | Source |
|---|---|---|
| 58 present arrangements are listed, in eight kinds; `14` adds 19 (O59 to O77) for tests, surfaces and state | relayed and read | `05`; `14` §4 |
| One arrangement sits under at least nine others: the status log is a tracked file on code branches | relayed | `05` conclusion 1, §7 |
| The Java write service is built and released and is not yet bound to core | relayed (wording per `14` §4) | `05` O16 |

**The test suite.** Tests are evidence, not requirements on the successor (section 1.1).

| Finding | Grade | Source |
|---|---|---|
| 4,369 test files, 51,300 to 51,700 test functions. 27% reference a private symbol; 5% enter through the CLI alone | relayed (a count by syntax tree) | `10` §1, §2 |
| About 850 test files write the on-disk layout by hand | relayed | `10` §6 |
| 85 of 345 gate files would die or fail with no invariant violated. 270 were classed by name; none was run | estimate | `10` §2, §5 |
| In disposable clones, removing two topology names failed 49 tests, 31 on the name alone | relayed | `10` §8 |
| The rules given to agents price removal above addition | read | `10` §10 |

**Control surfaces.** A control surface is any door through which a person or a program changes Mission state.

| Finding | Grade | Source |
|---|---|---|
| Core has no application layer. The command function is the operation; other interfaces call it, capture its printed output in five places, or implement the operation again | relayed | `12` conclusion 1 |
| Landing, finalising work packages and recording an analysis report each have a second implementation | read and relayed | `12` §3.1 |
| Three doors move a work package with different guards. Only `move-task` checks that the approver is not the implementer | read | `12` §3.2 |
| The one external client records every transition of a run under one actor | read | `12` §5 |
| Undeclared interfaces: `--json` output, 56 printed git remedies, 62 environment variables of which three lower a guard | relayed | `12` §3.5 |
| The API's landing verb was renamed with no alias; both known clients still call the former name | read | `12` §3.4 |

Full material: [05](05-obstruction-map.md), [10](10-test-suite-obstruction-map.md), [12](12-control-surface-consolidation.md), each with a CSV; `tests/` (four papers), `surfaces/`.

### 2.6 State and events

The event ledger is the append-only log `status.events.jsonl`.

| Finding | Grade | Source |
|---|---|---|
| For work packages the ledger is already the authority and is sufficient. For Mission-level state the ledger holds nothing that is read | relayed | `13` conclusion 1, §2 |
| Lanes rebuilt from the log alone agree for 816 of 817 Missions; 148 of 817 committed `status.json` files are not what the log reduces to | relayed | `13` §2 |
| Step position is local to one clone. Acceptance, discard, topology and `mission_number` exist only outside the ledger | relayed | `13` §2 |
| 268 logs hold a row that does not continue the previous one | relayed | `13` §2 |
| The Events registry holds 36 event types; several are written and unread, or registered and unwritten | checked and relayed | `13` §2, §3 |
| Whether accepted work is in the target can be derived from git after a merge, squash or rebase on a forge | checked (disposable clone) | `13` §5 |

**Open:** where the ledger lives was not settled (row 16).

Full material: [13](13-event-sourced-mission-state.md); `state/E1-state-inventory.md` with two CSVs; `state/E2-event-sourced-design.md`.

### 2.7 What Charter and Events declare or release that core does not read

The legacy release includes neither service (S4 §2; section 3.1).

| Finding | Kind, grade | Source |
|---|---|---|
| Charter's contracts hold a `lifecycle` kind, a `guard` kind and an `executable` block on assets. The foundation pack ships the nine-state lifecycle and five guards as data | Recorded; checked | `CH:contracts/packs/schemas/lifecycle.schema.json`, `OP:packs/foundation/`, in `17` §0 item 1 |
| Core reads none of it, and no component runs an asset | Found, checked | `17` §0, §1 |
| 78 of 81 operations are `ready` in Charter's switch-gate register. Core has no charter pin, client or proxy; its launch policy is off | Found, checked | `direction/reset/CHA.md` §0, §2 |
| "The first route switched to the service needs 1.0.0" | Recorded, read | `CH:` ADR-0022 D6, in `CHA.md` §0 |
| Two Charter holds (`CH:` #128, #549) are open. Their named conditions are closed; no lift is recorded | Found, read | `18` §0 |
| No Events service contract is final: `mission-status` is `1.0.0-SNAPSHOT`, `mission-write` is `1.0.1-SNAPSHOT`. The lane vocabulary is a "durable" contract of the released package | Recorded, read | `direction/reset/EVN.md` §0, §1 |
| The ruling on the read service restricts what core launches. No ruling forbids a surface from reading it | Recorded, read (corrected) | `18` §L; `EVN.md` §0 |
| The nine state names are fixed in Events in nine places and in 71 core source files. Several rules hang on a name, such as a dependency being satisfied at `approved` | Found, relayed and checked | `17` §0 item 4, §2 |

**Open:** rows 11 to 13.

Full material: `17` §1, §2, §4; `18` §B, §D, §F; `direction/work/`; `direction/reset/`.

### 2.8 What the system is expected to guarantee

**The guarantee catalogue.** [11](11-test-suite-recovery-strategy.md) §2 states 41 guarantees, GP-01 to GP-41, inferred from tests, each as one sentence a test can assert without naming a present mechanism.

| Finding | Grade | Source |
|---|---|---|
| 22 are asserted at a behavioural boundary today (six of them nightly only), 8 in part, 9 only at function or gate level, 2 nowhere | estimate | `11` conclusion 2 |
| Nine documented capabilities have no entry, among them a human accepting the Mission | relayed | `11` §2.3; `19` §2.4 |
| None of the 41 is ratified | (ungraded) | `19` topic 2, Q11 |

**The Product Promises.** All rows are read or checked (`17` §5.1).

| Set | Where | Count | Status |
|---|---|---|---|
| `PP-0001`, `PP-0002` | `QA:product_promises/` | 2 pages | candidate; no ratifier; both about `init` |
| `PR-CHARTER-GOVERNANCE`, `-REFUSAL`, `-SHARING` | `core:tests/scenarios/charter/PROMISES.md` | 10 | tagged in core; no page |
| `PR-CHARTER-ACTIVATION-001` to `-017` | `core:tests/scenarios/charter-activation/PROMISES.md` | 17 | "PROPOSED, NOT RATIFIED" |
| `PR-EVENTS-*` | six files under `EV:tests/scenarios/` | 43 | local to Events |
| `PR-PACK-*` | tags in `CH:contracts/charter/scenarios/` | 17 | no index, no page |

The central store holds two pages; 87 identifiers live outside it. No promise exists for a Mission, a work package, a transition, a review or a landing. Four identifiers carry two verdicts.

**Sorting into the seven kinds of S4 §3.** No source sorts the 41 guarantees or the promise sets into those seven kinds. They are left unsorted here. The record holds three partial classifications, each the source's own and none made against the seven kinds:

- The 41 guarantees by wording: 14 stated on git, 6 of general intent in git or nine-lane wording, 20 "candidates for universal guarantees", 1 about packaging [estimate; `direction/work/PRM.md` §3.1]. A keyword count of rows naming git landing terms gave 18 and, re-run, 16 [checked; `19` §3.5].
- The 345 gate files by class: 125 "invariant of the intended architecture", 129 hygiene, 62 "obsolete or transitional mechanism", 15 "pins the present structure", 14 "past incident" [estimate; `10` §5].
- The 43 Events rows are called "conformance statements for an integrator, not promises to a user" [read; `PRM.md` §2.2].

Full material: `11` §2; `direction/work/PRM.md` with `PRM-promises.csv`; `W/synthesis/quality-attributes-invariants-scenarios.md`.

### 2.9 The first reconnaissance

`W/` is a read-only study with measures and thresholds fixed before measurement (`W/01-pre-registration.md`).

| Finding | Grade | Source |
|---|---|---|
| 18 workstreams produced 414 finding records (393 observations, 21 interpretations) and 24 mutation patches | (ungraded) | `W/05-status.md` |
| The review sampled 162 findings: 141 reproduced, 15 with a difference, 5 wider than their evidence, 1 mislabelled, 0 not reproduced | checked | `W/05-status.md` |
| A research Mission stalls at a guard with no documented producer; a reviewer replayed it (PX-01) | checked | `W/evaluation/verdict-ledger.csv` |

The hypotheses and their outcome (`W/evaluation/verdict-ledger.csv`). Every verdict stands "with reservations" in the evaluation unless noted. For H04 the evaluation says the synthesis label "partial" does not stand.

| Id | Hypothesis | Synthesis | Review |
|---|---|---|---|
| H01 | Local fixes eroded orthogonality | inconclusive | inconclusive |
| H02 | Mission-local acceptance misses ecosystem regressions | inconclusive | inconclusive |
| H03 | Conceptual boundaries exceed implementation boundaries | supported | supported, qualified |
| H04 | Extraction has not consistently achieved independence | inconclusive | inconclusive |
| H05 | Compatibility sediment accumulated | supported | inconclusive (overturned) |
| H06 | Architectural knowledge is fragmented | supported | supported |
| H07 | Execution infrastructure is comparatively immature | contradicted | contradicted, low robustness |
| H08 | Technology-agnostic invariants are viable | inconclusive | contradicted (overturned) |

For H08 the evaluation says the synthesis verdict does not stand as derived. Where the verdicts differ, the decision was left to the architect and is not recorded as taken (row 20). The rulings that would move a verdict are in `W/synthesis/open-human-decisions.md`, section A.

Full material: `W/findings/` and `W/evidence/` per workstream; `W/synthesis/`; `W/review/`; `W/evaluation/`; `W/dialectic/`; `W/report/wtf-is-up-with-the-spec-kitty-architecture.md`.

## 3. The two tracks and the four open release decisions

Two tracks proceed (S4 §6): the legacy release, and 4.x architectural development. The sequence is "a provisionary direction, not an immutable implementation schedule".

### 3.1 The legacy release track

**Decided.**

| Point | Decision | Source |
|---|---|---|
| Objective | A stable, independently versioned development instrument for work on 4.x; consumers also get an update. The successor is not required to build itself. The instrument and the successor's source baseline are distinct concerns | S4 §1 |
| Number | Secondary. The least disruptive viable numbering; no substantial remediation to fit a number | S4 §1 |
| Path | Conclude pending work; a tagged release candidate; qualification; a non-candidate release from the qualified baseline through "the existing manual branch-selection mechanism", if stable enough; publication on GitHub and PyPI; the development environment pinned to it | S4 §1, §6 |
| Compatible configuration | Open-packs stays pinned before the Charter contract alignment. The new pack and event contracts are not activated. No Charter service and no Events service integration. The existing Events package dependency is not service integration. Core's incompatibility with the new contracts does not oblige integration before release | S4 §2 |
| Pending work | The lander stays responsible for pending pull requests | S4 §2 |
| Qualification | Separate product defects from failures caused by premature integration, incompatible configurations and experimental control surfaces. Weigh known data-loss defects and unfinishable supported workflows. A green nightly alone does not show fitness | S4 §2 |

**Facts that bear on it.**

| Fact | Kind, grade | Source |
|---|---|---|
| `main` carries version `4.0.0rc9`; 1,391 commits since `v4.0.0rc8` | Found, checked | CL R1; `19` header |
| Published: candidates rc1 to rc8, none yanked. Latest stable: 3.2.7 (2026-09-09); core's charter records 3.x as closed. `4.1.5` and `4.2.0a1` were published and yanked in April 2026 | Found, checked | `19` §1.5 |
| The release workflow starts on any pushed tag shaped `v*.*.*`; its check refuses a version not above the latest tag | Found, checked | `19` §1.4, §1.5 |
| It enforces a green nightly unless the operator records a waiver | Found, relayed | `18` A.3; CL R4 |
| Upgrade selection keeps a step only when its target is at or below the run's target; 28 steps declare a `4.0.0rcN` target; an upgrade refuses a target below the project's stamp; six ecosystem repositories are stamped rc8 or rc9 | Found, checked | `19` §1.5 |
| The two pack pins require core `>=4.0.0rc7,<5` and `>=4.0.0rc8,<5` | Found, checked | `19` §1.5 |
| Core's pack pins are frozen until the Charter service is integrated (operator rulings, `core:` #7610, #6987); core 4.0.0rc9 cannot load the newer pack descriptor | Recorded, read | [16-tracker-triage.md](16-tracker-triage.md) §3.1 |
| The nightly on `main` failed six runs in a row (111 to 116). One shard times out, cause not established | Found; the runs checked, the timeout relayed | `19` §1.5; `18` A.1 |

Not traced: the record does not describe the manual branch-selection mechanism.

### 3.2 The 4.x track

**Decided, provisional sequence** (S4 §6). Establish Wayfinder; define architectural invariants and acceptance criteria; revise the assurance doctrine and reconstruct test surfaces as appropriate; remediate the friction-inducing core and CLI implementation; finalise and integrate the Charter service; deliver a 4.x pre-release; integrate the Events service; reassess the remaining core implementation against the intended architecture.

**Decided, assurance** (S4 §3). The position of section 1.7 applies. In addition: the agents' testing doctrine is revised early, so that their instructions do not perpetuate the existing implementation constraints. The work is 4.x work, may run beside the legacy qualification, and need not merge into the legacy line.

### 3.3 What the tracker triage offers, as pointers

**Found** ([16-tracker-triage.md](16-tracker-triage.md)); proposals only, nothing written to any tracker. 1,307 open issues in five repositories: 802 bodies read, 505 rows resting on title, labels and milestone. Proposed: keep 691, hold 226, link 192, edit 158, merge 32, split 7, close when a step lands 1, close now 0; 42 additions.

The triage was made against the plan of `15`; its track letters are that plan's. The record holds no mapping of its rows onto the two tracks, and no row is assigned to a track here.

| For | Where |
|---|---|
| Defects that hurt a user today (the issues of R2 to R4 among them; none re-tested, `16` §11); pull requests in flight | `16` §6, §5 (end); `18` A.1, A.2 |
| Service gate items against tickets (nine with none); holds, edits, additions, epics | `16` §4, §5, §7 to §9; [16-proposed-additions.csv](16-proposed-additions.csv) |
| Operator rulings found in the tracker | `16` §3; corrected readings in `18` §L |
| Every issue | [16-tracker-triage.csv](16-tracker-triage.csv); `tracker/` |

### 3.4 The four open release decisions

**Recorded** in CL §2 and reproduced from it. Each is the product owner's. None needs further investigation. The bracketed grades are the closure's; section 3.1 gives the finer grade where the source separates two facts.

**R1. The number.** The steer delegates the choice of the least disruptive viable numbering; it is returned here because it differs from the earlier "3.x" wording.

| Option | What it takes | Consequence |
|---|---|---|
| **Candidate `4.0.0rc9`, release `4.0.0`** (recommended as least disruptive) | No code change. `main` already carries `4.0.0rc9`; upgrade steps, the release check and both pack pins already assume the 4.0.0 line [`19` section 1.5, checked]. | The name 4.0.0 goes to the legacy implementation. The successor's pre-releases take a later 4.x number. A `4.1.5` was once published and yanked, so the successor's numbers should start above it or be chosen with it in mind [`19` section 1.5, checked]. Users of the eight candidates upgrade normally. |
| Candidate and release under 3.x (for example `3.3.0`) | Two code changes in the upgrade engine and the release check; 28 upgrade steps carry a 4.0.0 target and would otherwise not run [`19` section 1.2 and 1.5, checked]. | Keeps 4.0.0 for the successor. Projects already upgraded by a 4.0.0 candidate refuse the lower version; those users stay on the eighth candidate. This is the "remediation to fit a number" the steer advises against. |

**R2. Two known data-loss defects.** `core:` #7300 (a commit on the coordination branch during a first `consolidate` can be deleted while the command reports success) and `core:` #7887 (a squash landing rewrites `status.json` of other landed Missions) [`18` A.2, relayed]. Fix before the non-candidate release, or release with both stated as known limitations. Whether either also occurs in 3.2.7 was not established; if it does, the release is no worse than what consumers have.

**R3. Two supported workflows that cannot finish.** A research Mission cannot pass `gathering` and a documentation Mission cannot pass `generate`; neither can be accepted (`core:` #4221, #4034, #4906) [`18` A.2, relayed]. Fix during the candidate period, or release with two of the four built-in Mission types stated as not completable.

**R4. `core:` #7881 and the red nightly.** #7881 (`accept` deletes the lane branch of a work package cancelled with no work; `consolidate` then fails) carries the ruling "consolidate is a must; if core needs a hotfix, it is to be done" and has no owner [`18` A.1]. Fix it, or withdraw the ruling on the issue. Separately, the nightly failed six runs in a row and one test shard times out for a cause nobody established [six runs: `19` section 1.5, checked; shard timeout: `18` A.1 and A.3, relayed]; the release workflow enforces a green nightly unless the operator records a waiver. Decide: repair, or waive for the candidate.

**Two checks**, not decisions, for whoever qualifies the release (CL §2):

1. That the candidate's failures are sorted into product defects and effects of premature integration (S4 §2).
2. That core's optional `spec-kitty-services` extra and its read-service pin, which exist on `main` today for CI, ship nothing that amounts to service integration (S4 §2) [`pyproject.toml`, `pins/`, read].

## 4. Open questions for Wayfinder's inception

All rows are **Open**. Duplicates across the parts are merged; the release decisions R1 to R4 are in section 3.4 and are not repeated. The other open questions of `17` are in [18-questions-triage.csv](18-questions-triage.csv).

| # | Question | Source |
|---|---|---|
| 1 | Which single act makes a page approved, and who performs it? | `19` Q13; S4 §4 |
| 2 | Do the founding records bind sentence by sentence? | `19` D3-2, Q14 |
| 3 | Does "approved current architecture" include a description of components as built? | `19` Q12 |
| 4 | Who ratifies a Product Promise and a cross-component guarantee; is a user-observable one always a Product Promise? | `19` D3-3, Q15; Q38 |
| 5 | Who ratifies the 41 catalogue sentences and their categories? | `19` Q11 |
| 6 | Are identifiers outside the promise store promises? | Q39 |
| 7 | Is the planning repository's v0.11 architecture marked historical at founding? | `19` Q16 |
| 8 | Which investigation files move, and when? | `19` D3-6, Q17 |
| 9 | Is the authority index generated or hand-written? | `19` D3-5 |
| 10 | How does a public pointer resolve to a promise in a private store? | `19` §3.4 |
| 11 | Which component judges a transition? | Q4; `18` D.4; `EVN.md` §0 |
| 12 | Which meanings of a state does the engine fix without knowing its name; what is the smallest stable set of coordination semantics that S1 §5 asks to be identified? | Q2; `18` §I |
| 13 | What is the end state of the six built-in guards? | Q10 |
| 14 | Who certifies the guarantees of a custom mission type (residual per the triage); what makes an executor's report count? | Q11; Q17 |
| 15 | Does a running Mission keep the definition it started with? | Q24 |
| 16 | Where does the ledger live (a ref no checkout holds, or a tracked file on the Mission branch); are ledger and artefact locations ruled separately; which records stay in the code tree? | `13` §12; `14` §1; Q31, Q32 |
| 17 | What does a neutral state readout contain, and which readout does a surface consume? | Q7, Q26 |
| 18 | Can a user who never types a git command run a Mission on the reference provider? | Q35 |
| 19 | How are the seven responsibilities packaged and deployed? | DIR §2 |
| 20 | Which verdict stands for H05 and H08 of the first reconnaissance, where synthesis and review differ? | `W/05-status.md` |

## 5. How far to trust it, and where everything is

### 5.1 Limits

- Neither service was built or run. The Java repositories were read by listing, schema and record, not class by class.
- Nothing was run: no release, no upgrade of a 3.2.7 project, no reproduction of a defect (`19` §9).
- Evidence is representative. Counts are pointers, not measurements of excess; sizes of deletions are estimates.
- Test samples are 30 to 56 per assessor. No gate and no whole test directory was run.
- Tracker rulings are relayed unless a row says read.
- No usage figures exist, and none is used here (S4 §5).
- Each paper states its own limits.

Lapses and corrections the record itself states:

- The outside observer's prediction control was abandoned after disclosure (`W/05-status.md`).
- Twenty process deviations, most undeclared, among them steering in briefs and blind arms that were not blind; none found to invalidate a result (`W/evaluation/process-evaluation.md`).
- The review overturned two hypothesis verdicts, H05 and H08 (`W/evaluation/validity-evaluation.md`).
- Evidence files were altered after the review to pass repository gates, and their hashes replaced (`W/05-status.md`).
- Three first-edition decisions were withdrawn as already ruled (`14` §1).
- The tracker held operator rulings the plan lacked; seventeen items of `15` were amended ([15-revised-plan.md](15-revised-plan.md), Amendment 1).
- Nine earlier statements about Charter, Events and core records are corrected (`18` §L).
- Dialectic papers understated the nightly failures and a migration count; three pairs of rebuttals crossed (`19` §1.3, §1.5, §9).

### 5.2 Statements to disregard

`18` §L and `19` §7 list earlier statements to disregard; they are not repeated here. The final steer superseded the following (**Recorded**, CL §1; each row was checked against the cited file by the writer of part 3).

| Earlier statement | Now |
|---|---|
| "Freeze general remediation of core, then Charter integration" as one line of work (`18` §0, A.4) | Two tracks. The freeze describes the legacy line; remediation of core and the CLI is 4.x work |
| "Test restructuring" among what may not merge after the stop (`18` A.4) | Applies to the legacy line only; expected work on 4.x |
| Tests retire together with their mechanism (`19` §2.2 for the Charter tests; §8 row 6 as the general default, with D2-1 left "narrowed") | Not a requirement. The agreed first acts stand: doctrine first, guarantees before reconstruction |
| The stop tag is `v4.0.0rc9` (`18` A.3), then "the latest 3.x release" in two readings (`19` topic 1) | The number is secondary; least disruptive viable. See R1 |
| Wayfinder founded from the investigation's catalogue and constraints (`dialectic/3A-position.md`; withdrawn by its author, `19` D3-1) | The baseline is the architect's system description; the investigation is evidence |
| Usage by version as what would settle whom a stable release serves (`19` D1-4) | Withdrawn as a question |
| Reading lifecycle definitions from the pack, the Charter holds, the switch on a contract below 1.0.0, the Events safeguards (`18` decisions 3 to 6) | 4.x track; none bears on the legacy release |

No row cites `15`; `18` had already superseded it as a plan ([00-mandate-and-rulings.md](00-mandate-and-rulings.md)). The candidate architecture of `04` was never approved (section 2.5).

### 5.3 Index of the durable artefacts

All on branch `claude/spec-kitty-arch-reconnaissance-fdeicj` of `spec-kitty/spec-kitty` (pull request #7906, with the lander) (CL §3). Newest first; the stages ran in the reverse order, from the first reconnaissance (2026-11-28) to the closure (2026-11-29). Links are relative to this folder.

| What | Where |
|---|---|
| The governing documents, verbatim | [direction-2026-11-29.md](direction/direction-2026-11-29.md), [steer-2026-11-29.md](direction/steer-2026-11-29.md), [steer-2026-11-29b.md](direction/steer-2026-11-29b.md), [steer-2026-11-29c.md](direction/steer-2026-11-29c.md), [steer-2026-11-29d.md](direction/steer-2026-11-29d.md) |
| The closure | [20-closure.md](20-closure.md) |
| The three part papers of this writeup | [part 1](writeup/part-1-direction-and-boundaries.md), [part 2](writeup/part-2-system-as-found.md), [part 3](writeup/part-3-tracks-and-decisions.md) |
| Final report (Markdown source; the PDF was handed over and is not committed) | [wtf-now-for-spec-kitty.md](report/wtf-now-for-spec-kitty.md), [traceability-final.csv](report/traceability-final.csv) |
| Dialectic on the three additions | [19-dialectic-record.md](19-dialectic-record.md), [19-disagreements.csv](19-disagreements.csv), twelve papers under [dialectic/](dialectic/) |
| Planning response and its triage | [18-planning-reset.md](18-planning-reset.md), [18-questions-triage.csv](18-questions-triage.csv), [18-plan-rows-triage.csv](18-plan-rows-triage.csv), [18-authority-conflicts.csv](18-authority-conflicts.csv) |
| Reconciliation of the direction | [17-direction-reconciliation.md](17-direction-reconciliation.md), [17-questions.csv](17-questions.csv), [17-plan-against-direction.csv](17-plan-against-direction.csv); working papers under [direction/work/](direction/work/) and [direction/reset/](direction/reset/) |
| Tracker triage (1,307 issues; proposals only) | [16-tracker-triage.md](16-tracker-triage.md), [16-tracker-triage.csv](16-tracker-triage.csv), [16-proposed-additions.csv](16-proposed-additions.csv), slices and per-slice papers under [tracker/](tracker/) |
| Earlier plan and review squad (superseded as a plan) | [15-revised-plan.md](15-revised-plan.md), [squad/](squad/) |
| Recovery assessment, deliverables 01 to 14 | [01](01-capability-and-responsibility-map.md) to [14-revisions.md](14-revisions.md); working material under `needs/`, `mechanisms/`, `duplication/`, `candidates/`, `challenge/`, `tests/`, `surfaces/`, `state/` |
| Test suite: obstruction map, guarantee catalogue (41 entries) | [10-test-suite-obstruction-map.md](10-test-suite-obstruction-map.md), [11-test-suite-recovery-strategy.md](11-test-suite-recovery-strategy.md) |
| Rulings R1 to R30 and the record of what governs | [00-mandate-and-rulings.md](00-mandate-and-rulings.md) |
| Every brief given to a subagent | [dispatch/](dispatch/), [direction/briefs/](direction/briefs/) |
| First reconnaissance: 414 findings with raw evidence, synthesis, review, evaluation, dialectic, report | [wayfinder-reconnaissance/2026-11-28/](../../wayfinder-reconnaissance/2026-11-28/README.md) |
