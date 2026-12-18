---
affected_files: []
cycle_number: 1
mission_slug: core-consumes-only-01MA3P9W
reproduction_command:
reviewed_at: '2026-12-18T08:46:20Z'
reviewer_agent: claude::reviewer-renata
wp_id: WP01
---

# WP01 review — changes requested (reviewer-renata, independent of the implementer)

Range reviewed: 37ebc756..f991ba12 (lane-a). Most of the WP checks out; two items need changing before approval, and one item blocks the review gate itself.

## What holds (checked first-hand)
- Pins committed first (b8deb0bc precedes 072545f4/bf01d585/91fa1221/f991ba12); each extractor pin carries `base_sha` and `command`.
- `.venv/bin/python tests/_support/base_capture.py --at 37ebc756… --check` exits 0, comparing bytes (note: system `python` without the project deps fails in `sync_packs.py` with `No module named 'ruamel'`; the docstring says to use the repo venv).
- Every deleted file is in deletion_set.json modules, build_evidence or removed_tests.json (0 unaccounted). All src moves are R100; the 12 moved tests are path repoints only.
- `import kernel.paths`, `kernel.hasher` work with the package absent; `find_spec("charter")` is None; `get_package_asset_root()` raises `PackageAssetRootRetiredError`; kernel imports nothing above it. `SEVERITY_ORDER`, `CHARTER_MD/YAML` values are identical to the base.
- The seven retired skills are absent from assets and listed in declared_diffs.json. No model identifiers in added lines.

## Changes requested

1. **MEDIUM — a test whose subject survives was deleted.** `tests/charter_offering/test_generic_artifact_language_bias.py` guards that Core's shipped generic artifacts carry no language-specific tool bias; its scan surfaces include `src/charter/offering/skills`, `src/charter/offering/templates` (both moved to `src/specify_cli/assets/`, so they survive) and `src/specify_cli/templates` (untouched). Its only deleted dependency is the helper `normalize_languages`. It was classified `subject_deleted` mechanically (by its import). Per the WP ("tests of surviving behaviour are triaged in WP02–WP04, not deleted here") restore it (red until triaged) and drop it from removed_tests.json, or justify in the map why the guarantee ends. Please re-check the same pattern for `tests/charter_offering/test_retired_ids_absent.py` (scans `git ls-files src` for retired ids; surviving source) and say per file which way it goes.

2. **Conditional on the coordinator's ruling — `doctor mission-type`.** Its only backend, `cli/commands/_mission_type_audit.py`, imports `charter.activation.mission_type_profiles` and `charter.missions` (both deleted), yet the command is not in removed_commands.json. By the "only backend is deleted" rule you applied to `profiles`, `agent profile` and the three `migrate` commands, it belongs in the list unless it is kept and repointed to recorded/supplied definitions in a later WP. Because removed_commands.json is frozen after T001, settle this before WP01 closes.

## Not a WP01 defect, for information
- The review gate (`agent action review`) refuses the claim: occurrence_map.yaml classifies every touched `*.yaml`/`*.toml` as `serialized_keys: do_not_change` (32 BLOCKs: deleted package YAML/schemas, `pyproject.toml`, `ruff.toml`, `.github/actions/*`, `packs/built-in.source.yaml`) and `.gitattributes`, `Makefile`, `src/charter/diagrams/*` as unclassified. These edits are in WP01's declared scope; the map needs exceptions. The map is a planning artifact (coordinator).
- LOW: `backend_module` in removed_commands.json names the Typer registration module (`migrate_cmd`, `profiles_cmd`, `doctor`), not the deleted backend; and `profiles`/`agent profile` groups have `backend_module: null`.
- LOW: `pyproject.toml` mutmut `also_copy` still lists `"src/charter/"` and the `charter.*` mypy override remains; leftovers for WP05.
- Surviving skills still name removed commands (`skills/README.md`, `spec-kitty-implement-review`, `spec-kitty-mission-review`, `spec-kitty-program-orchestrate`): for the user-facing-strings rewrite (IC-09).
