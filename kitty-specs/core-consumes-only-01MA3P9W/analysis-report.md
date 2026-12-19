---
schema_version: 1
artifact_type: spec-kitty.analysis-report
command: /spec-kitty.analyze
mission_slug: core-consumes-only-01MA3P9W
mission_id: 01MA3P9WBX76V126GXP3PZ0XTM
generated_at: '2026-12-19T05:09:30.243076+00:00'
analyzer_agent: unknown
input_artifacts:
  spec.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/spec.md
    sha256: 500a8c2715e9deefc2eb187694e6d35348d7da1b741afc985e3a5648fd09e5eb
  plan.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/plan.md
    sha256: 309c20498fa95e4fa089d000b3c204a5a2e21ba104ea9f846763a965067ea04f
  tasks.md:
    path: .worktrees/core-consumes-only-01MA3P9W-coord/kitty-specs/core-consumes-only-01MA3P9W/tasks.md
    sha256: 297cb6516a6581a5654d6ac835144457001c332254af5a5cbed754ef3a739a1a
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

## Specification Analysis Report (v7, recorded gate)

Analysis v6 of the current planning artifacts (verdict ready: 0 critical, 0 high, 1 medium, 6 low), plus commit `ea1eed8a`, which resolved its seven open findings. Each edit was applied with a check that the target text existed and changed, and finalize-tasks passed afterwards.

| v6 ID | Severity then | Resolution in ea1eed8a |
|---|---|---|
| A1 | medium | Operator ruling (round 6): the no-alignment line renders only in the analyze step, keyed on its step id; `render(NotEstablished)` keeps returning None. WP08 T046 and its test say so; spec Decisions records the FR-014 tension the Operator accepted |
| C1r | low | Code named: `CHARTER_PROVIDER_NOT_ESTABLISHED` (provider states family), used by `charter context` and `agent profile show`; WP08 and the contract updated |
| I2r | low | WP08's note now appends both `agent profile` and `agent profile show`; WP06 creates `added_commands.json` and precedes WP08 in lane order |
| C3r | low | Routed to Open Packs through the dispatcher (Operator round 6); recorded in spec Decisions and Wayfinder #74 §9.7 |
| N2 | low | Subtask index rows T045/T046 added to tasks.md |
| N3 | low | FR-020 row added to acceptance-matrix.json |
| N4 | low | "presets" dropped from the contract's Removed list (no such command was pinned) |

Also in ea1eed8a: `analysis_report.py` staleness is no longer to be keyed on `charter.yaml`/`charter.md` (WP08 T046).

## Next Actions

WP02 rework (review cycle 1) may proceed. Re-run analysis when spec, plan, tasks or the charter change.

## Appendix: analysis v6 body


## Specification Analysis Report (v6, after 586bd593 and 1a4dd7c6)

Mission `core-consumes-only-01MA3P9W`, coordination worktree at `1a4dd7c6`.

The v5 fixes span two commits:
- `c54e61cf` ("Add tasks", the finalize run): tasks.md, the WP02, WP03, WP07, WP08 and WP11 prompts, issue-matrix.json and lanes.json.
- `1a4dd7c6`: spec.md, data-model.md, the contract, plan.md and occurrence_map.yaml.

The commit message of `1a4dd7c6` describes both. This run was read-only and persisted nothing. Recorded Operator rulings (rounds 1–5, the ATDD waiver, the 4.0.0 bump, the retired skills, FR-008 as a notice, `on_unavailable` and the JVM-jar launch residue) are not raised as violations.

### Resolution of the v5 findings

