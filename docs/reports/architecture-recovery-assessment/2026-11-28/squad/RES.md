---
doc_status: draft
updated: '2026-11-28'
---

# Review squad, research lens (RES)

Reviewer RES, profile `researcher-robbie`. The profile ends in a research report with recommendations; the envelope wins where they differ (no implementation, nothing posted). I recommend; the architect decides. Facts are dated 2026-11-28. Tags: [read] at head, [executed] with the command kept in `RES-findings.csv` or below, [inferred]. EV = `/home/user/spec-kitty-events` (head `646e330b`, 2026-11-27); CH = `/home/user/spec-kitty-charter` (head `06cdfbe94`, 2026-11-28); OP = `/home/user/spec-kitty-open-packs` (head `f9a55751`, 2026-11-25). Scratch: `/tmp/claude-0/-home-user/8e7878bc-ed16-58f9-9a0e-caec07f98b23/scratchpad/ar-RES/`.

## Verdict

1. The diagnosis is well evidenced for core. The plan's statements about the two services are not: they rest on one charter record and two events files, and three of them are wrong as fact.
2. **The work-package lifecycle as data already exists.** The charter repository accepted it on 2026-11-02 and the foundation pack ships it. The assessment never cites it. T7 and D36 must be rewritten around it.
3. **Option (B) is credited with evidence it does not have.** The events record cited for it decides something else: a per-Mission coordination branch, kept by an operator ruling of 2026-11-06.
4. **"Waits for an Events release" is out of date.** The write service has been released since 2026-11-01. What is missing is a newer candidate, the pin and the binding.
5. **The charter switch is not a 4.0 step by the charter repository's own plan.** D6 is largely answered there.
6. Two quick probes were run. The local half of P11 is settled. P14 shows that "landed" cannot be observed from the tip for an ordinary squash landing; a cached witness is required, not optional.
7. D18, D3 and D22 carry more weight than their evidence. D22 rests on one false relayed claim.
8. Three decisive questions have no probe: whether the service binaries can run where agents run; who the users in flight are; whether the three existing transition tables agree.
9. Sizes: the present size is measured and reproduces. Every end size is an estimate that the extension did not recompute.
10. Confidence: high on the service facts (read and release metadata); medium on the two probes (one repository, synthetic inputs); low on anything about users.

## 1. Findings

### RES-01 (major). The lifecycle definition exists, with an owner, outside the assessment's view

What. `14` §5 T7 proposes "the work-package lifecycle as a definition document; one interpreter at the service", and D36 defaults to "Events owns the format". Already decided and built elsewhere:

| Fact | Reference |
|---|---|
| A `lifecycle` kind: states, transitions, guards, events; one per pack, read through the Charter service | `CH:docs/adr/0050-mission-types-and-lifecycles-as-declared-state-machines.md` decisions 17 to 19, Accepted 2026-11-02 [read] |
| The charter declares; the client (core) runs and enforces; the service runs no machine | same, decisions 1 and 2 [read] |
| A guard is an artifact implemented by an executable asset or a built-in, interface `guard/1`, failing closed | `CH:docs/adr/0054-guards-are-enforced-checks-implemented-by-executable-assets.md` decisions 1 to 4 [read] |
| The shipped artifact: nine states, 103 lines; five guards, each `implemented_by: builtin:*` | `OP:packs/foundation/lifecycles/work-package.lifecycle.yaml`; `OP:packs/foundation/guards/*.guard.yaml` [read] |
| Core reads none of it | `grep -rl "lifecycle.yaml\|\.guard\.yaml\|guard/1" src` in core: 0 files [executed] |
| The Java writer has its own table | `EV:service/command-cli/src/main/java/org/speckitty/commandcli/domain/authority/LaneMachine.java:19` [read] |
| The assessment cites neither record | `grep -rl "0050-\|0054-\|lifecycle.yaml"` over A, squad excluded: 0 files [executed] |

Why it matters. M3.2 counts three state machines. There are four tables: core's Python, the events Python package, the Java writer, and the pack artifact. T7 as written adds a fifth format. D27 and P7 assume "a closed set of nine guard kinds"; the accepted model is open (an asset per guard) with built-ins.

