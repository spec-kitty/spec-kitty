# Stream B: current shape and interdependencies

Operation Unfinished Business, Custodian Laboratory. 13 December 2026.

**Status.** Research evidence and recommendations. Nothing here is a decision.
**Pin.** Core `origin/main` at `80cb46df` ("refactor: remove three expired re-export shims").
Wayfinder `claude/jolly-noether-nsp4d6` (shallow clone, tip only).
**Method.** One fresh-context worker. Read-only on the repository. Executable probes ran in a
scratch worktree, scratch virtual environments and two throwaway git repositories; nothing was
pushed except this file. `make sync-packs` was run first. No test suite was run and none was changed.

**Labels.** [HE] historical evidence, [O] current observation (source or static analysis),
[RV] runtime verification (a probe was executed), [I] interpretation, [H] hypothesis,
[R] recommendation. Source review is never labelled [RV].

## 1. Findings in brief

1. **No import-time cycle crosses a package boundary.** [O] The "one cycle of about 57
   subpackages" in the starting evidence appears only when modules are aggregated to
   subpackages, or when function-local imports are counted. At module granularity the knot is
   function-local: 213 modules, of which 9 are `mission_runtime` and 24 are `runtime`.
2. **`mission_runtime` has one module-level upward import, not three.** [O][RV] It is a string
   constant (`KITTY_SPECS_DIR`). With that one constant stubbed and `specify_cli` made
   unimportable, all 15 submodules import. The other 92 statements are 90 function-local and
   2 type-only.
3. **Most of those 93 upward imports fetch vocabulary and two small capabilities, not
   placement logic.** [O] By imported name: exception classes and enums, the `meta.json`
   reader, and "find the repository root" account for about 60% of the names taken from the
   four most used modules.
4. **`core.paths` is five unrelated responsibilities; only one is logical destination
   resolution.** [O] Its heaviest consumers want the `meta.json` reader (62 and 58 importing
   modules), which is record access, not path resolution.
5. **The Mission status model cannot be imported without the built-in Charter Pack on disk.**
   [RV] `specify_cli.status.models` → `mission_metadata` → `charter.activation.api` reads
   pack YAML at import. Importing `specify_cli.status` in a project opens 37 files.
6. **The PlacementSeam's answer depends on which branch the repository root checkout has
   checked out.** [RV] Same repository, Mission and arguments: `write_target(SPEC)` returned the
   Mission branch with 8 git processes in one state, and `main` with 147 git processes in the
   other, with no refusal. Whether a production command reaches the second state through the
   seam was not tested (section 6).
7. **Corrections to the starting evidence** are listed in section 9. The largest: the kernel
   wheel does build and install; 10 of its 44 submodules then fail to import.

Seen from this stream, the evidence **narrows** the entanglement hypothesis. The packages are
less cyclic than reported, the two ledgers cap growth instead of forcing coexistence, and the
upward edges concentrate on a small missing vocabulary. Whether parallel tracks exist is
stream C's question; this stream found repository-root resolution to be one candidate (section 5.3).

## 2. Packages: size, direction, consumers

[O] Sizes at the pin (Python files / lines):

| Package | Files | Lines | Imports first-party | Third-party imports |
|---|---|---|---|---|
| `kernel` | 45 | 9,325 | none | `ruamel`, `platformdirs`, `re2` |
| `charter` | 250 | 77,493 | `kernel` only | pydantic, ruamel, yaml, rich, ulid, jsonschema, packaging, charset_normalizer |
| `glossary` | 22 | 6,383 | `kernel`, `charter` (one module) | pydantic, ruamel, rich, typer, `spec_kitty_events` |
| `mission_runtime` | 16 | 7,191 | `kernel`, `specify_cli` | none directly |
| `runtime` | 34 | 17,044 | `kernel`, `charter`, `mission_runtime`, `specify_cli` | pydantic, yaml, `spec_kitty_events` |
| `specify_cli` | 1,013 | 393,533 | all five | (not surveyed) |

[O] Cross-package import statements, counted by AST over `src/` (one count per
`(module, line)`; "local" means inside a function or method; "type" means under
`if TYPE_CHECKING`):

| From → to | Module-level | Local | Type-only | Importing files |
|---|---|---|---|---|
| charter → kernel | 123 | 3 | 1 | 83 |
| glossary → kernel | 9 | 0 | 0 | 7 |
| glossary → charter | 1 | 2 | 0 | 2 |
| runtime → kernel | 24 | 1 | 0 | 14 |
| runtime → charter | 11 | 12 | 1 | 4 |
| runtime → mission_runtime | 11 | 18 | 2 | 13 |
| **runtime → specify_cli** | **49** | **75** | **7** | 18 |
| mission_runtime → kernel | 8 | 2 | 0 | 5 |
| **mission_runtime → specify_cli** | **1** | **90** | **2** | 7 |
| specify_cli → kernel | 572 | 58 | 0 | 382 |
| specify_cli → charter | 200 | 337 | 38 | 133 |
| specify_cli → glossary | 9 | 7 | 2 | 6 |
| specify_cli → runtime | 24 | 23 | 4 | 26 |
| specify_cli → mission_runtime | 150 | 198 | 36 | 206 |

No other pair has any edge. In particular `kernel` imports nothing first-party and `charter`
imports nothing first-party except `kernel`. [O]

### 2.1 Observed dependency graph

Solid arrows are module-level imports (executed at import time). Dashed arrows are
function-local. Numbers are import statements.

