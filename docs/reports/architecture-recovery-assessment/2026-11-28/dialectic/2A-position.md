---
doc_status: draft
updated: '2026-11-29'
---

# Topic 2, side 2A: remove and rebuild the test surfaces first

Profile: `architect-alphonso`. I recommend; the architect and product owner decide. A = this assessment's folder. [executed] marks a read-only command I ran at head.

## Position

1. "The test surfaces" are two things: the doors through which tests reach the product, and the rules through which the suite reaches every contributor. Both are rebuilt; the second is rebuilt first.
2. What is rebuilt is small: the 41 guarantees as about 100 to 150 boundary tests behind one driver. What is removed is large, and it is removed by set, never by verdict per test.
3. First is right because test removal is the cheapest reversible act in the whole plan, and every later step pays the suite's tax until it is done.
4. Protection is kept by one rule: a set goes only when the guarantees it held are green at the boundary. The final 3.x tag keeps the whole old suite.
5. It is a short leg of its own that opens 4.x, with a fixed list and an end. Its first slice is the part the Charter leg needs.

## 1. What "the test surfaces" are

**The entry surface.** 27% of test functions reach a private name, 6% patch a name inside a source module, 5% enter through the command line alone, and 45% enter through a public name of an internal module (A/10 section 2 [relayed TA]). About 850 files write `meta.json` by hand (A/10 section 6). The suite's real surface is therefore the inside of the product.

**The contributor surface.** Ten rules in the agent guide, the directive and CI name tests and lines, never a guarantee (A/10 section 10). I checked three: `CLAUDE.md:396-397` ("Every new branch/helper needs tests in the same PR"; "Prefer testable extractions") and `packs/built-in/directives/041-tests-as-scaffold-not-friction.directive.yaml:21` (deletion only for "provably zero-coverage or superseded tests") [executed].

Size at head: 4,369 test files and 1,443,771 lines under `tests/` against 524,936 under `src/` [executed].

## 2. What is rebuilt, and what is not

The steer's three categories (section 8) map to the five tiers of A/11 section 3:

| Steer category | Rebuilt as | Size |
|---|---|---|
| Universal Product Promises and architectural guarantees | tier 1 boundary tests and tier 2 scenarios for the guarantees that name no provider or lifecycle (for example GP-21, GP-22, GP-27, GP-40) | part of the 100 to 150 |
| Reference-configuration guarantees | tier 1 tests labelled with their configuration: GP-05 to GP-16 belong to the Git provider; GP-17 to GP-19 and GP-24 to the nine-state lifecycle (A/17 section 9, "must not be stopped", item 2) | the larger part |
| Implementation-specific tests | not rebuilt in this leg. New ones follow the tier rules; old ones retire with their set | none |

One addition to A/11: **each guarantee carries its category as data.** That is the cheap way to honour steer section 7 ("do not automatically elevate them into universal engine semantics") and it costs one column.

The rebuild is: a register; new rules for agents (A/11 section 5); one driver of 300 to 600 lines whose verbs are the operation names (`create`, `start`, `submit`, `verdict`, `accept`, `land`, `abort`); then the tier 1 tests (A/11 section 4, phases A to C). None of it changes product code, and all of it is reversible at no cost (A/11 section 9).

## 3. What is removed

By set, each set listed with the GP ids it held:

| Set | Evidence | Condition |
|---|---|---|
| The rules of A/10 section 10, and the four ratchets that drain towards mechanisms marked for removal | A/10 sections 5 and 10 | none; records and data only |
| Gates that pin structure (15) and gates that fail without a violated invariant (17) | A/10 section 5 [relayed TD] | each named in the register with its class |
| Tests that pin the second executor's privates (10 files), the per-type table identity, the reverse-direction parity test | A/10 section 8, X2, E1a; `tests/dossier/test_manifest_guard_parity.py:29` | GP-20, GP-26 at tier 1 |
| Per-migration files (`test_m_*`, 26 files in E3) and fixtures of retired mechanisms | A/10 sections 6 and 8 | GP-35 to GP-37 at tier 1 |
| The module-tier restatements of rules that tier 1 already holds | X3a: 41 unit failures restated one rule that 8 boundary tests caught | the rule's GP green per pull request |
| Tests of the superseded activation model; three seam-shape gates | A/18 B.3 | with the first switched read, in the Charter leg |

**The bold part.** I recommend removing a set while its mechanism still exists, where the guarantees are held at tier 1. Under the freeze the objection that the mechanism is then untested below the boundary loses most of its force: A/18 A.4 forbids fixes, refactors and tidy-up in core. A module-level test is a change detector. Code that may not change has little use for one, while the test keeps its full cost: it fails on a rename (X1: 31 of 49 failures on the name alone), it blocks collection (0 of 1,150 files after one vocabulary change), and it holds the diff-coverage arithmetic against every removal.

## 4. Why first

