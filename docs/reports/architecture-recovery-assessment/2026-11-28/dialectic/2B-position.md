---
doc_status: draft
updated: '2026-11-29'
---

# 2B. Tests first by removal is the dangerous order

Profile `reviewer-renata`: I assess and recommend; I approve or reject nothing, and the product owner decides. Topic 2, side B. `A` is `docs/reports/architecture-recovery-assessment/2026-11-28/`. Tags: [read] I opened it now; [ran] a read-only command I ran now; [relayed X] a statement of a named paper I did not re-check; [conjecture].

## Position in five lines

1. The intent stands: the suite must stop dictating the architecture. Removing tests before their guarantees are stated at a boundary does not serve that intent; it trades visible friction for invisible loss.
2. The first act of 4.x should be to change the rules that produce coupled tests, and to register the suite in the steer's three categories. Both are text, cheap and reversible.
3. Then write boundary tests only for the guarantees that have none, against today's code, starting with the failure scenarios and with what the Charter leg touches.
4. Implementation-coupled tests retire in the same change as their mechanism, as a set, never as a separate clean-up.
5. "Rebuild the test surfaces" must not become a leg. It is a fixed list attached to the Charter leg, with a stopping condition that counts guarantees, not tests.

## 1. What "removing first" would remove

I accept the numbers: 4,369 test files; 27% of test functions reach a private name, 6% patch a source name; about 1,100 files name `meta.json` (A/10 §1, §2 [read]). The question is what is lost if the suite is cut before its guarantees are restated.

**F1. Guarantees held only below the boundary vanish with the tests that hold them.** Of the 41 guarantees, 22 are asserted at a behavioural boundary, 8 in part, 9 only at function or gate level, 2 nowhere (A/11 §1.2 [read]). The function-level group includes five failure scenarios: a branch starts from a base without its dependencies (GP-02), an approval that names no commit authorises a landing (GP-09), a resumed landing records a transition twice (GP-13), malformed review evidence is accepted (GP-18), two concurrent answers to one decision are both recorded (GP-28). Their only assertions are `tests/lanes/test_issue_1684_cross_lane_base.py`, `tests/consolidation/test_write_branch_bound.py`, gate TD-250, `tests/status/test_emit.py:916` and `tests/next/test_next_concurrency.py:162` (A/11 §2 [read]). A pass over implementation-coupled tests empties those directories first. GP-09 and GP-02 were found hidden inside tests called obsolete: 2 in 30 negative verdicts (A/10 §1 [read]). The catalogue also has no entry for nine documented capabilities, including C10, a human accepts the Mission (A/11 §2.3 [read]). A removal pass at that hidden rate across thousands of tests loses guarantees nobody has named, and nothing goes red to say so.

**F2. A suite removed before its replacement leaves the integration unprotected, and the integration is the riskiest change in the plan.** The base is already red: `ci-nightly` on `main` failed on runs #113 to #116, the last on 2026-11-29 [ran: `gh api …/ci-nightly.yml/runs`]. The Charter leg changes what activation means; Charter's own record calls it "a breaking change", and the planning reset requires a migration ruling before the pre-release (A/18 §C.3 [read]). The guards on that change are GP-33 (a deactivation survives upgrade and promotion; boundary), GP-34 (activation answers equal through the seam and the service; about 50 corpus cases) and GP-35 (a keyless project gets no invented allow list; part) (A/11 §2.2 [read]). Against those ~50 cases stand about 490 test files bound to Python charter objects (A/10 §9, T12 [read]). If those 490 go first, the integration runs with 50 cases of oracle; if they go with the switch, each switched read is checked by the old evidence one last time, and the tests that encode the superseded model ("absent key means all", `org-charter.yaml`, `skill_namespace`) retire in the change that supersedes it, citing the ruling (A/18 §B.3 [read]). Removal is not needed to start the integration: the 855 files importing `charter.*` "do not fail an integration; they obstruct the later deletion" (A/18 §B.3 [read; relayed CHA]). Small steps are not blocked: switching the frontmatter mirror off failed 4 of 468 tests; removing a per-type guard entry failed 15 of 206, three of them on a real defect (A/10 §1 [read]).

**F3. "Rebuild" becomes the next programme.** The only rebuild plan on file is five tiers, a register, nine agent rules, a 300-to-600-line driver, 100 to 150 boundary tests, and phases A to E keyed to roadmap steps T2 to T14 (A/11 §3, §4 [read]). That roadmap's critical path is the one the reconciliation said "should stop or wait" (A/17 §0.7 [read]), and the steer withdrew the trajectory it served (steer §1: "not another expanding programme"). The planning reset's freeze lists "test restructuring" and "new gates, ratchets" among what may not merge (A/18 §A.4 [read]). A rebuild sized by the old roadmap and scheduled ahead of the Charter leg reverses the steer's sequence (steer §1, items 3 and 4) by the back door.
**F4. Agents rebuild implementation-coupled tests against the same implementation.** The 27% did not arise by accident; the rules order it. The agent guide says "Every new branch/helper needs tests in the same PR … add narrow tests that execute the new branches/helpers directly" (`CLAUDE.md:396` [read]); the per-PR diff-cover gate is 90% (`CLAUDE.md:92`; `.github/workflows/ci-aggregate.yml:335` [read]), so a deletion scores nothing; `DIRECTIVE_041` reserves deletion for "provably zero-coverage or superseded tests" (`packs/built-in/directives/041-tests-as-scaffold-not-friction.directive.yaml:21` [read]); "Only failures that are red on your branch and green on the base are yours" (`CLAUDE.md:373` [read]) makes every failure a removal causes the agent's to repair. A rebuild dispatched under these rules produces the same shape of suite. Even with good rules, a test arranged through today's commands pins today's doors and verdicts (CH2 §215 [read]; A/11 §8 [read]), and three verdicts (GP-08, GP-10, GP-11) change by a decision not yet taken (A/11 §2.3 [read]).