```mermaid
flowchart TB
  kernel["kernel<br/>primitives: clock, locks, git, paths, atomic<br/>plus some domain constants"]
  charter["charter<br/>activation + offering"]
  glossary["glossary"]
  mr["mission_runtime<br/>PlacementSeam, topology, artifact kinds"]
  rt["runtime<br/>next loop, bridge, engine"]

  subgraph cli["specify_cli"]
    consts["core.constants<br/>KITTY_SPECS_DIR"]
    paths["core.paths<br/>root anchor, meta reader,<br/>target branch, retention"]
    rpr["missions._read_path_resolver<br/>handle to directory, coord probe"]
    meta["mission_metadata<br/>meta.json model"]
    status["status<br/>event log, reducer, lanes, read door"]
    coord["coordination<br/>surface resolver, transaction, seed"]
    inv["invocation"]
    rest["cli, consolidation, lanes, workspace, ..."]
  end

  charter -->|123| kernel
  glossary -->|9| kernel
  glossary -->|1, one module| charter
  mr -->|8| kernel
  rt -->|24| kernel
  rt -->|11| charter
  rt -->|11| mr
  rt -->|49| cli
  rt -.->|75| cli

  mr -->|1: a string constant| consts
  mr -.->|31| paths
  mr -.->|19| rpr
  mr -.->|17| status
  mr -.->|9| coord
  mr -.->|14 other| rest

  rpr --> mr
  rpr --> paths
  paths --> consts
  paths -.->|2 functions| mr
  meta --> charter
  meta --> mr
  status --> meta
  status --> mr
  coord --> status
  coord --> rt
  inv -.-> charter
  inv -.-> glossary
  rest --> mr
  rest --> rt
  rest --> charter
  cli --> kernel
```

### 2.2 Cycles

[O] Strongly connected components over the import graph, four ways:

| Granularity | Edges counted | Cross-package component |
|---|---|---|
| Module, with the implicit parent-package imports Python performs | module-level only | **none** |
| Module, without parent-package edges | module-level only | none (two small ones inside `specify_cli`) |
| Module, without parent-package edges | module-level + local | one of 213: 180 `specify_cli`, 9 `mission_runtime`, 24 `runtime` |
| Subpackage (`specify_cli.<sub>` as one node) | module-level only | one of 59: `mission_runtime`, `runtime`, 57 `specify_cli` subpackages |

[I] The 59-node component is what the starting evidence reports. It is an aggregation effect:
`specify_cli.missions` imports `mission_runtime` at module level and `mission_runtime` imports
`specify_cli.core` at module level, which closes a loop between *subpackages* although no
*module* is in a loop. The meaningful cycle is the 213-module, function-local one. Inside
`specify_cli` it is concentrated in `status` (41 modules), `coordination` (19), `lanes` (18),
`consolidation` (16) and `core` (14).

[O] The 9 `mission_runtime` modules in that knot: the package root, `resolution`,
`lifecycle_phase`, `write_target_degrade`, `read_dir_degrade`, `landing`, `claim_commit`,
`owned_checkout`, `issue_matrix_partition`. The other 7 (`artifacts`, `context`, `identity`,
`checkout_identity`, `coord_remedy`, `mission_resolver_port`, `write_location`) are outside it.

### 2.3 The ledgers

[O] `tests/architectural/test_layer_rules.py` holds two allowed-exception sets,
`_MISSION_RUNTIME_ALLOWED_SPECIFY_CLI` (10 names) and `_RUNTIME_ALLOWED_SPECIFY_CLI` (22
names), capped in `_baselines.yaml`. Each entry is a first-level `specify_cli.<subpackage>`
name. Both observed sets match the ledgers name for name (compared by reading; the gate itself was not run).

[I] The ledgers bound *which subpackages* may be imported, not *how many imports* exist. A new
import of `specify_cli.core.paths` from `mission_runtime` passes every gate, because `core` is
already listed. So the ledgers do not hold the 93 or the 131 at their current size. They also
do not force any import to stay: a removed edge only has to be deleted from the set. This is
evidence against "the test framework enforces coexistence" for these two boundaries.

## 3. Independent usability: executed probes

[RV] Each row ran in a fresh interpreter on `src/` at the pin.

**Probe A: import every submodule with the packages above made unimportable** (a meta-path
finder raising `ModuleNotFoundError`):

| Package | Blocked | Result |
|---|---|---|
| `kernel` | all five others | 44 of 44 submodules import |
| `charter` | glossary, runtime, mission_runtime, specify_cli | 249 of 249 |
| `glossary` | runtime, mission_runtime, specify_cli | 21 of 21 |
| `glossary` | the same plus `charter` | 19 of 21; `drg_builder` and `chokepoint` fail at `glossary/drg_builder.py:17` |
| `mission_runtime` | `specify_cli` | **package root fails** at `mission_runtime/artifacts.py:19` |
| `mission_runtime` | `specify_cli`, except a stub module holding the constants of `core.constants` | **15 of 15** |
| `runtime` | `specify_cli` | 5 of 24 importable units; the rest fail on module-level imports of `specify_cli.core.errors`, `.status`, `.mission_metadata`, `.core.dependency_graph`, `.core.commit_recipe` |

**Probe B: the dormant kernel wheel.** `uv build --wheel` on a copy of `src/kernel` with its
own `pyproject.toml` succeeds and the wheel installs into an empty Python 3.11 environment.
34 of 44 submodules import. 10 fail: 7 need `ruamel` (`activation_ledger_store`,
`mission_runtime_shape`, `schema_utils`, `service_artifacts`, `service_hosts`, `service_pin`,
`yaml_io`), 2 need `platformdirs` (`user_dirs`, `user_dirs_legacy`), 1 needs `re2`
(`_safe_re`). The manifest declares `dependencies = []` and describes the package as
"zero-dependency"; so does the `kernel/__init__.py` docstring.

