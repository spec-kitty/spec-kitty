---
doc_status: draft
updated: '2026-11-28'
---

# TB: impact of the proposed simplifications on the suite, workspaces and landing

Assessor TB, profile python-pedro. The profile's "implement" and "run the full quality gate" yield to the envelope: this part assesses, and runs only named files in disposable clones. References are `repo:path:line` in `spec-kitty` at head. Tags: [read], [executed], [inferred]. Rows are in `TB-tests.csv` (56 sampled tests, 6 static counts, 4 experiments, 18 guarantees).

## 1. Conclusion

- **The hypothesis holds in part.** For workspaces and landing the suite protects real guarantees, and most of them already have a test at the command boundary. The obstruction is elsewhere: in how tests are arranged and named.
- **About a third of the suite is coupled to these mechanisms.** 1,150 of 4,369 test files import or patch the seven packages; they hold 14,554 of 51,615 test functions [executed].
- **In a seeded sample, 20 of 45 affected tests protect nothing that outlives the mechanism, 17 protect a real guarantee through an internal symbol, 8 would survive.** Extrapolated: about 5,000 test functions go, about 4,300 are replaced, about 5,300 stay.
- **A failing test does not tell a regression from a rename.** Removing two topologies failed 49 tests in ten files; 31 failed on the name alone. Removing the approval bound failed 49 tests in six files; 8 of them showed the unreviewed file on the target.
- **One shared factory can stop everything.** A single import-time reference in a test factory aborted collection of all 1,150 files.
- **Recommendation: tests first.** Write about 60 to 110 boundary tests for 18 named guarantees against today's implementation, arranged through commands, before T8. Confidence: medium-high on the direction, medium on the numbers.

## 2. Static picture

Method [executed]: an AST scan of every `tests/**/*.py` (4,835 files, `__pycache__` excluded) for imports of, and dotted string literals (the `mock.patch` form) naming, `specify_cli.lanes`, `.workspace`, `.coordination`, `.consolidation`, `mission_runtime`, `kernel.git_topology` and `specify_cli.orchestrator_api.consolidation`. The refusal-code vocabulary is the set of upper-case string constants in those source packages (231 literals). A count of test functions is the number of `def test*` in the matching files, before parametrisation; `pytest --collect-only` on the same files gives 21,294 items with no error.

| Package | Files | Test functions | Lines |
|---|---|---|---|
| `specify_cli.lanes` | 452 | 5,957 | 206,007 |
| `specify_cli.workspace` | 121 | 1,699 | 57,373 |
| `specify_cli.coordination` | 464 | 6,289 | 223,591 |
| `specify_cli.consolidation` | 327 | 4,415 | 136,901 |
| `mission_runtime` (whole package, not only placement) | 453 | 5,962 | 204,585 |
| `kernel.git_topology` | 27 | 460 | 11,783 |
| `orchestrator_api.consolidation` | 14 | 226 | 6,467 |
| **Union** | **1,186** (1,150 test files) | **14,554** | **483,703** |

The source of these packages is about 78,000 lines (A/mechanisms/M1 §4, M7 §4 [relayed]). The tests coupled to them are six times that.

| Of the 1,186 files | Files | Test functions in them |
|---|---|---|
| name a refusal code of these packages | 312 | 5,086 |
| name a topology literal (`single_branch`, `lanes_with_coord`, a `MissionTopology` member) | 324 | 4,556 |
| name an internal landing phase or a run-record field (`phase_gate`, `pre_mutation_refs`, ...) | 118 | 1,822 |
| import or patch an underscore name of these packages | 252 | 3,636 |
| name `lanes.json`, `.worktrees`, `coordination_branch` or a topology key | 717 | 9,826 |
| drive a command (`CliRunner`, a subprocess of `specify_cli`, `run_terminus`) | 276 | not counted |

Spread: 507 files and 5,953 test functions sit in ten directories that exist for these mechanisms (`tests/consolidation` alone 198 and 2,838). The other 643 files and 8,601 functions are spread over 31 other top-level directories; the largest is `tests/specify_cli/cli` (198 files). A further 258 files name the on-disk layout without importing any of the packages.

Fixtures. 193 files use one of the layout builders (`make_coord_mission`, `build_coord_mission`, `build_lanes_mission`, `flat_mission`, `CoordTopologyContext`, ...) [executed: grep]. The builders write `meta.json`, `lanes.json` and work-package files by hand (`tests/terminus/conftest.py:672-675` [read]). Support code for `tests/terminus` and `tests/_factories` is 5,740 lines.

## 3. Experiments

In disposable clones, with the synced interpreter and `PYTHONPATH=<clone>/src`, one process at a time (`-p no:xdist -p no:cacheprovider -o addopts=`). A mutation simulates a simplification; none is a proposal.

