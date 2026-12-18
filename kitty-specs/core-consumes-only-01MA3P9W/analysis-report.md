---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: core-consumes-only-01MA3P9W
mission_id: 01MA3P9WBX76V126GXP3PZ0XTM
generated_at: '2026-12-18T08:15:50.796990+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/spec.md
    sha256: ffbd28039b9f9b7727498811342d30766af8322360cf591f81e5f24469557962
  plan.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/plan.md
    sha256: cf07f02bc5dec96fdd5f3b6baeae7c662da1b58eab10a9187eb71b32da381cdc
  tasks.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/tasks.md
    sha256: f72b9af559faa464fd42ccf7546a2bde966ed3f5ae6608db4508bb61e58ede0a
  charter:
    path: .kittify/charter/charter.yaml
    sha256: d58f748015232674f41d64801e4e0f05f4b91771ac76b50a608eab48d6a42996
verdict: ready
issue_counts:
  critical: 0
  medium: 0
  low: 0
  high: 0
  info: 0
findings: []
---

## Specification Analysis Report (v4, recorded gate)

This is analysis v3 of the current planning artifacts, plus the follow-up commit `8e690f14` that resolved all seven v3 findings. The coordinator verified each resolution first-hand: grep for stale refusal wording and the old migration module name (none left), and the WP05 T022(c), data-model fixed-list and WP10 T044 text read back.

| v3 ID | Severity then | Resolution in 8e690f14 |
|---|---|---|
| C1 | medium | WP05 T022(c) covers every incumbent governance path of the fixed list, across `next`, `charter context` and `agent action implement`; control on the recorded `base_sha` |
| A2 | medium | Fixed list defined in spec Domain Language and data-model.md (eight paths, existence only); an org pack in config is excluded because finding it needs reading content |
| I1 | medium | occurrence_map.yaml no longer says FR-008 detects and refuses |
| I2 | medium | Consolidated migration module renamed `m_4_0_0_remove_pack_rendered_commands.py` before anything ships |
| L1 | low | meta.json purpose, WP10 title and objectives (T044), research.md cites open-kitty/wayfinder#83 |
| L2 | low | "authored governance" replaced by "incumbent governance paths" in operative text (Decisions history unchanged) |
| L3 | low | T044's base revision named (the WP05-approved tip, by SHA in the WP history) |

Earlier rounds: v1 (21 findings) and v2 (18) are dispositioned in `research/post-spec-squad.md` §6–§7. Operator rulings (ATDD waiver, 4.0.0 bump, seven skills retired, FR-008 informational notice, on_unavailable, installer) are recorded in spec "Decisions recorded".

## Next Actions

Proceed to implement WP01. Re-run analysis if spec, plan, tasks or the charter change.

## Appendix: analysis v3 body (as analysed before 8e690f14)


## Specification Analysis Report (v3, implement gate)

Mission `core-consumes-only-01MA3P9W`, coordination worktree at `51343039` ("Retire FR-008's refusal in favour of an upgrade notice; apply analyze v2"), following `b5902c63` (the tasks and WP edits, with finalize re-run). This run is read-only and nothing was persisted. The step-7 recording is left to the caller.