**Probe C: import footprint** (first-party modules loaded by one plain import):

| Import | Time | Loaded |
|---|---|---|
| `kernel` | 13 ms | kernel 4 |
| `charter` | 7 ms | charter 1 (lazy root) |
| `mission_runtime` | 114 ms | mission_runtime 16, kernel 19, **specify_cli 17**, plus typer and rich |
| `specify_cli.core.paths` | 99 ms | specify_cli 18, kernel 18 |
| `specify_cli.missions._read_path_resolver` | 127 ms | specify_cli 20, kernel 19, mission_runtime 16 |
| `specify_cli.invocation` | 189 ms | specify_cli 22, kernel 23 |
| `specify_cli.status` | 919 ms | specify_cli 137, **charter 170**, kernel 39, mission_runtime 16 |
| `specify_cli.coordination` | 945 ms | specify_cli 156, charter 170, kernel 40, mission_runtime 16, runtime 3 |
| `runtime.next.runtime_bridge` | 1,390 ms | specify_cli 157, charter 172, kernel 40, runtime 28, mission_runtime 16 |

**Probe D: import with the built-in pack tree absent** (a copy of `src/` with no sibling
`packs/`):

| Import | Result |
|---|---|
| `kernel`, `charter`, `charter.offering`, `glossary`, `mission_runtime` | OK |
| `specify_cli.core.paths`, `specify_cli.missions._read_path_resolver`, `specify_cli.invocation` | OK |
| `charter.activation.api` | fails `PackRootNotFound` at `charter/offering/pack_paths.py:266` |
| `specify_cli.mission_metadata`, `specify_cli.status.models`, `specify_cli.status`, `specify_cli.coordination`, `runtime.next.runtime_bridge` | fail with the same error |

**Probe E: files opened while importing `specify_cli.status`** with a project as the working
directory: 37. Three come from `specify_cli/__init__.py:33` (`load_operator_env_file()`:
`~/.spec-kitty/.kitty.env`, `<project>/.kittify/.kitty.env`, `.kittify/config.yaml`). The other
34 are built-in mission-type and step-contract YAML files, read by the module-level
`ALLOWED_MISSION_TYPES = frozenset(builtin_mission_type_id_set() | ...)` at
`charter/activation/activations.py:89`. That module's own comment records this as an accepted
carve-out (NFR-001, C-012). [O]

### 3.1 What the probes establish

| Package | Importable alone | Usable alone | What stands in the way |
|---|---|---|---|
| `kernel` | yes [RV] | yes, given three undeclared third-party packages [RV] | stale manifest and docstring |
| `charter` | yes [RV] | `charter.activation.*` needs the built-in pack tree on disk at import [RV]; behaviour beyond import not probed | pack content is an install-layout dependency, not an import one |
| `glossary` | yes without the three upper packages; 19 of 21 without `charter` [RV] | not probed beyond import | one module-level `charter.drg` import |
| `mission_runtime` | no; yes with one constant supplied [RV] | no: every resolution entry point imports `specify_cli` on first call [O][RV section 6] | 90 local imports |
| `runtime` | no [RV] | no | 49 module-level imports of 22 `specify_cli` subpackages |
| `specify_cli.invocation` | imports without the pack and without charter at module level [RV] | not probed | the least coupled unit in scope: 6 outbound units, 8 inbound [O] |

[I] Two initialisation-order facts follow from probes C to E:

- `import mission_runtime` executes `specify_cli/__init__.py`, which loads the operator
  environment files and imports typer. The "lower" package therefore triggers the top
  package's start-up side effect.
- The status vocabulary (`Lane`, `StatusEvent`) is import-coupled to charter activation through
  one call (`read_mission_type`, `mission_metadata.py:325`) and one import
  (`status/models.py:20`, for `mission_identity_fields`). Any consumer of the lane enum pays
  for about 170 charter modules and 34 YAML reads, and fails outright where the pack is missing.

## 4. Public and private access paths

[O]

- **`mission_runtime`: root-only, and it holds.** Every one of the 820 imported names from
  outside the package comes through the root; no submodule is imported from `src/` outside it.
  The most used names: `MissionArtifactKind` (191), `placement_seam` (158), `OwnedCheckout`
  (92), `ActionContextError` (65), `MissionTopology` (34), `routes_through_coordination` (25).
- **`kernel`: a toolbox with no facade.** 37 of its units have outside consumers. The largest:
  `kernel.git` (423 imported names), `kernel.clock` (264), `kernel.charter_pack_paths` (104),
  `kernel.paths` (68). Some units hold domain content instead of primitives:
  `activation_ledger_store`, `charter_pack_paths`, `pack_tiers`, `glossary_types`,
  `glossary_runner`, `mission_runtime_shape`, `service_pin`, `service_artifacts`. [I] These read
  as shared constants and record shapes placed low so that two higher packages can agree on
  them; that is a legitimate use only while they stay free of behaviour.
- **`charter`: facades exist and are used unevenly.** `charter.activation` internals receive 539
  imported names from outside the package; the `charter.offering` tree receives 38, the rest
  going through the thin facade modules (`charter.drg` 144, `charter.packs` 55, `charter.bundle`
  33, `charter.missions` 27, `charter.profiles` 26). The activation boundary baseline is 231
  rows (`_baselines.yaml`).
