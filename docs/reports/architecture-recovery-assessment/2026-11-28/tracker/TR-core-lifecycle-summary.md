---
doc_status: draft
updated: '2026-11-28'
---

# TR-core-lifecycle: triage summary

Proposals only; nothing was written to the tracker. Slice: `slices/core-lifecycle-events.csv`, 148 issues. Rows: `TR-core-lifecycle-triage.csv`.

## 1. Counts

Bodies read: 13 of 148 (#6608, #6117, #3893, #4906, #6195, #6400, #3531, #7827, #4983, #7644, #2819, #5941, #6412). The other 135 rows rest on title, labels, milestone and parent; each row says "no". Confidence on those is mostly low or medium. Many P1 issues I did not open (#5099, #5456, #5327, #5764, #5471, #4963, #4898, #5670, #5528, #5527, #6518); their rows say so.

| Relation to the plan | n of 148 |
|---|---|
| would be superseded | 37 |
| carries a plan step | 29 |
| independent and still valid | 26 |
| informs a decision | 22 |
| defect the plan remediates | 21 |
| conflicts with the plan direction | 8 |
| duplicate or overlap | 4 |
| stale or unclear | 1 |

| Proposed action | n of 148 |
|---|---|
| link to a step or epic | 56 |
| hold | 43 |
| keep as is | 28 |
| edit, retitle or rescope | 12 |
| merge into another issue | 9 |
| close now | 0 |
| close as superseded when the step lands | listed inside the 43 holds |

No issue is proposed for closing today; nothing is obsolete before the architect approves T11, T10a or T14.

## 2. The ten that matter most

1. **#6608** (epic, event-native core, 13/16 children done). Its target is T8b-1: one writer, no Python appender. Keep; rescope its done-when to T8b-1 and T6b.
2. **#6117** (Mission Write API epic). Intended architecture (R22). Rescope to T8a and T8b-1; steps 7 to 9 (accept, consolidate in Java, native front door) wait for D25 and T11, or consolidate is ported before it is judged.
3. **#6195** (lane-transition cut-over). Make it `blocked_by` T5c and T5d, or a bound writer judges by older rules (PLAN-F2). Its "same stdout and error codes" clause conflicts with R7 and T19a.
4. **#4983** (custom types lack the lifecycle). The plan's central example: one path for built-in and custom types (GP-29, GP-25). Link to T4b and T10a; use its acceptance test as the boundary test.
5. **#4906** (accept requires the software-dev triple). Hardcoded type literal: `resolve_configured_artifact_name(..., mission_type="software-dev")`. Minimal fix now (pass the type); T4b deletes the mechanism.
6. **#6400** (actor recorded two ways, profile null). This is T19a/GP-23. Retitle; proceed on the D28 default.
7. **#6412** (decision envelopes). Hardens `decisions.events.jsonl`, which T6b removes. Hold and retarget.
8. **#7644** (orchestrator-api `--to planned` keeps the claim). Two doors, two behaviours. PR #7797 is in review: let it land, then record the single-authority follow-up under T5c.
9. **#2819** (replay parity, `materialize --verify`). Carries P13 and gives R25 its guard. Small, independent; invest now.
10. **#3893** (event-log integrity epic, 38/54 done). Same intent as the plan. Make T1b and T8b-1 children; close when T8b-2 lands.

## 3. Conflicts and wasted work

- **Conflicts:** #2788 (lanes write-scope projection) and #3421 (new verb on the placement seam) extend what T11 removes; #5975 hardens the Python Mission write gate that T6a and T8b-1 retire; #6412 as above; #6528, #6529, #6530, #6531 extend the Python activation ledger and its export rules, which are "equivalence rows against Python answers" (PLAN-F12) before D39 is ruled.
- **Would be wasted if started:** #7821 (a new withdraw-from-review edge) must be a lifecycle-artefact edge (T7a), not an entry in `wp_state.py`. #5629 (split of `tasks_move_task.py`) would be redone when T5c and T5d move the guards. #6523 vendors a charter client bundle "0.1.0"; the charter contract is `0.2.0-SNAPSHOT` with breaking changes planned.
- **In flight:** PR #7797 (closes #7644, #5818) is open; PR #5902 for #3531 is listed closed. I did not read either diff. About 43 issues about lanes, worktrees, topology, coordination and the placement seam sit under T11; none is closed, all are "hold" with a lifting condition.

## 4. Evidence the tracker holds

- #3531: "status.json materializes to all zeros against a schema 5.0.0 event log": two envelopes in one stream, silent zeros. Confirms T6b (one envelope, one stream) and GP-21.
- #6400: "Status events record the actor two ways ... profile is null on every event". Confirms GP-23, EG-9; it names the risk that independence gates misread a bare-string actor, which is T19b.
- #4906: documentation and research Missions "can never be accepted". Confirms hardcoded type conditionals; weakens any claim that the four built-in types run end to end (GP-25).
- #5941: a blocking audit gate in a custom Mission cannot be answered; "no command sets mission_owner_id". A custom type fails where a built-in runs (GP-29); wedge state lives in the run cursor (T10a).
- #5456: "next blocks in-flight missions forever after an in-place CLI upgrade changes their template". Direct evidence for the type lock (TA-9, T10a).
- #7644: the same transition releases a claim through `move-task` and not through `orchestrator-api`. Confirms the control-surface finding S1 class; the issue itself asks for one authority.
- #6117, #6608: the Java writer is meant to leave "zero in-process appenders" (matches T8b-1); no issue holds the D37 or D41 request, and none records the `core-pin.json` move (EG-5).

## 5. Proposed additions (proposed, pending the architect's decision)

1. **Retire the Python appenders: bind the write service** (T8b-1). What: bind the launcher in the status path; delete appenders. Why: ends two writers. Done when: GP-21, GP-22 and S-28 green; empty allowlist. Labels: epic child of #6608, domain:status, priority:P1, milestone 4.0.0 release scope. Track E. Gated by D37, D41 and EG-1 to EG-7.
2. **Request: hold `mission-write` below 1.0.0 (D37)**. What: a message to spec-kitty-events. Why: contract freezes in the old shape. Done when: acknowledged. Owner repo: spec-kitty-events (file there; link here). Track E.
3. **Stop committing `status.json`; end the frontmatter mirror** (T1b). What/why/done: GP-23, AC-29, after P10 and 12 readers repointed (#5532). Labels: domain:status, priority:P2. Track NT. Gated by P10.
4. **One claim sequence** (T5c). What: single claim and implement path for `implement`, `agent action implement`, `orchestrator-api` (extends #5735). Done when: GP-20, GP-03, GP-04. Labels: priority:P1, domain:cli. Track N.
5. **Guards beside the Python tables, then delete** (T4b). Done when: GP-25, 26, 29; tables gone. Gated by D27, OP pin, TA-3. Track NT.
6. **Core reads the lifecycle from the pack artefact** (T7a). Done when: GP-24, AC-31; `wp_state.py` table gone. Gated by D38, P18. Track NT.
7. **Type lock written at `create`** (T10a). Done when: GP-29, #5456 cannot recur. Gated by D27, TA-9.


## 6. Epics

- #6608: rescope as above; child of #3893 stays.
- #6117: rescope; split steps 7 to 9 into a later epic that waits for D25 and T11.
- #3893: make T1b and T8b-1 its children; close after T8b-2.
- #2400 (metadata and profile authority): link T19a and D28.
- #5797 (advance-mode wedge cluster): retire with T10a; keep until then, because its children (#5853, #5855, #5941, #5970) are live wedges.
- #6518 (activation alignment): rescope to T12b; add D39, CG-1, CG-2 as blockers.

## 7. Limits

I did not read 135 bodies, linked pull requests, or comment threads. I did not check whether holds listed under T11 contain a user-facing defect that hurts today; only five are marked "minimal fix only". Plan decision texts were taken from the plan, not from `09`. No tracker label or milestone was verified live.

No new labels are needed.
