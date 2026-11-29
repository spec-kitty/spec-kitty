---
doc_status: draft
updated: '2026-11-29'
---

# Part 2. The system as found

This part is a digest of the evidence about the inherited system. It is for a reader who will describe the current architecture in Wayfinder and needs to know what the record holds and where. It adds no finding. It is reference evidence, not a design baseline (decided: final steer, section 4).

**How to read it.** `A/` is `docs/reports/architecture-recovery-assessment/2026-11-28/`. `W/` is `docs/reports/wayfinder-reconnaissance/2026-11-28/`. Repository prefixes are the sources' own: `core:` spec-kitty, `CH:` spec-kitty-charter, `EV:` spec-kitty-events, `OP:` spec-kitty-open-packs, `ORC:` spec-kitty-orchestrator, `QA:` spec-kitty-qa.

Each statement carries a kind and a grade.

| Mark | Meaning |
|---|---|
| D | decided by the product owner; the direction or steer is cited |
| R | recorded in an authoritative record of a repository, cited as the source paper cites it |
| F | found by the investigation; the file under `A/` or `W/` is cited |
| O | open: a question nobody answered |
| read | the source paper read it at the source |
| checked | the source paper ran a read-only check (a count, a listing, a disposable-clone experiment) |
| relayed | the source paper carries it from an input it did not re-check |
| estimate | an inference or extrapolation of the source paper |

Corrections of `A/14-revisions.md`, `A/18-planning-reset.md` section L and `A/19-dialectic-record.md` section 7 are applied. Where an earlier paper was corrected, only the corrected statement appears.

## 1. The repositories and what each holds

| Repository | Holds | Kind, grade | Source |
|---|---|---|---|
| `spec-kitty` (core) | The CLI and the Python of every mechanism: 1,490 files, 524,936 source lines; `specify_cli` holds 77.6% of them | F, checked | `A/01` section 5; `W/synthesis/component-catalogue.md` |
| `spec-kitty-charter` | The Java charter service, the charter contract and the pack schemas. Java main lines: about 137,000 in one paper, 124,725 in the other | F, relayed; F, checked | `A/01` section 5; `W/synthesis/component-catalogue.md` |
| `spec-kitty-events` | A Python package (18.6k lines), two Java services (19.5k main lines), the `mission-status` and `mission-write` contracts | F, relayed | `A/01` section 5 |
| `spec-kitty-open-packs` | 19 packs: 7 at built-in level, 12 at organisation level; the source of the built-in and internal packs | F, checked | `W/synthesis/component-catalogue.csv` K23 to K25 |
| `spec-kitty-orchestrator`, `spec-kitty-mcp` | The two known clients of core's orchestrator API (27 verbs, contract 1.31.0) | F, read | `A/12` sections 2, 3.4 |
| `event-router` | The hosted code removed from core, with the registrants of core's status produce seam | F, relayed | `A/03` D9.1 |
| `spec-kitty-qa` | The central Product Promise store: two pages | F, read | `A/17` section 5.1 |
| `doc-kitty`, `fleet-kitty`, `spec-kitty-container`, `spec-kitty-planning` | Documentation toolkit; a factory with its own dispatch that no core document names; a packaged environment; the programme constitution | F, checked and read | `W/synthesis/component-catalogue.md` |

Further findings:

- The records describe core in three different decompositions. Three of five architecture pages say the enforced import chain wins on conflict (F, read; `W/synthesis/component-catalogue.md`, item 1).
- Of 74 observed components, 51 have no counterpart in the documented relationship table below `specify_cli` (F, checked; same file, item 2).
- The read service has no caller in core and the charter service has no client in core (F, relayed; `A/01` section 5).
- `spec-kitty-go` was not attached and was not read (F; `W/05-status.md`).

Full material: [W README](../../../wayfinder-reconnaissance/2026-11-28/README.md) for the inspected revisions; `W/synthesis/component-catalogue.csv` (47 rows); `W/synthesis/dependency-models.md`.

## 2. Capabilities and responsibilities

