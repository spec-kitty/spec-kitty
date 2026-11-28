---
doc_status: draft
updated: '2026-11-28'
---

# Tracker triage TR-core-cli: summary

Proposals only. Nothing was written to GitHub. Slice: 84 open issues of spec-kitty/spec-kitty (CLI, orchestrator, upgrade, onboarding, kernel). Rows: `TR-core-cli-triage.csv`.

## 1. Counts (denominator 84)

| Relation to the plan | n | | Proposed action | n |
|---|---|---|---|---|
| independent and still valid | 28 | | keep as is | 30 |
| would be superseded | 19 | | link to a step or epic | 21 |
| defect the plan remediates | 17 | | hold | 18 |
| informs a decision | 7 | | edit | 13 |
| stale or unclear | 5 | | merge | 2 |
| carries a plan step | 4 | | split | 1 |
| conflicts with the plan's direction | 3 | | close now / close as superseded | 0 now; 17 named "close when step lands" in notes |
| duplicate or overlap | 1 | | | |

Invest now: yes 30, minimal fix only 22, no 27, epic 5. Bodies read: 24 of 84 (all five epics, all P1 that touch a mechanism, the orchestrator and upgrade defects). The other 60 are judged on title, labels and milestone, marked in the `body_read` column; 17 of those have confidence "low".

## 2. The ten issues that matter most

1. **#7407** (orchestrator transitions through the CLI's service functions). It is T5c/T5d: the CLI runs about 40 gates, the API one. Link and retitle with plan ids; sequence after PR #7490.
2. **#5231** (epic, orchestrator API contract). Re-scope around the door table (GP-20, S-16) and D11; add children for T5b and the D11 ruling.
3. **#6300** (decision verify says clean on a diverged ledger). A second store (`decisions/index.json`) beside the log; T6b makes it a view. Minimal fix now: exit non-zero.
4. **#7728** (tracked ledger row for a clone-local effect). Real, user-visible, one-line fix; the partitioned ledger lives until T14. Fix now.
5. **#7782** (nag for pending clone-local migrations). Hardens what AC-14 and T14 retire, and the cause of #7728. Hold.
6. **#6152** (route remaining entry points through the declaration-first entry). It is T2; Increment 2 (capability-scoped write handle) would add a mechanism. Link to T2 and check Increment 2 against AC-06.
7. **#3859** (--agent vs --actor). Resolved by D28 (principal and agent), not by a rename. Fold into T19a.
8. **#637** (checklist state as CLI-owned structured data, P1). Would add a store beside the ledger, against R25. Hold and re-scope.
9. **#7833** (commands leave their writes uncommitted, P1). Survives the plan because planning artefacts stay tracked. Invest now; the T17 driver should assert a clean `git status` after each operation.
10. **#4414** (setup epic). Its Team Kitty half targets surfaces removed in #6164. Rescope to the local path.

## 3. Conflicts and work that would be wasted

- **Conflict**: #637 (second store), #7782 and #7851 (clone-local migration machinery, AC-14, T14).
- **Redistribution against R18**: #3887 (split doctor.py; the plan deletes repair modes instead).
- **Wasted if done now**: #2340 items 1, 2 and 5 (polish the second claim path T5c removes); #5737 ports and presenter before T5c names the operations; #5070 worktree inference, #3443 and #6143 (owned checkout and lane layout T11 removes); #7449, #7843, #7496, #5321, #3985, #4044 (migration registry and `migrate` family, T14).
- **Linked pull requests**: only #7407 names one (PR #7490, which rewrites the shared transition path); no issue in the slice has a closing PR open. I did not read PR bodies.

## 4. Evidence the tracker holds that the assessment did not have

- **#6299**: "orchestrator-api verbs report mission_type '' on a coord Mission", nine verbs, from reading `meta.json` in a status-only directory. A live case of two stores for one fact (GP-22 fails today), and the architectural gate misses it by a named exclusion.
- **#6300**: "`decision verify` prints clean ... when index and event log disagree". A measured dual-store divergence with a SIGKILL reproducer, confirming the `decisions.events.jsonl` and index finding.
- **#7728**: "every clone auto-commits a new ledger row". Direct evidence for AC-14 and for the cost of the ledger partitions that T14 deletes.
- **#7830**: "two rollbacks share no information", leaving a scaffold whose `target_branch` does not exist. Evidence that create-time topology and branch minting breed compensating rollbacks (supports T9/T11).
- **#4937**: "refused transitions exit 0" (rc4; re-check on rc9). Confirms GP-20: the verdict differs between doors.
- **#5011 and #3481**: two corpora and two definitions for one rule. Confirms the T2 pattern (34 restatements).
- **#7163**: "cited commit absent after squash". Supports D35 (witness persisted and re-verified) and D18.
- **#1801 and #4414** still cite Zeitgeist and sync; they contradict the repository's own statement that hosted surfaces left core in #6164.

## 5. Proposed additions (proposed, pending the architect's decision)

I could not search the whole tracker; each addition first needs a check for an existing ticket outside this slice.

| Title | What / why / done-when | Labels, priority, milestone | Plan ids, track |
|---|---|---|---|
| Orchestrator landing verb calls the one landing executor | what: `consolidate-mission` uses the command's executor. why: second executor without lock or rollback. done: GP-20 door table row green | domain:orchestrator, reliability, P1, CLI 4.x stable | T5a, N |
| Alias for the old landing verb name, with end | what: `merge-mission` answers again with a notice. why: both known clients call it. done: both clients land; end at T15 | domain:orchestrator, P2, CLI 4.x stable; gated by D11 | T5b, NT |
| One Mission value and one resolver | what: umbrella for #6152, #4745, #3481, #5011, #7166. why: about 22 resolvers. done: GP-31, GP-32 byte-identical JSON | domain:cli, tech-debt, P2 | T2, N |
| Door-parity scenario S-16 through the T17 driver | what: each refusal through CLI, generated command and API. why: #4937, #7251, #5642. done: same code three times | domain:cli, P2 | T17, GP-20, N |
| Last release with `consolidate`, tagged and dated | what/why/done per T21. | P2, 4.x Work; gated by D25 | T21, D |
| 3.2.x stepping stone release | per T22 | P2; gated by D9 | T22, D |
| Tool rows as data | per T13 and P3 | domain:skills, P2; gated by D10 | T13, D |
| Decide the 4.0.0 release cut | the D42 ruling, with a stop rule | P1, 4.0.0 release scope | D42 |

## 6. Epics

- #5231: re-scope as in section 2. #4414: rescope to local setup; close hosted children. #4793: delete residue, no aliases. #1801: re-anchor evidence children on events (T6a), drop hosted wording. #5122: unchanged.
- Parent epics outside my slice that my children point at: #3347 (upgrade atomicity), whose scope shrinks at T14, and #7361 (entry-point parity), which is T5.

## 7. Limits

- 60 issues judged without a body; 17 low-confidence rows. Several defects were filed against rc4 to rc8 and may be fixed; I did not run anything.
- I did not read comments, linked PR bodies, or issues outside the slice, so duplicates elsewhere are unchecked.
- Labels: no new label is needed. Native type and the `triage:*` labels suffice.
