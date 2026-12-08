---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: rollback-never-overwrites-foreign-commit-01M9AFY1
mission_id: 01M9AFY11JM315Z7ETZ0QSTFCX
generated_at: '2026-12-08T09:54:10.967943+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: .worktrees/rollback-never-overwrites-foreign-commit-01M9AFY1-coord/kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/spec.md
    sha256: eef3421e6aa4f45a954667c37075bd94cde4a32561bd73ff60b9636314ed442b
  plan.md:
    path: .worktrees/rollback-never-overwrites-foreign-commit-01M9AFY1-coord/kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/plan.md
    sha256: e8a769bc7986be8328ebdba2dc187f9a98ad1fc528c3a5cdc5f7ba42b526cbbe
  tasks.md:
    path: .worktrees/rollback-never-overwrites-foreign-commit-01M9AFY1-coord/kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/tasks.md
    sha256: 04b384a4ae24c257668a010925be2395cb74a8f70070efe9fa0b4454fafa4b8d
  charter:
    path: .kittify/charter/charter.yaml
    sha256: 83874f7451d21cf0615682164d7bb883844ee032e7622bb1359a343fd0e6fb03
verdict: ready
issue_counts:
  high: 0
  low: 2
  critical: 0
  medium: 3
  info: 0
findings:
- id: I1
  severity: medium
  category: inconsistency
  summary: plan.md IC-02 still describes a phase-exit observer gate and puts the proof predicate in IC-02; tasks (WP02/WP03) follow squad S2/S1 (reference-transaction hook; predicate in WP03).
- id: I2
  severity: medium
  category: inconsistency
  summary: spec Edge Case 2 (nested recorder) vs research R-3 'no change'; resolved by squad S1 and pinned in WP03 T013/T014, but research R-3 text still reads 'no change'.
- id: C1
  severity: medium
  category: coverage
  summary: NFR-004 (>=90% new-code coverage) is not mapped to any WP's requirement_refs.
- id: A1
  severity: low
  category: ambiguity
  summary: spec US3 acceptance allows 'refuses or otherwise not adopted'; tasks pin one outcome per scenario (UNEXPLAINED_BRANCH_MOVE).
- id: U1
  severity: low
  category: underspecification
  summary: WP02 T008 retarget/planning-only/single_branch scenarios are conditional on cheap builders; gaps must be recorded in WP history.
---

## Specification Analysis Report

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| I1 | Inconsistency | MEDIUM | plan.md IC-02; tasks WP02/WP03 | The plan's concern map predates squad S1/S2; the tasks are authoritative and follow the dispositions in research.md. | Implement per the WP prompts; the research.md dispositions table records the change. |
| I2 | Inconsistency | MEDIUM | spec.md Edge Cases; research.md R-3 | R-3 says "no change"; S1 changes the proof base to the exit-time expected tip. | Follow WP03 T013 (S1). |
| C1 | Coverage | MEDIUM | spec.md NFR-004 | No WP maps the coverage NFR. | Each code WP reports diff coverage of its new lines; the reviewer checks it. |
| A1 | Ambiguity | LOW | spec.md US3 | Two acceptable outcomes. | WP01 T005 pins one (S5). |
| U1 | Underspecification | LOW | WP02 T008 | Conditional matrix rows. | Record the gaps with a reason. |

**Coverage Summary Table:**

| Requirement Key | Has Task? | Task IDs | Notes |
|-----------------|-----------|----------|-------|
| FR-001 | yes | T001-T004, T006 | doors |
| FR-002 | yes | T012, T013 | recorder |
| FR-003 | yes | T007-T010 | gate (ratchet) |
| FR-004 | yes | T007-T011 | gate |
| FR-005 | yes | T005, T018-T021 | step windows |
| FR-006 | yes | T004, T014, T015, T021 | positive controls / re-pins |
| FR-007 | yes | T017, T022-T024 | records |
| NFR-001 | yes | WP04 test strategy | spawn count |
| NFR-002 | yes | WP03/WP04 test strategy | blast radius |
| NFR-003 | yes | every WP | ruff/mypy |
| NFR-004 | partial | — | see C1 |

**Charter Alignment Issues:** none. ATDD-first (WP01 first), non-vacuous gate (WP02 floors + self-mutation, empty allowlist), single authority (one predicate, one door), and no full heavy suites (targeted runs).

**Unmapped Tasks:** none.

**Metrics:** Requirements 7 FR + 4 NFR + 5 C; tasks 24; FR coverage 100%; ambiguity 1; duplication 0; critical 0.

**Next Actions:** proceed to implementation. C1 is handled in review.
