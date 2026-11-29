---
doc_status: draft
updated: '2026-11-29'
---

# Topic 2, side 2A: rebuttal to 2B

Profile: `architect-alphonso`. I recommend; the product owner decides.

## Where we already agree

More than the titles suggest. Both papers put the rule change first, then the register in the steer's three categories, then boundary tests for GP-02, GP-09, GP-13, GP-18 and GP-28 on unchanged code. Both retire charter tests with the switched read and not before. Both remove by named set after a guard-silencing check. Neither defends "delete, then rebuild".

## 2B's three strongest points

**1. The integration does not need removal (F2).** 2B is right, and it weakens my "why first". The evidence is the one I cited myself: the 855 charter-importing files do not fail an integration (A/18 B.3), and the small-step experiments failed 4 of 468 and 15 of 206 (A/10 section 8). My claim that "every later step pays the suite's tax" is true of the structural steps (X1, X2, T11) and is not shown for the Charter leg. I narrow it: the tax on the Charter leg is the gate amendments of A/18 B.3 and the rules. The larger tax falls on whatever recovery follows the pre-release.

That narrowing cuts both ways. If the Charter leg barely touches the suite, then test work beside it does not endanger it either. 2B's F2 scenario, the integration running on 50 corpus cases, needs the charter set removed first, which neither paper proposes.

**2. "Rebuild" becomes the next programme; stop short of all 41 (F3 and its stopping condition).** The strongest point. A/11's phases are keyed to roadmap steps T2 to T14, and A/17 section 0.7 says that critical path should stop or wait. A stopping condition of "all 41 at tier 1" therefore writes boundary tests for guarantees whose mechanisms are parked and whose verdicts (GP-08, GP-10, GP-11) await a decision. I withdraw "all 41" as the end.

I do not accept 2B's end either. "The five plus what the Charter leg touches" leaves six guarantees whose only boundary assertion runs nightly (GP-04, GP-07, GP-17, GP-19, GP-36, GP-37), on a nightly that failed four runs in a row. An oracle nobody sees before a merge is not one (A/11 section 3, rule 1). My narrowed end: every failure-scenario row and every nightly-only row has a per-pull-request statement; the "part" rows wait for the step that touches them. That is about half of A/11's 100 to 150 tests (conjecture; the split was not sized).

On "leg": 2B says it must not be a leg, yet its own steps 1 to 3 are not Charter integration. A rule change, a register and five landing and lifecycle tests cite no Charter record. They need the product owner's exception under A.4 exactly as mine do. The real difference is one line of the list, which is point 3.

**3. A set goes only in the same change as its mechanism (section 3, fourth condition).** This is the disagreement that remains. 2B's rule is safe, and under the freeze it removes almost nothing: the mechanisms that hold the bulk (lanes, coordination, the migration registry) are parked by A/17 section 9 and frozen by A/18 A.4. "With the mechanism" then means "not in this cycle", and the product owner's word "removing" has no effect beyond a few charter tests.

My argument stands as stated: frozen code has little use for change detectors, and the module-tier restatements of a rule tier 1 already holds are duplicates (X3a: 41 unit failures, one rule, 8 boundary failures). But I narrow the act. For a set whose mechanism stays, the first move is out of the per-pull-request matrix into the nightly lane, not deletion. Deletion waits for the mechanism, as 2B wants.

## What I adopt from 2B

- The diff-coverage gate must not fail a removal-only change, or no set can merge.
- `DIRECTIVE_041` is pack content and arrives by a pin bump from `spec-kitty-open-packs`.
- A green or waived nightly before the first removal, so a new red can be attributed.
- The driver is built when the second test needs it, not ahead.

## What remains disagreed, and what would settle it

1. **May tests leave the per-change gate while their mechanism stays?** One trial settles it: take the X3a set, silence the approval bound, confirm the boundary tests fail, move the unit restatements to nightly for one cycle, and count what the per-pull-request tier then misses.
2. **The end of the rebuild.** 2B: five plus Charter-touched. Mine: all failure scenarios plus the six nightly-only. A sizing of the difference in tests and minutes settles it; I expect a few dozen tests.
3. **Name.** An exception with a fixed list, either way. I no longer insist on "leg".
