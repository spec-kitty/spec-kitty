---
doc_status: draft
updated: '2026-11-28'
---

# 14. Revisions to the target, dispositions, obstruction map, roadmap and decisions

Consolidator K7, profile `planner-priti`. The profile produces work packages; the envelope forbids them, so this is a proposed sequence only. Nothing is scheduled; the architect decides. The first edition (`01` to `09`) is not edited (R27). Inputs: `10` to `13`, CH2 (`challenge/extension-challenge.md`), E2 (`state/E2-event-sourced-design.md`). `14-revisions.csv` holds every row (169), with more than is printed here.

Tags: [read] is mine at head; [relayed X] is a statement of the named input, not re-checked; [inferred] is my synthesis. "Ledger" is the event ledger, which the first edition called "the record". New ids continue the first edition's: T16 to T20, P11 to P16, O59 to O77, D28 to D36, AC-28 to AC-36, S-24 to S-30.

## 1. Conclusion

1. **Three first-edition decisions are already ruled and are withdrawn as questions.** D4: the writer is the Events write service (R22). D5: the nine state names stay (R24). D21: other systems consume events through Events (R22). Four more are ruled in their direction and keep only a residue: D6 (a date), D11 (a version number), D23 (an order), D19 (a narrower question).
2. **Of 27 decisions: 13 stand, 8 change materially, 3 become unnecessary, 3 need additional validation. Nine are new** (D28 to D36). Section 6 lists each.
3. **One thing is open at the centre and is carried as open.** Whether the ledger is a ref no checkout holds, or a tracked file on the Mission branch, is not settled: when a pull request is merged on a forge, or comes from a fork, the ref does not travel with the work [relayed `13` §5]. D1 and D2 are now one decision. Section 5.3 says which steps proceed regardless and which wait.
4. **Order, plainly.** Three phases of test-suite work precede every structural step from T4 on: the register and rules, one test driver, and boundary tests for the guarantees held today only below the boundary. Tests retire with each step, as a set. Control-surface consolidation that only reroutes existing entry points precedes the structural main line; identity precedes independence; ledger-computable guards move once, with the lifecycle definition (section 5).
5. **The unlock moves.** T8 was the unlock; it is now the step that waits. Fifteen steps and every probe do not depend on D1; they hold most of the consolidation and none of the large deletion.
6. **Two first-edition positions fall, two rules are added.** "No native process on the per-command path" (R22) and "six states" (R24) are withdrawn. Added: git facts are observed, never recorded as state; a decision is judged once, a git fact is observed again.

Confidence: high on points 1, 2 and 4; medium on the sequence after T7; low on the charter system, which the extension did not open.

## 2. The revised target in one page

**Intended target.** A line that depends on an open decision says so.

| Concept | Carried by |
|---|---|
| Mission | a Mission branch holding `kitty-specs/<slug>/`: planning artefacts, which state intent only |
| Work package | a branch cut from the Mission tip (stands; integration on approval is conditional on D3 and D29) |
| Event ledger: the one authority for operational state | one stream per Mission keyed on `mission_id`, one envelope, append order, written only by the Events write service. **Location open (D1):** (B) one ledger ref per repository that no checkout holds, with attachments in its tree; or (D) a tracked file on the Mission branch |
| Operational state | derived: a fold of the ledger plus observation of git objects; held in memory or an untracked cache; never committed |
| Work-package lifecycle (R24) | one definition as data: the nine state names, edges, guards per edge, required evidence. No sentinel states. Force is a separate override event |
| Mission lifecycle (R24) | steps and their guard lists from the mission type, compiled by Charter into `type.lock.yaml`; fixed outer states (created, accepted, cancelled, closed, reopened) |
| Acceptance | one event naming the accepted commit and the commits listed as unreviewed |
| Landing | one compare-and-swap of the target. **Observed from git, not recorded** (Rule L of `13`); `done` is derived (D35) |
| Identity | two asserted fields on every event: the principal that delegates and the agent that acted (D28) |
| Governance | the Charter service, reached through the seam `charter.offering.api`; the Python charter in core is transitional |
| Telemetry | untracked local files; no guard reads them |

