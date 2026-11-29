---
doc_status: draft
updated: '2026-11-28'
---

# 15. The revised plan

Consolidator K8, profile `planner-priti`, with an architect's care for the target. The profile produces work packages; the envelope forbids them: this is a proposed sequence. Nothing is scheduled, no work item exists, the architect decides. It supersedes the sequence of `07` and of `14` section 5 and keeps their ids. New ids: steps T21, T22 and lettered parts; probes P17 to P19; decisions D37 to D44; gate items EG and CG; transitional arrangements TA. Retired: P2.

Tags: [read] and [executed] are mine at head on 2026-11-28; [ARCH], [PLAN], [RES] relay a squad finding, dated the same day; [inferred] is my synthesis. `EV:` is `spec-kitty-events`, `CH:` `spec-kitty-charter`, `OP:` `spec-kitty-open-packs`. "Ledger" is the event ledger. `15-revised-plan.csv` holds every row.

## 1. The plan in one page

**Now (tracks N and NT).** The test-suite base (T16a, T17, T18), the copies and predicates (T1, T2, T3), three defect remediations (T4a, T5a, T19b), the reroutes of entry points (T5a to T5d), the built-in types on declared guards (T4b), core reading the work-package lifecycle from the pack artefact (T7a), and every probe. None needs a service beyond what core pins today: ten steps in track N, seven in NT (T19b follows T19a, which proceeds on the default of D28). *(Amended, see Amendment 1: T4b and T7a move to track C; five steps remain in NT.)*

**Waits for Events.** Binding the writer and deleting the Python appenders (T8a, T8b-1), the vocabulary major (T6b), judging at the writer (T7b), the ledger at its decided location (T8b-2), work-package branches and landing (T9), the removal of the old Mission shape (T11).

**Waits for Charter.** The client, proxy and shadow (T12b), the switch (T12c), the type lock served by Charter (T10b). *(Amended, see Amendment 1: also T4b, T7a and the type-format half of T10a.)*

**Waits for a decision only.** T16b (D33), T19a (D28), T19c (D34), T13 (D10), T21 (D25), T22 (D9).

**What matters most.**

