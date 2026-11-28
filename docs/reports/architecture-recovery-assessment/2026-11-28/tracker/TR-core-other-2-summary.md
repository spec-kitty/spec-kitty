---
doc_status: draft
updated: '2026-11-28'
---

# TR-core-other-2: summary

Slice: 103 open issues of spec-kitty/spec-kitty with no domain label (newer half). Proposals only; nothing was written to GitHub. Rows are in `TR-core-other-2-triage.csv`.

## 1. Counts (denominator 103)

Bodies read: 22. The other 81 rows rest on title, labels and milestone; each says so.

| Relation | n | Proposed action | n |
|---|---|---|---|
| independent and still valid | 44 | keep as is | 38 |
| would be superseded | 15 | link to a plan step or epic | 29 |
| informs a decision | 12 | hold | 24 |
| defect the plan remediates | 10 | edit | 9 |
| carries a plan step | 9 | merge into another issue | 3 |
| conflicts with the plan's direction | 8 | | |
| duplicate or overlap | 3 | | |
| stale or unclear | 2 | | |

Most of the slice (about 40%) is independent of the plan: perf, CI, Windows, small defects. No close-now proposed. Many "hold" rows are for the old Mission shape (lanes, closed-world window, topology), until T11 and T9 are approved.

## 2. The ten that matter most

1. **#6915 umbrella for the service stack.** Carries T8a, T8b-1, T12b, T12c and the gates. Stale in parts (rc.1, the core cut-over). Its ruling "charter service in GA scope" meets Charter's plan that removes the Python charter after GA (D42). Edit and link.
2. **#7902 generic `user` claim leaves no implementer.** Defect for T19a to T19c (GP-17, D28, D34). Warns that enforcing independence at every door (T19c) fails closed with a recovery that cannot succeed. Link to T19a; fix the hint now.
3. **#7766 `--dependency-ref` launders content (P1).** GP-11 hole in code T9 replaces. Its red attack test is the T18 test. The plan says not to fix consolidation residuals early: the architect should rule on this one exception.
4. **#7482 repair-log verb and evidence-flag mapping.** Verb carries T8b-1; the flag mapping extends what S6a retires (TA-5). Split.
5. **#6721 actor phase 2 (fifth key `profile_source`).** Competes with D28 and the one envelope of T6b. Hold, fold into T19a.
6. **#7153 mirror charter pack grammar in core.** Duplicates a rule the Charter service owns (R22). Hold; keep only a parity check.
7. **#7903 closeout for Missions landed by per-slice pull requests.** New use shape; informs D35, D3, D13. Do not add a mode to `consolidate` (T21). Record the landing as a witness event.
8. **#7760 tool-surface tests pass falsely in lane worktrees.** The CLI subprocess imports the root checkout's install. Direct input to T17 (driver runs the checkout under test) and R21.
9. **#4221 research Mission cannot pass its gates.** Is the GP-30 red test; T4a. Invest now.
10. **#7749 (with #7891) mid-Mission update from main blocked.** Closed-world check calls a normal merge un-attributable. Hold; evidence for the T9 design (P4, P19).

## 3. Conflicts and work that would be wasted

- #4506 drain the ruff-format ratchet: reformat of code T11 and T12c delete; T16a freezes ratchets.
- #4192, #5145, #7153, #7292 (partly), #6828: more abstraction or schema work on the Python charter or its mirror (R22).
- #6721, #7482 (flag half): extend old envelope and evidence flags.
- #7892: new command for `mission_base_sha`, a field of the closed-world exemption the plan retires.
- #5178, #7155 items 8 and 9: debt cleanup in closeout and resolution modules.

## 4. Evidence the tracker holds that the assessment did not have

- **#7897**: the red test is `test_merge_refresh_and_invariant`, and PR #7901 is titled "Answer faked rev-parse/merge-base with real git so the #7886 merge probe sees real objects". A test faking git broke when a probe began reading real objects: a concrete case for R21 (implementation-coupled tests).
- **#7760**: "the CLI subprocess imports the root checkout's editable install": suites can pass without testing the change.
- **#7902**: the independence check is `bool(implementers) and all(...)`; an empty set means independent of nothing. Confirms the TA-6 high-permanence risk and the danger of T19c.
- **#7482**: coordination-routed Missions answer `422 WRITE_LOCATION_UNVERIFIED` until migration step 4: confirms EG-7 and D41. Also "a newer client sending a new field to an older resident service gets `400`": a rolling-upgrade risk the plan does not list for T8a.
- **#7903**: "Do not require the lane approval stamps to survive once the PR that carried them has merged": slices landed by operator pull requests are real use, and bear on D3, D18, D29.
- **#7881**: operator ruling 2026-11-25: "consolidate is a must; if core needs a hotfix, it is to be done". Bears on D25 and T21.
- **#7736**, **#7905**: commands read or write the repository root checkout whatever the Mission branch is: evidence for GP-22 and D1 option (D).
- **#6915**: Charter service ruled in GA scope (2026-10-31) against Charter's own plan; D42 and D6 need both.
- **#6959**: queued PR runs are already cancelled; T18's 20 to 60 serial minutes (D43) compounds this.

## 5. Proposed additions (proposed, pending the architect's decision)

1. **"Cross-mission blocked_by as a declared guard"**. What: a guard kind in the pack lifecycle/guard artefacts. Why: #4227 part 2; prose blockers rot. Done when: a stale blocker fails a declared guard. Labels: priority:P2, domain none. Milestone: none. Plan: T4b, T7a; track NT. Gate: D38.
2. **"Rolling-upgrade rule for the write-service client"**. What: the launcher compares `serviceVersion` before sending a new field. Why: #7482 item 4. Done when: an older resident service is restarted or refused with a named code. Priority P2; milestone 4.0.0 release scope. Plan: T8a, EG-4; track E.
3. **"Landing by pull request recorded as a witness event"**. What: record PR number and merge commit as landing evidence and derive done. Why: #7903. Done when: a Mission whose slices all landed by PR closes without forced moves. Priority P2. Plan: T6b, T9; track E+D. Gate: D35, D3.
4. **"Independence: implementer of record from the first non-generic actor"**. Why: #7902. Done when: the cases in #7902 pass in the one verdict operation. Priority P2. Plan: T19b; track NT. Gate: D28.
5. **"False-green guard for subprocess tests in lane worktrees"**. Why: #7760. Done when: the driver fails if the CLI under test is not the checkout's. Priority P1. Plan: T17. Track N.

## 6. Epics

- #5103 CI lanes and #5109 performance: re-scope onto T17 and D43.
- #5104 ratchets, census: re-scope onto T16a (one register, four frozen).
- #5105 isolation: home of the T17 driver work.
- #5106 red on main, stale tests: home of T18, T20; keep open while #7897 to #7899 are red.
- #5107 test doctrine: re-scope onto T16b (waits for D33).
- #4748, #4883: independent. Not in slice: #3893, #6099, #6117, #3894, #5231, #5797, #2017, #7358 (parents seen): #6099 and #6117 map to T12 and T8; #3894 would be retired by T9.

## 7. Limits

- 81 rows are judged on titles and labels; confidence is marked low there.
- No linked pull request read except #7901 by title. Comment threads not read (including #4516, 88 comments).
- Whether older defects still reproduce at head was not tested. Labels proposed are existing ones only; no new label is needed.
