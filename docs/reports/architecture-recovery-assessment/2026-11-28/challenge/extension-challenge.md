---
doc_status: draft
updated: '2026-11-28'
---

# Challenge of the extension

Challenger CH2, profile `paula-patterns` (its scout swarm yields to the envelope: I answer from one lens and recommend). Inputs: TA, TB, TC, TD (`tests/`), the control-surfaces paper (`surfaces/`), E1 and E2 (`state/`). References are to core at head `4310f17081` unless a repository is named. Tags: [read], [executed], [inferred]. Each check is a row of `extension-checks.csv` (ids in brackets). Scripts and outputs: `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-CH2/`.

## 1. Conclusion

1. **The negative classifications hold.** Of 30 sampled tests called obsolete, removable or implementation-coupled, 27 are right, 2 are right but hide a guarantee nobody named, 1 is labelled too harshly, none is wrong. The assessors did not call inconvenient tests bad.
2. **The positive classifications do not.** Of 15 sampled tests and gates called "retain" or "unaffected", 5 survive the proposed changes unchanged, 6 with an edit, 4 not at all. "Retain" means "the guarantee is wanted", not "survives". Every "stays" figure of TB and TD is an upper bound.
3. **The experiments reproduce.** Three re-runs gave the recorded counts.
4. **E2 does not yet leave one authority in the repository's own way of working.** With a pull request merged on a forge, or a fork, the ledger does not travel with the work, and "landed" has two sources.
5. **E2 puts four lifecycle documents on the code-carrying Mission branch**, which brings back the bookkeeping-path problem the record ref was chosen to remove.
6. **The single transition operation breaks the one external client by design.** `spec-kitty-orchestrator` uses one actor for a whole run. The identity model must precede the independence guard on the API and at the writer.
7. **The inputs agree on "boundary tests first" and disagree on what moves when.** A split of the guards resolves it (section 6).

Confidence: high on 1 to 3 and 6 (read and executed); medium-high on 4 and 5 (walked against the design, not built); medium on 7.

## 2. Tests

### 2.1 Thirty negative classifications

**Draw.** Frames: sampled rows of `TB-tests.csv` classed obsolete or rewrite (37); the same of `TC-tests.csv` (38); gate files of `TD-gates.csv` with outcome "subject deleted" or "fails without an invariant violated" (85). TA classifies families and has no rows. `random.Random(20261128)`, each frame sorted by id, `sample` of 12, 12 and 6; for a gate file one test function from the same stream [executed: `sample.py`]. Each function and module head was read.

| Result | Count | Rows |
|---|---|---|
| Holds | 27 | 12 "rewrite or relocate", guarantee as named; 15 "obsolete" (N14 with a guarantee the assessor names) |
| Holds, but a guarantee must be carried that nobody named | 2 | N09, N27 |
| Too harsh | 1 | N20 |
| Wrong: a needed scenario discarded | 0 | |

- **N09** (`tests/consolidation/test_write_branch_bound.py::test_tier_one_refusal_renders_through_the_lane_text`, TB "none"). It asserts that an approval without a commit stamp refuses the landing. TB argues such an approval cannot be recorded in the target. That is a new rule at the write path and must be asserted there. It is also the legacy case: 798 of 3,705 approved rows carry a stamp (E1 5.4). Guarantee: *an approval that names no commit authorises no landing, for old rows too.*
- **N27** (TD-121, `tests/architectural/test_lane_allocation_single_seam.py`, "remove"). The gate dies with `lanes/worktree_allocator.py`; its rule does not. Guarantee: *a work-package branch is created from one resolved base that contains its dependencies, or creation refuses.* TB lists it as B3 with no boundary test. Each paper leaves it to the other.
- **N20** (`tests/integration/review/test_review_range_acceptance_action.py`, TC "rewrite") runs the production entry point in a fresh interpreter and compares printed text. It is a boundary test whose expected text changes.

### 2.2 Fifteen "retain"

