---
doc_status: draft
updated: '2026-11-28'
---

# TA: anatomy and coupling of the test suite

Part TA of the extension (ruling R21). Profile: reviewer-renata. The profile approves or rejects; the envelope only lets me assess, so the envelope wins. Family table: `TA-families.csv`.

## 1. Conclusion

The hypothesis of R21 holds in part. The suite is three different things.

1. **About a third of the test functions are bound to the present internal structure.** 27% reference a private symbol of the source; another 6% patch a name inside a source module. A seeded sample confirms that almost all of these break under a rename or merge of private helpers that changes no behaviour.
2. **Nearly all the rest enter below the command boundary.** 83% of the import statements that reach the source name a module at least two levels deep. Only 5% of test functions go through the CLI alone. A rewrite of a package behind its command or API boundary, which is what the roadmap proposes, leaves few tests standing even where behaviour is unchanged.
3. **Knowledge of the present on-disk design is copied, not shared.** No fixture has a large fan-in. About 1,100 test files name `meta.json`, 670 the status log, 500 the `.worktrees` layout, 260 `lanes.json`. A change of layout has no single place to be made.

Against this stands a thin layer that would survive: 112 Gherkin scenarios that run the built CLI, 9 engineering end-to-end tests, and 70 files of real-git landing tests (`tests/terminus`). The repository already has a ruling and a procedure for moving promises into that layer (ADR 2026-10-15-1); 75 tests have moved.

The rules given to agents explain the shape. The Sonar section of `CLAUDE.md` tells an agent to extract helpers and test each one directly. The diff-coverage gate, the red-first rule and the "never delete coverage" rule make adding a test cheap and removing one a per-test argument. The doctrine (`DIRECTIVE_041`) says the opposite of what a third of the suite does, and no gate enforces it.

The suite also holds guarantees that must not be lost; section 9 lists them. `tests/terminus` is expensive to keep through a redesign and is the best statement of what a new landing must still refuse.

Confidence: high on counts, medium on classifier shares, medium-low on family dispositions.

## 2. Method and limits

Static analysis; no test was run. Scripts in `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-TA/`: `scan.py` (one AST pass per file), `scan2.py` (per test function, with a three-hop closure over helpers and fixtures of the same file), `agg1.py` to `agg6.py`, `mkcsv.py`. `__pycache__` excluded. Counts are [executed] with these unless tagged otherwise.

A "test" is a `def test_*` function; parametrised cases are not expanded. Coupling through a fixture or helper in another file is not followed, so the private share is a lower bound. A family is a directory; a file is attributed to the source package it imports most. Family dispositions are tendencies; where parts TB and TC disagree, they are better evidence.

## 3. Shape of the suite

4,835 Python files and 1,448,606 lines, of which 4,369 test files with 51,368 test functions; 41 `conftest.py`; 387 helper modules under `tests/`, imported by 1,618 files. Source: 524,936 lines. Ratio: 2.76 test lines per source line.

140 families by directory. The six largest:

| Family | Test files | Functions | Lines | Private | CLI only |
|---|---|---|---|---|---|
| `tests/specify_cli/cli` | 539 | 5,605 | 181,972 | 57% | 16% |
| `tests/architectural` (part TD) | 310 | 2,985 | 137,247 | 2% | 1% |
| `tests/charter` | 335 | 3,609 | 94,491 | 25% | 3% |
| `tests/consolidation` | 218 | 2,953 | 81,604 | 43% | 3% |
| `tests/integration` | 188 | 1,136 | 68,515 | 34% | 22% |
| `tests/charter_offering` | 254 | 2,946 | 60,057 | 12% | 1% |

"Private": share of functions that reference an underscore name of the source. "CLI only": drive a command, use no private name and no patch.

Markers, by function: `fast` 29,794; `unit` 18,211; `git_repo` 13,677; `integration` 9,072; `architectural` 3,167; `e2e` 9. They describe speed and isolation, not what is protected. `tests/integration` runs nightly only (core:docs/development/testing/test-pyramid-rebalance.md:30 [read]), so the tier an agent sees on a pull request is the module tier.