| # | Mutation | Scope run | Result [executed] |
|---|---|---|---|
| X1 | Remove `MissionTopology.LANES` and `.COORD` (`src/mission_runtime/context.py:44`); map 31 source references to `LANES_WITH_COORD` | collect-only on 1,150 files, then 20 seeded files | First run: **0 collected**. The session aborts while loading `tests/coordination/conftest.py`, through `tests/_factories/coord_mission.py:121`. After patching three support files: **79 files do not collect** (980 test functions, 2,013 items). 152 test files name the two members. Ten seeded files that name them: **49 of 206 fail**, 31 with `AttributeError` on the name, 18 because the crude mapping sends a lanes Mission to a coordination branch. Ten seeded files with a topology literal that do not name them: **2 of 142 fail**. |
| X2 | Delete `orchestrator_api/consolidation.py` and its two verbs (`commands.py:171, 618-619`) | collect-only on 36 files that mention the verbs or the module, then 12 files | **10 files do not collect** (76 test functions); 9 of the 10 import underscore names such as `_execute_lane_merge`, `_apply_lane_merge_cleanup`, `_MergePreflightResult`. Of 168 items in 12 collectable files, 131 ran before the time cap: 115 pass, **16 fail** because the verb is gone. |
| X3a | The approval bound never refuses a post-approval commit: `check_lane_effective` (`consolidation/approved_bound.py:918`) and `_outside` (`write_branch_bound.py:138`) | 3 boundary files, 3 unit files | **49 of 148 fail.** Boundary: 8 of 16, each with "must be refused, got exit 0" (`tests/terminus/test_post_approval_commit_refused.py:80`). Unit: 41 of 131. |
| X3b | `committed_events_missing_from_worktree` returns no loss (`coordination/status_surface_guard.py:46`) | the 3 files that name the guard | **10 of 42 fail.** 8 are unit tests of the function. 2 are scenario tests: "never erases events the branch committed" and "never drops the strand". |

What the experiments show.

1. **Collection is a single point of failure.** One module-level tuple (`COORD_TOPOLOGIES`) sits in a factory that 297 files name and a conftest imports. A change of vocabulary cannot be tried without first editing shared test support. This is coupling through setup, not through assertions.
2. **Most X1 failures say nothing about behaviour.** 31 of 49 are the name. The other 18 are an artefact of the mapping; they show that tests build Missions by a `topology=` parameter, so an unrelated rule is tested once per cell of the grid.
3. **X2 separates two kinds cleanly.** The 10 uncollectable files pin the second executor's internals and go with it under T5. The 26 collectable files call the verb; with a thin adapter in place of the second executor they stay, and become the door table T5 asks for.
4. **X3a is a true regression, and the suite sees it at the right level.** The boundary tests assert the outcome: exit code, no branch moved, the file absent from the target (`test_post_approval_commit_refused.py:80-85` [read]). They also assert the code literal, which a replacement would rename. The 41 unit failures assert the same guarantee again through the claim builder.
5. **A first X3a silenced only the wrapper `check_lane`:** 19 unit tests failed and none of 9 boundary tests. A second path holds the guarantee; unit tests can go red while the user-visible guarantee stands.
6. **X3b shows a guard with a real guarantee behind an obsolete mechanism.** The guard exists because the coordination worktree is a second copy (M1 §5.2). The two scenario tests state what must survive: no committed event is ever dropped.

## 4. Sample of affected tests

Frame: the 14,554 test functions of the 1,150 coupled test files, sorted. Draw: `random.Random(20261128).sample(frame, 56)`; the first 44 were drawn, then 12 more from the same stream so that at least 40 are affected. Each was read in full. Dispositions assume the roadmap defaults (T8 record on a ref; T9 work-package branches with integration on approval).

| Class | Count | Of 45 affected | Disposition |
|---|---|---|---|
| Genuine: the capability would be lost and a user would notice; the test survives | 8 | 18% | retain (two need the code literal or the arrange step changed) |
| Guarantee still needed, asserted through the old mechanism | 17 | 38% | rewrite against the command boundary |
| Obsolete: the behaviour exists only because of the mechanism | 20 | 44% | remove with the mechanism |
| Incidental: imports one of the packages, tests something else | 11 | not affected | not judged here (TC and TD scope, or stays) |

How the 45 reach the code: 7 through a command, 12 through an underscore function or a patched internal, 26 through an application-level function. Of the 17 rewrites, none can be kept by changing an import.

Examples (CSV row numbers):

