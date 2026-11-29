---
doc_status: draft
updated: '2026-11-29'
---

# Executive summary

**Bottom line.** The product owner and architect of Spec Kitty closed the architecture investigation on 2026-11-29 with a final steer. Two lines of work now proceed. The first qualifies and publishes a release of the existing system, with no new service integrated, so that the team has a stable tool while it builds the next one. The second develops 4.x and begins by establishing `spec-kitty/wayfinder`, a repository for architectural knowledge that spans the whole ecosystem. The design baseline of Wayfinder is the architect's own system description, which is not in this repository. This investigation is reference evidence beside it, not a design. Four release decisions remain with the product owner. This debrief authorises no work, and the engagement tagged, released and created nothing and wrote to no tracker.

| | What | Fact | Source |
|---|---|---|---|
| **Decided** | Decisions in the final summary | 16 | `20-closure.md` section 1 |
| | Tracks that proceed | 2: legacy release; 4.x development | final steer section 6 |
| | Steps of the provisional 4.x sequence | 8; the first is "Establish Wayfinder" | final steer section 6 |
| | Service integrations in the legacy release | none: neither Charter nor Events | final steer section 2 |
| | Subjects Wayfinder will describe | 7 | final steer section 4 |
| | Usage figures | none exist; no proxy is used | final steer section 5 |
| **Open** | Release decisions for the product owner | 4 (R1 to R4), and 2 checks | `20-closure.md` section 2 |
| | Questions for Wayfinder's inception | 20 | `21` section 4 |
| | Guarantees ratified, of those inferred from tests | 0 of 41 | `19` topic 2, Q11 |
| **The record offers** | Finding records of the first reconnaissance | 414; 162 sampled, 141 reproduced | `W/05-status.md` |
| | Capabilities read from the product promise | 32; 12 rated core | `01` conclusion |
| | Cases of duplicated or competing mechanisms | 74, in ten patterns | `03` section 1 |
| | Present arrangements that obstruct change | 58, and 19 added later | `05`; `14` section 4 |
| | Promise pages in the central store; identifiers outside it | 2; 87 | `17` section 5.1 |
| | Open issues triaged, as proposals only | 1,307 | `16-tracker-triage.md` |

In the Source column, a number such as `17` means the file of that number in the assessment folder, `21` is the consolidated writeup, and `W/` is the first reconnaissance. The appendix lists every location.

Some terms. A Mission is Spec Kitty's unit of planned work, from agreed intent to an accepted result. A work package is one bounded piece of a Mission. "Core" is the main repository, `spec-kitty`, which holds the command-line tool; `main` is its integration branch. The Charter service owns governance: rules, mission types and lifecycle definitions. The Events service owns the record of what happened. A release candidate is a pre-release that precedes a stable release. The nightly is the full test run that core executes each night. A pin fixes a dependency to one exact version.

**What happened.**

1. **The investigation is closed, and its record is kept as reference.** The final steer asks for no further report, dialectic, remediation framework or speculative plan (final steer section 7).
2. **The release is separated from the successor.** The existing system is released as a stable, independently versioned instrument; the successor is not required to build itself (final steer section 1).
3. **Wayfinder is designed from the architect's description, not from this record.** The steer says the intended architecture will not be built "by aggregating historical objections, implementation constraints, existing ADRs and outstanding tracker issues" (final steer section 4).
4. **Tests are evidence, not requirements.** What must be guaranteed is settled first, how confidence is established second (final steer section 3).
5. **The record describes the system as it is.** No assessor found a core capability that should not exist; the problem was placed in the implementation (`02` conclusion 1, relayed).

**Still open.** The 20 questions of Part D wait for Wayfinder's inception. Nobody has ratified a guarantee. See Open risks for the release.

**What we need from the product owner.** The closure returns four decisions that prevent release qualification. None needs further investigation (`20-closure.md` section 2).

- **R1, the number.** `main` already carries version `4.0.0rc9`. A 3.x number needs two code changes.
- **R2, two known data-loss defects.** Fix them before the stable release, or release with both stated as known limitations.
- **R3, two supported workflows that cannot finish.** A research Mission and a documentation Mission cannot be accepted today.
- **R4, one defect with a standing ruling, and the failing nightly.** The nightly failed six runs in a row; the release workflow asks for a green nightly or a recorded waiver.

