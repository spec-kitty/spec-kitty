---
doc_status: draft
updated: '2026-11-28'
---

# 11. Test suite recovery strategy

Deliverable 11 of the extension (ruling R21). Consolidator K5, profile `synthesizer-sam`; the envelope names this file and wins over the profile's own output directory. Sources: TA, TB, TC, TD under `tests/`, and the challenge CH2. Tags: [read] and [executed] are mine at head; [relayed X] comes from a named input; [inferred] is my synthesis.

## 1. Conclusion

1. **The unit of preservation is the guarantee, not the test.** The four assessors named 64 guarantees in four lists; the challenge added 2. They reduce to the 41 of section 2.
2. **Of the 41, 22 are asserted at a behavioural boundary today, 8 in part, 9 only at function or gate level, 2 nowhere** [inferred from the inputs]. Six of the 22 run nightly only. The catalogue is incomplete: it follows the roadmap, so nine documented capabilities have no entry (section 2.3).
3. **Target shape: five tiers with stated knowledge limits.** A boundary tier per pull request carries the oracle. Only one test driver writes the on-disk layout.
4. **Path: register and rules first, then one driver, then characterisation, then retirement by set.** The driver's verbs are the application-level operations, so "tests first" and "surfaces first" are the same work [relayed CH2 6].
5. **"Retain" is a statement about the guarantee.** 5 of 15 sampled "retain" tests survive the proposed changes unchanged [relayed CH2 2.2]. No plan below counts on a test surviving.
6. **Three verdicts change by decision, and three failure modes of the new design have no test yet.** Tests first cannot cover either group.

Confidence: high on the shape and the first three phases; medium on sizes; low on the charter part, which no assessor opened.

## 2. The guarantees to preserve

Each is one sentence a test can assert without naming a present mechanism. **F**: a failure scenario. "Cap.": the capability in `needs/capabilities.csv`. "Now": **B** asserted at a command, on real git or in a corpus; **b** the same, nightly only; **part**; **fn** at function, module or gate level only; **none**. "From": TA row (its section 9), B (TB), G (TC), TD (gate), N (CH2). Test paths are in core [relayed; each path exists at head, executed].

### 2.1 Work, branches and landing

| Id | Guarantee | Cap. | Now | Asserted at that level in | From |
|---|---|---|---|---|---|
| GP-01 | Two agents work on two work packages of one Mission at once; neither sees or overwrites the other's files | C07 | part | `tests/e2e/test_worktree_owned_root_concurrency.py` (owned checkouts only) | B1 |
| GP-02 **F** | A work-package branch starts from one resolved base that contains its dependencies, or creation refuses | C08 | fn | `tests/lanes/test_issue_1684_cross_lane_base.py` | B3, N27 |
| GP-03 | A work package cannot start before each dependency is approved or done; a canceled dependency does not block | C08 | part | `tests/agent/test_orchestrator_commands_integration.py` (patches a private resolver) | TA, TB #7 |
| GP-04 | A claim in a shared checkout refuses over the user's uncommitted change; a resume is allowed | C07, C13 | b | `tests/integration/test_single_branch_write_checkout_e2e.py` | B17 |
| GP-05 | Mission work stays off the target until landing; a protected target is refused before any write; no flag turns that refusal into consent | C12 | B | `tests/terminus/test_protected_target_preflight.py`, `test_planning_claim_never_lands_code_on_target.py` | B2, TD-099 |
| GP-06 **F** | Work lands on the branch the operator named and no other | C12 | B | `tests/terminus/test_repro_4985.py` | B12 |
| GP-07 | Approved work lands, from create to landing, by documented commands | C11 | b | `tests/integration/test_coord_single_home_workflow.py` (one work package) | B4 |
| GP-08 **F** | A commit made after approval does not land without a new approval, also on resume | C11 | B | `tests/terminus/test_post_approval_commit_refused.py`, `test_post_approval_resume.py` | B5 |
| GP-09 **F** | An approval that names no commit authorises no landing, for old rows too | C11 | none | unit: `tests/consolidation/test_write_branch_bound.py` | N09 |
| GP-10 **F** | Canceled or rejected work does not land | C11 | B | `tests/terminus/test_canceled_dependency_content_refused.py`, `test_mixed_lane_canceled_content_verdicts.py` | B6 |
| GP-11 **F** | A merge that adds content of its own does not land unreviewed; a result that differs from the approved content is refused | C11 | B | `tests/terminus/test_approved_lane_resolution_route.py` | B18, TD-159 |
| GP-12 **F** | A refused or interrupted landing leaves every branch where it was; abort restores; no work package reads as landed while its content is absent | C11, C13 | B | `tests/terminus/test_abort_restores_snapshot.py`, `test_claim_refusal_before_mutation.py` | B8, TD-052 |
| GP-13 **F** | A resumed landing records no transition twice and discards no edit made after the interruption | C13 | fn | gate TD-250; `tests/consolidation/test_guarded_consolidation_sites.py` | TD-250, TB #2 |
| GP-14 **F** | A branch another actor moved is never overwritten; no checkout is left behind its own HEAD | C11, C32 | B | `tests/terminus/test_repro_4996.py`, `test_coord_teardown_cas_branch_delete.py` | B9, TD-158 |
| GP-15 **F** | Landing, cleanup and every destructive operation never lose a local file, an uncommitted edit or the only copy of a commit | C13 | B | `tests/terminus/test_consolidate_preserves_local_files.py`; function level: `tests/specify_cli/git/test_destructive_guard.py`, `test_landed_removal_obligations.py` | B10, B13, TA 3, TD-061 |
| GP-16 | A decision that trusts local evidence first checks that the remote has not moved | C32 | B | `tests/terminus/test_consolidate_sees_teammate_rejection.py`, `test_accept_sees_teammate_rejection.py` | B11, TD-076 |

