# CLI surface contract: Core consumes only

The externally visible surface this Mission adds, changes or removes. The codes join their existing owners (NFR-003). The final names are fixed when each code is implemented; this contract fixes the meaning.

## Added

| Surface | Behaviour | Codes |
|---|---|---|
| `spec-kitty init --mission-type <path>` (repeatable) | Validates and copies each named definition (a directory, or a `.tar.gz` / `.zip` archive of mission-type directories) into `.kittify/mission-types/<id>/`. No fetching, no default | `MISSION_DEFINITION_*` (existing family); `MISSION_DEFINITION_DUPLICATE` |
| `spec-kitty mission-type add <path>` | Same as above, after `init` | as above |
| `spec-kitty mission-type record <mission> <path>` | Salvage: records a supplied definition into an unfinished Mission that has none, with provenance `recorded_after_creation: true` | `MISSION_DEFINITION_*`; `SALVAGE_STEP_NOT_IN_DEFINITION`; `MISSION_ALREADY_RECORDED` |
| `spec-kitty agent profile show <id>` | Returns the agent profile in force in the established activation (provider read), "no provider established", or the provider's named unavailability; nothing local (FR-020) | `CHARTER_*` unavailable codes (existing); `CHARTER_PROVIDER_NOT_ESTABLISHED` (also used by `charter context`, FR-012) |
| `spec-kitty upgrade --in-flight wait\|salvage` | Required when unfinished Missions without a recorded definition exist. `wait` exits without change; `salvage` proceeds | `UPGRADE_IN_FLIGHT_MISSIONS` (upgrade module) |

## Changed

| Surface | Change | Codes |
|---|---|---|
| `agent mission create` | Takes its definition only from the provider (governed) or from `.kittify/mission-types/<id>/` (ungoverned). Refuses when none is supplied | `MISSION_DEFINITION_NOT_FOUND` (existing); provider `CHARTER_*` (existing) |
| `upgrade` | Reports which incumbent governance paths exist (existence only), says they will no longer be consumed, and explains the re-authoring and Charter establishment route (Open Packs for reusable material, a project-local pack for project-specific material). Informational only: no stop, no confirmation, no acknowledgement state; files unchanged. Human and `--json` (`incumbent_governance_paths`: list of paths) | none (a notice, not a refusal) |
| `agent mission create`, `next`, `implement`, `review` in a governed project, provider unavailable | Refuse: they require the provider's input. Absent `on_unavailable` and explicit `refuse` have the same semantics; Core adds no policy keys (Operator's `on_unavailable` ruling, wayfinder#83). `status`, `doctor`, `upgrade`, `migrate ledger` and `charter context` (which reports the unavailability) stay usable | `CHARTER_*` unavailable codes (existing) |
| Definition loading | Refuses any field it does not execute, at top level and step level; lists the fields it carries as written | `MISSION_DEFINITION_UNSUPPORTED_FIELD` (definition family) |
| `spec-kitty charter context --action <a> [--include <k:id>]` | Returns the provider's answer, its named unavailability, or "no provider established". Never local material | existing provider codes |
| `dispatch`, `profile-invocation complete` | Work without the governance engine. `--profile` is recorded as stated with `profile_verified: false`, and no guidance is loaded | none new |
| Slash commands and command skills, for every configured harness | Core-owned shells. The step body is rendered from the Mission's recorded definition at runtime | none |

## Removed

Pinned before deletion in `tests/architectural/data/removed_commands.json` (WP01 T001; never regenerated), each entry `{path, reason, backend_module}`, and listed in the changelog. WP05 checks `tree == base − (removed ∪ post-T001) + added` (`added_commands.json`, appended by phase-2 work packages). The list:
- `charter` subcommands other than `context`: activate, deactivate, interview, generate, synthesize, status, pack and org groups;
- `doctor charter-packs` and the profile-health checks;
- `agent retrospect synthesize`;
- `glossary` and its subcommands (Operator round 7; recorded in `removed_commands_post_t001.json`);
- `profiles` and `agent profile list` / `get` (`agent profile show` is re-added, reading from the provider, FR-020); `doctor mission-type`; `migrate activation-ledger`, `charter-encoding`, `rewrite-opposed-by`;
- any other command whose only backend is deleted, named in the pinned file.

Build evidence (FR-002), not a CLI command: the `make sync-packs` target and its scripts are removed; recorded in `deletion_set.json`.

## Ledger

`spec-kitty migrate ledger` lists retired migrations as retired, with their recorded results. This is existing behaviour (`upgrade/ledger.py::retired_records`), now reached by removal above the floor (FR-019).
