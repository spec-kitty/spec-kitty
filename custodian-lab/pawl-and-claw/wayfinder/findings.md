---
okf_version: "0.2"
title: "Pawl and Claw: findings"
description: "Evidence-weighted verdict on ratchet friction in Core: observed friction, plausible risk, counterexamples, the interaction that does occur, and reusable insights. Evidence and advice only."
doc_status: draft
updated: 2026-12-13T00:00:00Z
type: Context
kind: Reference
tags: [research, core, custodian-lab, ratchets, verification, ci]
related:
  - research/pawl-and-claw-2026-12
  - research/crime-scene
  - research/evolutionary-bridge-2026-12
---

# Pawl and Claw: findings

**Status.** Evidence and recommendations. Nothing here is an architectural
decision; decisions belong to the Architect.
**Pins.** Core `230580366` (`origin/main`, 13 December 2026); Wayfinder
`c915394`. Pack content as fetched into Core at its pins; the Open Packs
repository itself was not read.
**Method.** One Custodian lab runner, no delegate, no independent review. It
read Core's gates, CI configuration, guidance and commit record, and the
Crime Scene and Evolutionary Bridge records here. No new experiment was run;
one observation was made in the course of other work (Core PR #8189).
**Window.** Core's history as cloned starts on 2 November 2026 (3,003
commits). "Over time" means those six weeks, plus what code comments, ADRs
and Crime Scene record of earlier changes.
**Labels.** [HE] historical evidence. [O] observed in source. [RV] run or
measured by the runner. [I] interpretation. [H] hypothesis.

A *ratchet* here is a mechanism that lets a quantity move one way and
restricts, penalises or needs exceptional intervention for the other. A
threshold alone is not one; what governs its change decides.

## Verdict

**The architectural ratchets have not caused significant friction in
maintaining Core, on the evidence of this window.** [I]

- Observed friction exists. It is a handful of instances, each costing a
  one-line edit, a paragraph of justification or one small extra test.
- No instance was found of work blocked, of a legitimate change abandoned, or
  of an unrelated reduction made to pay for a legitimate increase.
- The one limit that did obstruct important work was a git-process budget, not
  an architectural ratchet, and it was demoted by an operator ruling within
  days.
- What cannot be seen in a commit record is change that was never attempted.
  The verdict is "no significant friction observed", not "none exists".

## Observed friction

| What happened | Count in the record | Cost each time | Evidence |
|---|---|---|---|
| A cap had to be raised for legitimate growth | 4 recorded raises (1 inside the window) | A number and a one- or two-line reason | [HE] `_baselines.yaml` comments; Core `c2b66f152` |
| A measured ratio had to be re-recorded because a PR added real end-to-end tests | 2 | A re-measurement and a paragraph in the baseline file | [HE] baseline notes for Core PRs #5040 and #5445 |
| A second test was written because a gate could not see the first | 3 | One small test | [HE] Core `87d753f00`, PR #5445; [RV] PR #8189 |
| A budget stalled pull requests on a breach already on `main` | 1 | An operator ruling; the job became advisory | [HE] Core `9d79121a2`, `a295e0423`, issue #8060 |

[HE] Crime Scene counted 52 commits touching the baseline file over Core's
whole history and noted the long narrative justifications. That is the
administrative weight of the mechanism: steady, visible, and not blocking.

## Plausible risk, not observed

- **Refactoring that trips the changed-line coverage gate.** Moving a line on
  a critical path makes it a changed line. No instance found. [H]
- **Avoided work.** An author may shape a change to stay under a cap instead
  of raising it. The record shows the raises, not the avoidances.
