---
doc_status: draft
updated: '2026-11-28'
---

# TR-core-other-1: triage summary

Slice: 103 open issues of `spec-kitty/spec-kitty` with no domain label (older half). Proposals only; nothing was written to GitHub. Rows are in `TR-core-other-1-triage.csv`.

## 1. Counts (denominator 103)

| Relation to the plan | n |
|---|---|
| independent and still valid | 38 |
| informs a decision | 25 |
| conflicts with the plan's direction | 9 |
| defect the plan remediates | 8 |
| carries a plan step | 7 |
| would be superseded (if a step lands) | 7 |
| stale or unclear | 5 |
| duplicate or overlap | 4 |

| Proposed action | n |
|---|---|
| keep as is | 37 |
| edit | 23 |
| link to a plan step or epic | 22 |
| hold | 15 |
| merge into another issue | 6 |
| split, close now, close as superseded | 0 (superseded closes are named inside hold rows, to apply only when the step lands) |

Invest now: no 70; yes or minimal fix 33. Track: none 38, D 22, N 19, NT 13, E 10, C 1.

Bodies: I read 84 of 103 through the GitHub API. About 60 of those were read in their first 600 to 1,100 characters only. 19 rows rest on title, labels and parent (marked `no` in the CSV, confidence low). I found no open pull request tied to an issue of the slice that the plan would waste (the only hit, PR #19 on #1928, is a Sonar configuration change).

## 2. The ten issues that matter most

1. **#2093** WP-metadata authority split (P1). It is T1b and GP-23 in the tracker's own words. Make it the home of T1b; retitle as work, not a question.
2. **#2644** Re-finalizing leaves stale `WPCreated`. The ledger says zero WPs while `agent tasks status` shows the new graph. Link to T6b and add a task-graph revision event; a minimal fix is justified now.
3. **#4034** The documentation mission cannot pass `generate` with `gap_filling`. Same defect as the research Mission in T4a. Link T4a/T4b/P7; raise to P1; add a milestone.
4. **#4017** The only boundary test of GP-01 fails 21 of 40 parameters in CI. Raise to P1; absorbs #3343.
5. **#2330** Python/pytest layout hard-coded in `accept`. It is the architect's example of mission-specific code in the CLI. Link T4b; minimal language-neutral fix now.
6. **#3975** The decision-log wrapper falls back to a `NullEmitter` and drops events silently. Fix as a fail-closed rule (EG-4, GP-21); small.
7. **#4122** Claude Desktop sandbox (writes confined, hosts allow-listed). It should shape P17 and EG-6 before any native service is launched per worktree.
8. **#2322** Retire 87 pre-3.0 migration modules. It is the unblocked half of T14 once D9 is answered; add `triage:needs-decision`.
9. **#1149 / #2839 / #4089** The 'all blockers in one pass, without writing' report. Merge into #1149 and build it on the operation after T5d, not on the CLI layer.
10. **#3895** Artifact lifecycle registry (epic). Align its authority classes with R25's four categories; link T1b and T16a.

## 3. Conflicts and wasted work

- **#425, #428** (P1) put lane assignments and checklist state into canonical JSON: a second operational store (R25). Rescope #425 to intent; hold #428 until D1/D8, because migrating now means migrating twice at T11.
- **#1740, #1741, #1745, #1746** (Mission Clarity Layer): a committed card with `lifecycle_stage` and `wp_summary`, rewritten at every gate. It is the churn T1b removes. Keep the intent half (#1739); make the card an on-demand projection.
- **#2321** wires a separate governance-evidence log for overrides; T6b makes the override a ledger event. Hold.
- **#591** asks to pin `mission_number`; D31 proposes retiring it. Hold.
- **#892, #893** add coded renderers for one more tool; D10 asks whether tools are data rows. Hold until D10.
- **#1271** is a repository-specific gate coded in the CLI. Make it a declared guard or an internal-pack directive.
- **Wasted debt work:** #1928, #1932, #2675, #2844, #3438, #3864 pay down lint, type or Windows portability debt in code and tests that T1, T11, T12c and T20 delete. Add a rule to exclude those sets.
- **#4027** is labelled `taken-by-human` and concerns a migration T14 may retire; tell the owner.

## 4. Evidence the tracker holds that the assessment did not have

- **#3100**: "331 mission directories, 8,348 files (~162 MB)" in the active tree. A measured cost for D8 and T11.
- **#2973**: a coordination abort "performs a surgical truncate rollback of the event log (erasing its own writes)". Evidence for GP-21 and for removing the Python appenders.
- **#3356**: the governance-contract test passes because "the test fixture is calibrated just under the character budget"; the real payload is about 65,000 characters. A concrete case for R21: a passing test that proves nothing at real scale.
- **#4110**: annotation rows account for "938 of 1,401 `UNKNOWN_SHAPE` findings (67%)"; "same defect #1426 fixed ... one family earlier". It confirms the several-envelopes finding behind T6b.
- **#4042**: `charter status` reports staleness "from a retired comparison". A remnant still active in the code.
- **#3652**: `upgrade` from `$HOME` "replaced SKILL.md files" under `~/.claude/skills/`. A destructive case for GP-15; the cause is that `.kittify` is both the user-global root and the project marker (also #2904).
- **#4122**: Claude Desktop confines writes to attached folders and allow-lists hosts; Windows is unsandboxed. Not in P17's wording.
- **#3154** claims 174 `TEAMSPACE` hits; `grep -rI TEAMSPACE src` gives 9.

## 5. Proposed additions (proposed, pending the architect's decision)

1. **fix: task-graph revision supersedes earlier work-package definitions** (#2644). What: a re-finalize emits a supersede event or is refused. Why: two views of one state. Done when: ledger and `agent tasks status` agree after a revise. Labels: reliability, domain:status. P1, CLI 4.x stable. Carries T6b, GP-22. Track E. Gated by D35/D38.
2. **fix: documentation `generate` guard accepts every declared iteration mode**. What: restate the guard on artefacts. Why: #4034. Done when: a `gap_filling` Mission reaches done by documented commands. Labels: workflow. P1, CLI 4.x stable. Carries T4a/P7, GP-25. Track N. No gating decision.
3. **chore: source of the per-PR e2e test of GP-01 passes in CI** (#4017 rewritten). Done when: 40 of 40 pass. P1. Carries T18, GP-01. Track N.
4. **design: Mission-level lifecycle events (abandon, reopen, discard)** merging #668, #3969, #4169. Done when: one design inside T6a, no new store. P2. Carries T6a. Track D. Gated by D5/D38.
5. **test: boundary test for charter context at real payload size** (#3356). Carries T18, GP-34. Track N. P1.

## 6. Epics

- **#1746** Mission Clarity Layer: re-scope to intent; card becomes a projection; re-plan after T11.
- **#3895** Artifact lifecycle registry: re-scope to R25's four categories; becomes the home of T1b.
- **#1868** Canonical seams: add T2, T3 and the T16a register as children.
- **#1928, #1932** (debt): add the exclusion of deletion sets.
- **#3864** (Windows): sequence after T17/T20; fix drivers and fixtures.
- **#849** (analyze): keep; declare its new gates as pack guards.

## 7. Limits

- About 60 bodies were read only in part; later sections and the comments (most issues have 2 to 12) were not read. Linked pull requests were checked through cross-references only.
- I did not verify claims about code at head except one `grep` (#3154) and the `SPEC_KITTY_ORIGIN_CHECK` seam (#1152).
- Priority changes follow the tracker's meaning of P1 to P3; I did not use P0.
- New labels: none needed. `triage:needs-decision`, `triage:repro-needed`, `triage:stale`, `windows` and `reliability` already exist.
