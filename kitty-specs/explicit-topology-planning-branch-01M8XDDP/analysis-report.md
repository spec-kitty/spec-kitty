---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: explicit-topology-planning-branch-01M8XDDP
mission_id: 01M8XDDPJ2SQS20EJ8GZ5PGPNP
generated_at: '2026-12-04T09:45:03.639242+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/spec.md
    sha256: c35f9d2c1214ed0a5a4a2652c6452182295a5cae05994f6f3b9311161f491be1
  plan.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/plan.md
    sha256: 81cbe1ea9bc2859d53ae182e6372f7b0e97417d0c38d719e2d1006d84609c770
  tasks.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/tasks.md
    sha256: 5d9dcc3923c7aff35f42ec9bd19dd9d86ed08d26433ad2ad4a5a92f6d816232c
  charter:
    path: .kittify/charter/charter.yaml
    sha256: 83874f7451d21cf0615682164d7bb883844ee032e7622bb1359a343fd0e6fb03
verdict: blocked
issue_counts:
  low: 5
  high: 2
  medium: 5
  critical: 0
  info: 0
findings:
- id: B1
  severity: high
  category: design-hole
  summary: 'Covered Mission with no root copy and its planning branch held elsewhere has no path to the holder: the locator delegates only when the root copy has meta.json, and the lookup row needs root meta.'
- id: B2
  severity: high
  category: design-hole
  summary: 'NFR-002 fails for a covered Mission with no root copy and no holder: the PRIMARY leg raises only with a root copy, and handle canonicalization swallows MissionNotFoundError subclasses.'
- id: B3
  severity: medium
  category: inconsistency
  summary: Existing handlers relabel PLANNING_CHECKOUT_MISSING (next_cmd MISSION_META_READ_ERROR, planning_write_ref PlanningWriteRefUnavailable, tasks_shared MISSION_NOT_FOUND); unowned, untested.
- id: B4
  severity: medium
  category: coverage
  summary: '`agent tasks status` goes through the status read door, which composes the root PRIMARY dir without the locator; US3-5 is tested but not designed.'
- id: B5
  severity: medium
  category: design-hole
  summary: Implied switch owned_paths differ from the mint's; a retry over a leftover untracked scaffold refuses WRITE_CHECKOUT_DIRTY, unstated and untested.
- id: B6
  severity: medium
  category: design-hole
  summary: The PR-bound branch-strategy gate auto-confirms only on start_branch; phase order and the gate's start_branch are unspecified; no --pr-bound test.
- id: B7
  severity: medium
  category: inconsistency
  summary: adr-amendment.md still says the locator is renamed; plan and T009 say no rename.
- id: B8
  severity: low
  category: charter
  summary: "C-002 overclaims: the single-home gate scans only topology_source == 'default' comparisons."
- id: B9
  severity: low
  category: inconsistency
  summary: Charter Check says the refusal reuses PlanningCheckoutMissing; the design reuses the code via two new classes.
- id: B10
  severity: low
  category: ambiguity
  summary: The move-first remedy is right only for an untracked stale copy.
- id: B11
  severity: low
  category: coverage
  summary: root_resolver changes implicitly through the locator; not owned or tested; module count off.
- id: B12
  severity: low
  category: inconsistency
  summary: NFR-001's 1-call budget for a covered root copy omits the remote-ref probe of the UNHELD remedy.
---

## Specification Analysis Report

Second independent analyst, artifacts at `3fe5e59e`. Previous findings: A3, A4, A6–A11, A13, A14, A16–A18 resolved; A5 mostly; A1, A2, A12, A15, A19, A20 partial (carried into B1–B4, B7 and the hygiene notes below).

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| B1 | design-hole | HIGH | plan.md read side; mission_resolver.py `_topic_holder_or`; _read_path_resolver.py `default_mission_topic_dir` | Root-less, held elsewhere: no holder path | Third meta source in the locator (creation event, then confirmation); lookup row points at the holder; test US3-1 with no root copy |
| B2 | design-hole | HIGH | _read_path_resolver.py handle canonicalization; NFR-002 | Root-less, unheld: falls back to the composed path | Raise from the PRIMARY leg for root-less too; canonicalization must not swallow the subclass; direct seam test |
| B3 | inconsistency | MEDIUM | next_cmd.py; resolution.py `planning_write_ref`; tasks_shared.py | The code is relabelled | Prefer `error_code` in those handlers; JSON tests |
| B4 | coverage | MEDIUM | read_surface.py `_locate_mission` | Status door bypasses the locator | Route its PRIMARY dir through the locator; own it |
| B5 | design-hole | MEDIUM | plan create side | Owned paths | State the stricter rule and test the retry |
| B6 | design-hole | MEDIUM | mission_create.py branch-strategy gate | Phase order | Implied switch before the gate; gate sees `start_branch or implied`; test |
| B7 | inconsistency | MEDIUM | adr-amendment.md | "renamed" | Fix before T001 |
| B8 | charter | LOW | spec C-002 | Gate overclaim | Reword or extend |
| B9 | inconsistency | LOW | plan Charter Check | Reuse wording | Reword |
| B10 | ambiguity | LOW | FR-010, US3-3 | Tracked vs untracked copy | Condition the advice |
| B11 | coverage | LOW | plan IC-03 | root_resolver implicit change | Test or drop |
| B12 | inconsistency | LOW | NFR-001 | Remote probe | Count it |

**Coverage Summary**

| Requirement Key | Has Task? | Task IDs | Notes |
|-----------------|-----------|----------|-------|
| FR-001..FR-007 | Yes | T001-T006 | B5, B6, B7 |
| FR-008..FR-010 | Partial | T008-T012 | B1, B2, B3 |
| FR-011 | Yes | T012 | |
| NFR-001 | Yes | T012 | B12 |
| NFR-002 | Partial | T012 | B2 |
| NFR-003, NFR-004 | Yes | T006, validation | |

**Charter Alignment Issues:** fail closed (B2); single authority for the refusal code (B3); C-002 gate wording (B8).

**Unmapped Tasks:** none.

**Metrics:** 15 requirements, 12 tasks, coverage 100% (5 partial), ambiguity 1, duplication 0, critical 0.

**Next Actions:** fix B1–B7 in spec/plan/tasks, then the lows, then re-run.