- **Zero headroom after caps are lowered to their live values** (Core PR
  #8198). Every growth then needs an edit. The edit is the designed mechanism
  and has precedent; the risk is only that its wording makes it look
  exceptional. [I]

## The interaction hypothesis: a negative result

The hypothesis under test: *a legitimate dependency increase forces an
unrelated reduction, which forces refactoring, which hits coverage, which adds
tests, which raises execution cost.*

- **First link: not supported.** No recorded raise is paired with an
  offsetting cut. A cap is raised with a reason; nothing asks for a reduction
  elsewhere. [HE]
- **Middle links: not reached.**
- **Last links: supported only in part.** Coverage and reachability gates do
  cause tests to be added. Some of those tests found real gaps; three
  duplicated verification that already existed.

## The interaction that does occur

**A gate measures by where a test lives or how it imports. Another rule puts
the real verification out of its sight. The author writes a second test.**

- The changed-line coverage gate reads only the per-pull-request test matrix.
  A line verified by a test outside that matrix is reported as uncovered.
  [HE] `87d753f00`
- The reachability guard counts a module as reached only when a test imports
  it by its dotted name. A separate rule says code outside a package must
  import through the package root. A module exercised only through the root
  is reported as unreached. [RV] PR #8189; [HE] PR #5445

Each instance is cheap. The cost is duplicated verification and a habit:
"write a test the gate can see". Core's guidance now carries one sentence
against it (prefer moving or enrolling the existing test; if neither is
possible, say so in the pull request), approved by the operator on 13 December
2026 and proposed in Core PR #8202.

## Counterexamples

**Ratchets and gates that demonstrably protected value.**

- Allowlists keyed by exact site drained as the work was done: the status
  read-door list went from 45 to 33 entries in four days; the charter
  activation list from 235 to 227. [HE]
- The coverage gate found three untested fail-closed branches of an integrity
  check, and an error-handling arm that could never run, which was then
  deleted. [HE] Core `2034dedf7`, `941230000`
- Shipped migrations are never edited; the 3.2.7 upgrade floor is the exit
  that lets the accumulated ones go. [HE]

**Legitimate change accommodated cleanly.**

- A speed-up made a performance budget's planted-regression control stop
  working; limit, floor and control were re-derived from fresh samples in one
  commit. [HE] Core `adb340835`
- CI shard timings are re-recorded by an automated commit about weekly. [HE]
- Gates whose subject had gone were retired, with their ledgers. [HE] Core
  `2ac72f0ee`, `51011fa6d`
- The complexity exemption list shrank from 25 to 22 files with no cap on it.
  [RV]

## Where the cost actually sits

1. **Descriptions that claim more than the mechanism does.** The central caps
   were called "shrink-only"; they are budgets that can be raised with a
   reason. The layer-inversion ledgers were called "shrink-only" while they
   bound only which subpackages are imported: upward imports roughly doubled
   under a constant row count (Evolutionary Bridge; Unfinished Business).
2. **Promises with dates that nothing reads.** "Drain by 31 December 2026" on
   one list; "drain target: 4.0.0 GA" on another whose purpose has since
   moved to the successor architecture. [O]
3. **Measurements that became limits by default.** Recorded test-import
   ratios act as floors. They resisted two legitimate changes and now sit too
   far below live values to bind. [HE][O]

## The Open Packs tactic as the source of the undated-promise drift

The built-in, consumer-facing tactic `frozen-baseline-shrink-only-ratchet`
tells adopters to give every debt category a mandatory burn-down ("MUST
shrink by a minimum number of entries per major release, with an explicit
target of zero by a stated version"), an owner and an exit date, and to
"verify compliance at each release cut". [O]

Core does the writing half: targets and dates appear in comments. Nothing does
the verifying half. [O] The result is the drift in item 2 above. Core ADR
`2026-09-30-1` (allowlist ratchets are priced debt) also requires an exit date
and does not say what follows when it passes. [O]

[I] A consumer who adopts the tactic as written inherits the same drift unless
they build the release-cut check themselves. The tactic's name also says
"shrink-only" for a mechanism whose own third step explains how to grow the
baseline.

## Existing governance this agrees with

Core already ruled on ratchets twice: ADR `2026-09-14-1` judged four census
ratchets one by one and deleted a count floor; ADR `2026-09-30-1` made
allowlist ratchets priced debt, empty by default, owned and time-boxed. Crime
Scene found that shrink-only baselines "stop growth and leave the stock".
This assessment does not reopen those. It adds how the mechanisms behaved
afterwards.

## For Emerging Patterns and Experiments

Candidate insights, each stated so it can be tested elsewhere.

1. **Ask what moves the number.** A threshold with a self-serve, reasoned
   raise is a budget. One with no raise path, or one that needs an offsetting
   cut, is a ratchet.
2. **The key decides what a list protects.** Keyed by site, a list drains and
   catches additions. Keyed by a coarser unit, it reports adherence while the
   thing it names grows.
3. **A measured value is not a limit until someone chooses it.**
4. **A promise with a date and no reader decays into decoration.**
5. **When two gates measure the same thing differently, authors serve the
   stricter measurement.** Align the measurements; do not add a third rule.
6. **An accumulating obligation needs an exit rule.** The upgrade floor is a
   working example.
7. **Descriptions drift toward the stronger claim.** The description, not the
   mechanism, misleads the next reader.

Possible experiment, not run: over a fixed period, record each time an author
raises a cap, removes an entry to avoid raising one, or writes a test only
because a gate could not see an existing one. The first and third are visible
today; the second is the unmeasured part of the verdict.

## Limits

- Six weeks of history, one repository, one runner.
- Counts are of what the commit record and file comments show. Avoided work
  is invisible to both.
- "Significant" is a judgement: no blocked or abandoned work was found, and
  each observed cost was one small edit or test.
- Decalcification has no research record of its own in Wayfinder and was read
  only through references to it.
- Nothing here proposes a registry, a new gate, a template or a recurring
  audit.

## Sources

Core, by path at `230580366` unless a commit is named:
`tests/architectural/_baselines.yaml`, `tests/architectural/test_ratchet_baselines.py`,
`tests/architectural/test_layer_rules.py`, `tests/architectural/test_src_reachability_guard.py`,
`.github/ci-foreign-coverage-baseline.json`, `.github/workflows/ci-aggregate.yml`,
`ruff.toml`, `AGENTS.md`,
`docs/adr/3.x/2026-09-14-1-census-floor-ratchet-adjudication.md`,
`docs/adr/4.x/2026-09-30-1-allowlist-ratchets-are-priced-debt.md`,
`packs/built-in/tactics/frozen-baseline-shrink-only-ratchet.tactic.yaml`,
`packs/internal/tactics/spec-kitty-ratchet-cost.tactic.yaml`.
Core pull requests #5040, #5445, #8189, #8194, #8198, #8202; issues #5630,
#7155, #7310, #8060.
Wayfinder: [Crime Scene](../crime-scene/README.md),
[Evolutionary Bridge](../evolutionary-bridge-2026-12/README.md).