- Genuine: #34, an explicit `--target` on resume, the work never lands on the stale branch (real CLI); #17, a dirty landed worktree is refused and the only copy of the file is kept; #7, a dependent of an operator-canceled work package can be claimed through the API.
- Rewrite: #27, a rejected commit leaves `status.events.jsonl` byte-identical, asserted at the coordination worktree's path; #15, the interrupted-run case of the approval bound, asserted on the claim builder and the code string; #2, resume recovery never discards a later edit, asserted on `_recover_behind_head_primary_on_resume` with a patched proof.
- Obsolete: #11 and #14, a PRIMARY kind against a COORD kind; #37, the planning-commit pin class; #6 and #19, call order of internal landing phases, written for coverage; #51, the `meta.json` merge driver; #40 and #45, tests of test fixtures.

Sensitivity. Four of the 20 obsolete tests (#9, #13, #33, #47) are obsolete only if work-package branches replace shared lanes (D3, P4). With thin lanes kept they move to "rewrite": 16, 21, 8. The other 16 are obsolete under alternative A of M1 as well.

## 5. Guarantees that must survive

Each is one sentence a new test can assert at the command boundary, with the tests that already assert it there. All of those arrange the Mission by hand-written layout or by a topology parameter; that part is rewritten in every case.

**Failure scenarios the replacement must still handle are marked F.**

| # | Guarantee | Existing test at the boundary |
|---|---|---|
| B1 | Two agents work on two work packages of one Mission at once; neither sees the other's files | `tests/e2e/test_worktree_owned_root_concurrency.py` for owned checkouts; **none found** for tool-made worktrees |
| B2 | Mission work stays off the target until landing; a protected target is refused before any write | `tests/terminus/test_protected_target_preflight.py`, `test_planning_claim_never_lands_code_on_target.py` |
| B3 | A dependent work package starts from a state that contains its dependency | function level only: `tests/lanes/test_issue_1684_cross_lane_base.py` |
| B4 | Approved work lands, from create to landing, by documented commands | `tests/integration/test_coord_single_home_workflow.py` (one work package) |
| B5 **F** | A commit made after approval does not land without a new approval, also on resume | `tests/terminus/test_post_approval_commit_refused.py`, `test_post_approval_resume.py` |
| B6 **F** | Canceled or rejected work does not land | `tests/terminus/test_canceled_dependency_content_refused.py`, `test_mixed_lane_canceled_content_verdicts.py` |
| B7 | The approver is not the author; an empty work package cannot be approved | `tests/integration/test_6715_lane_autowalk_guards.py` |
| B8 **F** | A refused or interrupted landing leaves every branch where it was; abort restores | `tests/terminus/test_abort_restores_snapshot.py`, `test_claim_refusal_before_mutation.py` |
| B9 **F** | A concurrent move of the target is never overwritten | `tests/terminus/test_repro_4996.py` |
| B10 **F** | Landing never loses a local file or an uncommitted edit, also on resume | `tests/terminus/test_consolidate_preserves_local_files.py`, `test_resume_refuses_committed_staged_deletions.py` |
| B11 | Local evidence behind the remote is not trusted | `tests/terminus/test_consolidate_sees_teammate_rejection.py` |
| B12 **F** | Work lands on the branch the operator named and no other | `tests/terminus/test_repro_4985.py` |
| B13 **F** | Cleanup never removes the only copy of a commit or a file | function level, real git: `tests/specify_cli/git/test_landed_removal_obligations.py`, `tests/lanes/test_issue_4889_destroyed_lane_guard.py` |
| B14 **F** | A failed status write leaves the record as it was; no committed event is dropped | `tests/terminus/test_status_reopen_keeps_coord_strand.py`, `tests/coordination/test_setup_plan_coord_lifecycle_3933.py` |
| B15 | A hook installed by the tool never fails the user's commit | `tests/policy/test_lane_tip_recorder.py` |
| B16 | One verdict through every door | one case: `test_default_mission_consolidate_lands_primary.py::test_primary_landing_through_orchestrator_api`; no door table found |
| B17 | A claim in a shared checkout refuses over the user's uncommitted change; a resume is allowed | `tests/integration/test_single_branch_write_checkout_e2e.py` |
| B18 **F** | A merge that adds content of its own on approved work does not land unreviewed | `tests/terminus/test_approved_lane_resolution_route.py` |

`tests/terminus` is the nearest thing to the target suite: 70 files, 240 test functions, the real CLI in a subprocess, real git (`tests/terminus/conftest.py:1514` [read]). 39 of its 70 files import none of the seven packages. Its weakness is the arrange step and the code literals.

Gaps [inferred from the searches named in the CSV]: B1 for two concurrent work packages in tool-made worktrees; B3 and B13 at the boundary; B16 as a table. The 18 strict `xfail` residuals of `tests/consolidation` (M7 §4) are a second list of failure scenarios; I count 21 strict markers in the four dedicated directories and did not read them one by one.

B5 and B18 change by decision, not by test: under T9 they become "`accept` lists every unreviewed commit and a human accepts the tip" (A/07 T9). Written now with today's verdict, the expected verdict changes later in one visible place.

## 6. Estimate for T5 to T11

Basis: the sample, stratified by whether a test sits in one of the ten dedicated directories (26 sampled: 2 genuine, 10 rewrite, 13 obsolete, 1 incidental) or elsewhere (30 sampled: 6, 7, 7, 10), applied to 5,953 and 8,601 test functions. With 56 draws each share carries roughly plus or minus 13 points. Counts are test functions, not files.

| Fate | Estimate | Range |
|---|---|---|
| Go with the mechanism | 5,000 | 3,100 to 6,900 |
| Guarantee kept, test replaced | 4,300 | 2,400 to 6,200 |
| Stay (genuine) | 2,200 | 300 to 4,100 |
| Stay (incidental; an import or a fixture changes) | 3,100 | 1,200 to 5,000 |

The 4,300 are not rewritten one for one. They assert 18 guarantees many times over (X3a: 41 unit failures and 8 boundary failures for one rule). I estimate 60 to 110 boundary tests replace them [inferred: 18 guarantees, three to six scenarios each].

| Step | Effect on tests of this part |
|---|---|
| T5 | About 76 test functions in 10 files go (X2). The 26 files that call the API verbs stay and become rows of the door table. Tests that expect an API transition to pass where the CLI refuses change their expected verdict; I did not count them. 27 files name `tasks_move_task_gates` or the API claim path and move with the guards. |
| T6, T7 | TC's scope. Tests that read `lane_head` or `wp_window` keep working until T11 (A/07 T6). |
| T8 | Nothing goes. B14 is added as an acceptance test for the record ref. The 464 coordination-coupled files keep running against old-shape Missions. |
| T9 | Nothing goes. The boundary suite must pass against both shapes; this is where it pays. |
| T11 | About 5,000 go and about 4,300 give way to the boundary suite: most of the 507 dedicated files, and edits in several hundred of the other 643. |

### Tests first: cost and yield

Order: before T8, write the boundary suite against **today's** implementation.

Cost:

- A driver with five or six verbs (`create`, `start`, `approve`, `reject`, `land`, `abort`) that arranges a Mission through documented commands and hides the vocabulary. `test_coord_single_home_workflow.py` already does this for one path (`:340` [read]). Estimate 300 to 600 lines.
- 60 to 110 tests. Run time is the real cost: the mixed run of X3a took 477 s for 148 tests, and one full-journey file did not finish inside a 25-minute cap with 25 other files. A serial run of the suite is likely 20 to 60 minutes; it parallelises by file.
- Three decisions (D3, D11 to D13) set the expected verdict of B5, B6 and B18 in the new shape.

Yield:

- **An oracle that does not move.** T9 runs both shapes side by side; the same tests judge both. Without it the oracle is 9,000 tests that fail for a rename as for a regression.
- **Deletion without reading.** With B1 to B18 green, the dedicated directories can be deleted at T11 as a set, against a stated list, instead of being triaged test by test.
- **It exposes the gaps now.** B1, B3, B13 and B16 have no boundary test today.
- **It weakens the incentive to preserve.** "Keep the tests green" keeps topology names alive (X1); "keep 18 guarantees green" does not.

What it does not buy: the unit tests of today's internals must pass until T11. Tests first makes the replacement safe; it does not make the old mechanism cheaper to touch.

## 7. Labels

The 18 guarantees: intended target. `tests/terminus` and the journey tests: current implementation of the right idea, with a transitional arrange step. The dedicated unit directories: current implementation, end T11. Topology-parametrised fixtures: legacy with the grid. Tests of the second executor's privates: legacy, end T5. A both-shapes parameter on the boundary driver: transitional, end T11.

## 8. Uncertainty

Would change a decision:

- If P4 fails and thin lanes stay, the driver keeps a lane notion (§4, sensitivity). The order of work does not change.
- If the architect keeps per-line proof instead of "a human accepts the tip", B5, B6 and B18 keep today's verdicts, and more of `tests/consolidation` is rewritten than removed.
- If command-arranged tests are too slow per change, the suite splits into a fast tier on the application-level operation of T5 and a nightly journey tier.

Settled by an implementation experiment: the true run time of the boundary suite; how many API tests change verdict under T5; the 21 strict `xfail` markers against B1 to B18.

Limits: one reader classified the sample; counts are per file; `mission_runtime` was counted whole; X1's mapping is crude; X2 ran 131 of 168 items; no whole directory was run.

What would change my mind on "tests first": evidence that the present commands cannot arrange the scenarios without hand-written files (the journey tests suggest they can, with recorded workarounds, `tests/integration/test_default_mission_consolidate_lands_primary.py:22` [read]).
