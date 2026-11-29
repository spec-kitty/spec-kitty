---
doc_status: draft
updated: '2026-11-29'
---

# Closure: final decisions, open release decisions, and where the record is

The investigation is closed by the product owner's final steer of 2026-11-29 (`direction/steer-2026-11-29d.md`, verbatim). This page is the reconciled planning summary. Where it differs from `15`, `18`, `19` or the reports, this page and the steer prevail. Nothing here authorises implementation by this engagement, and nothing was tagged, released or created by it.

## 1. Final decision summary

Decided by the product owner and architect. The section of the final steer is given for each.

| # | Decision | Steer |
|---|---|---|
| 1 | The legacy release exists to give a stable, independently versioned development instrument for work on 4.x, and to give consumers an update. The successor is not required to build itself. | 1 |
| 2 | The version number is secondary. The least disruptive viable numbering is chosen; no substantial remediation is done to fit a number. | 1 |
| 3 | Path: a tagged release candidate; qualification; a non-candidate release from the qualified baseline through the existing manual branch-selection mechanism, if stable enough; publication on GitHub and PyPI; the development environment pinned to it. | 1 |
| 4 | The development instrument and the source baseline of the successor are separate concerns. | 1 |
| 5 | The legacy release keeps the compatible configuration: open-packs pinned before the Charter contract alignment; the new pack and event contracts not activated; no Charter service and no Events service integration. The existing Events package dependency is not service integration. | 2 |
| 6 | Incompatibility of the present core with the new contracts is no obligation to integrate before releasing. | 2 |
| 7 | The lander stays responsible for pending pull requests. | 2 |
| 8 | Qualification separates product defects from failures caused by premature integration, incompatible configuration and experimental control surfaces. Known data-loss defects and supported workflows that cannot finish are weighed explicitly. A green nightly alone does not show fitness. | 2 |
| 9 | Assurance: first what must be guaranteed, then how confidence is established. Tests are evidence of past intent and behaviour, not requirements on the successor. A test may be removed, rewritten, consolidated, moved or replaced while its implementation exists, once its necessity and the effect on assurance have been considered. Tests and mechanisms need not retire together. | 3 |
| 10 | The agents' testing doctrine is revised early. Higher-level invariants and acceptance criteria are set through Wayfinder before substantial reconstruction of assurance. This is 4.x work, may run beside the legacy qualification, and need not merge into the legacy line. | 3 |
| 11 | `spec-kitty/wayfinder` is established as the authoritative ecosystem-level architectural knowledge repository, on the Doc Kitty conventions. Its design baseline is the system description from the architect's discussions with Kira. This investigation is reference evidence, not the baseline. The intended architecture is not assembled from historical objections, constraints, existing decision records and tracker issues. | 4 |
| 12 | Wayfinder describes: the vision; system boundaries and responsibilities; the approved current architecture; the intended architecture and its evolution; quality attributes; higher-level invariants and acceptance criteria; the allocation of expectations to bounded contexts. Component contracts and internal designs stay authoritative in their own repositories. | 4 |
| 13 | Wayfinder is a design-time coordination service, not a runtime or code-level dependency. Expectations may be translated and distributed with source and revision provenance; components stay independently buildable and operable. Explicit architectural approval gives authority; distribution does not. The approval and knowledge lifecycle is set at Wayfinder's inception; the human in charge keeps decision authority. | 4 |
| 14 | No usage figures exist. Decisions rest on qualitative evidence, known usage scenarios, product knowledge and the architect's judgement. No proxy metrics. | 5 |
| 15 | Two tracks proceed. Legacy: conclude pending work; establish the compatible candidate; qualify and publish if stable; keep it as the pinned instrument. 4.x: establish Wayfinder; define invariants and acceptance criteria; revise the assurance doctrine and rebuild test surfaces as appropriate; remediate the friction-inducing parts of core and the CLI; finalise and integrate the Charter service; a 4.x pre-release; integrate the Events service; reassess what remains of core. Provisional, not a schedule. | 6 |
| 16 | The investigation is closed. Its artefacts are kept as reference. No further report, dialectic, remediation framework or speculative plan. Branch and lander arrangements are unchanged. | 7 |