# Part A. What was decided, by whom, and where it is recorded

Every decision in this part was taken by the product owner and architect. All are recorded verbatim under `direction/` in the assessment folder. This part cites them by short name.

| Short name | Document | File under `direction/` |
|---|---|---|
| Direction | The direction debrief | `direction-2026-11-29.md` |
| First steer | The planning reset steer | `steer-2026-11-29.md` |
| Second steer | The response to the planning reset | `steer-2026-11-29b.md` |
| Third steer | The answers to four earlier decisions | `steer-2026-11-29c.md` |
| Final steer | The final steer and closure of the investigation | `steer-2026-11-29d.md` |

Where documents differ, the later prevails: the final steer first, then the closure (`20-closure.md`), then the earlier papers (`21` section 0).

## A.1 How to read a statement

This debrief keeps the four kinds of the consolidated writeup. **Decided** means stated by the product owner and architect. **Recorded** means held by an authoritative record in a repository. **Found** means reported by the investigation. **Open** means a question nobody answered.

A found statement carries a grade. **Read** means read at the source. **Checked** means verified by a read-only count, listing, re-run or experiment in a disposable clone. **Relayed** means taken from an input that was not re-checked. **Estimate** means an inference or extrapolation. An agreement between two advocates of the dialectic is a finding, not a decision (`21` section 0).

## A.2 The two tracks

Two tracks proceed. The steer calls the sequence "a provisionary direction, not an immutable implementation schedule" (final steer section 6).

| Track | Steps, in the steer's order |
|---|---|
| Legacy release qualification | Conclude pending work. Establish the compatible release candidate. Qualify and publish the release if sufficiently stable. Retain it as the pinned development instrument. |
| 4.x architectural development | Establish Wayfinder. Define architectural invariants and acceptance criteria. Revise assurance doctrine and reconstruct test surfaces as appropriate. Remediate friction-inducing core and CLI implementation. Finalise and integrate the Charter service. Deliver a 4.x pre-release. Integrate the Events service. Reassess the remaining core implementation against the intended architecture. |

The legacy release has two purposes. It gives the team a stable, independently versioned development instrument for the work on 4.x. It also gives consumers an update, since they "have not received an update in over a month" (final steer section 1). The instrument and the source baseline of the successor are distinct concerns.

The path is decided: a tagged release candidate; qualification; a stable release from the qualified baseline through "the existing manual branch-selection mechanism", if stable enough; publication on GitHub and PyPI; the development environment pinned to it (final steer section 1). The record does not describe that mechanism (`21` section 3.1).

The version number is secondary. The steer asks for the least disruptive viable numbering and for no substantial remediation to fit a number (final steer section 1). Part C returns the choice as R1.

## A.3 The compatible configuration of the legacy release

The present core and CLI are incompatible with the new pack and event contracts. The steer says this is no obligation to integrate before releasing (final steer section 2). A pack is a bundle of governance content; `spec-kitty-open-packs` is the repository that holds the packs.

| Point | Decision |
|---|---|
| Packs | Open-packs stays pinned before the Charter contract alignment |
| Contracts | The new pack and event contracts are not activated |
| Services | No Charter service and no Events service integration |
| Events package | The existing dependency on the Events package is not service integration |
| Pending work | The lander, who is already responsible for pending pull requests, stays responsible |

For qualification the steer asks that product defects be told apart from failures caused by premature integration, incompatible configurations and experimental control surfaces. Known data-loss defects and supported workflows that cannot finish get explicit consideration. "A green nightly alone does not establish release fitness" (final steer section 2).

## A.4 The assurance position

Assurance is how confidence in a guarantee is established. The steer puts two concerns in order: first what must be guaranteed, then how confidence is established. The objective is "not test deletion, nor is it the preservation of every existing test"; it is architectural freedom with appropriate assurance (final steer section 3).

The steer distinguishes seven kinds of thing a test may protect: Product Promises; architectural invariants; component contracts; valuable implementation-level properties; replaceable implementation mechanisms; historical workarounds; redundant or obsolete assertions.

