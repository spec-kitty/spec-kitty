---
doc_status: draft
updated: '2026-11-29'
---

# Part 3. The two tracks and the open decisions

This part consolidates the record and adds nothing to it. Paths are relative to the assessment folder; `W/` is `docs/reports/wayfinder-reconnaissance/2026-11-28/`. "§" is a section of the final steer (`direction/steer-2026-11-29d.md`) unless a file is named. `core:` is `spec-kitty/spec-kitty`.

Statements are marked **decided** (product owner), **recorded** (a repository record, as the source cites it), **found** (by the investigation) or **open**. Grades are the source's: *checked* (re-read or re-run read-only by the recorder of `19`), *read* (at the source), *relayed* (stated by a paper, not re-checked). Neither service was built or run; no release, upgrade or defect reproduction was run (`19` §9).

## (a) The legacy release track

### Decided

| Point | Decision | Source |
|---|---|---|
| Objective | A stable, independently versioned development instrument for work on 4.x; consumers also get an update. The successor is not required to build itself. The instrument and the successor's source baseline are distinct concerns. | §1 |
| Number | Secondary. The least disruptive viable numbering; no substantial remediation to fit a number. | §1 |
| Path | Conclude pending work; a tagged release candidate; qualification; a non-candidate release from the qualified baseline through "the existing manual branch-selection mechanism", if stable enough; publication on GitHub and PyPI; the development environment pinned to it. Provisional. | §1, §6 |
| Compatible configuration | Open-packs stays pinned before the Charter contract alignment. The new pack and event contracts are not activated. No Charter service and no Events service integration. The existing Events package dependency is not service integration. Core's incompatibility with the new contracts does not oblige integration before release. | §2 |
| Pending work | The existing lander stays responsible for pending pull requests. | §2 |
| Qualification | Separate product defects from failures caused by premature integration, incompatible configurations and experimental control surfaces. Weigh known data-loss defects and unfinishable supported workflows. A green nightly alone does not show fitness. | §2 |

### Facts that bear on it

| Fact | Kind, grade | Source |
|---|---|---|
| `main` carries version `4.0.0rc9`; 1,391 commits since `v4.0.0rc8`. | found, checked | `20-closure.md` R1; `19` header |
| Published: candidates rc1 to rc8, none yanked. Latest stable: 3.2.7 (2026-09-09); core's charter records 3.x as closed. `4.1.5` and `4.2.0a1` were published and yanked in April 2026. | found, checked | `19` §1.5 |
| The release workflow starts on any pushed tag shaped `v*.*.*`; its check refuses a version not above the latest tag. | found, checked | `19` §1.4, §1.5 |
| It enforces a green nightly unless the operator records a waiver. | found, relayed | `18` A.3; `20-closure.md` R4 |
| Upgrade selection keeps a step only when its target is at or below the run's target; 28 steps declare a `4.0.0rcN` target; an upgrade refuses a target below the project's stamp; six ecosystem repositories are stamped rc8 or rc9. | found, checked | `19` §1.5 |
| The two pack pins require core `>=4.0.0rc7,<5` and `>=4.0.0rc8,<5`. | found, checked | `19` §1.5 |
| Core's pack pins are frozen until the Charter service is integrated (operator rulings, `core:` #7610, #6987); core 4.0.0rc9 cannot load the newer pack descriptor. | recorded, read | `16-tracker-triage.md` §3.1 |
| Core has an optional `spec-kitty-services` extra and a read-service pin on `main`, for CI. | found, read | `20-closure.md` §2 |
| The nightly on `main` failed six runs in a row (111 to 116); one shard times out, cause not established. | found, checked; timeout relayed | `19` §1.5; `18` A.1 |

Not traced: the record does not describe the manual branch-selection mechanism.

### The four open release decisions

**Recorded** in `20-closure.md` §2, as the product owner's; the closure states that none needs further investigation.

**R1. The number.** The steer delegates the least disruptive viable numbering. The closure returns it because it differs from the earlier "3.x" wording.