| Finding | Kind, grade | Source |
|---|---|---|
| The product promise reads as 32 capabilities (C01 to C32); 12 are rated core. Each core capability is carried by three to seven mechanisms today | F, relayed | `A/01` conclusion, section 2 |
| Of 24 domain rules traced, each is held in 2 to about 40 places; seven are held in more than one repository or language. Three rules were found with one owner that every caller asks | F, relayed and read | `A/01` section 3 |
| The command layer `src/specify_cli/cli` is 107,407 lines, 20% of core. About a sixth is command wiring; 113 of 194 files define no command | F, checked | `A/01` section 4 |
| Lifecycle state sits in 17 stores; core's own registry lists 62 state surfaces | F, relayed | `A/01` section 3 |
| Three documented journeys have no carrier: read-only progress for an outsider, tracker issues into work, publishing a landed Mission | F, relayed | `A/01` section 2 |
| Human in Charge is carried by mechanism at three points: protected-branch refusals, the independence comparison, operator attestations. The actor is a string the caller asserts | F, relayed | `A/02` section 2, M6 |

Full material: [A/01](../01-capability-and-responsibility-map.md) and its CSV; `A/needs/needs-and-journeys.md`, `A/needs/capabilities.csv`.

## 3. Essential versus accidental complexity

Essential complexity is what the need itself requires. Accidental complexity is what the present implementation adds.

| Finding | Kind, grade | Source |
|---|---|---|
| No assessor found a core capability that should not exist. The problem was placed in the implementation | F, relayed | `A/02` conclusion 1 |
| The excess is put at a third to a half of core. The floor: about 110,000 lines that serve no need a simpler mechanism would not meet, plus about 78,000 lines of Python charter that duplicate the Java implementation | F, estimate | `A/02` conclusion 2 |
| Each of the eight mechanisms assessed runs three to six generations of its own solution at once | F, relayed | `A/02` section 3 |
| Seven root causes are named. The first, named independently by four assessors: status and planning artefacts are tracked files on branches that also carry code | F, relayed | `A/02` section 4 |
| Of 36 proposed removals, the counter-review found 7 where a recorded failure would return, 15 kept by other means, 9 whose reason no longer holds, 5 with no reason found | F, relayed | `A/02` section 5; `A/challenge/steelman.md` |
| Defects present today: a research Mission cannot pass `gathering`; the governance text an agent receives depends on per-checkout state; the programmatic landing door has no claim, gate or rollback | F, relayed, checked, read | `A/02` conclusion 4 |

Correction applied: `A/02` reads the work-package lifecycle as needing about six states. That reading was withdrawn (`A/14` section 1, point 6). The nine-state lifecycle is a reference configuration (D: steer of 2026-11-29, section 5).

Full material: [A/02](../02-essential-vs-accidental-complexity.md); `A/mechanisms/M1.md` to `M8.md` with their evidence CSVs.

## 4. Duplicated and competing mechanisms

| Finding | Kind, grade | Source |
|---|---|---|
| One shape repeats in every mechanism: a declared, generic mechanism exists, and the older one it was meant to replace still decides on the common path | F, relayed | `A/03` conclusion 1 |
| 74 cases fall into ten patterns. The two largest: compensation for the interaction of the tool's own git surfaces (9 cases, five packages, 96,289 lines), and one rule implemented in parallel across languages or repositories (7 cases) | F, relayed | `A/03` section 1 |
| Parallel implementations: the charter domain (Python 77,725 lines, Java) with no traffic between the two; the lane vocabulary in three to five places; the status fold four times in two languages | F, relayed | `A/03` section 3 |
| Entry points enforce different rule sets. The source calls this the most dangerous pattern, though small in lines | F, read | `A/03` conclusion 3, section 5 |
| Built-in mission types bypass the extension mechanism in ten cases, for example guard tables keyed by the four type names | F, read | `A/03` section 4 |
| The status produce seam has no registrant in core; its registrants are preserved in `event-router` | F, relayed (corrected in the source) | `A/03` D9.1 |

Six cases are contested between inputs and are listed with what would settle each (`A/03` section 8).

Full material: [A/03](../03-duplication-and-competing-mechanisms.md) and its CSV (74 rows); `A/duplication/catalogue.md`.

## 5. What obstructs change