```
Interfaces      CLI | generated agent commands | programmatic API
                parse, call one operation, render; supply no fact the operation can observe
Coordination    one operation per governed transition: create, set up plan, finalise,
(core)          claim, submit, claim review, verdict, cancel, override, accept, land,
                close, advance step, rebuild projection; `decide`; `sync`; the acceptance
                listing; guards that need git or a reported check
Execution       branches, worktrees, tool surfaces, checks, git mechanics of integration
(core)          and landing; holds no state
Events service  envelope and registry; append with an expected stream version; the generic
                interpreter for ledger-computable guards; fold and read API; attachments;
                upcasting of old rows
Charter service packs, activation, precedence, organisation floor, mission-type content
Packs | Git     content | branches, the target, transport
```

Design rules, revised:

| Rule | First edition | Now |
|---|---|---|
| R-a | no mutable Mission state in any working tree | **Split.** No operational state outside the ledger: ruled (R25). "Not in a working tree" holds under (B) only: open with D1 |
| R-c | no native process on the per-command path | **withdrawn** (R22). Replaced: a service is the single writer of its store; the CLI fails closed with a named code; no fallback |
| R-f | (new) | git facts (landed, integrated) are observed, never recorded as state |
| R-g | (new) | a decision is judged once, at its operation; a git fact is observed again by the same function |

R-b and R-e stand; R-d stands under (B) and has no subject under (D).

**One authority under either location (R25).** Under (B) it is the repository's ledger ref; a clone's or a fork's unshared events are provisional until joined by replay. A fork's Mission then leaves no record upstream unless D30 provides an import: a gap in coverage, not a second authority. Under (D) it is the file at the Mission tip, then in the target tree.

**Transitional, with ends.** The Python appenders and core's Python interpreter of the lifecycle (T8b); `meta.json` fields written from events (end of T6); an export of `status.json` for outside readers (one release candidate); old-format Missions read through the Events upcaster (T11); API evidence flags accepted and ignored (one minor); a both-shapes parameter on the test driver (T11); the Python charter behind the seam (T12).

## 3. Statements of `04` and dispositions of `06` that change

### `04`: target statements

| Statement of `04` | Status | Reason |
|---|---|---|
| Choice 1: the record is on a ref no checkout holds (§1) | **needs validation** | forge and fork flows; D1 with D2 |
| Choice 2: one branch per work package | stands | GP-02 must be restated first |
| Choice 3: integration on approval | stands, conditional | D3; and D29: may an unshared approval move the branch |
| Choice 4: landing is tree equality and one compare-and-swap | stands, extended | landing is observed; under squash by absorption, not ancestry |
| F3: the guards move into the Python events package, in process (§5) | **withdrawn** | R22; core's own record names the Java service the canonical writer (`docs/adr/4.x/2026-10-22-1-*.md:98` [read]) |
| "Events system: all guards" (§4) | changed | ledger-computable guards at the writer; git and reported-check guards in the one core operation |
| Six states, `blocked` as a flag (§6, §7) | **withdrawn** | R24; its argument was the cost of porting each state twice, which one definition removes [relayed `13` §7] |
| Charter delivery: a committed compiled bundle, no daemon (§6, §7) | **needs validation** | R22. The charter repository's accepted record is a daemon that serves every read and fails closed (`spec-kitty-charter:docs/adr/0011-*.md:3` [read]). A committed bundle may stay as a view |
| API 2.0 of about 8 verbs (§6) | changed | R23: the verbs stay as adapters; the second implementations go |
| Eight stores (§9) | changed | four categories (`13` §4); feedback, both matrices and the retrospective are attachments of events under (B) |
| S17: the produce seam is given up; consumers read the ref (§10) | changed | consumers read through Events; removal is a sequencing step |
| F7: no import of Missions in flight (§5) | changed | see D8 |
| Name map for old state names; local-file adapter (§11) | **withdrawn** | no renaming; the labels flip: the Python appenders are the transitional arrangement |
| Core falls to about 147,000 lines (§8) | **needs validation** | not recomputed |