Proposed change. Rewrite T7: adopt the existing `lifecycle` and `guard` kinds as the format. D36 becomes one question: who interprets the artifact for ledger-computable guards, core (as ADR-0050 decision 2 says) or the Events writer (as `13` §7 wants). Either answer changes a record in one of the two service repositories; name it as a challenge under R1. P7 tests coverage of the Python guard chains by `guard/1` plus built-ins, not by a new vocabulary. Depends on: both services.

### RES-02 (major). Option (B) is not what the Events service accepted

What. `13` §5 marks (B) "fits R22: yes (`EV:docs/adr/0007-*`, Accepted)". `09` D1 and E2 use the same citation. ADR-0007 decides that the write service commits coordination status onto `refs/heads/<coord>`, the coordination branch of one Mission, by compare-and-swap, with no coordination worktree. It records the operator ruling of 2026-11-06: "the coordination branch stays the lifecycle home" (`EV:docs/adr/0007-write-service-commits-coordination-status-by-ref.md`, Context [read]). The contract has refusal codes for exactly that shape: `COORDINATION_REF_MOVED`, `COORDINATION_REF_CHECKED_OUT`, `COORDINATION_BRANCH_DELETED` (`EV:contracts/mission-write/schemas/WriteRefusalCode.yaml:25-37` [read]).

Why it matters. The cited record supports the technique (commit by ref) and not the option (one ledger ref per repository, attachments in its tree, coordination branch removed). The option set omits what exists: (B′) a per-Mission coordination branch written by ref. (B′) shares both gaps of (B) (it does not travel with a pull request), but it is built, and T11's "the coordination branch goes" reverses a ruling three weeks old without saying so.

The write contract today has three write operations: work-package transitions (single and batch), inner-state annotations, status-log repairs (`EV:contracts/mission-write/openapi.yaml:39-45` [read]). It has no Mission-level event, no attachment, no storage adapter for a repository-wide ref. T6 adds Mission-level events and is marked "no wait"; that holds only if each new event is first written by a Python appender and written again in Java at T8b.

Proposed change. Add (B′) to D1. State for T6 which writer gets the new events; if Python first, count the second implementation as a transitional arrangement with its end. Depends on: Events.

### RES-03 (major). Readiness of the two services, as fact

