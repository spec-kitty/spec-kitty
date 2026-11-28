---
doc_status: draft
updated: '2026-11-28'
---

# TC: impact of the proposed simplifications on the suite (lifecycle, mission types, charter, upgrade)

Assessor TC, profile `python-pedro`. Its "no architectural decisions" boundary yields to the envelope: this file assesses and recommends, and implements nothing outside a disposable clone. Table: `TC-tests.csv` (49 sampled tests, 10 experiment groups, 7 families). Tags: [read], [executed], [inferred], [relayed]. Paths are in core at head.

## Conclusion

1. **For this half of the roadmap the hypothesis of R21 holds in part.** The suite does not block the small steps by failing wrongly. Removing a per-type guard entry fails 7 to 8 per cent of the tests around it; switching the frontmatter mirror off fails 4 of 468 [executed].
2. **The obstruction has three other forms.** Guarantees sit below the boundary, so deleting a mechanism deletes the only test of a rule. Tests of a general rule are wired to the whole present set through setup, so a partial deletion stops them from starting. Two steps (T12, T14) remove families measured in thousands of tests whose guarantees have almost no portable statement.
3. **The architect's example was run.** With the `plan` entry removed from the Python guard table the pack manifest governed, and every test that drives a plan Mission through `next` passed. Fifteen tests failed: six pin the table, six call it with hand-built input, three found a real disagreement between the two paths.
4. **Of 42 sampled tests that a step touches: 4 protect a capability at a boundary, 19 protect a needed guarantee through the old mechanism, 19 exist only because of the mechanism.** Seven more name a package and are not touched.
5. **Recommendation: boundary tests first, for T4, T6 and T10.** A nucleus exists: 122 Gherkin scenarios and about a dozen pytest acceptance files. About 40 to 60 more statements are needed. For T12 the first step is a corpus in the charter system; for T14 it is scenario tests for the converter.

Confidence: high for the experiments; medium for the sample shares (n = 49); low for absolute counts per step.

## 1. Method

- **Static:** a pattern scan of every `.py` under `tests/` (4,369 test files, 51,661 test functions) for imports of, or names from, each mechanism [executed: `ar-TC/tools/static.py`]. A match means "names it", not "depends on it"; the counts are upper bounds.
- **Experiments:** a `git clone --shared` with the pack trees copied in; one mutation at a time; named files only; `-p no:xdist -p no:cacheprovider`; the clone's source on `PYTHONPATH`. Each mutation was reverted before the next.
- **Sample:** seed 20261128, seven test functions per mechanism drawn from files that name it, excluding the directories of part TB. Each was read.

## 2. Static footprint

| Mechanism (step) | Test files | Test functions | Files importing a private name | Patch calls |
|---|---|---|---|---|
| Status stores and state machine (T6, T7, T11) | 821 | 10,996 | 275 | 2,653 |
| Frontmatter mirror, loose pattern (T6) | 100 | 1,539 | 27 | 397 |
| Run cursor and `next` engine (T10) | 227 | 3,070 | 103 | 856 |
| Per-type Python tables (T4) | 36 | 725 | 15 | 239 |
| Definition generations (T1, T10) | 322 | 5,086 | 120 | 1,192 |
| Python charter (T3, T12) | 979 | 11,475 | 206 | 1,569 |
| Migration registry and legacy readers (T14) | 413 | 5,046 | 81 | 408 |
| **Union** | **2,352** | **28,596** | | |

The union is 54 per cent of the files and 55 per cent of the functions [executed].

Literals and internals named in tests [executed: `grep -rlE`, files]:

| Named | Files |
|---|---|
| the `claimed` state | 417 |
| the sentinel states `genesis`, `uninitialized` | 134 |
| `status.events.jsonl` by file name | 703 |
| the literal `software-dev` | 1,068 |
| the mirror function or predicate itself | 10 |
| `_internal_runtime` (the engine) | 92 |
| `next` through the command | 120 |
| a charter seam module (`charter.offering.api`, `charter.activation.api`) | 32 |
| `charter.*` without a seam module | 854 |

The status log is named by file name in one test file in six, so the file format is setup for the rest of the suite. The seam that T3 makes the only door carries under 4 per cent of the charter test files.

## 3. Experiments