- **`runtime`: private by name, public in use.** `runtime.next._internal_runtime` is imported by
  `specify_cli` 35 times.
- **Private modules imported across units: 245 statements.** 140 of them are
  `specify_cli.missions._read_path_resolver`. Next: `kernel._safe_re` (14),
  `specify_cli.lanes._git` (10), `cli.commands.review._issue_matrix` (10),
  `charter.activation._drg_helpers` (8).
- **Private names imported across units: 193 (151 distinct).** The most repeated are
  `_compose_primary_feature_dir` (5) and `_canonicalize_primary_read_handle` (4), both from
  `_read_path_resolver`, and both imported by `mission_runtime`.

[I] `_read_path_resolver` is private in name only. It is imported by 86 modules in 20 units and
is the second most consumed mission-resolution module after `core.paths`.

## 5. The two hubs

### 5.1 `specify_cli.core.paths` (1,273 lines)

[O] 257 import statements in 158 modules (113 module-level, 143 local, 1 type-only); 341
imported names from outside `specify_cli.core`. Largest importers: `specify_cli.cli` (77
statements), `mission_runtime` (31), `consolidation` (21), `migration` (20), `coordination` (18).

Responsibilities, by what the code does:

| Group | Symbols (importing modules) | Class | Notes |
|---|---|---|---|
| Path-segment safety | `assert_safe_path_segment` (23), `UnsafePathSegmentError` (6), `safe_mission_slug` (1) | **unrelated**: a pure string validator | no I/O |
| Checkout and project-root discovery | `locate_project_root` (47), `get_main_repo_root` (39), `resolve_canonical_root` (9), `WorkspaceRootNotFound` (8), `get_status_read_root` (5), `is_worktree_context` (4), `is_main_repo_root` (3), `git_ceiling_dirs`, `get_project_root_override` | **physical placement**: which checkout am I anchored in | reads `.git` files and the `SPECIFY_REPO_ROOT` override; runs no git; uses the working directory in three functions |
| Mission record access | `MissionMetaReadError` (62), `load_meta_fail_closed` (58), `read_target_branch_from_meta` (9), `read_commit_to_target` (3), `CommitToTargetMetaError`, `read_retention_from_meta`, two waiver readers, `ContractsWaiver` | **storage operation**: read and decode `meta.json` fields | delegates to `specify_cli.mission_metadata.load_meta` by local import |
| Target-branch decision | `get_feature_target_branch` (14), `resolve_merge_target_branch` (5) | **logical destination resolution**: which branch is the Target | local imports of `mission_runtime` and `core.git_ops`; this is where `core.paths` joins the function-local cycle |
| Consolidation cleanup policy | `resolve_merge_retention` (5), `RetentionDecision` (2) | **unrelated**: flag-over-meta precedence | |
| Command-line guard | `require_explicit_feature` (2) | **unrelated**: lists Mission directories to build an error message | |
| A fixed report path | `lint_report_path` (1) | physical placement of a non-Mission file | |

[I] The module's name describes one of its seven groups. Its two most consumed symbols are an
exception class and a record reader for `meta.json`. The single group that is logical
destination resolution (two functions, 110 lines) is the only one that depends on
`mission_runtime`.

### 5.2 `specify_cli.missions._read_path_resolver` (2,263 lines)

[O] 140 import statements in 86 modules (30 module-level, 106 local, 4 type-only); 201 imported
names, all from outside `specify_cli.missions`. It imports `mission_runtime` and `core.paths`
at module level.

| Group | Symbols (importing modules) | Class | Notes |
|---|---|---|---|
| Refusal vocabulary | `StatusReadPathNotFound` (39), `MissionSelectorAmbiguous` (21), `BranchOnlyMission` | **unrelated to placement as code**: two exception classes and a record | the most consumed symbols in the module |
| Handle to Mission identity | `_canonicalize_handle`, `resolve_bare_modern_mission_dir_name` (2), `_canonicalize_primary_read_handle` (4), `mission_dir_aliases` (8), `_declared_mid8` | **logical resolution of identity**, not of destination | delegates to `specify_cli.context.mission_resolver`; overlaps the `MissionResolver` port in `mission_runtime` |
| Directory-name grammar | `_compose_mission_dir`, `coord_feature_dir` (6), `compose_meta_json_path` (5), `_compose_primary_feature_dir` (5) | **physical placement**: pure joins of root, `kitty-specs` and a name | no I/O |
| Coordination materialisation probe | `CoordState` (6), `probe_coord_state` (5) | **physical state probe**: is the coordination worktree present, empty, unmaterialised, deleted | existence checks |
| Per-kind read resolution | `resolve_planning_read_dir` (2), `resolve_partition_read_dir` (3), `candidate_feature_dir_for_mission` (10), `resolve_handle_to_read_path` (8), `resolve_surface_dir_or_typed_error`, `resolve_subtasks_gate_dir` (2), `resolve_feature_dir_for_mission` (3) | **logical destination plus physical placement, fused**: partition choice, then path assembly | layer L3 of the placement seam document, plus parts of L2b |
| Status-read anchoring | `canonical_status_read_root` (3), `normalized_status_read_root` | physical placement, with a `ContextVar` cache for one call | |
| Primary meta reads | `read_primary_meta` (8), `literal_primary_meta`, `literal_primary_dir_has_meta`, `stored_topology_from_meta` (3), `classify_from_meta` | **storage operation**: read `meta.json`, derive stored topology | second `meta.json` access path beside `core.paths` |
| Default-Mission topic location | `default_mission_topic_dir` (2), `coord_worktree_mission_names` (2), `branch_only_mission_metas` | physical placement plus **git reads** (`kernel.git`): scans local Mission branches | the source of the high git-process counts in section 6 |
| Lock key | `mission_write_lock_dir` (4) | **unrelated**: names the directory that keys the Mission write lock | |