**Draw.** Same stream: 5 of TB's 8 "genuine" rows, 5 of TC's 11 "regression" or "unaffected" rows, 5 of TD's 105 gates that are "retain" and "unaffected".

| | Unchanged | With an edit | Does not survive |
|---|---|---|---|
| TB (P01 to P05) | P03 | P01, P04, P05 | P02 |
| TC (P06 to P10) | P08, P09 | P06, P10 | P07 |
| TD (P11 to P15) | P13, P15 | P14 | P11, P12 |
| **Total** | **5** | **6** | **4** |

Six of the ten non-gate tests assert at a command or on real git; four are function-level.

- **P02** (`tests/integration/test_single_branch_write_checkout_e2e.py::test_action_implement_accepts_next_bookkeeping`): a full journey whose premise is that `next` leaves `kitty-ops/` and `mission-events.jsonl` dirty in the tree. Under E2 `next` writes nothing there. A genuine boundary test can still be obsolete.
- **P07** (`tests/runtime/next/test_pertype_presence_gate.py`, TC "this is the target path") calls `gather_artifact_presence` and `evaluate_guards_strict` directly; both go when guards become data.
- **P11** (TD-176) lists three source files, among them `src/specify_cli/status/store.py` (`tests/architectural/test_mypy_scoped_typing_debt.py:34-36` [read]); it fails when the Python appenders go. **P12** (TD-123) imports `charter.activation.language_authority`, which leaves core at T12.
- **P14** (TD-256) fails when a baselined test file is deleted: 89 files in `ruff.toml`, 7 in directories proposed for removal [executed]. Deleting tests is itself gated.
- **P05** patches the private `_get_main_repo_root` and hand-writes frontmatter with `lane` and `dependencies`.

TD's stated limit (closed file lists inside invariant-class gates) is confirmed in 2 of 5. TA's statement is the safe one: only tests that enter through a command survive unchanged, and not all of those.

### 2.3 Experiments re-run

Own clone (`git clone --shared`, pack trees copied), synced interpreter, `-p no:xdist -p no:cacheprovider -o addopts=""`, one process.

| Experiment | Recorded | Re-run |
|---|---|---|
| TC E1a: `"plan"` removed from `_GUARD_TABLES` | 15 failed, 191 passed | the same [X-01] |
| TC E2: frontmatter lane mirror off | 4 failed, 464 passed | the same [X-02] |
| TB X3b: status-surface guard returns no loss | 10 failed, 32 passed | the same [X-03] |

TC records 10 files for E1a and writes 11.

### 2.4 Headline figures

| Figure | What it is |
|---|---|
| Suite size | a count; four totals between 51,315 and 51,661; my grep gives 51,662 [X-04] |
| TA: 27% reference a private symbol | a count |
| TA: 29% would not survive a rewrite | an estimate with a range, from a sample of 30 |
| TA section 10: 29% rewrite, 13% remove, 12% retain | **an extrapolation shown as function counts**: a family label applied to every function of the family [X-06] |
| TB: a third of the suite is coupled (14,554) | a count of naming; 11 of TB's own 56 draws were incidental |
| TB: 5,000 go, 4,300 replaced, 5,300 stay | an extrapolation, labelled, plus or minus 1,900; "stay" is too high (2.2) |
| TC: 55% (28,596) | a count of naming; an upper bound by TC's own words |
| TB plus TC | **not additive**: 8,443 functions in 594 files are in both; the union is 34,709, 67% of the suite [X-05] |
| TD: 85 gates die or fail wrongly | an estimate: 270 of 345 files classed by name, nothing run |
| TB X2: 16 fail | a lower bound; 131 of 168 items ran |
| TC: 122 scenarios | not reproduced; 112 by grep, as TA says [X-09] |

### 2.5 The "survivor" tier