### `06`: dispositions

| Id | First edition | Revised | Reason |
|---|---|---|---|
| M3.1 nine lanes, sentinels, force | simplify to six | **retain the states**; remove the sentinels; force becomes an override event | R24 |
| M3.2 three state machines | consolidate into the Python package | consolidate into one definition as data, interpreted at the Events service | R22, R24 |
| M4.1 status log as a tracked file | replace | **needs validation** | D1 |
| M4.3 produce seam | remove, by decision | remove, by sequence, after the read service reads the ledger | D21 unnecessary |
| M4.4 Java write service on the CLI path | investigate further | **retain: intended**; binding it is the step | R22 |
| M5.1 Python charter in core | replace by a bundle reader | transitional; replaced by the Charter service through the seam | R22 |
| M5.4, M5.5 context state; per-worktree charter daemon | remove | **withdrawn as stated; needs validation** | R22; the daemon and first-load state in core are the accepted design of the charter repository |
| M6.2 `orchestrator_api` | replace by about 8 verbs | consolidate: thin adapters over the same operations | R23 |
| M7.3 rollback authority, run record | remove | **needs validation** (P12) | holds only while landing is one ref update |
| M7.7 owned-file evidence; independence | one guard in the events system | evidence is observed from git in core; independence at the writer, **after** identity | `12` §5 |
| M8.4 shim registry and its gates | remove | keep the schema as the register of transitional arrangements | [relayed TD] |
| M8.6 import of Missions in flight | investigate further | record by upcaster and adoption; workspace shape as D8 | `13` §10 |

Five smaller changes (M2.3, M3.5, M4.2, M7.8, C25) and two more statements of `04` are in the CSV. All other dispositions stand; those of M1 and M7.1 on the condition that GP-01 to GP-16 are green at the boundary first.

## 4. Obstruction map (`05`): added and changed

| Id | Class | Obstruction (current implementation) | Removed by |
|---|---|---|---|
| O59 | tests | 27% of test functions reference a private symbol; 5% enter through the CLI alone | T17, T18; per step |
| O60 | tests | about 850 test files write the layout by hand; one shared factory fails 1,150 files at collection on one vocabulary change | T17 |
| O61 | tests | 85 of 345 gate files die or fail with no invariant violated; meta-gates guard the gate set | T16; per step |
| O62 | tests | 30 ratchets with no owner or end; deleting a test file is itself gated | T16 |
| O63 | tests | the rules for agents price removal above addition | T16 (D33) |
| O64 | tests | 9 guarantees held only at function or gate level, 2 nowhere; 9 capabilities with no entry | T18 |
| O65 | tests | the scenario, integration and e2e tiers run nightly; two scenarios use the weaker door | T17, T18 |
| O66 | tests | about 490 test files reach Python charter objects; the conformance corpus holds about 50 activation cases | before T12 |
| O67 | tests | the migration registry is process-global in tests | before T14 |
| O68 | surfaces | core has no application layer: the command function is the operation; five sites capture printed output | T5 |
| O69 | surfaces | the one external client records every transition under one actor; two identity models coexist | T19 (D28) |
| O70 | surfaces | the API verb for landing was renamed with no alias; both known clients call the old name | T5 |
| O71 | surfaces | undeclared contracts: `--json` output, 56 printed git remedies, 62 environment variables, three of which lower a guard | T5; T15 |
| O72 | state | Mission-level state is outside the ledger: acceptance, discard, retarget, settlement, step position | T6 |
| O73 | state | the vocabulary is disordered: four row shapes, 14 kinds unread or unwritten | T6 |
| O74 | state | legacy history is not a chain a strict writer accepts: 268 discontinuous logs; 2,907 approvals without a stamp | T8b (P13) |
| O75 | state | the ledger ref does not travel with a pull request or a fork; its push can be refused by a forge rule or a sandbox | **D1** (P11) |
| O76 | state | lifecycle operations write four documents on a code-carrying branch | T8b, T9 |
| O77 | state | no owner yet: identity, the format of the lifecycle definition, the join at `sync`; the write-service pin is not vendored (`pins/README.md:33` [read]) | D28, D36; T8a |

