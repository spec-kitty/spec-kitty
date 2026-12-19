---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: core-consumes-only-01MA3P9W
mission_id: 01MA3P9WBX76V126GXP3PZ0XTM
generated_at: '2026-12-19T07:33:34.698461+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/spec.md
    sha256: b74606e871e6914093e8ee805b530616a9ca3d8d1d02b0aadffe6b75e69c9899
  plan.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/plan.md
    sha256: 468d5be0735d51cc18e46a16a768f8040e900599ec68f366ddf2b9c1a6cd91e7
  tasks.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/tasks.md
    sha256: 297cb6516a6581a5654d6ac835144457001c332254af5a5cbed754ef3a739a1a
  charter:
    path: .kittify/charter/charter.yaml
    sha256: d58f748015232674f41d64801e4e0f05f4b91771ac76b50a608eab48d6a42996
verdict: ready
issue_counts:
  medium: 0
  critical: 0
  high: 0
  low: 0
  info: 0
findings: []
---

## Specification Analysis Report (v9, recorded gate)

Analysis v8 (incremental over the planning commits after v7; verdict ready: 0 critical, 0 high, 4 medium, 5 low), plus the coordinator's follow-up commit, which resolved all nine findings. Every edit was applied with a check that the target text existed; finalize-tasks passed afterwards.

| v8 ID | Severity then | Resolution |
|---|---|---|
| I1 | medium | WP08 T046 and its round-5 note now present Core's step consultation as one complementary route (Operator qualification 2026-12-19) |
| I2 | medium | plan.md chain, structure and IC-03 and WP05's landscape drop `glossary` (retired by WP03, Operator round 7) |
| I3 | medium | Contract, WP05 (b) and remediation, and WP01 all state `base − (removed ∪ post-T001) + added`; contract Removed list names `glossary` |
| I4 | medium | WP10: if #8366 is still open, keep the companion in lock-step at 4.0.0 and run its version-lock test; if landed, rebase and touch nothing |
| U1 | low | `.kittify/glossaries/` added to the fixed incumbent-path list (spec and data-model): it follows the Operator's round-4 notice ruling (report incumbent governance paths no longer consumed) |
| L1 | low | WP11 takes removed commands from both pinned files |
| L2 | low | WP03 corrects the `SPEC_KITTY_RETROSPECTIVE` deprecation warning |
| L3 | low | WP03 names the glossary importers, CI registry rows, per-file entries and gates; DoD item added |
| L4 | low | spec names charter#810; issue-matrix rows recorded for #164, #427, #810, #4759, #4931 |

## Next Actions

WP02 review cycle 2 rework may proceed. Re-run analysis when spec, plan, tasks or the charter change.

## Appendix: analysis v8 body


## Specification Analysis Report (v8, incremental after v7)

