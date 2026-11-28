---
doc_status: draft
updated: '2026-11-28'
---

# Tracker triage TR-core-charter: summary

Slice: 199 open issues of spec-kitty/spec-kitty (charter, glossary, agent profiles, skills). Rows: `TR-core-charter-triage.csv`. Proposals only; nothing was written to GitHub.

## 1. Counts (denominator 199)

I read the opening (scope, why) of 81 bodies, plus the comments of #6099, #6987 and #7610. The other 118 rest on title, labels and milestone; each row says so. All 81 plan-related, P1 and epic issues I could place were read.

| Relation | n | | Proposed action | n |
|---|---|---|---|---|
| independent and still valid | 68 | | keep as is | 83 |
| would be superseded | 47 | | hold | 49 |
| informs a decision | 25 | | edit | 31 |
| conflicts with the plan's direction | 22 | | link to step or epic | 28 |
| carries a plan step | 17 | | merge | 4 |
| duplicate or overlap | 10 | | split | 3 |
| stale or unclear | 7 | | close as superseded when the step lands | 1 |
| defect the plan remediates | 3 | | close now | 0 |

Invest now: yes 72, minimal fix only 29, no 98. Nothing is proposed for closure on today's evidence. "Would be superseded" is not obsolete: 47 issues sit on the Python charter, which stays until T12c.

## 2. The ten that matter most

1. **#6987** (pin bump). A ruling of 2026-11-25 says "There will not be a built-in pack bump in core until the charter-service is integrated". T7a and T4b "now" need the foundation pack pinned (TA-8). Edit and ask the architect (addition A1).
2. **#6099** (epic, P1). Carries T3, T12a to T12c. Its done criterion is "conformance corpus green", which the plan replaced with Charter's scenario set (CG-6). Edit.
3. **#2652** (epic, P1). The tracker's carrier of T1, T4b, T10a: two roots for built-in types, hard defaults to software-dev. Edit to the plan; link #2660, #2661.
4. **#2535** (epic, P1). A second design for declared gates (step-contract bindings, executable ASSET gates) beside the plan's `guard/1` files. Reconcile before D27; hold new children.
5. **#7610** (floor and presets). Core reads `org-charter.yaml` that packs no longer ship; a pin bump would lose 18 required items and orphan `kitty-*` skills. Link to T12c, CG-8; guard upgrade.
6. **#6519**. Wants the service authoritative for activation; the plan's D39 default is the tracked file. Hold until D39.
7. **#6286**. The red-first conformance suite is T3 plus GP-33 and GP-34. Retitle; ban equivalence rows (PLAN-F12).
8. **#7391** with **#7406**. Already the tracker's T13 (tools as data rows). Link; make "one data row per tool" its end.
9. **#4984**. A missing org pack fails open while `dispatch` claims governance: CG-8 needed today. Fix now.
10. **#3445**. Configurable reviewer independence is T19b to T19c, waiting on D34. Link.

## 3. Conflicts and wasted work

No open pull request touches this slice (six are open, none on charter). The waste is in tickets.

- **Additions to the Python charter (hold):** #6525, #6526, #6533, #6534, #6535 (a sweep of ~230 test files that T12a relocates), #5431, #5364, #2372, #2522, #3511, #3518.
- **Per-tool tables T13 replaces:** #890, #899, #1694, #2230, #2551, #2344. Hold until D10; then one data row each.
- **Gates D27 may close:** #2540, #2541, #2599, #2536, #2539, #3663.
- **Migration engine T14 retires:** #3347. Not held (data-loss class); re-scope to migrations that survive D9's floor.
- **Tests on Python charter objects:** #5412, #5413, #5414, #7207, #5981. Add to the T12a list; do not invest.

## 4. Evidence the tracker holds

