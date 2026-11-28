---
doc_status: draft
updated: '2026-11-28'
---

# 10. Test suite obstruction map

Deliverable 10 of the extension (ruling R21). Consolidator K5, profile `synthesizer-sam`. The profile writes to its own directory; the envelope names this file, so the envelope wins. Sources: the four papers under `tests/` (TA, TB, TC, TD) and `challenge/extension-challenge.md` (CH2). Table: `10-test-suite-obstruction-map.csv` (276 rows: 68 families, 40 gate groups, 35 single gates, 105 sampled tests, 18 guarantee rows, 10 experiment groups). The guarantees `GP-01` to `GP-41` are defined in deliverable 11.

Tags: [read] and [executed] are mine at head; [relayed X] is a statement of a named input, not re-checked. Paths are in core.

## 1. Conclusion: the hypothesis holds in part, and not where it was expected

**The suite obstructs through its arrangement, its naming and its rules, not through wrong failures on small changes.**

For the hypothesis:

1. **A third of the tests are bound to the present internal structure.** 27% of test functions reference a private symbol of the source and 6% patch a name inside a source module; 13 of 14 sampled ones break under a rename that changes no behaviour [relayed TA 4].
2. **Nearly all the rest enter below the command boundary.** 5% of test functions go through the CLI alone [relayed TA 4]. The roadmap rewrites packages behind that boundary.
3. **The present on-disk design is copied into test files.** About 1,100 test files name `meta.json`, 670 the status log, 500 the `.worktrees` layout [relayed TA 5].
4. **A red test does not tell a regression from a rename.** Removing two topology names failed 49 tests; 31 failed on the name alone [relayed TB X1].
5. **A quarter of the gate files die or fail without a violated invariant** (85 of 345), and meta-gates pin the gate set itself [relayed TD 4, 5].
6. **The rules given to agents price removal above addition** (section 10).

Against it:

1. **The small steps are not blocked.** Switching the frontmatter mirror off failed 4 of 468 tests, all tests of the mirror. Removing one per-type guard entry failed 15 of 206, and three of those found a real defect [relayed TC E1a, E2; re-run by CH2].
2. **The assessors did not call inconvenient tests bad.** Of 30 negative classifications sampled by the challenge, 27 are right, 2 are right but hide a guarantee nobody named, 1 is too harsh, none is wrong [relayed CH2 2.1].
3. **A true regression is seen at the right level.** With the approval bound silenced, 8 of 16 boundary tests failed with "must be refused, got exit 0" (`tests/terminus/test_post_approval_commit_refused.py:80-85` [read]) [relayed TB X3a].
4. **125 gate files protect something the target also wants** [relayed TD 3].

**The positive numbers give no comfort.** Of 15 tests and gates classed "retain" or "unaffected", 5 survive the proposed changes unchanged, 6 with an edit, 4 not at all [relayed CH2 2.2]. Here "retain" means "the guarantee is wanted". It is not a forecast that the test survives, and no figure below counts surviving tests.

**Recommendation.** Treat the suite as a store of 41 guarantees (deliverable 11) in a form that must change. Preserve the guarantees; let the tests follow their mechanisms. Confidence: high on direction, medium on shares, low on counts.

## 2. The evidence and its limits

| Figure | Source | What it is |
|---|---|---|
| 4,369 test files; 51,300 to 51,700 test functions | TA 3; CH2 X-04 | a count; four totals within 1% |
| 27% private, 6% patch a public name, 5% CLI only, 45% a public name of an internal module | TA 4 | a count by AST |
| 29% would not survive a behaviour-preserving rewrite (25 to 33%) | TA 4 | an estimate from a sample of 30 |
| 14,554 functions coupled to workspaces and landing; 28,596 to lifecycle, types, charter, upgrade | TB 2; TC 2 | counts of naming, upper bounds; **not additive**: 8,443 are in both, the union is 34,709 (67%) [CH2 X-05] |
| "5,000 go, 4,300 replaced, 5,300 stay" | TB 6 | an extrapolation, plus or minus 1,900; "stay" is an upper bound |
| Dispositions by share of functions | TA 10 | an extrapolation: a family label applied to every function |
| 85 gates die or fail wrongly; 189 untouched | TD 4 | an inference: 270 of 345 classed by name, none run; 2 of 5 sampled "untouched" gates fail [CH2 X-08] |
| 112 Gherkin scenarios | TA; my grep [executed] | a count; TC wrote 122 |