`A/05` maps obstructions against the candidate architecture of `A/04`. That candidate was never approved, and the intended architecture is not assembled from this record (D: final steer, section 4). The rows are still a list of present arrangements and of what depends on what.

### 5.1 The obstruction map

| Finding | Kind, grade | Source |
|---|---|---|
| 58 present arrangements are listed, in eight kinds; `A/14` adds 19 (O59 to O77) for tests, surfaces and state | F, relayed and read | `A/05`; `A/14` section 4 |
| One arrangement sits under at least nine others: the status log is a tracked file on code branches | F, relayed | `A/05` conclusion 1, section 7 |
| Twelve are compatibility mechanisms, which a ruling removes, not an implementation | F, estimate | `A/05` conclusion 3 |
| The Java write service is built and released and is not yet bound to core | F, relayed (wording per `A/14` section 4) | `A/05` O16 |

### 5.2 The test suite

Tests are evidence of past intent and behaviour, not requirements on the successor (D: final steer, section 3).

| Finding | Kind, grade | Source |
|---|---|---|
| 4,369 test files, about 51,500 test functions. 27% reference a private symbol; 5% enter through the CLI alone | F, relayed (a count by syntax tree) | `A/10` sections 1, 2 |
| About 1,100 test files name `meta.json`; about 850 write the on-disk layout by hand | F, relayed | `A/10` sections 1, 6 |
| 85 of 345 gate files would die or fail with no invariant violated. 270 were classed by name; none was run | F, estimate | `A/10` sections 2, 5 |
| In disposable clones, removing two topology names failed 49 tests, 31 on the name alone. Silencing the approval bound failed 8 of 16 boundary tests | F, relayed | `A/10` section 8 |
| Of 15 sampled tests classed "retain", 5 survive the proposed changes unchanged | F, relayed | `A/10` section 1 |
| The rules given to agents price removal above addition: tests per helper, a 90% diff-coverage gate, deletion only for provably superseded tests | F, read | `A/10` section 10 |

### 5.3 Control surfaces

A control surface is any door through which a person or a program changes Mission state.

| Finding | Kind, grade | Source |
|---|---|---|
| Core has no application layer. The command function is the operation; other interfaces call it, capture its printed output in five places, or implement the operation again | F, relayed | `A/12` conclusion 1 |
| Landing, finalising work packages and recording an analysis report each have a second implementation | F, read and relayed | `A/12` section 3.1 |
| Three doors move a work package with different guards. Only `move-task` checks that the approver is not the implementer | F, read | `A/12` section 3.2 |
| The one external client records every transition of a run under one actor | F, read | `A/12` section 5 |
| Undeclared interfaces: `--json` output (143 options), 56 printed git remedies, 62 environment variables of which three lower a guard | F, relayed | `A/12` section 3.5 |
| The API's landing verb was renamed with no alias; both known clients still call the former name. 17 of 27 verbs are called by neither | F, read and relayed | `A/12` sections 3.4, 3.6 |

Full material: [A/05](../05-obstruction-map.md), [A/10](../10-test-suite-obstruction-map.md), [A/12](../12-control-surface-consolidation.md), each with a CSV; `A/tests/` (four papers), `A/surfaces/`.

## 6. State and events

The event ledger is the append-only log `status.events.jsonl`.

| Finding | Kind, grade | Source |
|---|---|---|
| For work packages the ledger is already the authority and is sufficient. For Mission-level state the ledger holds nothing that is read | F, relayed | `A/13` conclusion 1, section 2 |
| Lanes rebuilt from the log alone agree for 816 of 817 Missions; 148 of 817 committed `status.json` files are not what the log reduces to | F, relayed | `A/13` section 2 |
| Step position is local to one clone. Acceptance, discard, topology and `mission_number` exist only outside the ledger | F, relayed | `A/13` section 2 |
| 268 logs hold a row that does not continue the previous one; 798 of 3,705 approvals carry a commit stamp | F, relayed | `A/13` section 2 |
| The Events registry holds 36 event types. Several kinds are written and unread, or registered and unwritten. Core writes four row shapes into one file | F, checked and relayed | `A/13` sections 2, 3 |
| Whether accepted work is in the target can be derived from git after a merge, squash or rebase on a forge | F, checked (disposable clone) | `A/13` section 5 |
| Where the ledger lives, a ref no checkout holds or a tracked file on the Mission branch, was not settled | O | `A/13` section 12; `A/14` section 1 |

