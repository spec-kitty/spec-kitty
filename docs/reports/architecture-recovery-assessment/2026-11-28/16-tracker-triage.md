---
doc_status: draft
updated: '2026-11-28'
---

# 16. Triage of the issue trackers against the revised plan

Consolidator K9, profile `planner-priti`. Proposals only: nothing was written to GitHub, no ticket was created, nothing is scheduled. The architect decides.

Inputs: ten triage tables and two deepening passes under `tracker/`, over 1,307 open issues indexed on 2026-11-28. Rows: `16-tracker-triage.csv`; additions: `16-proposed-additions.csv`. Tags: [gh] I read the issue or comment through `gh api` (GET) on 2026-11-29; [read] a file at head; [relayed] from a triager, not opened by me.

## 1. Conclusion

1. **The tracker holds operator rulings that the plan did not have, and four of them change the plan.** They are recorded in `15`, Amendment 1.
   - Core's pack pins are frozen until the charter service is integrated, and core's charter loader is not to be aligned with the new pack shapes before that. T7a and T4b move behind the charter cutover unless the architect grants a narrow exception.
   - The activation switch is a 4.0 deliverable and "a delay of 4.0 GA is preferred over shipping a half-finished activation surface" (core #6518, 2026-10-20). The charter service is "in 4.0.0 GA scope" (core #6915, 2026-10-31). The plan assumed the switch follows general availability. D42 is restated.
   - Authority for activation is ruled: core's file until the 1.0.0 remote cutover, the service after it. D39's default said the opposite for the second half.
   - "Consolidate is a must; if core needs a hotfix, it is to be done" (core #7881, 2026-11-25). The plan's advice to start no fixes on consolidation residuals is narrowed.
2. **After the amendment, fifteen steps are startable tomorrow**: ten in track N, five in NT, and every probe (`15`, Amendment 1).
3. **About half of the tracker is independent of the plan** (610 of 1,307). 226 issues are proposed for a hold, 192 for a link, 158 for an edit. No issue is proposed for closing now.
4. **Nine gate items of the two services have no ticket** (section 4). Forty-two additions are proposed, each pending the architect's decision.
5. **505 of 1,307 rows rest on a title, labels and a milestone.** They are marked, and none of them is a proposal to close.

## 2. Totals

Columns: core is `spec-kitty`; EV `spec-kitty-events`; CH `spec-kitty-charter`; OP `spec-kitty-open-packs`; DK `doc-kitty`.

| | core | EV | CH | OP | DK | all |
|---|---|---|---|---|---|---|
| Issues | 906 | 74 | 106 | 78 | 143 | 1,307 |
| Body read (in full or its opening) | 551 | 74 | 67 | 78 | 32 | 802 |
| Title, labels, milestone only | 355 | 0 | 39 | 0 | 111 | 505 |

| Relation to the plan | core | EV | CH | OP | DK | all |
|---|---|---|---|---|---|---|
| independent and still valid | 309 | 32 | 72 | 61 | 136 | 610 |
| would be superseded | 171 | 4 | 1 | 0 | 0 | 176 |
| informs a decision | 127 | 10 | 3 | 10 | 6 | 156 |
| carries a plan step | 81 | 10 | 22 | 1 | 0 | 114 |
| defect the plan remediates | 102 | 5 | 0 | 0 | 0 | 107 |
| conflicts with the plan's direction | 57 | 7 | 0 | 0 | 0 | 64 |
| duplicate or overlap | 33 | 2 | 4 | 1 | 1 | 41 |
| stale or unclear | 26 | 4 | 4 | 5 | 0 | 39 |

| Proposed action | core | EV | CH | OP | DK | all |
|---|---|---|---|---|---|---|
| keep as is | 376 | 29 | 78 | 69 | 139 | 691 |
| hold | 204 | 18 | 4 | 0 | 0 | 226 |
| link to a plan step or epic | 171 | 12 | 7 | 2 | 0 | 192 |
| edit | 120 | 14 | 14 | 7 | 3 | 158 |
| merge into another issue | 29 | 1 | 1 | 0 | 1 | 32 |
| split | 5 | 0 | 2 | 0 | 0 | 7 |
| close as superseded when the step lands | 1 | 0 | 0 | 0 | 0 | 1 |
| close now | 0 | 0 | 0 | 0 | 0 | 0 |

Confidence, of 1,307: high 241, medium 719, low 347 (329 of the low rows are core's). Invest now: yes 496, minimal fix only 179, no 521, not applicable 111. Track: none 603, N 199, E 153, C 148, NT 102, D 97, mixed 5.

The two deepening passes replace 201 first-pass rows (47 changed, 154 confirmed). I overrode 20 rows after reading the issue; each carries "K9, verified in the issue" and its source column says so. One "close when the step lands" that rested on a title became a hold. 8 merges and 75 holds rest on a title; the merges say "read both bodies before merging". Triagers read comment threads on seven issues; I read them on 39.

## 3. What the tracker says about the plan

### 3.1 Contradicts

| Plan item | The tracker shows | What it changes |
|---|---|---|
| T7a, T4b in track NT ("none needs a service beyond what core pins today"); CH-0; TA-8 | Core #7610 [gh], standing operator ruling of 2026-11-18: "core's charter evaluation and activation code is **not** to be aligned with the new open-packs structure or contracts"; "Pins stay frozen until the cutover". Core #6987 and #7610 [gh], 2026-11-25: "There will not be a built-in pack bump in core until the charter-service is integrated." Core 4.0.0rc9 cannot load the newer descriptor (#6987, 2026-11-18). The pinned `packs/built-in` has no `lifecycles` or `guards` folder [read] | T7a and T4b move to track C (`15`, Amendment 1) |
| T4b needs "an open-packs pin" | CH #434 [gh]: "`mission-type.schema.json` has no step transitions, submachine, guards or action points yet." Post-cutover | step guards have no schema home; only the five work-package guards exist |
| T7a, T4b, T10a as work for now | CH #338 to #342 [gh]: P3, Post-cutover, parked on 2026-11-11 "(operator decision: park, don't close)" | the Charter repository's order is a decision, not an accident |
| D42, D6: "T12c is therefore after general availability unless the architect overrides" | Core #6518 [gh]: "switching to the charter surface is a main 4.0 deliverable ... A delay of 4.0 GA is preferred over shipping a half-finished activation surface." Core ADR `2026-10-16-1`, Amendment 2026-10-20 [read]: "The post-GA timing of the activation rework is superseded." Core #6915 [gh], decision 3 of 2026-10-31: "GA can't proceed until it is fully wired up: released, launched by core, and called through the client and routing proxy." | ruled in core; Charter's later record points the other way (3.3). D42 is a reconciliation, not a free choice among three cuts |
| D39 default: the tracked file says what is in force | the same amendment [read] and core #6519 [gh]: "after the remote cutover (contract 1.0.0) the charter service is authoritative for activation; core's file is the mapped local copy" | ruled for core. Open: the two Charter records, and CG-8 |
| Section 5: start no "fixes to consolidation residuals" | Core #7881 [gh]: "Operator ruling (2026-11-25): consolidate is a must; if core needs a hotfix, it is to be done." Core #7766 [gh]: held at P1 by rulings of 2026-11-20 | blocking and integrity defects are fixed now; new gate axes stay held |
| CG-5, T12b, TA-12: a shadow per operation | CH #14 [gh], operator decision of 2026-11-12: "No shadow comparison, observation period or conformance corpus gates a switch." | the shadow is optional |
| T5d, T11, R23: accept and landing stay in core; `consolidate` is retired | Core #6117 [gh], operator ruling of 2026-10-26: the write-core epic owns "the lane/lifecycle/decision cut-overs, accept, consolidate, the native front door" (EV #166, #167, #168) | the plan contradicts a ratified scope; it needs a ruling, not a tracker hold |

### 3.2 Weakens

| Plan item | The tracker shows | What it changes |
|---|---|---|
| D37 as urgent | EV `contracts/mission-write/CHANGELOG.md:10-16` [read]: "by operator ruling of 2026-11-06 it is treated like a release candidate"; `contracts/README.md:531-536` keeps the module on the line `1.0.Z` before the first final release. None of the 74 issues says when that line ends | the hold exists as a rule; the missing part is the condition for the final release |
| D41 as open | Core #7276 [gh], operator ruling 4 of 2026-11-06: "Write the ADR set for the Java write service writing coordination status without a coordination worktree" | the direction is ruled |
| D1 "no default" | Core #7276 [gh], ruling 2: "The coordination branch stays the lifecycle home for coordination topologies." | the incumbent of section 7 rests on a ruling |
| D43 default "accept" | Core #5838 [gh]: a job with "877 passed" then "hit its 10-minute `timeout-minutes` cap". Core #7869 [gh]: "87 tests, 691 s serial". Core #6959 [gh]: runs "cancelled while still queued" | T18 needs a named budget |
| T1b "12 readers" | Core #7310 [gh]: "the remaining ~53 legacy status read sites" | low by a factor of four |
| T19b, T19c | Core #7902 [gh]: a claim by the generic `user` actor leaves no implementer of record. Core #7732 [gh]: identities read in append order, the reducer orders by wall clock | an implementer-of-record rule comes first |
| EG-12 "consumers can use it" | Core #6915 [gh], decision 2: "The read service stays CI-only". Core #5532 [gh], operator decision of 2026-10-03: the CLI read path stays Python | TA-10 has no end under standing rulings |
| CG-1 distance | CH #549 [gh], 2026-11-22: "no release yet". CH #128 [gh], 2026-11-07: "no cutover step yet" | CH-1 is further than one release |

### 3.3 The two records on the charter switch

| Date | Record | Says |
|---|---|---|
| 2026-10-20 | core #6518; ADR `2026-10-16-1` amendment | the switch is a 4.0 deliverable; a delay is preferred |
| 2026-10-31 | core #6915, decision 3 | the charter service is GA scope |
| 2026-11-03 | CH ADR-0055 D1 [read] | "The service is built first, in Java; core's integration changes after" |
| 2026-11-11 | CH `docs/plans/milestones.md:36` [read] | core's client and proxy are "no longer part of GA" |
| 2026-11-25 | core #6099 [gh] | core's ADR amendment waits for "what was paused on 2026-11-04, and on whose ruling" |
| 2026-11-25 | core #7610 [gh] | pins move with "the charter-service integration (#6915, epic #6518)" |

Core's accepted record says general availability waits; Charter's later plan says it does not; both carry operator rulings. One nuance: #6518 asks for the contract shape through a mapping layer and a proxy, with "every route in-process or shadow" until 1.0.0. That is nearer T12b than T12c; no record I read puts the removal of the Python charter in 4.0.0.

### 3.4 Confirms

| Plan item | Evidence |
|---|---|
| T4a, GP-30 | Core #4221 [gh]: templates write `research/source-register.csv`, the guard requires the root path. Core #4034, #4906 [gh]: documentation and research Missions cannot finish |
| T10a, TA-9 | Core #5456 [gh], P1: `next` blocks a Mission in flight after an upgrade changes its template |
| R25, GP-22, D1 | Core #5327 [gh]: 23 status events on one branch, "21 of which are absent" from the coordination branch. Core #7730 [gh]: a clone without the Mission branch refuses status writes |
| T5a, GP-20 | Core #5722 [gh], P1: the API landing verb "consolidates code lanes directly". Core #7407 [gh]: "about 40" gate functions the API transition skips |
| T17, R21 | Core #7760 [gh]: "green (it tested the root checkout's code)". EV #293 [gh]: the job "concluded `success`" under a red verdict |
| EG-5 | EV #121 [gh]: "This is a **GA gate** (operator ruling of 2026-11-07)" |
| P17, EG-6 | Core #4122 [gh]: writes "confined to user-attached workspace folders". EV #171 [gh]: "Core then times out after 15 s" |
| CG-12 (new) | CH #452 [gh]: "the service refused to register this repo's project pack" |

More relayed evidence is in section 4 of each `TR-*-summary.md`.

## 4. Service readiness gates against the trackers

| Item | Carried by | Gap |
|---|---|---|
| EG-1 release with the write service | EV #153, #149, #253 (support) | no issue for the next candidate (AD-31) |
| EG-2 contract at a released version | EV #151, #216 (support) | **no ticket** for the final-release condition (AD-30) |
| EG-3 pin in core | core #6915 gap 6; #6195 | carried |
| EG-4 binding, fail closed | core #6195, #6676, #7482 | carried; AD-19 adds the client rule |
| EG-5 conformance against the pin | EV #121, #243, #256; core #7468 | no required check in core (AD-36) |
| EG-6 natives where agents run | EV #153, #171, #272 | **no ticket** for the probe (AD-16, AD-37) |
| EG-7 coordination write by ref | EV #217; core #7276, #7482 | carried |
| EG-8 vocabulary major | none | **no ticket** (AD-34) |
| EG-9 principal, agent, Mission events, witness | EV #261 (partly); core #6400 | none for the Mission-level, override and witness events (AD-32) |
| EG-10 lifecycle input, one fold | EV #249, #297, #298, #300 (symptoms) | **no ticket** for the interpreter (AD-33) |
| EG-11 stream version, location, join | none | **no ticket** (AD-35) |
| EG-12 read through a git port, Rule L | EV #157, #169 (filesystem); core #5528 | no ticket for the port (AD-38) |
| CG-1 release | CH #468, #45; hold on #549 | no issue for the next release (AD-44) |
| CG-2 contract 1.0.0 | CH #128 | carried |
| CG-3 pin in core | core #6915 gap 7 | carried |
| CG-4 launch policy, fail closed | CH #70, #73; core #6915 gap 9 | carried |
| CG-5 client and proxy | CH #13; core #6915 gap 10; core #6523 | carried; the shadow (CH #14) is optional |
| CG-6 scenario set per operation | CH #15, #68; gate in #69 | carried |
| CG-7 authority direction | core #6518, #6519 (ruled) | **no ticket** on the Charter side (AD-42) |
| CG-8 digests in the activation file | CH #158 (service half) | **no ticket** for the file (AD-41) |
| CG-9 aggregated mission-type read | CH #434, #164 (prerequisites) | **no ticket** (AD-40) |
| CG-10 start-up, offline, natives | CH #70 (not in its criteria) | **no ticket** (AD-43) |
| CG-11 imports through the seam | core #6099 | no ticket for the remaining lines (AD-08) |
| CG-12 core's project pack registers | CH #452 | carried; parked Post-cutover by ruling of 2026-11-25 |

## 5. Work to hold

Advice to the architect. A hold means: build nothing new; fix what hurts a user today. 226 rows are holds; these matter most.

| Issues | Asks for | Why hold | Lifts when |
|---|---|---|---|
| EV #167, #166, #168 | consolidate, accept and a native front door in the Java core | the plan retires or keeps in core what they port; but the scope is ratified (core #6117, 2026-10-26) | the architect rules with D25, D3 and D12; until then no new work, no closure |
| EV #165; core #6412, #6721 | port or harden the present event kinds, decision rows, a fifth actor key | T6b disposes of them | EV-0 is designed (D35, D38, D28) |
| EV #164; core #2535, #2540, #2541, #2599, #2536, #2539, #3663 | a second declared-gate design, guard plugins, an executable-asset sandbox | two formats beside `guard/1` | D27 (AD-12) |
| EV #241, #242; core #425, #428, #637, #1740, #1741, #1745 | operational state in frontmatter, JSON stores or a committed card | a second store beside the ledger (R25) | T1b is ruled; re-scope to intent |
| Core #6525, #6526, #6528, #6533, #6534, #6535, #5431, #5364, #2372, #2522, #3511, #3518, #5210, #4192, #5145, #7153 | additions to the Python charter or its mirror | replaced at the switch; #6535 sweeps about 230 test files that T12a relocates | D42 and the cutover order are ruled |
| Core #5379, #7866, #7889, #5731, #7892, #3945; #7362, #7268, #7296, #7324 | a certificate ledger for lane imports; new gate and forecast axes; a new lane mode | new mechanism on what T9 replaces (R10, R18) | D18 and D3 (AD-18) |
| Core #2788, #3421, #1878, #5070, #3443, #6143 | new verbs on the placement seam, lanes, owned checkouts | T11 removes the set | D1 and T11 are ruled |
| Core #7782, #7851, #7449, #7843, #7496 | more machinery on the migration ledger partitions | T14 retires it | D9, D24 |
| Core #890, #899, #1694, #2230, #2551, #2344, #892, #893 | one more coded table per tool | T13 makes tools data rows | D10 (vehicle: #7391) |
| Core #6101 (the slimming), #4732, #5752, #7532, #4506, #1928, #1932 | move or widen tests, drain ratchets and pay debt across code the plan deletes | pulls against T16a to T18 | T16a names the sets |

In-flight pull requests. Core PR #7797 [gh, open] closes #5781, #5818 and #7644 and is aligned with T5c and T5d. Core draft #7425 (a pin bump, named in #6518) cannot go green before the cutover. No diff was read.

Several holds on Python charter code are already in force by the ruling of 2026-11-18.

## 6. Defects worth fixing now

The code is to be replaced, but the step is far and a user is hurt today.

| Issues | Who is hurt | Fix | Replaced by |
|---|---|---|---|
| Core #7881 | operators whose landing is refused; ruled a must (2026-11-25) | hotfix | T9, T11 |
| Core #7766, #5722, #7300, #7121, #7862 (after D18) | unreviewed or lost content at exit 0 | minimal fix; #7766's red test is the T18 test | T5a, T9 |
| Core #4906, #4034, #4221, #2330 | documentation and research Missions cannot finish | pass the type; restate the guard on artefacts (T4a) | T4b |
| Core #5456 | every Mission in flight after an upgrade | make a template edit harmless; split from T10a | T10a |
| Core #5227 and its children; #5464 | acceptance through the API skips the matrix; a stored negative invariant is not re-run | route to the one operation (T5a, T5c) | n/a: this is the target |
| Core #5933, #5847, #5327 | a coordination Mission stuck with no finishing command; split status history | a recovery command | T8b-2, T11 |
| Core #7888, #7844, #5251, #5723, #5292, #5905 | git-layer defects that survive every topology | fix | none |
| Core #7728, #6300, #3975, #2644, #7902 (the hint) | a ledger row per clone; "clean" on a diverged ledger; events dropped silently | one-line or fail-closed fixes | T14, T6b, T19 |
| Core #4984, #5760, #4909, #7828, #5677 | governance fails open; user edits destroyed at exit 0 | fix now; CG-8 and GP-38 are the lasting form | T12c |
| EV #293 | every contributor: a green job under a red verdict | small | none |
| CH #452 | every project with its own pack, at the first integration | core emits the canonical shape; held by the pin freeze | T12b |

## 7. Proposed edits

The most consequential. None is applied.

| Issue | Proposed edit |
|---|---|
| Core #6099 | Done criterion: "Charter's contract scenarios green per switched operation (CH ADR-0059 D1)" in place of "conformance corpus green". Do **not** add "after GA". Children for T3, T12a, T12b. Apply after D42 |
| Core #6915 | Refresh: gaps 1, 3, 5 and 11 are delivered. Add that gap 14 is the D42 reconciliation |
| Core #6518 | Keep. Add blockers CG-1, CG-2, CH #452 |
| Core #6987 | Retitle: "Built-in pin: frozen until the charter-service integration (tracking)" |
| Core #6195 | Retitle: "Bind the write service for lane transitions; delete the Python appenders". Blocked by T5c, T5d and the `core-pin.json` move |
| Core #6117 | Keep the ratified scope; add that steps 7 to 9 wait for a ruling with D25, D3, D12 |
| Core #6608, #3893 | Done-when: T8b-1 and T6b; T1b a child of #3893 |
| Core #2093 | Retitle: "Stop the frontmatter lane mirror and the committed status.json"; home of T1b; prerequisite P10 and #7310 |
| Core #7407, #7361, #5722 | Add T5a, T5c, T5d; #5722 becomes "the API landing verb calls the one executor" |
| Core #5231 | Re-scope around the door table (AD-06) and D11 |
| Core #2652 | Re-scope to T1, T4a, T10a; T4b and T7a as children that wait for the cutover |
| Core #6400, #3859, #2400 | Retitle #6400: "Principal and agent on every transition" (T19a, D28); merge #3859 into it |
| Core #4221, #4034 | Priority P1; milestone CLI 4.x stable; T4a, GP-30, GP-25 |
| Core #4017 | Priority P1: the one boundary test of GP-01 fails in CI [relayed] |
| Core #7276 | Mark the lane-extending slices "waits for D3, D1" |
| Core #7358, #7362, #3894 | `triage:needs-decision` until D18 |
| Core #6101 | Hold "slim and absorb" until T16a exists |
| Core #1059 | Re-scope to a register of compatibility arrangements with owner and end; P2 |
| Core #4414, #1801 | Remove hosted wording |
| EV #163 | Re-scope: #164 to #168 "waits for a ruling"; children AD-30 to AD-35 |
| EV #261 | Retitle: "Principal and agent on every event"; P1 |
| EV #117, #157, #169 | Re-scope around EV-0 to EV-3; #157 ends at EG-12; #169 against the named fold |
| CH #69, #128 | Add links for CG-7, CG-8, CG-10 and the authority amendment (AD-42) |
| CH #361 | Split: types, lifecycle, guards, events (#336 to #342); glossary (#332 to #335); cutover steps back under #69 |
| CH #74, #76; #340 | Merge #74 into #76; split #340 (the `builtin:` table; the asset sandbox, held) |
| OP #239, #294 | #239: link T4a; #294: P2, "a release core can pin after the cutover" |
| DK #347 | Mark the file adapter "snapshot, removed when T1b lands" |

Merges (32 rows) include core #2839 and #4089 into #1149, #3343 into #4017, #1808 into #7391, and #668, #3969, #4169 into one design of Mission-level events (T6a). Splits (7): core #1843, #2493, #2522, #2961, #5159; CH #36, #340.

## 8. Proposed additions

All 42 are "proposed, pending the architect's decision". `16-proposed-additions.csv` holds the full title, the three-line body (what, why, done-when), labels, milestone and the index check; titles below are shortened. Each was checked against the 1,307 titles of `slices/`. Thirteen additions proposed by triagers are left out because a ticket exists: T5a (#5722), T5c and T5d (#7407), T2 (#6152), T1b (#2093), T8b-1 (#6195), T13 (#7391), GP-30 (#4221), and core #4034, #7902, #7760, #2644, #5456, CH #452.

| Id | Repo | Short title | Prio | Carries | Track | Gate |
|---|---|---|---|---|---|---|
| AD-01 | core | Decide the 4.0.0 release cut | P1 | D42, T12b, T12c | D | D42 |
| AD-02 | core | Decision: foundation artefacts before the cutover? | P1 | T7a, T4b, TA-8 | D | pin ruling |
| AD-03 | core | Register of gates and ratchets | P2 | T16a | N | none |
| AD-04 | core | One test driver | P2 | T17, AC-34 | N | none |
| AD-05 | core | Boundary tests on today's code | P2 | T18, GP-02, GP-09 | N | D43 |
| AD-06 | core | Door table per entry point | P2 | T5a, T5c, T5d | N | none |
| AD-07 | core | Old landing verb name as an alias | P2 | T5b, TA-4 | NT | D11 |
| AD-08 | core | Remaining charter imports through the seam | P2 | T3, CG-11 | N | none |
| AD-09 | core | List of tests on Python charter objects | P3 | T12a | N | none |
| AD-10 | core | Core reads lifecycle and guards from the pack | P2 | T7a, P18, TA-8 | C | AD-02, D38 |
| AD-11 | core | Declared guards replace coded tables and type literals | P2 | T4b, TA-3, GP-25 | C | D27, AD-02, CH #434 |
| AD-12 | core | Reconcile `MissionStep.gates` with `guard/1` | P2 | T4b, D27 | D | D27 |
| AD-13 | core | Last release with `consolidate` | P2 | T21 | D | D25 |
| AD-14 | core | 3.2.x stepping-stone release | P2 | T22 | D | D9 |
| AD-15 | core | Probe: ref shapes, forges, forks, credentials | P2 | P11b, P11c, D1 | N | D17 |
| AD-16 | core | Probe: natives where agents run | P1 | P17, EG-6, CG-10 | N | D17 |
| AD-17 | core | Probe: readers of committed status files | P2 | P10, T1b, TA-1 | N | D17 |
| AD-18 | core | Rule D18 and D3 first | P1 | D18, D3, P4 | D | D18, D3 |
| AD-19 | core | Rolling-upgrade rule for the write client | P2 | T8a, EG-4 | E | none |
| AD-20 | core | Landing by pull request as a witness event | P2 | T6b, T9, S-31 | E, D | D35, D3 |
| AD-21 | core | Widen GP-38 to charter content | P2 | GP-38, T18 | N | none |
| AD-22 | core | Lint for new tests | P3 | T16b rules 2 and 3 | N | none |
| AD-30 | EV | Condition for the first final `mission-write` | P1 | D37, EG-2 | E | D37 |
| AD-31 | EV | Cut `rc.3` with the by-ref write | P1 | EG-1, EG-2, EG-7 | E | none |
| AD-32 | EV | Contract: principal, agent, Mission, override, witness | P1 | EG-9, T19a, T6a | E | D28, D35 |
| AD-33 | EV | Writer interprets the pack lifecycle; one fold | P1 | EG-10, T7b | E | D36 |
| AD-34 | EV | Package major: one envelope | P1 | EG-8, T6b | E | D35, D38 |
| AD-35 | EV | Stream version, location, join | P2 | EG-11, T8b-2 | E | D1 |
| AD-36 | EV | Conformance against the pin, required in core | P2 | EG-5, T5d | E | none |
| AD-37 | EV | Write native where agents run | P2 | EG-6, P17 | E | D17 |
| AD-38 | EV | Read through a git port; Rule L | P2 | EG-12, TA-10 | E | D40 |
| AD-39 | EV | Generic step events | P3 | T6b, EG-8 | E | D38 |
| AD-40 | CH | Mission-type read with lifecycle and guards | P2 | CG-9, T10b | C | D38, CH #434 |
| AD-41 | CH | Activation file pins digests | P2 | CG-8, T12c, S-32 | C | D39 |
| AD-42 | CH | Align two ADRs with the authority ruling | P1 | CG-7, D39 | C | D39 |
| AD-43 | CH | Start-up, fetch, offline measured | P2 | CG-10, P17 | C | D17 |
| AD-44 | CH | One issue for the next service release | P2 | CG-1, CG-2 | C | none |
| AD-50 | OP | Diff foundation lifecycle against core's tables | P2 | P18, T7a, GP-24 | N | D17 |
| AD-51 | OP | Classify the five guards | P3 | P7, T4b | N | D27 |
| AD-52 | OP | Commands declared per step | P2 | T4b, GP-26 | C | D27, AD-02 |
| AD-53 | OP | Rules for agents on tests | P3 | T16b | D | D33, pin ruling |
| AD-60 | DK | Read Mission state from the export | P2 | P10, T1b, TA-1 | NT | P10 |

No new label is needed.

## 9. Epics and milestones

Existing epics are reused; no new epic is needed.

| Track | Epics that carry it | Change proposed | Milestone |
|---|---|---|---|
| Now: tests (T16a, T17, T18) | core #5104, #5105, #5106; #5001 for GP-12 to GP-15 | re-scope each onto its step; #5107 waits for D33 | core "Infra & Enablers 4.x" |
| Now: copies, predicates, seam (T1, T2, T3, T12a, T4a) | core #1868, #2652, #6099 | add the steps as children | core "CLI 4.x stable"; T3 under "4.0.0 release scope" |
| Now: entry points (T5a, T5c) | core #7361, #5231 | add plan ids; AD-06 as a child | core "CLI 4.x stable" |
| Now with a transitional arrangement (T1b, T5b, T5d, T19b, T6a) | core #3893, #3895, #2400, #2017 | #2017 split by guard group (T5d, T19, T7); each child names its TA and its end | core "CLI 4.x stable" |
| Waits for Events (T8a, T8b-1, T6b, T7b, T8b-2, T9, T11) | core #6608, #6117; EV #163, #117, #157 | re-scope around EV-0 to EV-3; the tracker already places T8b-1 in 4.0.0 (ruling of 2026-10-25) | core "4.0.0 release scope" for T8a and T8b-1; EV "4.0" |
| Waits for Charter (T12b, T12c, T10b, and after Amendment 1 T7a, T4b, T10a's type format) | core #6099, #6518, #2652 (children); CH #69, #361 (split), #6 | as in section 7 | core "4.0.0 release scope" by the standing rulings; CH "4.0 GA (contract adopted)", "4.x cutover", "Post-cutover". D42 must make these agree |
| Waits for a decision | none: the label `triage:needs-decision` | AD-01, AD-02, AD-12, AD-18; T13 under #7391 after D10 | as the decision's step |
| Retired when a step lands | core #1795, #3894, #5797, #7358, #7362, #1619, #1878; EV #167 | hold; close only when T9, T10a or T11 lands | unchanged |

Core's "4.x Work" milestone is for hosted collaboration; nothing of the plan belongs there.

## 10. How to apply this

Each stage is safe without the next.

1. **Rulings first, by the architect.** D42 (AD-01); the pin exception (AD-02); the scope of write-core steps 7 to 9 (EV #166 to #168); D18 with D3 (AD-18). Until then nothing in sections 5 and 7 that cites them is applied.
2. **Two messages to the service repositories.** To Events: AD-30, and a confirmation that step 4 lands (D41 is ruled). To Charter: AD-42, and the question of section 3.3.
3. **Urgent holds.** A comment on EV #165, #167, core #5379, #6535 and #6412: no start before the named ruling.
4. **Links and plan ids** on the 192 "link" rows and the 114 "carries a plan step" rows.
5. **Edits** of section 7, body-read rows first. A retitle that rests on a title alone waits until the body is read.
6. **Additions**, in the order: decisions, probes, track N, then the service repositories.
7. **Merges and splits**, after reading both bodies.
8. **Closures: none now.** A "would be superseded" issue closes when its step has landed, never on approval of the step alone, and never on a title.

Re-take the index before stage 4; the trackers move daily.

## 11. Limits

- 505 bodies were not read; 347 rows have low confidence. Core's "other" slices and DK are the weakest: 111 of 143 DK rows are a default "independent".
- Comment threads were read for 39 issues only. The rulings found in comments on #6117, #6987, #7610 and CH #452 suggest that more rulings sit unread in other threads.
- I verified section 3, not the 1,307 rows. A row is its triager's judgement.
- Whether a defect still reproduces at head was not tested by anyone. Several were filed against rc4 to rc8.
- No service was run.
- The nuance in 3.3 is my reading of two issue bodies.
- A ruling in the tracker is evidence of what was decided (R1). This document says where the plan disagrees with one, not which is right.
