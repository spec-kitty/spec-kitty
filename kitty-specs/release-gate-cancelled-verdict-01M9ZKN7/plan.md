# Implementation Plan: Release gate: cancelled nightly is not a verdict

**Branch**: `issue-8301-release-gate-cancelled-verdict` | **Date**: 2026-12-16 | **Spec**: [spec.md](spec.md)
**Input**: Mission specification from `kitty-specs/release-gate-cancelled-verdict-01M9ZKN7/spec.md`; grounding in [research/code-grounding.md](research/code-grounding.md).

Planning questions: answered by the commissioning brief and the grounding note (defect 2 decision: (b) always, plus (a) a 7200 s default wait; §7 of the note). No open clarifications.

## Summary

Two defects in `scripts/ci/release_nightly_gate.py` (#8301). (1) A cancelled performance job is read as a red verdict; it becomes "no verdict", judged per attempt so a cancelled re-run never hides an executed red from an earlier attempt. An awaited same-SHA run that ended cancelled no longer reads as "concluded non-success". (2) The gate's wait is shorter than a nightly and, at the end, judges on older data in place of the run it started; the awaited runs' own records now feed the verdict search, the deadline refusal names the still-running run and says to re-run the release once it completes, and the default wait rises to 7200 s.

## Technical Context

**Language/Version**: Python 3.12 in CI (stdlib only plus `kernel.clock`), 3.11+ compatible
**Primary Dependencies**: none new
**Storage**: N/A
**Testing**: `tests/ci/test_release_nightly_gate.py` (fake client + fake clock), `pytest.mark.fast`
**Target Platform**: GitHub Actions `ubuntu-24.04` (`release.yml` job `nightly-gate`)
**Project Type**: single
**Performance Goals**: no extra API call per poll beyond the jobs of newly completed awaited runs (cached)
**Constraints**: stdlib-only, fail closed, publishing logic untouched (C-001..C-004)
**Scale/Scope**: one script, its test file, a workflow comment, ADR `2026-07-17-1` amendment, one changelog fragment

## Charter Check

- Standing Order 4 / `test-first-bug-fixing`: red tests through `run_release_gate` / `find_performance_verdict` committed before the fix; two tests that pin the reversed 2026-11-18 rule are re-pinned (stale by ruling, not by convenience), recorded in the PR.
- Standing Order 2: no campsite enabler needed; the touched functions are under complexity 15 and the change stays inside them plus one small helper.
- Standing Order 5 / C-003: no new gate or ratchet.
- Purpose before proxy: tests verify gate decisions and refusal text through the public entry points; no coverage-only tests.
- `NO_FULL_HEAVY_SUITES_IN_MISSION`: `make test-fast`, `tests/ci/`, and the specific architectural gate files that reference the script.
- Terminology: "Mission", and the senses of `merge`/`primary`/`routing` named where used. Pass.

## Project Structure

### Documentation (this mission)

```
kitty-specs/release-gate-cancelled-verdict-01M9ZKN7/
├── spec.md, plan.md, tasks.md, tasks/WP01-*.md
├── research/code-grounding.md
└── traces/ (tooling-friction.md, approach.md, design-decisions.md)
```

### Source Code (repository root)

```
scripts/ci/release_nightly_gate.py        # the fix
tests/ci/test_release_nightly_gate.py     # red tests, re-pins
.github/workflows/release.yml             # comment on the wait budget only
docs/adr/3.x/2026-07-17-1-red-main-is-honest-ci-is-release-authority.md  # amendment
docs/changelog/unreleased/8301.fixed.md   # fragment
```

**Structure Decision**: one work package; the three slices share one function family and one test file, so splitting them would only add lane overhead.

## Complexity Tracking

No charter violations.

## Implementation Concern Map

### IC-01 — Cancelled is not a verdict

- **Purpose**: skip a cancelled performance job like a skipped one, reading every attempt so the newest executed attempt decides.
- **Relevant requirements**: FR-001, FR-002, FR-003, FR-004
- **Affected surfaces**: `_performance_job_conclusion`, `GitHubActionsClient.list_run_jobs` (`filter=all`), `_poll_to_terminal`'s terminal branch, `run_release_gate`'s wait-then-dispatch decision
- **Sequencing/depends-on**: none
- **Risks**: loophole for a real red (closed by per-attempt reading, FR-002); the jobs listing grows with attempts (paged, cap unchanged).

### IC-02 — Never fall back over the awaited run

- **Purpose**: judge on the awaited run's own record; name it at the deadline; cover a nightly's duration.
- **Relevant requirements**: FR-005, FR-006, FR-007, FR-008
- **Affected surfaces**: `find_performance_verdict` (extra known runs), `_evaluate`, deadline branch of `_poll_to_terminal`, `_DEFAULT_TIMEOUT_SECONDS`, `release.yml` comment
- **Sequencing/depends-on**: IC-01 (same functions)
- **Risks**: an awaited run's record from the per-SHA listing lacks nothing the verdict needs (`id`, `status`, `head_sha`, `created_at` are in both listings).