Figures are relayed: O59 to O67 from `10` and `11`, O68 to O71 from `12`, O72 to O76 from `13`.

Changed: **O16** becomes "the service is not yet bound" (incomplete extraction, R22). **O12** keeps "three copies" and loses "too many states". **O43** loses its challenge of "no Python fallback writer". **O47** is removed by sequence, not by ruling. **O41** and **O42** are widened by O59 to O63. **O01** stays the root for workspaces and landing; its remedy is open (D1). None is withdrawn.

## 5. The revised sequence

### 5.1 One table

"D1": whether the step waits for the decision on the ledger's location.

| Step | What, revised | Status | Waits for | D1 |
|---|---|---|---|---|
| P1 to P16 | probes (§5.4) | 6 new, 6 changed | D17 | no |
| **T16** | register of gates and ratchets (class, owner, end); four ratchets frozen; the catalogue GP-01 to GP-41 ratified, its nine gaps filled; the rules for agents replaced (`11` §4 A, §5) | new | D33 | no |
| **T17** | one test driver in the per-pull-request tier; its verbs are the operations of §2 (`11` §4 B) | new | T16 | no |
| **T18** | boundary tests on today's implementation: first GP-02, GP-09, GP-13, GP-18, GP-28, then the partly covered ones (`11` §4 C) | new | T17 | no |
| T1 | as issued, plus: stop writing the frontmatter mirror; stop committing `status.json`. Keeps the shim-registry schema | changed | nothing | no |
| T2, T3 | as issued | stand | nothing | no |
| T4 | as issued, but the two guard paths differ in message form: fixed first; the parity test's direction is reversed | changed | P7; GP-25, GP-26, GP-29 (T18) | no |
| **T5** | **split.** One landing executor, the verb alias, one claim sequence, stubs removed, no output capture (`12` S1 to S5); guards that need git or a check move into the operations (S6a) | changed | T2, T17 | no |
| **T19** | identity on every transition (S7); then independence in the one verdict operation, reporting first, enforcing after a client release (S6b) | new | D28, T5 | no |
| T6 | **loses "six states".** One envelope, one stream per Mission, the vocabulary disposed of and completed; acceptance, cancellation and retarget as events; landing observed; readers use the projection (E-2, E-3, S8) | changed | P8, D35, T5 | no |
| T7 | **replaced.** The work-package lifecycle as a definition document; one interpreter at the service; a corpus owned by Events (E-4, S6c) | changed | D36, T19, T6 | no |
| T8a | the write-service release, its pin, the launcher and its refusal codes | new part | an Events release | no |
| **T8b** | the service writes the ledger for new Missions **at the decided location**; the Python appenders go in the same release; `sync` (E-5) | changed; merges old T7 and T8 | **D1**, P11, P13, T7, T8a | **yes** |
| T9 | work-package branches, `accept`, `land` as one compare-and-swap, no run record; the API version marker | changed | D3, D29, D18, D12, D13, D32, P4, P6, P12, T8b | **yes** |
| T10 | stateless `decide`; guards as data from the closed set; one type format | changed | T4, T6 (no longer T8) [inferred] | no |
| T11 | remove the old Mission shape as a set, **with its test directories and gates as sets** | changed | T9, T10, D8, D15, P10 | **yes** (its extent) |
| T12 | the charter switch; target form per R22; corpus rows first | changed, needs validation | T3, D6, D7, D19 | no |
| T13 | as issued | stands | P3, D10 | no |
| T14 | as issued; converter scenarios per starting shape first | stands | T11 to T13, D9, D24 | follows T11 |
| **T20** | fold the 34 parallel test homes; tombstones become one list of retired names with an end (`11` §4 E) | new | T11 | follows T11 |
| T15 | as issued | stands | T11, T14 | follows |