| Option | What it takes | Consequence |
|---|---|---|
| Candidate `4.0.0rc9`, release `4.0.0` (the closure's recommendation as least disruptive) | No code change. `main` already carries `4.0.0rc9`; upgrade steps, the release check and both pack pins assume the 4.0.0 line [`19` §1.5, checked]. | The name 4.0.0 goes to the legacy implementation. The successor's pre-releases take a later 4.x number; `4.1.5` was published and yanked, so those numbers start above it or are chosen with it in mind [`19` §7, relayed]. Users of the eight candidates upgrade normally. |
| Candidate and release under 3.x (for example `3.3.0`) | Two code changes, in the upgrade engine and the release check; 28 upgrade steps carry a 4.0.0 target and would otherwise not run [`19` §1.2, §1.5, checked]. | Keeps 4.0.0 for the successor. Projects already upgraded by a 4.0.0 candidate refuse the lower version and stay on the eighth candidate. The closure calls this the "remediation to fit a number" the steer advises against. |

**R2. Two known data-loss defects.** `core:` #7300: a commit on the coordination branch during a first `consolidate` can be deleted while the command reports success. `core:` #7887: a squash landing rewrites `status.json` of other landed Missions [`18` A.2, relayed]. Options: fix before the non-candidate release, or release with both stated as known limitations. Whether either occurs in 3.2.7 was not established; if it does, the release is no worse than what consumers have.

**R3. Two supported workflows that cannot finish.** A research Mission cannot pass `gathering`; a documentation Mission cannot pass `generate`; neither can be accepted (`core:` #4221, #4034, #4906) [`18` A.2, relayed]. Options: fix during the candidate period, or release with two of the four built-in Mission types stated as not completable.

**R4. `core:` #7881 and the red nightly.** #7881 (`accept` deletes the lane branch of a work package cancelled with no work; `consolidate` then fails) carries the ruling "consolidate is a must; if core needs a hotfix, it is to be done" and has no owner [`18` A.1]. Options: fix it, or withdraw the ruling on the issue. Separately, the nightly (facts above): repair, or waive for the candidate.

### The two checks

**Recorded** in `20-closure.md` §2 for whoever qualifies the release; not decisions.

1. The candidate's failures are sorted into product defects and effects of premature integration (§2).
2. The optional `spec-kitty-services` extra and the read-service pin ship nothing that amounts to service integration (§2) [`pyproject.toml`, `pins/`, read].

## (b) The 4.x track

**Decided, provisional sequence** (§6, "not an immutable implementation schedule"): establish Wayfinder; define architectural invariants and acceptance criteria; revise the assurance doctrine and reconstruct test surfaces as appropriate; remediate the friction-inducing core and CLI implementation; finalise and integrate the Charter service; deliver a 4.x pre-release; integrate the Events service; reassess the remaining core implementation against the intended architecture.

**Decided, assurance position** (§3):

- The objective is architectural freedom with appropriate assurance of the guarantees the system must provide; neither test deletion nor the preservation of every test. First: what must be guaranteed. Second: how confidence is established.
- Seven kinds are kept apart: Product Promises; architectural invariants; component contracts; valuable implementation-level properties; replaceable implementation mechanisms; historical workarounds; redundant or obsolete assertions.
- Existing tests are evidence of historical intent and behaviour, not authoritative requirements on the successor. A test may be removed, rewritten, consolidated, relocated or replaced while its implementation exists, once its necessity and the effect on assurance have been considered.
- The agents' testing doctrine is revised early. Higher-level invariants and acceptance criteria are established through Wayfinder before substantial reconstruction of assurance.
- The work belongs to 4.x, may run beside the legacy qualification, and need not merge into the legacy line.

**Decided, expressly not required:** that the successor builds itself (§1); integration with the new contracts before the legacy release (§2); retiring tests and their mechanisms together (§3); assembling the intended architecture from historical objections, implementation constraints, existing decision records and tracker issues (§4); proxy metrics in place of the unavailable usage figures (§5); a further comprehensive report, dialectical cycle, remediation framework or speculative implementation plan (§7). Standing from the morning steer (`direction/steer-2026-11-29.md` §11): no decision to rewrite core, and no commitment to indefinite incremental remediation.

## (c) What the final steer superseded

**Recorded** in `20-closure.md` §1. The last column is this writer's check against the cited file, 2026-11-29.

| Earlier statement | Now | Check |
|---|---|---|
| "Freeze general remediation of core, then Charter integration" as one line of work (`18` §0, A.4) | Two tracks. The freeze describes the legacy line; remediation of core and the CLI is 4.x work. | Present. |
| "Test restructuring" among what may not merge after the stop (`18` A.4) | Legacy line only; expected work on 4.x. | Present. |
| Tests retire together with their mechanism, as the order both advocates agreed (`19` §2.2) | Not a requirement. The agreed first acts stand: doctrine first, guarantees before reconstruction. | `19` §2.2 records it for Charter tests; the general rule is the default of `19` §8 row 6, with D2-1 left "narrowed". |
| The stop tag is `v4.0.0rc9` (`18` A.3), then "the latest 3.x release" in two readings (`19` topic 1) | The number is secondary; see R1. | Present. |
| Wayfinder founded from the investigation's catalogue and constraints (`dialectic/3A-position.md`) | The baseline is the architect's system description; the investigation is evidence. | Present; 3A withdrew the catalogue in rebuttal (`19` D3-1). |
| Usage by version as what would settle whom a stable release serves (`19` D1) | Withdrawn as a question. | Present as D1-4. |
| `18` decisions 3 to 6 (Charter holds, a switch on a contract below 1.0.0, lifecycle read from the pack, Events safeguards) | 4.x track; none bears on the legacy release. | Present. |

No row cites `15-revised-plan.md`. It was already superseded as a plan by `18` (`00-mandate-and-rulings.md`) and stays as reference.

## (d) What the tracker triage offers, as pointers

**Found** (`16-tracker-triage.md`). Proposals only; nothing was written to any tracker. 1,307 open issues in five repositories: 802 bodies read, 505 rows resting on title, labels and milestone. Proposed: keep 691, hold 226, link 192, edit 158, merge 32, split 7, close when a step lands 1, close now 0; 42 additions.

The triage was made against the plan of `15`, before the two tracks existed; its track letters are that plan's. The record holds no mapping of its rows onto the two tracks.

| For | Where |
|---|---|
| Legacy: defects that hurt a user today, including the issues of R2 to R4; pull requests in flight | `16` §6, §5 (end); `18` A.1, A.2 |
| 4.x: service gate items against tickets (nine with none); holds, edits, additions, epics | `16` §4, §5, §7 to §9; `16-proposed-additions.csv` |
| 4.x: operator rulings found in the tracker | `16` §3; corrected readings in `18` §L |
| Every issue, one row each | `16-tracker-triage.csv`; `tracker/` |
| The 139 plan rows and 41 questions, regrouped by `18` before the final steer | `18-plan-rows-triage.csv`, `18-questions-triage.csv` |

Limit (`16` §11): nobody tested whether a defect still reproduces.

## (e) Process record

| Stage | Produced | Where |
|---|---|---|
| First reconnaissance (2026-11-28) | 414 finding records, synthesis, review, evaluation, dialectic, report | `W/` |
| Recovery assessment and its extension | Deliverables 01 to 14; two report editions | `01` to `14`; `report/` |
| Review squad, revised plan, tracker triage | `15` with Amendment 1; `16` | `squad/`; `15-*`; `16-*`; `tracker/` |
| Direction, steer, planning reset (2026-11-29) | `17`, `18` | `direction/`; `17-*`; `18-*` |
| Response, dialectic, final report | `19`, twelve papers, the report | `19-*`; `dialectic/`; `report/` |
| Answers, final steer, closure | `20` | `direction/`; `20-closure.md` |

Briefs: `dispatch/`, `direction/briefs/`, `W/dispatch/`.

Lapses and corrections the record itself states:

- The outside observer's prediction control was abandoned after disclosure (`W/05-status.md`).
- Twenty process deviations, most undeclared by the coordinator, among them steering in briefs and blind arms that were not blind; none found to invalidate a result (`W/evaluation/process-evaluation.md`).
- The review overturned two hypothesis verdicts, H05 and H08 (`W/evaluation/validity-evaluation.md`).
- Evidence files were altered after the review to pass repository gates, and their recorded hashes replaced (`W/05-status.md`).
- Three first-edition decisions were withdrawn as already ruled; two positions fell (`14-revisions.md` §1).
- The tracker held operator rulings the plan lacked; seventeen items of `15` were amended (`15-revised-plan.md`, Amendment 1).
- Nine earlier statements about Charter, Events and core records are corrected (`18` §L).
- Papers understated the nightly failures (six, not three or four) and a migration count (28, not nineteen); three pairs of rebuttals crossed (`19` §1.3, §1.5, §9).