**Parallel homes.** 34 package names have two or more test directories: `status` in three (115, 30 and 6 files), `next` in three, `migration` in five, `cli` in four, `git` in five. Several generations of the test tree run at once.

**Test lines per source line, by mechanism group of A/06.**

| Group (A/06 rows) | Source lines | Test files | Functions | Test lines | Ratio | Private |
|---|---|---|---|---|---|---|
| M1 topology, coordination, placement, lanes, worktrees | 44,743 | 454 | 4,535 | 148,787 | 3.3 | 32% |
| M2 mission types and the `next` engine | 32,062 | 203 | 2,546 | 72,492 | 2.3 | 61% |
| M3, M4 lifecycle, status stores, event log | 30,894 | 315 | 4,401 | 130,808 | 4.2 | 34% |
| M5 charter in core, glossary | 93,453 | 718 | 8,608 | 211,846 | 2.3 | 19% |
| M6 command surfaces, orchestrator API, tool surface | 139,352 | 804 | 9,087 | 264,356 | 1.9 | 39% |
| M7 consolidation, acceptance, review | 62,117 | 358 | 4,850 | 131,439 | 2.1 | 39% |
| M8 upgrade, migration, compat, doctor | 51,106 | 285 | 3,489 | 81,454 | 1.6 | 27% |
| Other packages | 71,209 | 591 | 7,896 | 178,176 | 2.5 | 15% |
| No source import (gates, docs, CI) | n/a | 641 | 5,956 | 165,208 | n/a | 0% |

The two highest ratios, M1 and M3/M4, belong to the groups the first edition proposes to change most deeply. Per package the extremes are `specify_cli.status` (5.5), `mission_runtime` (4.5), `specify_cli.lanes` (3.9). These are pointers (R15): they show where the cost of change sits, not that the tests are wrong.

## 4. How tests reach the code

The 51,315 functions in `test_*.py` files, first match wins:

| Reach | Functions | Share |
|---|---|---|
| References a private symbol (import, attribute, or patch of an underscore name) | 13,656 | 27% |
| Patches a public name inside a source module | 3,318 | 6% |
| Reads source text (`inspect.getsource`) | 65 | 0.1% |
| Through the CLI only | 2,712 | 5% |
| Calls a public name of an internal module | 22,919 | 45% |
| No source import | 8,645 | 17% |

4,452 private imports in 1,420 files; 5,056 string patch targets into the source in 777 files. 21,395 functions (42%) sit in a file with a private import at module level, so one rename fails the whole file at collection.

The private names most imported are where the work is: `specify_cli.missions._read_path_resolver` (205 imports), `runtime.next._internal_runtime` and submodules (251), `cli.commands.agent.tasks` (109), `cli.commands.consolidate` (99). The most patched targets are root resolvers of command modules: `agent.mission.locate_project_root` (112), `charter.find_repo_root` (85), `orchestrator_api._common._get_main_repo_root` (83). The suite's own helper names the cost: when a resolver was added, "every test file that forgot to update its patch list silently regressed" (core:tests/mocked_env.py:17-21 [read]).

**Calibration.** Seeded sample (20261128) of 30 functions, read in full.

- 13 of 14 "private" ones break under a behaviour-preserving rename or merge. Four of the 13 assert a real behaviour through a private door (for example `tests/consolidation/test_mission_number_truthful_4900.py`). The others assert structure: three patched private functions and a return value (`tests/consolidation/test_ordering_bake_seam.py::test_bake_keeps_number_when_write_skipped`); a re-export identity (`tests/specify_cli/cli/commands/agent/test_tasks_compat_surface.py`); a private message constant (`tests/upgrade/migrations/test_m_4_0_0rc8_promote_interview_selections.py`).
- 4 of 6 "patch public" ones break when the call structure changes.
- 10 of 10 "public name of an internal module" survive a rewrite that keeps each module's functions and signatures; none survives one that redraws the modules. Two pin text or a file name (`tests/consolidation/test_write_branch_bound.py` asserts seven fragments of one refusal message).