**Recorded operator rulings, not violations:**
- the ATDD-First waiver;
- the 4.0.0 bump (overriding "no version numbers");
- the retirement of the seven skills;
- FR-008 reshaped to an informational upgrade notice (round 4);
- the `on_unavailable` ruling (absent equals refuse for operations that need the provider's input; wayfinder#83);
- the installer ruling (provisioning belongs to Charter).

The phase-1 red tree is by design and is not raised.

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| C1 | Coverage | MEDIUM | spec.md:237 (FR-001 third check), 296 (SC-004), 138 (US4 AS2); WP05 T022(c) (`tasks/WP05-qualify-the-cut.md`:106); WP08 refs SC-004 but has no such test | T022(c) was written when the markers (`charter.md`, `interview/`, `charter-packs/`, org pack, non-seed `activation.yaml`) triggered a refusal, so it deliberately excluded them. With the refusal retired, FR-001 promises "a project holding incumbent governance paths … produces the same work-command output". No task asserts that for the listed paths, and no task asserts SC-004's "files untouched" | Extend T022(c), or add to WP08, a fixture holding each path in the FR-008 list with a sentinel. Assert that the `next` / `charter context` / `implement` output equals the no-path control, that the sentinel is absent, and that every file is byte-identical afterwards. Drop the "marker"/"byte-equal init seed" framing |
| A2 | Ambiguity | MEDIUM | spec.md:49 (Domain Language), 244 (FR-008); data-model.md:41-49; WP10 T044 | Problems with the list: (1) "an org pack registered in `.kittify/config.yaml`" is a key in Core's config, not a path, so "existence only, content never read" cannot hold for it as written; (2) "synthesis-manifest.yaml and its synthesized output" does not name the output paths (e.g. `governance.yaml`, `directives.yaml`, `references.yaml`), and data-model.md omits the clause; (3) T044's "lists exactly the existing paths" therefore has no fixed expected set | Enumerate the concrete paths in one place (data-model.md) and have spec and WP10 point to it. State whether checking for the presence of the org-pack key in Core's own config counts as existence (it reads Core's config, not governance content); if it does not, drop the entry |
| I1 | Inconsistency | MEDIUM | occurrence_map.yaml:26-28, 54-56 | The bulk-edit classification still describes FR-008 as detect-and-refuse. Every WP prompt sends implementers to this file, so it gives guidance that contradicts WP08's "no incumbent detection" DoD | Reword: "serialized keys are never rewritten; incumbent governance paths are only reported by `upgrade` (FR-008)", and "holds the provider pointer and the incumbent paths FR-008 reports" |
| I2 | Terminology | MEDIUM | WP10 `create_intent` / `owned_files` (`src/specify_cli/upgrade/migrations/m_4_0_0_retire_incumbent_governance.py`); WP10 T039 | The name describes the retired FR-008 premise. Once shipped, the id is permanent in every ledger (C-006) | Rename before WP10 starts, e.g. `m_4_0_0_remove_retired_command_copies.py`, or leave the name to the census result. Update `create_intent`, `owned_files` and the order-manifest note together, then re-run finalize |
| L1 | Inconsistency | LOW | meta.json `purpose_tldr`; tasks.md:162 and the WP08 filename; WP10 title, Objectives and tasks.md:188-192; research.md:117 | Descriptive leftovers from the first and pre-round-4 versions | Update `purpose_tldr` through the CLI if it is editable, otherwise note it as historical. Mention T044/FR-008 in WP10's goal. Point research.md to wayfinder#83. The WP08 slug may stay as is, noted as historical |
| L2 | Terminology | LOW | spec.md:105, 113, 119, 242, 303; research.md:37; WP04:72, 114, 132; tasks.md:105 | The concept was renamed in Domain Language but not everywhere it is used | Replace with "incumbent governance paths" (FR-006, US3, Assumptions, WP04 T019) |
| L3 | Charter (waiver condition) | LOW | spec.md:244 (FR-008 no-op column); WP10 T044 tests | The waiver keeps the condition that each named evidence check "names the revision it counts as 'base'". WP07 and WP08 do; WP10 does not | Add to WP10: "base = the WP05-approved tip of `feat/core-consumes-only`, recorded by SHA" |

### Disposition of the 18 v2 findings

| v2 | Status | Evidence |
|----|--------|----------|
| D1 | **Resolved** | FR-008 rewritten as the upgrade notice (spec US4, FR-008, Decisions with reasoning); T030/T031 removed from WP08 and tasks.md; T044 added to WP10; contract, quickstart, data-model and plan IC-04 updated; WP11 documents the route. Edge case 5 and WP10's "ordering" now agree (notice plus in-flight stop). Residual leftovers: I1, I2, L1, L2 |
| U1 | Resolved | WP08 owns `prompt_builder.py`, `runtime_bridge.py`, `runtime_bridge_engine.py` and `mission_creation.py`; all exist |
| U3 | Resolved | WP07 `owned_files` name concrete paths, all verified to exist; readers in WP06/WP08 files are declared out-of-map |
| N1 | Resolved (WP07, WP08); residual L3 | Base = the WP05-approved tip, by SHA; T043 and the FR-014 inverse case require the behavioural failure reason |
| N2 | Resolved | WP10 owns the services pin, the companion `pyproject.toml` and `uv.lock`; its DoD adds the lock agreement |
| F3 | Resolved | spec.md:239 |
| F4 | Resolved | contracts/cli-surface.md:28-34 |
| F6 | Resolved | plan.md:40 |
| F7 | Resolved | spec.md:243 |
| A1 | Resolved | WP08 T032 last bullet |
| T1 | Resolved | post-spec-squad.md:131 "per-Mission tests" |
| CH4 | Resolved | WP01 remediation "Kernel module rules" |
| CH5 | Resolved | spec.md:262 states the path is atypical |
| CH6 | Resolved | "Tests to run" present in WP06–WP11 |
| N3 | Resolved | lanes.json `computed_at` 08:10:26 belongs to `b5902c63`; lane-a's write_scope includes `.gitattributes`, the new WP08/WP10 files and `uv.lock`; `51343039` changed no WP |
| N4 | Resolved | plan.md:55, 60, 62, 115 cite the rulings; §6 row corrected |
| N5 | Resolved | spec.md:254 |
| N6 | Resolved | `{path, option?, wp}` shape; WP06 and WP10 append; WP06, WP07, WP09 and WP10 re-run T022(b) |