### 5.2 Do tests and surfaces precede, accompany or follow

| Structural step | Test-suite remediation | Control-surface consolidation | Reason | Risk of the other orders |
|---|---|---|---|---|
| T1, T2, T3 | accompanies | independent | small, reversible | none of weight |
| T4 | GP-25, GP-26, GP-29 **precede**; the table-identity tests retire **with** it | independent | 3 of 15 failures in the experiment were a real defect | structure first: the defect is lost |
| T6 | GP-18, GP-19 (without a planted row), GP-23, GP-24 **precede** | T5 **precedes** | new events must be written from one operation each, not from three doors | surfaces after: each new event gets three writers |
| T7 | **accompanies**: the corpus is built with the definition | T19 **precedes**; S6c **is** this step | the corpus cannot exist before its format; independence at the writer refuses every approval of a client that sends one actor | independence first: the one client breaks by design |
| T8b | GP-21, GP-22 **precede**; the test of an untravelled ledger **accompanies** | T5 **precedes** | the service is bound at one call site per operation | tests first in full: that failure mode cannot be written before the design |
| T9 | GP-01, GP-02, GP-05 to GP-16 green on the old shape **precede**; the same tests judge both shapes **with** it | the landing reroute of T5 **precedes** | the replacement gets one caller surface and an oracle | structure first: nothing tells a regression from a rename |
| T10 | GP-27, GP-28 **precede** | `advance step` as a function **precedes** (T5) | GP-28 sits on the run cursor today | the guarantee goes with the cursor |
| T11 | the guarantees green on the new shape **precede**; about 5,000 tests and 29 gates retire **with** it; T20 **follows** | all **precede** | a set is retired only against a list | a verdict per test on thousands of failures |
| T12 | corpus rows in the charter system **precede**; Python-object tests retire **with** it | `activate governance` **accompanies** | the corpus is the only oracle that survives the move | 490 files fail with no verdict |
| T13, T14 | GP-35 to GP-39 **precede**; per-migration tests retire **with** T14 | independent | data changes one way | an identity or a user edit lost in the field |

**The general answer.** T16 to T18 precede every structural step from T4 on; T1 to T3 may run beside them. T5 precedes the main line from T6. Neither is "first" in full [relayed CH2 §6]. Tests written first pin today's doors unless the driver's verbs are the target operation names: T17 is where "tests first" and "surfaces first" are the same work. Three verdicts (GP-08, GP-10, GP-11) change by decision D18. Three failure modes of the new design cannot be written before it. The independence guard cannot precede identity.

### 5.3 What the open relation between ledger and Mission ref stops, and what it does not

**Proceed regardless:** every probe, T16 to T18, T1 to T5, T19, T6, T7, T8a, T10, T12, T13. They change who writes, what is written and through which operation, not where the ledger is stored. `13` §11 states this for E-1 to E-3 and Rule L, which it recommends under both locations; for T7 and T10 it is my reading [inferred].

**Wait for D1:**

| Step | What waits | Under (B) ledger ref | Under (D) file on the Mission branch |
|---|---|---|---|
| T8b | the storage and `sync` | a push of a ref no checkout holds; the fork answer (D30) | written by commit; the Mission tip moves on every event |
| T9 | the design of `accept`; where lifecycle documents live | attachments in the ledger tree | bookkeeping paths defined at acceptance; the documents return to the code branch |
| T11 | its extent | coordination branch, placement seam, ordering rules and merge driver all go | the coordination copy goes; a join of the file by git stays |
| T14, T15, T20 | they follow T11 | | |

