---
doc_status: draft
updated: '2026-11-28'
---

# Mandate and rulings

A recovery-oriented architectural assessment and design exercise for the Spec Kitty ecosystem, commissioned by its human architect on 2026-11-28. It follows the Wayfinder reconnaissance (`docs/reports/wayfinder-reconnaissance/2026-11-28/`) and reuses its findings. No production implementation or remediation is authorised.

Guiding principle of the architect: tidy first, even if inconvenient; but establish what deserves to remain before investing in tidying it.

## What the architect wants to know

1. How problematic the current architecture actually is.
2. Which mechanisms introduce unnecessary complexity.
3. Which capabilities are genuinely needed.
4. What a simpler, coherent architecture could look like.
5. What prevents moving towards it.
6. How to transition incrementally while the product keeps working.

## The class of problem

Structural dependency compliance is not architectural coherence. The concerns are: duplicated domain logic, responsibilities and intent; competing mechanisms for the same problem; special cases that bypass established abstractions and extension mechanisms; accidental complexity out of proportion to the problem; mechanisms that no longer justify their existence. The architect's example: mission types are configurable through Charter packs, while mission-specific conditionals are hardcoded in the CLI.

## Rulings

R1 to R13 were given on approval of the approach; R14 to R20 with the authorisation to dispatch, the same day. Dispatch was authorised with no production implementation or remediation.

| # | Ruling |
|---|---|
| R1 | Recorded decisions, approved changes and implementation choices are evidence, not deliberate intent beyond challenge. ADRs may be challenged. |
| R2 | Who caused the present state, human or agent, and a complete causal history are out of scope. History is used only where it informs a present decision or a migration constraint. |
| R3 | Necessity before implementation quality. No capability, abstraction or mechanism is assumed to deserve to survive. Recommendations are not limited to improving what exists. |
| R4 | Mechanisms in scope: worktrees, lanes, mission-type configuration, Mission and work-package lifecycle, Charter integration, event handling, execution coordination, and (approved addition) consolidation with its approval-evidence rules, and upgrade migrations with compatibility shims. |
| R5 | Needs come from documented needs and user journeys. Usage inside Spec Kitty's own repositories is heavily skewed to the software-dev mission type and must not be over-fitted. The two leading questions are: does the code need this complexity, and is this a remnant of an older design that was not fully extracted. |
| R6 | The ability to upgrade from an older version is not a hard blocker where it actively prevents the new shape. |
| R7 | Nothing existing is a fixed constraint: not the status event log format, not the existing Missions under `kitty-specs/`, not the orchestrator API, not the list of supported agents. The event log is moving to the events system and the charter to the charter system. The target is the best possible 4.0 release; historical usage and storage do not stop it. |
| R8 | Principles to preserve: Human in Charge, responsible delegation, explicit responsibility ownership, independent evolvability, governed Mission coordination. They may be challenged where applying them introduces unjustified complexity. |
| R9 | Evidence in proportion to risk, cost and reversibility. A plausible direction with representative evidence may justify a reversible experiment. Irreversible changes, persistent-data migrations and public-contract changes need stronger assurance. Exhaustive enumeration is not required where representative evidence makes a pattern credible. |
| R10 | A credible, actionable simplification proposal with stated uncertainties is preferred to an exhaustive investigation that leaves no decision possible. Look for complexity to delete, not only to reorganise. |
| R11 | Wayfinder stays prospective. Its scope follows from the needs found here and does not constrain this work. |
| R12 | Independent architectural perspectives and challenge are kept. The experimental apparatus of the reconnaissance (pre-registration, blind replication, mutations, seeded reproduction, prediction packet) is not repeated. The reconnaissance findings are freely reusable. |
| R13 | Storage: additive only, on the research branch, in this folder. No pull request unless asked. |
| R14 | The necessity of a capability and the necessity of its present implementation are separate questions. Four leading questions: does the need require the present complexity; is the mechanism a remnant of an older design never fully extracted or retired; are several generations of solutions operating at once; could the capability be kept through a substantially simpler mechanism. |
| R15 | Low use of a mission type, topology or capability inside Spec Kitty's own repositories is not sufficient evidence that it is unnecessary. Historical usage is supplementary evidence only. Counts from the code are indicators for where to look, not evidence of unnecessary complexity. |
| R16 | Existing user data and capabilities are not disposable. For every breaking change: the consequences, viable migration strategies, affected consumers and costs, presented as a trade-off for the architect. Not every historical version needs a supported migration path; where upgrade support obstructs a coherent 4.0, name the trade-off and consider discontinuing the compatibility mechanism. |
| R17 | Four things are kept apart: the intended target architecture, the current implementation, the transitional architecture needed to move between them, and legacy arrangements that can be retired. A temporary migration mechanism does not become a permanent requirement by default; each needs a stated end. |
| R18 | Look for substantial deletion, consolidation and simplification, not a redistribution of the present implementation over cleaner boundaries. Ask whether lanes, worktrees, consolidation and topology management are independently necessary, or whether their complexity comes from interactions between abstractions that could be removed together. Replacement of a subsystem is an acceptable recommendation where repair is worse. Both the delete-first and the consolidate-in-place perspectives are approved. |
| R19 | Wayfinder's requirements derive from the problems and remediation decisions found here. Its purpose is to help preserve architectural coherence and support deliberate evolution, not to preserve the existing architecture. |
| R20 | The outside observer has received the consolidated findings of the reconnaissance and has given an assessment. The prospective prediction control of the reconnaissance is abandoned due to disclosure. No retrospective predictions are reconstructed. |

