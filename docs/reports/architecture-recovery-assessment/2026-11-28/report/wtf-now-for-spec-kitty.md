---
doc_status: draft
updated: '2026-11-29'
---

# Executive summary

**Bottom line.** On 2026-11-29 the product owner and architect of Spec Kitty set an architectural direction, reset the planning, and answered the plan that came back. The sequence is decided: conclude the current remediation cycle at a deliberate stop, freeze general remediation of the main repository, integrate the Charter service, ship a pre-release, then integrate the Events service. The plan for it is agreed provisionally, with three additions from the product owner: the tag before the freeze is the last 3.x release; the 4.x cycle opens with the parts that cause friction, the test surfaces first; and a new repository, `spec-kitty/wayfinder`, should hold the planned design and the approved architecture. Two opposed advocates tested each addition and left 22 recorded disagreements, 10 of them open; they read the first addition in opposite ways. Nothing in this report authorises implementation, and it creates no work item.

A Mission is Spec Kitty's unit of planned work, from agreed intent to an accepted result. A work package is one bounded piece of a Mission. "Core" is the main repository, `spec-kitty`, and `main` is its integration branch. The Charter service owns governance: rules, mission types and lifecycle definitions. The Events service owns the record of what happened. A release candidate is a pre-release that an installer offers only to users who ask for one. The nightly is the full test run that core executes each night.

| Measure | Value | Source |
|---|---|---|
| Legs of the decided sequence | 5 | `direction/steer-2026-11-29.md` section 1 |
| Rows of the earlier plan; needed to conclude the current cycle | 139; 0 | `18` section E.2 |
| Open questions of the reconciliation; needed to conclude the current cycle | 41; 0 | `18` section E.1 |
| Conditions of the stopping point; known unmet | 6; the first, a green nightly | `18` section A.3; `19` section 7 |
| Nightly runs on `main` that failed in a row | 6 (runs 111 to 116) | `19` section 1.5, checked |
| Charter service operations marked ready | 78 of 81 | `18` section 0, relayed |
| Candidate conflicts between rulings of different repositories | 16 | `18` section F; `18-authority-conflicts.csv` |
| Disagreements recorded in the dialectic; open, narrowed, conceded | 22; 10, 5, 7 | `19-disagreements.csv` |
| Upgrade steps that drop out if `main` is released under a 3.x number | 28 | `19` section 1.5, checked |
| Commits on `main` since the last stable release, 3.2.7 | 12,355 | `19`, opening, checked |
| Guarantees the test suite holds; asserted where a user would see them; of those, nightly only | 41; 22; 6 | `19` section 2.5, relayed |
| Decisions for the product owner in this report | 10 | Part D |

**What happened.**

1. **The direction makes Spec Kitty a system for any kind of work, and half of what it needs already exists.** Software development becomes one application among several. The Charter repository already declares lifecycles, checks and executable assets as data, the nine-state work-package lifecycle among them. Core does not read them, and no component runs an asset (`17` section 0, items 1 and 2).
2. **The steer reset the planning and moved authority to the component repositories.** The Charter and Events repositories are the primary authority for their concerns; core is a consumer. Capabilities and guarantees are to be preserved, their present implementations are not (`direction/steer-2026-11-29.md` sections 2 and 3).
3. **The planning response cut the remaining work of the cycle to a short list.** None of the 139 plan rows and none of the 41 questions is needed to stop. Six conditions define the stop, and four items stand before it (`18` sections A and E).
4. **The product owner agreed, with a correction that can be read two ways.** One advocate reads "the latest 3.X release" as the present `main`, released as a final stable 3.x. The other reads it as the existing release 3.2.7, with the stop on `main` tagged and nothing published. Both say only the product owner can choose (`19` section 1.1).
5. **The dialectic brought facts the decision did not have, and narrowed the other two questions.** Releasing `main` under a 3.x number is not a renumbering: 28 upgrade steps drop out, the release check refuses the tag, and projects already upgraded by a release candidate refuse the lower version. On tests, neither side defends deleting before replacing. On Wayfinder, both sides arrive at a small public repository that restates nothing a component owns (`19` sections 1.2, 2.2, 3.2).

**Still open.** The freeze has not begun: the first condition of the stop is unmet, and the cycle does not end unaided. See Open risks.

**What we need from the product owner.** Four of the ten decisions of Part D gate the rest.

- **Say what "the latest 3.X release" names.** The text supports both readings. A new release from `main` needs two code changes; the other reading needs none (`19` section 8, row 1).
- **Make the three calls that close the cycle.** One defect carries a standing ruling that it must be fixed, one reviewed pull request waits on an Events release, and two built-in Mission types cannot be finished (`18` section 0, decision 2).
- **Say what "removing and rebuilding the test surfaces first" means, and whether the change to the agents' test rules is the first act.** Three rule texts in force today order tests that are bound to internal structure (`19` section 2.5).
- **Found Wayfinder small and public, and name the one act that makes a page authoritative.** The one earlier architecture site in the ecosystem went stale in two months, and no ratifier exists anywhere (`19` sections 3.4 and 3.5).

# Part A. What is decided, by whom, and where it is recorded

## A.1 Five kinds of statement

This report keeps five kinds of statement apart. Each table and paragraph says which kind it carries.

| Kind | Meaning |
|---|---|
| Decided | The product owner and architect said it in one of the three documents of 2026-11-29, kept verbatim under `direction/` |
| Recorded | A repository's own authoritative record says it: a decision record, a charter, a ruling on an issue, a rule in force |
| Found | The investigation read it, counted it or re-ran a read-only command for it |
| Proposed | This engagement suggests it. Nobody has ruled on it |
| Disagreed | The two advocates of the dialectic did not converge on it |

The three documents are the architectural direction, the steer that reset the planning, and the response to the planning proposal. Where they differ from the earlier rulings R1 to R30 of this engagement, they prevail (`00-mandate-and-rulings.md`). They sit in a report folder. They are not yet a decision record in any repository, which is the subject of decision 8.

## A.2 Decided by the product owner

