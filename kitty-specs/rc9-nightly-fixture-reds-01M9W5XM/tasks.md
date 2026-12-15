# Work Packages: RC9 nightly fixture reds

## Work Package WP01: Pytest fixtures meet the acceptance and Mission-metadata refusals (Priority: P1)

**Goal**: the 15 nightly pytest reds pass with unchanged assertions.
**Requirements**: FR-001, FR-002, FR-003, FR-005

### Included Subtasks

- [ ] T001 `accept_before_consolidate` skips when the record directory has no `meta.json` (FR-002)
- [ ] T002 Journey, canceled-planning and birth-cutover tests record acceptance before consolidating (FR-001)
- [ ] T003 Closeout-after-kill and upgraded-mission-recovery fixtures record acceptance before their snapshots (FR-003)
- [ ] T004 Map-requirements and analysis-report fixtures write `meta.json` (FR-005)
- [ ] T005 Run each touched test file

### Dependencies

None.

## Work Package WP02: BDD scenarios accept the Mission (Priority: P1)

**Goal**: the two acceptance-jvm scenarios reach the refusal they assert.
**Requirements**: FR-004

### Included Subtasks

- [ ] T006 Sparse-checkout scenario arranges an approved, accepted Mission
- [ ] T007 Rejected-after-approval scenario accepts before the rejection
- [ ] T008 Run the two scenarios

### Dependencies

None.

## Requirements Coverage Summary

| Requirement | WP |
|---|---|
| FR-001, FR-002, FR-003, FR-005 | WP01 |
| FR-004 | WP02 |