### 5.3 What `mission_runtime` and `runtime` take from the hubs

[O] Imported names (a statement may import several):

| Taken by `mission_runtime` | Names | Of which |
|---|---|---|
| from `core.paths` | 38 | `get_main_repo_root` 15, `MissionMetaReadError` 9, `load_meta_fail_closed` 8, `get_feature_target_branch` 4, others 2 |
| from `_read_path_resolver` | 38 | exceptions 14, `CoordState` and its probe 7, path assembly and read resolution 16, `read_primary_meta` 1 |
| from `specify_cli.status` | 19 | `Lane` 5, exceptions 4, event and lane readers 10 |
| from `coordination.surface_resolver` | 8 | exceptions 3, branch and surface probes 5 |

[I] Of these 103 names, about 40 are exception classes or enums, 9 are the `meta.json` reader
and 15 are one repository-root function: 63 of 103, about 60%. `runtime` shows the same
pattern in its use of the hubs: of 16 names taken from the two modules, 11 are exception classes.

[O] Repository-root resolution has several named entry points with live consumers:
`core.paths.locate_project_root` (47 importing modules), `core.paths.get_main_repo_root` (39),
`task_utils.find_repo_root` (22), `kernel.git_topology.git_common_dir` (14),
`core.paths.resolve_canonical_root` (9), `charter.resolution.resolve_canonical_repo_root` (5),
`charter.activation._project_root_candidates.resolve_project_root` (5),
`core.project_resolver.locate_project_root` (5), `workspace.root_resolver` (5). [H] Some of
these answer different questions (project marker, main checkout, git common directory); the
rest may be parallel tracks. Classifying them is stream C's work.

### 5.4 Mapping to the PlacementSeam and Switchyard

[HE] Switchyard records the intended layering as: resolve placement, then perform I/O; the
router locates and is not a dispatcher; "Resolution does not confer authority."

[O] The placement seam document in Core (`docs/architecture/artifact-placement-seam.md`) names
five layers. Its L0 to L2a and L4 are in `mission_runtime`; L2b consumes `probe_coord_state`
and L3 is `resolve_planning_read_dir` and `_compose_primary_feature_dir`, both in
`_read_path_resolver`. So the seam's own documented layers span the package boundary: the
lower package owns the decision and calls upward for discovery and assembly.

| Seam projection | What it returns | Class | Observed side effects (section 6 fixtures) |
|---|---|---|---|
| `write_target(kind)` | a `CommitTarget` (a ref) | logical destination resolution | none; 8 to 255 git read processes |
| `read_dir(kind)` | a directory path | physical placement, read side | none; may return a path that does not exist |
| `write_dir(kind)` | a `WriteLocation` | physical placement, and by its docstring a storage operation: it may materialise, seed or restore a coordination worktree through `coordination.coord_seed.establish_coord_write_location` | none in the two fixtures, where the worktree already existed; the materialising arm was **not exercised** |

[I] This agrees with Switchyard's finding that the router "runs git and materialises
worktrees", and locates it: `write_dir` is the one projection that fuses placement with a
storage operation. `write_target` and `read_dir` already behave as resolution only in the
observed cells. Switchyard's count of about 40 entry points for "where does X live" was not
re-counted here.

## 6. Behaviour probe: what the PlacementSeam executes

[RV] Two throwaway repositories, built with the real CLI at the pin (`spec-kitty init`, then
`spec-kitty agent mission create`). One default Mission (`single_branch`, topic branch) and one
`lanes_with_coord` Mission. For every `MissionArtifactKind` (23) and each of the three
projections, the probe recorded the result, the `subprocess.run` calls, the functions executed
outside `mission_runtime`, and a before-and-after snapshot of refs, worktrees and `git status`.
In that full sweep the default Mission was in the switched state described below; its clean
state was measured separately for `SPEC` and `STATUS_STATE`.

**No call mutated the repository** in any of the 138 cells.

**Functions executed outside `mission_runtime`** came from these 15 `specify_cli` modules:
`context.mission_resolver`, `coordination.surface_resolver`, `coordination.coord_seed`,
`coordination.workspace`, `coordination.worktree_branch`, `core.git_ops`, `core.paths`,
`lanes.branch_naming`, `migration.backfill_topology`, `mission_metadata`,
`missions._read_path_resolver`, `missions.planning_branch_holder`, `retrospective.writer`,
`status.lifecycle` and `status.read_surface` (plus charter and status code that runs at
import). The first seam call lazily imported 170 `charter`
modules and 50 `specify_cli.status` modules.

**Git process counts and results, default Mission, clean state** (root checkout on the Mission
branch, as `mission create` leaves it):

| Call | Git processes | Result |
|---|---|---|
| `write_target(SPEC)` | 8 | `kitty/mission-probe-one-…` |
| `read_dir(SPEC)` | 1 | `<repo>/kitty-specs/probe-one-…` |
| `write_target(STATUS_STATE)` | 12 | `kitty/mission-probe-one-…` |
| `write_dir(STATUS_STATE)` | 7 | `<repo>/kitty-specs/probe-one-…` |

Six of the eight processes in the first row are the same `git worktree list`, issued from
`coordination/surface_resolver.py`; nothing memoises it within one call.