1. **The Gherkin tier runs nightly only**, through a Cucumber-JVM runner (`tests/scenarios/README.md:3-5` [read]). `tests/integration` and `tests/e2e` are nightly too (`.github/ci-module-registry.yml:912-934, 1153` [read]); `tests/terminus` runs per pull request. An oracle written in the scenario tier is not seen before a merge.
2. **It uses the weaker door.** Two features drive `agent status emit` (`tests/scenarios/mission/single-branch.feature:38`; `status/event-traceability.feature:9` [read]). Step S6 changes their verdicts.
3. **One scenario plants a row in the status log**, stamped ten minutes ahead, and commits it (`event-traceability.feature:9-16` [read]). It is TC's G6, "already at a boundary". Under E2 clocks order nothing; the guarantee moves to the join at `sync`.

## 3. Control surfaces

### 3.1 The differences

The ten I checked hold, as does the drift of both clients [C-01 to C-11]. An approval through `agent status emit` or the API needs three strings and meets no independence check: the refusing sites are `cli/commands/agent/tasks_move_task.py:1440-1484`, the consolidation preflight and `accept`; `status/transition_pipeline.py` and `coordination/status_transition.py` hold none [executed: grep]. "Implementation evidence" on the weaker doors is `any(event.wp_id == wp_id ...)` (`status/emit.py:549-551` [read]). I found no error of fact.

### 3.2 Callers that need the divergent behaviour

| Proposed single operation | Caller that depends on the difference | Grade |
|---|---|---|
| Review verdict with independence on every door (S6) | `spec-kitty-orchestrator` is "instantiated once per orchestration run with a fixed actor identity" (`spec-kitty-orchestrator:src/spec_kitty_orchestrator/host/client.py:98-118` [read]). It claims, reviews and approves as that actor; the reviewing agent appears only inside `review_result` (`loop.py:265, 570-573` [read]). **Every approval it records is by the implementing identity.** The paper says "may refuse"; it is "always refuses" [C-12] | major |
| The same guard at the writer (E2, "ledger-pure") | the same client; the Java guards hold no independence rule today (`spec-kitty-events:service/command-cli/.../authority/Guards.java:127-136` [read]) | major |
| Fold or retire `agent status emit` | the documented recovery door (`docs/guides/how-to/recovery/recover-from-implementation-crash.md:80` [read]) and the door of two scenarios [C-13] | minor: keep one recorded operator door |
| One landing executor (S1) | none found | note |