| # | Mutation in the clone (step simulated) | Run | Result |
|---|---|---|---|
| E1a | `"plan"` removed from `_GUARD_TABLES` (`src/runtime/next/runtime_bridge_cores.py:859-864`), so the dispatch miss evaluates the pack's `expected-artifacts.yaml` (`:898-909`) (T4) | 11 files, baseline 206 passed | 15 failed, 191 passed |
| E1b | `"research"` and `"documentation"` removed (T4) | the same 11 plus 11 research and documentation files | 24 failed, 260 passed |
| E2 | `_legacy_lane_mirror_enabled` returns false (`src/specify_cli/status/emit.py:580-592`) (T6) | 11 status and `move-task` files | 4 failed, 464 passed |
| E3 | the 70 migration modules below 3.2 deleted, 10,811 of 24,442 lines (T14, in part) | collection of the five upgrade and migration directories, baseline 4,207 | 59 files do not collect; after restoring one module: 51 files, 945 tests (22 per cent) |
| E3r | the same clone | 10 named ledger, runner and ordering files | 4 failed, 11 passed, 101 errors in setup |

### E1: the architect's example

**The pack definition can govern a built-in type today.** `tests/next/test_plan_mission_runtime.py` (19 tests) and `tests/next/test_plan_composition_cli.py` passed with the Python entry gone [executed]. The 15 failures fall in three groups:

| Group | Tests | What it says |
|---|---|---|
| Table identity | 6, e.g. `tests/runtime/test_cli_guard_family.py:98` asserts `set(_GUARD_TABLES) == set(BUILT_IN_MISSION_TYPES)` | Pins the present structure. Obsolete with the table. |
| Direct calls | 6, e.g. `tests/research/test_research_plan_missions_integration.py:356` | A hand-built snapshot is passed to the guard. It carries no manifest facts, so the pack path returns nothing. The rule is needed; the test is below the boundary. |
| Acceptance | 3, `tests/acceptance/test_non_wp_runtime.py:77` | **A real finding.** The pack path returns bare names (`spec.md`); the table returns `Required artifact missing: spec.md`. Acceptance recognises a missing artefact by that message prefix (`src/specify_cli/acceptance/non_wp_runtime.py:86-96` [read]). Acceptance still refused, but filed the artefact under activity issues. |

The third group is a boundary test doing its work: it shows that the two paths are not interchangeable, and that a message string is a protocol between two modules.

**E1b adds two things.** The real-runtime walks of research and documentation pass without their entries, including the full six-action documentation walk (`tests/integration/test_documentation_runtime_walk.py:582`). And the two rules a manifest cannot state (three recorded sources for `gathering`, a publication approval for `output`) are asserted only by direct calls. Their fixtures write the `source_documented` rows by hand (`tests/integration/test_research_runtime_walk.py:436-438` [read]); no file under `src` or `packs/built-in` writes such a row [executed: grep]. The tests are green on a state no user can reach; this matches the research stall of W F-E1-028 to 030 [relayed].

One test makes the Python table the reference for the pack: `tests/dossier/test_manifest_guard_parity.py:29, 88` holds the manifests to the guard branches under the words "reconcile-to-guard, never the reverse" [read]. An agent told to keep it green keeps the direction T4 reverses.

### E2: the frontmatter mirror (legacy)

All four failures assert the mirror or its predicate (`tests/status/test_emit.py::TestPhase1CompatibilityBridge`, three tests; `tests/specify_cli/status/test_cutover_byte_stability.py`, one). No `move-task`, transition or status-output test noticed. No test in the run reads the mirrored field as a consumer. The suite does not obstruct this deletion.

### E3: migrations below 3.2 (legacy)

- **Live code imports a migration module.** `src/specify_cli/cli/commands/agent/config.py:28` imports `m_0_9_1_complete_lane_migration`; 23 migration modules import it too, and 28 import some other migration [executed]. Restoring that one module lowered the uncollectable files from 59 to 51.
- **26 of the 51 are `test_m_*` files of the deleted migrations.** The other 25 test runner rules (selection, retry, supersession, clone-local idempotence) and use an old migration as their specimen.
- **The ledger tests cannot start.** `tests/upgrade/conftest.py:12` is an autouse fixture that restores "the process-global migration registry"; discovery raises `MigrationDiscoveryError` because later migrations import earlier ones, and 101 tests of ledger round-trip, drift and ordering error in setup. A general rule is tested only against the full present set.

## 4. The sample

49 tests read; classification in `TC-tests.csv` rows S01 to S49.

| Class | Count | Of the 42 touched |
|---|---|---|
| Genuine regression if the test failed: protects a capability at a boundary (retain) | 4 | 10% |
| Guarantee needed, asserted through the old mechanism (rewrite, relocate or consolidate) | 19 | 45% |
| Obsolete with the mechanism (remove) | 19 | 45% |
| Not touched by any step | 7 | |

With n = 42 each share carries about 15 points either way.

