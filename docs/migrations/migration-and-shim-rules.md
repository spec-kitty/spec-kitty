---
title: Migration and Shim Ownership Rules
description: The migration ownership rulebook for package extraction; it governs bundle and runtime migrations and states that back-compat shims are not allowed.
doc_status: active
kind: How-To
updated: '2026-12-11T00:00:00Z'
---
# Migration and Shim Ownership Rules

*`docs/migrations/migration-and-shim-rules.md`*
*Mission: migration-shim-ownership-rules-01KPDYDW (#615)*
*See also: [05_ownership_map.md](../architecture/05_ownership_map.md) (slice inventory)*

---

## 1. Scope and Purpose

This rulebook governs how spec-kitty handles two related but distinct concerns during package extraction: **bundle and runtime migrations** (code that transforms project state when a new spec-kitty version is installed) and **compatibility shims** (thin Python re-export modules that preserve an old import path while the canonical location moves), which are no longer allowed (Section 4). It exists because mission #615 identified that ad-hoc handling of these concerns had produced undocumented shims, unclear removal timelines, and no CI gate to catch newly introduced shims that bypassed the registry.

Every extraction mission — #612, #613, #614, and any future slice extraction — must cite this document in its implementation plan and follow the rule families described here. Compatibility shims are **not allowed** (operator decision 2026-12-11, Section 4). The CI enforcement surface is the architectural pytest suite (`tests/architectural/`).

Doctrine versioning for these artifacts (schema-version extension to doctrine artifacts themselves) is tracked separately under #461 Phase 7 and is **not** implemented by this mission.

---

## 2. Rule Family (a) — Project Schema and Version Gating

Spec-kitty's `.kittify/` artifacts and mission bundles carry a `schema-version` field. The current contract is:

- **`.kittify/` artifacts**: Schema version is defined per-artifact type in `src/specify_cli/missions/*/mission.yaml`. A migration module must check the schema version of the artifact it is upgrading and refuse to apply if the version is outside its supported range, raising a clear error that names the installed spec-kitty version and the artifact's schema version.
- **Mission bundles**: `kitty-specs/<mission>/meta.json` carries a `schema_version` field. Tools that consume mission bundles should reject bundles with an unknown major schema version and warn on unknown minor versions.

Version comparisons use `packaging.version.Version`, which correctly treats a pre-release such as `3.3.0a1` as earlier than `3.3.0`.

**Cross-reference**: #461 Phase 7 plans to extend schema-version gating to doctrine artifacts (directives, paradigms, procedures). That work is not in scope here; this rule family covers only `.kittify/` artifacts and mission bundles.

---

## 3. Rule Family (b) — Bundle and Runtime Migration Authoring Contract

A migration module lives under `src/specify_cli/upgrade/migrations/` and is named `m_<version_slug>_<slug>.py` (e.g., `m_0_9_1_complete_lane_migration.py`). Each module must export a class that inherits from `BaseMigration` and implements a single `apply(project_path: Path, dry_run: bool = False) -> None` method.

**Idempotency requirement**: `apply()` must be safe to call multiple times on the same project. Use existence checks (`if not target.exists()`) or content-hash comparisons rather than unconditional writes. A failed partial migration followed by a retry must produce the same final state as a successful first run.

**Dry-run contract**: When `dry_run=True`, `apply()` must not write any files, run any shell commands, or emit any git commits. It should report what it *would* do to stdout (using `rich` where appropriate). The dry-run path must be exercised by at least one test.

**Detection reachability**: `MigrationRunner` calls `detect()` before `can_apply()` and
`apply()`, so a write-path safety guard is end-to-end reachable only when the same
unsafe path cannot make `detect()` return `False` first. `Path.exists()` follows
symlinks and returns `False` for a dangling symlink; a `detect()` existence check
can therefore skip the migration before a later `can_apply()`/`apply()` guard runs.
Close unsafe reads in both the detection and write paths, and record that
reachability dependency in the migration PR's blast-radius note.

**Test expectations**: Each migration module must have a corresponding test in `tests/specify_cli/upgrade/migrations/` that:
1. Creates a synthetic project directory via `tmp_path`.
2. Calls `apply(project_path)` once (normal run).
3. Asserts the expected files/changes are present.
4. Calls `apply(project_path)` a second time (idempotency check).
5. Asserts the project state is unchanged after the second call.

**Naming conventions**: The migration class must be named `Migration` (singular). The module-level constant `MIGRATION_ID` must be a string matching the filename without the `.py` extension. The migration registry in `src/specify_cli/upgrade/registry.py` discovers migrations by scanning this constant.

**How a migration entry-point is registered and invoked**: Migrations are discovered automatically by `MigrationRegistry.discover()`, which imports all `m_*.py` modules under the migrations directory and collects their `Migration` classes. The `spec-kitty upgrade` command invokes `MigrationRegistry.run_pending(project_path)`, which filters to migrations with a version greater than the project's last-applied migration version (stored in `.kittify/migration-state.json`).

---

## 4. Rule Family (c) — Compatibility Shims Are Not Allowed

A compatibility shim is a Python module at an **old** import path that re-exports the public symbols of the **new canonical** package, so that callers of the old path keep working for a while.

**No new compatibility shim may be added** (operator decision, 2026-12-11). When a package moves:

1. Migrate every caller in this repository in the same change.
2. Delete the old path in the same change. Do not leave a re-export module behind.
3. If code outside this repository imported the old path, say so in the changelog entry and name the new import path. That entry is the notice; there is no deprecation window served by a shim.

This replaces the earlier lifecycle (a shim with `__deprecated__ = True`, a removal release and a registry entry). Every shim that lifecycle registered was deleted by 2026-09-30 and the registry stayed empty afterwards.

A few older re-export modules that never carried the marker may still exist. They are not new shims under this rule; the charter tracks their removal separately (its "pure-shim files target 0 by 4.0" standing order). The re-exports in `src/specify_cli/missions/__init__.py`, `src/charter/primitives.py` and `src/specify_cli/cli/commands/mission.py` were removed in the decalcification completion round.

Not covered by this rule: `src/specify_cli/shims/` (generated agent command files, a different meaning of "shim") and one-way upgrade migrations (Sections 2 and 3).

---

## 5. Rule Family (d) — Retired: Removal Plans and Registry Contract

The shim registry (`docs/migrations/shim-registry.yaml`), its loader and validator (`specify_cli.compat.registry`), and the `spec-kitty doctor shim-registry` command are retired. With no shims allowed there is nothing to register, classify or schedule for removal.

---

## 6. CI Enforcement

### `tests/architectural/test_unregistered_shim_scanner.py`

This test walks `src/` with Python's `ast` module and fails when any module carries `__deprecated__ = True`, the marker the old shim shape required. A re-export module without the marker is not seen by this test; a new one is caught by review.

---

## 7. Worked Example — Charter Mission

Mission `charter-ownership-consolidation-and-neutrality-hardening-01KPD880` (GitHub #611, #653) is the reference case for applying this rulebook.

**Rule family (a) — Schema and version gating**: The charter mission performed a bulk-edit import-path migration from `specify_cli.charter.*` to `charter.*`. Schema version fields in `.kittify/` artifacts were not altered by this mission; the mission used the existing schema version contract without modification.

**Rule family (b) — Migration authoring contract**: The charter mission produced occurrence maps and bulk-edit tooling to migrate callers from `specify_cli.charter.*` to `charter.*`. Internal callers (within `specify_cli`) were migrated atomically as part of the bulk edit. No migration module in `src/specify_cli/upgrade/migrations/` was required for this operation because it was a same-release refactor rather than a schema upgrade.

**Rule family (c) — Compatibility shim lifecycle (no-shim baseline case)**: The `src/specify_cli/charter/` directory was audited before this mission. At mission start (2026-04-19), `src/specify_cli/charter/__init__.py` did not exist — the directory contained only `__pycache__/`. This confirms that the canonical move from `specify_cli.charter.*` to `charter.*` had **no external importers** at extraction time; all callers were internal and were migrated atomically.

Consequently, **no shim was introduced** for the charter migration. At the time this was an exception to the shim lifecycle; since 2026-12-11 it is simply the rule (Section 4).

The charter mission is therefore the model for every extraction: migrate all callers atomically and leave no shim behind.

**Rule family (d) — retired**: no shim was introduced, so there was nothing to register. The registry this family described is retired (Section 5).

---

## 8. Reference Index

| Artifact | Purpose |
|----------|---------|
| `docs/architecture/05_ownership_map.md` | Slice-by-slice ownership map (mission #610) |
| `tests/architectural/test_unregistered_shim_scanner.py` | Fails on any `__deprecated__ = True` module under `src/` |
| #461 Phase 7 | Planned doctrine-versioning extension (cross-ref only, not implemented here) |
| #615 | Tracker issue for this mission |