**The same Mission, with the root checkout switched to `main`** (`git stash -u`, then
`git checkout main`; the Mission directory is then absent from the working tree and no
checkout holds the Mission branch):

| Call | Git processes | Result |
|---|---|---|
| `write_target(SPEC)` | 147 | **`main`** |
| `read_dir(SPEC)` | 50 | `<repo>/kitty-specs/probe-one-…` (does not exist) |
| `write_dir(SPEC)` | 50 | the same non-existent path |
| `write_target(STATUS_STATE)` | 255 | **`main`** |
| `write_dir(STATUS_STATE)` | 196 | the same non-existent path |

[O] The `PlacementSeam` docstring states that both projections are "CWD-invariant: they derive
from `repo_root` + `mission_slug` (the stored topology, read via `meta.json`), never from the
current checkout".

[I] The working directory did not change between the two runs; the branch checked out in the
root checkout did, and the answer changed from the Mission branch to the target branch without
a refusal. Core's own guidance says a default Mission's planning lane must refuse
`PLANNING_CHECKOUT_MISSING` in that state through `planning_write_ref`. So two authorities
answer differently for the same state. This matches Switchyard's "two authorities for where
planning work lands", now with a concrete reproduction at the seam.

[H] A production command that asks the seam for a write target in that state would commit a
default Mission's primary artefact to the target branch. **Not verified**: no CLI command was
run in that state, and callers may be guarded earlier (checkout-identity gate,
`planning_write_ref`). This needs a reproduction through a real command before it is treated
as a defect.

## 7. Shared types, state and persistence

[O]

- **Shared types cross upward and downward.** `MissionArtifactKind`, `MissionTopology`,
  `CommitTarget`, `OwnedCheckout` and `ActionContextError` are defined in `mission_runtime`
  and used throughout `specify_cli`. `Lane`, `StatusReadPathNotFound`,
  `MissionSelectorAmbiguous`, `MissionMetaReadError` and the two coordination errors are
  defined in `specify_cli` and used by `mission_runtime` and `runtime`. The
  `PlacementSeam.write_dir` docstring warns that two of the errors it lets through are
  subclasses of a `specify_cli` exception and not of `ActionContextError`, so callers must
  catch both families.
- **One port exists.** `mission_runtime.mission_resolver_port.MissionResolver` is a structural
  protocol whose adapters live in `specify_cli.context.mission_resolver`. Its docstring says
  it was written this way because adding a `context` entry to the ledger was the alternative.
- **Persistence is held above the seam.** Files containing the literal `meta.json`:
  `specify_cli` 70, `mission_runtime` 3, `charter` 2, `runtime` 1, `kernel` 0.
  `status.events.jsonl`: `specify_cli` 46, `mission_runtime` 2, `runtime` 1. `status.json`:
  `specify_cli` 25, `mission_runtime` 1. `lanes.json`: `specify_cli` 8, `mission_runtime` 1.
  `meta.json` has two reader paths in the hubs alone (`core.paths.load_meta_fail_closed` and
  `_read_path_resolver.read_primary_meta`), over one pure decoder, `kernel.meta_decode`.
- **Process-level state.** `kernel` holds 12 cache or context-variable sites, `charter` 10,
  `specify_cli.core` 3, `_read_path_resolver` one `ContextVar`. Import-time state is described
  in section 3.

## 8. Environment and git assumptions

[O] Counted by text search over each tree; the environment-variable search matched literal
names only, so it under-counts where names are held in constants.

| Unit | Files importing `subprocess` | Direct `subprocess` calls | `run_git`-style calls | Working-directory reads | Home-directory reads |
|---|---|---|---|---|---|
| `kernel` | 2 | 4 | 27 | 3 | 14 |
| `charter` | 0 | 1 | 0 | 4 | 0 |
| `glossary` | 0 | 0 | 0 | 0 | 0 |
| `runtime` | 1 | 0 | 0 | 1 | 2 |
| `mission_runtime` | 3 | 6 | 2 | 0 | 0 |
| `specify_cli/status` | 1 | 1 | 6 | 1 | 1 |
| `specify_cli/coordination` | 12 | 30 | 1 | 4 | 0 |
| `specify_cli/invocation` | 3 | 5 | 0 | 1 | 0 |
| `specify_cli/core` | 11 | 31 | 2 | 15 | 8 |
| `specify_cli/missions` | 4 | 7 | 2 | 0 | 0 |
| `specify_cli/workspace` | 0 | 0 | 6 | 2 | 0 |
| `specify_cli/lanes` | 15 | 72 | 17 | 0 | 0 |

[I]

- `mission_runtime` runs git itself (6 direct calls in 3 files) and, through its local
  imports, many more (section 6). It is not a pure resolver.
- `glossary` makes no git, working-directory or home-directory assumption. Together with probe
  A this makes it the nearest to independently usable after `kernel`.
- `kernel.git` is the declared owner of git reads, yet `coordination` and `lanes` still hold
  102 direct `subprocess` calls. Switchyard counted raw git argument lists in 132 files
  outside `kernel.git`; this table does not contradict it.
- Layout assumptions (`kitty-specs`, `.kittify`, `.worktrees`) are constants in
  `specify_cli.core.constants`; the only module-level upward import of `mission_runtime` is
  one of them.

## 9. Reconciliation with the starting evidence

