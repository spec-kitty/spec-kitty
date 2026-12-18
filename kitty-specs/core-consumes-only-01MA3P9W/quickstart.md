# Quickstart: verifying Core consumes only

These commands are run on the Mission branch after implementation. They walk the journeys the spec promises. Released RC9 stays the operational instrument for everything else.

## Ungoverned journey (US1, SC-002)

```bash
git clone --depth 1 https://github.com/open-kitty/open-packs /tmp/op   # pin the SHA used for qualification
mkdir demo && cd demo && git init -q
spec-kitty init --ai claude --mission-type /tmp/op/packs/foundation/missions/software-dev
spec-kitty agent mission create demo --mission-type software-dev --json
spec-kitty next --agent claude --mission <handle>   # every step from kitty-specs/<handle>/mission-type/
```

Without `--mission-type`, `create` refuses with `MISSION_DEFINITION_NOT_FOUND` and says how to supply one.

## The package is gone (US2, SC-001)

```bash
uv build && unzip -l dist/*.whl | grep -E 'charter/|packs/built-in' && echo FAIL || echo ok
spec-kitty --help; spec-kitty charter --help   # only `context` remains
```

## Upgrade (US3, US5)

Upgrade fixtures recorded at 3.2.7, rc8 and rc9:

```bash
spec-kitty upgrade                 # stops with UPGRADE_IN_FLIGHT_MISSIONS if an unfinished Mission lacks a definition
spec-kitty upgrade --in-flight wait
spec-kitty upgrade --in-flight salvage && spec-kitty mission-type record <mission> <definition-path>
spec-kitty migrate ledger          # retired migrations listed as retired
```

## Incumbent governance paths (US4)

A project with `.kittify/charter/charter.md` and no pointer:
- `spec-kitty upgrade` (and `--json`) lists the incumbent governance paths that exist, says they are no longer consumed, and points to the re-authoring guide; it changes none of them and does not stop;
- afterwards the project runs ungoverned: `create` and `next` work, and `charter context` answers "no provider established".

