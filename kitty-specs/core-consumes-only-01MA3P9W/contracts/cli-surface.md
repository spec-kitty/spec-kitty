# CLI surface contract: Core consumes only

The externally visible surface this Mission adds, changes or removes. The codes join their existing owners (NFR-003). The final names are fixed when each code is implemented; this contract fixes the meaning.

## Added

| Surface | Behaviour | Codes |
|---|---|---|
| `spec-kitty init --mission-type <path>` (repeatable) | Validates and copies each named definition (a directory, or a `.tar.gz` / `.zip` archive of mission-type directories) into `.kittify/mission-types/<id>/`. No fetching, no default | `MISSION_DEFINITION_*` (existing family); `MISSION_DEFINITION_DUPLICATE` |
| `spec-kitty mission-type add <path>` | Same as above, after `init` | as above |
| `spec-kitty mission-type record <mission> <path>` | Salvage: records a supplied definition into an unfinished Mission that has none, with provenance `recorded_after_creation: true` | `MISSION_DEFINITION_*`; `SALVAGE_STEP_NOT_IN_DEFINITION`; `MISSION_ALREADY_RECORDED` |
| `spec-kitty upgrade --in-flight wait\|salvage` | Required when unfinished Missions without a recorded definition exist. `wait` exits without change; `salvage` proceeds | `UPGRADE_IN_FLIGHT_MISSIONS` (upgrade module) |

## Changed

| Surface | Change | Codes |
|---|---|---|
| `agent mission create` | Takes its definition only from the provider (governed) or from `.kittify/mission-types/<id>/` (ungoverned). Refuses when none is supplied | `MISSION_DEFINITION_NOT_FOUND` (existing); provider `CHARTER_*` (existing) |
| `agent mission create`, `next`, `agent action implement`, `agent action review`, `accept`, `consolidate` | Refuse when authored incumbent governance is present and no pointer exists. `upgrade`, `doctor`, `migrate ledger` and `status` do not refuse | `INCUMBENT_GOVERNANCE_PRESENT` (provider-state owner), naming the files and recommending cleanup and re-initialisation |
| `next`, `implement`, `review` in a governed project, provider unavailable | Proceed with the gap stated, unless the pointer says `on_unavailable: refuse` | `CHARTER_*` unavailable codes (existing) |
| Definition loading | Refuses any field it does not execute, at top level and step level; lists the fields it carries as written | `MISSION_DEFINITION_UNSUPPORTED_FIELD` (definition family) |
| `spec-kitty charter context --action <a> [--include <k:id>]` | Returns the provider's answer, its named unavailability, or "no provider established". Never local material | existing provider codes |
| `dispatch`, `profile-invocation complete` | Work without the governance engine. `--profile` is recorded as stated with `profile_verified: false`, and no guidance is loaded | none new |
| Slash commands and command skills, for every configured harness | Core-owned shells. The step body is rendered from the Mission's recorded definition at runtime | none |

## Removed

These are derived mechanically at implementation as the base revision's CLI command tree minus the new one, and listed in the changelog. Expected:
- `charter` subcommands other than `context`: activate, deactivate, interview, generate, synthesize, status, pack and org groups, presets;
- `doctor charter-packs` and the profile-health checks;
- `make sync-packs`.

## Ledger

`spec-kitty migrate ledger` lists retired migrations as retired, with their recorded results. This is existing behaviour (`upgrade/ledger.py::retired_records`), now reached by removal above the floor (FR-019).