Earlier decisions that stand (the steer of the morning, `direction/steer-2026-11-29.md`): the Charter and Events repositories are the primary authorities for their concerns and core is a consumer; capabilities and guarantees are preserved, implementations are not; the nine-state work-package lifecycle is a reference configuration; Human in Charge is authority, not a mandatory approval step; contracts that would foreclose the direction are not finalised.

### What this supersedes in the planning documents

| Earlier statement | Now |
|---|---|
| "Freeze general remediation of core, then Charter integration" as one line of work (`18` sections 0 and A.4) | Two tracks. The freeze describes the legacy line. Remediation of core and the CLI is 4.x work. |
| "Test restructuring" among what may not merge after the stop (`18` A.4) | Applies to the legacy line only. On 4.x it is expected work (decisions 9 and 10). |
| Tests retire together with their mechanism (`19` section 2.2 for the Charter tests; section 8 as the general default) | Not a requirement (decision 9). The agreed first acts stand: doctrine first, guarantees before reconstruction. |
| The stop tag is `v4.0.0rc9` (`18` A.3), then "the latest 3.x release" in two readings (`19` topic 1) | The number is secondary; least disruptive viable (decision 2). See open decision R1. |
| Wayfinder founded from the investigation's catalogue and constraints (`dialectic/3A-position.md`) | The baseline is the architect's system description; the investigation is evidence (decision 11). |
| Usage by version as what would settle whom a stable release serves (`19` D1) | Withdrawn as a question (decision 14). |
| Reading lifecycle definitions from the pack, the Charter holds, the switch on a contract below 1.0.0, the Events safeguards (`18` decisions 3 to 6) | 4.x track; none bears on the legacy release. |

## 2. Outstanding decisions that prevent release qualification

> **Decided on 2026-11-29, after this page was written.** All four are ruled, with a fifth on the successor's number: R1 `4.0.0rc9` then `4.0.0`; R2 fix both defects before the stable release; R3 label the two Mission types experimental; R4 fix #7881 and repair the nightly, no waiver; R5 the successor is 5.0, so "4.x" for the successor in this record reads 5.x. The record of the interview is [direction/rulings-2026-11-29e.md](direction/rulings-2026-11-29e.md). The text below is kept as it was put to the product owner.

Four. Each is the product owner's. None needs further investigation.

**R1. The number.** The steer delegates the choice of the least disruptive viable numbering; it is returned here because it differs from the earlier "3.x" wording.

| Option | What it takes | Consequence |
|---|---|---|
| **Candidate `4.0.0rc9`, release `4.0.0`** (recommended as least disruptive) | No code change. `main` already carries `4.0.0rc9`; upgrade steps, the release check and both pack pins already assume the 4.0.0 line [`19` section 1.5, checked]. | The name 4.0.0 goes to the legacy implementation. The successor's pre-releases take a later 4.x number. A `4.1.5` was once published and yanked, so the successor's numbers should start above it or be chosen with it in mind [`19` section 1.5, checked]. Users of the eight candidates upgrade normally. |
| Candidate and release under 3.x (for example `3.3.0`) | Two code changes in the upgrade engine and the release check; 28 upgrade steps carry a 4.0.0 target and would otherwise not run [`19` section 1.2 and 1.5, checked]. | Keeps 4.0.0 for the successor. Projects already upgraded by a 4.0.0 candidate refuse the lower version; those users stay on the eighth candidate. This is the "remediation to fit a number" the steer advises against. |

**R2. Two known data-loss defects.** `core:` #7300 (a commit on the coordination branch during a first `consolidate` can be deleted while the command reports success) and `core:` #7887 (a squash landing rewrites `status.json` of other landed Missions) [`18` A.2, relayed]. Fix before the non-candidate release, or release with both stated as known limitations. Whether either also occurs in 3.2.7 was not established; if it does, the release is no worse than what consumers have.