By mechanism: migrations 6 obsolete of 7; per-type tables 5 rewrite and 2 retain of 7. How the 49 reach the code: 11 through a private name, a patched private flag or source inspection; 14 through a command; the rest through a public function or class.

Inside the rewrite class: 8 restated at a command or payload boundary; 5 relocated to the owning component (events package, open-packs, charter system); 3 against the converter or reconciler; 2 against the one resolver of T2; 1 consolidated (a parity test between two implementations of one rule, S22).

Examples:

- **Retain:** S06 drives `move-task` and asserts the actor on every hop; S23 (`test_pertype_presence_gate.py:151`) exercises the declared path for a custom type, which is the target.
- **Rewrite:** S16 proves that one of two concurrent answers is recorded, by reading the run cursor; S26 asserts "review blocks on unapproved work packages" on the private `_check_cli_guards`.
- **Obsolete:** S32 (`test_manifest_guard_parity.py:222`) keeps `manifest_version == "1"` for a namespace that is retired; S49 pins the warning text of a 0.13.5 migration.
- **Structure as a test:** S28 parses a private function and asserts what an `except` clause does not name; S42 asserts that two functions return the same path.

## 5. Guarantees that must survive

### Failure scenarios a replacement must still handle

These are the tests to carry over first. Each is asserted today through a mechanism a step removes.

| # | Guarantee, as one sentence | Asserted today | Step |
|---|---|---|---|
| G1 | Two concurrent answers to one decision: exactly one is recorded, the other is told | `tests/next/test_next_concurrency.py:162`, on the run cursor | T10, T8 |
| G2 | An upgrade never gives a new identity to a Mission that git already holds | `tests/integration/migration/test_upgrade_tracked_meta_identity_6673.py:229`, on a 3.1.0 project | T14 |
| G3 | A deactivation survives every later promotion and a full upgrade | `tests/acceptance/test_persistent_deactivation.py` (boundary) | T12, T14 |
| G4 | Hook set-up writes to the real hooks directory from a subdirectory, a symlinked path and a linked worktree | `tests/migration/test_repin_hooks_cli.py:74` | T13, T14 |
| G5 | A terminal approval with malformed review evidence is refused and nothing is appended | `tests/status/test_emit.py:916` | T6, T7 |
| G6 | A rejection recorded after an approval sends the work package back | Gherkin, `tests/scenarios/mission/` (boundary) | T6, T7 |
| G7 | A malformed manifest never reads as a passed guard | `tests/runtime/next/test_composed_guard_launder.py:202`, by source inspection | T4 |
| G8 | An action the type does not declare is refused | private `_check_composed_action_guard` (E1b) | T4 |
| G9 | A research Mission needs three recorded sources before synthesis, and a user can record them | direct calls with fabricated rows; **no boundary test, and no writer** | T4 |

### The standing guarantees

| # | Guarantee | Already at a boundary |
|---|---|---|
| G10 | A Mission of each built-in type runs from create to its last step with documented commands only | `plan` and documentation: yes (`test_plan_mission_runtime.py`, the documentation walk). Research: first step only. |
| G11 | A step does not complete without the artefacts its type declares, and the refusal names each | `tests/acceptance/test_non_wp_runtime.py:71-77` |
| G12 | A bare `next` is a query and never advances | `tests/contract/test_next_no_implicit_success.py` |
| G13 | A read-only `next` names the command that advances | `tests/next/test_query_next_command_7553.py:226` |
| G14 | Every transition carries the structured actor of its hop | `test_move_task_structured_actor_6400.py` |
| G15 | With zero or several candidate Missions the tool asks; it never guesses | private only (S18, S29); the Gherkin `mission` folder has the "does not exist" case |
| G16 | An undeclared requirement reference is refused with one reason at every door | a parity test over two implementations (S22) |
| G17 | A custom type and a built-in type load and are guarded through one path | `test_pertype_presence_gate.py` for custom; none for "the same path" |
| G18 | Activation answers are the same for a fixed input | `tests/charter/conformance/activation_ledger_cases.yaml`: the one portable corpus, about 50 cases |
| G19 | A project at the supported floor converts, and a current project is left unchanged | Gherkin `upgrade` (15 scenarios); `tests/e2e/test_upgrade_post_state.py` |
| G20 | A project with no activation keys gets the default types and no invented allow list | `test_upgrade_keyless_project_gets_ledger.py:78`, mixed with ledger records |

G9, G15, G16 and G17 have no boundary statement. G1, G2, G4, G5, G7 and G8 have one only through the mechanism that goes.

## 6. Estimate per step, and a "tests first" order

