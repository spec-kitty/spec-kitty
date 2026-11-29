---
doc_status: draft
updated: '2026-11-29'
---

# 2B rebuttal

Profile `reviewer-renata`; tags as in my paper. 2A now puts rules first, then the register, then the five function-level failure scenarios, and removes a set only when its guarantees are green at tier 1 with the guard silenced once (2A §5). Order is settled; scope, timing and one bold claim remain.

## Its three strongest points

**1. "Remove a set while its mechanism still exists; under the freeze a module test is a change detector for code that may not change" (2A §3).** It holds only in part. The code that changes under the freeze is exactly the Charter leg's code: generated client, proxy, activation mapping, cold-start register, a second pack source, and seam and packaging gates (A/18 §B.4 [read]). It also includes test-only repairs and recorded exceptions, such as the `core:` #7881 hotfix ruling (A/18 §A.1). 2A concedes that module tests still find real defects (E1a: 3 of 15). **Narrowed position:** I accept removal before the mechanism goes for sets outside the Charter leg's change footprint, once their guarantees pass at tier 1 and the guard-silencing check is done. Inside the footprint, tests retire with the switched read, which 2A itself proposes for the charter tests (2A §6).

**2. "Two moves per set through `out_of_matrix_test_dirs`, and the final 3.x tag as archive" (2A §5.5–6).** A good device, but out-of-matrix directories run only in the nightly (`.github/ci-module-registry.yml:912` [read]). The agent guide already warns that "a red there can be real on `main` although every PR was green" (`CLAUDE.md:369-371` [read]). The nightly has failed on runs #113 to #116 [ran, for my paper]. A set parked there today has no working detector. The archive tag replays old tests against old code and protects nothing new. **Narrowed position:** the two-move is acceptable if a green nightly, or one with a recorded waiver, is a precondition of the first move.

**3. "First, because every later step pays the suite's tax; the rule change must precede any agent-written code; it is the yardstick for steer §11" (2A §4).** The rule change is my step 1. The tax argument is weaker for the Charter leg than 2A says. The 855 files that import `charter.*` "do not fail an integration" (A/18 §B.3), and 2A quotes the same source (2A §6). Small steps were not taxed heavily in the experiments: 4 failures of 468 in E2, 15 of 206 in E1a (A/10 §1). The yardstick serves a comparative implementation that "requires separate authorisation" (steer §11). It does not justify all 41 before core Charter work. 2A concedes its leg delays core-side integration unless the Charter-side wait absorbs it, which it calls conjecture.

## What I withdraw or narrow

- I withdraw any suggestion that 2A defends delete-then-rebuild. It does not (2A, concessions; §5.1).
- I narrow F3, "rebuild becomes the next programme". 2A's leg fixes its list on opening and excludes the 45% class, the module-tier rewrite and anything added later (2A §7). That is bounded. My remaining concern is its size and position, not that it has no edges.
- I narrow F1 to the footprint question. Both papers now put GP-02, GP-09, GP-13, GP-18 and GP-28 first.
- I accept that each guarantee carries its category as data (2A §2).

## What remains disagreed, and what would settle it

| Point | 2A | 2B | What settles it |
|---|---|---|---|
| Stopping condition | all 41 at tier 1, plus sentences for the nine uncatalogued capabilities | the five failure scenarios plus the guarantees touched by the pre-release's switched reads | product-owner question: is the catalogue a precondition of the pre-release or a later yardstick? Evidence: time the driver and the first ten tier-1 tests. If they take days, 41 is cheap and my narrower scope saves little |
| Timing | a leg of its own before core-side Charter work | inside the Charter leg, slice by slice | whether the Charter-side wait is real and how long it is. `CH:` #128 and #549 lifted with a date, against the leg's measured length |
| Removal while the mechanism lives | yes, where guarantees are green | only outside the Charter footprint, and only with a green nightly | one trial set of more than 30 tests, guard silenced, hidden guarantees counted. At a rate near 2 in 30 I concede the point outside the footprint; at 1 in 5, 2A concedes it (2A, "would change my mind") |
| Freeze form | one named exception, list fixed on opening | the rule change under decision 7; Charter-footprint work as integration; everything else excepted per set | product-owner question 2 in both papers |

The papers now differ by a list and a date. The product owner settles the list; the trial and the driver timing settle the date.