Mission `core-consumes-only-01MA3P9W`, coordination worktree at `263fd048`. This is an incremental pass, limited to what these commits could break:
- `c9331b15` (qualification: complementary routes);
- `d6c1c811` (Charter start deferred, not foreclosed);
- `0f0c5790` and `6dba287b` (round-7 rulings; WP03, WP05 and WP11 notes; lanes.json);
- `44e293f3` and `3db4140a` (WP10 drops the companion edits and the version-lock test);
- `263fd048` (WP04 note on migrate's global-home comparison).

Operator rulings in spec "Decisions recorded" are not raised as violations. The analysis was read-only, and nothing was recorded.

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| I1 | Inconsistency | MEDIUM | tasks/WP08…:141 (T046), :162 (round-5 note) vs :165 and spec.md:352 | T046 and the binding round-5 note still say `analyze` gets governance "only through" T043. The qualification corrects exactly this wording, and spec.md:352 says it "corrects earlier wording". Spec.md:342 and :346 are superseded Decisions entries and are acceptable as records. The WP08 lines are live instructions, and an implementer following T046 could write step guidance that presents Core's consultation as the only route | Reword both lines to "Core delivers governance to `analyze` through T043's consultation (not the exclusive route; see the complementary-routes note)". Keep the no-provider line scoped to Core |
| I2 | Inconsistency | MEDIUM | plan.md:54 (chain `kernel <- {glossary, runtime, mission_runtime} <- specify_cli`), plan.md:103 ("glossary/ loses the DRG bridge"), plan.md:162 (IC-03 `glossary/drg_builder.py`, `entity_pages.py`); tasks/WP05…:95 (landscape names `glossary`) vs spec.md:357, tasks/WP03…:117 | Round 7 removes `src/glossary`, and WP03 updates `pyproject.toml` and the `conftest.py` landscape. WP05 (after WP03) still tells its implementer to set the landscape with `glossary` in it, and the plan's gate-discipline row and inventory keep the package | Change WP05:95 and plan.md:54 to `kernel <- {runtime, mission_runtime} <- specify_cli`. Mark plan.md:103 and IC-03's glossary entries as deleted (round 7, WP03) |
| I3 | Inconsistency | MEDIUM | contracts/cli-surface.md:29 and Removed list; tasks/WP05…:105 ("minus `removed_commands.json` exactly"), :121; tasks/WP01…:126 vs WP05:133, WP03:117 | Four places still state `tree == base − removed + added` over `removed_commands.json` alone. WP01:126 says a later drop not in that file fails WP05's check, which is no longer true for the glossary. The contract's Removed list has no `glossary` entry, and its catch-all ("named in the pinned file") does not reach the post-T001 file | Write the union rule once in the contract, with `glossary` and its ruling under Removed. Point WP05:105/:121 and WP01:126 at it, or mark them superseded by WP05:133 |
| I4 | Underspecification | MEDIUM | tasks/WP10…:134, :139, :148; `pyproject.toml:119` (`services = ["spec-kitty-services==4.0.0rc10"]`) and `packages/spec-kitty-services/pyproject.toml:14` on `feat/core-consumes-only`; `tests/cross_cutting/packaging/test_companion_version_lock.py` (present) | If #8366 is still open when WP10 starts, WP10 "leaves the companion untouched". Setting the root to 4.0.0 then breaks the extra-pin and companion version equality that the lock test asserts. WP10's test list no longer runs that test, so the red would first appear in CI. #8366's state could not be checked: GitHub access is not enabled in this session | Make #8366 being on the target branch a precondition for claiming WP10. Otherwise keep the companion bump, and the lock test, as the fallback |
| U1 | Underspecification | LOW | spec.md Domain Language "Incumbent governance paths" ("exactly these"), data-model.md:43; spec.md:357 | Round 7 classes glossary as governance and deletes its pipeline, but the project glossary files it read (`.kittify/glossaries/`) are not in the fixed list. `upgrade` therefore gives no notice that they are no longer consumed | Ask the Operator whether `.kittify/glossaries/` joins the fixed list (FR-008, WP10 T044) or stays covered only by WP11's stated loss. Do not extend the list without a ruling |
| L1 | Coverage | LOW | tasks/WP11…:90, :108, :116 | The changelog/how-to lists come "from `removed_commands.json`" only. The glossary group appears only in the round-7 bullet | Say "from `removed_commands.json` and `removed_commands_post_t001.json`" |
| L2 | Inconsistency | LOW | lane-a `src/specify_cli/retrospective/policy.py` (`resolve_policy`, SPEC_KITTY_RETROSPECTIVE branch), `retrospective/deprecation.py:64`; spec.md:356 | The env var is observed and its deprecation warning names `retrospective.enabled` as the replacement, a key Core no longer reads. WP11's stated loss covers the config key but not this warning or the env var | Have the WP02 reviewer or WP11 drop or reword the replacement hint, and add the env var to the stated loss |
| L3 | Underspecification | LOW | tasks/WP03…:117, DoD :119–124; lane-a importers `invocation/executor.py`, `invocation/writer.py`, `state/retention.py`, `template/renderer.py`, `kernel/__init__.py` (docs); `.github/ci-module-registry.yml:540–547, 702, 1486–1487`; `pyproject.toml:459–470, 560, 749+` | The note names `dispatch.py` only. The other importers and gate rows are not named, but the phase-1 codebase-wide scope covers them, so there is no ownership violation. The DoD has no glossary-absent or post-T001 item | Add "every `glossary`/`glossary_runner` importer, the ci-module-registry rows and the glossary architectural gates" to the note, and a DoD line: the package is absent, and the post-T001 file lists `glossary` with its ruling |
| L4 | Traceability | LOW | spec.md:355; issue-matrix.json | The issue matrix holds #74, #83, #452, #4998, #8316, #8317, #8333, #8334 and charter#452. The new referrals and decisions are not tracked | Name charter#810 in spec.md:355. Add rows for open-packs#427, charter#810, open-packs#164 and #8366 |

### Checked and consistent

- **lanes.json:** each lane's `write_scope` equals the union of its WPs' `owned_files`. Lane-a holds WP01–WP10 and lane-b holds WP11; there is no missing or extra entry. `6dba287b` added only a collapse tag, and `44e293f3` removed `packages/spec-kitty-services/pyproject.toml` in step with WP10's `owned_files`.
- **Post-T001 file ownership:**
  - WP03 has it in `create_intent`, under its own `tests/**`;
  - WP05 reads it under its own `tests/architectural/**`;
  - both WPs are in lane-a, and WP05 depends on WP04, which depends on WP03, so creation precedes reading.
- **WP03 out-of-map edits:** WP03 edits `pyproject.toml` (WP10), `tests/architectural/conftest.py` (WP05) and `src/kernel/glossary_runner.py`. The phase-1 "codebase-wide" rule (`scope: codebase-wide`) permits these edits; they are not ownership violations.
- **Requirement refs:** every ref in WP frontmatter (FR-001–FR-020, NFR-001–004, SC-001–006, C-003) resolves in spec.md.
- **`d6c1c811`:** consistent. WP08's launch-residue note now matches spec.md:353. Spec.md:346 ("never launches") is a recorded Decision explicitly narrowed by :353.
- **Round-7 behaviour on lane-a:**
  - research names templates the definition does not supply: `0d811401`;
  - `resolve_policy` no longer reads `.kittify/config.yaml`: `14bb05b3`.
  
  Both are implemented in WP02 code. Only the hint in L2 remains.
- **`c9331b15` in WP09 and WP11:** the WP09 scan check is attached to T036, a WP09 subtask. The three routes in WP11 match the spec bullet. No "only through" remains in the contract, data-model, quickstart or tasks.md.
- **`263fd048`:** a decide-with-evidence note in WP04. It conflicts with nothing and escalates the ownership question instead of choosing.

### Coverage Summary (delta)

| Requirement Key | Has Task? | Task IDs | Notes |
|---|---|---|---|
| Qualification: complementary routes | yes | WP08 (:165), WP09 (T036 scan), WP11 | I1 |
| Deferred Charter start | yes | WP08 (launch residue) | consistent |
| Round 7: recorded definition supplies what the pack links | yes | WP02 (0d811401), WP11 | L4 |
| Round 7: retrospective opt-out dropped | yes | WP02 (14bb05b3), WP11 | L2 |
| Round 7: glossary retired | yes | WP03, WP05 (post-T001 rule), WP11 | I2, I3, U1, L1, L3 |
| Companion retired (#8366) | yes | WP10 | I4 |
| FR-001–FR-020, NFR-001–004, SC-001–006 | yes | unchanged from v7 | |

**Charter alignment issues:** none new.

**Unmapped tasks:** none.

**Metrics:**
- Requirements: 30 (20 FR, 4 NFR, 6 SC).
- Work: 11 WPs and 46 subtasks.
- Coverage: 100%.
- Ambiguity: 0. Duplication: 0.
- Critical: 0. High: 0.

## Next Actions

- **Gate:** the verdict is **ready** (0 critical, 0 high, 4 medium, 5 low). Nothing blocks the next claim.
- **Before WP03 is claimed:** fix I2's WP05:95 line and I3's tree-rule statements, or at least the contract and WP01:126, so WP03 and WP05 read one rule.
- **Before WP08 is claimed:** fix I1.
- **Before WP10 is claimed:** settle I4.
- **Whenever convenient:** U1 (an Operator question), then L1–L4.
