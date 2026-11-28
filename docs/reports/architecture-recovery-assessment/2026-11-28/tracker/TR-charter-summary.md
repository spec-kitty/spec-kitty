---
doc_status: draft
updated: '2026-11-28'
---

# Triage of the Charter tracker (TR-charter)

Proposals only. Nothing was written to GitHub. Slice: 106 open issues of `spec-kitty/spec-kitty-charter`. Row file: `TR-charter-triage.csv`. This repository's rules are `docs/development/issue-tracker.md` there (fold nits; core work is parked, not filed; follow-ups expire after 21 days).

## 1. Counts

Bodies read: 67 of 106 (the rest: title, labels, milestone and parent; marked in the CSV).

| Relation | n | | Proposed action | n |
|---|---|---|---|---|
| independent and still valid | 72 | | keep as is | 77 |
| carries a plan step | 22 | | edit | 15 |
| duplicate or overlap | 4 | | link to a plan step or epic | 7 |
| stale or unclear | 4 | | hold | 4 |
| informs a decision | 3 | | split | 2 |
| would be superseded | 1 | | merge | 1 |
| defect the plan remediates, conflicts | 0 | | close now, close as superseded | 0 |


## 2. Readiness gate CG-1 to CG-11 against the tracker

| Item | Carried by | State |
|---|---|---|
| CG-1 release on a stable line | #468 (slice D), #45, #196 | carried; rc.4 and the 12 breaking changes have no issue |
| CG-2 contract 1.0.0 | #128; before-1.0 questions #127, #130, #133 | carried |
| CG-4 launcher, fail closed | #70, #73, #349 | carried; the core launch policy is core's |
| CG-5 client, proxy, shadow | #13, #14 (shadow optional), #73 | carried; the client is built in core |
| CG-6 scenario set green per operation | #15, #68; gate in #69 | carried; per-operation run not a ticket |
| CG-7 authority direction | none | **no issue** |
| CG-8 ids, versions, digests pinned in the activation file | #158 gives the service half | **no issue** for the file |
| CG-9 aggregated mission-type read | #434 and #164 (schema prerequisites) | **no issue** for the read (work-breakdown item 13, unfiled) |
| CG-10 start-up and offline | #70 (not in its criteria) | **no issue** |

Check on a plan fact: the contract carries `MissionType` and `MissionStep` but no lifecycle or guard schema, and `mission-type.schema.json` has no step transitions or guards (#434). The lifecycle and guard kinds exist as pack content (#354), not as a contract read.

## 3. Where the plan's order agrees or disagrees with the repository's

| Point | Plan | Repository | Verdict |
|---|---|---|---|
| Python charter removed after GA (T12c) | after GA unless D42 | milestone Post-cutover, after "4.0 GA (contract adopted)" | agrees |
| Gate for a switch | Charter scenarios (CG-6) | ADR-0059 D1, same | agrees |
| Shadow | a readiness item (CG-5), TA-12 | optional, diagnostics only (#14, P3) | **disagrees**; edit the plan row |
| Core reads lifecycle and guards (T7a, T4b) | Now, tracks NT | #338 to #342 Post-cutover P3, parked under #361 | **disagrees** on timing; the repository reads core changes as incorporation work |

## 4. The ten issues that matter most

1. **#338** (T7a): core reads the lifecycle from the pack. Link to T7a, file the core issue, propose P2. It names the open point for D38: lane names mirror `spec_kitty_events.status.Lane`.
2. **#342** (T4b, T10a): 172 hardcoded `software-dev` places, the architect's example. Link; drop its dependency on #336.
3. **#339** (T4b): retire `GateBinding`. Link; split off the add-only enhancements (need #434).
4. **#340** (T4b, D27): split the `builtin:` runner from the executable-asset sandbox, which no shipped guard needs.
5. **#434**: the mission-type schema has no step transitions or guards. T4b depends on it, which the plan does not say.
6. **#452** (T12b): core's synthesized project pack cannot be registered. Keep P1, move to 4.x cutover, minimal fix in core (emit the canonical shape, no translation).
7. **#128** (CG-2): add to its evidence list the authority direction (D39) and CG-9.
8. **#70** (CG-4, CG-10, P17): add measured start-up and agent-environment fetch to its criteria.
9. **#361**: split the epic (section 7).
10. **#76 and #74**: merge; rescope to per-operation removal (T12c).

## 5. Conflicts with the plan's direction

- **#14** (shadow optional) against plan CG-5.
- **#74** asks for a switch "reversible to Python until stage 4": contradicts #69, ADR-0010/0011 and the plan's per-operation switch.
- **#336** edits Python offering code that T12c deletes (hold, do it at the seam).

## 6. Evidence the tracker holds that the assessment did not have

- #452: "the service refused to register this repo's project pack" (usability run 2026-11-09). A new readiness item: core's own packs register (CG-12).
- #434: "`mission-type.schema.json` has no step transitions, submachine, guards or action points yet." T4b needs more than a pin bump.
- #341: "an issue on spec-kitty-events for generic step events (the notes' E4, not yet filed)." T6b has an unfiled Events half.
- #338: "agreement with spec-kitty-events on who owns the lane names." Bears on D36 and D38.
- #69: "The conformance corpus, the observation period and the shadow comparison are not gates." Confirms RES-03.
- #70 and ADR-0011: cold JVM start 1 to 2 s, native image an open question: CG-10 and P17 have no answer yet.
- Expiry: #530, #531, #596, #657, #675, #676, #679 carry `follow-up` with no milestone and expire under Rule 3.

## 7. Proposed additions (all "proposed, pending the architect's decision")

| Title | Body (what, why, done-when) | Labels, priority, milestone | Plan ids, track |
|---|---|---|---|
| Contract set: mission-type read with embedded lifecycle and guards | Add the read (work-breakdown item 13). T10b needs it; no ticket exists. Done: operation, `@contract` scenarios, example packs. Gated by D38 and the T10 ruling. | area:contract, P2, 4.x cutover | CG-9, T10b; C |
| Activation file pins pack ids, versions and digests; a mismatch refuses | What: file records digests from #158. Why: CG-8; the lock (TA-9) reuses it. Done: refusal code and scenario. Gated by D39. | area:service, P2, 4.x cutover | CG-8, T12c; C |
| ADR: authority between the tracked activation file and the service | ADR-0033 says the file; ADR-0020 D5 says the service. One record. Done: ADR plus an amendment of the other. | none, P1, 4.x cutover | CG-7, D39; C |
| Measure start-up, native fetch and offline use where agents run | What: time cold start and one read in each agent environment. Why: CG-10, P17. Done: figures in `docs/architecture/service-lifecycle.md`. | area:service, P2, 4.x cutover | CG-10, P17; C |
| Core: read lifecycle and guard artefacts from the pack (spec-kitty/spec-kitty) | The core half of #338 to #340, in core's tracker. | Task, P2, 4.0.0 | T7a, T4b, P18; NT |

## 8. Epics

- **#361**: split in three (pack lifecycle and guards; glossary; cutover steps back under #69).
- **#6**: rewrite the exit; 9 of 19 done.
- **#69**: add children or links for CG-7, CG-8, CG-10.

## 9. Limits

- 39 bodies not read (rows say so); services and release assets not run; core-side tickets are outside this slice.
- The plan's "T4b needs an open-packs pin" may be settled by pack content I did not read.