**Answer.** About 29% of test functions (range 25 to 33%) would not survive a behaviour-preserving internal rewrite of the module they test; 42% counted by file. Behind the package boundary the sure survivors are the CLI-only 5% and the scenarios; how much of the 45% survives cannot be measured statically.

## 5. Coupling through fixtures and setup

**Conftest fan-in.** `tests/conftest.py` (2,365 lines, 30 fixtures, 8 autouse) applies to all 4,369 files; `tests/specify_cli/conftest.py` to 1,390; `tests/charter/conftest.py` to 335. The other 38 are local.

**Named fixtures have low fan-in.** The most used conftest fixture, `repo`, serves 282 functions in 16 files; `owned_checkouts` 150 in 15; `coord_topology_mission` 70 in 19. `tmp_path` is requested by 25,849 functions and `monkeypatch` by 7,573. Setup is hand-made per file.

**Helper modules carry more.** By importing files: `tests._support.status_seed` 212; `tests.terminus.conftest` 161 (1,655 lines); `tests.lane_test_utils` 86; `tests._factories.activation_ledger` 80; `tests._factories.coord_mission` 43; `tests.mocked_env` 37. 340 files import from another `test_*.py` module.

**The present design is written into test files.**

| Literal in the file | Test files | Share | Functions in those files |
|---|---|---|---|
| `meta.json` | 1,121 | 26% | 14,793 |
| "coord" | 1,118 | 26% | 14,121 |
| "topology" | 851 | 19% | 10,608 |
| `status.events.jsonl` | 673 | 15% | 9,904 |
| `.worktrees` | 505 | 12% | 7,126 |
| `lanes.json` | 259 | 6% | 3,925 |

About 850 test files write a `meta.json` themselves, 531 run `git init`, 335 run `git worktree add` (grep [executed]). `DIRECTIVE_041` asks for fixtures that delegate "to the production seam (a single schema authority), not a parallel hand-rolled copy" (core:packs/built-in/directives/041-tests-as-scaffold-not-friction.directive.yaml:19 [read]). Two helpers do (`status_seed`, `coord_mission`); most files do not. This is the main coupling for R25: operational state is to leave these files, and the suite holds several hundred private copies of where it lives now.

**Shared global state.** Two of the eight autouse fixtures of the root conftest serve mechanisms that are gone: `_enable_saas_sync_feature_flag` sets a variable no source file reads (core:tests/conftest.py:519-522 [read]; grep of `src` [executed]); `_drain_posture_enabled` is a documented no-op kept so that a fixture name "still resolves" (core:tests/conftest.py:2344-2353 [read]). A third, `_neutralize_worktree_detection`, stubs the execution-context detector for every test that does not opt out (core:tests/conftest.py:789-826 [read]). Retiring a mechanism has not retired its scaffolding.

## 6. Duplication across tiers

Five behaviours, counted by a literal that names each (functions that name it directly; an undercount where a module constant is used):

| Behaviour | Files | Functions | Module tier | Command, API | Integration | Terminus | Acceptance | Gates, contract, docs |
|---|---|---|---|---|---|---|---|---|
| Illegal lane transition refused | 26 | 97 | 17 | 4 | 2 | 0 | 0 | 3 |
| Commit after approval refused | 32 | 50 | 17 | 4 | 2 | 8 | 1 | 0 |
| Protected target refused | 28 | 31 | 17 | 7 | 0 | 3 | 0 | 1 |
| Review independence | 19 | 40 | 8 | 4 | 6 | 1 | 0 | 0 |
| Ambiguous Mission handle refused | 50 | 84 | 21 | 21 | 2 | 0 | 0 | 6 |