**Leftover sweep (grep of the Mission directory for `INCUMBENT_GOVERNANCE_PRESENT`, refusal-on-incumbent wording, `init_seeds`, T030/T031, "proceed with the gap"):** nothing remains in spec, plan, tasks, contracts, data-model, quickstart or WP prompts, except:
- the stale lines in I1, L1 and L2;
- the "marker" framing in WP05 T022(c) (C1);
- historical rows in research/post-spec-squad.md §5/§6 and spec Decisions, which are marked superseded and are correct as history;
- acceptance-matrix.json, whose FR-008 row is a generic placeholder ("Verify FR-008 is satisfied") and is not stale.

**requirement_refs against spec ids:** every ref resolves to a spec id, and every FR, NFR and SC id is referenced by at least one WP:

| Ids | WPs |
|-----|-----|
| FR-001 | WP01, WP05 |
| FR-002 | WP01, WP05 |
| FR-003 | WP02 |
| FR-004, FR-005 | WP06 |
| FR-006 | WP04, WP10 |
| FR-007 | WP04 |
| FR-008, FR-009, FR-010 | WP10 |
| FR-011 | WP09, WP10 |
| FR-012 | WP08 |
| FR-013, FR-014 | WP07 |
| FR-015 | WP03 |
| FR-016 | WP03, WP07 |
| FR-017 | WP08 |
| FR-018 | WP01 |
| FR-019 | WP04 |
| NFR-001, NFR-004 | WP05 |
| NFR-002 | WP08 |
| NFR-003 | WP06, WP07, WP08, WP10 |
| SC-001 … SC-006 | WP05, WP06, WP04, WP08, WP09, WP10 respectively |
| C-003 | WP11 |

FR-008 has left WP08 and joined WP10, matching T044.

**Coverage Summary Table:**

| Requirement Key | Has Task? | Task IDs | Notes |
|-----------------|-----------|----------|-------|
| FR-001 delete-incumbent-capabilities | Yes (partial) | WP01 T001/T003; WP05 T022 | third check uncovered for the listed paths (C1) |
| FR-002 build-without-machinery | Yes | WP01 T004; WP05 T023 | |
| FR-003 recorded-definition-only-input | Yes | WP02 T006/T010; WP05 T022(c) | |
| FR-004 explicit-supply | Yes | WP06 T024–T026 | |
| FR-005 duplicate-supply-refused | Yes | WP06 T025/T026 | |
| FR-006 upgrade-survives-retirement | Yes | WP04 T015/T016/T019; WP10 T039 | I2, L2 |
| FR-007 retired-in-audit-trail | Yes | WP04 T017/T019 | |
| FR-008 upgrade-reports-incumbent-paths | Yes | WP10 T044 | A2, L3 |
| FR-009 upgrade-stops-on-in-flight | Yes | WP10 T037 | |
| FR-010 salvage-late-definition | Yes | WP10 T038 | |
| FR-011 core-command-shells | Yes | WP09 T034–T036; WP10 T039 | |
| FR-012 thin-guidance-command | Yes | WP08 T033 | |
| FR-013 unexecuted-fields-refused | Yes | WP07 T027 | |
| FR-014 declared-capabilities | Yes | WP07 T028 | |
| FR-015 dispatch-without-engine | Yes | WP03 | |
| FR-016 bound-review-gate-interim | Yes | WP03; WP07 T029 | |
| FR-017 governed-seam | Yes | WP08 T032/T043 | |
| FR-018 core-assets-move | Yes | WP01 T002; WP03 T011; WP05 T023 | |
| FR-019 ledger-adr-amendment | Yes | WP04 T018 | |
| NFR-001 … NFR-004 | Yes | WP05; WP08; WP06/07/08/10; WP05 | |
| SC-001 … SC-006 | Yes | as above | SC-004 second sentence uncovered (C1) |

**Charter Alignment Issues:** none at critical or high. The ATDD-First deviation and the version override are recorded Operator rulings, carried in the plan's Charter Check. L3 is a residual of the waiver's own condition.

**Unmapped Tasks:** none. T044 maps to FR-008.

**Metrics:**
- Total Requirements: 23 (19 FR, 4 NFR), plus 6 SC and 8 constraints
- Total Tasks: 11 work packages; 42 subtasks (T001–T029, T032–T044; T030/T031 removed)
- Coverage % (requirements with ≥1 task): 100% (23/23). FR-001's third check and SC-004's second sentence are only partly covered (C1)
- Ambiguity Count: 1 (A2)
- Duplication Count: 0
- Critical Issues Count: 0
- Findings: 7 (critical 0, high 0, medium 4, low 3) → computed verdict **ready**

## Next Actions

- Phase 1 may proceed.
- Fix C1 before WP05 is claimed, because T022(c) lives in WP05.
- Fix A2 and I2 before WP10 is claimed.
- I1 is a one-line edit to occurrence_map.yaml and is best made before WP01, since every WP reads that file.
- L1–L3 can be folded in with the same edit.
- Any edit to spec, plan, tasks or the charter makes a recorded report stale (step 7a); re-run analyze before recording, or record this report first and re-run after the edits.