| Decision | In the product owner's words | Where |
|---|---|---|
| The sequence | "1. Conclude the current remediation cycle. 2. Freeze general remediation work on the existing Core implementation. 3. Focus on the finalisation and integration of the Charter service. 4. Deliver a 4.x pre-release incorporating that integration. 5. Subsequently focus on Events service integration." | steer section 1 |
| The stop is deliberate | "We need a deliberate stopping point, not another expanding programme of corrective work." | steer section 1 |
| What the freeze leaves open | "Changes demonstrably necessary for the authorised service integrations are a separate concern. Any other proposed exceptions should be brought to the product owner for consideration." | steer section 1 |
| No release trajectory, no date | "We are not committed to the existing 4.0.0 release trajectory." | steer section 1 |
| Authority of the component repositories | Charter for governance, doctrine, mission definitions, lifecycle definitions and assets; Events for event contracts, persistence, replay, projections and event communication. "Core and CLI are consumers of these capabilities." | steer section 3 |
| Guarantees, not implementations | "Preserving intended capabilities and guarantees is an objective. Preserving their current implementation is not." | steer section 2 |
| The nine-state lifecycle | "The existing nine-state software development WP lifecycle is a reference configuration, not a universal domain requirement." | direction section 3; steer section 5 |
| Human in Charge | "Explicit human approval is required where the applicable governance demands it. It is not necessarily a mandatory transition in every lifecycle." | steer section 6 |
| The final 3.x cut | "the tag before the freeze should be the latest 3.X release, not the first 4.X" | response |
| How the 4.x cycle opens | "start remediating the friction-inducing parts, preferably by removing and rebuilding the test surfaces first" | response |
| Tests are evidence | "Existing tests are evidence of implementation behaviour. They are not automatically authoritative statements of product intent." | steer section 8 |
| Nothing is authorised | "No decision has been made to rewrite Core." "No new implementation is authorised by this steer." | steer section 11 and closing |

Three points need care.

**The agreement with the plan is one sentence.** The response says "agreed with provisionary plan" and then corrects it. It does not choose among the options the plan left open, such as the three calls that close the cycle. Those stay decisions (Part D).

**Human in Charge is authority, not a step.** The steer distinguishes human authority, human participation and human approval. Humans set objectives, governance and delegated authority. A Mission may be wholly automated inside that authority. Approval by a human is required where governance asks for it.

**Wayfinder is the product owner's own proposal.** The response puts it as "I think it would be wise to capture our planned design, and approved current architecture" in a new repository that "uses the `doc-kitty` system and conventions". It may also store the high-level architectural quality attributes and acceptance criteria, to be distributed to the repositories by responsibility. doc-kitty is the ecosystem's documentation toolkit. It is a proposal the dialectic tested, not yet a ruling on shape or content.

## A.3 Recorded in a repository's authoritative record

These records exist independently of this engagement. Each bears on a decision in Part D. "Checked" means the recorder of the dialectic re-read the source on 2026-11-29.

| Record | What it says | Bears on | Read how |
|---|---|---|---|
| Core's charter | "3.x, Closed. The last release was 3.2.7"; the 3.3.x cycle was retired without shipping | decision 1 | checked |
| Core's upgrade engine and its decision record `2026-10-17-1` | an upgrade step runs only when its target version is at or below the version being installed, "an UPPER bound (#6431)" | decision 2 | checked |
| Core's release check | refuses any version not above the latest tag; the same text is on the 3.2.x branch | decisions 1 and 2 | checked |
| `core:` #7881, ruling of 2026-11-25 | "consolidate is a must; if core needs a hotfix, it is to be done" | decision 3 | relayed |
| Charter decision record 0022 | "The first route switched to the service needs 1.0.0" | decision 7 | read by the planning response |
| `CH:` #128 and #549 | no cutover step yet; a release hold. Their named conditions are closed; no lift is recorded | decision 7 | state and dates read |
| Charter decision record 0033 | the project's `activation.yaml` is the source of truth; its amendment calls the change of meaning "a breaking change" | the pre-release | relayed |
| Events lane vocabulary | the nine state names are a "durable" contract of the released package | the Events leg | relayed |
| Core's agent guide, `DIRECTIVE_041` and the per-change coverage check | "Every new branch/helper needs tests in the same PR"; deletion only for "provably zero-coverage or superseded tests"; 90% of changed lines covered | decisions 4 and 5 | checked |
| doc-kitty's convention | a `draft` page is "WIP, not authoritative" and unpublished; accepted decision records are immutable | decisions 8 and 9 | checked |
| The Product Promise store, in `spec-kitty-qa` | `ratifiers: {}`; five identifiers; "Promise wording, slugs and status never leave this repository" | decision 9 | checked |

`CH:` marks the Charter repository, `EV:` the Events repository and `core:` the main one. "Consolidate" is the command that lands finished work. A lane is the Events contracts' word for a work-package state.

## A.4 Found by the investigation

- **The declaring half of the direction exists; the executing half exists nowhere.** Charter declares lifecycles, checks and assets. No component runs an asset, no execution request is recorded, and Events delivers nothing to anyone (`17` section 0).
- **Names are configuration; meanings are essential.** Several rules hang on one state name, for example that a dependency is satisfied at `approved`. A custom lifecycle has nowhere to say which of its states carry those meanings (`17` section 0, item 4).
- **Three contracts were about to fix the software configuration.** The two Events service contracts and the events package would have closed the nine state names and five phase names (`17` section 0, item 6).
- **The earlier plan's critical path was misplaced.** Of 139 rows, 19 should stop or wait, the critical path among them (`17` section 0, item 7).
- **The Charter service is nearly built and the integration has no plan.** 78 of 81 operations are ready; core has no pin, client or proxy for it (`18` section 0, relayed).
- **Sixteen candidate conflicts between rulings of different repositories** were re-read, and nine statements this engagement made earlier are corrected (`18` sections F and L).
- **The cycle does not end unaided.** 73 issues were opened and 42 closed in seven days (`18` section A.3, relayed).

A pin is the exact version of a dependency that core records and verifies.

## A.5 Proposed by this engagement

Nothing in this list is ruled. The product owner's agreement is provisional and general.

- The six conditions of the stop and the table of what "frozen" means (`18` sections A.3 and A.4).
- The smallest first Charter integration and the pre-release criteria (`18` sections 0, B and C).
- The Events safeguards with a stated end (`18` section D.3).
- The rule that a cross-repository subject has one home record and every other repository holds a pointer (`18` section F).
- Four candidate coordination semantics an engine cannot operate without (`18` section I).
- Seven small experiments, each tied to one of four separate questions (`18` section H).

# Part B. The plan as it now stands