| | Events | Charter |
|---|---|---|
| Latest service release | `service-v0.1.0-rc.2`, pre-release, 2026-11-01. Carries the read service **and** the write service (`command-cli`): four natives and a jar each, contract bundles, tools, fixtures, `SHA256SUMS`, attested [executed: GitHub release metadata] | `service-v0.1.0-rc.3`, pre-release, 2026-11-20: four natives, jar, `pack-check` jar. "Implements the charter contract 0.2.0-SNAPSHOT, which is not released yet" [executed: release body] |
| Contract versions | `mission-write` `1.0.1-SNAPSHOT`, no `1.0.0` ever cut; it removes enum values against rc.2 and adds what the cut-over needs (`EV:contracts/mission-write/CHANGELOG.md:6-22` [read]). `mission-status` `1.0.0-SNAPSHOT` | charter contract `0.2.0-rc.3`; packs contract `0.1.0-rc.2`. Published as 0.x while it iterates; `1.0.0` is minted "before the first switched route" (`CH:docs/plans/milestones.md:96`, ADR-0022 [read]) |
| Planned next | `service-v0.1.0-rc.3`, to carry `1.0.1` (same changelog) | rc.4 on all three lines; 12 breaking contract changes since rc.3; gated on open-packs#343 (`CH:docs/plans/release-candidates-2026-11-25.md` [read]) |
| What core pins | read service at rc.1, for CI conformance only, never launched (`pins/read-service.source.yaml` [read]). No write-service pin | nothing |
| What core can launch | `WRITE_SERVICE … launchable=True`, not bound to the event bridge (`src/specify_cli/services/policies.py:56`; `src/specify_cli/status/write_service_protocol.py:12` names #6195 [read]) | `CHARTER_SERVICE … launchable=False`, "recorded for shape only" (`policies.py:57-58` [read]) |
| Python package | core requires `spec-kitty-events>=11.3.0,<12`; 11.3.0 installed [executed]; last tag `v11.3.0`; head declares 11.5.0 (`EV:COMPATIBILITY.md:3` [read]) | none; the generated client epic is "not started" (`milestones.md:120` [read]) |
| Own plan for the switch | core's status-log writer is removed at #6195, after cut-over readiness (#236) | Java service first, core's integration second (`CH:docs/adr/0055-*` D1). Removal of the Python charter is milestone "4.x cutover", after "4.0 GA (contract adopted)" (`milestones.md:36-37` [read]) |
| What CI proves | `service.yml` runs `./gradlew verifyAll`; core-parity oracles pinned to a core commit (`EV:service/core-pin.json` [read]). Not run by me: the build is blocked here | 93 feature files; BDD `@contract` scenarios and contract tests gate each switch; **the conformance corpus no longer gates** (`CH:docs/adr/0010-*`, Amendment 2026-11-03 [read]). Not run |

Three corrections follow.

1. T8a "waits for an Events release" and `pins/README.md:33` ("waits for a release that carries it") are stale: rc.2 carries it. T8a waits for rc.3 (contract `1.0.1`), a `spec-kitty service vendor` pin, and the bind.
2. D6's residue ("the date of the switch against 4.0.0") is answered by the charter plan: not at 4.0 general availability. T12 is a post-GA step unless the architect overrides that plan.
3. O66 and T12 say "corpus rows in the charter system precede; the corpus is the only oracle that survives". The charter repository dropped the corpus as the gate. The oracle is its scenario set.

What "ready for use" has to mean (R29), from these facts:

| Step | Ready means | Distance today |
|---|---|---|
| T8a, T8b (Events write) | a release carrying `mission-write` 1.0.1 or later; pinned in core; the bridge bound; S-28 green; natives fetchable where agents run | released rc.2 is one contract version short; no pin; not bound; fetch unproven (RES-07) |
| T6 Mission-level events at the service | contract operations for them | not specified |
| T7 interpretation at the writer | a ruling against or with ADR-0050 decision 2; the writer reads the pack artifact | not designed |
| T12 (Charter) | contract 1.0.0; a Python client in core; proxy and shadow; launcher enabled; pin | contract at 0.2.0-rc.3; none of the core parts exist |

Depends on: both.

### RES-04 (major). P11, the local half: settled

[executed] git 2.43.0, bare remote and clones under `ar-RES/p11`. The ledger was created in two shapes: a branch `refs/heads/spec-kitty/record` never checked out, and a namespace ref `refs/spec-kitty/record`.

| Case | Branch form | Namespace form |
|---|---|---|
| Plain `git push` of the Mission branch | not pushed | not pushed |
| Default `git clone`, then `git fetch` | fetched and kept current as `origin/spec-kitty/record` | **not fetched** |
| `git clone --single-branch` | not fetched | not fetched |
| Remote refuses every ref outside one prefix, per ref (`update` hook); plain push of branch and ledger | the Mission branch lands; the ledger is refused | same |
| Same remote, `git push --atomic` | **both refused**: "atomic push failure" | same |

Consequences for the plan. (a) `13` §5 relies on "`sync` pushes the ledger with the Mission branch (`--atomic`)". Where the ledger push is refused, `--atomic` stops the work from being shared too. Without it the work travels and the ledger stays local: exactly the provisional state D29 asks about. D2 must choose one. (b) A namespace ref is invisible to every default clone, so it needs a configured refspec in each clone; a branch needs none but falls under forge rules that match every branch. (c) Many pipeline checkouts and forge forks copy one branch only [inferred, not tested here].

What stays for a forge: which ref shape a rule set matches; whether a fork copies it; what an agent's credentials allow. Proposed change: split P11 into P11a (done), P11b (one forge, one rule on every branch, one fork) and P11c (the credentials of each supported agent's cloud mode). Depends on: none.

### RES-05 (major). P14: a landing by squash is not observable from the tip

[executed] in a `--shared` clone of core (16,801 first-parent commits). An accepted tip `A` was simulated as a commit with the tree of a real first-parent commit `K` on `K`'s parent. Absorption test as in `13` Rule L: `git merge-tree --write-tree T A` equals the tree of `T`.

