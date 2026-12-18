# Decision Moment `01MA3PA91P230N09PFHHTCMRZM`

- **Mission:** `core-consumes-only-01MA3P9W`
- **Origin flow:** `specify`
- **Slot key:** `specify.source.ungoverned-mission-type`
- **Input key:** `ungoverned_mission_type_source`
- **Status:** `resolved`
- **Created:** `2026-12-18T04:24:42.294546+00:00`
- **Resolved:** `2026-12-18T04:24:44.570649+00:00`
- **Opened by:** `cli`
- **Other answer:** `false`

## Question

R-2: Where does an ungoverned project's Mission Type come from once the built-in pack is retired, and what happens to a duplicate id meanwhile?

## Options

- Project carries it; Core reads only .kittify/mission-types; duplicate refused
- Also read a co-installed pack
- Precedence during transition
- Other

## Final answer

Project carries it: Core reads only .kittify/mission-types/<id>/; while the incumbent source still exists, an id present in both is refused with a named code (operator, 2026-12-18: answers as recommended)

## Rationale

_(none)_

## Change log

- `2026-12-18T04:24:42.294546+00:00` - opened
- `2026-12-18T04:24:44.570649+00:00` - resolved (final_answer="Project carries it: Core reads only .kittify/mission-types/<id>/; while the incumbent source still exists, an id present in both is refused with a named code (operator, 2026-12-18: answers as recommended)")