The plan is the planning response (`18`), corrected by the product owner's response and by what the dialectic established (`19` section 7). Each change is marked **[Amended]** and collected in B.7. The plan is a proposal with provisional agreement; no part of it is scheduled.

## B.1 The stopping point and its conditions

The stop is one commit on `main`. Six conditions define it; each is true or false.

| # | Condition | As read on 2026-11-29 |
|---|---|---|
| 1 | The latest nightly on `main` is green, or its only red suite has a recorded operator waiver | unmet: runs 111 to 116 failed |
| 2 | No open pull request in core except integration work and bot regeneration | 7 open when read |
| 3 | `core:` #7881 is closed, or its ruling is withdrawn on the issue | open, no comment |
| 4 | `core:` #7797 is merged or carries the deferral label | draft, in conflict with `main` |
| 5 | The known-limitations list exists and names every limitation the stop ships with | absent |
| 6 | The freeze is stated in one pinned issue and in the guide agents load | not reported |

Four items stand before the stop: a green nightly, the defect #7881, the pull request #7797, and four ready pull requests waiting for a merge. A written list of limitations is the fifth piece of work. The limitations the stop ships with include two built-in Mission types that cannot be finished and two consolidation defects that can lose or rewrite recorded work (`18` section A.2).

**[Amended]** The planning response tagged the stop `v4.0.0rc9`. The response replaces that. The tag's name now waits on decision 1. The recorder also found that core's release workflow runs on any pushed tag of the form `v*.*.*`, so a tag of that form starts publication (`19` section 1.4).

Both advocates agree on one thing that does not wait: the freeze begins at a tag on the stop commit, whether or not anything is published.

The stop is declared, not reached. The backlog will not arrive at it.

## B.2 The freeze and its exceptions

| May merge into core | May not |
|---|---|
| work that cites an issue or record of the Charter repository, later Events, as its reason | fixes for defects of priority P1 to P3, however small |
| test-only or CI-only repairs that turn a red `main` or nightly green | new gates, ratchets and landing checks |
| bot regeneration; documentation of what exists | refactors, test restructuring, tidy-up Missions |
| an exception granted by the product owner | new remediation Missions; follow-ups of review squads or QA rounds |

An exception is asked for on the issue: what breaks, for which user, and why the coming integrations do not remove it. The product owner grants it in the tracker's existing form with one label. None is granted by silence or by an agent session. Open issues are not triaged one by one; each is "after the freeze" unless it carries the exception or an integration label.

**[Amended]** "Test restructuring" is in the right-hand column. The response asks for test work first in 4.x. The named test work therefore needs a recorded exception with a fixed list (decision 5). Until it is granted, the column stands.

**[Amended]** If a stable release is cut from `main`, two things are added: a maintenance branch at the tag, taking security and data-loss fixes only, each by recorded exception, with a nightly of its own; and the first freeze exception, the change to the upgrade rule, granted before the freeze begins (decision 2).

## B.3 The Charter leg

The leg starts in the Charter repository, not in core.

1. Two holds block the start. Their conditions are closed; nobody recorded a lift.
2. The Charter repository does not track core work "until incorporation". Incorporation is now the authorised work, so the leg's first deliverable is the incorporation plan, written there.
3. Core then works as a consumer, in order: a pin for the Charter service and a pack source for it; the launch policy on, with a security review; a generated client and proxy with every read still answered in-process; the mapping and first registration of `activation.yaml`; the first switched read.
4. The smallest first integration is one read: the governance an agent receives for its next action. Stop and look before widening.
5. Core's records still instruct the opposite of later Charter records on two subjects. By the steer's rule Charter's records prevail; core's records, its charter and its agent guide need one correcting change.

The pin freeze is a standing rule that stops core from moving its pack pins. The steer says it "must not indefinitely prevent the integration it was intended to protect". The proposal is to narrow it, not lift it: the pins the Python reader consumes stay frozen, and the service's pack source is a separate pin that moves as a step of the integration.

**[Amended]** The gates that the integration must amend enter the test register with a class and an owner, so that amending them is a listed act (agreed by both advocates on topic 2; not ruled). **[Amended]** One bearing nobody argued: the change to `DIRECTIVE_041` arrives through a pack pin bump, while this section freezes pins.

## B.4 The pre-release criteria

Five things a user can check:

1. A clean install obtains the pinned Charter service with a verified digest. Nobody starts a service by hand.
2. A Mission runs from specification to landing on the reference configuration.
3. The governance an agent receives comes from the service: turning a directive off changes the next action.
4. With the service unable to start, the command stops with a named error and a remedy.
5. A project on the last candidate upgrades with its governance in force, or each change is reported.

Eight further criteria are listed in `18` section C.1, among them that no core record instructs the opposite of a Charter record. Not required: readiness for general availability, the 1.0.0 contract, every read switched, the Python charter deleted, a non-software Mission, Events integration.

One ruling is needed before the pre-release. The Charter service changes what an absent activation key means: for most kinds from "everything in force" to "none". The options are to migrate on upgrade, to refuse with a remedy, or to keep the old meaning for reads not yet switched.

**[Amended]** The criteria gain the boundary tests the pre-release requires; which ones is decision 6. **[Amended]** The pre-release's version name is reopened. The planning response chose `4.1.0a1`. One advocate says the next candidate is `4.0.0rc10`. The package index already carries a yanked `4.1.5`. The name is needed before tagging, not now.

## B.5 What Events waits for

Events waits for the Charter pre-release and for one decision that no repository owns: which component judges whether a work package may change state. The proposed first increment is one writer for every row of the event ledger, at today's location, with that judge named. No broker, queue or daemon is in scope.

Other prerequisites: a Mission records which lifecycle definition it runs under; an Events release candidate carries the current write content; the Events repository states that the paused work is paused.

## B.6 The safeguards

The steer asks to pause commitments that would foreclose the direction, and to discard nothing useful.