**R3. Two supported workflows that cannot finish.** A research Mission cannot pass `gathering` and a documentation Mission cannot pass `generate`; neither can be accepted (`core:` #4221, #4034, #4906) [`18` A.2, relayed]. Fix during the candidate period, or release with two of the four built-in Mission types stated as not completable.

**R4. `core:` #7881 and the red nightly.** #7881 (`accept` deletes the lane branch of a work package cancelled with no work; `consolidate` then fails) carries the ruling "consolidate is a must; if core needs a hotfix, it is to be done" and has no owner [`18` A.1]. Fix it, or withdraw the ruling on the issue. Separately, the nightly failed six runs in a row and one test shard times out for a cause nobody established [six runs: `19` section 1.5, checked; shard timeout: `18` A.1 and A.3, relayed]; the release workflow enforces a green nightly unless the operator records a waiver. Decide: repair, or waive for the candidate.

Not decisions, but checks for whoever qualifies the release: that the candidate's failures are sorted into product defects and effects of premature integration (decision 8); and that core's optional `spec-kitty-services` extra and its read-service pin, which exist on `main` today for CI, ship nothing that amounts to service integration (decision 5) [`pyproject.toml`, `pins/`, read].

## 3. Durable investigation artefacts

All on branch `claude/spec-kitty-arch-reconnaissance-fdeicj` of `spec-kitty/spec-kitty` (pull request #7906, with the lander). Paths are under `docs/reports/`. They are reference evidence, not a design baseline (decision 11).

| What | Where |
|---|---|
| Release rulings R1 to R5 | `architecture-recovery-assessment/2026-11-28/direction/rulings-2026-11-29e.md` |
| The four governing documents, verbatim | `architecture-recovery-assessment/2026-11-28/direction/direction-2026-11-29.md`, `steer-2026-11-29.md`, `steer-2026-11-29b.md`, `steer-2026-11-29c.md`, `steer-2026-11-29d.md` |
| This closure | `architecture-recovery-assessment/2026-11-28/20-closure.md` |
| Consolidated writeup and closing debrief (Markdown; the PDF was handed over and is not committed) | `.../21-consolidated-writeup.md` with its three parts under `.../writeup/`; `.../report/wtf-did-we-learn-about-spec-kitty.md`, `traceability-closing.csv` |
| Final report (Markdown source; the PDF was handed over and is not committed) | `.../report/wtf-now-for-spec-kitty.md`, `traceability-final.csv` |
| Dialectic on the three additions | `.../19-dialectic-record.md`, `19-disagreements.csv`, twelve papers under `.../dialectic/` |
| Planning response and its triage | `.../18-planning-reset.md`, `18-questions-triage.csv`, `18-plan-rows-triage.csv`, `18-authority-conflicts.csv` |
| Reconciliation of the direction | `.../17-direction-reconciliation.md`, `17-questions.csv`, `17-plan-against-direction.csv`; working papers under `.../direction/work/` and `.../direction/reset/` |
| Tracker triage (1,307 issues; proposals only) | `.../16-tracker-triage.md`, `16-tracker-triage.csv`, `16-proposed-additions.csv`, slices and per-slice papers under `.../tracker/` |
| Earlier plan and review squad (superseded as a plan) | `.../15-revised-plan.md`, `.../squad/` |
| Recovery assessment, deliverables 01 to 14 | `.../01-…` to `.../14-revisions.md`; working material under `needs/`, `mechanisms/`, `duplication/`, `candidates/`, `challenge/`, `tests/`, `surfaces/`, `state/` |
| Test suite: obstruction map, guarantee catalogue (41 entries) | `.../10-test-suite-obstruction-map.md`, `.../11-test-suite-recovery-strategy.md` |
| Rulings R1 to R30 and the record of what governs | `.../00-mandate-and-rulings.md` |
| Every brief given to a subagent | `.../dispatch/`, `.../direction/briefs/` |
| First reconnaissance: 414 findings with raw evidence, synthesis, review, evaluation, dialectic, report | `wayfinder-reconnaissance/2026-11-28/` |

Known limits of the record, unchanged: evidence is representative; neither service was built or run; sizes of deletions are estimates; the statements to disregard are listed in `18` section L and `19` section 7.