- **Cut-over paused, pins frozen.** #7610: core's charter code "is not to be aligned with the new open-packs structure or contracts" until the switch. #6099 (2026-11-25): an ADR amendment waits on "what was paused on 2026-11-04". The plan's "Now" track mentions neither.
- **Pack content outruns core's loader.** #6987: core 4.0.0rc9 cannot load synced `internal` or `qa` packs ("depends_on: Extra inputs are not permitted"). TA-8 and TA-12 risk, already real.
- **The freeze costs users.** #6987, #7768: every `resynthesize` fails on a dangling directive. #7714 holds three strict-xfail tests until the switch.
- **Fragile synthesis:** #7828, #6958, #7291, #7580, #7581. Supports T12c; add each case to Charter's scenarios first.
- **Fail-open governance.** #4984, #5760: CG-8 ("a mismatch refuses") is needed in core now.
- **Gate friction.** #3487: two sole-door gates make `pack validate <path>` impossible "without a hand-authored exclusion". #5412: gates stubbed out of harnesses. Both support R21.
- **User data.** #4909, #7828, #5677 destroy edits with exit 0; GP-38 covers generated files only (A7).
- **Upgrade.** #4893, #5470, #5934 inform D9; moot for a floor above 3.1.
- **#6099** calls the corpus "the only gate for the later switch-over"; the plan says it no longer gates (CG-6). Reconcile.

## 5. Proposed additions (proposed, pending the architect's decision)

All: milestone as stated; type from the tracker rules.

| # | Title | What, why, done when | Labels, priority, milestone | Plan ids, track |
|---|---|---|---|---|
| A1 | Decision: may core pin the foundation pack while the built-in pin is frozen? | The ruling blocks bumps; T7a needs a new pin. Done when ruled. | triage:needs-decision, domain:charter; P1; 4.0.0 release scope | T7a, T4b, TA-8, D42; D (gates T7a, T4b) |
| A2 | Route remaining charter imports through `charter.offering.api` with a shrink-only gate | #645 is closed; ~529 import lines remain. Done when the count only falls. | domain:charter, tech-debt; P2; 4.0.0 release scope | T3, CG-11; N |
| A3 | List the test files bound to Python charter objects for relocation | 490 files; a list, no moves. Done when committed. | domain:charter, tech-debt; P3; Infra & Enablers 4.x | T12a; N |
| A4 | Core reads the work-package lifecycle and guard artefacts from the pack | Retires a coded transition table. Done when GP-24, AC-31 pass. | domain:charter, domain:status; P2; 4.0.0 release scope | T7a, P18, TA-8; NT (needs A1) |
| A5 | Reconcile `MissionStep.gates` (#2535) with `guard/1` into one declared-gate format | Two formats. Done when D27 ruled and children #2599, #2540 re-scoped or closed. | design-spike, domain:charter; P2; CLI 4.x stable | T4b, D27; D |
| A6 | Move fault cases from core charter issues into Charter's scenario set | #3805, #5320, #5382, #4000, #7423, #7828, #7768. File in spec-kitty-charter. Done when each is a scenario. | domain:charter; P2; none | CG-6, T12b; C |
| A7 | Widen the user-edit survival guarantee to charter answers, curated labels and overrides | GP-38 stops at generated files. Done when a boundary test exists for #4909 and #7828. | domain:charter, reliability; P2; CLI 4.x stable | GP-38, R16; N |
| A8 | Write the GP-30 red test: research Mission cannot pass `gathering` | The guard reads rows no writer writes. Done when red in the nightly lane. | workflow; P2; CLI 4.x stable | T4a, GP-30; N |

A1 needs a ruling (D42 area); A4 waits on it; A5 waits on D27. The others need no ruling. Another slice may already hold A8.

## 6. Epics

- **#6099:** re-scope as above; add T12a to T12c as sub-issues. **#2466, #1799:** keep; note the Python charter is transitional until T12c.
- **#2652:** re-scope to T1, T4b, T10a; absorb #4822. **#2721** stays under it.
- **#2535, #2539:** hold new children; reconcile with `guard/1` (A5).
- **#7391:** adopt as the T13 vehicle; merge #1808 into it.
- **#3347:** re-scope to migrations surviving D9. **#4915:** link GP-38 (A7). **#3889:** hold new code until D14.

## 7. Limits

- 118 rows rest on titles, labels and milestones; comments were read for three issues.
- "Already fixed" was not checked against main: #5193 and #3022 look done or partly done; I propose verification.
- Dates and reasons of the 2026-11-04 pause could not be found.
- Charter-repository issues cited in bodies were not read.