| Pause | Do not discard |
|---|---|
| a final release of either Events service contract or a new major of the events package | the nine states as the reference lifecycle; release candidates |
| `EV:` #166, #167, #168 (moving acceptance, landing and the front door into the Events service) and #164 (a host for gate plugins) | one canonical writer; the claim rules |
| growth of the hand-copied state rules | the test corpus as evidence; the integrity checks of the write path |
| binding the judging writer in core (`core:` #6195) | the launcher policy; failing closed with a named code |
| new read routes on the present schema without a named consumer | core's single read seam |
| a second git field as a required key | the compare-and-swap commit, as the git provider's guarantee |

None of the paused items has work in flight; pausing costs a statement (`18` section D.3, relayed). The proposal adds an end to the pause: until the judge, the state semantics and the content of the readout are ruled.

One earlier sentence is withdrawn. The reconciliation said that if two experiments fail, "no engine work is justified". The steer rejected that: a failed experiment shows a limit of today's implementation or contracts, not that the capability is unwanted (`18` section H).

## B.7 The amendments in one table

| Part of the planning response | As written | As it now stands | Changed by | Waits on |
|---|---|---|---|---|
| Section 0, decision 1, A.3 | tag `v4.0.0rc9` | not that tag; the name is open; a `v*.*.*` tag starts publication | the response; the recorder's check | decision 1 |
| A.3, line 1 | green or waived nightly | stated as unmet: runs 111 to 116 failed | the recorder's check | the stop |
| A.4 | "test restructuring" may not merge | named test work by recorded exception | the response; both advocates | decision 5 |
| A.4 | no maintenance line | a maintenance branch and the upgrade-rule exception, if a stable release is cut | the dialectic | decisions 1 and 2 |
| A.2, decision 2 | two Mission types and two defects ship as limitations of a pre-release | whether they block a stable label | the dialectic | decisions 2 and 3 |
| B.3 | gates to amend, as a list | entered in the test register with class and owner | both advocates | not ruled |
| B.5 | pins frozen, narrowed | conflicts with the directive's pin bump | the recorder | not argued |
| C.1 | eight criteria | plus the boundary tests required | the dialectic | decision 6 |
| C.4 | `4.1.0a1` | reopened | the dialectic | before tagging |
| Decision 7, F | where the steer lives | Wayfinder once founded; until then `direction/` | the response; both advocates | decision 8 |
| G | report files to a follow-up branch | which files move, and when | the dialectic | decision 10 |
| L | nine statements to disregard | three more: "tag `v4.0.0rc9`", "all 41 at tier 1", "the catalogue as Wayfinder content" | the dialectic | none |

# Part C. The dialectic: three decisions under test

## C.1 How it was run, and how to read it

Each of the three additions was given to two advocates with opposed briefs. Each wrote a position paper and then a rebuttal to the other. A recorder aggregated the twelve papers, decided nothing, and re-checked facts at the source.

Three things follow for the reader. Agreement between opposed advocates is evidence, because each reached it from an opposed brief. The rebuttals were written in parallel, so a point first raised in a rebuttal was never answered. And on three questions the rebuttals crossed: each side moved to the other's first position.

Of 22 disagreements, 10 are open, 5 are narrowed and 7 were conceded, 3 by the first advocate of a pair and 4 by the second. All 22 are in the appendix.

## C.2 The final 3.x cut: the first question

**The sentence can be read two ways, and the readings lead to different work.**

> "the tag before the freeze should be the latest 3.X release, not the first 4.X. After the 3.X final cut ( non-RC release if viable and functional ), we cut to the 4.X cycle"

| | Reading one (advocate 1A) | Reading two (advocate 1B) |
|---|---|---|
| The final 3.x is | the present `main`, released as a new stable 3.x | the existing release 3.2.7, declared final |
| The stop on `main` | is that release | is a tag; nothing is published |
| Support in the text | "if viable and functional" has nothing to test on a release that shipped in September; 3.2.7 is not on `main`'s history, so it is not "a tag before that freeze" | core's charter records 3.x as closed with 3.2.7 its last release; a new 3.x "reopens a line the charter closed" |
| Code changed | two changes: the upgrade rule and the release check | none |

Both advocates say the two readings are equally textual and that only the product owner can choose. The first advocate adds: if 3.2.7 may stand, "I have no remaining argument for cutting."

**Agreed by both sides.**

- The stop is a tag on the stop commit of `main`, and the freeze begins there.
- Releasing `main` under a 3.x number is not a renumbering. Upgrade steps drop out, the release check refuses the tag, and projects upgraded by a candidate refuse the lower version.
- The repair for the upgrade steps is one rule where versions are compared, with an amendment to the decision record. Shipped upgrade steps are not edited.
- No installer offers a 3.x to a user of a release candidate. Those users stay on the eighth candidate. Nothing is withdrawn from the package index.
- A stable 4.0.0 on the present `main` is off the table.
- A stable release from `main` creates a maintenance line with its own nightly.
- `main` has removed commands since 3.2.7. As a minor release that breaks the project's own versioning rule.
- Neither side has usage figures.

<div style="break-inside: avoid">

**Disagreed.**

| Question | First advocate | Second advocate | Status | What would settle it |
|---|---|---|---|---|
| What "the latest 3.X release" names | the stop commit of `main`, released | 3.2.7, already released | open | one sentence from the product owner |
| May the upgrade rule change under the freeze | an exception granted before the tag; without it "releasing `main` as 3.x is not viable" | "product code in the upgrade engine, written under a freeze, for a line that then closes" | narrowed: the form is agreed, its acceptability is not | the architect's statement of the rule; one upgrade run through a 3.x build and then a 4.0.0 candidate |
| The bar for a stable label | no worse than 3.2.7, a proven upgrade from it, no waiver | a green nightly on the exact commit, every built-in Mission type completable or removed, no open data-loss defect of priority P1 | narrowed | whether `core:` #7300 and #7887 also occur on 3.2.7; a ruling on whether they block |
| Whom a stable 3.x serves | stable users get the commits they never received | "The stable channel is what protects those users today." | open | download counts by version |
| The name of an unpublished stop tag | in the 3.x series | no version, for example `stop/2026-11` | open | the product owner's choice |

</div>

Three points were conceded: a stable 4.0.0 with a 5.x cycle (withdrawn by its proposer), the dependency pins as a cost of a 3.x cut (withdrawn), and the count of upgrade steps (nineteen withdrawn for 28).

**Facts that came to light.**

- 28 upgrade steps declare a 4.0.0 candidate as their target. Under a 3.x number none of them would run on a project coming from 3.2.7.
- Six ecosystem repositories are already recorded at the eighth or ninth candidate. A 3.x build refuses them.
- The release check refuses any new 3.x tag, on `main` or on the 3.2.x branch. Neither advocate says whether the check is changed or waived.
- Two open consolidation defects of priority P1, `core:` #7300 and #7887, were found on the 4.0.0 line. Whether 3.2.7 has them was established by nobody.
- The package index holds stable 3.2.7, candidates one to eight, and two versions published and withdrawn in April 2026, `4.1.5` and `4.2.0a1`.

## C.3 Removing and rebuilding the test surfaces first

> "start remediating the friction-inducing parts, preferably by removing and rebuilding the test surfaces first"

A boundary test enters through a command a user could type and checks what a user could observe. The guarantee catalogue is this engagement's list of 41 guarantees the present suite holds.

**Agreed by both sides.** The advocates reached the same first steps from opposite briefs.

- **Neither defends "delete, then rebuild".** Read literally, the response "would lose the 19 guarantees" that no boundary test holds in full today.
- The order: change the agents' test rules; register tests and gates in the steer's three categories; write boundary tests on unchanged code for the five failure scenarios held only below the boundary.
- Removal is by named set, after each guard is switched off once and the boundary test is seen to fail.
- Tests of the Python charter retire with each switched read. The integration does not need removal to start.
- The per-change coverage check must not fail a change that only removes tests.
- A green or waived nightly precedes the first removal.
- The work needs a recorded exception to the freeze, with a fixed list.

<div style="break-inside: avoid">

**Disagreed.**

| Question | First advocate (2A) | Second advocate (2B) | Status | What would settle it |
|---|---|---|---|---|
| May a set leave the per-change check, or be deleted, while its mechanism stays | "frozen code has little use for change detectors"; now: first to the nightly, deletion waits | the code that changes under the freeze is the Charter leg's; now: accepted outside that footprint, with a green nightly | narrowed; the rebuttals crossed | one trial set of more than 30 tests, hidden guarantees counted |
| The stopping condition | every failure scenario and every nightly-only guarantee checked per change | the five failure scenarios plus the guarantees the pre-release's switched reads touch | narrowed | sizing the difference; timing the first ten tests |
| Timing | before core-side Charter work, beside Charter-side preparation | inside the Charter leg, slice by slice; "legs grow" | narrowed | the two Charter holds lifted with a date, against the measured length of the test work |
| Form of the exception | one exception, list fixed on opening | the rule change with the record corrections; footprint work as integration; the rest per set | open | the product owner's ruling |

</div>

Two points were conceded in part: that every later step pays the suite's cost (not shown for the Charter leg), and that the rebuild becomes the next programme ("That is bounded").

**Facts that came to light.**

- The suite is 4,369 test files and 1,443,771 lines, against 524,936 lines of product code.
- Three rule texts in force order tests bound to internal structure: the agent guide, `DIRECTIVE_041` and the 90% coverage check. Both advocates say agents build what the rules reward.
- Directories taken out of the per-change run execute in the nightly only, and the nightly is red.
- 855 test files import the Python charter. They do not fail an integration; they obstruct the later deletion.
- Six guarantees have their only boundary test in the nightly. "An oracle nobody sees before a merge is not one."

**Unanswered by either side.** Tests written today pin today's verdicts, and three verdicts change by a decision not yet taken. Nine documented capabilities, a human accepting the Mission among them, have no entry in the catalogue.

## C.4 A new repository, `spec-kitty/wayfinder`

The side briefed to oppose conceded the repository. The side briefed to defend it conceded the size.

**Agreed by both sides.**

- **A new, public repository in doc-kitty's convention.** The planning and QA repositories are private, which rules them out as a home that public records cite.
- It is the home only for what no component owns: the last row of the steer's authority table. For what a component owns it holds a pointer and "no restatement".
- "Approved current architecture" means responsibilities, authorities and decisions in force. **No description of any component as built.**
- The founding records are placed verbatim. A page's status separates proposal from approval; `draft` pages do not reach agents.
- Distribution is allocation: an identifier and the repositories that owe a check. No text is delivered.
- The operator-experience principles of the steer and the fitness criteria of the direction are Wayfinder content.
- The planning repository's older target architecture is marked historical in the same act.
- The first test is use: core's record corrections cite Wayfinder. "If they do not, the repository has no reader and should stop."
- Reports are evidence, kept outside the rendered pages.

<div style="break-inside: avoid">

**Disagreed.**

| Question | First advocate (3A) | Second advocate (3B) | Status | Whose decision |
|---|---|---|---|---|
| The founding records | `durable` context, with a first decision record stating what is adopted; three sentences of the direction "do not survive as written" | one decision record each, "`active` from the day they are placed" | open | product owner |
| Who ratifies cross-component guarantees | the product owner, not the Product Promise ratifiers | a guarantee a user can observe is a Product Promise and has only that identifier; one ratifier per kind | open; not contradictory | product owner |
| The planned design | required: "The response asks for it first" | an optional fifth section | open | product owner |
| The authority index | hand-written, then generated | generated, then hand-written | open; the rebuttals crossed | architect |
| Which report files move | final reports only, then all | all in an excluded folder, then final reports only | open; the rebuttals crossed | product owner |
| Where unratified guarantees sit | under `architecture/` | under `plans/`: "Architecture describes the present" | open | architect |

</div>

Two points were conceded: placing the catalogue of 41 guarantees in Wayfinder ("I withdraw that"), and the objection that Wayfinder is a seventh place for decisions (dropped once the older architecture is marked historical).

**Facts that came to light.**

- The one prior case went stale. The planning repository's architecture site has 113 pages and 57 files of decision records, its last commit is dated 2026-09-27, and it declares itself "not binding" until ratified.
- No ratifier exists. The Product Promise store has an empty ratifier list, and its wording may not leave a private repository. A public pointer to a promise identifier is opaque.
- Nothing in doc-kitty fails a stale page. Link checks "catch dead pointers, not contradictions". The check that a repository took up what was allocated to it does not exist.
- Core's report folder holds 2,118 files and 85 MB.
- Whether `spec-kitty/wayfinder` already exists was not checked: the address answered 403.

## C.5 How the three bear on each other

The freeze starts at the tag under either reading of decision 1. A stable cut adds a second line with its own nightly and puts the first freeze exception before the freeze.

"First" for the test work means first in 4.x. As the advocates left it, it does not displace the sequence. Whether core-side Charter work waits for it is undecided. A 3.x maintenance branch would keep the old suite and its rules alive for as long as it lives.

Wayfinder gives the last row of the steer's table a repository and changes no component's authority. It answers the first half of the planning response's decision 7, where the steer lives. The second half, correcting core's records, becomes its first use.

<div style="page-break-before: always"></div>

# Part D. The decisions for the product owner now

Ten decisions, most gating first. Rows 1, 2, 4 to 6 and 8 to 10 are the dialectic record's decisions in its order, with some joined. Rows 3 and 7 are carried from the planning response, whose options the agreement did not choose among. The default is what holds if the decision is not taken.

| # | Decision | Options as left | Default | Blocks |
|---|---|---|---|---|
| 1 | What "the latest 3.X release" names | a new stable 3.x from `main`; or 3.2.7 final and an unpublished stop tag | tag the stop, publish nothing, freeze | the tag's name; decision 2; the freeze text |
| 2 | Only if a new release: the upgrade-rule exception, the stable bar, the maintenance line and the number | grant or refuse; "no worse than 3.2.7" or "no open data-loss P1"; 3.3.0 or 3.4.0 | exception not granted; no stable label; no release | any 3.x from `main` |
| 3 | The three calls that close the cycle | fix `core:` #7881 or withdraw its ruling; land `core:` #7797 or park it; two Mission types as a stated limitation or the first exception | #7881 unowned and a consumer blocked; #7797 parked by drift; the two types ship broken and unmentioned | stop conditions 3 to 5 |
| 4 | What "removing ... first" means, and the agents' test rules as the first act | the agreed order, or removal before replacement; authorise or defer | the agreed order; agents keep the present rules | every test written in 4.x |
| 5 | The exception for test work | one fixed list, or split; may a set leave the per-change check while its mechanism stays | "test restructuring" stays forbidden; tests retire with their mechanism | the freeze table; removals outside the Charter footprint |

| # | Decision | Options as left | Default | Blocks |
|---|---|---|---|---|
| 6 | Which boundary tests the pre-release requires, and whether core-side Charter work waits for them | five failure scenarios plus what Charter touches; or also the six nightly-only | the narrower list; no default recorded for the timing | the pre-release criteria |
| 7 | Open the Charter leg | ask for the lift of the two holds and for the incorporation plan; narrow the pin freeze; may a pre-release switch one read on a contract below 1.0.0 | core has nothing to pin; the freeze and the integration wait for each other; the service ships installed and unused | the Charter leg; pre-release criterion 3 |
| 8 | Found Wayfinder, small and public, with the older architecture marked historical | small; or wider, with components described as built | small; not founded until the older one is marked | a citable home for the steer; the record corrections |
| 9 | Approval and ratification in Wayfinder | which act makes a page authoritative and who performs it; do the founding records bind sentence by sentence; who ratifies | nothing is authoritative; records are `durable` with an adopting record; none ratified | the first citation |
| 10 | Candidate users and report files | cut `4.0.0rc10` from the same content after the stop, or they wait; move all, part or none of the reports | they wait on the eighth candidate; reports stay in core | the candidates' upgrade path |

Decision 7 is partly the Charter repository's to take: it owns the lift and the rule on 1.0.0. The product owner's part is to ask and to rule on the freeze.

Carried with their defaults, not needed now (`18` section 0 and E.3):

- Whether core reads lifecycle definitions from the pack inside the Charter leg or after the pre-release. Default: after.
- The Events safeguards with a stated end. Default: the pause holds by a numbering rule with no end.
- Before the pre-release: the ruling on the changed activation meaning, and the version name.
- Before the Events leg: which component judges a state change.

<div style="page-break-before: always"></div>

# Part E. What to stop, and what must not be stopped

The lists combine the reconciliation's close (`17` section 9), the planning response and the dialectic. One earlier item changed and is marked.

## E.1 Stop, or do not start

| What | On whose word | Source |
|---|---|---|
| General remediation of core after the stop: defect fixes, new gates, refactors, new remediation Missions | decided | steer section 1; `18` section A.4 |
| Agent-run QA rounds and triage sweeps | proposed, agreed provisionally | `18` section 0, decision 1 |
| A lifecycle-definition format of core's own | decided | steer section 4.1 |
| Final releases of the Events service contracts and a new major of the events package | decided as a pause | steer section 7; `18` section D.3 |
| Moving software-specific checks, acceptance and landing into the Events service | decided as a pause | steer section 7; `18` section D.3 |
| Any broker, queue, scheduler or daemon for dispatch | found: no need shown | `17` section 9; steer sections 4.3 and 7 |
| The earlier plan's critical path, which reshapes git storage | proposed | `17` section 0; `18` section E.2 |
| Tagging the stop `v4.0.0rc9` | decided | response; `19` section 7 |
| A stable 4.0.0 on the present `main` | agreed by both advocates | `19` section 1.2 |
| Deleting tests before their guarantees are held elsewhere | agreed by both advocates | `19` section 2.2 |
| Treating "all 41 guarantees at the boundary" as the end of the test work | withdrawn by its proposer | `19` section 2.3 |
| Placing the guarantee catalogue in Wayfinder | withdrawn by its proposer | `19` section 3.3 |
| The rule "if two experiments fail, no engine work is justified" | withdrawn | `18` section H |

## E.2 Must not be stopped

| What | On whose word | Source |
|---|---|---|
| The work that reaches the stop: a green nightly and the calls of decision 3 | proposed, agreed provisionally | `18` section A.1 |
| Test-only and CI-only repairs that turn a red `main` or nightly green | proposed, agreed provisionally | `18` section A.4 |
| Work that cites a Charter record, later an Events record, as its reason | decided | steer section 1 |
| The guarantees of the reference git provider | decided | steer section 7 |
| Protection against meaningful failure scenarios when implementation tests go | decided | steer section 8 |
| The nine states as the reference lifecycle, one canonical writer, the claim rules, failing closed with a named code | proposed | `18` section D.3 |
| Historical records, kept available as history | decided | steer section 3 |
| The release candidates already published | agreed by both advocates | `19` section 1.2 |

**Changed.** The reconciliation listed "defects users meet" first among what must not stop. The steer froze general remediation after it. Under the plan those defects ship as stated limitations unless the product owner grants an exception. Decision 3 holds the two cases already known.

# Part F. How far to trust this

## F.1 What was read at the source, and what was relayed

This report read only the files of the assessment folder. Its author opened no repository, issue or package index.

The recorder of the dialectic re-read sources or re-ran read-only commands on 2026-11-29 for every fact marked "checked" in Parts A and C. The planning response re-read live only what its first page rests on: four pull requests and one issue in core, the two Charter holds by state and date, the last three nightly runs, one schema and one line of a Charter decision record. Every other reference in it is relayed from four input papers. The reconciliation relays its tracker rulings from earlier triage; nobody re-read those issues for it.

Relayed and not re-checked by the recorder: the split of the 41 guarantees, which its own source marks as inferred; the share of tests that reach private names; the results of the test experiments; the size of the rebuild; the figure of 78 of 81 operations.

## F.2 What was never built or run

Nothing was built or run at any stage. Every "one run settles it" is unrun:

- no upgrade of a 3.2.7 project through a 3.x build;
- no attempt to reproduce the two consolidation defects on 3.2.7;
- no trial set of tests, and no timing of a test driver;
- no first switched read, no service start-up time, no clean install;
- none of the seven experiments.

## F.3 Corrections made to earlier statements

- **Nine statements of this engagement are corrected** and listed in `18` section L. Example: an earlier paper said a Charter record put core's client after general availability; the record sets an order and does not mention it. Three more are added by the dialectic (B.7).
- **The reconciliation corrected its inputs.** The store of Product Promises holds 2 pages, not 27.
- **The recorder's figures differ from the advocates' papers, and prevail.** The nightly failed six runs in a row, not three or four. 28 upgrade steps, not nineteen. 12,355 commits since 3.2.7, not 12,346, because `main` moved during the exercise. 2,118 report files, not 2,104. A re-run search finds 16 of the 41 guarantees naming git landing terms, not 18.
- **This engagement's own earlier reports are superseded as plans.** The second edition's findings stand as background; its sequence does not.

## F.4 What nobody could establish

- Whether `spec-kitty/wayfinder` already exists.
- How many users run the stable release and how many a candidate. Nobody read download figures.
- Whether the two data-loss defects exist in 3.2.7.
- The cause of the nightly's timeout in one test shard.
- Whether the gates of B.3 fail as inferred; the test files were not opened.
- Whether a lifecycle definition can be read through the Charter service today.
- Where each side of the three crossed rebuttals now stands. Only a second round would show it.

## F.5 How to read the whole

Each role was one agent, one lens and one pass. The classifications of the 139 rows and 41 questions are one reader's. The dialectic's advocates argued briefs they were given; their agreement is stronger evidence than either position. The recorder checked at a head nine commits later than the papers'.

# Open risks

No issue was filed for any row. Issue references are those the sources name.

<div style="break-inside: avoid">

**Before and at the stop.**

| Risk | Why it matters | Issue | Owner |
|---|---|---|---|
| The freeze never begins | 73 issues opened against 42 closed in a week, and the nightly failed six runs in a row; a test-only repair is ready and unmerged | `core:` #7901, a pull request | product owner (decision 1); the operator who merges |
| A user upgrading from 3.2.7 to a stable 3.x gets a project without 28 upgrade steps | the code then refuses writes on a project it did not migrate | none filed | product owner; architect for the rule (decision 2) |
| A stable label ships two defects that can lose or rewrite recorded work | a user of 3.2.7 gains the landing command and these defects with it | `core:` #7300, #7887, both P1 | product owner (decision 2) |
| A stop tag of the form `v*.*.*` starts publication | the release workflow runs on any such tag | none filed | product owner (decision 1) |
| A research or documentation Mission cannot be finished | two of the built-in kinds of work ship broken at the stop | `core:` #4221, #4034, #4906 | product owner (decision 3) |
| A consumer's Mission cannot land | a work package canceled with no work loses its branch at acceptance | `core:` #7881, ruled a must-fix | product owner (decision 3) |

</div>

<div style="break-inside: avoid">

**After the stop.**

| Risk | Why it matters | Issue | Owner |
|---|---|---|---|
| Users of a release candidate, six ecosystem repositories among them, stay on the eighth candidate | no 3.x can serve them; their next release is the pre-release | none filed | product owner (decision 10) |
| A removed set of tests takes an unnamed guarantee with it | two were found hidden in a sample of 30; tests parked in the nightly have no working detector while it is red | none filed | architect (decision 5) |
| The integration cannot start, or the pre-release ships the service installed and unused | two Charter holds are unlifted; a Charter record requires 1.0.0 before the first switched read | `CH:` #128, #549 | Charter repository; product owner (decision 7) |
| Governance in force changes at upgrade without the user being told | an absent key changes meaning from "all" to "none" | none filed | product owner, before the pre-release |
| Agents keep planning from superseded texts | core's charter and agent guide still carry them, and agents read them first | `core:` #6519, relayed | product owner (decision 8) |
| Wayfinder goes stale as the earlier architecture site did | that site has not changed since 2026-09-27; nothing fails a stale page | none filed | product owner (decisions 8 and 9) |

</div>

# Appendix: method, sources and caveats

## Method

This is the third report of a read-only engagement commissioned by the product owner and architect on 2026-11-28. It covers 2026-11-29: the architectural direction, its reconciliation, the steer, the planning response, the product owner's response, and the dialectical squads on that response. It adds no finding and no judgement. Where it had to choose, in the order and joining of the ten decisions, Part D says so.

Scope and as-of: the Spec Kitty ecosystem as described in the assessment folder on 2026-11-29. Code references in the sources are to core at the head the recorder used, `5b1c26de4e`, unless another repository is named.

Three departures from the debrief procedure, with the product owner's authority, as in the two earlier reports:

1. **Source of facts.** The collector was not run. Every number and statement traces to a file in the assessment folder. Issue and pull-request references appear only where a source file names them, and each was checked against those files before rendering.
2. **Vehicle.** The work ran as profile-loaded subagents, each on a written brief kept under `dispatch/` and `direction/briefs/`, not as a single dispatch Op.
3. **Placement.** The Markdown source is stored in the assessment folder's `report/`. The PDF is written outside the repository and handed over.

The PDF was rendered with the branded generator and each page was inspected. A designer review pass was not run.

## Where each source lives

All paths are under `docs/reports/architecture-recovery-assessment/2026-11-28/` in core.

| Source | File | Kind |
|---|---|---|
| The direction, the steer and the response, verbatim | `direction/direction-2026-11-29.md`; `direction/steer-2026-11-29.md`; `direction/steer-2026-11-29b.md` | decided |
| The reconciliation | `17-direction-reconciliation.md`; `17-plan-against-direction.csv`; `17-questions.csv` | found, proposed |
| The planning response | `18-planning-reset.md`; `18-questions-triage.csv`; `18-plan-rows-triage.csv`; `18-authority-conflicts.csv` | found, proposed |
| The input papers of both | `direction/work/`; `direction/reset/` | found |
| The dialectic record and its twelve papers | `19-dialectic-record.md`; `19-disagreements.csv`; `dialectic/` | disagreed, found |
| The mandate and rulings R1 to R30 | `00-mandate-and-rulings.md` | method |
| The first reconnaissance, background | `01` to `16`; `report/` | found |

## The 22 disagreements

| Id | Question | Status | Decides |
|---|---|---|---|
| D1-1 | What "the latest 3.X release" names | open | product owner |
| D1-2 | The upgrade-rule change under the freeze | narrowed | product owner; architect |
| D1-3 | The bar for a stable label | narrowed | product owner |
| D1-4 | Whom a stable 3.x serves | open | product owner |
| D1-5 | The name of an unpublished stop tag | open | product owner |
| D1-6 | A stable 4.0.0 with a 5.x cycle | conceded by the second advocate | settled |
| D1-7 | The pins as a cost of a 3.x cut | conceded by the second advocate | settled |
| D1-8 | The count of upgrade steps out of scope | conceded by the first advocate | settled: 28 |
| D2-1 | May a set leave the per-change check while its mechanism stays | narrowed | architect; product owner |
| D2-2 | The stopping condition of the rebuild | narrowed | product owner |
| D2-3 | Test work before, or inside, the Charter leg | narrowed | product owner; Charter repository |
| D2-4 | The form of the freeze exception | open | product owner |
| D2-5 | "First" because every later step pays | conceded by the first advocate | settled in part |
| D2-6 | "Rebuild" becomes the next programme | conceded by the second advocate | settled in part |
| D3-1 | The guarantee catalogue in Wayfinder | conceded by the first advocate | classify the 41 first |
| D3-2 | Founding records as `active` or `durable` | open | product owner |
| D3-3 | Who ratifies; one identifier scheme or two | open | product owner |
| D3-4 | The planned design, required or optional | open | product owner |
| D3-5 | The authority index, generated or hand-written | open | architect |
| D3-6 | Which report files move | open | product owner |
| D3-7 | Unratified guarantees under `architecture/` or `plans/` | open | architect |
| D3-8 | Wayfinder as a seventh place for decisions | conceded by the second advocate | product owner marks the older site historical |

## Earlier statements to disregard

From `18` section L, with the three the dialectic adds. The corrected reading prevails over the earlier plan's amendment and over the reconciliation.

| Earlier statement | Corrected reading |
|---|---|
| A Charter record puts core's client and proxy after general availability | the record sets an order and does not mention it |
| A Charter release hold by rulings of 2026-11-22 and 2026-11-25 is unmet | its condition closed that day; the hold is unlifted, not unmet |
| `core:` #6117 ratifies that the Events write service owns acceptance and landing | a triage split of a proposal whose scope stayed open |
| No user-facing surface may call the Events readout | the ruling restricts what core launches and says "for now" |
| Conformance is a gate for general availability, `EV:` #121 | the ruling is about the scenario suite |
| `CH:` #338 was parked by operator decision | the decision is on `CH:` #361 |
| The write contract's pre-final line "holds by ruling" | a numbering rule; it does not say when 1.0.0 is cut |
| "Consolidate is a must" shows the mechanism must stay | a hotfix permission for blocked Missions |
| A ruling of 2026-11-04 paused the Charter cutover | neither the ruling nor its record was found |
| The stop is tagged `v4.0.0rc9` | replaced by the response; the name is open |
| All 41 guarantees at the boundary is the end of the test work | withdrawn by its proposer |
| The guarantee catalogue is Wayfinder content | withdrawn by its proposer |

## Definitions

| Term | Meaning here |
|---|---|
| Stop, stop commit, stop tag | the commit on `main` where the current cycle ends, and the tag placed on it |
| Freeze | from the stop on, core takes no general remediation |
| Leg | one stage of the decided sequence |
| Pre-release | a release an installer offers only on request; here, the first one with the Charter service integrated |
| Stable release | a release without a candidate suffix, offered to every user |
| Upgrade step | a migration: a change the upgrade command applies once to a project |
| Reference configuration | the nine-state software lifecycle on git, as one configuration among possible ones |
| Guarantee | a behaviour a user can rely on, stated apart from its implementation |
| Boundary test | a test that enters through a user's command and checks what a user could observe |
| Switched read | a question about governance that the Charter service answers in place of core's Python code |
| Home record | the one record that decides a subject; other repositories hold a pointer to it |
| Advocate | an agent briefed to argue one side of a decision |
| Crossed rebuttals | each side moved to the other's first position without seeing the other move |

## Traceability

The full table is `report/traceability-final.csv`: one row per statement, with its kind and source files. The figures of the executive summary were re-checked against their sources after rendering.

| Statements | Kind | Source |
|---|---|---|
| The sequence, authority, guarantees, lifecycle, Human in Charge | decided | `direction/direction-2026-11-29.md`; `direction/steer-2026-11-29.md` |
| The 3.x cut, tests first, Wayfinder | decided, proposed by the product owner | `direction/steer-2026-11-29b.md` |
| What exists, what obstructs, the 139 rows and 41 questions | found | `17` and its two tables |
| The stop, the freeze, the Charter leg, the criteria, the safeguards | proposed | `18` and its three tables |
| Conflicting rulings; statements to disregard | found | `18` sections F and L; `18-authority-conflicts.csv` |
| Agreements, disagreements, facts, amendments, the ten decisions | disagreed, found | `19`; `19-disagreements.csv`; `dialectic/` |
| Limits and corrections | method | `17` section 9; `18` section M; `19` section 9 |

## Caveats

- This report read the assessment folder only. A fact marked "checked" was checked by the recorder, not by this report.
- The product owner's agreement with the plan is general. No row of Part B is individually ruled.
- Quotations of the product owner keep the original wording and punctuation.
- Counts from different papers differ by a few units where `main` moved or the search differed. This report gives the recorder's figure and names the other in F.3.
- The split "22 of 41 at a boundary" is an inference of its source and was not re-derived.
- The status column of B.1 is as read by the planning response or the recorder on 2026-11-29. It can have changed since.
- The order of the ten decisions follows the dialectic record. The placing of rows 3 and 7 is this report's.
- Step labels, question numbers and decision numbers of earlier papers are avoided in the body. Decision numbers here are Part D's own.