| Input | Result |
|---|---|
| `K` changes 1 file | absorbed at `K`, at all 300 following commits, and at the tip 1,000 commits later |
| `K` changes 88 files | absorbed at `K` and at **none** of the 400 following commits, the next one included |
| Cost | 42 to 54 ms per candidate; 401 candidates in 21.7 s |

Why it matters. For a change of ordinary size the tip check fails one commit after the landing, so the witness search is the normal path. It is linear in the first-parent commits since the Mission's base. An uncached listing of core's 817 Missions is not feasible. Rule L is sound; "the ledger never asserts landing" (R-f, AC-30) is not practical as worded. The witness `(A, T)` must be persisted: an untracked cache is lost in every fresh clone, which then rescans.

Proposed change. D35 and AC-30: `land`, and any observer, appends a witness event; a reader re-verifies it with one call (about 50 ms). State the rule as "a witness is evidence to re-verify, never state". Add S-24's cost to its acceptance text. Depends on: Events (one event kind).

### RES-06 (major). Decisions whose evidence is below their reversibility

| Decision | Evidence held | Kind | Proportionate? |
|---|---|---|---|
| D1 with D2, D30 | toy-repository experiments X1 to X3; ADR-0007 (misapplied, RES-02); no forge; no consumer asked; join with judging unbuilt | executed (small), read, inferred | No, for a persistent-data and layout change. Correctly held open. P9 (the join) must run **before** the ruling, not after: (B) and fork answer F-i both rest on it |
| D3 | two candidates agree; one join experiment; re-review frequency unknown | inferred | No. P4 is one hand-run pilot. Add a replay over landed Missions: count lanes that conflicted at consolidation |
| D18 | argued; "18 pinned residuals" is a count of markers | relayed | No. It weakens a core guarantee and P6 is not run. P6 before the ruling |
| D28 | one client read by two agents; the fields are asserted, with no authentication | read | Yes for adding fields (additive). Not for enforcement (T19 second half): gate that on the client's release |
| D33 | samples of 30 and 15, seeded | executed | Yes to adopt the catalogue. Note: `DIRECTIVE_041` lives in the internal pack, whose source is open-packs: a change in a second repository |
| D8 | "the number of users with Missions in flight is unknown" | none | No evidence either way. P10 has no method (RES-08) |
| D22 | "the contracts that change are below 1.0 [relayed `04`]" | relayed | **False in part.** The orchestrator API contract is `1.31.0` (`src/specify_cli/orchestrator_api/envelope.py:244` [read]); `mission-write` is on a pre-final 1.0.Z line. And option (a), every break before GA, cannot hold with T12 after GA (RES-03) |
| D6 | one charter record | read | Now answered by RES-03 |
| D17 | n/a | | Authorise; order in §2 |

