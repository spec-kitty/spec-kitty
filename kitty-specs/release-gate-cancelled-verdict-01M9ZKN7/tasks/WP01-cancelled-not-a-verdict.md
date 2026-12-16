---
work_package_id: WP01
title: Cancelled nightly is not a verdict; never fall back over the awaited run
dependencies: []
requirement_refs:
- FR-001
- FR-002
- FR-003
- FR-004
- FR-005
- FR-006
- FR-007
- FR-008
- NFR-001
- NFR-002
- NFR-003
- C-001
- C-002
- C-003
- C-004
- SC-001
- SC-002
- SC-003
planning_base_branch: issue-8301-release-gate-cancelled-verdict
merge_target_branch: issue-8301-release-gate-cancelled-verdict
branch_strategy: Planning artifacts for this mission were generated on issue-8301-release-gate-cancelled-verdict. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8301-release-gate-cancelled-verdict unless the human explicitly redirects the landing branch.
subtasks:
- T001
- T002
- T003
- T004
- T005
phase: Phase 1 - Bug fix
history:
- at: '2026-12-16T15:00:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: implementer-ivan
authoritative_surface: scripts/ci/
create_intent:
- docs/changelog/unreleased/8301.fixed.md
execution_mode: code_change
model: ''
owned_files:
- scripts/ci/release_nightly_gate.py
- tests/ci/test_release_nightly_gate.py
- .github/workflows/release.yml
- docs/adr/3.x/2026-07-17-1-red-main-is-honest-ci-is-release-authority.md
- docs/changelog/unreleased/8301.fixed.md
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP01 – Cancelled nightly is not a verdict; never fall back over the awaited run

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `implementer-ivan`
- **Role**: `implementer`
- **Agent/tool**: `claude`

## Objective

Fix both defects of #8301 in `scripts/ci/release_nightly_gate.py`, per `spec.md` and `research/code-grounding.md` §7.

## Subtasks

- **T001** Red tests through `run_release_gate` / `find_performance_verdict` on the pre-fix sources: cancelled newest verdict with an older green (FR-001); cancelled re-run hiding an attempt-1 red (FR-002, must stay red-blocking); cancelled awaited same-SHA run with `--dispatch` (FR-004); dispatched run completed on the per-SHA listing but missing from the completed listing (FR-005, the incident); deadline with the dispatched run in flight names it and the re-run remedy (FR-006); default wait 7200 s (FR-007); remedy text per refusal path (FR-008). Commit before the fix.
- **T002** Cancelled is no verdict, per attempt: `_performance_job_conclusion` groups jobs by `run_attempt`, newest executed attempt decides, `cancelled` and `skipped` are not executed; `list_run_jobs` reads `filter=all`. Awaited cancelled run: not a red; dispatch or named refusal.
- **T003** Feed the awaited runs' own records to the verdict search; named deadline refusal; `_DEFAULT_TIMEOUT_SECONDS = 7200`.
- **T004** Re-pin the two tests that pinned "cancelled counts as executed red" (stale by this ruling); ADR `2026-07-17-1` amendment; `release.yml` comment; changelog fragment.
- **T005** Validation: `tests/ci/`, `make test-fast`, the S6 global-state gate file, ruff check/format, mypy.

## Validation (targeted surface)

`uv run --frozen pytest tests/ci/ -q`; `make test-fast`; `uv run --frozen pytest tests/architectural/test_global_state_allowlist*.py -q` (whichever file reads `global_state_allowlist/S6.yaml`); `ruff check` and `ruff format --check --force-exclude` on changed files; `mypy scripts/ci/release_nightly_gate.py`.

## Non-goals

No publishing / PyPI / GitHub Release change; no new ratchet gates; no loosening of newest-verdict beyond `cancelled` with no executed attempt.