### 2.2 Review, record, progression, rules and upgrade

| Id | Guarantee | Cap. | Now | Asserted at that level in | From |
|---|---|---|---|---|---|
| GP-17 | The approver is not the author; an empty work package cannot be approved | C09 | b | `tests/integration/test_6715_lane_autowalk_guards.py` (one door) | B7, TA 7 |
| GP-18 **F** | An approval with malformed review evidence is refused and nothing is appended | C09 | fn | `tests/status/test_emit.py:916` | G5 |
| GP-19 **F** | A rejection recorded after an approval sends the work package back | C09, C06 | b | `tests/scenarios/status/event-traceability.feature` (plants a log row) | G6 |
| GP-20 | One verdict for one operation through every door; every writer refuses the same input with the same code | C22 | part | one case in `tests/integration/test_default_mission_consolidate_lands_primary.py`; gate TD-332 | B16, TD-332 |
| GP-21 **F** | No event is lost or reordered under concurrent writers; a failed write leaves the record as it was; a corrupt entry is detected | C06 | B | `tests/terminus/test_status_reopen_keeps_coord_strand.py`; `tests/stress/test_concurrent_emits.py` | B14, TA 5, TD-170 |
| GP-22 | One state-changing command writes the record in one place; the same command gives the same state from any checkout | C06, C32 | fn | gates TD-308, TD-077 | TD |
| GP-23 | Every transition carries the structured actor of its hop; actor and runtime fields come from the record, never from a planning document | C06 | B | `tests/specify_cli/cli/commands/agent/test_move_task_structured_actor_6400.py`; gates TD-000, TD-253 | G14, TD |
| GP-24 | A transition the lifecycle does not allow is refused, with the reason (R24) | C06 | part | 17 module-tier files; 4 at a command | TA 6 |
| GP-25 | A Mission of each built-in type runs from create to its last step by documented commands | C14, C05 | part | `tests/next/test_plan_mission_runtime.py`; the documentation walk; research: first step only | G10 |
| GP-26 **F** | A step does not complete without the artefacts its type declares, and the refusal names each; a malformed definition never reads as a passed guard; an undeclared action is refused | C14 | part | `tests/acceptance/test_non_wp_runtime.py:71-77`; the rest by source inspection | G11, G7, G8 |
| GP-27 | A bare `next` is a query and never advances; it names the command that does | C05 | B | `tests/contract/test_next_no_implicit_success.py`; `tests/next/test_query_next_command_7553.py` | G12, G13 |
| GP-28 **F** | Of two concurrent answers to one decision exactly one is recorded and the other is told | C03, C23 | fn | `tests/next/test_next_concurrency.py:162` | G1 |
| GP-29 | A custom type and a built-in type load and are guarded through one path, with no type name in code | C15 | fn | `tests/runtime/next/test_pertype_presence_gate.py` | G17 |
| GP-30 | A research Mission needs its recorded sources before synthesis, and a user can record them | C14 | none | fabricated rows; no writer exists | G9 |
| GP-31 | With zero or several candidate Missions the tool asks or refuses; it never guesses | C30 | part | private functions; one Gherkin case | G15, TA 8 |
| GP-32 | An undeclared requirement reference is refused with one reason at every door | C04 | fn | a parity test over two implementations | G16 |
| GP-33 **F** | A deactivation survives every later promotion, a full upgrade and concurrent runs; the organisation floor holds | C17, C18 | B | `tests/acceptance/test_persistent_deactivation.py` | G3, TA 9, TD-060 |
| GP-34 | Activation answers are the same for a fixed input, through the seam and in the service | C16, C17 | B | `tests/charter/conformance/activation_ledger_cases.yaml` (about 50 cases) | G18 |
| GP-35 | A project with no activation keys gets the default types and no invented allow list | C17, C27 | part | `tests/specify_cli/upgrade/test_upgrade_keyless_project_gets_ledger.py:78` | G20 |
| GP-36 **F** | An upgrade never gives a new identity to a Mission that git already holds | C27, C30 | b | `tests/integration/migration/test_upgrade_tracked_meta_identity_6673.py:229` | G2 |
| GP-37 | A project at the supported floor converts; a current project is left unchanged; an interrupted upgrade loses no user file | C27, C29 | b | Gherkin `upgrade` (15 scenarios); `tests/e2e/test_upgrade_post_state.py` | G19, TD-302 |
| GP-38 | A user's edit to a generated file, hook or config survives upgrade and repair | C02, C27 | fn | `tests/specify_cli/tool_surface`, `tests/specify_cli/skills` | TA 6 |
| GP-39 **F** | Hook set-up reaches the real hooks directory from a subdirectory, a symlinked path and a linked worktree; a tool-installed hook never fails the user's commit | C01 | B | `tests/migration/test_repin_hooks_cli.py:74`; `tests/policy/test_lane_tip_recorder.py` | G4, B15 |
| GP-40 | Hostile paths and inputs are refused; no project data leaves the machine from an unlisted module | none (security) | fn | `tests/adversarial`; gates TD-070, TD-295 | TA 10, TD |
| GP-41 | The wheel ships built-in packs and never internal ones | C18 | B | `tests/cross_cutting/packaging` | TA 11 |