| v5 ID | Status | Evidence |
|---|---|---|
| H1 (two path lists) | **Resolved** | `1a4dd7c6` deleted the six-entry bullet list. data-model.md:43 now has one eight-path list, identical to spec.md Domain Language (spec.md:49), with no org-pack entry. WP10 T044 still cites "the fixed list in `data-model.md`", which is now that one list |
| C1 (thin `agent profile show` untraced) | **Partly** | Added: FR-020 (spec.md:256); T045 with frontmatter `requirement_refs: FR-020` and `subtasks: T045`; a DoD line; the named provider read `GET /api/v1/activations/{activation}/artifacts/agent_profile/{id}`. That read is in `governance_provider.py`, beside `consult`, keyed by the pointer's `activation_id` (the read Wayfinder BDtH extension.md:208 demonstrates). Still open: the no-provider code (C1r) |
| I1 (contract) | **Resolved** | cli-surface.md Added has an `agent profile show` row (FR-020). The Removed list names `profiles` and `agent profile list` / `get`, and says `show` is re-added. It also adds `doctor mission-type` and the three `migrate` commands. All of these match lane-a `removed_commands.json`. A pre-existing "presets" mismatch remains (N4) |
| I2 (tree rule / ordering) | **Partly** | T045 and the DoD append both `agent profile` and `agent profile show`, and T045 says to create the file if WP06 has not. Still open: the stale binding note, and WP06's `create_intent` and ownership when WP08 goes first (I2r) |
| C2 (readiness refusal not carried) | **Resolved** | The ruling is now carried in three places: <ul><li>WP02 line 123 (`MISSION_DEFINITION_NOT_FOUND` plus the `mission-type record` remedy; de2c2e9b is on the lane-a branch and its message describes the refusal and its paired positive control);</li><li>WP07 line 124 (a missing definition refuses when `code_producing` is derived; FR-016's fail-open covers only a gate that cannot run);</li><li>a new spec Decisions bullet separating D-1a from FR-016's fail-open.</li></ul> FR-014 and FR-016's own rows are unchanged, but the Decisions bullet and WP07 carry the distinction |
| C3 (analyze mechanism) | **Partly** | T046 names the mechanism (rendered step guidance), a test (ungoverned versus governed `next` at the analyze step) and a DoD line. Two items stay open: the named render path conflicts with `render()`'s contract (A1), and there is no Open Packs follow-up (C3r) |
| L1 (WP11 stated losses) | **Resolved** | WP11:108 now reads "except `agent profile show`, re-added by FR-020". The re-added `agent profile` group only contains `show` and is not a user-facing loss |
| L2 (CHARTER_SERVICE ruling) | **Resolved** | Spec Decisions bullet "Charter launch residue"; T046 second bullet; tasks.md line 174; DoD "`CHARTER_SERVICE` gone" |
| L3 (wording) | **Resolved** | plan.md:14 now reads "an Operator decision". occurrence_map.yaml says "the incumbent governance paths `upgrade` reports by existence (FR-008)". No "Captain" or "a Operator" remains |
| L4 (matrix placeholders) | **Resolved** | issue-matrix rows #74, #8333 and #8334 have titles. No `<fill at` remains |
| L5 (registry unlocated) | **Resolved** | WP03:114 names `cli/commands/agent/tasks.py` and `tasks_status_cmd.py`, gives a grep for the registry, and routes test retirement through `removed_tests.json` |

### Checks on the fix itself

- **FR-020 row:** well-formed, with eight cells matching the FR header (ID, Title, User Story, Priority, Status, Delivery, No-op passable?). It is referenced by WP08 `requirement_refs`, T045's heading and the contract.
- **T045 / T046:**
  - present in WP08 frontmatter `subtasks` after finalize, and lanes.json was recomputed (`computed_at` 15:13:45);
  - listed under WP08's "Included subtasks" in tasks.md (lines 173–174);
  - **missing from the Subtask Index table** (N2).
- **Contract versus `removed_commands.json` (lane-a):**
  - every newly named removal (`profiles` and its three leaves, `agent profile list` / `get`, `doctor mission-type`, `migrate activation-ledger`, `migrate charter-encoding`, `migrate rewrite-opposed-by`) is in the pinned file;
  - `agent profile` and `agent profile show` are in the pinned file and, per T045, go into `added_commands.json`, so `tree == base − removed + added` holds once T045 is done;
  - the remaining charter subcommands (bundle, lint, new, fetch, list, validate, preflight, resynthesize, consistency-check, mission-type) fall under the contract's "any other command … named in the pinned file";
  - "presets" matches nothing (N4, pre-existing since 54a4f51a).
- **data-model versus spec Domain Language:** one list with the same eight paths in the same order.
- **New gaps from the fix:** FR-020 has no acceptance-matrix criterion (N3). The fix kept `render()` and the no-provider code as they were, which produces A1 and C1r.

### Open findings

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| A1 | Ambiguity | MEDIUM | tasks/WP08…:141 (T046); `src/specify_cli/core/governance_provider.py` `render()` ("or `None` when no provider is established"); spec Domain Language "Absence is an ordinary state"; FR-014 (no type-id tables) | T046 requires the line "No provider established: no governance alignment checked." to come from "the same render path `render(NotEstablished)` uses". That path deliberately renders nothing. Both ways of meeting T046 have a cost: <ul><li>changing `render(NotEstablished)` puts a line into every ungoverned step prompt and changes a documented contract, and the wording is analyze-specific;</li><li>special-casing the analyze action adds an action-keyed rule in Core, which the ruling ("Core holds no alignment or severity rule") and FR-014's spirit argue against.</li></ul> The DoD test checks only the analyze step, so either choice passes it | Choose one and say so in T046. A minimal option: `render(NotEstablished)` returns a neutral line for every step, such as "No provider established: no governance was consulted for this step", and the analyze report quotes it. State the change to `render()`'s documented contract, and add the control that a governed step does not show the line |
| C1r | Underspecification | LOW | tasks/WP08…:137 (T045); WP08…:162; FR-012; T033; `NotEstablished` (no code); contract row "the no-provider code `charter context` uses" | T045 and the contract defer to a code that `charter context` "uses". `NotEstablished` carries no code, and FR-012 and T033 name neither a code nor an exit status. Ungoverned is an ordinary state, so `charter context` may well exit 0. That would leave `profile show` (which T045 says exits non-zero) with no shared code to reuse | Name the code once in T032/T033, for example `CHARTER_NOT_ESTABLISHED` among the provider states, and say for each command whether "no provider established" exits 0 or non-zero |
| I2r | Inconsistency / ordering | LOW | tasks/WP08…:162 vs :137 and :169; WP06 `create_intent` / `owned_files` (`added_commands.json`); WP08 `dependencies: [WP05]` | WP08's binding round-5 note still says to append only `agent profile show`, while T045 and the DoD say both paths. If WP08 is claimed before WP06 and creates the file, WP06's `create_intent` no longer holds. Both are in lane-a, but neither depends on the other | Change line 162 to "both `agent profile` and `agent profile show`, see T045", or delete it as superseded by T045. Either add WP06 to WP08's dependencies, or note in WP06 that the file may already exist (append) |
| C3r | Coverage | LOW | `packs/built-in/missions/mission-steps/software-dev/analyze/prompt.md:22,73`; spec Decisions (round 5); WP11 | The upstream analyze step prompt still says to load `.kittify/charter/charter.md`, an incumbent governance path, and that "Charter conflicts are automatically CRITICAL". This is pack content, not Core's, but no artefact records the referral to Open Packs. Until it is changed, ungoverned agents following the recorded prompt read an inert incumbent file | Record a referred follow-up to Open Packs (WP11 stated losses / follow-ups, or a research note): analyze takes governance only from the step's rendered guidance |
| N2 | Inconsistency | LOW | tasks.md Subtask Index (lines 9–52) | T045 and T046 have no index rows; T032, T033 and T043 do | Add the two rows for WP08 |
| N3 | Coverage | LOW | acceptance-matrix.json | FR-020 has no criterion; FR-001 to FR-019 each have one (all still TODO placeholders) | Add an FR-020 criterion, or note that the accept step regenerates the matrix |
| N4 | Inconsistency | LOW | contracts/cli-surface.md Removed ("…, presets;"); lane-a `removed_commands.json`, `cli_tree_base.json` | No preset command exists in the base tree or the pinned removals. Presets were probably an option of `charter activate`, which is removed with it | Drop "presets" or say "(`--preset` of `charter activate`)" |

**Checked and consistent:**
- **FR-020 and the provider seam:**
  - the pointer exposes `activation_id`;
  - the activation-scoped artifact read is evidenced in Wayfinder research;
  - `_ask` is still a stub (`CHARTER_CLIENT_MISSING`), so in production the profile read reports unavailability until a Charter client exists, exactly as `consult` does. Tests use the contract double. This is consistent with FR-017 and is not a finding.
- **WP02 note:** points to de2c2e9b, which is present on `kitty/mission-core-consumes-only-01MA3P9W-lane-a`.
- **Occurrence map and plan wording:** clean.

### Coverage Summary

| Requirement Key | Has Task? | Task IDs | Notes |
|---|---|---|---|
| FR-001, FR-002 | yes | WP01, WP05 | |
| FR-003 | yes | WP02 | |
| FR-004, FR-005 | yes | WP06 | |
| FR-006 | yes | WP04, WP10 | |
| FR-007, FR-019 | yes | WP04 | |
| FR-008, FR-009, FR-010 | yes | WP10 | H1 resolved |
| FR-011 | yes | WP09, WP10 | |
| FR-012, FR-017 | yes | WP08 (T032, T033, T043) | C1r |
| FR-013 | yes | WP07 | |
| FR-014, FR-016 | yes | WP07 (FR-016 also WP03) | C2 resolved |
| FR-015 | yes | WP03 | |
| FR-018 | yes | WP01 | |
| FR-020 | yes | WP08 (T045) | N3: not in the acceptance matrix |
| NFR-001 | yes | WP05 | |
| NFR-002 | yes | WP08 | |
| NFR-003 | yes | WP06, WP07, WP08, WP10 | C1r |
| NFR-004 | yes | WP05 | |
| SC-001…SC-006 | yes | WP05, WP06, WP04, WP08, WP09, WP10 | |
| Round 5: analyze via consultation | yes | WP08 T046 | A1, C3r |
| Round 5: thin `agent profile show` | yes | WP08 T045 (FR-020) | I2r |
| Round 5: readiness refuses unrecorded Missions | yes | WP02 (de2c2e9b), WP07 | |
| Round 5: HiC marker dropped | yes | WP03, WP11 | |
| Charter launch residue | yes | WP08 T046 | |

**Charter alignment issues:** none new. No finding conflicts with a charter MUST. The two existing deviations are recorded Operator rulings.

**Unmapped tasks:** none. T045 and T046 map to FR-020 and to the round-5 and launch-residue rulings.

**Metrics:**
- Requirements: 20 FR, 4 NFR and 6 SC, 30 in total.
- Work: 11 WPs and 44 subtasks (T001–T046).
- Coverage: 100% (every numbered requirement has at least one WP).
- Ambiguity: 1 (A1). Duplication: 0.
- Critical: 0. High: 0.

## Next Actions

- **Gate:** the verdict is **ready** (0 critical, 0 high). Nothing blocks WP08 or the other Phase 2 claims.
- **Before WP08 is claimed:**
  - settle A1 (which render behaviour);
  - name the code for C1r;
  - fix line 162 for I2r.
  
  Each is a one-line edit to WP08, with T032 for the code.
- **Whenever convenient:** C3r (record the Open Packs referral), N2, N3 and N4.
