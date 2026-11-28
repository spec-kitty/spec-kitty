---
doc_status: draft
updated: '2026-11-28'
---

# Triage TR-core-landing: consolidation, git, review, acceptance

Repository `spec-kitty/spec-kitty`, slice of 174 issues, taken 2026-11-28. Proposals only; nothing was written to GitHub. Rows are in `TR-core-landing-triage.csv`.

## 1. Counts (denominator 174)

I read 31 bodies in full: every epic and sub-epic I could reach, the P1 issues that touch a guarantee, and the issues that inform decisions. The other 143 rows rest on title, labels and milestone, and say so. Where a QA-filed body was long, I relied on its explicit title.

| Relation | n | Proposed action | n |
|---|---|---|---|
| independent and still valid | 45 | keep as is | 56 |
| defect the plan remediates | 41 | hold | 50 |
| would be superseded | 40 | link to a plan step or epic | 45 |
| informs a decision | 20 | edit | 16 |
| carries a plan step | 16 | merge into another issue | 6 |
| duplicate or overlap | 5 | close as superseded when the step lands | 1 |
| conflicts with the plan direction | 4 | close now | 0 |
| stale or unclear | 3 | split | 0 |

Invest now: no 128, yes 25, minimal fix only 21. Track: none 74, N 49, E 36, NT 7, D 5, C 3. No issue is proposed for closing now: no evidence of a duplicate already fixed. 40 "superseded" rows are held, not closed; the plan says nothing is obsolete before the architect approves the step.

## 2. The ten that matter most

1. **#7276** (epic, lane and worktree hardening, 26 of 34 children done). Rulings 3 and 4 match T1b and D41/EG-7; rulings 2 and 5 cement lanes. Edit: keep destructive-guard slices, hold the rest until D3, D1, D18.
2. **#5001** (merge integrity epic). Its invariant is GP-12, GP-14, GP-15. Keep as the vehicle of the boundary tests (T18).
3. **#7361** and **#5722**. Entry-point parity is S1 and T5a. Add the plan ids; invest yes.
4. **#7358** (gate soundness, 28 children). Hold open children until D18 is ruled.
5. **#7862** (squash drops a target fix at exit 0). P1, needs-decision. Rule D18 before anyone builds a new gate axis.
6. **#5379** (certificate ledger for lane imports). Conflicts with R10 and R18: a new store to police a lane import that GP-02 removes. Hold; ask the contributor.
7. **#4955** and **#7887** (status.json and logs diverge or are re-materialised across Missions). Evidence for D1 and T1b.
8. **#7545** (CLI leaves writes uncommitted). 23 first-attempt failures and 76 `git add` calls in six runs. Fix cheap members now.
9. **#5956** (Mission types declare requirement kinds). It is R24 as data. Add T4a and T4b; watch that it does not add a fifth definition format (T10a, D27).
10. **#7300** and **#7302** (late coordination commit deleted at exit 0; destructive guard gaps). GP-14 and GP-15 hold in every shape. Invest now.

## 3. Conflicts and work that may be wasted

- **#5379** (assigned to a contributor; "run as a Spec Kitty software-dev mission"): wasted if T9 lands. **#7866** asks for a standalone command for an attestation of per-line proof that D18 may retire. **#7276** rulings 2 and 5 (coordination stays the lifecycle home; short-lived lane checkouts). **#1878** asks to finish the placement seam that T11 removes.
- **#3945** (`--include-approved` on claim) would add a lane mode where D29 says approved work integrates by default: build nothing; use it as evidence.
- In-flight PRs: **#7797** (fixes #5781, #5818, #7644) is aligned with T5c and T5d and not wasted. **#7886** fixed #7887 by hand only. Human-held: #4955 (merge drivers for status.json and logs, wasted if T1b and T8b land), #7120, #7241.

## 4. Evidence the tracker holds that the assessment did not have

- **D29/D3.** #3945: "pre-merging approved sibling lanes ... `spec-kitty~ merge` consolidated all four lanes without a single stale-lane stop" versus three stops in the other Mission. #3936 and #7880 show the same pain from the other side.
- **Small Missions run on the topic branch.** #7120: implementation "committed on the mission's topic branch ... no lane worktrees were ever created" and the gate has no recovery. Supports the single-branch default and a single write shape.
- **D1/T1b.** #7545: "23 guaranteed first-attempt failures and 76 git add / 70 git commit calls over six runs". #4955: "status.json ... fail closed on both-sides divergence". #7887: a landing rewrote `status.json` of four landed Missions and "two different Missions both received 263".
- **S7 identity.** #5781: the API claim writes the policy dict, "carries no agent key", so accept refuses. Confirms one `actor` and no agent.
- **R21.** #5344 (vacuous oracles), #5345 ("new safety gates get stubbed out of legacy mock-heavy harnesses"), #5348 ("coverage tests on private helpers ... pin how code is split up"), #5749, #7258, #7823. #5348 traces to the Sonar rules in CLAUDE.md: D33.
- **D9/T9.** #5472: upgrade of a 3.0.x project "ignores its per-WP branches". The oldest shape already had a branch per work package.
- **P11b/P17.** #5860: remote contact "can still pop a credential dialog ... may hang".
- **Weakens.** #7359 shows GP-12 and GP-13 are needed in any shape; only the run record goes.

## 5. Proposed additions (proposed, pending the architect's decision)

1. **Title:** "Boundary tests for GP-12 to GP-15 through the real CLI on today's code". What: tests in the `tests/terminus` style for refused or interrupted landing, resume, branch moved, no file lost. Why: T18 needs them red-first before T5a and T9. Done when: each GP has a boundary test and a mutation check. Labels `reliability`, `domain:consolidation`; P1; milestone CLI 4.x stable; T18, GP-12 to GP-15; track N; no decision gates it (D43 accepts the time).
2. **Title:** "One door table for landing, accept and claim: record today's verdicts per entry point". What: table of CLI, API and `agent` verbs with the check each applies. Why: GP-20 and S1 to S6 have no oracle. Done when: differences are listed as expected failures. Labels `domain:orchestrator`, `domain:consolidation`; P2; T5a, T5c, GP-20; track N.
3. **Title:** "Rule D18 and D3 before more gate-soundness work". What: a decision record with the P6 and P4 results. Why: #7358 has 18 open children and four P1 or needs-decision items rest on it. Done when: the sub-epic is re-scoped or closed. Label `triage:needs-decision`; P1; track D; gated by D18, D3.

## 6. Epics

| Epic | Proposal |
|---|---|
| #1619 | Rescope to T2; close topology-specific children as superseded at T11 |
| #1878 | Rescope to the part that is T2; hold seam completion |
| #1795 | Hold; close as superseded when T8b-2 and T9 land |
| #2017 | Split by the three guard groups (T5d, T19, T7) |
| #3894 | Hold; informs D3 and D18; superseded if T9 lands |
| #5001 | Keep open as the GP-12 to GP-15 vehicle |
| #7276 | Keep guard slices; hold lane-extending slices |
| #7358, #7362 | Hold until D18; forecast parity goes with T9 |
| #7361 | Add T5a, T5c, T5d |
| #7543, #7545 | Keep; link T1b and T8b-1 |

## 7. Limits

- 143 bodies not read; relations rest on titles, so confidence is low on about 90 rows.
- I did not check linked PRs beyond those named in bodies, nor comments. Whether a defect still reproduces at head was not tested.
- No new label is needed.