**F5. Red stops meaning anything.** In X1, 0 of 1,150 files collected at first; of 49 failures, none was a regression (A/10 §8 [read]). Without a boundary tier, a half-removed suite neither protects nor diagnoses during the integration.

## 2. The order I would choose

Each step is text or tests; none changes product code until step 4.

1. **Change the rules first.** Replace the four incentives of A/10 §10 with the rules of A/11 §5: protect guarantees, not tests; new behaviour tested at the boundary that owns it; tests of a retired mechanism retire as a set; "obsolete with the mechanism this step retires" is a legal class; a removal is judged on its guarantee list and a collect-only pass, not on diff coverage. This alone stops the suite growing in the coupled shape. It touches three homes: the charter, `CLAUDE.md`, and `DIRECTIVE_041`, which is pack content authored in `spec-kitty-open-packs` and arrives by a pin bump (`CLAUDE.md`, "Template Source Location" [read]). The diff-cover gate needs an exemption for removal-only changes, or a removal is still unmergeable. [conjecture: the narrowest form is a label the product owner grants.]
2. **Register in the steer's three categories.** Every test directory and gate group is labelled universal promise or architectural guarantee, reference-configuration guarantee, or implementation-specific. The register is A/11 phase A; the gate table of TD already classes 345 gates by name (A/10 §2 [read]); I counted 310 `test_*.py` files under `tests/architectural` [ran]. No test is deleted by this step.
3. **Characterise only the gaps, against today's code.** First the five failure scenarios held at function level (GP-02, GP-09, GP-13, GP-18, GP-28); then the guarantees the Charter leg's first switched read touches (GP-33, GP-34, GP-35, and C10 once written). Use the existing `tests/terminus` style, real CLI and real git (80 files there [ran]). Each test states a catalogue sentence, so a defect is not pinned as a promise (A/11 §8). The driver is built only if a second test needs it.
4. **Remove with the mechanism.** A change that retires a mechanism names the guarantee ids it keeps green, deletes the mechanism's tests and gates as a listed set, and runs the boundary tier and a collect-only pass (A/11 §4 phase D, §6). For the Charter leg: the seam, packaging and pack-tree gates are amended, not waived (A/18 §B.3); the superseded-activation tests retire with the switched read.

The first work of 4.x is still on the test surfaces, and the suite stops dictating the architecture from step 1: rules, not file counts, dictate it.

## 3. What must be true before the first directory is deleted

- The new agent rules are in the charter, the agent guide and the pinned directive, and the diff-cover gate does not fail a removal-only change.
- The directory is in the register, and every guarantee it asserts is named.
- Each named guarantee is asserted at a boundary, per pull request, and was seen to fail when its guard was silenced (the X3a method, A/11 §7).
- The mechanism the directory tests is being removed in the same change, or is already gone.
- The nightly is green or carries a recorded waiver, so a new red can be attributed.

## 4. Freeze, leg and stopping condition

**Place.** Step 1 is governance text: it fits the planning reset's decision 7, the one change that corrects core's records, charter and agent guide (A/18 §0 [read]); a directive change also needs `spec-kitty-open-packs`. Steps 3 and 4, where they serve a switched read, are "demonstrably necessary for the authorised service integrations" (steer §1) and belong to the Charter leg. Everything else, including deletion of directories whose mechanism stays, is "test restructuring" under A.4 and needs an exception the product owner records. It should not be a leg of its own: legs grow.

**Stopping condition** (each line true or false):
1. The rules of step 1 are in force in all three homes.
2. Every gate and test directory carries one of the three categories.
3. GP-02, GP-09, GP-13, GP-18 and GP-28 are asserted at a boundary per pull request.
4. Every guarantee touched by the pre-release's switched reads is asserted at a boundary per pull request, through the service.
5. The tests of each mechanism the Charter leg retired are gone in the same change.

It is not "the suite rebuilt", "all 41 at tier 1", or a count of removed files. Return to the product owner if a boundary test cannot be arranged through today's commands without hand-written files (A/11 §9 names this as the weakness of characterisation), or if any step needs product code outside the Charter leg.

## What I concede

- The suite obstructs: the private reach, the hand-written layout, the gates that pin structure and the meta-gates are real (A/10 §1).
- Removal is reversible; mechanism removal and data changes are not (A/11 §9). The risk I name is loss of detection, not loss of code.
- Characterising first can pin today's defects and doors; three verdicts will change by decision, and the new design's failure modes (N-1 to N-3) cannot be written first (A/11 §2.3).
- Tests whose mechanism is already gone, or that collect against nothing, can go now under step 2's register without any of the above.
- Step 1 touches an upstream pack and a CI gate.

## What would change my mind

- A mapping showing that the 19 guarantees not asserted at a boundary are covered by the Gherkin scenarios or `spec-kitty-qa` promises at user level.
- Evidence that the Charter integration fails because of tests beyond the gate amendments of A/18 §B.3, so that removal is on its critical path.
- A sample, larger than 30, in which removal candidates hide no guarantee.

## Questions for the product owner

1. Does "removing … first" mean the first work of 4.x, or removal before the mechanisms change? May tests retire with their mechanism instead?
2. Is the agent-rule change (charter, agent guide, `DIRECTIVE_041`, a removal exemption from diff-cover) authorised as the first step, inside decision 7?
3. Which guarantees must hold a boundary test before any removal: the five failure scenarios plus what the Charter leg touches, or all 41?
4. Is test work outside the Charter leg an exception to the freeze, or deferred until the pre-release?
