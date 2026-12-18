# Data model: Core consumes only

## Entities

### Recorded definition
- **Where**: `kitty-specs/<mission>/mission-type/` (the files the definition names, frozen at create), plus a provenance record.
- **Fields**:
  - `id` and `digest`: sha256 over the named files, as #8316 computes it;
  - provenance: `source` (`supplied` | `provider`), `recorded_at`, `recorded_after_creation` (bool, true only through salvage).

  The provider fields (activation, revision, fingerprint) belong to #8334.
- **Invariants**:
  - It is immutable once written.
  - It is the executor's only input (FR-003).
  - It is never used to answer what governs a project today (ADR-0007 I-1).

### Supplied definition
- **Where**: `.kittify/mission-types/<id>/`, in the packs-contract mission-type layout.
- **Invariants**:
  - It is placed only by an explicit operator command.
  - Its id equals its directory name.
  - A second supply of the same id is refused.
  - It is never read once a Mission has recorded it.

### Definition field classes (closed world)
- **Executed**:
  - `id`, `title`, `description`, `schema_version`, `content`;
  - `steps[]`: `id`, `title`, `description`, `prompt`, `guidelines`, `role`, `expected_inputs`, `expected_outputs`;
  - `on_demand_steps[]`;
  - `requires_substantive_spec`, `path_conventions`, `expected_outputs`, templates.
- **Carried as written**: `substeps`, rendered into the step prompt and not interpreted.
- **Refused**: any other key, including `work_package_lifecycle`, `work_package_moves` and `completes_when` (Charter ADR-0089, Proposed).

  The exact executed set is fixed from the reader at implementation. The control is that every current Open Packs type loads (FR-013).

### Mission (finished / unfinished)
- **Finished** when its landing is recorded, or every work package is `done` or `canceled`.
- **Unfinished** otherwise.
- **In-flight** means unfinished with no recorded definition.

### Incumbent governance paths (existence only; Core never reads contents)

The fixed list (spec Domain Language): `.kittify/charter/charter.md`, `.kittify/charter/charter.yaml`, `.kittify/charter/graph.yml`, `.kittify/charter/interview/`, `.kittify/charter/provenance/`, `.kittify/charter/synthesis-manifest.yaml`, `.kittify/charter/activation.yaml`, `.kittify/charter-packs/`. Existence only.
- **The fixed list**:
  - `.kittify/charter/charter.md`;
  - `.kittify/charter/interview/`;
  - `.kittify/charter/synthesis-manifest.yaml`;
  - `.kittify/charter-packs/`;
  - an org pack registered in `.kittify/config.yaml`;
  - `.kittify/charter/activation.yaml`.
- **Used by**: `upgrade`'s informational notice only (FR-008). No content inspection, no comparison with any `init` seed, no inference of applicability, no stored acknowledgement. No work command reads them; nothing refuses on them.
- **After the cut**: inert records the team re-authors as pack material (Open Packs for reusable material, a project-local pack for project-specific material) for Charter to establish.

### Provider pointer
- **Where**: `.kittify/charter/charter-service.json` (First Contact's file).
- **Read by Core**: presence, `activation_id`, `revision`. `on_unavailable` is not Core's policy key: for operations requiring the provider's input, absent and `refuse` mean the same (refuse); any `report`-style continuation is for Charter/First Contact to define (Operator's ruling, wayfinder#83).
- **States** (D-3):
  - not established;
  - established and answering;
  - established and refused;
  - established and unavailable (an unreadable pointer is unavailable).

### Op record
- **Where**: `kitty-ops/<id>.jsonl`.
- **Fields**: the existing fields, plus `profile` as stated and `profile_verified: false` when no provider resolved it.

### Retired migration
- **Where**: a record in a ledger partition whose id is no longer declared.
- **Read by**: `migrate ledger` as retired (existing `retired_records`).

## State transitions

- **Mission definition**:
  - (none) → supplied → recorded at create;
  - in-flight → recorded late through salvage, marked `recorded_after_creation`.
- **Upgrade**:
  - no in-flight Missions → proceeds;
  - in-flight Missions present → stopped (`UPGRADE_IN_FLIGHT_MISSIONS`), then `wait` (exit, no change) or `salvage` (proceed).
- **The work-package lifecycle is unchanged** (C-005).