Other claims carrying more weight than their evidence: "15 steps do not wait for D1" (true of D1, but T7, T8a and T12 wait for a service; the count hides R29's question); "the one external client" (named from references, none asked); "a third to a half of core" (one judge, one pass).

### RES-07 (major). A decisive question with no probe: can the service run where agents run

AC-33 and S-28: no fallback writer; the CLI refuses when the service is absent. The binaries are 88 to 137 MB, unsigned, fetched from release assets at first use. In this session an unauthenticated request for `…/releases/download/service-v0.1.0-rc.2/SHA256SUMS` returned HTTP 401 through the sandbox proxy [executed: `curl -sIL`; cause not established]. If a supported agent's sandbox cannot fetch or execute the native, every state-changing command refuses there. Proposed: P17, fetch, start and one write in each cloud mode of the supported agents, plus the per-command latency. It gates T8b as much as P11 does. Depends on: Events.

### RES-08 (minor). P10 is not a probe

"Ask, do not measure" names no population, channel or question set. D8, D1's consumer list and D30 (who works through forks) wait on it. Proposed: a fixed question list, the named owners of `spec-kitty-orchestrator`, `spec-kitty-mcp`, `fleet-kitty`, the hosted consumer, and a notice in the release-candidate notes. Depends on: none.

### RES-09 (minor). No probe compares the four transition tables

P2 compares Java guards with "the lifecycle definition", which T7 was yet to write. The artifact exists (RES-01). A desk diff of edges and guards across `wp_state.py`, `LaneMachine.java`, the events package and the pack artifact takes about an hour and sizes T7. Proposed as the first probe after P11b. Depends on: none to run.

### RES-10 (minor). Estimates

| Figure | Status |
|---|---|
| 524,936 Python lines in core | measured; reproduced [executed: `find src -name '*.py' \| xargs cat \| wc -l`] |
| 96,289 lines in five packages | measured by the first challenger; not re-run by me |
| Test counts, 27% and 5% | measured by pattern; pattern-dependent |
| 816 of 817 Missions | executed, on a corpus skewed to one mission type |
| "A third to a half"; 110,000 deletable | sum of eight single-judge estimates |
| End size 147,000 | estimate, **not recomputed** after R22 and R24; the report says so |
| 5,000 / 4,300 / 5,300 tests | extrapolation from 30, ± 1,900 |
| 85 gates | by name |

Recomputing the end size needs the dispositions of `cli` and the unassessed packages (P5) first; then it is a sum over `06-capability-dispositions.csv`. A day, not an hour. Until then no step should be justified by a line count.

### RES-11 (minor). What was not assessed, ranked by chance of a surprise that changes the plan

| Rank | Area | Why |
|---|---|---|
| 1 | The charter repository (83 records, about 136,000 Java lines [executed: count]) and the pack layout in open-packs (20 named packs; core still pins the `built-in` subtree) | already produced RES-01 and RES-03 in one reading pass; T10 "one type format" has a target format there |
| 2 | Bodies of the planning, repair, migration and charter commands in `cli` (107,407 lines) | T5's count of second implementations is a lower bound |
| 3 | `specify_cli/runtime` (5,726) and `src/runtime` | T10 rewrites it; step position is the Mission-level state T6 moves |
| 4 | `review` (9,326) and `acceptance` (6,108) | hold the evidence and independence rules that T19 and T9 move |
| 5 | `decisions` (3,654), `retrospective` (8,483) | ledger kinds and attachments under T6 |
| 6 | `dossier`, `tracker`, `kernel`, `audit`, `state` | consumers and primitives; lower |

### RES-12 (note). Probe order and quality

Well posed: P1, P6, P8, P12, P13, P14, P15. Weak: P4 (n = 1), P10 (no method), P3 (desk only). Order proposed: P11b and P11c, P17, the table diff (RES-09), P9, P13, P6, P16, P12, P15, then P1 (only under (B)). Runnable in an hour in a clone: P12, P14 (done), P8, the table diff, P13 with the installed upcaster of `spec-kitty-events` 11.3.0.

### RES-13 (note). Stale statements in core that the plan repeats

`pins/README.md:33` and core's `CLAUDE.md` say the write-service pin waits for a release carrying `command-cli`. `CH:README.md:12` says "bootstrap, first code" and contract `0.1.0-SNAPSHOT`. Records lag the repositories by weeks; the plan should cite release metadata, not prose.

## 2. Now, or after a service (R29), for this lens

| Subject | Now | Waits |
|---|---|---|
| Probes | P11b, P11c, P17, the table diff, P6, P8, P12, P13, P15, P16 | P1 and P9 need a prototype of the join; P2 needs the Events rc.3 guards |
| Decisions | D33, D17, D28 (fields), D15 | D1 (P11b, P17, P9); D36 (both repositories' records); D18 (P6); D22 (after D6 is restated); D6 (charter plan) |
| Steps | T16 to T18, T1 to T5, T19 first half | T6 at the writer, T7, T8a, T8b: Events. T10's format, T12: Charter |

## 3. Limits

One reader, one pass. No build and no test was run. The charter repository was read in nine records, three plans and one fixture, not in code. The forge, fork and credential parts of P11 were not run. P14 used synthetic accepted tips on one repository. Release facts are those GitHub returned on 2026-11-28.

What would change these findings: a ruling that the Events writer may interpret pack artifacts (RES-01 becomes a format reuse only); a forge test in which the ledger ref passes rules and forks (RES-04 loses weight); a charter plan change that moves the cutover before 4.0 (RES-03 point 2).