1. **Two requests to the service repositories cost nothing and are urgent.** Hold `mission-write` below 1.0.0 (D37) and let the coordination write by ref land (D41). Without them a contract freezes in the old shape, or work in flight is stopped on a false premise. *(Amended, see Amendment 1: both are partly ruled already.)*
2. **The lifecycle as data exists.** Charter owns the format and the foundation pack ships it; core reads none of it. T7 retires three coded tables against it; it writes no new definition.
3. **Binding the writer does not wait for the ledger's location.** T8b is split. The period of two writers ends at T8b-1, behind a near gate.
4. **4.0.0 has no release cut.** D42 must be ruled early: the present defaults make general availability wait for capabilities that exist in neither service. *(Amended, see Amendment 1: core's standing rulings put the charter switch in 4.0.0; D42 is restated.)*

### All steps and probes

"Rev" is how a step is reversed. "D/C": persistent data (D) or public contract (C).

| Id | Does | Track | Needs first | Deletes | Verified by | Rev | D/C | Decisions |
|---|---|---|---|---|---|---|---|---|
| T16a | register of gates and ratchets; four ratchets frozen; catalogue GP-01 to GP-41 merged | N | none | nothing | the register | revert | no | none |
| T16b | rules for agents replaced; source in `OP:`, pin bump | D | T16a | present test rules | AC-35, AC-36 | revert, pin back | no | D33 |
| T17 | one test driver; verbs are the target operations | N | T16a | nothing | AC-34 | revert | no | none |
| T18 | boundary tests on today's code: GP-02, 09, 13, 18, 28, then the partly covered | N | T17 | nothing | themselves; GP-30 red by design | revert | no | D43 (amended, see Amendment 1) |
| T1 | first edition's T1: copies and unread stores | N | none | copied `mission.yaml`, shim doctor, second resolver, `canonical-events.jsonl` | grep per item | revert | no | none |
| T1b | stop the frontmatter mirror; stop committing `status.json` | NT | P10, the read sites of core #7310 repointed (amended, see Amendment 1; was 12 readers), TA-1 | mirror; committed `status.json` | GP-23, AC-29 | revert | D | none |
| T2 | one Mission value; one predicate per rule | N | none | about 22 resolvers; 34 restatements | GP-31; byte-identical JSON | revert | no | none |
| T3 | charter imports through the seam | N | none | nothing | shrink-only gate | revert | no | none |
| T12a | relocation list for the 490 test files on Python charter objects | N | T3 | nothing | the list | n/a | no | none |
| T4a | research guards restated on artefacts | N | T18 for GP-30 | nothing | GP-30, GP-25 | revert | no | none |
| T4b | declared guards beside the Python tables, then tables go; commands per step | C (amended, see Amendment 1; was NT) | P7, T4a; `OP:` pin; TA-3; `CH:` #434; the charter cutover, or the exception of Amendment 1 | `_GUARD_TABLES`, type literals, fixed command tuple, `mission-events.jsonl` | GP-25, 26, 29 | drop declared path; then revert | no | D27 |
| T5a | API landing verb calls the one landing executor (S1); stubs removed (S4) | N | none | second executor, four stubs | GP-20 door table; GP-05 to GP-16 | revert | C | D13 |
| T5b | the old landing verb name answers again (S2) | NT | T5a; TA-4 | nothing | both clients land | revert | C | D11 |
| T5c | one claim sequence (S3); no output capture (S5) | N | T2, T17 | second claim path | GP-20, GP-03, GP-04 | revert | C | none |
| T5d | git and check guards move into the operations; evidence flags lose effect (S6a) | NT | T5c; TA-5; `core-pin` moved in `EV:` | guard copy in command modules | S-30, GP-17, GP-20 | revert | C | D23 ruled |
| T19a | principal and agent on every transition (S7) | D | T5c | nothing | AC-32, GP-23 | drop fields | C, additive | D28 |
| T19b | independence in the one verdict operation, report only | NT | T19a; TA-6 | nothing | S-09, S-29 | revert | no | none |
| T19c | independence enforced | D | T19b; named client release | nothing | S-09, GP-17 at every door | revert | C | D34, D11 |
| T6a | acceptance, cancellation, retarget as events from the T5 operations | NT | T5c; TA-7 | `meta.json` authority | GP-18, 19, 23 | revert | D | D32 |
| T6b | one envelope, one stream; kinds removed; witness event; no sentinels | E, D | EG-8; P8; T6a | `decisions.events.jsonl`, sentinels, 14 kinds | GP-19, GP-24, S-24, S-26 | not cheap after a consumed candidate | D, C | D35, D38, D40, D31 |
| T7a | core reads the lifecycle and guard artefacts; `wp_state.py` table goes | C (amended, see Amendment 1; was NT) | P18; foundation pack pinned, which waits for the charter cutover or the exception of Amendment 1; TA-8 | core's legal-edge table | GP-24, AC-31 | revert | no | D38 |
| T7b | the writer judges ledger-pure built-ins from the same artefact; corpus owned by Events | E, D | EV-2; T19a, T7a (amended, see Amendment 1: T7a waits for Charter) | `LaneMachine.java`, the package table, parity against core | Events corpus; AC-09 | pin back | C | D36, D28 |
| T8a | write-service pin; refusal codes shown | E | EV-1 | nothing | S-28 | unpin | no | D37 |
| T8b-1 | the service is the only writer at today's location | E, D | EV-1; EG-7 for coordination Missions; T5d | Python appenders | GP-21, GP-22, S-28, AC-33 | unbind before release | C | D41 |
| T8b-2 | storage moves to the decided location; `sync` | E, D | EV-3; P9, P11b, P11c, P13, P17 | nothing | GP-21, N-3, S-25 | format field | D, C | D1, D2, D30, D16 |
| T9 | work-package branches, `accept`, `land` as one swap | E, D | T8b-2; P4, P6, P12, P19 | nothing yet | GP-01, 02, 05 to 16 on both shapes; N-1, N-2; S-31 | old shape stays available | D, C | D3, D29, D18, D12, D13, D32 |
| T10a | stateless `decide`; one type format; core writes the type lock at `create` | NT, E; the type format waits with T4b (amended, see Amendment 1) | T4b, T6a; after T8b-1; TA-9 | run cursor, engine, four definition generations | GP-27, GP-28 | revert before release | D | D27 |
| T10b | the lock is a pinned copy of Charter's aggregated read | C | CG-9 | TA-9 | GP-29 | pin back | no | none |
| T21 | last release with `consolidate`: tagged, installable, end of support dated | D | none | nothing | install test | n/a | no | D25 |
| T11 | remove the old Mission shape, with test directories and gates as sets | E, D | T9, T10a, T21; EG-12; P10 | topology, coordination, lanes, consolidation, placement seam, produce seam | section 2.1 of `11` green on the new shape | **not after release** | D, C | D1, D8, D15 |
| T12b | generated client, proxy; a per-operation shadow is optional (amended, see Amendment 1) | C | CH-1; T3, T12a | nothing | Charter's scenario set; GP-33, GP-34 | revert | no | D39 |
| T12c | the switch; the Python charter goes | C, D | T12b; CG-7, CG-8 | Python charter; 490 test files | same; S-32 | revert until switch | D | D42 and D39 as restated (amended, see Amendment 1), D7, D19 |
| T13 | tools as data rows | D | P3 | per-tool tables, three manifests | GP-38; generated files compared | revert | D | D10 |
| T22 | pinned 3.2.x stepping stone | D | none | nothing | install test | n/a | no | D9 |
| T14 | baseline cut | E, C, D | T11, T12c, T13, T22 | migration registry, ledger partitions, `migrate` family | GP-35 to GP-37, GP-39 | backup; one-way | D | D9, D24, D42 |
| T20 | fold the 34 parallel test homes | E, D | T11 | tombstones | register | revert | no | none |
| T15 | aliases and any import go | E, D | T11, T14 | TA-4, aliases | none named | n/a | C | D11 |
| P11a, P14 | done [RES-04, RES-05] | N | | | | | | |
| P11b, P11c, P17 | forge with a rule on every branch and a fork; agent credentials; fetch, start and one write of the natives where agents run | N | a forge account | | | | | D17 |
| P18, P7, P8, P13 local | diff of the four transition tables; Python guard chains against `guard/1` and built-ins; fold by append order; strict replay with the installed package | N | none | | | | | D17 |
| P9, P12, P6, P19 | join with judging, as a prototype; interrupted swap; tree equality over landed Missions; count of lanes that conflicted at consolidation | N | none | | | | | D17 |
| P3, P5, P10, P15, P16, P4 | as in `14`; P5 ordered by RES-11; P10 with a fixed question list and named owners | N | none | | | | | D17 |
| P1 | contention on one ref | D | only under (B) | | | | | D1 |
| P2 | retired: folded into P18 | | | | | | | |

## Amendment 1 (2026-11-28, from the tracker triage)

Added by consolidator K9 after deliverable `16-tracker-triage.md`. Issues and comments were read through `gh api` (GET) on 2026-11-29; quotations are in `16`, section 3. Rows changed below carry the mark "(amended, see Amendment 1)"; nothing else in this document changed. A ruling recorded in the tracker or in an accepted record is evidence of what the operator already decided (R1): where the plan presented such a matter as open, or assumed the opposite, this amendment says so. It does not say which is right.

### What changes

| # | Item | The plan stated | The tracker shows | Amended to | Could a ruling restore the original? |
|---|---|---|---|---|---|
| 1 | T7a (track, prerequisite); TA-8; CH-0 | track NT: "foundation pack pinned; TA-8"; "none needs a service beyond what core pins today" | core #7610, standing operator ruling of 2026-11-18: core's charter evaluation and activation code is not to be aligned with the new pack structure or contracts before the cutover; pins frozen. Core #6987 and #7610, 2026-11-25: no built-in pack bump "until the charter-service is integrated". Core 4.0.0rc9 cannot load the newer pack descriptor (#6987). `CH:` #338: P3, Post-cutover, parked by operator decision of 2026-11-11 | **track C**: after the charter-service integration (T12b, then T12c for the pin). P18 stays in track N: it is a desk diff against the open-packs checkout | yes, narrowly: an exception that lets the status code read the lifecycle and guard files from a separate foundation pin as plain data, outside the charter loader. Whether that is "aligning core's charter code" is the architect's call (proposed addition AD-02) |
| 2 | T4b (track, prerequisites) | track NT; needs P7, T4a, an `OP:` pin, TA-3 | as item 1; and `CH:` #434: the mission-type schema "has no step transitions, submachine, guards or action points yet" (Post-cutover). `CH:` #339, #340, #342: parked as item 1 | **track C**; prerequisites add `CH:` #434 and the cutover. T4a and P7 stay in track N. A ratchet that refuses a new mission-type literal can start now | partly: the five work-package guards could ride the exception of item 1; step guards cannot before `CH:` #434 |
| 3 | T10a (prerequisite) | track NT, E; needs T4b, T6a | follows from item 2 | "one type format" waits with T4b. The type lock at `create` (core #5456, P1, hurts users today) does not need T4b and is split out as a fix for now | yes, with item 2 |
| 4 | T7b (prerequisite) | needs T7a | follows from item 1 | waits for T7a behind the cutover, or the writer reads the artefact before core does (D36) | yes, with item 1 |
| 5 | **D42**; D6; T12c; section 2.2, last sentence; section 8, the cut table | "T12c is therefore after general availability unless the architect overrides"; three open cuts | core #6518 (operator ruling of 2026-10-20): the switch to the charter surface is a 4.0 deliverable; "a delay of 4.0 GA is preferred over shipping a half-finished activation surface". Core ADR `2026-10-16-1`, Amendment 2026-10-20: "The post-GA timing of the activation rework is superseded." Core #6915, decision 3 of 2026-10-31: the charter service is in 4.0.0 GA scope; general availability cannot proceed until it is released, launched by core and called through the client and proxy. Against that: `CH:` ADR-0055 D1 (2026-11-03) and `CH:docs/plans/milestones.md:36` (2026-11-11) put core's client and proxy after general availability; `CH:` #128 (2026-11-07): "no cutover step yet"; core #6099 (2026-11-25): the cutover was paused on 2026-11-04 and the facts are not on record | **D42 restated**: the operator has ruled in core that 4.0.0 waits for the activation switch and a wired charter service; a later Charter-side record moved core's integration out of that scope; core's record was not amended. D42 asks the architect to reconcile the two and to name a stop rule. Cuts (b) and (c) contradict the standing core rulings; cut (a) is the ruled position for the charter leg unless the Charter-side sequencing is confirmed to supersede it. The rulings name the client, the proxy, the launch and the activation mapping (T12b); none I read names the removal of the Python charter (the second half of T12c) | not applicable: this is the ruling to make |
| 6 | **D39**; CG-7 | default: "the tracked file says what is in force; the service owns content and resolution"; "the two repositories state it in opposite directions" | core ADR `2026-10-16-1`, Amendment 2026-10-20 (ruling R2), and core #6519: until the contract's 1.0.0 remote cutover the activation ledger is core's authority; after it the charter service is authoritative and the file is its mapped local copy | **D39 restated**: ruled for core. Open: aligning the two Charter records (ADR-0033, ADR-0020 D5), CG-8, and AC-33 per service | yes: the architect may overturn R2; the plan no longer assumes it |
| 7 | Section 5, T9 row: do not start "fixes to consolidation residuals" | hold every such fix | core #7881, operator ruling of 2026-11-25: "consolidate is a must; if core needs a hotfix, it is to be done"; core #7766: P1 by operator rulings of 2026-11-20 | defects that block a landing or let unreviewed content land are fixed now; new gate axes and forecast axes stay unstarted | n/a |
| 8 | CG-5; T12b; TA-12 | a per-operation shadow as a readiness item | `CH:` #14, operator decision of 2026-11-12: the shadow is optional and for diagnostics; `CH:` ADR-0059 D1 makes the contract scenarios the gate | CG-5 is the client and the proxy; a shadow is optional and, where used, ends at its operation's switch | yes |
| 9 | CG-12 (new) | absent | `CH:` #452: the service refused to register the project pack core 4.0.0rc8 writes; moved to Post-cutover by ruling of 2026-11-25 | new item in CH-1: a project pack written by core registers unchanged | n/a |
| 10 | CG-1 | "a release on a stable contract" | `CH:` #549: release hold by operator rulings of 2026-11-22 and 2026-11-25; `CH:` #128: the 0.x release is on hold | the "today" cell says so | n/a |
| 11 | **D41**; EG-7 | open; default "let it land" | core #7276, operator ruling 4 of 2026-11-06, and core ADR `2026-10-22-1`, Amendment 2026-11-06 (Proposed): the write service writes coordination status by ref; steps 4 and 4a ship in one release | direction ruled; the message to Events is a confirmation | n/a |
| 12 | **D37**; EG-2 | "hold `mission-write` below 1.0.0", urgent | `EV:contracts/mission-write/CHANGELOG.md:10-16` and `EV:contracts/README.md:531-536`: by operator ruling of 2026-11-06 the module stays on the pre-final line `1.0.Z`, where a breaking change is no major. No Events issue says when that line ends | **D37 restated**: name the condition for the first final release (principal and agent, the envelope, the lifecycle input). Less urgent than stated | n/a |
| 13 | D43; T18 | default "accept" | core #5838: a per-pull-request job reached its 10-minute cap; core #7869: 87 tests, 691 s serial; core #6959: runs cancelled while queued | T18 stays in track N; proceeding on the default covers the first five guarantees only; the tier budget is named before the rest | yes |
| 14 | T1b (prerequisite) | "12 readers repointed" | core #7310: about 53 legacy status read sites remain | the prerequisite reads "the read sites of core #7310 repointed" | n/a |
| 15 | EG-12 | "consumers can use it" | core #6915, decision 2: the read service stays CI-only; core #5532, operator decision of 2026-10-03: the CLI read path stays Python | unchanged as a gate for T11; under standing rulings it cannot be met, so TA-10 has no end until one of them changes | yes |
| 16 | T5d; T11; T21 (direction, not placement) | guards that need git stay in core "in every design"; `consolidate` is retired | core #6117, operator ruling of 2026-10-26: the write-core epic owns accept, consolidate and the native front door (`EV:` #166, #167, #168) | no row changes; the plan's direction contradicts a ratified scope and needs a ruling together with D25, D3 and D12 | n/a |
| 17 | D1 (note) | "I set no default" | core #7276, ruling 2 of 2026-11-06: the coordination branch stays the lifecycle home for coordination topologies | no change of track; the planning incumbent of section 7 rests on an operator ruling | n/a |

### What remains startable tomorrow

The "now" list of section 1 shrinks by two steps and part of a third. Without any ruling, and with no service beyond what core pins today:

- **Track N, ten steps, unchanged:** T16a, T17, T18 (its first five guarantees), T1, T2, T3, T12a, T4a, T5a, T5c.
- **Track NT, five steps (was seven):** T1b (after P10 and the read sites of core #7310), T5b, T5d, T19b (after T19a on the default of D28), T6a.
- **Every probe**, P18 and P7 included: both are desk work against the open-packs checkout.
- **Fixes the tracker shows are needed today**: the type lock at `create` (core #5456), the research and documentation guards (core #4221, #4034, #4906, through T4a), and consolidation defects that block or lose work (item 7).

Not startable: T4b, T7a, the type-format half of T10a, and with them TA-3 and TA-8. They return to "now" only through the exception of item 1.

### What the architect is asked to rule first

1. D42 as restated (item 5): which record stands for the charter leg of 4.0.0.
2. The exception of item 1, or its refusal.
3. The scope of write-core steps 7 to 9 (item 16).

## 2. Service readiness gates

A gate is a set of items. An item is ticked when its test passes, not when a record says so.

### 2.1 Events

| Item | Ready means | Today (2026-11-28) | Missing |
|---|---|---|---|
| EG-1 | a `service-v*` release carries the write service: four natives, a jar, checksums, attestation | `service-v0.1.0-rc.2`, pre-release, 2026-11-01, carries it [RES-03, release metadata]. A request for its `SHA256SUMS` answered HTTP 401 unauthenticated through this sandbox; cause not established [RES-07] | a release carrying EG-2 |
| EG-2 | `mission-write` at a released, non-snapshot version with the cut-over fields | `1.0.1-SNAPSHOT`, "not yet released", meant for `rc.3`; no `1.0.0` cut (`EV:contracts/mission-write/CHANGELOG.md:6-27` [read]) | the release; D37 as restated (amended, see Amendment 1: the pre-final line `1.0.Z` holds by ruling of 2026-11-06) |
| EG-3 | a write-service pin in core with per-asset digests | only `pins/read-service.source.yaml` (`pins/README.md:28-33` [read]) | `spec-kitty service vendor` |
| EG-4 | core's status path calls the launcher; it fails closed with a named code | policy `launchable=True` (`src/specify_cli/services/policies.py:56` [read]); `ServiceLauncher` used by `launcher.py` and `cli/commands/service.py` only [executed: grep] | the binding |
| EG-5 | conformance against the pin is a required check in core; the corpus is owned by Events | reversed: Events checks parity against core `512567ee` (`EV:service/core-pin.json` [read]) | corpus; check; the pin moved past T5d |
| EG-6 | the native is fetched and runs where agents run; per-command latency and offline behaviour stated | not established; 88 to 137 MB, unsigned [RES-07] | P17 |
| EG-7 | the coordination write by ref is served | accepted 2026-11-08; refused in the build "until migration step 4" [ARCH, PLAN-F5] | step 4; the direction is ruled (amended, see Amendment 1) |
| EG-8 | a package release with the disposed vocabulary and one envelope; core's range moved | core requires `>=11.3.0,<12` (`pyproject.toml:80` [read]); last tag `v11.3.0` [executed]; head declares 11.5.0 [RES-03] | a major; D35, D38 |
| EG-9 | the contract carries principal and agent, Mission-level events, the override event, the witness event | three write operations; one `actor` [ARCH, RES-02] | design; D28 |
| EG-10 | the writer interprets the pack lifecycle for ledger-pure built-ins; one fold named inside Events | a hand port of core's table; write fold apart from the read reducer [ARCH-01, ARCH-11] | not designed; D36 |
| EG-11 | an expected stream version; storage at the decided location; the join judged at `sync`; a service-side upcaster and adoption event; attachments if D1 says (B) | none in contract or code [PLAN]; upcasting in the Python package only | D1 |
| EG-12 | the read service reads that ledger, applies Rule L through a git port, and consumers can use it | `rc.1` pinned for CI only, never launched; reads no git state beyond `HEAD` [ARCH-04] | D40; a ruling that lets consumers run it (amended, see Amendment 1) |

| Gate | Items | Distance | Releases |
|---|---|---|---|
| EV-0 | EG-8 | one major of the package | T6b |
| EV-1 | EG-1 to EG-6 | near: one candidate, one pin, one binding, P17 | T8a; T8b-1 for Missions without a coordination branch |
| EV-1 with EG-7 | | in flight in Events | T8b-1 in full; the order of T10a |
| EV-2 | EG-9, EG-10 | not started | T7b |
| EV-3 | EG-11, EG-12 | far | T8b-2, T9, T11, then T14, T15, T20 |

### 2.2 Charter

| Item | Ready means | Today (2026-11-28) | Missing |
|---|---|---|---|
| CG-1 | a service release on its line | `service-v0.1.0-rc.3`, pre-release, 2026-11-20; `rc.4` planned with 12 breaking contract changes [RES-03] | a release on a stable contract; releases are on hold by operator ruling (amended, see Amendment 1) |
| CG-2 | the charter contract at 1.0.0, minted "before the first switched route" | `0.2.0-SNAPSHOT` at head (`CH:contracts/charter/openapi.yaml:4` [read]); tag `contract-charter-v0.2.0-rc.3` [executed] | 1.0.0 |
| CG-3 | a pin in core | none [read] | the pin |
| CG-4 | the launch policy is on; the daemon fails closed | `launchable=False`, "recorded for shape only" (`policies.py:58` [read]) | policy |
| CG-5 | a generated client in core and a proxy; a per-operation shadow is optional (amended, see Amendment 1) | "not started" [RES-03] | all three |
| CG-6 | Charter's scenario set is green for each switched operation; GP-33 and GP-34 green in core | 93 feature files; the conformance corpus no longer gates the switch [PLAN-F12, RES-03]; not run | the per-operation run |
| CG-7 | the authority direction is ruled: tracked activation file or service | the two repositories state it in opposite directions [ARCH-08]; ruled for core on 2026-10-20 (amended, see Amendment 1) | D39 as restated |
| CG-8 | pack ids, versions and digests are pinned in the tracked activation file; a mismatch refuses | not on a record [ARCH-10] | design |
| CG-9 | an aggregated read of a mission type with its lifecycle and guards | allowed by `CH:` ADR-0050 decision 19; no type lock named anywhere [ARCH-12, PLAN-F10] | the read |
| CG-10 | start-up time and offline behaviour stated; natives run where agents run | offline claimed by a record; unmeasured | P17, extended |
| CG-11 | every charter import in core goes through the seam | 529 import lines outside the two seams [PLAN] | T3 |
| CG-12 | a project pack written by core registers with the service unchanged (amended, see Amendment 1: new) | refused in a usability run of 2026-11-09 (`CH:` #452) | core writes the canonical pack shape |

| Gate | Items | Releases |
|---|---|---|
| CH-0, pack content only | the `lifecycle` and `guard` schemas and the foundation pack exist (`OP:packs/foundation/lifecycles/work-package.lifecycle.yaml`, five guard files [read]). Core pins `built-in` and `internal` only [read] | T7a and T4b, once the foundation pack is pinned in core; the pins are frozen by operator ruling (amended, see Amendment 1) |
| CH-1 | CG-1 to CG-6, CG-10, CG-11, CG-12 (amended, see Amendment 1) | T12b |
| CH-1 with CG-7, CG-8 | | T12c |
| CH-2 | CG-9 | T10b |

Charter's own plan puts the removal of the Python charter after "4.0 GA (contract adopted)" [RES-03]. T12c is therefore after general availability unless the architect overrides (D42). *(Amended, see Amendment 1: core's accepted record and core #6518 and #6915 rule the opposite; D42 is restated.)*

## 3. Track N in detail

Order, earliest deletions first.

1. **Day one, in parallel.** P10 and P4 (calendar lead time); P11b, P11c, P17; P18 (an hour at the desk); T16a; T1; T2; T3; T5a.
2. **T1** deletes first. It is the first edition's T1 only [PLAN-F6].
3. **T5a.** The API landing verb calls the executor the command uses, as it already does for planning-only Missions [relayed `12` S1].
4. **T2**, then **T17** and **T5c**. The driver is the first client of the operations; it fixes their names.
5. **T18.** It adds 20 to 60 serial minutes to the per-pull-request tier [relayed `11`; PLAN-F7]. Who accepts that is D43.
6. **T4a**, after GP-30 exists as a red test.
7. **T12a**, a list only.
8. Probes continue: P9, P13, P6, P16, P12, P15, P19, P5.

No step here is justified by a line count [RES-10].

### Today's defects that need no service

| Defect | Step | Fix in the present design, or step to the target | Wasted later |
|---|---|---|---|
| A research Mission cannot pass `gathering`: its guard reads rows no writer writes (GP-30 red) | T4a | present design: a Python guard restated on artefacts | the edited table goes at T4b; the rule and its test carry over. Small |
| The programmatic landing verb runs a second executor without the command's checks | T5a | target: one operation per transition | no. T9 replaces the executor and then finds one caller surface |
| Both known clients call a landing verb name that no longer exists | T5b (NT) | present design | TA-4 goes at T15 |
| An approval gets no independence check through `agent status emit` and the API `transition` verb | T5d routes both; T19b reports; T19c enforces | target, except that the predicate moves once more, to the writer at T7b | one deliberate double move [ARCH-15] |
| An API caller asserts evidence that git contradicts | T5d (NT) | target: guards that need git stay in core in every design | no |

## 4. Track NT: transitional arrangements

| Id | Arrangement | Stands in for | Introduced | Ends when | Risk of permanence |
|---|---|---|---|---|---|
| TA-1 | an export of `status.json` for outside readers | a reader of the Events read API | T1b | one release candidate after P10 names the reader | medium: the reader is unknown |
| TA-2 | a both-shapes parameter on the test driver | one shape | T17 | T11 | low |
| TA-3 | declared and Python guard evaluations together | declared only | T4b | one candidate without a disagreement | low |
| TA-4 | the old landing verb name as an alias | a client update | T5b | T15, or the D11 ruling | medium: unknown callers |
| TA-5 | API evidence flags accepted and ignored, with a notice | their removal | T5d | one minor | low |
| TA-6 | independence reported, not refused | enforcement | T19b | a named client version that sends the agent (D11); callers that never upgrade are refused from the next minor | **high**: `14` named no end [PLAN-F9] |
| TA-7 | Python appenders write the new Mission-level events; `meta.json` fields written from them | contract operations (EG-9) | T6a | T8b-1 | medium: a second implementation in Java follows [RES-02] |
| TA-8 | core reads lifecycle and guard files from a fetched pack tree | the Charter service serving them | T7a, T4b: only under the exception (amended, see Amendment 1) | T12c | medium |
| TA-9 | core writes the type lock itself at `create` | CG-9 | T10a | T10b | **high**: no Charter record plans the read as a lock |
| TA-10 | core applies Rule L; the read API reports `approved` with a witness | one owner of Rule L (D40) | T6b | EG-12 | medium |
| TA-11 | old and new Mission shape by format field | one shape | T8b-2 | T11; no general release ships both | low, if D42 holds |
| TA-12 | the Python charter behind the seam; then an optional shadow per operation (amended, see Amendment 1) | the Charter service | T3, T12b | T12c; each shadow at its operation's switch | **high**: `14` named no end [PLAN-F12] |

A mechanism present after its end is a finding. TA-7 is a choice between two lenses: PLAN starts T6a now; RES counts the second implementation. I keep T6a now, because T5's operations otherwise write `meta.json` markers that T6b must unpick. If EV-1 is one candidate away when T5c lands, T6a waits for T8b-1 instead.

## 5. Tracks E and C

| Step | Needs from its service | Prepare in core now, not wasted | Do not start early |
|---|---|---|---|
| T8a, T8b-1 | EV-1; EG-7 | T5c and T5d: one call site per operation; GP-21, GP-22 at the boundary; S-28 as a red test | porting more Java guards against core [PLAN]; a second binding site |
| T6b | EV-0 | P8; GP-19 without a planted row; the list of 14 kinds | removing kinds in core before the package major |
| T7b | EV-2 | T7a; P18; the corpus rows drafted from the door table | a definition format of core's own; an interpreter at the writer before D36 |
| T8b-2 | EV-3 | the location as three values behind the contract's `destinationRef` [ARCH-07] | a ref adapter beyond a prototype |
| T9 | EV-3 | GP-01, 02, 05 to 16 green on the old shape; P4, P6, P12, P19 | boundary tests for GP-08, 10, 11 with today's verdicts before D18; new gate or forecast axes on consolidation. Fixes that unblock a landing or stop lost work are done now (amended, see Amendment 1) |
| T11 | EV-3, EG-12 | T21; the retire lists per directory and gate | new tier-1 tests whose verbs name lanes or topologies |
| T12b, T12c | CH-1; CG-7, CG-8 | T3, T12a; GP-33, GP-34 at the boundary | additions to the Python charter; equivalence rows against Python answers [PLAN-F12] |
| T10b | CH-2 | T10a writes the lock in the shape of the aggregated read, digests of lifecycle and guards included [ARCH-13] | a lock format of core's own |
| T14 | follows T11, T12c | converter scenarios per starting shape; T22 | migrations for stores T11 deletes |

**Rule for T5d, T19 and T6** [PLAN-F2]: each lists its change on the Events side and the move of `core-pin.json`. Otherwise a bound writer judges by older rules than core.

**Requests to make, with their bars.** To Events: EV-0, EV-1, EV-2 as stated; D37 and D41 at once; EV-2 as soon as D28 and D36 are ruled, since no probe shortens it [PLAN-F4]. To Charter: CG-7, CG-8, CG-9. Seven steps need a change outside core: T4b and T16b (`OP:`), T6, T7, T8 (`EV:`), T12 (`CH:`), T5 and T19 (the orchestrator). Each names its pin bump.

## 6. Track D

In the order of what each releases.

| Decision | Question | Default | Proceed on the default | Holds |
|---|---|---|---|---|
| D17 | probes and the reading pass authorised | yes | n/a | every probe |
| **D42** (new; D22 with D6) | the release cut: reconcile core's rulings, which put the charter switch in 4.0.0, with Charter's sequencing (amended, see Amendment 1) | core's standing rulings: 4.0.0 waits for the charter leg | no | what lands before 4.0.0; T12c, T14 |
| **D37** (new) | name the condition for the first final `mission-write` release: D28, the envelope and the lifecycle input settled (amended, see Amendment 1; the pre-final line holds by ruling) | hold | yes: a message | T8a's contract; EG-2 |
| **D41** (new) | Events' migration step 4: let it land, or stop it | let it land: the direction was ruled on 2026-11-06 (amended, see Amendment 1) | yes | T8b-1 in full |
| D33 | the catalogue and the rules for agents | yes | T16a, T17, T18 need no ruling | T16b only |
| D28 | principal and agent | two fields | yes: additive | T19a, T7b, EG-9 |
| D36 (restated) | who interprets the pack lifecycle for ledger-pure guards: core alone, or also the writer; how a Mission pins it; who judges the join | core for every guard now; the writer also, from the same artefact; pinned by digest in the lock | T7a yes; T7b no | T7b, EG-10 |
| **D38** (new) | is the lifecycle selectable per mission type in 4.0 | state names are data in envelope and fold; 4.0 ships one lifecycle | T7a yes | T6b |
| D1 with D2, D30, D16 | where the ledger lives | none (section 7) | T8b-1 yes | T8b-2, T9, T11, T14, T15, T20 |
| D35 | `done` derived; landing observed with a persisted witness | yes | no | T6b |
| **D40** (new) | who owns Rule L for readers other than the CLI | the Events fold, through a git port; TA-10 until then | yes | T6b, EG-12 |
| D3 with D29; D18 | integration on approval; the landing guarantee | as in `14` | no | T9 |
| **D39** (new) | Charter authority: tracked file or service; AC-33 per service | ruled for core on 2026-10-20: core's file until the 1.0.0 remote cutover, the service after it (amended, see Amendment 1; the former default said the tracked file) | no | T12c |
| D19, D7 | a committed bundle as a view; narrowing | as in `14` | no | T12c |
| D8, D15, D25 | Missions in flight; superseding records as sets; end of support | as in `14` | no | T11, T21 |
| D9, D24; D10 | upgrade floor; baseline cut; tool rows | as in `14` | no | T14, T22; T13 |
| D11, D34 | API 2.0 or minors; self-approval | as in `14` | T19b yes | T19c, T15, TA-4, TA-6 |
| D12, D13, D32; D31 | acceptance; strategy; the pin; `mission_number` | as in `14` | no | T9; T6b |
| D27 (changed) | custom types in old formats; the guard set | the closed set is the list of built-ins, not of all guards; four guard classes [ARCH-03] | yes | T4b, T10a |
| **D43** (new) | who accepts T18's time per pull request | accept | yes for the first five guarantees; a named budget before the rest (amended, see Amendment 1) | T18 |
| **D44** (new) | the most dual arrangements on one candidate line | three; the charter shadow stays apart from T8b-2 to T11 | yes | the overlap of T12b |
| D14, D20, D26 | as in `14` | | | |

**Ruled already.** D4 (R22), D21 (R22), D23 (R23), D5 as far as the nine names (R24; D38 asks whether they are a closed set), the direction of D6 (R22), R25 for D1's first half.

**Need evidence first** [RES-06]. D1: P11b, P11c, P17 and P9 **before** the ruling. D3: P4 and P19. D18: P6. D8: P10. D36: P18 and both repositories' records. D39 and D19: a reading of the charter repository (P5, first in its order). D22's premise that the changing contracts are below 1.0 is false for the orchestrator API, at 1.31.0 [RES-06]; D42 replaces it.

## 7. The open point: where the ledger lives

**What the squad found.**

- `13` credits (B) with `EV:` ADR-0007. That record decides a commit built from git objects onto a branch of one Mission, with no checkout [ARCH-05, RES-02]. It supports the technique, not the option.
- Both repositories accepted a ledger as a blob on a Mission-scoped branch. D1 therefore has four options: (B) one ref per repository; (D) a tracked file on a checked-out Mission branch; (E1) the Mission branch, written by ref, never checked out; (E2) a sibling branch per Mission, which is today's explicit coordination branch and RES's (B′).
- Under (E1) the lagging checkout charged to (D) is absent. (B) adds contention of every Mission on one ref.
- Locally [RES-04]: a plain push carries no ledger shape; a default clone fetches a branch and not a `refs/spec-kitty/*` ref; where a remote refuses the ledger ref, `push --atomic` refuses the work too.
- Rule L holds everywhere, but a squash landing of ordinary size is not observable from the tip one commit later [RES-05]. A witness event is required.

**Disagreement kept.** `13` recommends (B) on a condition. ARCH proposes (E1) as the incumbent and recommends none. RES finds (B) below its evidence. I set no default. The planning incumbent is the location the accepted records name, because T8b-1 binds there under every outcome and a move is three values and one copy of history [ARCH-07].

**Proceed regardless.** Tracks N and NT, T8a, T8b-1, T6b, T7b, T12, T13. **Wait.** T8b-2, the bookkeeping and attachment design of T9, `sync` and whether it is atomic, the extent of T11, then T14, T15, T20.

**What decides.** P11b and P11c (does the ref shape pass forge rules, forks and agent credentials), P17, P9. P1 runs only if (B) is still alive.

## 8. Order and risk

**Critical path** [PLAN, inferred]. D17 → P11b, P11c, P17, P9 → D1 → EV-3 → T8b-2 → T9 → T11 → T14. Beside it: D28, D36, D38 → EV-2 → T7b. A third: CH-1 → T12b → T12c. Work in core shortens none of them.

**Parallel tracks.** Tests (T16a, T17, T18); surfaces (T5a to T5d, T19); types (T4a, T4b, T7a, T10a); charter (T3, T12a); tools (P3, T13); the requests to the two services.

**Two at once.**

| What | From | To |
|---|---|---|
| guard evaluations | T4b | one candidate |
| writers of the ledger | today | T8b-1 |
| interpreters of the lifecycle | T7a | stays two by design after T7b, held by one corpus |
| identity readings | T19b | T19c |
| Mission shapes | T8b-2 | T11 |
| charter answerers | T12b | T12c |
| rule sets across repositories | today | T7b |

**Irreversible.** T11 after a release. T14. T6b after consumers read a candidate. `mission-write` 1.0.0, once cut.

**The release cut (D42).** Core is at `4.0.0rc9` (`pyproject.toml:3` [read]).

| Cut | 4.0.0 ships after | Breaks after general availability |
|---|---|---|
| (a) everything first | T14 | nothing; but it waits for EV-3, CH-1 and D1, and contradicts Charter's plan for T12c |
| (b) the consolidated present shape | tracks N and NT, T8b-1 | the Mission shape (T8b-2 to T11), the charter switch, the baseline cut: a later major |
| (c) the new shape without the charter switch | T11 | activation stores; T14's converter is written twice, or T14 waits |

PLAN recommends none; RES shows that (a) cannot hold with T12c as Charter plans it. I recommend none either: it is a product ruling. The tracks hold under each. *(Amended, see Amendment 1: cuts (b) and (c) contradict core's standing rulings of 2026-10-20 and 2026-10-31.)*

**Wasted if started in the wrong track.** The coordination write under a ruling for (B) or (D) on a checked-out branch; Java guards ported before T7b; tier-1 tests that name topologies; additions to the Python charter; migrations before T14.

**A stop rule** is missing: what ends the candidate line if P11b, P17 or P4 fails late. D42 should carry it.

## 9. Changes from `14`

| Item | What changed | Cause |
|---|---|---|
| T7 | no new definition document. T7a: core reads Charter's `lifecycle` kind now; T7b: the writer | ARCH-01, RES-01 |
| "three copies" of the lane machine | four; the fourth is the target | ARCH-01 |
| D36 | restated; format owned by Charter | ARCH-01, RES-01 |
| D27, P7 | "closed set of nine guard kinds" dropped; four guard classes | ARCH-03 |
| D38 | new: state set closed or data, before T6b | ARCH-02 |
| D1 | four options; (B) loses its citation; P11 split; `--atomic` is a choice | ARCH-05, RES-02, RES-04 |
| T8b | split in T8b-1 and T8b-2; "none finishes the present strangler path" removed | ARCH-07, PLAN-F1, PLAN-F5 |
| T8a | waits for `rc.3`, a pin and a binding, not for "a release" | RES-03, PLAN-F1 |
| D37, D41 | new: the contract freeze; step 4 | ARCH-06, PLAN-F5 |
| T6 | split; T6b waits for EV-0 | PLAN-F3 |
| T5, T19 | T5a to T5d; T19a to T19c; T7 no longer waits for enforcement | PLAN-F8, PLAN-F9, PLAN-F4 |
| T1, T16 | T1 as first issued, T1b added; T16a, T16b | PLAN-F6, PLAN-F7 |
| T10 | T10a with a core-written lock (TA-9), T10b; ordered after T8b-1 | PLAN-F10, ARCH-12, ARCH-13 |
| T12 | T12a to T12c; oracle is Charter's scenario set, not corpus equivalence; after general availability by Charter's plan | PLAN-F12, RES-03 |
| T21, T22 | named releases become steps | PLAN-F11 |
| D22, D6 | merged into D42; the "below 1.0" premise dropped | PLAN-F13, RES-06 |
| D35, AC-30 | a witness event is persisted and re-verified: "evidence to re-verify, never state" | RES-05 |
| D40 | new: one owner of Rule L | ARCH-04 |
| AC-24 | two parts: the tool writes the target only at `land`; a landing it did not make is observed, and blocks `close` until a named human accepts or overrides (S-31, new) | ARCH-09 |
| AC-26 | kept by digests in the tracked activation file (S-32, new) | ARCH-10 |
| AC-33 | stated per service (D39); a shared prefix is trusted, the writer judges per clone | ARCH-08, ARCH-16 |
| P17, P18, P19; P10 | new; P10 gets a method | RES-07, RES-09, RES-06, RES-08 |
| sizes | no step rests on a line count | RES-10 |

Not adopted as proposed: PLAN-F5 option (ii), stopping step 4. Its premise, that the by-ref write is deleted under every outcome, rested on the two-option frame that ARCH-05 and RES-02 found wrong.

## 10. Limits

- Nobody built or ran either service. "Carries the write service" rests on release metadata and a workflow file.
- No release asset was downloaded; the one request made answered 401.
- The maintainers of Events, Charter and the orchestrator were not asked. Every gate date is theirs.
- Whether core's pack loader can read a `lifecycle` kind, and whether `guard/1` with built-ins covers the Python chains, is unchecked (P7, P18).
- The charter repository was read in part: about a dozen records, by three readers.
- P14 used synthetic tips on one repository. Who has Missions in flight is unknown.
- The end size of core was not recomputed.

**What would change this plan.** A ruling that the work-package lifecycle is fixed removes D38 and shrinks T7b. A P11b result that an extra ref passes forge rules and forks brings (B) back as a default. A Charter plan that moves the cutover before 4.0 makes cut (a) possible. A P17 failure in a supported agent's cloud mode reopens "no fallback writer".
