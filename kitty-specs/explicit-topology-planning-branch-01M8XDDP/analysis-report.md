---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: explicit-topology-planning-branch-01M8XDDP
mission_id: 01M8XDDPJ2SQS20EJ8GZ5PGPNP
generated_at: '2026-12-04T09:02:13.477149+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/spec.md
    sha256: 13c0a07ead13de17c3ab7773a0e2ac11d2d4388aa35710937aa8f787d6716039
  plan.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/plan.md
    sha256: af9f1839b70421768828d11d6b4b6d9a0415d84985155e8ebd0bcfaa18979617
  tasks.md:
    path: kitty-specs/explicit-topology-planning-branch-01M8XDDP/tasks.md
    sha256: f3b57a57ebd33738be96ef23485323face3ad191be0363996efcbb10c5e08715
  charter:
    path: .kittify/charter/charter.yaml
    sha256: 83874f7451d21cf0615682164d7bb883844ee032e7622bb1359a343fd0e6fb03
verdict: blocked
issue_counts:
  high: 5
  medium: 9
  low: 6
  critical: 0
  info: 0
findings:
- id: A1
  severity: high
  category: design-hole
  summary: Raising PlanningCheckoutMissing from resolve_planning_read_dir/read_primary_meta reaches ~30 seam consumers, including documented non-raising ones; only selector_resolution renders it.
- id: A2
  severity: high
  category: design-hole
  summary: resolve_mission raising PlanningCheckoutMissing (not MissionNotFoundError) on a miss breaks ~17 callers that catch MissionNotFoundError and bypasses the injected MissionResolver port.
- id: A3
  severity: high
  category: design-hole
  summary: Extending the shared locator also redirects PRIMARY writes and the claim/planning commit (primary_partition_checkout); unplanned and untested, at odds with C-004.
- id: A4
  severity: high
  category: coverage
  summary: Amendment promises the planning lane's checkout follows the holder, but no task implements it (planning_lane_target/_planning_workspace stay on the root checkout).
- id: A5
  severity: high
  category: inconsistency
  summary: NFR-001 (at most one extra worktree listing) contradicts FR-009 design (ref event read + blob_at confirmation), run per directory by the listing.
- id: A6
  severity: medium
  category: design-hole
  summary: _topic_holder_or keeps a stale root copy with meta.json, so ResolvedMission.feature_dir stays stale when a holder exists.
- id: A7
  severity: medium
  category: design-hole
  summary: US3-3 remedy `git switch <T>` fails when an untracked stale copy would be overwritten.
- id: A8
  severity: medium
  category: ambiguity
  summary: Verdict on a failed confirmation unspecified; spec and plan name different confirmation sources.
- id: A9
  severity: medium
  category: coverage
  summary: NFR-002 needs tests for unreadable meta, creation event and git failure; T012 lists only the event.
- id: A10
  severity: medium
  category: inconsistency
  summary: switch_write_checkout adds WRITE_CHECKOUT_OCCUPIED, unlisted in spec/NFR-003/SC-003/C-005/T006.
- id: A11
  severity: medium
  category: coverage
  summary: FR-007 has no subtask or test.
- id: A12
  severity: medium
  category: coverage
  summary: '`agent tasks status` (US3 Independent Test) is neither changed nor tested.'
- id: A13
  severity: medium
  category: charter
  summary: Standing Order 2 campsite-first not applied on god-surfaces (_read_path_resolver.py, mission_create.py).
- id: A14
  severity: medium
  category: coverage
  summary: No test for an implied switch onto a protected target (lanes_with_coord / coord / single_branch --commit-to-target).
- id: A15
  severity: low
  category: inconsistency
  summary: Locator is not non-raising today (MissionMetaReadError); a rename leaves stale docstrings in unowned files.
- id: A16
  severity: low
  category: coverage
  summary: WP02 omits test_mission_resolver_walker_gate.py and test_no_dead_symbols.py.
- id: A17
  severity: low
  category: coverage
  summary: 'WP01 blast radius incomplete: 23 test files use explicit --topology with --target-branch; provisional_topology.py:224 is not HEAD == target.'
- id: A18
  severity: low
  category: inconsistency
  summary: Plan says exit 1; resolve_mission_handle exits 2 in human mode.