The duplication is mostly inside the module tier, across homes, not up the pyramid. The transition rule is asserted in `tests/status` (9 files), `tests/unit/status`, `tests/specify_cli/status`, `tests/specify_cli/lanes`, `tests/specify_cli/coordination` and `tests/consolidation`; that mirrors the three implementations of the state machine in A/06 M3.2. The user boundary is nearly empty: one scenario title of 112 comes near any of the five. The same rule is verified many times where a test is cheapest to write and seldom where a user would notice.

## 7. Incentives

| Rule (source) | Effect on an agent asked to remove a mechanism |
|---|---|
| "Every new branch/helper needs tests in the same PR"; "extract deterministic subroutines … then test those paths instead of only relying on a broad integration test"; complexity ceiling 15 (core:CLAUDE.md:396-397 [read]) | Produces tests of private helpers by instruction. The origin of the 27%. |
| Diff-coverage gate, 90% of changed lines (core:.github/workflows/ci-aggregate.yml:336 [read]) | A pure deletion scores nothing. A removal edits callers; if their coupled tests are deleted, the edited lines lose coverage. Keeping old tests is the cheap way to pass. |
| "Deleting a test deletes its coverage"; deletion only for "provably zero-coverage or superseded tests" (DIRECTIVE_041:21,28 [read]) | Right for one test. For a removed mechanism it means a verdict per test on thousands of failures. |
| Red-first and ATDD (charter:786-797; DIRECTIVE_034 [read]) | A removal has no natural failing test; the pattern in use adds an absence gate, so deletion also adds tests. |
| "Only failures that are red on your branch and green on the base are yours" (core:CLAUDE.md:373 [read]) | Every failure caused by a removal is the agent's to fix. |
| No whole-suite run in a Mission (core:CLAUDE.md:108 [read]) | The blast radius of a cross-cutting removal is not visible locally; it appears in CI, after the work. |
| Absorption ledger (pyramid document:56-58 [read]) | A deleted integration or e2e test needs a row naming its replacement. Sound; it prices deletion above addition. |
| Stale-assertion analyser (core:src/specify_cli/post_merge/stale_assertions.py:1-17 [read]) | Measures the coupling after the merge; does not prevent it. |
| Issue-named census, shrink-only at 83 (core:tests/architectural/test_issue_named_test_census.py:37 [read]) | Pushes the right way: fold an incident test into the suite that owns the contract. |
| "Assert the observable contract … not the internal call graph" (DIRECTIVE_041:16 [read]) | The right rule. No gate enforces it. |

**Rules that make deleting a mechanism dearer than adding to it:** the helper-test rule, the diff-coverage gate, the never-delete rule applied per test, the own-failures rule and the ban on whole-suite runs, in combination. Together they give a cheap path (add a branch, a helper, a test of the helper) and an expensive one (remove, then argue for each red test). None names a guarantee; they name tests and lines.

## 8. Tests that cite an issue, an ADR or a requirement

| Measure | Functions | Share |
|---|---|---|
| Cites an issue number in its name or docstring | 3,489 | 6.8% |
| Cites any record (issue, ADR, FR, NFR, work package, constraint) there | 7,823 | 15% |
| Sits in a file that cites an issue in its module docstring or in the test | 23,522 | 46% |
| Sits in a file with any citation | 42,418 | 83% |

2,265 of 4,369 test files cite an issue in the module docstring. Between 7% (strict) and 46% (by file) of the tests are pins for one past incident. The census gate calls this recording "the slice that produced it, not the contract" (census file:3-4 [read]).

Seeded sample of 30 issue-citing functions, by name and docstring. In 14 the incident is a property of the **capability**: a landing onto a target with no commit is refused; an untracked user file blocks a worktree removal; an operator's removal survives a concurrent regeneration. In 16 it is a property of the **mechanism**: plan outputs sent to the primary or the coordination surface; the unsettled-branch rule of the rollback record; the lane tie-break; a legacy topology fallback; a wrapper passing `OptionInfo` to the command it duplicates. About half of the incident pins have no incident left once the mechanism is gone. The other half state a guarantee in the vocabulary of the mechanism and must be restated.