Four further points are decided (final steer section 3):

- Existing tests are evidence of historical intent and behaviour. They are not automatically requirements on the successor.
- A test may be removed, rewritten, consolidated, relocated or replaced while its implementation still exists, once its necessity and the effect on assurance have been considered. Tests and mechanisms need not retire together.
- The agents' testing doctrine is revised early, so that their instructions do not perpetuate the existing implementation constraints.
- Higher-level invariants and acceptance criteria are set through Wayfinder before substantial reconstruction of assurance. This is 4.x work, may run beside the legacy qualification, and need not merge into the legacy line.

## A.5 Wayfinder's role and nature

**The baseline.** `spec-kitty/wayfinder` is established as the authoritative architectural knowledge repository at ecosystem level, on Doc Kitty conventions. Its initial design baseline is "the system description developed through my architectural discussions with Kira". That description is not in this repository. The investigation report and its papers "are not the normative baseline for the design" (final steer section 4). A reader should therefore treat every finding in Part B as evidence about the present system and nothing more.

**What it describes.** Seven subjects: the architectural vision; system boundaries and responsibilities; the approved current architecture; the intended architecture and its evolution; architectural quality attributes; higher-level invariants and acceptance criteria; the allocation of architectural expectations to the bounded contexts (final steer section 4). A bounded context is one component's area of responsibility.

**What it does not hold.** Component contracts and internal designs stay authoritative in each component's own repository.

**Its nature.** Wayfinder is "a design-time coordination service, not a runtime or code-level dependency". Expectations may be translated and distributed to component repositories with source and revision provenance. Components stay independently buildable and operable. "Explicit architectural approval establishes authority. Distribution does not." The approval and knowledge lifecycle is set at Wayfinder's inception, and the human in charge keeps architectural decision authority (final steer section 4).

## A.6 Earlier decisions that stand

The closure names five decisions of the first steer that the final steer leaves in force (`20-closure.md` section 1).

- The Charter and Events repositories are the primary authorities for their concerns. Core is a consumer.
- Capabilities and guarantees are preserved. Implementations are not.
- The nine-state work-package lifecycle is a reference configuration, one configuration among possible ones.
- Human in Charge is authority, not a mandatory approval step in every lifecycle.
- Contracts that would foreclose the direction are not finalised.

The direction debrief gives the vision in two sentences. Spec Kitty is "a domain-agnostic system for effective work coordination and execution". Its principle is "Coordinate through contracts, collaborate through events, specialise through configuration". It names seven logical responsibilities and leaves their packaging and deployment to be determined (`21` sections 1.2 and 1.3). The first steer adds that the existing implementation "must earn its place in the future architecture through its usefulness, not through the cost already incurred developing it".

## A.7 No usage figures

Usage figures are unavailable. Decisions rest on qualitative evidence, known usage scenarios, product knowledge and the architect's judgement. The steer forbids speculative proxy metrics (final steer section 5). This debrief uses none.

# Part B. The system as found

This part gives twelve findings from the record, chosen from section 2 of the consolidated writeup as those that describe the present system most directly. Each row is found by the investigation, not decided. Each carries the grade its source gives. Neither service was built or run (`21` section 5.1).

## B.1 Twelve findings