| Claim in the Evolutionary Bridge synthesis | This stream | Basis |
|---|---|---|
| `mission_runtime`: 93 upward imports, 90 deferred, 3 module-level | 93 statements confirmed; **1 module-level, 90 local, 2 type-only** | [O], and probe A [RV] |
| `runtime`: 131 upward imports | confirmed: 49 module-level, 75 local, 7 type-only. The parenthesis "the bare root imports, submodules do not" could not be matched to anything observed | [O] |
| One import cycle of `mission_runtime`, `runtime` and about 57 subpackages | true only at subpackage granularity (59 nodes); no import-time cycle at module granularity | [O] |
| `_read_path_resolver` 201 external imports; `core.paths` 341 | both figures are imported-name counts and are confirmed as such; as statements they are 140 in 86 modules and 257 in 158 modules | [O] |
| "Kernel's wheel would not install" | **it builds and installs**; 10 of 44 submodules fail to import for three undeclared packages | [RV] |
| `mission_runtime`: all inbound imports through the root | confirmed for `src/` | [O] |
| kernel: no encapsulation, 40 submodules reached | 37 units have outside consumers; kernel has no facade to encapsulate behind | [O] |
| kernel and charter are extractable | kernel: yes with three declared dependencies. charter: importable alone, but `charter.activation.api` needs the built-in pack tree on disk at import | [RV] |
| "Upward edges are ledgered exceptions" | confirmed, with the qualification that the ledgers cap subpackage names, not edges | [O] |
| Synthesis section 5 step 7: moving `_read_path_resolver` and a `core.paths` subset down "removes most of the 93 edges" | not supported as stated. The 93 go to 17 modules in 10 subpackages; the two hubs account for 52 statements. Moving them would carry their own upward imports of `coordination`, `lanes`, `context`, `status` and `mission_metadata` down with them | [O] |

[I] On Switchyard (pinned two days earlier at `7b376ae019`): its count of 93 is confirmed as a
statement count at this pin; its finding that the seam runs git is confirmed and quantified;
its finding of two authorities for planning-work placement gains a reproduction (section 6).
Nothing here contradicts it. Hidden Treasure, Untangled Kitty and Independent Lives were
searched for the two hub names only (`hidden-treasure/existing-capabilities-core.md` and two
Independent Lives pages mention them); they were **not** reconciled claim by claim.

### 9.1 Relation to stream A

[HE, from stream A] Epic #1666's domain model of June 2026 names a "Shared Kernel code module"
made of `core/paths.py`, `workspace/root_resolver.py`, `mission_metadata` and
`missions/_read_path_resolver.py`, with `mission_runtime` sitting on top of it. Stream A asks
this stream to establish whether those four are one thing.

[O][RV] They are not, and they do not sit below `mission_runtime` today:

- `_read_path_resolver` imports `mission_runtime` at module level, and `mission_metadata`
  imports both `mission_runtime` (`resolve_mid8`) and `charter.activation.api` at module level.
  Two of the four are therefore above `mission_runtime` at import time, and one of them is
  above `charter` and needs the built-in pack on disk (probe D).
- `core.paths` holds seven groups of which one is destination resolution (section 5.1);
  `_read_path_resolver` holds nine (section 5.2).
- Only `core.paths` and `core.constants` are below `mission_runtime` at import time (probe C:
  no `mission_runtime` module is loaded by `import specify_cli.core.paths`).

[I] So "the Shared Kernel moves down" describes a set of abstractions (section 10), not these
four files. Moving the files would move `charter` activation and `mission_runtime` itself into
the dependency closure of whatever they were moved beneath.

## 10. Abstractions the evidence recovers

These are named from what consumers actually import (section 5.3), not from module names. Each
is something the lower packages already depend on and have no owner for below them.

1. **A Mission record reader.** [O] `load_meta_fail_closed` and `MissionMetaReadError` are the
   most consumed symbols of `core.paths` and the second and third most used by `mission_runtime`.
   The pure decoder already sits in `kernel.meta_decode`. [I] What is missing is one owner of
   "read this Mission's record or raise this error" that both sides can name.
2. **A checkout anchor.** [O] `get_main_repo_root` is the single most used upward symbol in
   `mission_runtime` (15 names) and runs no git. The kernel already owns `git_anchor`,
   `ancestor_walk` and `git_topology`. [I] The anchor is a physical-placement primitive that the
   seam needs and the top package happens to hold.
3. **A resolution refusal vocabulary.** [O] `StatusReadPathNotFound`,
   `MissionSelectorAmbiguous`, `CoordinationBranchDeleted`,
   `CoordinationWorktreeUnmaterialized` and `ActionContextError` are what callers of the seam
   must catch; four of the five are defined above it. [I] This is why a reader "cannot tell a
   cannot-resolve refusal from a policy refusal" (Switchyard): the refusals have no single home.
4. **A Mission directory grammar.** [O] The pure joins (`_compose_mission_dir`,
   `coord_feature_dir`, `_compose_primary_feature_dir`) and `lanes.branch_naming` form one
   naming grammar; `resolve_mid8` was already moved to `mission_runtime.identity` for this reason.
5. **A coordination materialisation probe.** [O] `CoordState` and `probe_coord_state` are a
   physical state reading that layer L2b of the seam depends on.
6. **The base-location constants.** [O] One string is the whole import-time dependency of
   `mission_runtime` on `specify_cli`.
7. **The status vocabulary.** [O] `Lane` is used by both runtime packages and is import-coupled
   to charter activation (section 3.1).

[I] None of these requires moving a module. Each is a small set of types or one function with
a clear input and output. Relocating `_read_path_resolver` or `core.paths` whole would move
their unrelated groups and their own upward imports as well, and would fix the direction of the
arrows without separating logical destination resolution from physical placement and storage.

## 11. Recommendations

