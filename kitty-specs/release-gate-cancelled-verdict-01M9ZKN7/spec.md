# Mission Specification: Release gate: cancelled nightly is not a verdict

**Mission Branch**: `issue-8301-release-gate-cancelled-verdict` (single_branch, commit-to-target)
**Created**: 2026-12-16
**Status**: Draft
**Input**: Issue #8301 (P1, `release`, `domain:ci`): "Release nightly gate: a cancelled nightly blocks the release, and the gate's wait is shorter than a nightly." Grounding: [`research/code-grounding.md`](research/code-grounding.md).

Reader: the release operator (maintainer) and the reviewer of `scripts/ci/release_nightly_gate.py`.

## User Scenarios & Testing

### User Story 1 - A cancelled nightly does not block a release (Priority: P1)

The operator tags a release. The newest nightly covering the release commit was cancelled before its performance job could prove anything. The gate does not read that cancel as a red: it judges on the newest performance job that actually executed, or keeps waiting for the nightly it dispatched.

**Why this priority**: it blocked v4.0.0rc9 twice (release runs 49625180770 and 49724502280).

**Independent Test**: drive `find_performance_verdict` / `run_release_gate` with a cancelled newest run and an older green one.

**Acceptance Scenarios**:

1. **Given** a cancelled performance job in the newest covering run and an executed green one in an older covering run, **When** the gate runs, **Then** the older green decides and the gate passes.
2. **Given** a newer covering run whose performance job failed and an older green one, **When** the gate runs, **Then** it refuses (the newest executed verdict decides; unchanged).
3. **Given** a run whose performance job failed in attempt 1 and was cancelled in a re-run, **When** the gate runs, **Then** the attempt-1 red is the verdict (a cancel never hides a red).
4. **Given** the only covering run's performance job was cancelled and `--dispatch` is not set, **When** the gate runs, **Then** it refuses with the missing-verdict remedy (dispatch by the tag), not "fix the red".
5. **Given** an awaited same-SHA nightly that ended `cancelled`, **When** `--dispatch` is set, **Then** the gate dispatches a new nightly instead of refusing "concluded non-success"; without `--dispatch` it refuses naming the cancelled run and the dispatch remedy.

### User Story 2 - The gate never gives up on its own dispatched nightly (Priority: P1)

The gate dispatched a nightly. Until that run (or the in-flight run it chose to wait for) finishes, the gate never judges on older data in its place. If the wait runs out, the refusal names the run and says to re-run the release once it completes.

**Why this priority**: the gate timed out on its own dispatch in two consecutive releases (49635152497, 49724502280).

**Independent Test**: a fake clock that reaches the deadline with the dispatched run still in flight; and a listing that shows the dispatched run completed green while the completed-runs listing has not caught up.

**Acceptance Scenarios**:

1. **Given** the dispatched run is still in flight at the deadline, **When** the gate stops, **Then** it refuses naming the run id, says it is still running, and gives "re-run the release once it completes" as the remedy, never "dispatch again".
2. **Given** the dispatched run completed green on the per-SHA listing but is not yet in the recent completed listing, **When** the gate evaluates, **Then** it judges on the dispatched run and passes.
3. **Given** the default wait, **When** a dispatched nightly takes as long as the longest recent one (74 min), **Then** the wait covers it (default 7200 s).

### Edge Cases

- No awaited run has appeared yet at the deadline: refuse "timed out", naming that the dispatched run never appeared.
- A cancelled run among several awaited runs where another awaited run failed: the failure is reported (a real red wins).
- Jobs of several attempts listed: each attempt judged separately; within one attempt a non-success conclusion beats a success (fail closed).

## Requirements

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | Cancelled is not a performance verdict | As the release operator, I want a cancelled performance job to be skipped like a skipped or in-flight one so that a cancel does not block a release. | High | Open | [build] | no — the cancelled-newest/older-green fixture refuses on main |
| FR-002 | A cancel never hides a red | As the release operator, I want the newest attempt in which the performance job executed to decide, across re-run attempts, so that cancelling a re-run cannot turn a red into a pass. | High | Open | [build] | no — paired with FR-001's fixture (failure in attempt 1, cancel in attempt 2 refuses) |
| FR-003 | Newest executed red still decides | As the release operator, I want a newer real red to keep outvoting an older green. | High | Open | [ratchet] | yes — positive control for FR-001 on the same fixture shape (`test_a_newer_red_performance_run_outvotes_an_older_green_one`) |
| FR-004 | Cancelled awaited same-SHA run is not red | As the release operator, I want a cancelled awaited nightly on the release SHA to lead to a dispatch (with `--dispatch`) or a named refusal, so that a cancel is not reported as "concluded non-success". | Medium | Open | [build] | no — on main the gate refuses "concluded non-success" and never dispatches |
| FR-005 | The awaited run's own record is judged | As the release operator, I want the dispatched run, once the per-SHA listing shows it completed, to be considered for the performance verdict even if the completed-runs listing lags. | High | Open | [build] | no — the incident fixture refuses on main |
| FR-006 | Named refusal at the deadline | As the release operator, I want the deadline refusal to name the still-running run and say to re-run the release once it completes. | High | Open | [build] | no — main's text names no run |
| FR-007 | Wait covers a nightly | As the release operator, I want the default wait to cover observed nightly durations with margin (7200 s). | Medium | Open | [build] | no — the default is 3600 on main |
| FR-008 | Every refusal names the right remedy | As the release operator, I want the cancelled-only, in-flight-dispatch and real-red refusals to name their remedies (dispatch by the tag; re-run once it completes; fix the red). | High | Open | [build] | no — asserted text per path |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | Stdlib only | The script still runs under a bare isolated `python3 -I -S` (existing test). | Portability | High | Open |
| NFR-002 | Lint and types | Changed code passes `ruff check`, `ruff format --check`, `mypy`, complexity ≤ 15. | Maintainability | High | Open |
| NFR-003 | API budget | No extra API call per poll beyond the jobs of newly completed awaited runs (cached). | Reliability | Medium | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | Publishing untouched | No change to PyPI / GitHub Release publishing or #5043's refusals. | Technical | High | Open |
| C-002 | No loosening beyond cancelled | The newest-verdict rule is relaxed only by excluding `cancelled` with no executed attempt. | Technical | High | Open |
| C-003 | No new ratchets | No new size or length ratchet gates. | Technical | High | Open |
| C-004 | No real runs | Tests never call GitHub; no release or nightly is triggered. | Technical | High | Open |

### Key Entities

- **Performance verdict**: the newest completed covering `ci-nightly` run in 7 days whose performance job executed (success or a real red) in its newest executed attempt.
- **Awaited run**: a same-SHA run the gate dispatched, or that was in flight when the gate began to wait.

## Success Criteria

### Measurable Outcomes

- **SC-001**: The two incident scenarios (cancelled newest verdict; dispatched run completed but not yet listed) pass the gate in tests that fail on `origin/main` 341cb191 — [build] · no-op passable: no
- **SC-002**: Every existing newest-red-decides test stays green — [ratchet] · no-op passable: yes (positive control for SC-001)
- **SC-003**: The refusal text for cancelled-only, in-flight-dispatch-at-deadline and real-red names its remedy, asserted in tests — [build] · no-op passable: no

## Assumptions

- The listing lag behind attempt 1 of release 49724502280 is inferred from timing (see grounding §2); FR-005 closes it whatever its cause.
- ADR `2026-07-17-1` gets an amendment recording that a cancel is not a verdict, reversing the 2026-11-18 squad decision (b4f57aec9).
