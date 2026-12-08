---
work_package_id: WP05
title: Governance records
dependencies:
- WP04
requirement_refs:
- FR-007
- C-004
- C-005
planning_base_branch: issue-8030-rollback-foreign-commit
merge_target_branch: issue-8030-rollback-foreign-commit
branch_strategy: Planning artifacts for this mission were generated on issue-8030-rollback-foreign-commit. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8030-rollback-foreign-commit unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1
base_commit: ab014c3b9af188f27325096192756bbcf4e4abda
created_at: '2026-12-08T14:21:04.107427+00:00'
subtasks:
- T022
- T023
- T024
phase: Phase 5 - Records
history:
- at: '2026-12-08T10:30:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: scribe-sally
authoritative_surface: docs/adr/3.x/
create_intent: []
execution_mode: code_change
model: ''
owned_files:
- docs/adr/3.x/2026-09-19-1-terminus-safety-invariant.md
- AGENTS.md
- docs/guides/how-to/recovery/troubleshoot-merge.md
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP05 – Governance records

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `scribe-sally`
- **Role**: `implementer`
- **Agent/tool**: `claude`

---

## ⚠️ IMPORTANT: Review Feedback

Check `spec-kitty agent tasks status --mission rollback-never-overwrites-foreign-commit-01M9AFY1` for a `review_ref`; address every item and record it with `spec-kitty agent tasks add-history WP05 --note "..."`.

---

## Objectives & Success Criteria

The governance records state what the code now guarantees, and nothing more. Audience: maintainers and agents (persona: software-engineer, automation-agent). Plain language (`plain-language` styleguide); docs mirror shipped behaviour.

Done when:
- ADR `docs/adr/3.x/2026-09-19-1-terminus-safety-invariant.md` has a new section `### Amendment 2026-12-08 — a rollback restores only what this run proved it wrote (#8030)` placed in date order (after Amendment 2026-11-26, before `## Alternatives Considered`), plus a References line.
- The A2/A3 "Same-phase foreign commit" residual and the Follow-up 2026-10-05 residuals it retires carry a one-line "Closed by Amendment 2026-12-08" marker (do not delete history; annotate).
- `AGENTS.md` (`CLAUDE.md` is a symlink to it) is updated.

## Context & Constraints

- Spec FR-007, C-004; research R-1..R-6 and squad dispositions S1-S13.
- Read the final code of WP03/WP04 before writing (`git log -p` of the mission branch); describe only shipped behaviour.

## Branch Strategy

- **Strategy**: Planning artifacts were generated on issue-8030-rollback-foreign-commit; completed changes must merge back into issue-8030-rollback-foreign-commit.
- **Planning base branch**: issue-8030-rollback-foreign-commit
- **Merge target branch**: issue-8030-rollback-foreign-commit
- Run `spec-kitty agent action implement WP05 --agent claude --mission rollback-never-overwrites-foreign-commit-01M9AFY1`.

## Subtasks & Detailed Guidance

### Subtask T022 – ADR amendment

Cover, in short paragraphs or bullets:
- **Decision**: the phase recorder records a moved run-movable branch only when the persisted intent chain proves the live tip from the record's expected tip at phase exit (`rollback.intent_chain_proves`), in addition to the FR-011 entry taint. One predicate serves the recorder, the kill-window adoption (`_effective_post`) and the attestation step.
- **Consequence**: every rollback door (`--abort`, gate FAIL/REFUSE, squash-projection refusal, exception/interrupt) reports an unproven move `NOT restored`, keeps the record and offers `--release-branch`; a foreign commit is never restored over.
- **In-span movers**: #5931 had already routed `safe_commit` and bake through the intent path; the Follow-up 2026-10-05 residual "In-span moves that report no intent" was stale. A gate (`tests/consolidation/test_in_span_intent_gate_8030.py`, `reference-transaction` hook) now enforces it, with floors and self-mutation cases.
- **Step windows**: the attestation step runs under a step-scoped collector; its move is this process's own only when proven. The heal is no longer folded in; a successful heal settles (keeps a foreign commit); a partial heal refuses `UNEXPLAINED_BRANCH_MOVE`. Retires the Follow-up 2026-10-05 residual "A foreign commit that lands on a step's own branch inside that step's window…".
- **Residuals (named, not closed)**: pre-fix persisted `attestation_undo` records are still trusted; the F7 same-Mission `--abort` race; a partial heal now needs an operator release; anything else WP03/WP04 recorded.
- **References**: #8030, #8028, #8029, #5931, #5686; mission `kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/`.
Run the doc gates that cover ADRs (`pytest tests/architectural/test_no_legacy_terminology.py`, and any ADR/doc freshness gate implicated — find with `grep -rl "docs/adr" tests/architectural | head`).

### Subtask T023 – AGENTS.md

In the paragraph "**Refusals and failures roll back through one authority …**": replace "records per-phase post tips (`post_mutation_refs`, the CAS expected value) only for the target/mission/coordination branches whose tip changed during that phase" with wording that adds "and whose new tip this run's advance-intent chain proves (#8030)"; delete the residual "a foreign commit landing on a run-movable branch inside the same phase after our own advance is recorded as ours"; mention the attestation step proof and the heal no longer being folded, in one sentence. Keep the rest. Run `pytest tests/architectural/test_no_legacy_terminology.py`.

### Subtask T024 – Recovery guide (C-004)

Check `git log origin/main --oneline -- docs/guides/how-to/recovery/troubleshoot-merge.md` for #8029's change. If #8029 has landed, tighten its "Undo a Run with --abort" guarantee to the stronger one (remove the in-phase limit it documents). If not, leave the file untouched and add a WP history note: "#8029 owns the wording; after #8030 lands the in-phase limit no longer applies."

## Review Guidance

- Every sentence is true of the merged code (cross-check function names).
- History is annotated, not rewritten.

## Activity Log

- 2026-12-08T10:30:00Z – system – Prompt created.