All are [R]. None was implemented; this stream changed no code. Structural items need the
Captain's release-allocation decision before they touch the rc9 candidate.

**Corrections of wrong descriptions** (within the dispatch's housekeeping scope; low risk):

- Correct or retire `src/kernel/pyproject.toml` and the "zero-dependency" wording in it and in
  `kernel/__init__.py`. Three third-party packages are imported. Evidence: probe B.
- Where Core's guidance states the enforced chain as
  `kernel <- charter <- {glossary, runtime, mission_runtime} <- specify_cli`, say that the last
  step holds only up to the two ledgers, and that both runtime packages import `specify_cli`.
  Evidence: sections 2 and 3.
- Correct the `PlacementSeam` docstring's "never from the current checkout", or resolve the
  behaviour it contradicts. Evidence: section 6.

**Checks to make before any change:**

- Reproduce the section 6 divergence through a real CLI command on a default Mission whose
  branch no checkout holds. If a write reaches the target branch, it is an integrity item and
  belongs with the Legacy dispatcher, not with this operation.
- Ask stream C to classify the nine repository-root entry points (section 5.3) and the two
  `meta.json` reader paths (section 7).
- Ask stream D whether any test pins the hub module paths (patches on `core.paths` or
  `_read_path_resolver` by dotted name). This stream did not inspect tests.

**Smallest structural increments, if the Captain wants any:**

1. Give the base-location constant an owner below `mission_runtime`, with
   `specify_cli.core.constants` re-exporting it. Preserved: every existing import. Removed:
   the only import-time upward edge, and the execution of `specify_cli/__init__.py` (operator
   environment loading, typer) on `import mission_runtime`. Evidence: probe A, stubbed run.
   This is the definition site only; it is narrower than Switchyard SO-2, which Phase II
   declined because it touches 57 literals.
2. Give the refusal vocabulary (item 3 above) one home that both the seam and its callers can
   import. Preserved: class identity and inheritance, so every `except` clause still matches.
   Removed: about a third of the upward names. Evidence: section 5.3.
3. Memoise the worktree listing within one seam call. Preserved: results. Removed: five of
   eight git processes on the common path. Evidence: section 6. This is a performance
   observation and may be declined as out of scope.

**Not recommended:**

- Moving `_read_path_resolver` or `core.paths` wholesale (section 9, last row; section 10).
- Converting the remaining module-level imports to function-local ones to satisfy a count. The
  90 local imports in `mission_runtime` already show what that produces: a package that
  imports cleanly and cannot run.
- Tightening the ledgers to count edges. No evidence shows growth; a new gate would add
  enforcement for an expectation nobody has breached.

## 12. Limits

- **Static census.** AST only. Dynamic imports (`importlib.import_module` with computed names)
  are not seen. A `try`/`except ImportError` at module level counts as module-level.
- **Behaviour probes cover two Mission states and one divergence.** `coord`, `lanes`, landed
  Missions, owned checkouts and the materialising arm of `write_dir` were not exercised.
- **Usability beyond import was not probed** for `charter`, `glossary` and `invocation`.
- **`specify_cli` status, coordination, invocation, workspace and lanes** are characterised by
  size, degree, import footprint and git usage only. Their internal responsibilities were not
  read in depth.
- **Tests were not inspected**; nothing here says what the suite pins.
- **Environment-variable inventory is incomplete** (literal names only).
- **One platform.** Linux, Python 3.11 for probes. No Windows observation.
- **Prior research** was reconciled against Switchyard and the Evolutionary Bridge synthesis
  only; see section 9.
- **No independent review.** One worker produced the census, ran the probes and wrote this
  record.

## 13. Reproduction notes

All probes ran against a worktree of `origin/main` at `80cb46df`, with the environment built
by `make sync-packs` in that worktree.

- **Import census.** Walk every `.py` under the six packages in `src/`; resolve each `import`
  and `from … import` (including relative ones) to the longest matching module; class it as
  type-only when under `if TYPE_CHECKING`, local when inside a function or lambda, otherwise
  module-level. Statement counts are unique `(importing module, line)` pairs.
- **Probe A.** Insert a `MetaPathFinder` whose `find_spec` raises `ModuleNotFoundError` for the
  blocked top-level names, then `pkgutil.walk_packages` and import each submodule. The stubbed
  run pre-seeds `sys.modules` with empty `specify_cli` and `specify_cli.core` packages and a
  `specify_cli.core.constants` module carrying the real upper-case constants.
- **Probe B.** Copy `src/kernel` to an empty directory, `uv build --wheel`, install the wheel
  into a new `uv venv --python 3.11`, import each submodule with `python -I`.
- **Probe D.** Copy `src/` alone to an empty directory (no sibling `packs/`) and import with
  the worktree's interpreter.
- **Probe E.** Wrap `io.open` and `pathlib.Path.open`, change into a project created by
  `spec-kitty init`, import `specify_cli.status`, and attribute each YAML, JSON or env file to
  the nearest `<module>` frame.
- **Section 6.** `git init`, one commit, `spec-kitty init . --ai claude --non-interactive`,
  `spec-kitty agent mission create probe-one --json`; for the second fixture also
  `spec-kitty agent mission create probe-two --topology lanes_with_coord --json`. Then call
  `mission_runtime.placement_seam(repo, slug)` and its three methods for each kind, with
  `subprocess.run` wrapped to count calls and `sys.setprofile` recording functions whose file
  is under `src/` and outside `mission_runtime`. The state change is `git stash -u` followed by
  `git checkout main` in the root checkout, restored afterwards.