P11 decides. If the push fails in ordinary settings, (D) with Rule L is the coherent choice [relayed `13` §5]. Until then no step builds the ref adapter beyond a prototype, and none finishes the present strangler path.

### 5.4 Probes

| Probe | Status | What |
|---|---|---|
| P1 | changed | adds the per-stream token and whole-blob appends |
| P2 | changed | compares the Java guards with the lifecycle definition, not with core |
| P5 | changed | adds the unread command bodies |
| P7 | changed | against the closed set of nine guard kinds |
| P9 | changed | adds: a provisional event that already moved a branch |
| P10 | changed | adds: who works through forks; unknown API callers |
| P3, P4, P6, P8 | stand | |
| **P11** | new | `sync` against a remote with a rule on every branch, from a sandbox with restricted credentials, and against a fork: D1 |
| **P12** | new | an interrupted single-swap landing whose ref another actor then moved: M7.3 |
| **P13** | new | strict replay of the 268 discontinuous logs through the upcaster and an adoption event |
| **P14** | new | cost of finding the witness commit on the target's first-parent history |
| **P15** | new | a larger sample of "retain" tests; the 21 strict `xfail` markers read one by one |
| **P16** | new | the landing reroute against the API conformance fixtures; self-approval through `agent status emit`; per-agent ids from the client |

## 6. The decisions (`09`)

### 6.1 D1 to D27

| Id | Status | What changes, and why |
|---|---|---|
| D1 | **changes materially** | Ruled: no competing copies of operational state (R25). Open: (B) or (D), as one decision with D2, after P11 |
| D2 | **changes materially** | merged into D1; "`sync: auto`" does not cover a forge merge or a fork |
| D3 | **needs additional validation** | still open. New sub-question D29. P4, and P9 as widened |
| D4 | **unnecessary: ruled** | R22. The default (library) is withdrawn. What remains is a dependency: T8a |
| D5 | **unnecessary: ruled** | R24. The states stay. Whether `done` is derived is D35 |
| D6 | **changes materially** | Direction ruled (R22 with R7): the Charter service is the destination; the Python charter is transitional. Left: the date of the switch against 4.0.0, with a stated end (R17) |
| D7 | stands | implemented in the Charter service, not in Python |
| D8 | **changes materially** | split. Record: old logs are read through the Events upcaster and continued after an adoption event (GP-09 applies). Workspace shape: default still "land on the last release with `consolidate`" |
| D9, D10 | stand | |
| D11 | **changes materially** | "About 8 verbs" is ruled out as an aim (R23). Left: whether the breaking set (evidence flags, `done`, the verb name) is API 2.0 or 1.x minors with notices |
| D12 | stands | "a named human" presumes the principal of D28 |
| D13 | stands | three default strategies exist across doors today |
| D14 | **needs additional validation** | C20, C26, C28, C31 have no guarantee in the catalogue; one is written before a step touches them |
| D15 | stands | one challenge fewer ("no Python fallback writer"); one set more: the test rules (D33) |
| D16 | stands | has a subject under (B) only |
| D17 | stands | extended to P11 to P16 |
| D18 | **needs additional validation** | It now decides the expected verdicts of GP-08, GP-10 and GP-11 in the boundary suite. P6 first |
| D19 | **changes materially** | The premise "no charter service at read time" contradicts the intended service (R22). Left: whether a committed bundle stays as a view. Needs the charter repository read |
| D20 | **changes materially** | adopted through the register of T16; nine constraints and seven scenarios are added (§7) |
| D21 | **unnecessary: ruled** | R22; core's accepted record makes the ledger the publication seam (`docs/adr/4.x/2026-10-13-2-*.md:104` [read]). The seam's removal is sequenced; its registrants' owner is still asked (P10) |
| D22 | stands | |
| D23 | **changes materially** | The principle is ruled (R23). The guards move in three groups (T5, T19, T7); the notice periods fall under D11 and D28 |
| D24 to D27 | stand | D27: the guard kinds are the closed set of `13` §8 |

### 6.2 New decisions

