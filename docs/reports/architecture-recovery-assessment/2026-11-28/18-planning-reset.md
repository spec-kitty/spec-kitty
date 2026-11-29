---
doc_status: draft
updated: '2026-11-29'
---

# 18. Planning reset: response to the steer of 2026-11-29

Profile `planner-priti`: I propose. Nothing is scheduled, no work item is created, the product owner decides. It consolidates four papers written independently on 2026-11-29, under `reset/`: CYC (current cycle), CHA (Charter, pre-release), EVN (Events), AUT (authority).

Companion files: `18-questions-triage.csv` (41 rows), `18-plan-rows-triage.csv` (139 rows), `18-authority-conflicts.csv` (16 rows).

Prefixes: `core:` spec-kitty, `CH:` spec-kitty-charter, `EV:` spec-kitty-events, `OP:` spec-kitty-open-packs. Tags: [read] I read it now (live through `gh api` GET, or the record at the clone head of 2026-11-28); [relayed: paper §] read by that paper on 2026-11-29, not re-read by me; [inferred]. Four views stay apart: **steer** (decided), **record** (what a repository's authoritative record says), **implementation** (what exists), **proposal** (this response).

## 0. On one page

**The stopping point (proposal).** One commit on `core:` `main` with a green nightly, tagged `v4.0.0rc9` as a pre-release, with a written list of known limitations. Four things stand before it: the nightly green; one consolidation defect with a standing fix ruling (`core:` #7881); one reviewed draft pull request landed or parked (`core:` #7797); four ready pull requests merged. Nothing else of the backlog is a completion requirement. Of the earlier plan's fifteen "now" steps, none is [relayed: CYC §6].

**The freeze.** After that commit, core takes only: work that cites a Charter (later Events) record as its reason; repairs that turn a red `main` or nightly green; bot regeneration; documentation of what exists; an exception the product owner records on the issue. No other fix, however small.

**The Charter leg, in five lines.**
1. The service is nearly built: 78 of 81 operations are `ready` in Charter's switch-gate register. The integration has no plan in the Charter repository, and core has no pin, client or proxy; the launch policy is off [relayed: CHA §0, §2].
2. Two holds block the start. `CH:` #128: "no cutover step yet. Not even a first operation routed to the service" (2026-11-07); `CH:` #549: release hold. Their named conditions are closed; no lift is recorded [read: both open, last updated 2026-11-07 and 2026-11-25].
3. One Charter record sizes the leg: "The first route switched to the service needs 1.0.0" (`CH:docs/adr/0022-…md:136` [read]). Read literally, the service answers nothing in a pre-release for three or four contract minors [relayed: CHA §0].
4. Core's records still instruct the opposite of later Charter records on activation authority and on the switch gate. Both resolve to Charter by the steer's rule. Core's agent guide repeats the old text.
5. Smallest first integration: core launches the pinned service, registers the project's `activation.yaml`, and serves one read from it, the action context an agent receives. Stop and look before widening.

**The pre-release criteria, in five lines.**
1. A clean install obtains the pinned Charter service with a verified digest; nobody starts a service by hand.
2. A Mission runs from specify to consolidate on the reference configuration.
3. The governance an agent receives comes from the service: turning a directive off changes the next action context.
4. With the service unable to start, the command stops with a named error and a remedy; nothing is answered from Python for a switched read.
5. An rc9 project upgrades with its governance in force, or each change is reported.

**Events waits for** the Charter pre-release, and for one decision: which component judges a transition. Meanwhile no final `mission-status`, `mission-write` or events package major is cut, and four planned ports do not start. Nothing in flight in Events would foreclose the direction [relayed: EVN §0].

**Decisions for the product owner now.**

| # | Decision | Default if not taken |
|---|---|---|
| 1 | The stop is the condition of A.3, tagged `v4.0.0rc9`; the freeze rule of A.4 holds from that commit; agent-run QA rounds and triage sweeps pause | the loop continues; about 70 new issues a week keep presenting themselves as work |
| 2 | Three calls that close the cycle: fix `core:` #7881 or withdraw its ruling; land `core:` #7797 (needs an Events patch release) or park it; ship research and documentation Missions as a stated limitation or grant the first exception | #7881 unowned and a consumer blocked; #7797 parked by drift; the two types ship broken and unmentioned |
| 3 | Lift the two Charter holds for an integration release; ask the Charter repository for the incorporation plan; narrow the pin freeze to the pins the Python reader consumes | core has nothing to pin; the freeze and the integration wait for each other |
| 4 | May a pre-release switch a named route on a pinned 0.y contract, with 1.0.0 kept for later? A Charter record decides | the rule stands: client and proxy ship, every read stays in-process, the service is installed and unused |
| 5 | Is reading lifecycle and guard definitions from the pack inside this leg, or the first step after the pre-release? | after; the pre-release says "one lifecycle, hardcoded in core" |
| 6 | Events safeguards, with an end: no final contract and no package major until the judge, the state semantics and the readout content are ruled; `EV:` #164, #166 to #168 do not start; the "GA gate" labels gate nothing | the pre-final line holds by a numbering rule with no stated end; a later planning pass may start the ports in good faith |
| 7 | Where the steer lives as a citable record, and leave to correct core's two records, its charter and its agent guide in one change | amendments cite a scratch file; agents keep planning from "the service is authoritative" and "the corpus is the gate" |

**What this plan deliberately does not do.** It does not finish the backlog, triage 921 issues, or restart the earlier plan's tracks. It designs no engine, lifecycle format, provider abstraction, bus or queue. It leaves the 22 later-recovery questions open. It supersedes no record, writes to no tracker and authorises no implementation.

## A. Current-cycle conclusion

### A.1 Minimum remaining work

| # | Item | State | Smallest acceptable outcome |
|---|---|---|---|
| C1 | Green nightly on the stop commit | runs #114 to #116 failed, the last on 2026-11-29 [read]. `core:` #7901 (test-only) is ready, clean and unmerged [read]. Shard 2 timed out at 25 minutes, cause not established [relayed: CYC §1.3] | #7901 merged; shard 2 repaired or waived by a recorded operator waiver; one nightly green, performance job included |
| C2 | `core:` #7881: `accept` deletes the lane branch of a work package canceled with no work; `consolidate` then fails | open, no comment, no label [read]. The body records: "Operator ruling (2026-11-25): consolidate is a must; if core needs a hotfix, it is to be done." [relayed: CYC §2] | the narrowest of the issue's three outcomes that lets the waiting Mission land; or the ruling withdrawn on the issue with the workaround stated |
| C3 | `core:` #7797, orchestrator-claimed Missions reach acceptance | draft, conflicts with `main` [read]; approved; waits on an Events release carrying `EV:` #299 [relayed: CYC §1.2] | landed after an Events patch release and a lock refresh; or labelled `pr:deferred` and `core:` #5781 listed as a limitation |
| C4 | Ready pull requests `core:` #7904, #7900, #7915, #7472 | green, waiting for a merge [read: #7904; others relayed] | merged, or #7472 closed with a note to its contributor |
| C5 | Known limitations written down | absent | one section in the rc9 changelog and one pinned issue |

C3 is a request to the Events repository, which is its own authority.

### A.2 Deferred, as a recorded decision

Recorded in the pinned freeze issue, by class: further landing-soundness axes; entry-point parity; the plan's structural steps; test restructuring and new gates; older upgrade defects; probes [relayed: CYC §3.1].

Known limitations the stop ships with [relayed: CYC §3.2]:

| A user meets | Issue |
|---|---|
| A research Mission cannot pass `gathering`; a documentation Mission cannot pass `generate`; neither can be accepted | `core:` #4221, #4034, #4906 |
| `orchestrator-api consolidate-mission` lands without the reconciliation gate or rollback | #5722 |
| A commit on the coordination branch during a first `consolidate` can be deleted at exit 0 | #7300 |
| A squash landing rewrites `status.json` of other landed Missions | #7887 |
| A claim by a generic `user` actor blocks acceptance | #7902 |
| An in-flight Mission wedges when its type's template changes | #5456, dormant while the built-in templates do not move |

`core:` #5456 is carried forward as a pre-release check (C.1): it wakes when a built-in template changes.

### A.3 The stopping point (each line true or false)

1. The latest `ci-nightly` on `main` is green, or its only red suite has a recorded operator waiver.
2. No open pull request in core except integration work and bot regeneration.
3. `core:` #7881 is closed, or its ruling is withdrawn on the issue.
4. `core:` #7797 is merged or carries `pr:deferred`.
5. The known-limitations list exists and names every row of A.2.
6. The freeze is stated in one pinned issue and in the guide agents load.

Form: tag `v4.0.0rc9` at that commit. The candidate is already open on `main` with about 1,200 commits since rc8, and the release workflow enforces line 1 [relayed: CYC §0, §1.3]. If nothing named 4.0.0 should ship, the fallback is an unpublished annotated tag on the same commit.

The cycle will not end unaided: 73 issues opened and 42 closed in seven days [relayed: CYC §0]. The stop is declared, not reached.

### A.4 What "frozen" means

| May merge into core | May not |
|---|---|
| work citing an issue or record of the Charter repository (later Events) as its reason | fixes for P1 to P3 defects, however small |
| test-only or CI-only repairs that turn a red `main` or nightly green | new gates, ratchets, reconciliation axes |
| bot regeneration; documentation of what exists | refactors, test restructuring, tidy-up Missions |
| an exception granted by the product owner | new remediation Missions; squad or QA follow-ups |

**An exception** is asked for on the issue: what breaks, for which user, and why the coming integrations do not remove it. The product owner grants it in the tracker's existing form ("Operator ruling (date): …") plus one label. None by silence; none by an agent session.

**The open issues** are not triaged one by one. Each is "after the freeze" unless it carries the exception or an integration label.

## B. Charter finalisation and integration

### B.1 What the Charter repository says remains [relayed: CHA §1 unless tagged]

| Requirement | Record | State |
|---|---|---|
| Next candidates cut (charter `0.2.0-rc.4`, packs `0.1.0-rc.3`, service `0.1.0-rc.4`) | `CH:docs/plans/release-candidates-2026-11-25.md` | proposed; waits on `OP:` #343 and on the operator, who alone pushes tags |
| Order: service first, then core | ADR-0055 D1 (2026-11-03) | phase 1 built |
| Client, proxy and launcher; every operation starts in-process | `CH:` #13, #70; ADR-0021 D2, D3 | open; core work |
| Gate per switch: Charter's scenarios and contract tests; no shadow, no observation period | ADR-0059 D1 (2026-11-04) | built |
| Switch per operation, fail closed | ADR-0021 D5 | not started |
| `activation.yaml` is the source of truth: "Local wins, visibly" | ADR-0033 (2026-10-26) | decided |
| A project pack written by core registers | `CH:` #452, P1 | open; refused in the usability run of 2026-11-09 |
| Core reads lifecycle, guards and mission types from the active charter | `CH:` #361 and children #336 to #342 | parked in Post-cutover at P3 on 2026-11-11 |
| Contract 1.0.0 | `CH:` #128; ADR-0022 D6 | open; held |

**The gap.** By its own rule the Charter repository does not track core work "until incorporation" (`CH:docs/development/issue-tracker.md`). Incorporation is now the authorised work [relayed: AUT A07]. The leg's first deliverable is the incorporation plan, written there: the switched list, the order, the service's pack source, and the fate of `CH:` #73, #74, #76 and #452.

### B.2 What core does as a consumer

In order [relayed: CHA §8]: Charter service pin and a pack source for the service → launch policy on, with the security review core's own record asks for → generated client and proxy with everything in-process → mapping and cold-start register of `activation.yaml` → the first switched read → the criteria of C.1.

### B.3 Conflicting decisions, duplicated mechanisms, obstructing tests

Conflicts are in F. Duplicated mechanisms [relayed: CHA §5]: the Python offering reads (30,136 lines) and the activation engine and cascade (within 45,426 lines) coexist and need only an in-process adapter to the contract's types; pack loading needs a second pack source, for the service; the lifecycle and guard tables need nothing in this leg, and no second format is created in core (steer 4.1).

Tests, by group [relayed: CHA §5; the files were not opened]:

| Group | Verdict |
|---|---|
| 855 test files importing `charter.*` | do not fail an integration; they obstruct the later deletion |
| Three seam-shape gates | fail when seam types become generated types; change required |
| Three layer and packaging gates; four or more pack-tree gates | fail on a generated client and a second pack source [inferred by CHA]; amend, do not waive |
| Tests of the superseded activation model (absent key means all; `org-charter.yaml`; `skill_namespace`) | would wrongly fail a switched activation read; evidence of the old model (steer 8) |
| Core's charter scenarios | the user-level evidence; four identifiers carry two verdicts and need one each |

### B.4 Required integration work against general remediation

| Work | Required for the leg? |
|---|---|
| Charter side: candidates, ruleset, a release core can pin; the incorporation plan; a record lifting the #128 ruling | yes |
| Supersession of core's texts (F) | yes; records only |
| Core: service pin and pack source, launch policy, security review; generated client, proxy, activation mapping, cold-start register | yes |
| Amending the seam, packaging and pack gates of B.3 | yes |
| Declared ids at the seam; `CH:` #452 | yes for projects with a project pack |
| Moving the remaining imports onto the seam (plan T3) | only for callers of a switched read |
| Core reads lifecycle and guards (T7a); built-ins on declared guards (T4b); the type lock (T10a, T10b) | decision 5; default after the pre-release |
| Deleting the Python charter (`CH:` #76) | no |

### B.5 The pin freeze (steer 4.1)

The freeze protects the Python loader, which cannot read the newer pack model; the service reads only that model [relayed: CHA §4]. An integrated core has two readers on two pack trees for a while.

Proposal: do not lift it; narrow it. The frozen pins are those the Python reader consumes, and they stay until the Python reads go. The service's pack source is a separate pin and moves as a step of the integration. The earlier plan's exception (the Python charter reading lifecycle files) lapses: it would build a reader due to be retired (steer 4.1).

## C. The 4.x pre-release

### C.1 Criteria to tick

The five user criteria of section 0, and:

- [ ] The switched operations are named in one list in the Charter repository; each is `ready` in the register.
- [ ] Every other read is answered in-process and listed as such.
- [ ] `activation.yaml` is registered on cold start; a divergence is shown before it is re-registered (ADR-0033).
- [ ] Core pins one service release and one contract release; the handshake refuses another minor (ADR-0022 D3).
- [ ] No core record instructs the opposite of a Charter record (F).
- [ ] Charter's contract scenarios green at the pinned release for the switched list; core's charter scenarios green through the service, one verdict per promise identifier.
- [ ] A clean-install run per target; start-up time measured and stated.
- [ ] `core:` #5456 checked: no built-in template an in-flight Mission uses has changed, or the wedge is fixed.

### C.2 Explicitly not required

GA readiness; contract 1.0.0 (decision 4); every read switched; the Python charter deleted; the shadow route; lifecycles read from the pack (decision 5); a non-software Mission; Events integration; hosted deployment; the frozen backlog.

### C.3 Limitations and transitional arrangements

| Arrangement | A user notices | Ends at |
|---|---|---|
| Python charter present; some reads in-process | two sources can differ | the last switched read, then `CH:` #76 |
| Two pack trees | pack content differs between them | the last switched read |
| Lifecycle and guards hardcoded in core | one lifecycle; a custom mission type cannot change it | decision 5 |
| Project packs possibly unregistrable | project-authored directives missing from served answers, or a refusal | `CH:` #452 |
| Activation meaning changes (absent key means none; `org-charter.yaml` and `skill_namespace` retired) | governance in force may differ after upgrade | a migration ruling, before the pre-release |
| The limitations of A.2 | as listed | exceptions, or later recovery |

The activation change carries the user-visible risk; Charter's own record calls it "a breaking change" [relayed: CHA C5]. It needs a ruling before the pre-release: migrate on upgrade, refuse with a remedy, or keep the old meaning for unswitched reads.

### C.4 Name and version

| Option | Signals | Cost |
|---|---|---|
| `4.0.0rc10` | continues the 4.0.0 line | restates the trajectory the steer withdrew |
| `4.0.0a1` | a step back in maturity | sorts below `4.0.0rc9`; installers will not select it |
| `4.1.0a1` | a new 4.x line whose theme is the Charter integration | `4.0.0` final is skipped or must be decided |

I follow CHA: `4.1.0a1`. Needed before tagging, not now.

## D. Events integration

### D.1 Scope and prerequisites [relayed: EVN §4, §5]

Proposed first increment: **one writer for every ledger row at today's location, with the judge named.** Later: state ids as data with a definition reference on each row; the readout for surfaces; the swap behind core's read seam; identity beyond two fields; request and correlated outcome. No broker, queue or daemon is in scope (steer 4.3).

Prerequisites: the Charter pre-release; the judge (D.4); a Mission records which definition it runs under; an Events release candidate carrying the current write content; a statement in the Events repository that the ports are paused.

EVN adds one that CHA places outside the pre-release: core reads the lifecycle from the Charter pack before Events binds. That is decision 5.

### D.2 Generic against software-specific [relayed: EVN §2]

| Generic | Reference configuration (software lifecycle, git provider) |
|---|---|
| append with integrity, idempotence, torn-tail refusal | lane names, lane machine, guards |
| envelope, type registry, upcasting at read | five Mission phases; `Topology`; `Workspace` |
| replay, fold, readout, change stream (in intent) | `destinationRef`, `checkout`, git-named refusal codes |
| absent: delivery; request and correlated outcome | `implementationEvidencePresent`; accept, consolidate |

One freeze already happened: the lane vocabulary is a "durable" contract of the released package [relayed: EVN §0]; it is superseded once, in one planned major.

### D.3 Safeguards during the Charter leg (steer 7)

| Pause | Do not discard |
|---|---|
| a final `mission-status` or `mission-write`; an events package major | the nine lanes as the reference lifecycle; release candidates |
| `EV:` #166, #167, #168 (ports of accept, consolidate, front door) and #164 (a gate plugin host) | one canonical writer; the claim rules and handoff guard |
| growth of the hand-ported lane authority; more nine-lane parity cases | the corpus as evidence; the write fold's integrity checks |
| binding the judging writer in core (`core:` #6195) | the launcher policy; fail closed with a named code |
| new read routes or an MCP surface on the present schema, without a named consumer | core's single read seam |
| a second git field as a required key | the compare-and-swap commit and its refusals, as the git provider's guarantee |

None of the paused items has work in flight; pausing costs a statement [relayed: EVN §0]. EVN §7 lists what is harmless in Events meanwhile.

### D.4 Decisions before contracts are final [relayed: EVN §6]

| Decision | Owner | Needed before |
|---|---|---|
| Which component judges a transition | architect and product owner; no repository owns it | the Events leg |
| The smallest stable coordination semantics | architect; its expression in the schema is Charter's | the direction before any Charter 1.0.0; the detail before the Events leg |
| Identity: principal and agent, then what a report is worth | product owner; field shape Events | `mission-write` final |
| Ledger location as a provider-supplied value | architect | `mission-write` final |
| Is a transition request a durable record | Events for the classes; architect for the rule | the increment that adds it |
| What the readout carries | Events | `mission-status` final |

Only the second reaches into the Charter leg, and only if 1.0.0 is minted there.

## E. Decision triage

### E.1 The 41 questions

| Group | Count | Questions |
|---|---|---|
| Required to conclude the current cycle | 0 | none |
| Required before Charter integration | 2 | Q12, Q25 |
| Required before the 4.x pre-release | 1 | Q39 (narrowed) |
| Required before Events integration | 7 | Q2, Q4, Q7, Q17, Q24, Q26, Q29 |
| Only for later recovery or replacement | 22 | see CSV |
| No longer relevant: answered by the steer | 9 | Q1 (§1, §7), Q3 (§4.3), Q5 (§7), Q8 (§7), Q11 (§6), Q18 (§4.2), Q22 (§4.4), Q37 (§1, §3), Q40 (§8) |

The first three groups in full:

| Q | Question | Proposed answer or default |
|---|---|---|
| Q12 | Does the pin freeze admit the narrow exception: core reads lifecycle and guard files as plain data before the charter cutover? | No exception; narrow the freeze as in B.5. Default if not ruled: the freeze is read literally and the service has no packs |
| Q25 | Charter's contract 1.0.0 is minted before the first switched route; the mission-type schema has no transitions, guards or action points. Do they arrive additively after 1.0.0, or does 1.0.0 hold? | 1.0.0 is not minted in this leg; Charter amends its rule so a pre-release may switch a named route on a pinned 0.y. Default: every read in-process |
| Q39 | Are the identifiers held outside the promise store promises; which index stands for the four identifiers with two verdicts? | Only the last clause is needed: one verdict each, decided in the Charter repository. An identifier is not a ratified promise (steer 8) |

The 41 were written for another sequence: none is needed to stop the cycle, and the leg's real decisions are the seven of section 0.

### E.2 The 139 plan rows

| Group | Count |
|---|---|
| Completion requirement of the current cycle | 0 |
| Charter integration work | 17 |
| Pre-release criterion | 6 |
| Events leg | 16 |
| Deferred by the freeze | 32 |
| Paused as a safeguard | 10 |
| Later recovery or replacement | 44 |
| No longer relevant | 14 |

The earlier critical path (T8b-2, T9, T11, T14) is in "later".

### E.3 Consequential decisions

The seven of section 0. Before the pre-release, not now: the activation migration (C.3) and the version line (C.4). Before the Events leg: the judge.

## F. Authority reconciliation

Sixteen candidates, in blocking order in `18-authority-conflicts.csv` [relayed: AUT; A02 and A15 re-read].

| Order | Conflict | Blocks | Owner | Resolves by |
|---|---|---|---|---|
| 1 | A15 "consolidate is a must" (`core:` #7881) | the cycle | product owner | steer 1: a hotfix permission, not a ruling that the mechanism stays |
| 2 | A02 Charter release hold | Charter leg | Charter | still in force; an explicit lift (decision 3) |
| 3 | A01 pin freeze | Charter leg | Charter; the sequence is the steer's | keep, narrowed (B.5) |
| 4 | A03 authority for activation | Charter leg | Charter | the rule: core's record is obsolete |
| 5 | A04 switch gate; shadow | Charter leg | Charter | the rule: core's record is obsolete |
| 6 | A05 timing against 4.0.0 GA | Charter leg | product owner | steer 1 |
| 7 | A07 when core reads the lifecycle | Charter leg, pre-release | product owner | decision 5 |
| 8 | A06 contract 1.0.0 before a switched route | pre-release | Charter; product owner | decision 4 |
| 9 | A10 write-core scope: accept, consolidate | Events | cross-component | steer 7: paused |
| 10 | A08 who owns state names | Events | architect | before an Events contract goes final |
| 11 to 14 | A11 read service CI-only; A12 coordination by ref; A13 pre-final line; A16 "GA gate" | Events | Events | narrower than reported, or steer 1 |
| 15, 16 | A09 runtime allowlist; A14 ordering | later | Charter; Events | steer 4.2; not a conflict |

**Supersessions recommended, none performed:**

1. `core:docs/adr/4.x/2026-10-16-1-…md` gets a dated line: the authority bullet of Amendment 2026-10-20 is superseded by `CH:` ADR-0033. The same line in `core:` ADR `2026-10-19-1`.
2. `core:docs/adr/4.x/2026-10-03-1-…md` gets a dated line: the gate of Amendment 2026-10-19, the shadow sequence and "ship together" are superseded by `CH:` ADR-0055 D3, ADR-0059 D1 and ADR-0021 D5.
3. `core:` ADR `2026-10-16-1` gets a dated line: the GA-relative timing is superseded by the steer of 2026-11-29. This needs decision 7.
4. `CH:` #128 and #549 get a recorded lift, or a Charter record that states what resumes.
5. `core:` #7610 and #6987 get one dated note with the narrowed freeze.
6. `EV:` #164, #166, #167, #168 and `core:` #6117 get a hold note citing the steer. No record is superseded: the wide scope was never in an accepted record.
7. Inside Charter: ADR-0020's "Requests to core" still asks for what ADR-0033 reversed; it gets the same pointer [relayed: CHA C4].

**Standing documents that would keep carrying a superseded decision** [relayed: AUT §4]: `core:.kittify/charter/charter.md` (lines 425 to 434, 519); `core:AGENTS.md`, to which `CLAUDE.md` links (lines 284, 685); the description of Charter milestone "4.0 GA (contract adopted)"; `CH:.kittify/charter/charter.md`, "Designing during the rewrite", whose condition is now met; `EV:contracts/lane-vocabulary.md`, once A08 is decided. They change with the supersession, or it will not hold: agents read them first.

**Lightest rule (AUT §5; proposal):** a cross-repository subject has one home record, in the repository the steer's table names; others hold a pointer, no restatement.

## G. Preservation and housekeeping

`core:` pull request #7906 is **open, not merged**, not a draft, mergeable clean, head `claude/spec-kitty-arch-reconnaissance-fdeicj`, last updated 2026-11-29T10:41Z [read]. It holds files 00 to 16 and none of the files below.

So nothing is committed now; the files wait in scratch. After #7906 merges, the branch is restarted from the latest `main` under the same name and the files go there as a small follow-up; a pull request is opened only when the product owner asks. Or the product owner names another branch. The scratch directory is not durable: if the landing takes long, a named branch is safer.

| Source (scratch `direction/`) | Target under `docs/reports/architecture-recovery-assessment/2026-11-28/` |
|---|---|
| `DIRECTION.md` | `DIRECTION-2026-11-29.md` (verbatim) |
| `STEER.md` | `STEER-2026-11-29.md` (verbatim) |
| `17-direction-reconciliation.md` | same name |
| `17-questions.csv` | same name |
| `17-plan-against-direction.csv` | same name |
| `18-planning-reset.md` | same name |
| `18-questions-triage.csv` | same name |
| `18-plan-rows-triage.csv` | same name |
| `18-authority-conflicts.csv` | same name |

Two additions to accept or cut: the input papers (`reset/CYC.md`, `CHA.md`, `EVN.md`, `AUT.md`, `AUT-conflicts.csv`) under `reset/`, since this response relays them; and one index line in that directory's `README.md`. A report directory is not a decision record: see decision 7.

## H. The revised stopping criterion for experiments (steer 4.5)

The reconciliation said: "If experiments 1 and 2 fail, stop: no engine work is justified." That sentence is withdrawn. Four questions, kept apart: **(a)** is the capability desirable; **(b)** can existing contracts express it; **(c)** does the existing implementation support it; **(d)** is adapting the implementation economically sensible. None of the seven answers (a): the direction and the product owner do.

| # | Experiment | Answers | A failure shows | It does not show |
|---|---|---|---|---|
| 1 | A research and a documentation Mission taken to the end | (c) | the implementation assumes code, a diff or a landing at named steps | that non-software Missions are unwanted, or that contracts cannot express them |
| 2 | A three-state lifecycle and one asset guard in a scratch pack, validated against Charter's schemas | (b) | which field the schema lacks | anything about the engine |
| 3 | Every literal of a lane or phase name across core, Events and the contracts | (c); input to (d) | the size of the adaptation | whether it is worth it |
| 4 | Paper walk of one transition with three checks | (b) | which record or rule is missing | that event-mediated execution is wrong (steer 4.3) |
| 5 | Three guarantees written domain-neutrally and tried on three domains | (b), for promises | a guarantee is reference-configuration | that it should be dropped |
| 6 | Paper walk of a parent with one child Mission in a second repository | (b) | which contract is missing | that recursion is unjustified (steer 4.4) |
| 7 | Ask the users whether collapsed paths in a diff are enough | (a), for one complaint | storage change is wanted for it | which arrangement |

(d) is answered by none; it is the subject of steer 11's bounded comparison, which needs separate authorisation. None of the seven is a completion requirement or a pre-release criterion.

## I. A first candidate for the smallest coordination semantics (steer 5)

A question to the architect, in the "later" group. From the engine paper (`work/ENG.md` §1 [read]) and the lifecycle schema, which marks a state with `terminal` only (`CH:contracts/packs/schemas/lifecycle.schema.json` [read]).

| # | Semantic | Why the engine cannot operate without it | In the schema today |
|---|---|---|---|
| 1 | Where an instance starts | it cannot create one | `initial` |
| 2 | That an instance has ended | it cannot stop offering moves, or let an enclosing step finish | `terminal` |
| 3 | Whether it ended fulfilled or unfulfilled | it cannot release a dependant or hand a parent an outcome; fulfilment and abandonment would be equal | missing: one marker |
| 4 | A move that is requested and not yet decided, apart from the state | it cannot wait without inventing a state for waiting | missing; a property of a transition, not a state |

Kept out, on purpose:

| Not engine semantics | Belongs to |
|---|---|
| reviewed, approved, the approver differs from the author, who holds a claim | governance: guards on transitions |
| landed, integrated, branch or commit named | workspace provider |
| in progress, blocked, the nine names, progress weights, column grouping | the domain's lifecycle and presentation |
| who asked | a property of every record, not of a state |

Open: is "satisfies a dependant" the same as 3? Today `approved` satisfies one because landing is deferred to the end of the Mission, a fact about one provider [relayed: ENG §1]. If not the same, the count is five; I would not go beyond.

## J. Operator experience (steer 9)

Observations for the pre-release criteria, not work items.

1. **The service should be invisible when it works.** The criterion "nobody starts a service by hand" is the floor. A start-up delay on every command would make a simple Mission feel slow: a reason to stop the leg.
2. **Refusals should speak about governance**, with a remedy, not about pins, digests and daemons. Which read is served from where belongs in `doctor`, on demand.
3. **The upgrade should report in the user's terms**: which directives are no longer in force and why, not "an absent key now means none".
4. **Where the present surface exposes implementation history.** Topology names and refusal codes such as `WRITE_CHECKOUT_OCCUPIED` and `LANES_PROTECTED_TARGET_REFUSED`; two ledgers that must never be called "the ledger"; two pack trees (`core:CLAUDE.md` [read]); and a version name that carries a trajectory (C.4). The pre-release should add none for a user who only commissions a Mission.

## K. Where the four papers disagree

| Point | Positions | This response |
|---|---|---|
| Lifecycle read from the pack | EVN: prerequisite of Events. CHA: not in this leg. AUT: asks | decision 5; default after the pre-release, before Events binds, through the service |
| Pin freeze note | AUT: "the pins move as a step of the integration". CHA: the Python reader's pins stay; a separate service pin moves | CHA |

## L. Earlier statements to disregard

The corrected reading prevails over A/15 Amendment 1 and the reconciliation (file 17).

| Earlier statement | Corrected reading |
|---|---|
| `CH:` ADR-0055 D1 puts core's client and proxy after GA (Amendment 1 item 5; 17 §3.4) | D1 sets an order and does not mention GA; "no longer part of GA" is a draft plan page [AUT] |
| A Charter release hold by rulings of 2026-11-22 and 2026-11-25 (item 10) | the 2026-11-25 entry changed the condition to `CH:` #650, which closed that day; the hold is unlifted, not unmet [AUT] |
| `core:` #6117 ratifies that write-core owns accept and consolidate (item 16; 17 §0.9, Q8) | a triage split of an epic on a proposal whose scope decision stayed open; the accepted record names writes only [AUT] |
| No user-facing surface may call the readout (17 §2 row 17, §3.4, Q7) | the ruling restricts what core launches; it names other consumers and says "for now" [AUT, EVN] |
| Conformance is a GA gate, `EV:` #121 (17 §3.4) | the ruling is about the scenario suite; #121 is that suite, and the write-core epic is `EV:` #163 [AUT, EVN] |
| `CH:` #338 parked by operator decision (item 1) | the decision is on `CH:` #361 [AUT] |
| The `mission-write` pre-final line "holds by ruling" (item 12) | a numbering rule, recorded only in the Events repository; it does not say when 1.0.0 is cut [AUT, EVN] |
| "Consolidate is a must" shows the mechanism must stay (17 §3.4) | a hotfix permission for blocked consumer Missions [AUT] |
| A ruling of 2026-11-04 paused the cutover (`core:` #6099) | neither the ruling nor its record was found; the only Charter record of that date is ADR-0059, which answers the gate [CHA, AUT; my grep] |

## M. Stopping conditions of this plan, and its limits

| Leg | Done when | Stop early and return to the product owner if |
|---|---|---|
| Current cycle | the six lines of A.3 are true | a nightly red has its cause in product code; a third exception is asked for before the tag |
| Charter leg | the criteria of C.1 are ticked; not when the Python charter is gone | the first switched read needs a change to the Python charter beyond its adapter; the gate amendments exceed B.3; a second pack source cannot coexist with the frozen pair; start-up makes a simple Mission slow |
| Pre-release | tagged with its limitations list | the activation migration is unruled |
| Events leg | not planned here beyond its first increment | the judge is unnamed |

Without decision 1 the plan does not hold: every later leg assumes a frozen base.

**Limits.**
- Nothing was built or run. I re-read live only what section 0 rests on: `core:` pulls #7906, #7901, #7904, #7797; `core:` #7881; `CH:` #128 and #549 (state and dates, not their comment bodies); the last three nightly runs; and, at the clone head, the lifecycle schema and `CH:` ADR-0022 line 136. Every other reference is relayed from the four papers.
- Not established: the cause of the shard-2 timeout; whether #7901 turns the performance suite green; whether a lifecycle body can be read through the service today; whether the gates of B.3 fail as inferred; work on branches without a pull request.
- Not read in this round: `CH:` ADR-0054, ADR-0073; the test files of B.3; the Java write core class by class.
- The row and question classifications are one reader's, in one pass; each CSV row carries its reason.