- id: A19
  severity: low
  category: scope
  summary: 'Explicit coord Missions keep the #7980 read failure (as ruled); no follow-up recorded.'
- id: A20
  severity: low
  category: hygiene
  summary: 'issue-matrix.json has placeholder rows for context-only #1619, #7545, #7978.'
---

## Specification Analysis Report

Independent adversarial analyst; artifacts at `64b2e0b2`. Plan claims about existing code (function names, call sites, gates, test files) were verified and hold. Findings:

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| A1 | design-hole | HIGH | plan.md "Raising PRIMARY read"; resolution.py `_default_mission_facts`; ~30 seam consumers | A new raise through every PRIMARY read/write path, unrendered | Raise a type existing handlers render (MissionMetaReadError family), only on covered Missions |
| A2 | design-hole | HIGH | mission_resolver.py `resolve_mission`; ~17 `MissionNotFoundError` handlers | Exception type change on lookup miss | Raise a `MissionNotFoundError` subclass carrying the facts; keep the probe out of the injected-resolver path |
| A3 | design-hole | HIGH | resolution.py `_declared_primary_write_dir`; planning_commit.py `primary_partition_checkout`; root_resolver.py | Writes and the claim commit follow the locator too | State and test the write side; coordinate with #7978 |
| A4 | coverage | HIGH | adr-amendment.md planning-lane sentence; planning_commit.py `planning_lane_target` | Unimplemented promise | Implement or remove the sentence |
| A5 | inconsistency | HIGH | spec NFR-001; plan step 3 | Subprocess budget contradicts design | Restate per path and assert |
| A6 | design-hole | MEDIUM | mission_resolver.py `_topic_holder_or` | Stale root copy wins in the index | Consult the verdict for covered Missions |
| A7 | design-hole | MEDIUM | spec US3-3 | Remedy fails over untracked copy | Word the refusal to move the stale copy first |
| A8 | ambiguity | MEDIUM | spec FR-009; plan | Failed confirmation verdict unspecified | Refuse; pick one source |
| A9 | coverage | MEDIUM | NFR-002; T012 | Missing fail-closed tests | Add meta / event / git failure tests |
| A10 | inconsistency | MEDIUM | spec US2, NFR-003, SC-003, C-005, T006 | OCCUPIED unlisted | Add it and test it |
| A11 | coverage | MEDIUM | FR-007 | No test | Assert `branch_matches_target` on every explicit shape |
| A12 | coverage | MEDIUM | spec US3 | `tasks status` untested | Add a test |
| A13 | charter | MEDIUM | plan Charter Check | Campsite-first | Keep new logic out of god-files, or record a deferral |
| A14 | coverage | MEDIUM | T006 | Protected-target switch untested | Add cases |
| A15 | inconsistency | LOW | plan; unowned docstrings | Wording; rename side effects | Correct; avoid the rename |
| A16 | coverage | LOW | WP02 validation | Two gates missing | Add them |
| A17 | coverage | LOW | WP01 validation | Blast radius incomplete | Add the matching files |
| A18 | inconsistency | LOW | plan "(exit 1)" | Exit code | Keep the not-found exit codes |
| A19 | scope | LOW | DM scope ruling | No follow-up recorded | Record a follow-up |
| A20 | hygiene | LOW | issue-matrix.json | Placeholder rows | Set context verdicts |

**Coverage Summary**

| Requirement Key | Has Task? | Task IDs | Notes |
|-----------------|-----------|----------|-------|
| FR-001..FR-006 | Yes | T001-T006 | A10, A14 |
| FR-007 | Partial | none | A11 |
| FR-008..FR-011 | Yes | T008-T012 | A3, A4, A7, A8, A12 |
| NFR-001 | Yes | T012 | A5 |
| NFR-002 | Partial | T012 | A9 |
| NFR-003, NFR-004 | Yes | T006, validation | A10 |

**Charter Alignment Issues:** A13 (SO2), A16 (SO5 gate list), A20 (SO8).

**Unmapped Tasks:** none.

**Metrics:** 15 requirements, 12 tasks, coverage 100% (2 partial), ambiguity 2, duplication 0, critical 0.

**Next Actions:** resolve A1-A5 in spec/plan/tasks before implementation; extend T006/T012; re-run analysis.