## Vehicle

One Mission of the built-in `plan` type (`kitty-specs/architecture-recovery-assessment-01M8HPDM/`), advanced with `spec-kitty next`. A probe in a disposable clone showed that this type runs specify, research, plan, review to `done` with documented commands, its guards asking only for the step artefacts. Specialist work runs as profile-loaded subagents inside the Mission's steps. The Mission's `research.md` and `plan.md` index the documents in this folder.

## Deliverables

| # | Deliverable | File |
|---|---|---|
| 1 | Current capability and responsibility map | `01-capability-and-responsibility-map.md` |
| 2 | Essential versus accidental complexity | `02-essential-vs-accidental-complexity.md` |
| 3 | Catalogue of semantic duplication and competing mechanisms | `03-duplication-and-competing-mechanisms.md` |
| 4 | Candidate simplified architecture, with alternatives | `04-candidate-architecture.md` |
| 5 | Obstruction map | `05-obstruction-map.md` |
| 6 | Capability dispositions | `06-capability-dispositions.md` |
| 7 | Incremental remediation roadmap | `07-remediation-roadmap.md` |
| 8 | Architectural constraints and acceptance scenarios | `08-constraints-and-acceptance-scenarios.md` |
| 9 | Outstanding decisions for the architect | `09-open-decisions.md` |

Working material: `needs/`, `mechanisms/`, `duplication/`, `candidates/`, `challenge/`, `dispatch/` (the briefs), and `report/`.

## Extension of 2026-11-28: rulings R21 to R27

After reading the report the architect asked for an extension of the assessment, not a new investigation. No production remediation is authorised by it.

| # | Ruling |
|---|---|
| R21 | **The test suite as an obstruction is a hypothesis to investigate, not a conclusion.** Assess whether the suite protects documented capabilities, behavioural contracts and architectural invariants, or preserves implementation detail, enforces obsolete mechanisms and transitional arrangements, couples components through fixtures, mocks, shared state and setup, duplicates verification across tiers, makes legitimate change disproportionately expensive, steers agents towards preserving existing choices, or turns historical behaviour into requirements. For a representative selection of the mechanisms proposed for removal, replacement or consolidation, establish what would happen to the suite, separating genuine behavioural regressions from failures of obsolete or implementation-coupled expectations, corroborated in disposable environments where practical. Coverage, test counts and a passing suite are not evidence of architectural correctness. Inconvenient tests are not thereby bad tests. The aim is to establish which guarantees must be preserved, not which tests must keep passing unchanged. Outcome: a test suite obstruction map and a recovery strategy, with tests or families classified: retain; simplify; consolidate; rewrite against a behavioural or contractual boundary; relocate to the owning component; replace with an architectural fitness check; remove; investigate further. |
| R22 | **The Charter and Events services are part of the intended architectural direction.** Their extraction and development are not unnecessary proliferation of control surfaces. The intended service architecture is kept apart from incomplete extraction, transitional compatibility and historical duplication. |
| R23 | **The partially overlapping and incompatible control surfaces inside the core CLI are to be consolidated against the intended responsibility boundaries.** Identify: several interfaces performing substantially the same operation; interfaces applying different validation, authorisation or integrity guarantees to the same operation; duplicated business rules and state-transition logic; legacy interfaces active beside their replacements; internal mechanisms that became public contracts; opportunities for one authoritative application-level operation with several thin interface adapters. The aim is not fewer interfaces; it is no competing implementations of one responsibility. |
| R24 | **The Mission coordination model is preserved.** The work-package lifecycle and the Mission state machine are valued concepts. Their implementation may change substantially; their conceptual purpose stays unless compelling evidence says otherwise. The target supports explicit Mission and work-package lifecycles, observable and governed transitions, mission-specific progression rules defined through configuration and extension mechanisms, a generic engine that interprets those rules without hardcoding mission-specific behaviour, and a clear distinction between Mission coordination and execution infrastructure. |
| R25 | **Preference: Mission state fully derived from the authoritative event ledger.** Markdown planning documents and other Mission artefacts remain sources of intent, requirements, planning and deliverables; they are not competing authoritative representations of operational state. Assess feasibility and consequences: what state the ledger holds today; what is held only or redundantly elsewhere (Markdown, YAML, git metadata, other stores); whether the event vocabulary suffices to reconstruct complete operational state; how the state-machine transitions relate to producing and consuming events; which status files can become disposable projections; how concurrency, interrupted operations, replay, recovery and consistency with git revisions are handled; which responsibilities belong to Events and which to the coordination layer; how the proposed Mission ref relates to the ledger. No second authoritative operational state store may be introduced by separating Mission records from working trees. Four things are kept apart: immutable event history, derived operational state, versioned planning artefacts, transient execution telemetry. |
| R26 | **Integrate.** Revisit the target architecture, the dispositions, the obstruction map and the roadmap in the light of the new findings; say whether test-suite remediation and control-surface consolidation should precede, accompany or follow the structural changes; name decisions that become unnecessary, change materially or need more validation. Reuse existing evidence; representative samples, not an audit of every test. |
| R27 | The first edition of the deliverables (01 to 09) stays as issued. The extension adds deliverables 10 to 14 and a second edition of the report. |