Full material: [A/13](../13-event-sourced-mission-state.md); `A/state/E1-state-inventory.md` with two CSVs; `A/state/E2-event-sourced-design.md`.

## 7. What Charter and Events declare or release that core does not read

The Charter and Events repositories are the primary authorities for their concerns, and core is a consumer (D: steer of 2026-11-29, section 3). The legacy release includes neither service (D: final steer, section 2).

| Finding | Kind, grade | Source |
|---|---|---|
| Charter has a `lifecycle` kind, a `guard` kind and an `executable` block on assets. The foundation pack ships the nine-state lifecycle and five guards as data. Core reads none of it | F, checked | `A/17` sections 0, 1 |
| No component runs an asset. All five shipped guards are built-in | F, read and checked | `A/17` section 0 |
| 78 of 81 operations are `ready` in Charter's switch-gate register. Core has no charter pin, client or proxy; its launch policy is off | F, checked | `A/direction/reset/CHA.md` sections 0, 2 |
| "The first route switched to the service needs 1.0.0" | R, read | `CH:` ADR-0022 D6, in `CHA.md` section 0 |
| Two Charter holds (`CH:` #128, #549) are open. Their named conditions are closed; no lift is recorded | F, read | `A/18` section 0 |
| No Events service contract is final: `mission-status` is `1.0.0-SNAPSHOT`, `mission-write` is `1.0.1-SNAPSHOT`. The lane vocabulary is a "durable" contract of the released package | R, read | `A/direction/reset/EVN.md` sections 0, 1 |
| The ruling on the read service restricts what core launches. No ruling forbids a surface from reading it | R, read (corrected) | `A/18` section L; `EVN.md` section 0 |
| The nine state names are fixed in Events in nine places and in 71 core source files. Several rules hang on a name, such as dependency readiness at `approved` | F, relayed and checked | `A/17` section 0, section 2 |
| Core's records differ from later Charter records on five points, among them who wins on activation | F, read | `CHA.md` section 0; `A/18` section F |
| Which component judges a transition | O | `A/18` D.4; `EVN.md` section 0 |

Full material: [A/17](../17-direction-reconciliation.md) sections 1, 2, 4; [A/18](../18-planning-reset.md) sections B, D, F with `18-authority-conflicts.csv`; `A/direction/work/` (ENG, EVT, WSP, PRM, CHL); `A/direction/reset/` (CHA, EVN, AUT, CYC).

## 8. What the system is expected to guarantee

### 8.1 The guarantee catalogue

`A/11` section 2 states 41 guarantees, GP-01 to GP-41, each as one sentence a test can assert without naming a present mechanism. They were reduced from 64 named by four assessors and 2 added by the challenge.

| Finding | Kind, grade | Source |
|---|---|---|
| 22 are asserted at a behavioural boundary today (six of them nightly only), 8 in part, 9 only at function or gate level, 2 nowhere | F, estimate | `A/11` conclusion 2 |
| Nine documented capabilities have no entry, among them a human accepting the Mission | F, relayed | `A/11` section 2.3 |
| None of the 41 is ratified | F | `A/19` section 4, Q11 |

### 8.2 The Product Promises

| Set | Where | Count | Status |
|---|---|---|---|
| `PP-0001`, `PP-0002` | `QA:product_promises/` | 2 pages | candidate; no ratifier; both about `init` |
| `PR-CHARTER-GOVERNANCE`, `-REFUSAL`, `-SHARING` | `core:tests/scenarios/charter/PROMISES.md` | 10 | tagged in core; no page |
| `PR-CHARTER-ACTIVATION-001` to `-017` | `core:tests/scenarios/charter-activation/PROMISES.md` | 17 | "PROPOSED, NOT RATIFIED" |
| `PR-EVENTS-*` | six files under `EV:tests/scenarios/` | 43 | local to Events |
| `PR-PACK-*` | tags in `CH:contracts/charter/scenarios/` | 17 | no index, no page |

All rows: F, read or checked (`A/17` section 5.1). No promise exists for a Mission, a work package, a transition, a review or a landing. Four identifiers carry two verdicts. The existence of an identifier is not ratification (D: steer of 2026-11-29, section 8).

### 8.3 Sorting into the seven kinds of the final steer

The final steer, section 3, distinguishes seven kinds. **No source sorts the 41 guarantees or the promise sets into those seven kinds.** They are left unsorted here. The record holds three partial classifications, each the source's own:

| Final steer kind | Nearest material in the record | Sorted by a source? |
|---|---|---|
| Product Promises | the five sets of 8.2 | no; none ratified |
| Architectural invariants | 20 guarantees classed "candidates for universal guarantees"; 125 gate files classed "invariant of the intended architecture" | partly; F, estimate (`A/direction/work/PRM.md` 3.1; `A/10` section 5) |
| Component contracts | the 43 Events rows, which the source calls "conformance statements for an integrator" | no |
| Valuable implementation-level properties | 14 guarantees stated on git and 6 of general intent in git or nine-lane wording | partly; F, estimate (`PRM.md` 3.1) |
| Replaceable implementation mechanisms | 15 gate files classed "pins the present structure" | gate files only (`A/10` section 5) |
| Historical workarounds | 14 gate files classed "past incident"; 62 classed "obsolete or transitional mechanism" | gate files only |
| Redundant or obsolete assertions | duplication across parallel test homes (`A/10` section 7) | no |

The pairing in the middle column is by proximity of wording only. A keyword count of catalogue rows that name git landing terms gave 18 and, re-run, 16 (F, checked; `A/19` section 6).

Full material: [A/11](../11-test-suite-recovery-strategy.md) section 2; `A/direction/work/PRM.md` with `PRM-promises.csv`; `W/synthesis/quality-attributes-invariants-scenarios.md`.

## 9. The first reconnaissance

The first reconnaissance (`W/`) was a read-only study with measures and thresholds fixed before measurement (`W/01-pre-registration.md`).

| Finding | Kind, grade | Source |
|---|---|---|
| 18 workstreams produced 414 finding records (393 observations, 21 interpretations) and 24 mutation patches | F | `W/05-status.md` |
| The review sampled 162 findings: 141 reproduced, 15 with a difference, 5 wider than their evidence, 1 mislabelled, 0 not reproduced | F, checked | `W/05-status.md` |
| The outside observer's prediction control was abandoned because of disclosure. No predictions were recorded | F | `W/05-status.md` |
| The process evaluation lists 20 deviations, among them steering in four briefs | F | `W/evaluation/process-evaluation.md` |
| A research Mission stalls at a guard with no documented producer; a reviewer replayed it (PX-01) | F, checked | `W/evaluation/verdict-ledger.csv` |

The hypotheses and their outcome (`W/evaluation/verdict-ledger.csv`; F). Every verdict stands "with reservations" in the evaluation unless noted.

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

For H08 the evaluation says the synthesis verdict does not stand as derived. Where the verdicts differ, the decision was left to the architect and is not recorded as taken (O; `W/05-status.md`). The rulings that would move a verdict are in `W/synthesis/open-human-decisions.md`, section A.

Full material: `W/findings/` and `W/evidence/` per workstream; `W/synthesis/` (hypothesis assessment, dependency models, independence matrix, deviation catalogue, knowledge model); `W/review/`; `W/dialectic/` (23 points: 8 conceded, 9 narrowed, 6 open); `W/report/wtf-is-up-with-the-spec-kitty-architecture.md`.

## 10. Known limits

- Neither service was built or run. The Java repositories were read by listing, schema and record, not class by class.
- Evidence is representative. Counts are pointers for where to look, not measurements of excess. Sizes of deletions are estimates.
- Samples are small: 30 to 56 tests per assessor. No gate and no whole test directory was run.
- Figures from core's own Mission corpus are skewed to one mission type.
- Tracker rulings are relayed unless a row says read. `A/18` section L and `A/19` section 7 list the earlier statements to disregard.
- No usage figures exist, and none is used here (D: final steer, section 5).
- Each paper states its own limits in its last section; the index of all artefacts is [A/20](../20-closure.md), section 3.