1. **Reversibility.** "The irreversible act is the removal of a mechanism or a change of persistent data, not the removal of its tests" (A/11 section 9). Of everything proposed for 4.x, this is the step that can be undone by a revert.
2. **Every later step pays until it is done.** The measured precision of a red result is 0 of 49, 3 of 15 and 8 of 49 genuine regressions (A/11 section 7). An integration step run against that suite spends most of its effort classifying noise.
3. **Agents build what the rules reward.** The 27% is the product of an instruction (`CLAUDE.md:396`). If the Charter leg runs under the present rules, it adds to the surface that must later be removed. The rule change costs nothing and must precede any agent-written code.
4. **The steer needs it to be operative.** Section 8 says a replacement must not be rejected because it invalidates tests of the old structure. Today nothing lets a contributor or a CI job tell the two kinds of red apart. The catalogue at the boundary is that instrument.
5. **It is the yardstick for what follows.** A comparative implementation (steer section 11) is "assessed against common Product Promises and architectural guarantees". Only 22 of 41 exist at a boundary, six nightly only (A/11 section 1). Without the rebuild there is nothing common to assess against.

## 5. How protection is not lost

1. **The order inside the leg is fixed:** rules and register; driver; the failure scenarios held only at function level or nowhere (GP-02, GP-09, GP-13, GP-18, GP-28); the six nightly-only guarantees promoted; then removals. "Removing and rebuilding first" means first in the 4.x cycle. It does not mean a deletion before its replacement.
2. **The 19 guarantees below the boundary are the first work, not the casualty.** Their sentences exist (A/11 section 2). Each needs a test on unchanged code.
3. **Each guard behind a failure scenario is silenced once before its set goes** (the X3a and X3b method). A tier 1 test that stays green with the guard off is not yet a replacement.
4. **The sentence procedure for whatever is left** (A/11 section 6, step 4). The observed rate of hidden guarantees is 2 in 30 (A/10 section 3).
5. **Two moves per set, on existing machinery.** A set first leaves the per-pull-request matrix through the existing `out_of_matrix_test_dirs` list (`.github/ci-module-registry.yml:912` [executed]) and is deleted one cycle later.
6. **The final 3.x tag is the archive.** The cut precedes this leg, so the whole old suite stays runnable at that tag against the code it was written for.

## 6. Relation to the Charter integration

**Before it in core, beside it in the Charter repository.** The Charter leg's first deliverables are Charter-side: candidates, the lift of two holds, the incorporation plan (A/18 B.1, B.4). The test leg can run in core during that wait.

The charter tests themselves are **not** where the removal starts. 855 test files import `charter.*` and 589 test files sit under `tests/charter` and `tests/charter_offering` [executed]. They "do not fail an integration: they test Python code that stays" (A/direction/reset/CHA.md section 5). Unswitched reads stay in-process, so that Python serves users through the pre-release. Those files retire per switched read, with Charter's own scenarios and contract tests as the gate (Charter ADR-0059 D1 [relayed A/18 B.1]). What the leg prepares for Charter is narrower: the seam, packaging and pack-tree gates of A/18 B.3 entered in the register with class and owner, so that amending them is a listed act and not a red build.

**Freeze.** As written, A.4 puts "test restructuring" in the "may not" column. The response of 2026-11-29b changes that. It should be recorded as one named exception with the list of section 3 and the end of section 7, not read as a general thaw. It touches no product code, which is the thing the freeze protects.

## 7. Stopping condition

Done when every line is true:

1. Each of the 41 guarantees has a tier 1 statement that runs per pull request, or a recorded decision that it is not promised. GP-30 red is a finding, not a failure of the leg.
2. Each guarantee carries one of the steer's three categories.
3. The nine capabilities with no entry (A/11 section 2.3) each have a sentence or a recorded deferral.
4. The agent rules are replaced in the charter, the agent guide and `DIRECTIVE_041`; the register exists; four ratchets are frozen.
5. The sets of section 3, as listed on the day the leg opens, are gone or handed to the Charter leg by name.

Not in the leg: the 45% class; the module-tier rewrite; the corpus relocation; the parallel homes; any set added after opening.

Return to the product owner early if: today's commands cannot arrange a scenario without hand-written files; tier 1 exceeds an agreed per-pull-request budget (A/11 estimates 20 to 60 serial minutes); a set yields hidden guarantees well above 2 in 30.

## What I concede

- Read literally as "delete, then rebuild", the response would lose the 19 guarantees. I do not defend that reading.
- Module-level tests are not worthless: in E1a three of fifteen failures found a real defect (A/10 section 8).
- Only 5 of 15 "retain" tests survive unchanged; nothing above counts on one.
- The steer placed Charter integration before further recovery. This leg delays core-side integration by its own length unless the Charter-side wait absorbs it. That it does is conjecture.
- Tests written on today's code can pin today's verdicts. Three verdicts (GP-08, GP-10, GP-11) change by a decision not yet taken.

## What would change my mind

- A trial showing the driver cannot arrange the landing scenarios through documented commands.
- A larger sample in which hidden guarantees run at one in five or more: then per-test reading is needed and set removal is unsafe.
- Evidence that the Charter leg's first switched read lands cleanly under the present rules and gates, with the gate edits limited to A/18 B.3: then the tax is smaller than I claim and the leg can follow the pre-release.

## Questions for the product owner

1. Does "removing and rebuilding the test surfaces first" mean a leg that ends before core-side Charter work begins, or one that runs beside the Charter-side preparation?
2. Is the freeze exception this one leg with a list fixed on opening, yes or no?
3. May a set of tests be removed while its mechanism still exists, once its guarantees are green at the boundary?
4. Who ratifies the 41 sentences and their categories: the product owner, or the architect by delegation?
5. What per-pull-request time is acceptable for the boundary tier?