| # | Finding | Grade | File |
|---|---|---|---|
| 1 | No assessor found a core capability that should not exist. The problem was placed in the implementation | relayed | `02` conclusion 1 |
| 2 | One shape repeats in every mechanism: a declared, generic mechanism exists, and the older one it was meant to replace still decides on the common path | relayed | `03` conclusion 1 |
| 3 | Status and planning artefacts are tracked files on branches that also carry code. Four assessors named this root cause independently, and it sits under at least nine other arrangements | relayed | `02` section 4; `05` conclusion 1 |
| 4 | For work packages the event ledger is already the authority and is sufficient. For state at Mission level the ledger holds nothing that is read | relayed | `13` conclusion 1 |
| 5 | Charter's contracts hold a `lifecycle` kind, a `guard` kind and an `executable` block. The foundation pack ships the nine-state lifecycle and five guards as data. Core reads none of it, and no component runs an asset | checked | `17` section 0 |
| 6 | The nine state names are fixed in Events in nine places and in 71 core source files. Several rules hang on a name | relayed and checked | `17` section 0, item 4 |
| 7 | Core has no application layer. The command function is the operation; other interfaces call it, capture its printed output, or implement the operation again | relayed | `12` conclusion 1 |
| 8 | Three doors move a work package with different guards. Only `move-task` checks that the approver is not the implementer | read | `12` section 3.2 |
| 9 | The charter domain exists twice, in Python (77,725 lines) and in Java, with no traffic between the two. The read service has no caller in core and the charter service has no client in core | relayed | `03` section 3; `01` section 5 |
| 10 | The test suite has 4,369 files. 27% of test functions reference a private symbol; 5% enter through the CLI alone | relayed | `10` sections 1 and 2 |
| 11 | 41 guarantees were inferred from tests. None is ratified. The central promise store holds two pages, and no promise exists for a Mission, a work package, a transition, a review or a landing | estimate; read | `11` section 2; `19` Q11; `17` section 5.1 |
| 12 | Human in Charge is carried by mechanism at three points. The actor is a string the caller asserts | relayed | `02` section 2 |

## B.2 What the terms mean

The event ledger is the append-only log `status.events.jsonl`, the record of every work-package transition. A guard is a check a transition must pass. An asset is a Charter artefact kind that can carry something to execute. A control surface, or door, is any way a person or a program changes Mission state. A gate file is a test file that enforces a rule over the repository itself.

## B.3 How the findings connect

Findings 1 and 2 describe the same picture from two sides. The capabilities are wanted; each core capability is carried by three to seven mechanisms today (`01` conclusion, relayed). The record puts the excess at a third to a half of core, and marks that figure an estimate (`02` conclusion 2).

Findings 3 and 4 concern state. Lanes rebuilt from the log alone agree for 816 of 817 Missions (`13` section 2, relayed). Acceptance, discard and topology exist only outside the ledger. Where the ledger should live was not settled; it is question 16 of Part D.

Findings 5 and 6 concern the lifecycle. The first steer and the direction call the nine-state lifecycle a reference configuration. The record found the lifecycle already declared as data in Charter and not read by core, and found its nine names fixed in two repositories.

Findings 7 and 8 concern control surfaces. Entry points enforce different rule sets. The source calls this the most dangerous pattern, though small in lines (`03` conclusion 3, read).

Findings 10 and 11 bear on the assurance position of A.4. The record sorts neither the 41 guarantees nor the promise sets into the seven kinds of the final steer; they are left unsorted (`21` section 2.8). Of the 41, 22 are asserted at a behavioural boundary today, six of them in the nightly only (`11` conclusion 2, estimate). 85 of 345 gate files would die or fail with no invariant violated; that figure is an estimate, and no gate was run (`10` sections 2 and 5).

## B.4 Two defects present today

The record names two defects in the present system: a research Mission cannot pass its `gathering` step, and the programmatic landing door has no claim, gate or rollback (`02` conclusion 4, relayed and read). A reviewer of the first reconnaissance replayed the first (`W/evaluation/verdict-ledger.csv`, checked). It returns in Part C as R3.

## B.5 The first reconnaissance

The first reconnaissance tested eight hypotheses with measures fixed before measurement. Its review sampled 162 of 414 findings and reproduced 141; 15 reproduced with a difference, 5 were wider than their evidence, 1 was mislabelled, and none failed to reproduce (`W/05-status.md`, checked).

| Hypothesis | Synthesis | Review |
|---|---|---|
| H03. Conceptual boundaries exceed implementation boundaries | supported | supported, qualified |
| H06. Architectural knowledge is fragmented | supported | supported |
| H07. Execution infrastructure is comparatively immature | contradicted | contradicted, low robustness |
| H05. Compatibility sediment accumulated | supported | inconclusive (overturned) |
| H08. Technology-agnostic invariants are viable | inconclusive | contradicted (overturned) |
| H01, H02, H04 | inconclusive | inconclusive |

Where synthesis and review differ, the decision was left to the architect and is not recorded as taken (`21` section 2.9). It is question 20 of Part D.

# Part C. The four open release decisions