### 2.3 What the catalogue does not hold

- **Capabilities with no entry:** C10 (a human accepts the Mission; TA names it for a family only), C19, C20, C21, C24, C25, C26, C28, C31. The assessors sampled what the roadmap touches. Before a step touches one of these, its guarantee is written first. **Investigate further.**
- **Hidden guarantees.** The challenge found 2 in 30 negative classifications (GP-02, GP-09). Expect more.
- **Verdicts that change by decision.** GP-08, GP-10 and GP-11 become "`accept` lists every unreviewed commit and a human accepts the tip" under the first edition's T9 (decisions D3, D11 to D13, D18) [relayed TB 5, CH2 6].
- **GP-17 on every door breaks the one external client.** `spec-kitty-orchestrator` records every approval under one actor [relayed CH2 3.2]. The identity model comes first.
- **Failure modes of the new design, to be written with it:** N-1, an event rejected at a join after it moved a branch; N-2, an interrupted ref-moving operation whose ref another actor then moved; N-3, a ledger that did not travel with a pull request merged on a forge [relayed CH2 4.1, 4.4].
- **A guarantee that is red today.** GP-30 has no writer; its boundary test is expected to fail, which is a finding [relayed TC E1b].

## 3. Target shape of the suite

**Intended target.** Five tiers. Each has a limit on what it may know.

| Tier | Asserts | May know | Fixtures may build | May be mocked | Runs |
|---|---|---|---|---|---|
| 1. Boundary (pytest, real CLI, real git; the `tests/terminus` style) | GP-01 to GP-41, the failure scenarios first | operation names, exit status, the JSON envelope, registered refusal codes, branches and file content in git | a repository and a Mission through the driver only | nothing inside the product; a local bare remote stands for the forge | per pull request |
| 2. Scenarios (Gherkin, built wheel, three platforms) | the user promises, shared with QA (ADR `2026-10-15-1`) | what a user types and sees | through documented commands | nothing | nightly |
| 3. Contract and conformance | one corpus per owner: Events (definition, stream, command, verdict), Charter (activation, graph, context, packs); in core the door table of GP-20 and the published envelopes | the published contract only | corpus rows | nothing | per pull request, in the owning repository; core replays as a consumer |
| 4. Module | pure rules and algorithms | the public functions of the module under test | values built through the production seam | process boundaries only: clock, network, another tool's subprocess | per pull request |
| 5. Fitness checks | the constraints of `08`, from a register with class, owner and end | source structure | none | not applicable | per pull request |

Rules that follow:

1. **Tier 1 holds the oracle for structural steps.** A result must be seen before a merge, so a nightly tier cannot [relayed CH2 2.5]. Concurrency and interruption stay in pytest [relayed TA 11].
2. **One driver writes the layout.** Its verbs are the application-level operations: `create`, `start`, `submit`, `verdict`, `accept`, `land`, `abort` [relayed CH2 6; TB 6 sizes it at 300 to 600 lines]. No other test file names `meta.json`, the status log, `.worktrees` or a topology. The driver uses the strong door, never `agent status emit`.
3. **Tier 4 names no underscore symbol and patches no name in another module.** A helper is covered through the public function that uses it.
4. **A refusal is asserted by its outcome first** (exit status, no branch moved, content absent), then by a registered code. Message fragments are asserted in tier 2 only.
5. **A rule is tested on a specimen the test builds**, never on the whole present set (TC E3).

**Current implementation:** the module tier with private reach. **Transitional:** a both-shapes parameter on the driver (end: T11); `tests/characterization` (end: the tier-1 test of the same promise exists). **Legacy to retire:** per-migration tests, topology-parametrised fixtures, autouse fixtures of retired mechanisms.

## 4. How to get there without losing protection

| Phase | Work | Changes product code | Reversible |
|---|---|---|---|
| A. Register and rules | The gate table of TD becomes a register (class, subject, owner, end). Four ratchets that drain towards removed mechanisms are frozen. The catalogue of section 2 is ratified and the capability gaps filled. The rules of section 5 replace the present ones | no | yes |
| B. The driver | Tier 1 driver with the operation verbs, against today's commands | no | yes |
| C. Characterisation | Tier 1 tests for the inherited guarantees, through the strong door, on today's implementation. First the **F** rows that are "fn" or "none": GP-02, GP-09, GP-13, GP-18, GP-28; then the "part" rows | no | yes |
| D. Per step | The step states the GP ids it must keep green, the directories and gates it deletes, and the hygiene lists it edits. Mechanism-bound tests retire in the same change as the mechanism | yes | by revert, while later steps have not built on it |
| E. After T11 | Tombstones become one list of retired names with an end (T14). The 34 parallel homes fold into one per package | no | yes |

Phases A, B and the "none" and "fn" rows of C precede every structural step. All four assessors and the challenge agree on that.