## 9. Failure scenarios a replacement must still handle

| Guarantee | Asserted now in |
|---|---|
| An interrupted, aborted or raced landing never silently loses a commit and never silently lands one | `tests/terminus` (70 files, real git and the real CLI; core:tests/terminus/conftest.py:1-14 [read]) |
| Canceled work does not reach the target; a commit after approval is not landed unreviewed | `tests/terminus`, `tests/consolidation` |
| The tool never deletes uncommitted, untracked or unabsorbed user work | `tests/specify_cli/git/test_destructive_guard.py`; five `*_preservation` files in `tests/regressions` |
| A moved branch is refused, not overwritten | `tests/specify_cli/git`, `tests/terminus/test_coord_teardown_cas_branch_delete.py` |
| No status event is lost or reordered under concurrent writers; a corrupt line is detected | `tests/status`, `tests/stress/test_concurrent_emits.py`, `tests/coordination` |
| A user's edit to a generated file, hook or config survives upgrade and repair | `tests/specify_cli/tool_surface`, `tests/specify_cli/skills`, `tests/regressions` |
| A reviewer is not the author | `tests/review`, `tests/integration` |
| An ambiguous Mission handle refuses and never falls back | 50 files |
| An operator's deactivation survives repeated and concurrent runs; the organisation floor holds | `tests/charter`, `tests/acceptance/test_persistent_deactivation.py` |
| Hostile paths and inputs are refused | `tests/adversarial` |
| The wheel ships built-in packs and never internal ones | `tests/cross_cutting/packaging` |

The first five are arranged on coordination branches, lanes and the run record. Their arrange must be rewritten; their assertions are the specification of the replacement.

## 10. Dispositions

By dominant disposition of each family, weighted by test functions (`TA-families.csv`: 66 family rows, one row for 74 small families, one for the scenarios):

| Disposition | Functions | Share | Main families |
|---|---|---|---|
| Rewrite against a behavioural or contractual boundary | 15,114 | 29% | `specify_cli/cli`, `consolidation`, `status`, `runtime`, `next`, `integration`, `terminus` |
| Investigate further | 10,252 | 20% | `architectural` (part TD), small families, packages no assessor read |
| Remove because the behaviour is no longer required | 6,716 | 13% | `upgrade`, `lanes`, `coordination`, `mission_runtime`, `compat`, `migration` |
| Relocate to the owning component | 6,555 | 13% | `charter`, `charter_offering` (R22: the charter service's conformance corpus) |
| Retain | 5,965 | 12% | `ci`, `docs`, `kernel`, `contract`, `e2e`, `git`, packaging |
| Consolidate | 4,493 | 9% | second and third homes |
| Simplify | 2,273 | 4% | `tool_surface`, `skills`, `invocation` |

"Remove" is conditional on the architect's decision on each mechanism; the tests follow the mechanism.

In the labels of Addendum 1: the scenario layer and `DIRECTIVE_041` are **intended target**; the module tier with private reach is **current implementation**; `tests/characterization`, the no-op autouse fixtures and the parallel homes are **transitional arrangements that became permanent**; the migration test files are **legacy** that goes with its subject.

## 11. Uncertainty

Would change a decision:

- Whether the 45% class asserts behaviour or structure. My sample of 10 says behaviour through an internal door. If it is mostly structure, the suite is a larger obstruction than stated.
- Whether the scenario layer can carry concurrency and interruption. The pyramid document keeps such tests in pytest (its line 44). If so, the `terminus` style, not Gherkin, is the boundary for landing.

Settled by a safe experiment: rename ten private helpers in a disposable clone and collect.

What would change my mind on the main conclusion: evidence that the private-reach tests are the only place a guarantee of section 9 is asserted. Four of 14 sampled private tests assert a real behaviour, so some of that is true. It argues for writing the boundary tests before removing anything, not for keeping the private ones.
