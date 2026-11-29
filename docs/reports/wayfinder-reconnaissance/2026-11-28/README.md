---
doc_status: draft
updated: '2026-11-28'
---

# Wayfinder reconnaissance (2026-11-28)

A read-only investigation of the intended, observed and evolving architecture of the Spec Kitty ecosystem. Its purpose is to give the human architect the evidence needed to design Wayfinder, an architectural knowledge and assurance repository. It changes no product documentation, code, test, rule or CI configuration, and it starts no remediation.

**Status: all stages complete on 2026-11-28 ; the outside observer's prediction control was abandoned due to disclosure (see `05-status.md`). The consolidated report is `report/wtf-is-up-with-the-spec-kitty-architecture.md`. Everything here is a draft for the human architect; nothing is approved and no remediation is started.**

| File | What it holds | State |
|---|---|---|
| [00-rulings-and-deviations.md](00-rulings-and-deviations.md) | The architect's rulings, the authorised deviations from the charter, and what grounding already observed | recorded |
| [01-pre-registration.md](01-pre-registration.md) | Revision model, measures, thresholds, samples and controls, fixed before measurement | approved 2026-11-28 |
| [02-prediction-packet.md](02-prediction-packet.md) | The redacted packet for the outside observer: definitions and criteria, no outcomes | approved 2026-11-28 |
| [03-access-requirements.md](03-access-requirements.md) | Repositories and surfaces the investigation still needs, and blocked builds | granted 2026-11-28 |
| [04-approval-and-dispatch.md](04-approval-and-dispatch.md) | The approval, the stages and how workstreams were briefed | recorded |

Other content: `dispatch/` (the briefs given to each workstream), `grounding/` (notes of the grounding squad, as raw text), `operations-log.txt`, and, as the stages complete, `findings/`, `evidence/`, `workstream-reports/`, `synthesis/`, `review/`, `evaluation/`, `dialectic/` and `report/`. This folder is additive only with respect to the rest of the repository.

## Inspected revisions

| Repository | Head revision (`origin/main`, 2026-11-28) |
|---|---|
| `spec-kitty/spec-kitty` | `5c4fc5a79de1c1c299ab221ca26e5555c68ef533` |
| `spec-kitty/spec-kitty-charter` | `06cdfbe94856e8d24eca350c63d2a7b47bb9f13a` |
| `spec-kitty/spec-kitty-events` | `646e330b896b96d7a11f53b34aa3d0c0baa69a05` |
| `spec-kitty/spec-kitty-open-packs` | `f9a557510dc7ff04597a0b8aba87f736e25f785e` |
| `spec-kitty/doc-kitty` | `1acc49fbe209436d3c1666a86e8b3960ee19e5ac` |

The head revisions are not what core composes. The integration pins are in [01-pre-registration.md](01-pre-registration.md#1-revision-model).

## Authority

The human architect decides architectural intent, priorities, exceptions and any later implementation. This investigation observes, corroborates, challenges and recommends.