Basis: the static counts of §2, the experiment failure rates of §3, the sample shares of §4. These are orders of magnitude.

| Step | Tests that name it | Go | Rewritten or relocated | Stay | Basis |
|---|---|---|---|---|---|
| T4 per-type tables | 725 functions | 15 to 25 | 40 to 70 | about 640 | E1: 39 failures of 490 runs; 14 identity pins, 22 direct calls, 3 real; the `software-dev` entry was not removed |
| T6 states, mirror, one log | 417 files name `claimed` | mirror: 4; the separate decision log's tests (S19) | state names: mechanical edits in about 450 files; few semantic | most | E2; counts of §2 |
| T7 guards and fold behind `append` | 16 files import the state machine, 23 the edge table, 176 the reducer | few | 40 to 60 files relocated to the events package | callers through commands | names only |
| T10 stateless `decide`, one format | 227 files, 3,070 functions | most of the 92 files on the engine internals | payload tests through `next` (120 files) change fields | about half | sample: 4 of 5 touched were rewrites |
| T12 charter switch | 589 files, 6,619 functions in the two charter trees | most that reach context state, the template chain, superseded selections | about 490 files reach Python objects and cannot run against a service; their rules need corpus rows | about 100 files drive a command or subprocess | 76 + 24 files use a runner or subprocess [executed] |
| T14 baseline cut | 4,207 functions in five directories | 3,000 or more: 66 `test_m_*` files (749 functions), ledger, ordering, backfill commands | 30 to 60 scenario tests against the converter and reconcilers | the 15 Gherkin scenarios | E3 removed half the migration lines and lost 22 per cent at collection alone |

Applied to the union of §2 the sample shares give, very roughly: 14 per cent untouched, 8 per cent retained, 39 per cent rewritten or relocated, 39 per cent removed. Part TB's mechanisms overlap this union through the status file.

On the charter (R22: the service is the target): what the suite pins is the Python duplicate, 152,065 lines of tests over 77,725 lines of source [executed: `wc -l`], with one data table that another implementation can replay. T12 as written proves equivalence "on the conformance corpus"; today that corpus states about 50 cases of activation and nothing of graph validation, context assembly or pack loading.

### What "tests first" would cost and buy

**Cost.** About 40 to 60 new boundary statements for this half, written against today's implementation:

- one scenario per built-in type from create to the last step (4; research is expected red);
- G1, G2, G4, G5, G7, G8 restated at a command (6 to 10);
- one table that runs each guard of T5 through each door (already in the roadmap);
- the declared-check vocabulary of P7 as cases per type (10 to 20);
- converter scenarios per supported starting shape (10 to 15).

For T12 the cost is larger and lies in the charter system: corpus rows for the rules that today exist only as Python-object tests. Sizing it needs a reading pass I did not make.

**Buys.**

1. The rewrite class becomes a delete class: once G-level tests exist, the 39 per cent that restate a rule below the boundary can go with their mechanism.
2. Real defects surface before the change. E1 shows two: the message-prefix protocol, and a research rule with no writer.
3. A red result gains meaning; in E1 each of 39 failures had to be read to tell a pin from a loss.
4. Ledger tests that build their own registry remove the 101 setup errors of E3r; any partial migration deletion needs that.

**Order.** For T4, T6 and T10: boundary tests before the structural change, in the same step. For T2: the roadmap's "tests that patch private names are restated first" is confirmed by S18, S20, S26. For T14: converter scenarios first; the registry's own tests are deleted with it and need no rewrite. For T12: corpus first, in the charter system.

## 7. Uncertainty

**Would change a decision.**

- The sample is 49 of about 28,600. If a larger sample put the retain share near 30 per cent, "tests first" would be cheaper than stated and T10 less risky.
- I did not open `spec-kitty-charter`. If it already holds a corpus for graph, context and pack rules, the T12 figure overstates the gap.
- E1 did not remove the `software-dev` entry. Its guards (work-package iteration, analysis currency, task files) are the hard part of P7.

**An experiment settles it safely.** Whether the remaining 3,262 upgrade tests pass once discovery is repaired; whether six states break more than names (map `claimed` to `in_progress` at the input boundary and run `tests/status`); whether any consumer reads the mirrored field (E2 over all of the `agent` command tests).

## Limits

No whole directory was run except by collection. The patterns are loose for the frontmatter mirror and the definition generations. Function counts are `def test_` matches and do not expand parameters. Three sampled tests (S08, S17, S33) fall on part TB's ground and are marked. Experiment outputs: `ar-TC/out-*.txt` and `col-*.txt` in the scratchpad.
