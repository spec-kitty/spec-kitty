---
doc_status: draft
updated: '2026-11-28'
---

# TR-packs-docs: triage summary

Slice: `spec-kitty/spec-kitty-open-packs` (78 issues) and `spec-kitty/doc-kitty` (143). Proposals only; nothing was written to GitHub. Rows are in `TR-packs-docs-triage.csv`.

## 1. Counts

Denominator 221.

| Relation | open-packs | doc-kitty |
|---|---|---|
| independent and still valid | 61 | 136 |
| informs a decision | 10 | 6 |
| stale or unclear | 5 | 0 |
| carries a plan step / defect the plan remediates | 1 (#239) | 0 |
| duplicate or overlap | 1 (#140) | 1 (#460) |
| conflicts, would be superseded | 0 | 0 |

| Proposed action | open-packs | doc-kitty |
|---|---|---|
| keep as is (3 with a plan link) | 69 | 139 |
| edit (2 with a plan link) | 8 | 3 |
| link | 1 | 0 |
| merge | 0 | 1 |
| hold, close | 0 | 0 |

Bodies read: all 78 of open-packs (13 in full, the rest the opening 1,100 characters), 32 of 143 for doc-kitty. The other 111 doc-kitty rows rest on title, labels and milestone; no comments were read.

## 2. The ten that matter most

1. **open-packs #239** (research content: one register path). The pack half of T4a/T4b and GP-30. Pack text says `research/source-register.csv`; the tree core pins declares the root path; the type's prose still credits a runtime `event_count` guard. Link to T4a, retitle, invest now.
2. **open-packs #294** (first release). Every pack-side step (T4b, T7a, T16b) ends in a pin bump, and core pins by commit. Add P2; add "a release core can pin after the split".
3. **open-packs #287** (follow the charter contract). Its pin policy (release tag, jar digest, tag commit) is a worked precedent for CG-3 and EG-3. Keep; link to T12b.
4. **open-packs #345** (align with pack-doctor, P1). Records "no service release until the mission lands" (R-w). The plan's CG-1 should read it. Keep.
5. **open-packs #343** (charter main fails the packs). Unreleased charter changes already break the packs: evidence for CG-2. Keep.
6. **open-packs #145** (generic mission type). First test of "built-in types on declared guards" (D27, T4b). Edit: guards as `guard/1` artefacts, no core table; start after P7 and P18.
7. **open-packs #180** (skeletons bound to steps). Part of the one-type-format work in T10a. Re-read against the substeps model.
8. **open-packs #326** (mutation testing per work package). Shape for D33: generic consumer directive, house rule in the internal pack. Link to T16b.
9. **doc-kitty #345 and #347** (Missions pages). A reader of committed `meta.json` and `status.json`. P10 must count it; T1b removes its source. Edit the file adapter to "snapshot, removed when T1b lands".
10. **doc-kitty #332** (active charter hub). Reads the compiled charter and config by file layout; should read the charter contract output so it survives T12c (D19, D39).

## 3. Conflicts and wasted work

No issue asks to extend or harden a mechanism the plan retires. Nearest: doc-kitty #347's file adapter (minimal fix only), and open-packs #223, whose answers feed core `meta.json` fields while T6a moves Mission authority out of `meta.json` (low confidence; closes-issues is intent, so likely fine). No linked pull requests were checked; the bodies name none for these.

## 4. Evidence the tracker holds that the assessment lacked

- **Core's pin lags the pack split.** #261: ".agents/skills/spec-kitty.tasks-packages/SKILL.md:276 still tells a harness to inspect `packs/built-in/agent_profiles/`. That path has not existed since the #198 split." #164 and #239 cite `packs/built-in/missions/mission-steps/...` in core's tree and `packs/foundation/missions/...` on open-packs main. T7a and T4b need "foundation pack pinned" (TA-8): the pin must move past the split first.
- **`built-in` holds no artifacts** (#190: "aggregates ... and holds no artifacts of its own"). Core pins `built-in`; the lifecycle (`packs/foundation/lifecycles/work-package.lifecycle.yaml`) and five guards live in `foundation` [read]. How core's fetch reaches foundation is a question for T7a's gate CH-0.
- **Guards in the pack are names, not logic.** `packs/foundation/guards/spec-kitty-pre-review.guard.yaml` carries `implemented_by: builtin:spec-kitty-pre-review`, `on_indeterminate: pass`. Supports the four guard classes (D27) and shows a house guard in the consumer tier [read].
- **Charter contract not near 1.0.** #345: "no `service-v*` release is cut until that mission lands" (R-w); #350, #346 to #349 are hard renames with no alias. Supports D42 and the plan's CG-1/CG-2 distances.
- **Two answers for one rule.** #348 deletes Python rules the charter now judges ("a Python copy can only drift from it"). The pattern the plan wants for T7b.
- **Readers of Mission files outside core.** doc-kitty #347: "A file adapter that reads `meta.json` and `status.json` ... 'snapshot, unverified'." It also asks core for `spec-kitty mission export --json`: a candidate for the Read API route.
- **Six duplicate ADR ids in core** (doc-kitty #356): an ADR cited by id alone can be the wrong record. Core docs still document the hidden `merge` stub (#368): an alias for T15.

## 5. Proposed additions (proposed, pending the architect's decision)

All in `spec-kitty/spec-kitty-open-packs` unless noted.

1. **"Foundation work-package lifecycle and guards: diff against core's four transition tables"**. What: compare `work-package.lifecycle.yaml` and the five guards with core's tables. Why: T7a reads them; P18 is the probe. Done when: the diff is recorded and gaps filed. Labels: pack, priority:P2. Milestone: none. Plan: T7a, P18, GP-24. Track NT. Not gated (D17).
2. **"Classify the guards: declarative, or a named core built-in"**. What: mark each of the five by guard class. Why: `builtin:` names carry no logic. Done when: each guard has a class and a note. Labels: pack, priority:P3. Plan: T4b, P7. Track NT. Gate: D27.
3. **"Declare commands per mission-type step"**. What: step files list the commands the step uses. Why: T4b removes the fixed command tuple in core. Done when: the three built-in types declare them and the pin bumps. Labels: pack, doctrine, priority:P2. Plan: T4b, GP-26. Track NT. Gate: D27.
4. **"Internal pack: rules for agents on the test suite"**. What: author the replacement rules (blast radius, no whole-repo run, red classification). Why: D33 moves them out of core prose. Done when: AC-35, AC-36 hold on the pin. Labels: pack, priority:P3. Plan: T16b. Track D. Gate: D33.
5. **doc-kitty: "Read Mission state from the export, not committed files"**. What: make the contract adapter the default. Why: T1b stops committing `status.json`. Done when: no build reads `status.json`. Labels: priority:P2. Milestone: none. Plan: P10, T1b, TA-1. Track NT. Gate: P10 names readers.

New labels: none.

## 6. Epics

- open-packs #294: widen to "a release core can pin"; set P2.
- open-packs #190: add the pin-lag check (core's fetched tree vs split) as a done-when.
- open-packs #207: note that T4b may touch the step prompts it batches.
- doc-kitty #345: re-scope its file adapter as above.
- doc-kitty #354: no change; its conformance report is adjacent to Wayfinder (R11), not forced into it.

## 7. Limits

No comments, linked pull requests or sub-issue trees were read. 111 doc-kitty rows rest on titles; "independent" for them is a default, not a finding. I did not run P7, P18 or any pack validator. The open-packs checkout at `f9a55751` was read for the lifecycle and guard files only. "Wayfinder" appears in no doc-kitty body; relations to it are my reading of titles and bodies.
