# Decision Moment `01M8XDG371Q2NZ3DE6JCGBXKCC`

- **Mission:** `explicit-topology-planning-branch-01M8XDDP`
- **Origin flow:** `specify`
- **Slot key:** `specify.scope.other-explicit-topologies`
- **Input key:** `other_explicit_topologies`
- **Status:** `resolved`
- **Created:** `2026-12-03T07:39:27.329470+00:00`
- **Resolved:** `2026-12-04T08:46:45.513079+00:00`
- **Opened by:** `cli`
- **Other answer:** `true`

## Question

Explicit lanes, coord and unprotected single_branch creates with target != HEAD hit the same silent uncommitted-scaffold success. Extend the fix to them?

## Options

- lanes_with_coord only; file a follow-up
- Refuse (no switch) for the others
- Same implied switch for all explicit topologies
- Other

## Final answer

Same implied switch for all explicit topologies (create side only); read side stays lanes_with_coord

## Rationale

_(none)_

## Change log

- `2026-12-03T07:39:27.329470+00:00` - opened
- `2026-12-04T08:46:45.513079+00:00` - resolved (final_answer="Same implied switch for all explicit topologies (create side only); read side stays lanes_with_coord")