Limits:

- The samples are 30 (TA), 56 (TB), 49 (TC), 55 (TD), 45 (CH2). A share from 15 draws carries about 25 points either way.
- No gate and no whole directory was run.
- The 45% class decides the size of the problem. TA's sample of 10 says it asserts behaviour through an internal door; none survives a redrawing of modules.
- Four of TB's 20 "obsolete" tests are obsolete only if work-package branches replace shared lanes [relayed TB 4].

## 3. Failure scenarios a replacement must still handle

Carry these first. Each is asserted today through a mechanism a step removes or moves. The assertion specifies the replacement; the arrange step is rewritten in every case [relayed TB 5]. Full statements are in deliverable 11.

| Id | Scenario | Asserted today | Step |
|---|---|---|---|
| GP-08 | A commit after approval does not land unapproved, also on resume | `tests/terminus/test_post_approval_commit_refused.py` | T9 |
| GP-09 | An approval that names no commit authorises no landing | unit only: `tests/consolidation/test_write_branch_bound.py` | T6, T9 |
| GP-10 | Canceled or rejected work does not land | `tests/terminus/test_canceled_dependency_content_refused.py` | T9 |
| GP-11 | A merge with content of its own does not land unreviewed | `tests/terminus/test_approved_lane_resolution_route.py`; gate TD-159 | T9 |
| GP-12 | A refused or interrupted landing leaves every branch where it was; abort restores | `tests/terminus/test_abort_restores_snapshot.py`; gate TD-052 | T9, T11 |
| GP-13 | A resumed landing records nothing twice and discards no later edit | gate TD-250; a private function with a patched proof (TB #2) | T9 |
| GP-14 | A concurrent move of a branch is never overwritten | `tests/terminus/test_repro_4996.py`; gate TD-158 | T9 |
| GP-15 | Landing and cleanup never lose a file, an edit or the only copy of a commit | `tests/terminus/test_consolidate_preserves_local_files.py`; function level: `tests/specify_cli/git/test_landed_removal_obligations.py` | T9, T11 |
| GP-06 | Work lands on the branch the operator named | `tests/terminus/test_repro_4985.py` | T9 |
| GP-02 | A work-package branch starts from one resolved base that contains its dependencies, or creation refuses | function level: `tests/lanes/test_issue_1684_cross_lane_base.py`; gate TD-121 | T9 |
| GP-21 | No event is lost under concurrent writers; a failed write leaves the record as it was | `tests/terminus/test_status_reopen_keeps_coord_strand.py`; gate TD-170 | T8 |
| GP-18 | An approval with malformed evidence is refused; nothing is appended | function level: `tests/status/test_emit.py:916` | T6, T7 |
| GP-19 | A rejection after an approval sends the work package back | `tests/scenarios/status/event-traceability.feature` | T6, T7 |
| GP-28 | Of two concurrent answers, exactly one is recorded | `tests/next/test_next_concurrency.py:162`, on the run cursor | T10, T8 |
| GP-26 | A malformed manifest never reads as a passed guard | source inspection and a private function | T4 |
| GP-36 | An upgrade never gives a held Mission a new identity | `tests/integration/migration/test_upgrade_tracked_meta_identity_6673.py:229` | T14 |
| GP-33 | A deactivation survives promotion and upgrade | `tests/acceptance/test_persistent_deactivation.py`; gate TD-060 | T12, T14 |
| GP-39 | Hook set-up reaches the real hooks directory | `tests/migration/test_repin_hooks_cli.py:74` | T13, T14 |

**Two hidden guarantees** were found only by the challenge [relayed CH2 2.1]. GP-09 sits behind a test rightly classed "obsolete": the rule moves to the write path, and 2,907 of 3,705 approved rows carry no stamp, so it is also the legacy case. GP-02 sits behind a gate classed "remove": the gate dies with the allocator, the rule does not, and TB and TD each left it to the other.

**One scenario is weaker than it looks.** GP-19's plants a row in the status log stamped ten minutes ahead (`event-traceability.feature:9-16` [relayed CH2 2.5]). Where clocks order nothing, the guarantee moves to the join of two histories.

**Three failure modes of the new design are in nobody's list** and cannot be written first: an event rejected at a join after it already moved a branch; an interrupted ref-moving operation whose ref another actor then moved; a ledger that did not travel with a merged pull request [relayed CH2 4.1, 4.4, 6].

The 21 strict `xfail` markers of the landing directories are a second list; nobody read them one by one [relayed TB 5]: investigate further.

## 4. The map by family

Sixteen of 68 family rows; the rest are in the CSV. "Private": share of functions that reference an underscore name of the source [relayed TA, TB, TC].

| Family (test functions) | Protects (kind) | Coupling | Obstructs | Disposition |
|---|---|---|---|---|
| `tests/specify_cli/cli` (5,605) | command behaviour (implementation detail over a real contract) | 57% private; patched root resolvers | T5 | rewrite at the boundary |
| `tests/consolidation` (2,953) | landing rules as claim, window and rollback internals (guarantee through the mechanism) | 43% private; 71% of files name a topology term | T5, T9, T11 | rewrite at the boundary |
| `tests/terminus` (240) | interrupted, raced and adversarial landings, real CLI and git (failure scenarios) | hand-written layout; refusal-code literals | T9, T11 | keep the assertions; rewrite the arrange |
| `tests/status`, `tests/specify_cli/status` (2,048) | transitions, atomicity, reducer order (contract mixed with store layout) | 29% private; the log by file name | T6, T7, T8 | rewrite; consolidate the homes |
| `tests/lanes`, `tests/coordination`, `tests/mission_runtime`, second homes (2,779) | lanes, coordination branch, placement (present mechanism; some failure scenarios) | up to 100% of files name a topology term | T8, T9, T11 | remove with the mechanism, after GP-02, GP-15, GP-21 are restated |
| `tests/runtime`, `tests/next`, a third home (2,030) | step engine internals (implementation detail over a real contract) | 49 to 75% private | T4, T10 | rewrite at `next` |
| `tests/missions` (257) | type definitions, per-type tables (mechanism over a real capability) | 37% private | T4, T10 | rewrite |
| `tests/charter`, `tests/charter_offering` (6,555) | activation, context, pack content (contract held in a transitional copy, R22) | 32 of 979 files name a seam module | T3, T12 | relocate to the charter service's corpus |
| `tests/upgrade`, migration and compat homes (about 3,500) | each migration; the ledger (compatibility path) | the whole registry through an autouse fixture | T14 | remove; restate GP-36, GP-37 first |
| `tests/integration` (1,136) | journeys on hand-built state, nightly (guarantee through the mechanism) | 78% of files name the layout | T5 to T11 | rewrite the arrange through commands |
| `tests/review`, `tests/specify_cli/acceptance` (1,035) | review range, independence, the accept gate (behaviour and contract) | 23 to 33% private | T5, T9 | rewrite |
| `tests/specify_cli/orchestrator_api`, second home (286) | API verbs (contract reached through internals) | 43 to 57% private | T5, T9 | rewrite as the door table of GP-20 |
| `tests/specify_cli/tool_surface`, `skills` (1,356) | per-tool rendering, install, repair (behaviour) | low | T13 | simplify |
| `tests/architectural`, `tests/contract` (3,664) | section 5 | ledgers and meta-gates | every step | by class |
| `tests/e2e` (9), `tests/scenarios` (112 scenarios) | what a user sees (behaviour) | built CLI; 13 titles name a present mechanism | none by design | retain the guarantee |
| 74 small families and unread packages (about 7,300) | not established | not measured | not attributed | investigate further |

**Three cautions on the "survivor" tier** [relayed CH2 2.5; `tests/scenarios/README.md:3-5`, `.github/ci-module-registry.yml:79, 934, 1153` [read]].

1. The scenario tier, `tests/integration` and `tests/e2e` run nightly; `tests/terminus` runs per pull request. A nightly oracle is not seen before a merge.
2. Two features drive `agent status emit`, the weaker door. Consolidating the doors changes their verdicts.
3. A boundary test can still be obsolete. `test_single_branch_write_checkout_e2e.py::test_action_implement_accepts_next_bookkeeping` assumes `next` leaves files dirty in the tree; when `next` writes nothing there, it has no subject [relayed CH2 P02].

## 5. Gates and ratchets

| Class | Files | Under the roadmap | Disposition |
|---|---|---|---|
| Invariant of the intended architecture | 125 | the rule stays; many name a subject that moves | retain the rule; repoint; relocate 38 to the charter system, open-packs, Events |
| Hygiene of CI, tests and documents | 129 | classed untouched; some list source or test files that go | retain; consolidate the CI-wiring gates |
| Obsolete or transitional mechanism | 62 | die with the subject; 19 "tombstones" keep a retired name absent and no step ends them | remove with the mechanism; one list of retired names with an end |
| Pins the present structure | 15 | fail without a violated invariant | remove, or replace with a fitness check |
| Past incident | 14 | mostly behavioural | rewrite at a boundary before the step |

Across classes: 68 files die with their subject, 17 fail wrongly, 71 keep a rule and need a new subject, 189 are classed untouched (an upper bound) [relayed TD 3, 4].

1. **"Keep the gates green" means "keep the present structure" for 77 files.** A gate names the surviving module as the rule: `tests/architectural/test_no_legacy_status_emit_callers.py:20-26` allows three files [read]. Others pin a file split (TD-297, TD-013).
2. **Deleting a gate is an edit in three to five guarded files**: shard timings, the ratchet meta-test (TD-241), the battery partition (TD-009), the declared read paths (TD-090) [relayed TD 5].
3. **A dying gate does not always say so.** Of 68, 20 go red when the subject goes; 48 pass with nothing to scan and read as assurance [relayed TD 4].
4. **The ratchets shrink towards the present design's clean form.** 30 caps hold 1,015 exceptions; none has an owner or an end as data; four drain towards a mechanism the roadmap deletes [relayed TD 6].
5. **Deleting tests is itself gated.** `test_ruff_pytest_style_baseline.py` fails when a baselined test file is deleted (89 listed, 7 in directories proposed for removal); `test_mypy_scoped_typing_debt.py:34-36` lists `status/store.py` [relayed CH2 P11, P14].

No existing gate checks one of the 27 constraints of `08` in full; 15 in part, 12 not at all. The tooling suffices for the static ones [relayed TD 7, 8].

## 6. Coupling

| Channel | Evidence | Effect |
|---|---|---|
| Private imports at module level | 42% of functions sit in a file with one [relayed TA 4] | one rename fails the whole file at collection |
| Shared factory at import time | `COORD_TOPOLOGIES` at `tests/_factories/coord_mission.py:120-122` [read], imported by a conftest | one vocabulary change: 0 of 1,150 files collected [relayed TB X1] |
| Hand-written layout | about 850 files write `meta.json`, 335 run `git worktree add` [relayed TA 5] | operational state (R25) has several hundred private copies of where it lives |
| A general rule tested on the whole present set | an autouse fixture restores the global migration registry (`tests/upgrade/conftest.py:12`) [relayed TC E3] | a partial deletion gives 101 setup errors |
| Fixtures of retired mechanisms | `_enable_saas_sync_feature_flag` (`tests/conftest.py:519-522` [read]) | a retired mechanism kept its scaffolding |
| A test that fixes the direction of authority | `tests/dossier/test_manifest_guard_parity.py:29, 88` [read] | holds the pack to the Python table, the direction T4 reverses |
| State no user can reach | research fixtures write `source_documented` rows by hand; no source writes one [relayed TC E1b] | green on an unreachable state |

## 7. Duplication across tiers

The duplication is inside the module tier, across parallel homes, not up the pyramid [relayed TA 6].

| Rule | Functions | Module tier | Command or API | Terminus | Scenario |
|---|---|---|---|---|---|
| Illegal transition refused | 97 | 17 files | 4 | 0 | 0 |
| Commit after approval refused | 50 | 17 | 4 | 8 | 1 |
| Protected target refused | 31 | 17 | 7 | 3 | 0 |
| Review independence | 40 | 8 | 4 | 1 | 0 |
| Ambiguous handle refused | 84 | 21 | 21 | 0 | 0 |

34 package names have two or more test directories. The transition rule is asserted in six, which mirrors the three implementations of the state machine.

## 8. What the experiments showed

Disposable clones, named files, one process [relayed TB 3, TC 3]. R: re-run by the challenge with the recorded counts.

| Simulated simplification | Did not collect | Failed | Genuine regression | Guarantee to carry over | Obsolete |
|---|---|---|---|---|---|
| X1: two topology names removed | first 0 of 1,150 files collected; then 79 files (980 functions) | 49 of 206 in ten files | 0 shown | 18 are an artefact of the crude mapping, not a verdict | 31 fail on the name |
| X2: second landing executor deleted | 10 of 36 files (76 functions) | 16 of 131 run (a lower bound) | 0 | the 16: the verb must stay as a thin adapter | the 10 files pin the executor's privates |
| X3a: approval bound never refuses | 0 | 49 of 148 | 8 boundary | 41 unit failures restate the same rule | 0 |
| X3b: status-surface guard returns no loss (R) | 0 | 10 of 42 | 0 | 2 scenario tests: no committed event is dropped | 8 unit tests of the guard function |
| E1a: `plan` out of the Python guard table (R) | 0 | 15 of 206 | 3: the message-prefix protocol | 6 direct calls below the boundary | 6 pin the table |
| E1b: research, documentation out too | 0 | 24 of 284 | with E1a: 3 of 39 | 22 of 39 | 14 of 39 |
| E2: frontmatter mirror off (R) | 0 | 4 of 468 | 0 | 0 | 4 |
| E3: 70 migrations below 3.2 deleted | 59 files; 51 after one module restored (945 tests, 22%) | not run | 0 shown | 25 files test runner rules on an old specimen | 26 `test_m_*` files |
| E3r: ten ledger and runner files | 0 | 4 failed, 101 errors in setup | 0 shown | the ledger rules cannot start | 4 |

Collection is a single point of failure. A unit tier can go red while the guarantee stands: a first X3a failed 19 unit tests and none of 9 boundary tests. The architect's example runs today: with the `plan` entry gone the pack manifest governed, and every test that drives a plan Mission through `next` passed.

## 9. Obstruction by roadmap step

| Step | Tests | Gates (wrongly fail / die / repoint) | Nature |
|---|---|---|---|
| T1 | few | 0 / 3 / 0 | none; keep the shim-registry schema as a register |
| T2 | tests that patch private resolvers | 2 / 2 / 3 | restate at the one resolver first |
| T3 | 32 of 979 charter files use the seam | 0 / 1 / 8 | supports the step |
| T4 | 15 to 25 go, 40 to 70 rewritten of 725 | 1 / 0 / 3 | low; one parity test holds the reverse direction; GP-26 first |
| T5 | about 76 go; API tests change verdict (not counted) | 4 / 0 / 4 | file-split pins; the door table is missing |
| T6, T7 | mirror: 4; state names: edits in about 450 files | 5 / 4 / 19 | mechanical; a gate names the two shells as the rule |
| T8 | none go | 0 / 3 / 12 | GP-21 must exist first |
| T9 | none go; the boundary suite judges both shapes | 4 / 7 / 10 | verdicts of GP-08, GP-10, GP-11 change by decision |
| T10 | most of 92 engine-internal files | 1 / 4 / 8 | GP-28 sits on the run cursor |
| T11 | about 5,000 go, about 4,300 give way (extrapolated) | 8 / 29 / 12 | the largest; meta-gates; one shared factory |
| T12 | about 490 files reach Python objects | 0 / 23 / 22 | the corpus holds about 50 activation cases only |
| T13 | few | 0 / 0 / 3 | none found |
| T14 | 3,000 or more | 1 / 6 / 4 | the registry is process-global in tests |

The first edition's "a Verify per step and no test work" does not stand [relayed CH2 5].

## 10. Incentives

| Rule (source) | Effect on an agent asked to remove a mechanism | What it would need to say |
|---|---|---|
| "Every new branch/helper needs tests in the same PR"; "Prefer testable extractions" (`CLAUDE.md:396-397` [read]) | tests of private helpers by instruction: the origin of the 27% | new behaviour is tested at the boundary that owns it; a helper is covered through it |
| Diff-coverage gate, 90% (`.github/workflows/ci-aggregate.yml:336` [read]) | a deletion scores nothing; keeping old tests is the cheap pass | a removal step is judged on its listed guarantees |
| Deletion only for "provably zero-coverage or superseded tests" (`DIRECTIVE_041` [read]) | a verdict per test on thousands of failures | tests of a retired mechanism retire as a set, against the guarantees the step names |
| "Only failures that are red on your branch and green on the base are yours" (`CLAUDE.md:373` [read]) | every failure a removal causes is the agent's to fix | add a class: obsolete with the mechanism the step retires |
| No whole-suite run in a Mission (`CLAUDE.md:108` [read]) | the blast radius appears in CI, after the work | a removal step runs a collect-only pass and the boundary suite |
| Red-first (charter) | a removal adds an absence gate | the red test of a removal is the boundary test of what stays |
| "Keep the gates green"; meta-gates (TD 5) | preserves the structure 77 gates pin | scoped to the invariant and hygiene classes; each step lists the gates it deletes |
| Shrink-only ratchets without an end (TD 6) | effort drains towards mechanisms marked for removal | each cap has an owner and an end; four are frozen |
| "reconcile-to-guard, never the reverse" (`tests/dossier/test_manifest_guard_parity.py:29` [read]) | keeps the Python table the reference | the pack definition is the reference |
| "Assert the observable contract … not the internal call graph" (`DIRECTIVE_041` [read]) | the right rule; no gate enforces it | keep; enforce for new tests |

The first eight name tests and lines, never a guarantee. The absorption ledger and the issue-named census push the right way [relayed TA 7].

## 11. Disagreements kept visible

| Point | Positions | Reading here |
|---|---|---|
| Does a boundary test exist | TB: most landing guarantees have one. TA: the user boundary is nearly empty for five common rules | both; landing has `tests/terminus`, the lifecycle rules have none |
| Which boundary carries the oracle | TB: pytest with the real CLI. TC: Gherkin | the per-pull-request tier (CH2 6) |
| Relocation "to the events package" | TC. CH2: that Python destination is withdrawn (R22) | the Events conformance corpus |
| "Stay" and "untouched" | TB 5,300; TD 189. CH2: too high | upper bounds |

## 12. Labels

**Intended target:** the guarantees; `DIRECTIVE_041`; a boundary tier per pull request; gates as fitness checks of the target. **Current implementation:** the module tier with private reach; invariant gates with present subjects. **Transitional:** `tests/characterization`, the parallel homes, a both-shapes parameter on the boundary driver (end: T11); the tombstones (end: T14); every ratchet (end to be given). **Legacy to retire:** migration test files, fixtures of retired mechanisms, tests of the second executor's privates, topology-parametrised fixtures.

**What would change this map.** A larger sample in which two thirds of "retain" tests survive unchanged would withdraw the caution of section 1. Evidence that the 45% class asserts structure would enlarge the obstruction.