The closure records four decisions that prevent release qualification. Each is the product owner's. None needs further investigation (`20-closure.md` section 2). They are reproduced here as the closure records them. The bracketed grades and sources are the closure's.

## C.1 R1. The number

The steer delegates the choice of the least disruptive viable numbering. The closure returns it because it differs from the earlier "3.x" wording. The coordinator selected the first option as the least disruptive. The product owner has not yet confirmed that selection.

| Option | What it takes | Consequence |
|---|---|---|
| **Candidate `4.0.0rc9`, release `4.0.0`** (the coordinator's selection, as least disruptive; not yet confirmed) | No code change. `main` already carries `4.0.0rc9`; upgrade steps, the release check and both pack pins already assume the 4.0.0 line [`19` section 1.5, checked]. | The name 4.0.0 goes to the legacy implementation. The successor's pre-releases take a later 4.x number. A `4.1.5` was once published and yanked, so the successor's numbers should start above it or be chosen with it in mind [`19` section 1.5, checked]. Users of the eight candidates upgrade normally. |
| Candidate and release under 3.x (for example `3.3.0`) | Two code changes in the upgrade engine and the release check; 28 upgrade steps carry a 4.0.0 target and would otherwise not run [`19` section 1.2 and 1.5, checked]. | Keeps 4.0.0 for the successor. Projects already upgraded by a 4.0.0 candidate refuse the lower version; those users stay on the eighth candidate. This is the "remediation to fit a number" the steer advises against. |

An upgrade step is a change the upgrade command applies once to a project. A yanked version is one withdrawn from the package index after publication.

## C.2 R2. Two known data-loss defects

`core:` #7300: a commit on the coordination branch during a first `consolidate` can be deleted while the command reports success. `core:` #7887: a squash landing rewrites `status.json` of other landed Missions [`18` A.2, relayed]. `consolidate` is the command that lands finished work.

The options: fix both before the stable release, or release with both stated as known limitations. Whether either also occurs in 3.2.7, the latest stable release, was not established. If it does, the release is no worse than what consumers have.

## C.3 R3. Two supported workflows that cannot finish

A research Mission cannot pass `gathering` and a documentation Mission cannot pass `generate`; neither can be accepted (`core:` #4221, #4034, #4906) [`18` A.2, relayed].

The options: fix during the candidate period, or release with two of the four built-in Mission types stated as not completable.

## C.4 R4. `core:` #7881 and the red nightly

#7881: `accept` deletes the lane branch of a work package cancelled with no work, and `consolidate` then fails. The issue carries the ruling "consolidate is a must; if core needs a hotfix, it is to be done" and has no owner [`18` A.1]. The options: fix it, or withdraw the ruling on the issue.

Separately, the nightly failed six runs in a row, and one test shard times out for a cause nobody established [six runs: `19` section 1.5, checked; shard timeout: `18` A.1 and A.3, relayed]. The release workflow enforces a green nightly unless the operator records a waiver. The options: repair, or waive for the candidate.

## C.5 Two checks

These are not decisions. They are checks for whoever qualifies the release (`20-closure.md` section 2).

1. That the candidate's failures are sorted into product defects and effects of premature integration.
2. That core's optional `spec-kitty-services` extra and its read-service pin, which exist on `main` today for CI, ship nothing that amounts to service integration [`pyproject.toml`, `pins/`, read].

## C.6 Facts that bear on the four

| Fact | Grade | Source |
|---|---|---|
| `main` carries version `4.0.0rc9`; 1,391 commits since `v4.0.0rc8` | checked | `19` header |
| Published: candidates rc1 to rc8, none yanked. Latest stable: 3.2.7, of 2026-09-09 | checked | `19` section 1.5 |
| The release workflow starts on any pushed tag shaped `v*.*.*`; its check refuses a version not above the latest tag | checked | `19` sections 1.4 and 1.5 |
| An upgrade refuses a target below the project's stamp; six ecosystem repositories are stamped rc8 or rc9 | checked | `19` section 1.5 |
| Core's pack pins are frozen until the Charter service is integrated; core 4.0.0rc9 cannot load the newer pack descriptor | recorded, read | `16-tracker-triage.md` section 3.1 |
| The nightly on `main` failed runs 111 to 116 | checked | `19` section 1.5 |

# Part D. Questions left open for Wayfinder's inception

Section 4 of the consolidated writeup lists twenty questions that nobody answered. They are given here as questions. They are not a programme, and their order implies no priority. The Source column gives the place in the record where each was raised; "Q" numbers without a file are from `17-questions.csv`.

## D.1 About Wayfinder itself

| # | Question | Source |
|---|---|---|
| 1 | Which single act makes a page approved, and who performs it? | `19` Q13 |
| 2 | Do the founding records bind sentence by sentence? | `19` D3-2, Q14 |
| 3 | Does "approved current architecture" include a description of components as built? | `19` Q12 |
| 7 | Is the planning repository's v0.11 architecture marked historical at founding? | `19` Q16 |
| 8 | Which investigation files move, and when? | `19` D3-6, Q17 |
| 9 | Is the authority index generated or hand-written? | `19` D3-5 |
| 10 | How does a public pointer resolve to a promise in a private store? | `19` section 3.4 |

## D.2 About guarantees and promises

| # | Question | Source |
|---|---|---|
| 4 | Who ratifies a Product Promise and a cross-component guarantee; is a user-observable one always a Product Promise? | `19` D3-3, Q15; Q38 |
| 5 | Who ratifies the 41 catalogue sentences and their categories? | `19` Q11 |
| 6 | Are identifiers outside the promise store promises? | Q39 |
| 14 | Who certifies the guarantees of a custom mission type; what makes an executor's report count? | Q11; Q17 |

## D.3 About the system

| # | Question | Source |
|---|---|---|
| 11 | Which component judges a transition? | Q4; `18` D.4 |
| 12 | Which meanings of a state does the engine fix without knowing its name; what is the smallest stable set of coordination semantics? | Q2; `18` section I |
| 13 | What is the end state of the six built-in guards? | Q10 |
| 15 | Does a running Mission keep the definition it started with? | Q24 |
| 16 | Where does the ledger live; are ledger and artefact locations ruled separately; which records stay in the code tree? | `13` section 12; Q31, Q32 |
| 17 | What does a neutral state readout contain, and which readout does a surface consume? | Q7, Q26 |
| 18 | Can a user who never types a git command run a Mission on the reference provider? | Q35 |
| 19 | How are the seven responsibilities packaged and deployed? | Direction section 2 |
| 20 | Which verdict stands for H05 and H08 of the first reconnaissance? | `W/05-status.md` |

The other open questions of the reconciliation are in `18-questions-triage.csv`. Twenty-two of its 41 questions were triaged as belonging only to later recovery or replacement (`18` section E.1).

# Part E. How far to trust this

## E.1 What was not done

- Neither service was built or run. The Java repositories were read by listing, schema and record, not class by class (`21` section 5.1).
- Nothing was run: no release, no upgrade of a 3.2.7 project, no reproduction of a defect (`19` section 9).
- No gate and no whole test directory was run. Test samples are 30 to 56 per assessor.
- Whether `spec-kitty/wayfinder` already exists was not checked (`19` section 3.5).
- None of the issues behind R2 to R4 was re-tested (`16` section 11).

## E.2 How to weigh a figure

Evidence is representative. Counts are pointers, not measurements of excess. Sizes of deletions are estimates. Tracker rulings are relayed unless a row says read. Each paper states its own limits (`21` section 5.1).

The grades of Part B matter. Nine of its twelve rows are relayed in whole or in part: the consolidating paper took them from an assessor's paper and did not re-check them. One row is an estimate in part. A designer who leans on a row should open the file named beside it.

## E.3 Lapses the record itself states

The record names its own lapses (`21` section 5.1). In the first reconnaissance, a prediction control was abandoned after disclosure, and twenty process deviations were found, most undeclared; none was found to invalidate a result. The review overturned two hypothesis verdicts. Evidence files were altered after the review to pass repository gates, and their hashes replaced. In the assessment, three early decisions were withdrawn as already ruled, seventeen items of the earlier plan were amended after the tracker was read, and nine statements about Charter, Events and core records were corrected. The dialectic papers understated the nightly failures and a migration count.

## E.4 Statements to disregard

The final steer superseded seven earlier statements. A reader who meets one in an older paper should disregard it (`20-closure.md` section 1).

| Earlier statement | Now |
|---|---|
| "Freeze general remediation of core, then Charter integration" as one line of work (`18` sections 0 and A.4) | Two tracks. The freeze describes the legacy line. Remediation of core and the CLI is 4.x work |
| "Test restructuring" among what may not merge after the stop (`18` A.4) | Applies to the legacy line only. On 4.x it is expected work |
| Tests retire together with their mechanism (`19` sections 2.2 and 8) | Not a requirement. The agreed first acts stand: doctrine first, guarantees before reconstruction |
| The stop tag is `v4.0.0rc9` (`18` A.3), then "the latest 3.x release" in two readings (`19` topic 1) | The number is secondary; least disruptive viable. See R1 |
| Wayfinder founded from the investigation's catalogue and constraints (`dialectic/3A-position.md`) | The baseline is the architect's system description; the investigation is evidence |
| Usage by version as what would settle whom a stable release serves (`19` D1) | Withdrawn as a question |
| Reading lifecycle definitions from the pack, the Charter holds, the switch on a contract below 1.0.0, the Events safeguards (`18` decisions 3 to 6) | 4.x track; none bears on the legacy release |

Two further lists of corrected statements stand: `18` section L (nine rows) and `19` section 7. The candidate architecture of `04` was never approved, and `15` is superseded as a plan (`21` sections 2.5 and 5.2). The earlier reports in this folder's `report/` directory predate the final steer; where they differ from it, the steer prevails.

# Open risks

| Risk | Why it matters | Issue | Owner |
|---|---|---|---|
| A commit can be deleted during a first `consolidate` while the command reports success | Work is lost with no error shown | `core:` #7300 | product owner decides (R2) |
| A squash landing rewrites `status.json` of other landed Missions | The record of other Missions changes | `core:` #7887 | product owner decides (R2) |
| A research Mission and a documentation Mission cannot be accepted | Two of the four built-in Mission types are not completable | `core:` #4221, #4034, #4906 | product owner decides (R3) |
| `accept` deletes a lane branch and `consolidate` then fails | The issue carries a ruling that it is to be fixed, and has no owner | `core:` #7881 | product owner decides (R4) |
| The nightly failed six runs in a row; one shard times out for an unknown cause | The release workflow asks for a green nightly or a recorded waiver | none named in the closure | product owner decides (R4) |

This table restates consequences that the closure records for R2 to R4. It adds none. The owner column gives who decides, as the closure states it.

# Appendix: method, sources and caveats

## Method

This debrief was written on 2026-11-29 from four files: the consolidated writeup (`21-consolidated-writeup.md`), the closure (`20-closure.md`), the final steer (`direction/steer-2026-11-29d.md`) and the common brief of the writeup (`dispatch/WRITEUP-COMMON.txt`). Other files of the assessment folder were opened only to verify a number or a quotation. Nothing was collected from GitHub for it, and no command was run against any service. It adds no finding, judgement, plan or recommendation. The figures of the executive summary were re-checked against their sources after rendering.

Scope: the Spec Kitty ecosystem as the investigation recorded it. As of: 2026-11-29, the date of the final steer and the closure.

## Where everything is

| What | Where, in the assessment folder |
|---|---|
| The five governing documents, verbatim | `direction/` |
| The closure | `20-closure.md` |
| The consolidated writeup and its three part papers | `21-consolidated-writeup.md`; `writeup/` |
| The earlier final report (the PDF was handed over and is not committed) | `report/wtf-now-for-spec-kitty.md` |
| Dialectic on the three additions | `19-dialectic-record.md`, `19-disagreements.csv`, `dialectic/` |
| Planning response and its triage | `18-planning-reset.md` and three tables named `18-…` |
| Reconciliation of the direction | `17-direction-reconciliation.md`, `17-questions.csv`; `direction/work/`, `direction/reset/` |
| Tracker triage, proposals only | `16-tracker-triage.md`, `16-tracker-triage.csv`, `tracker/` |
| Earlier plan and review squad, superseded as a plan | `15-revised-plan.md`, `squad/` |
| Recovery assessment, deliverables 01 to 14 | `01-…` to `14-revisions.md`, with working folders |
| Test suite: obstruction map and guarantee catalogue | `10-test-suite-obstruction-map.md`, `11-test-suite-recovery-strategy.md` |
| Rulings and the record of what governs | `00-mandate-and-rulings.md` |
| Every brief given to a subagent | `dispatch/`, `direction/briefs/` |
| First reconnaissance | `W/`, starting at its `README.md` |

All files are on branch `claude/spec-kitty-arch-reconnaissance-fdeicj` of `spec-kitty/spec-kitty`, pull request #7906, with the lander (`20-closure.md` section 3). Paths are under `docs/reports/`. The assessment folder is `architecture-recovery-assessment/2026-11-28/`; `W/` is `wayfinder-reconnaissance/2026-11-28/`.

## Which file answers which question

| A designer who asks | Opens |
|---|---|
| Which capabilities exist, and what carries each? | `01-capability-and-responsibility-map.md` |
| What is essential, and what did the implementation add? | `02-essential-vs-accidental-complexity.md`; `mechanisms/` |
| Where is one rule implemented more than once? | `03-duplication-and-competing-mechanisms.md` |
| Which present arrangements depend on which? | `05-obstruction-map.md` |
| What do the tests bind? | `10-test-suite-obstruction-map.md` |
| Which guarantees do the tests imply? | `11-test-suite-recovery-strategy.md` section 2 |
| Through which doors is Mission state changed? | `12-control-surface-consolidation.md` |
| What does the ledger hold, and what lives outside it? | `13-event-sourced-mission-state.md`; `state/` |
| What do Charter and Events already declare? | `17-direction-reconciliation.md` sections 1 and 2; `direction/reset/` |
| Which Product Promises exist, and where? | `17` section 5.1; `direction/work/PRM.md` |
| Which rulings of different repositories conflict? | `18-authority-conflicts.csv` |

## Definitions

| Term | Meaning here |
|---|---|
| Legacy release | the release of the existing system, with no service integrated |
| Development instrument | the released tool the team pins and uses while it builds 4.x |
| Compatible configuration | the pins and contracts with which the existing core works today |
| Reference configuration | the nine-state software lifecycle, as one configuration among possible ones |
| Guarantee | a behaviour a user can rely on, stated apart from its implementation |
| Product Promise | a promise to a user, kept under an identifier; the central store is in `spec-kitty-qa` |
| Lane | the state of a work package in its lifecycle |
| Dialectic | a test of a decision by two agents briefed to argue opposite sides |
| Lander | the party the final steer holds responsible for pending pull requests |
| Human in Charge | the product principle that humans set objectives, governance and delegated authority |

## Traceability

The full table is `report/traceability-closing.csv`: one row per statement, with its kind and source files. In summary:

| Statements | Kind | Source |
|---|---|---|
| The tracks, the release path, the configuration, assurance, Wayfinder, usage figures | decided | `direction/steer-2026-11-29d.md`; `20-closure.md` section 1 |
| Authority, the vision, the lifecycle as reference configuration, Human in Charge | decided | `direction/direction-2026-11-29.md`; `direction/steer-2026-11-29.md` |
| The four release decisions and the two checks | recorded | `20-closure.md` section 2 |
| The twelve findings and the first reconnaissance | found | `21` section 2, and the files named per row |
| The twenty questions | open | `21` section 4 |
| Limits, lapses, statements to disregard | method | `21` section 5; `20-closure.md` |

## Caveats

- This debrief read the assessment folder only. A fact marked "checked" was checked by the investigation, not by this debrief.
- The selection of twelve findings is this debrief's. The findings, their wording and their grades are the record's.
- The grouping of the twenty questions under three headings is this debrief's. The numbers are those of the consolidated writeup.
- For R1 and R4 the closure and the consolidated writeup cite different places for two facts. This debrief gives the closure's citations, as the closure prevails.
- Quotations of the product owner keep the original wording.
- The system description that is Wayfinder's design baseline was not seen by this engagement.
- Nothing here authorises work. Nothing was tagged, released or created by this engagement, and nothing was written to any tracker (`20-closure.md`; `16-tracker-triage.md`).