The paper's first uncertainty (is an orchestrator a trusted principal) is answered by the client's construction: it is one principal that delegates. Before S6 the target needs an identity per delegated agent on each call (the paper's S7), or a named trust level. **S7 precedes S6**; the paper has them the other way.

### 3.3 Legacy or intended

No reversal found. `MissionStatus.transition`, read by the paper as a generation marker, is also the nearest thing to its target operation. It sits in the status package, which E2 empties. The consolidator should say that the operation lives in the coordination layer.

### 3.4 The surfaces paper against E2

| Question | Surfaces | E2 |
|---|---|---|
| Owner of the edge table | Events | coordination, as data; Events interprets |
| Where independence is checked | coordination | the writer |
| Do later gates repeat earlier checks | no; that is the defect (4.2) | yes: "re-observable facts are re-checked at `accept` and `land`" |

In E2, fact guards (a commit exists, a check passed) are evidence the caller records; the writer checks "presence and shape only". For those a second client keeps today's weaker door, and `check.reported` is the pre-review gate as an event any writer may append. "No door and no second client can bypass them" is true of ledger-pure guards only. R23 is met for fact guards only if they run inside the one core operation and the API cannot assert them. Major for deliverables 12 and 13 together.

## 4. Event-sourced state

### 4.1 One authority: the scenario that breaks it

E2 assumes every participant pushes `spec-kitty/record` to one shared remote. The repository's rule is: never push `main`; publish by pull request.

1. A contributor works in a fork, or where rules require a pull request for every branch (D2 notes such a rule may refuse the push).
2. Events go to the local ledger; `sync` pushes ledger and Mission branch to the fork.
3. A pull request carries the Mission branch. The ledger ref is not part of it.
4. A maintainer merges on the forge. No command of the tool runs.

Afterwards upstream `main` holds the work and upstream's ledger holds nothing of the Mission. The fork's ledger says approved and not landed. A fresh clone of upstream sees code without history. "The remote ref gives the shared order" has two candidates, neither complete. Today the case works, because the record travels in the merged tree.

With one remote a second authority still appears. `mission.landed` is an event and `done` derives from it, but whether the accepted commit is in the target is a fact of git. After a forge merge git says landed and the ledger does not. E1 measured this split today: 341 Missions are all `done` without the landing marker. E2 states the rule that applies and does not apply it: re-observable facts are observed, not recorded.

**To close it:** derive "landed" from git (ancestry, or the trailer under squash), the event recording only decision and intent; and state an answer for fork and pull-request flows (a labelled export of the stream that travels with the branch and is imported by the upstream writer, or "not supported in 4.0"). **Major**: D1, D2, deliverable 13.

Offline and service-absent leave one authority as stated. The dual write of E-2 names no winner on a crash between the two writes. Minor.

### 4.2 Sufficiency

| Outside the ledger (E1 section 3, 5.2) | Home in E2 |
|---|---|
| Topology, settlement | retired with the mechanisms; until T11 still `meta.json` |
| Acceptance; step position; pending inputs; research gate facts; Op records | events; ok |
| Landing | `mission.landed`; see 4.1 |
| Work-package set and dependencies | `wp.created` at finalize. **Gap:** no event for a change after finalize. Frontmatter keeps `dependencies` as intent while the writer judges from the event; E1 found them different for 105 of 2,338 work packages. Re-planning around started work is a promised behaviour (a `refinalize` feature under `tests/scenarios/mission`) |
| Target after a retarget; name and purpose after an edit | **gap**; a retarget is a governed act with refusals today |
| `mission_number` | **gap**; not mentioned; allocated across Missions at landing |
| Discard | **gap**, or a naming question against `mission.cancelled` |
| Review feedback, both matrices, retrospective | "planning artefacts" by blob id; see 4.4 (c) |
| Legacy logs: 268 discontinuous, 6 that read differently in append order, 2,907 approvals without a stamp | "upcast on read". **Gap:** which order the upcaster uses; how a strict writer continues a discontinuous stream |

**The vocabulary.** E2 says the registry has no type for step completion. It has `run.step.issued`, `run.step.autocompleted`, `run.completed`, `mission.completed`, `mission.closed`, `mission.cancelled`, `mission.phase.entered` [executed, S-02]. E1 found seven kinds written and never read, seven defined and never written. E2 adds types and retires none: four ways to say a Mission ended. Deliverable 13 needs a disposition per existing kind. Major for that section.

### 4.3 R24 and R22

**R24.** E2 preserves the concept: it keeps the state names, makes transitions the only source of lifecycle events, puts steps and guards in data, proposes one interpreter, and withdraws D5. The first edition argued D5 from cost ("every state is ported twice"; agreement of two candidates), not from the concept; with one definition the argument falls. `done` as a derived state is argued partly from the concept (landing is a Mission fact) and partly from convenience; it removes one governed transition and inherits 4.1. The work-package lifecycle stays one definition for all mission types, owned by core: no reduction against today, a limit to state. No quiet reduction found.

**R22.** No input treats a service as optional or as proliferation. One residue: TC's T7 row and its sample row S02 relocate tests "to the events package", the Python destination E2 withdraws. The destination is the Events corpus of (definition, stream, command, verdict). Minor.

### 4.4 Three hard cases, broken

**(a) Join by replay.** Rule: a local-only event no longer legal on the fetched tip is recorded as rejected-on-join. Break: under D3 an approval integrates the work package into the Mission branch at once. The event is provisional; the merge is done. If the approval is rejected on join (the work package was canceled elsewhere), the local Mission branch holds an integration the ledger denies. Undoing it needs a record of what the provisional event moved: the run record E2 retires. Either a provisional event may not move a shared branch (no offline approval), or a compensation rule exists. **Major.**

**(b) Interrupted ref-moving operation.** Rule: intent, compare-and-swap, completion; recovery finds the ref at the expected result or at the old tip. Break: the ref at neither, moved by another actor (today `UNEXPLAINED_BRANCH_MOVE` with an operator release). A landing moves several refs and can be half done. An intent left by a crashed clone has no rule for who may abort it; a second clone sees it and cannot judge refs it does not hold. TB's B8 and B9 are at stake. **Major**; settled only by building it.

**(c) Named artefacts.** Rule: feedback, both matrices and the retrospective are planning artefacts on the Mission branch, named by blob id; `mission.accepted` pins the accepted commit. Break: lifecycle operations write these four after work is submitted. Each write is a commit on the branch that carries the code. It moves the approved tip, so it is an unreviewed commit in the acceptance listing, or needs a definition of bookkeeping paths. The first edition rejected D1 option (b) for that reason, and the present design routes review-cycle evidence to the coordination branch for it (`CLAUDE.md`, #7861). A blob named from the ledger and not reachable from a branch is lost at `gc`; only acceptance pins. Remedy within E2: evidence documents live in the ledger ref's tree beside the stream, or in the payload. **Major**: it changes the four-category table.

Minor: E2 makes ancestry the test for a named commit; under the offered squash option (`04:189`, D13) the accepted commit is never an ancestor.

## 5. First-edition statements that no longer stand

| First edition | Status | By |
|---|---|---|
| `09` D4 default "library"; `07` T7; `04:143`; `06` M4.4 "off the per-command path"; `05` O16, O43 | contradicted | R22; E2. The labels flip: the Python appenders are the transitional arrangement |
| `09` D5 default; `07` T6 "six states"; `06` M3.1; `04:315` | contradicted | R24; E2 |
| `09` D11 "about 8 verbs" as the aim | changed | R23: the verbs stay as adapters; the second implementation goes |
| `09` D23, `07` T5: every guard into one core operation before T6 | changed | surfaces S6; E2 E-4; section 6 |
| `07` T7 then T8 | changed | E2 merges them |
| `09` D8 default "no import" | changed | E2 E-5: old-format Missions read through an upcaster until T11 |
| `09` D21 | no longer a decision | E2 |
| `09` D2 "`sync: auto`" as sufficient | needs validation | 4.1 |
| `09` D1 option (a) as free of bookkeeping paths | needs validation | 4.4 (c) |
| `07`: T4 "can start now", undone by a revert | changed | TC E1: the two guard paths disagree on message form and acceptance parses the prefix; `test_manifest_guard_parity.py` holds the opposite direction |
| `07`: each step has a "Verify" and no test work | contradicted | TB, TC, TD: T11 alone meets about 5,000 tests, 29 dying gates and the meta-gates |
| `07` T1 deletes the shim-registry gates | changed | TD proposes that schema as the register of transitional arrangements |
| `07` T10: position from files alone | changed | E2: a fold of step events |
| `06` M7.7 "independence is one guard in the events system" | needs the identity model first | 3.2 |

## 6. Order

| Input | Implies |
|---|---|
| TA | boundary tests before any removal |
| TB | 60 to 110 boundary tests on today's implementation, before T8 |
| TC | boundary tests in the same step for T4, T6, T10; corpus first for T12 |
| TD | register, 15 rewritten gates, frozen ratchets before T5 |
| Surfaces | S1 to S5 before any structural change; S6 with the Events binding |
| E2 | E-1 to E-6; T7 and T8 as one step |
| First edition | T5 with all guards early; then T6, T7, T8 |

They agree on tests first and differ on three points.

1. **Guards.** E2's split resolves `07` against the surfaces paper. **Fact guards** (owned-file evidence, the pre-review gate, feedback on rejection) stay in core in every design; they can move into one core operation now and never again. **Ledger-pure guards** move once, with E-4. Independence is worth taking early, since it is one predicate (`status.actor_identities_independent`) and the hazard is live; but the identity model comes first (3.2).
2. **Which boundary.** TB means pytest with the real CLI; TC means Gherkin and acceptance files. Given 2.5, the oracle for structural steps belongs in the per-pull-request tier.
3. **One list.** TA has 11 guarantees, TB 18, TC 20, TD 15. They overlap (TD-170, TA row 5 and B14 are one; TD-099 and B2; TD-060 and G3). I estimate 35 to 40 distinct [inferred]. Neither the lists nor the suite sizes add up.

| Order | Risk |
|---|---|
| Tests first | Tests whose verdict a decision then changes (B5, B6, B18 under D3, D18). Tests arranged through today's commands pin today's doors. The failure modes of the new design (join, intent recovery, an unshared ledger at `accept`) are in nobody's list and cannot be written first |
| Structure first | Nothing tells a regression from a rename (TB X1: 31 of 49). The retained tier is smaller than stated (2.2) |
| Surfaces first | S1 to S5 are safe. S6 first consolidates guards over stores and an identity model about to change, and breaks the one client |

**Recommended** (confidence medium):

1. Gate register, frozen ratchets, one merged list of guarantees. No code.
2. A test driver in the per-pull-request tier whose verbs are the surfaces paper's operations (`create`, `start`, `submit`, `verdict`, `accept`, `land`, `abort`). It is the first client of the application layer and fixes the operation names.
3. S1 to S5; fact guards into one core operation; boundary tests for the inherited guarantees through the strong door.
4. The identity model (S7).
5. E-1 to E-3; then E-4 and E-5 with the ledger-pure guards and the tests of the new failure modes.
6. T9 to T11, deleting test directories and gates as sets against the list.

Step 2 is where "tests first" and "surfaces first" are the same work.

## 7. Findings, graded

| # | Finding | Grade | Changes |
|---|---|---|---|
| 1 | A forge merge or a fork leaves the ledger behind; "landed" has two sources (4.1) | major | D1, D2, deliverable 13 |
| 2 | Evidence documents on the Mission branch bring back bookkeeping paths (4.4 c) | major | deliverable 13 |
| 3 | No rule for git effects of provisional events (4.4 a) | major | D3 with D2; P9 widens |
| 4 | Intent recovery has two states (4.4 b) | major | T9 |
| 5 | The one client uses one actor (3.2) | major | S6, S7; D23; `06` M7.7 |
| 6 | Fact guards as caller-recorded evidence keep the weaker door (3.4) | major | deliverables 12, 13 |
| 7 | Existing event kinds not disposed of (4.2) | major | deliverable 13 |
| 8 | "Retain" is not "survives" (2.2) | major for the figures | deliverables 10, 11 |
| 9 | Facts without a home: retarget, re-planning, `mission_number`, discard, legacy order (4.2) | minor each | deliverable 13 |
| 10 | Two unnamed guarantees, N09 and N27 | minor | the guarantee list |
| 11 | TB and TC overlap; TA section 10 is an extrapolation (2.4) | minor | deliverable 10 |
| 12 | The scenario tier is nightly, uses the weaker door, plants a log row (2.5) | minor | deliverable 11 |
| 13 | Hygiene gates fail on deleted tests and listed source files (P11, P14) | minor | TD register |
| 14 | TC relocates to the Python package; squash against ancestry | minor | deliverables 11, 13 |
| 15 | TC "11 files" and "122 scenarios"; E1's head id | note | |

## 8. Limits

- Samples of 30 and 15. With 15, "a third survive unchanged" carries about 25 points either way; a larger sample finding two thirds would withdraw finding 8.
- Section 4 is argued on paper. Prototypes of `sync` with a fork remote and of intent recovery with a foreign move would settle findings 1, 3 and 4; both are reversible experiments.
- Finding 5 rests on one client. A second orchestrator with per-agent identities would lower it.
- Not opened: the charter repository, the gate support modules, the bodies of the planning commands. The Java service was read in two files, not built.
