---
doc_status: draft
updated: '2026-11-29'
---

# CYC. Concluding the current remediation cycle (response item A)

Profile `planner-priti`: a proposal. Nothing is scheduled; no work item exists.

Read live on 2026-11-29 with `gh api` (GET). `core:` is spec-kitty/spec-kitty, `EV:` spec-kitty-events, `CH:` spec-kitty-charter. Tags: [read] read now; [executed] a read-only listing or `git log`/`git diff` on the local clone (taken 2026-11-28); [relayed]; [inferred].

## 0. Conclusion

1. **The cycle has a natural end already open on `main`: release candidate 4.0.0rc9.** `main` carries `[Unreleased] - 4.0.0rc9`, about 1,200 commits and 147 changelog fragments (98 "fixed") since `v4.0.0rc8` of 2026-11-09 (`core:docs/plans/4-0-0-milestone-roadmap.md:149-167` [read]; fragment count and `git log v4.0.0rc8..origin/main` [executed]). Nothing more needs to be built to have something worth tagging.
2. **Four things stand between today and a responsible stop.** A green nightly; one consolidation defect the operator has already ruled must be fixed (core #7881); a decision on one reviewed draft pull request (core #7797); a written list of known limitations. Everything else waits.
3. **The plan's "now" list is not the completion list.** Of its fifteen steps none is a completion requirement, one (T3) is Charter integration work, and the rest is general remediation that the freeze defers.
4. **The cycle will not end by itself.** In the last seven days 73 issues were opened and 42 closed; 35 pull requests merged (search counts [read]). The nightly has been red in at least one suite on every run from #109 (2026-11-22) to #116 (2026-11-29) [read]. A stop has to be declared; the backlog will never reach it.

## 1. What "the current remediation cycle" is, from the live state

### 1.1 What it has been doing

The last 100 commits on `main` (2026-11-25 to 2026-11-28) [read] are of four kinds: landing-soundness Missions and their review folds (#5604, #7860, #7848, #7854/#7855); repairs of nightly-only tests those landings broke (#7896, #7879, #7878); CI plumbing (#7846, #7870); bot regeneration.

The cycle is a loop: a landing-soundness fix merges; a nightly-only suite goes red; a test repair follows; a review finds the next residual. Core #7899, triage comment of 2026-11-28 (maintainer): "a real red from #7886, caused by a stale test double. It is not a product defect" [read]. 19 "Nightly suite red" issues were opened and closed between 2026-11-14 and 2026-11-28 [read, search].

### 1.2 Open pull requests in core (7) [read each]

| PR | What | State | Waits on |
|---|---|---|---|
| #7901 | test-only: three integration files answer `rev-parse`/`merge-base` with real git. Closes #7899, #7897 | ready, mergeable clean, 47 checks green, agent review "no blocker" | the operator's merge |
| #7904 | docs: two ADR amendments of 2026-11-25 marked Accepted | ready, clean, green, review folded | the operator's merge |
| #7797 | Mission `api-claim-accept-readiness`: Missions claimed through the orchestrator API reach acceptance. Closes #5781, #5818, #7644. 12 commits, +2,995 lines, contract 1.30.0 | **draft, conflicts with `main`**; reviewed and approved at `6ba462e5` | operator ruling of 2026-11-21 on the PR: "#7794 is a prerequisite for this PR. It stays in draft until the #7794 fix is released in spec-kitty-events and core's lock is refreshed to resolve it" |
| #7472 | Nix flake packaging, outside contributor | ready, clean, green; maintainer call of 2026-11-24: "LAND, with Nix as a contributed install channel" | a named maintainer's merge |
| #7915, #7900 | bot: shard timings; docs index | ready, green | a merge |
| #7906 | this assessment's documentation | landing | not remediation |

No issue carries `status:claimed` (0) [read]. Four carry `status:blocked`, all on the pin freeze (#7610, #7611, #6987, #7714) [read]. Branches without a pull request were not surveyed.

### 1.3 Red on the nightly (five open P0s, all auto-opened) [read each]

| Issue | Suite | Cause | Fix |
|---|---|---|---|
| #7899, #7897 | integration-next shards 4, 3 | stale test doubles after #7886 | #7901, unmerged |
| #7898 | shard 1 | first failure fixed by #7896; on 2026-11-29 it shows the `test_merge_resume` failures, moved there by sharding | #7901 [inferred: same five tests] |
| #7914 | performance (weekly) | `test_merge_resume…test_resume_completes_within_30s_budget`, `Exit: 1` | #7901 covers that file [inferred]; closes only on a nightly dispatched on `main` |
| #7913 | shard 2 | the step "timed out after 25 minutes"; 20 test files have no timing (job annotations [read]) | **not established.** #7915 recaptures timings but lists `consolidation` as deferred; whether it rebalances this lane is unknown |

Charter Standing Order 9 says a red mainline blocks releases (`core:.kittify/charter/charter.md:167-174` [read]), and `release.yml` refuses to publish without "a green `ci-nightly` for the exact release SHA" and a passing `performance` job within seven days (`core:RELEASE_CHECKLIST.md:23-30` [read]).

### 1.4 Milestones and priorities in core [read]

921 open items. Open per milestone: "4.0.0 release scope" 44, "CLI 4.x stable" 290, "Infra & Enablers 4.x" 90, "4.x Work" 53, "Product backlog" 195, none 242. 179 open `priority:P1`: 50 are epics, 129 sit on "CLI 4.x stable"; by domain charter 41, cli 39, status 26, consolidation 25, git 20.

The 44 open items of "4.0.0 release scope" are the five nightly issues, the charter activation epic #6518 with its children #6519 to #6535, the write and read API epics (#6117, #6608, #5528, #6915) and a few singles. That milestone is integration work, not remediation; it belongs to items B and D.

### 1.5 Charter and Events

- **Events.** No open pull request except a CI canary. Last package release `v11.3.0` (2026-10-27); last service candidate `service-v0.1.0-rc.2` (2026-11-01). The fix core is waiting for, `EV:` #299 ("a claim release no longer erases a later re-claim", core #7794), merged on 2026-11-25 and is in no release [read]. One open remediation P1: `EV:` #293, "`ci.yml` `suite` concludes success while its [ci] verdict is red; main was silently red for a week" [read].
- **Charter.** No open pull request. Last week's commits are pack validation (`pack-doctor`, #632), profile references (#673) and an upload limit (#677): finalisation of the service, not remediation. Releases are on hold: `CH:` #549, operator ruling of 2026-11-22, "no release yet, untill the charter validation module and cli are finalized", updated 2026-11-25: "The next charter release ships only with its OpenAPI publishing and the consumer docs (#650, rule on #468)" [read].

## 2. Completion requirements

Strict test: stopping without it leaves `main` unreleasable, a user blocked with a standing ruling unmet, or reviewed work rotting. Four items and one check.

| # | Item | State today | Why stopping without it is irresponsible | Smallest acceptable outcome |
|---|---|---|---|---|
| C1 | **Green nightly on the stop commit.** #7901; shard 2 (#7913); performance (#7914) | #7901 ready and unmerged; shard 2 unexplained | Integration work would start on a red base, against Standing Order 9; no candidate can be published | #7901 merged. Shard 2: timings recaptured, or the step limit raised, or a `skip_nightly` waiver recorded by the operator (rc5 used one, roadmap line 449 [read]). One scheduled or dispatched nightly green, performance job included |
| C2 | **Core #7881**: `accept` deletes the lane branch of a WP that was canceled with no work; `consolidate` then fails on it | open since 2026-11-26; no label, no milestone, no comment, no pull request [read] | A consumer's Mission (doc-kitty#403) cannot land. The issue records: "Operator ruling (2026-11-25): consolidate is a must; if core needs a hotfix, it is to be done." It is the only open defect with a standing fix ruling and a waiting user | One of the three outcomes the issue lists, the narrowest that lets that Mission land. If refused: withdraw the ruling on the issue and give the workaround the issue describes (recreate the lane at the window base) |
| C3 | **Core #7797** (draft) | approved; blocked on an Events package release; conflicts with `main` | 3,000 reviewed lines that drift daily. Without it, a Mission claimed through the orchestrator API cannot be accepted (#5781) and a rejected WP keeps its old claim (#7644, on "4.0.0 release scope") | **Land**, if Events cuts a patch release carrying `EV:` #299: lock bump, rebase, blast radius re-run, as the ruling of 2026-11-25 on the PR lists. **Otherwise park** with `pr:deferred` and list #5781 as a limitation. A choice (decision 3), not an open end |
| C4 | **Ready pull requests merged or closed**: #7904, #7900, #7915, #7472 | all green, all waiting for a merge | none is remediation; each is cheaper to land than to carry across a freeze. #7904 makes two ADRs say what the operator ruled | merged; or #7472 closed with a note to its contributor |
| C5 | **Known limitations written down** (section 3.2) | does not exist | a stop without it is silence about defects the tracker already knows | one section in the rc9 changelog and one pinned issue |

**One check, no work.** Core #5456 (P1): `next` blocks every in-flight Mission after an upgrade that changes its type's template. The triage ruling of 2026-10-06 (operator-delegated) reads: "any release that changes a built-in template while this is open ships a wedge for every in-flight mission of that type — at that point this becomes a release blocker". The built-in pin and the in-tree mission definitions are unchanged between `v4.0.0rc8` and `main` (`git log` and `git diff` on `packs/built-in.source.yaml` and `src/**/mission*.yaml`, empty [executed]). The condition is not met for rc9. The pin freeze keeps it unmet. **It becomes a blocker of the Charter-integrated pre-release**, where the pin moves: record it there (item C of the steer).

## 3. Deferred, explicitly

### 3.1 Classes

| Class | Examples | Why it waits |
|---|---|---|
| Further landing-soundness axes | #7862 (dropped target change; its triage says the rule "needs design and an ADR"), #7766 (P1 after the operator downgraded it on 2026-11-20: "No red-first reproduction exists"), #5723, #7268, the strict-`xfail` residuals | each fix has produced the next residual and a red nightly |
| Entry-point parity | #5722, #7361, #7407, #5782, #5464 | the plan's T5; a reroute, not a patch |
| Structural steps of the plan | T1, T2, T5c, T5d, T6a, T19, and everything in tracks E and D | general remediation of core |
| Test restructuring, new gates, refactors, tidy-up | T16a, T17, T18; #7869; #7155, #6989 | the steer: tests are evidence, not authority; no user is blocked |
| Upgrade defects from 3.0.x and 3.1.x; probes | #5470, #5471, #5472; P1 to P19 | no decision of the next two increments waits on them [inferred] |
| The charter activation children in core | #6518 to #6535 | integration work, to be re-read against the Charter repository (item B) |

### 3.2 The largest individual items, as known limitations

| Limitation a user meets | Issue | State [read] | Why not fixed in this cycle |
|---|---|---|---|
| A research Mission cannot pass `gathering`; a documentation Mission in `gap_filling` cannot pass `generate`; neither type can be accepted (`accept` demands `tasks.md`) | #4221 (P2), #4034 (P2), #4906 (P1) | untouched since 2026-11-12, 2026-11-08, 2026-09-26; no pull request | the repair edits Python guard tables that the Charter integration is meant to replace with pack data. It is the plan's T4a. Decision 4 |
| `orchestrator-api consolidate-mission` lands without the reconciliation gate or rollback | #5722 (P1) | last substantive comment 2026-10-08 | T5a; land through `spec-kitty consolidate` |
| A commit made on the coordination branch during a first `consolidate` can be deleted at exit 0 | #7300 (P1) | no comment since 2026-11-06 | a narrow window; needs the teardown redesigned |
| A squash landing rewrites `status.json` of other landed Missions; two Missions got the same `mission_number` | #7887 (P1) | triaged 2026-11-27: "the archive-freeze gate catches it before merge" | hand restore per landing. It taxes every Mission landed in core, integration Missions included: the first exception candidate |
| A claim recorded by a generic `user` actor blocks acceptance (`REVIEW_NOT_INDEPENDENT`) | #7902 | opened 2026-11-28, untriaged | identity is T19 |
| An in-flight Mission wedges when its type's template changes | #5456 (P1) | section 2 | dormant while the pin is frozen |

### 3.3 Pull requests to park

Only #7797, and only if Events does not release. Lost: nothing permanent, but the rebase grows: its contract 1.30.0 is already overtaken (`main` documents 1.32.0, commit `9af7f2ec` [read]). No other open pull request should be closed unmerged.

## 4. The stopping point

### 4.1 The condition (each line is true or not)

1. The latest `ci-nightly` on `main` is green, or its only red suite has a recorded operator waiver.
2. No open pull request in core except integration work and bot regeneration.
3. Core #7881 is closed, or its ruling is withdrawn on the issue.
4. #7797 is merged or carries `pr:deferred`.
5. The known-limitations list exists and names every row of 3.2.
6. The freeze is stated in one place agents load (4.3).

### 4.2 Form

**Recommended: tag `v4.0.0rc9` at that commit, published as a pre-release, with the limitations section in its changelog.** The candidate is open, its notes assemble from fragments, the release workflow enforces line 1, and the Charter integration gets a named, installable base to be compared against.

A release candidate does not commit to the 4.0.0 trajectory: the roadmap already says GA "ships 'done when done'" (line 67 [read]). If nothing named 4.0.0 should ship now, the fallback is an unpublished annotated tag on the same commit with the same list.

### 4.3 What "frozen" means

| May merge into core | May not |
|---|---|
| Work that cites an issue or decision record of the Charter repository as its reason (later: Events) | fixes for P1, P2, P3 defects, however small |
| Test-only or CI-only repairs that turn a red `main` or nightly green | new gates, ratchets, forecast or reconciliation axes |
| Bot regeneration; documentation of what exists | refactors, test restructuring, tidy-up Missions |
| An exception granted by the product owner | new remediation Missions; squad or QA follow-up work |

**Exceptions.** The product owner decides. Recorded as a comment on the issue, in the form the tracker already uses ("Operator ruling (date): …"), plus one label. A request states what breaks for which user and why the integrations to come do not remove it. No exception by silence, none granted by an agent session.

**The 921 open issues.** No triage of each. One pinned issue states the freeze and its date. Every open issue is "after the freeze" unless it carries the exception label or an integration label. Two labels at most; no bulk edit; milestones stay as history. The labels `deferred` and `pr:deferred` already exist (label list [read]; their current use was not counted).

**Intake.** The nightly's automatic P0 escalation keeps running: it serves line 1. Agent-run QA rounds, squad follow-ups and triage sweeps produce most of the 73 issues a week [inferred from authorship of the issues read]; during the freeze they pause, or file without anyone acting. Decision 5.

## 5. Risk of stopping here

**What a user of the pre-release meets.** The rows of 3.2. The sharpest: the research and documentation types cannot be finished, beside a direction that calls non-software work equally legitimate; and the orchestrator API lands with weaker checks than the command.

**What the freeze leaves half-done.** The landing-soundness series stops with named residuals in ADR `2026-09-29-1` and `2026-10-04-5` (listed in `core:AGENTS.md` [read]). The activation alignment (#6518) stays open under core's rulings, which later Charter records contradict (A/15 Amendment 1, item 5 [relayed]): item F's subject. Four issues stay blocked on the pin freeze.

**What would force the freeze to be broken.**
1. A consumer Mission that cannot land (the #7881 class). The operator's ruling "consolidate is a must" makes each one an exception request. Expect several.
2. A red nightly whose cause is in product code.
3. The integration itself moving the built-in pin: #5456 wakes, and so do #7610 and #6987. That is integration work, not an exception, and must be planned as part of item B.
4. A security finding, or #7887 once hand-restoring `status.json` on every landing in core becomes the integration's own friction.

## 6. Our own plan against this

A/15 Amendment 1, "What remains startable tomorrow". Strict reading.

| Step | Verdict | Reason |
|---|---|---|
| T16a, T17, T18 | deferred | test-suite restructuring; T16a and T17 are already "needs revision" (`17-plan-against-direction.csv` [read]) |
| T1, T2 | deferred | consolidation of copies; no user is blocked |
| **T3** | **Charter integration** | the seam is the precondition of the client and proxy (CG-11). It starts when the Charter repository's plan asks for it, not before |
| T12a | Charter integration, a list | on the same request; costs nothing; not now |
| T4a | deferred; **decision 4** | fixes a real defect in tables the integration replaces |
| T5a | deferred; limitation #5722 | a reroute of the API landing path |
| T5c, T5b, T5d | deferred | entry-point parity; T5d also needs a change in Events |
| T1b | deferred | waits on about 53 read sites (core #7310 [relayed]) |
| T19b | deferred | needs T19a and an identity ruling |
| T6a | deferred | writes Mission-level event names before the Events contract questions are answered |
| Probes | deferred; P18 and P7 are desk work for item B | to be requested there if the Charter plan needs them |
| "Fixes needed today": #5456 | not a requirement | dormant; a blocker of the pre-release (section 2) |
| "Fixes needed today": #4221, #4034, #4906 | limitation; decision 4 | |
| "Consolidation defects that block or lose work" | **one requirement: #7881** | the rest of that class is 3.1 and 3.2 |

Completion requirements among the fifteen: **none as a step.** One defect from the amendment's fix list survives. After the stop, a step returns only as integration work or as an exception.

## 7. Decisions for the product owner

| # | Decision | Blocks | Default if not taken |
|---|---|---|---|
| 1 | **Is the stop the condition of 4.1, and is its form `v4.0.0rc9`?** | everything in this paper; the base of the Charter integration | the loop of 1.1 continues; rc9 stays open and grows |
| 2 | **Core #7881: fix it under the standing ruling, or withdraw the ruling.** | line 3; doc-kitty#403 | the issue stays unowned; a consumer stays blocked; the ruling stands unmet |
| 3 | **#7797: ask Events for a patch release carrying `EV:` #299, or park the pull request.** A request to the Events repository, which is its own authority | line 4; #5781, #7644 | parked by drift; the reviewed work is redone later |
| 4 | **Research and documentation Missions: ship rc9 saying plainly that they cannot be completed, or grant the first exception** (the minimal guard repair of #4221, #4034, #4906) | the limitations list; the credibility of "domain-agnostic" in a pre-release | they ship broken and undocumented, as in rc8 |
| 5 | **The freeze rule of 4.3, with who records an exception, and whether agent-run QA rounds and squad follow-ups pause.** | whether the freeze holds past its first week | exceptions by precedent; about 70 new issues a week keep presenting themselves as work |
| 6 | **Shard 2 of the nightly: repair, or a recorded waiver for rc9.** Small, but it is the one unexplained red | line 1 | the release workflow refuses to publish |

## 8. Could not read or establish

- The cause of the shard-2 timeout beyond the job's annotations.
- Work on branches with no pull request; whether an agent session is mid-Mission in core; who outside the core team and doc-kitty runs rc8 with Missions in flight.
- Whether #7901 turns the performance suite green: inferred from the failing test's file, not run.
- A/16 was used only to find issue numbers; every ruling quoted here was read on its issue or pull request.