**Per step** [relayed TB 6, TC 6, TD 10, with the challenge's corrections]:

| Step | Before | With the step |
|---|---|---|
| T2 | the tests that patch private resolvers restated at the one resolver | GP-31 at a command |
| T4 | GP-25 per built-in type, GP-26, GP-29 | the table-identity tests and the reverse-direction parity test retire; the message-prefix protocol is fixed, not pinned |
| T5 | the door table (GP-20) with today's verdicts recorded as differences | the ten files of the second executor's privates retire; the fact guards move once |
| T6, T7 | GP-18, GP-19 (without a planted row), GP-23, GP-24 | rule tests move to the Events corpus, not to a Python package (R22) |
| T8 | GP-21, GP-22 | N-3 written with the design |
| T9 | GP-01, GP-02, GP-05 to GP-16 green on the old shape | the same tests judge both shapes; N-1, N-2 added; the three verdicts change in one place, citing the decision |
| T10 | GP-27, GP-28 | engine-internal tests retire |
| T11 | every GP of section 2.1 green on the new shape | the dedicated directories and 29 gates go as sets |
| T12 | corpus rows in the charter system for graph, context and pack rules (unsized) | Python-object tests retire; 38 gates relocate |
| T14 | converter scenarios per supported starting shape (GP-35 to GP-37); ledger tests that build their own registry | per-migration tests and the registry gates retire |

**Size** [inferred; the inputs do not add up]. TB estimates 60 to 110 tier-1 tests for 18 guarantees, TC 40 to 60 statements for 20. With the overlap removed, 100 to 150 tests is a working figure. A serial run is likely 20 to 60 minutes and parallelises by file [relayed TB 6].

## 5. Rules for agents

They replace the rules of deliverable 10, section 10, in the charter, `CLAUDE.md` and `DIRECTIVE_041`. None is enacted by this assessment.

1. **Protect guarantees, not tests.** A change names the GP ids in its blast radius and keeps them green. "Keep the tests green" is not an instruction.
2. **New behaviour is tested at the tier that owns it** (section 3). No test of an underscore name; no patch of a name in another module; no hand-written layout outside the driver.
3. **A step that retires a mechanism retires its tests and gates as a set**, listed in the step, after the GP ids they held are green in tier 1. No verdict per test.
4. **A failing test is classified before it is fixed** (section 6). "Obsolete with the mechanism this step retires" is a legal class.
5. **A removal is not judged on changed-line coverage.** It is judged on its GP list and on a collect-only pass over the suite.
6. **The red-first test of a removal is the tier-1 test of what stays.** No absence gate without an end.
7. **"Keep the gates green" applies to the invariant and hygiene classes of the register.** A ratchet has an owner and an end. A cap that drains towards a mechanism marked for removal is frozen.
8. **The pack definition is the reference** where a pack and a code table state one rule.
9. **A guarantee that cannot be stated without naming a mechanism is not a guarantee.** Say so in the change and ask.

## 6. Regression or obsolete expectation: the procedure

For a red test during the migration, in order:

1. **Did it fail to collect, or on a name** (`ImportError`, `AttributeError`, a missing patch target)? It gave no verdict. In X1, 31 of 49 failures were of this kind. Go to step 4.
2. **Is it a tier-1 test of a GP?**
   - It fails on the outcome (exit status, a branch moved, content on the target, the record): **genuine regression**, unless a recorded decision changed that verdict. Then the expected verdict changes in that one test and cites the decision.
   - It fails only on a code literal or message text: a rename. Update it from the register.
3. **Is it in the step's retirement set?** Retire it with the set, if the GP ids of the set are green in tier 1.
4. **Otherwise, state in one sentence what it guarantees.**
   - The sentence is in the catalogue and green in tier 1: a duplicate below the boundary. Remove it.
   - The sentence is in the catalogue and not asserted in tier 1: **stop**. Write the tier-1 test first, on the unchanged code. This is the GP-02 and GP-09 case.
   - The sentence needs the mechanism's own words (a topology name, a phase, a file split): obsolete with the mechanism.
   - The sentence is new and mechanism-free: a candidate guarantee, "investigate further"; a human decides.
5. **Cross-check the tiers.** Module tier red with tier 1 green: structure. Tier 1 red with module tier green: regression. The first X3a showed the former [relayed TB 3].

The verdict is recorded per set with one example. A boundary test can itself be obsolete when its premise is gone (CH2 P02); step 4 applies to it too.

## 7. What to measure instead of coverage and counts

| Measure | Today | Direction |
|---|---|---|
| Guarantees asserted in tier 1, of the catalogue | 22 of 41, six nightly only [inferred] | all, per pull request |
| Guards whose silencing fails a tier-1 test (the X3a and X3b method) | 2 tried, both caught | every guard behind a GP |
| Precision of a red result: genuine regressions among the failures of a step | X1: 0 of 49; E1a: 3 of 15; X3a: 8 of 49 | rising |
| Test functions that reference a private symbol or patch a source name | 27% and 6% | falling; zero in new tests |
| Test files that write the layout by hand | about 850 write `meta.json` | none outside the driver |
| Files that fail to collect under a one-name vocabulary change | X1: all 1,150, then 79 | none |
| Cells of the door table (guard by door) with a recorded verdict | one case | all |
| Register entries with an owner and an end; gates whose subject is gone | none; 48 would pass silently | all; none |

Coverage and counts stay as diagnostics, not as acceptance evidence for a step (R21).

## 8. Risks

| Risk | Mitigation |
|---|---|
| Tests written first pin today's doors and verdicts | the driver's verbs are the target operation names; the three changing verdicts are marked with their decisions |
| A defect is characterised as a guarantee | each tier-1 test states a catalogue sentence |
| A set retirement loses a guarantee nobody named | section 6, step 4; fill the capability gaps in phase A; the observed rate is 2 in 30 |
| The oracle sits in a nightly tier | tier 1 runs per pull request; GP-04, GP-07, GP-17, GP-19, GP-36, GP-37 gain a tier-1 statement |
| Tier 1 is too slow per change | split by file; if needed a fast tier on the application-level operation [relayed TB 8] |
| Deleting tests trips hygiene gates and meta-gates | each step names the lists it edits |

## 9. What is reversible

- **Reversible at no cost:** phases A to C and E: tests, a register and rule text.
- **Reversible by revert:** a set retirement, until later steps build on the removed mechanism. The irreversible act is the removal of a mechanism or a change of persistent data, not the removal of its tests.
- **Not reversible in practice:** a corpus relocated to another repository, once its releases depend on it.

**What would change this strategy.** Evidence that today's commands cannot arrange the scenarios without hand-written files would weaken phase C. A decision to keep per-line proof at landing keeps GP-08, GP-10 and GP-11 at today's verdicts, and more of `tests/consolidation` is rewritten than removed [relayed TB 8].