| Id | Question | Default proposed | Gates |
|---|---|---|---|
| D28 | Identity: principal and agent on every event, or a declared trust level for orchestrators | two fields | T19, T7 |
| D29 | May an approval not yet shared integrate work into the Mission branch | yes; one rejected at a join is listed at `accept` | T9 |
| D30 | Forks: import by replay, a sealed copy in the branch, or not supported in 4.0 (under (B) only) | not supported as the floor; import by replay as the mechanism | T8b |
| D31 | `mission_number`: retire as stored state, or derive from landing order | retire | T6 |
| D32 | May `mission.accepted` pin the accepted commit, which then survives branch deletion | yes | T9 |
| D33 | Adopt the guarantee catalogue and the rules for agents of `11` §5, replacing the test rules in `CLAUDE.md`, the charter and `DIRECTIVE_041` | yes | T16, and through it everything |
| D34 | May a Mission be accepted with self-approved work packages | yes, recorded and shown at `accept`; a project may forbid it | T19 |
| D35 | Is landing observed and `done` derived, removing one recorded transition from a valued lifecycle (R24) | yes | T6 |
| D36 | Owners: the format of the lifecycle definition; the join at `sync`; whether a second direct client of the write service is in contract | Events owns the format; core drives the join and Events judges; not in contract until identity exists [inferred] | T7, T8b |

### 6.3 Revised order

D33, D17, D28, **D1 with D2** (after P11; with D30), D35, D36, D3 with D29, D18, D15, D22, D8, D25, D9, D24, D27, D6, D19, D7, D11, D12, D34, D13, D32, D31, D10, D16, D20, D14, D26. Withdrawn: D4, D5, D21. D23 needs no ruling beyond R23.

D1 is no longer first. It gated every later step; it now gates T8b, T9 and T11, and twelve steps come before T8b.

## 7. Constraints and scenarios (`08`)

Nine constraints (AC-28 to AC-36) and seven scenarios (S-24 to S-30) are added; eleven change or become conditional. The CSV has all; those that carry a ruling or an open decision follow.

| Id | Status | Statement |
|---|---|---|
| AC-11, AC-13, AC-14; S-22 | conditional | hold under (B); restated if D1 is (D) |
| AC-12 | changed | a projection is never committed and never a fallback |
| AC-28 | new | an adapter supplies no fact the operation can observe |
| AC-29 | new | no operational field is read from a planning document or a projection |
| AC-30 | new | no event asserts a git fact; a cached witness counts only when re-verified |
| AC-31 | new | lifecycle rules are data; no legal-edge table outside the interpreter |
| AC-33 | new | a service is the only writer of its store; the CLI refuses with a named code when it is absent |
| S-09 | changed | a verdict by the implementing agent is recorded as a self-approval and does not count as independent; equal principals are allowed (D28, not D4) |
| S-17 | changed | a row no longer legal is recorded as rejected at the join; its integration is listed at `accept` |
| S-24 | new | a pull request is merged on a forge, by merge, squash or rebase, with no tool run: a fresh clone reads the Mission as landed; an unaccepted tip reads "in the target, not accepted" |
| S-26 | new | every projection deleted: no answer changes. The ledger deleted: the tool refuses |
| S-27 | new | an approval that names no commit authorises no landing, for adopted old streams too |
| S-28 | new | the write service is absent: a state-changing command refuses with a named code; nothing is written |
| S-29 | new | one orchestrator delegates two agents: the approval is independent. In single-agent mode it is a self-approval, shown at `accept` |

## 8. Limits

- I ran no experiment. Figures are relayed from `10` to `13`; references marked [read] are mine.
- The charter repository was read in one record. Rows on T12, D6, D19, M5.4 and M5.5 need validation.

**What would change this.** A P11 result that the push works in ordinary settings makes (B) the default. A ruling that an orchestrator is a trusted principal takes T19 off the path of T7. A larger sample in which most "retain" tests survive unchanged shrinks T18.