### Deliverables of the extension

| # | Deliverable | File |
|---|---|---|
| 10 | Test suite obstruction map | `10-test-suite-obstruction-map.md`, `.csv` |
| 11 | Test suite recovery strategy | `11-test-suite-recovery-strategy.md` |
| 12 | Control-surface consolidation | `12-control-surface-consolidation.md`, `.csv` |
| 13 | Event-sourced Mission state and the coordination model | `13-event-sourced-mission-state.md` |
| 14 | Revisions to the target, dispositions, obstruction map, roadmap and decisions | `14-revisions.md`, `.csv` |

Working material of the extension: `tests/`, `surfaces/`, `state/`, and further files under `challenge/` and `dispatch/`. Vehicle: a second Mission of the `plan` type, `kitty-specs/architecture-recovery-extension-*`.

## Review squad and revised plan: rulings R28 to R30

Given by the architect on 2026-11-28 after the second edition.

| # | Ruling |
|---|---|
| R28 | A review squad examines the findings through three lenses: architecture, planning and research. Its findings are used to revise the plan. |
| R29 | The revised plan distinguishes changes and remediations that can happen now from those that wait until the Charter and Events services are extracted and ready for use. |
| R30 | The plan is updated, committed and pushed, and a pull request is opened. After that, subagents assess the issue tracker's tickets, triage them, and propose changes, edits and additions. Proposals only: nothing is written to the tracker by the assessment. |

Deliverable 15, `15-revised-plan.md` (+ .csv), is the current plan. It supersedes the sequence of `07` and of section 5 of `14`. Working material of the squad is in `squad/`; of the tracker triage in `tracker/`.

## Direction, steer and planning reset (2026-11-29)

On 2026-11-29 the product owner and architect gave an architectural direction, then a steer that resets the planning, then a response to the planning proposal. They are kept verbatim and are now the governing documents; where they differ from rulings R1 to R30 above, they prevail.

| Document | File |
|---|---|
| Architectural direction (verbatim) | `direction/direction-2026-11-29.md` |
| Reconciliation and planning reset: steer (verbatim) | `direction/steer-2026-11-29.md` |
| Response to the planning proposal (verbatim) | `direction/steer-2026-11-29b.md` |
| Reconciliation of the direction (deliverable 17) | `17-direction-reconciliation.md`, `17-questions.csv`, `17-plan-against-direction.csv` |
| Planning response (deliverable 18) | `18-planning-reset.md`, `18-questions-triage.csv`, `18-plan-rows-triage.csv`, `18-authority-conflicts.csv` |

In short: there is no commitment to the 4.0.0 trajectory; the current remediation cycle is concluded at a deliberate stopping point and general remediation of core is frozen; the Charter service is finalised and integrated; a 4.x pre-release follows; Events integration comes after. The Charter and Events repositories are the primary authorities for their concerns; core and the CLI are consumers. The nine-state work-package lifecycle is a reference configuration (this refines R24). Preserving capabilities and guarantees is an objective; preserving their implementation is not. In the response to the planning proposal the product owner agreed with the provisional plan and corrected it: the tag before the freeze is the final 3.x release (not a release candidate, if viable and functional), after which the 4.x cycle begins by remediating the friction-inducing parts, preferably by removing and rebuilding the test surfaces first; and proposed a new repository, `spec-kitty/wayfinder`, on the doc-kitty conventions, to hold the planned design, the approved current architecture, and the high-level quality attributes and acceptance criteria to be distributed to the repositories by responsibility.

`15-revised-plan.md` is superseded as the plan by `18-planning-reset.md` as corrected by that response. Working papers are under `direction/`.

## Closure (2026-11-29)

The product owner's answers to the final report (`direction/steer-2026-11-29c.md`) and the final steer that closes the investigation (`direction/steer-2026-11-29d.md`) are kept verbatim. `20-closure.md` is the reconciled summary: the final decisions, the open release decisions and the index of the durable artefacts. Where it differs from any earlier document in this folder, it and the final steer prevail.
