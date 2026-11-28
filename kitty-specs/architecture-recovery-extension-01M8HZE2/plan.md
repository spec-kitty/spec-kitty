# Plan: Architecture recovery assessment, extension

The plan is held in `docs/reports/architecture-recovery-assessment/2026-11-28/`. This file is its index. Nothing in it is approved and no work item is created; the human architect decides.

## Summary

The extension adds a test suite obstruction map and recovery strategy, a consolidation of the core CLI's control surfaces, and an assessment and design for operational Mission state derived fully from the authoritative event ledger. It revises the first edition's target, dispositions, roadmap and open decisions.

## Deliverables

| # | Deliverable | File |
|---|---|---|
| 10 | Test suite obstruction map | `10-test-suite-obstruction-map.md`, `.csv` |
| 11 | Test suite recovery strategy | `11-test-suite-recovery-strategy.md` |
| 12 | Control-surface consolidation | `12-control-surface-consolidation.md`, `.csv` |
| 13 | Event-sourced Mission state and the coordination model | `13-event-sourced-mission-state.md` |
| 14 | Revisions to the target, dispositions, obstruction map, roadmap and decisions | `14-revisions.md`, `.csv` |

## Current plan

`15-revised-plan.md` (+ .csv) is the current plan. It was written after a review squad with architecture, planning and research lenses (`squad/`), and it supersedes the sequence in `14`. Every step is placed in a track: now; now with a transitional arrangement; waits for the Events service; waits for the Charter service; waits for a decision. It carries a readiness gate for each service.

## Decisions

`14-revisions.md` marks each first-edition decision D1 to D27 as standing, changed, unnecessary or needing validation, and adds new ones. One point of the event-sourced design is stated as open: how the ledger stays the single authority when work is merged on a forge or comes from a fork.

## Sequencing

The revised sequence, with the order of test remediation and control-surface consolidation relative to each structural step, is in `14-revisions.md`.
