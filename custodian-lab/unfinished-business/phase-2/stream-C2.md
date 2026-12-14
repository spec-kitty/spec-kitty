# Stream C2, Phase II: decalcification and restoration (successor record)

Operation Unfinished Business, Phase II. 13 December 2026. Successor to
`stream-C.md`. Dispatcher brief: the operator's "Retire the Scaffolding"
commission. Core base: `origin/main` at `dc5ac462`.

**Labels.** [O] source read, [RV] I ran it, [I] interpretation,
[R] recommendation, [D] decision relayed to me.

**Method and limits.**
- One runner. One delegated review per PR by a subagent of this session: same
  model family, fresh context, given the diff and the guidance and not my
  reasoning. I call it delegated, not independent.
- Not run anywhere: `make test-full`, bare `tests/architectural/`, Windows.
- I did not touch the size-ratchet meta-test, `_baselines.yaml`, the own-root
  ratios or the drain dates (the predecessor's own PR).

## PRs

| PR | Branch | Change | State (14 Dec, 10:50 UTC) |
|---|---|---|---|
| #8211 | `claude/ub2-reachability-package-root` | Reachability guard follows the `mission_runtime` root's re-exports | **Merged** |
| #8212 | `claude/ub2-retire-size-ratchet` | Charter 1.11.0 (Allowlist Policy), ADR 2026-09-30-1 Amendment 2026-12-13 | **Merged** |
| #8213 | `claude/ub2-status-without-charter` | `import specify_cli.status` loads no charter activation | **Merged** |
| #8214 | `claude/ub2-saas-sync-flag-residue` | SaaS-sync flag residue removed | **Merged** |
| #8215 | `claude/ub2-retire-size-ratchet-removal` | Central size baseline, its meta-test, ratio floor and gate-local caps deleted | **Merged** |
| #8202 | `claude/ub2-baseline-wording` | One `AGENTS.md` bullet | **Merged** |
| #8220 | `claude/ub2-docs-site-0.8.1` | Docs site on doc-toolkit 0.8.1 | **Merged** |
| #8224 | `claude/ub2-retire-remaining-counts` | Five more gate-local counts retired; the `>= 23` floor kept as an adjustable expectation | **Merged** |
| #8218 | `claude/ub2-retired-surface-cruft` | `merge` stub removed; `agent mission merge` renamed `consolidate` | **Merged** |
| #8222 | `claude/ub2-invocation-propagator-removal` | Inert invocation propagator, seam and policy table removed; supersedes D-1 (#3109) | **Merged** |
| #8225 | `claude/ub2-retired-surface-pages` | 13 pages say what is true now | **Merged** |
| #8235 | `claude/ub2-empty-by-design-lists` | Three empty-by-design allowlists assert emptiness | **Merged** |
| #8236 | `claude/ub2-charter-consolidate-wording` | Charter, config comment and template say `spec-kitty consolidate` | **Merged** |
| #8237 | `claude/ub2-retired-surface-archive` | Two hosted-era pages archived; stale tracker-egress paragraph corrected | **Merged** |

## 1. Reachability guard against the package-root rule (#8211)

- [O] The guard enumerated every loose module under a wheel root and counted it
  reached only when a `test_*.py` file imported it by dotted name. It does not
  follow re-exports.
- [O] The surface rule binds source code only. Tests may, and do, import
  `mission_runtime` submodules by dotted name (91 references to
  `mission_runtime.resolution`). So the conflict is with the convention of
  testing through the root, not with a rule that forbids the dotted import. My
  first wording, and the synthesis, overstated this; the review caught it.
- **Change.** The simple form the dispatcher asked for: the loose submodules of
  `mission_runtime` are not enumerated (`ROOT_SURFACE_PACKAGES`), the package
  is. Four rows removed. No re-export tracing.
- **Considered and dropped.** Counting a submodule as reached when the root's
  `__init__` imports it and a test imports the root. [I] It would look like
  retained detection and be near-vacuous: the root imports 15 of 16 submodules
  and hundreds of tests import the root.
- **Given up, stated in the PR.** A new loose `mission_runtime` submodule that
  no test references at all no longer fails this guard. Diff-cover still counts
  its changed lines (`src/mission_runtime/*` is a critical path), over the
  whole change at 90%.
- [RV] 29 passed on the two guard files (final); `tests/ci` 3,436 passed,
  2 skipped. Planted break: an empty `specify_cli/zz_planted.py` fails the
  guard, an empty `mission_runtime/zz_planted.py` does not.
- Sequencing: textual conflict with #8198 in the `truly_dark_packages` array.

## 2. Status to charter: the full carrier set

[RV] Traced with an `__import__` hook plus implicit parent-package edges.
`import specify_cli.status` executes 14 edges into `charter` from 9 modules.
They enter through two carriers:

- **A.** `specify_cli.mission_metadata` imports `read_mission_type` from the
  seam `charter.activation.api` at module level. The reader is a pure
  strip-or-None function in `charter.activation.mission_type_key` (3 modules,
  no pack read). The cost is the seam: it re-exports 81 names from 27 modules
  eagerly, and every one of those modules except `mission_type_key` loads
  80 to 143 charter modules and opens 3 to 46 pack files.
- **B.** `status/models.py` imports `Mode` from `retrospective.schema`. That
  runs the package root, which imported generator, writer, reader, policy and
  summary: `generator` -> `analysis_report` -> `charter.bundle`,
  `charter.resolution`, `charter_runtime.lint`, `runtime.resolver`.
- A third edge, `lanes/__init__` -> `persistence` -> `charter.hasher`, is two
  modules and no pack read. Left.

| | charter modules | pack files opened | wall |
|---|---|---|---|
| `main` | 170 | 51 | 0.88 s |
| A and B cut | 2 | 0 | 0.63 to 0.83 s |

[I] The gain is independence, not speed. [O] The root conftest's
`assert_pack_tree_current` (#6451) still needs synced packs for any test run,
so "status tests need no packs" is not reachable from the product side alone.

**What landed in #8213** [D: dispatcher, relaying the operator's steer "remove
dependencies, do not hide them behind deferred imports; separate persisted
Mission information from governance interpretation; no Mission record
ownership in the kernel"].
- B: the `retrospective` package root re-exports nothing; its two source
  importers name the defining submodules. No lazy facade.
- A: `mission_metadata` reads the persisted `mission_type` field itself
  (`_recorded_mission_type`). [RV] `read_mission_type` carries no governance
  meaning: `meta.get` plus strip-or-None. The charter reader is unchanged; the
  existing parity gate has a new row that holds the two to the same answer.
  My first version deferred the import; withdrawn on that steer.
- [RV] Emptying the root exposed `retrospective.writer.write_record`: no
  product caller, five test files use it. Recorded in the dead-symbol list
  with an owner and an ending condition; not deleted (a separate decision).
- A child-process test asserts that no `charter.activation` module is loaded
  and no file under `packs/` is opened, with a control. [RV] It fails on the
  base sources (1 failed, 1 passed).
- [RV] 731 passed on the final targeted set; 130 on the dead-symbol gates;
  6,113 on the wider blast radius (run on the deferred-import version).
- Findings for others, not done: a seam that resolves names on first access
  (charter seam owner); the C-012 import-time pack read as a retirement
  candidate.

## 3. SaaS-sync flag residue

On top of #8203 (`e368f093`). [RV] counts are of the working tree.

- **Scripts.** `check_cli_reference_freshness.py`, `check_docs_freshness.py`,
  `build_cli_reference.py` and `_typer_walker.py` no longer set, require or
  report the flag. Removed with it: rule `REF-SAAS-SYNC-OFF`, finding
  `ENV-SAAS-SYNC-OFF`, the `--saas-sync-was-set` option, the
  `requires_saas_sync` field of a command entry, the `saas_sync_flag` key of
  the freshness report, and three exit-3 paths. [I] Those paths could only
  produce a false failure: the scripts set the flag to `1` themselves, so the
  branch ran only when something had preset it to another value, as
  `ci-windows.yml` and the test harness did.
- **Docs.** The reference section and warning, the summary-table row and the
  `.kitty.env` example in `docs/api/environment-variables.md`; one sentence in
  `contributing.md`; one bullet in `cloud-session-setup.md`; one checkbox in
  `operations/manual-test-plan.md`.
- **Tests.** 60 files. Deleted: `test_env_var_scope_warning.py` (it pinned the
  removed warning; the #3030 breach vector, hosted sync armed by a shell
  export, no longer exists in this repository), five tests of the removed
  exit paths and field, and one fixture file.
- **Left, on purpose.** Released changelog entries and release notes; ADRs,
  archive, reports, `kitty-specs/`, `kitty-ops/`; the pinned migration note
  `docs/migrations/tracker-egress-refusal.md`; the shipped skill
  `spec-kitty-mission-review` (it tells agents not to pin the flag) and its
  regression test; the project directive
  `.kittify/charter-packs/directive/DIRECTIVE_terminus_retrospective_always_on.md`
  (it still says the default is opt-in through the flag; governance text, not
  edited here); the generated docs index (pull requests must not touch it);
  two captured CLI-output fixtures; comments that explain history.

## 4. Open Packs pin: recommendation (no change made)

[R] Do not bump `packs/*.source.yaml` now. [RV, GitHub API] Core pins
`packs/built-in` at `a79c3631` (2026-10-31, pack version 1.0.0, one tree
holding every artefact) and `packs/internal` at `ecda7b00`. Open Packs `main`
is about 800 commits ahead and a different shape: `packs/built-in` is version
5.13.0 and a distribution pack with no artefacts of its own that depends on
six member packs at `==3.13.0`; `packs/internal` 5.0.0 depends on five of
them. The Purpose-before-proxy directive is `packs/foundation/directives/
056-purpose-before-proxy.directive.yaml`, so a bump of the built-in subtree
alone would fetch an empty pack and not the directive. `main` also carries a
breaking schema change (#394, applicable environments). [O] Core's sync
fetches one subtree per pin and I found no member or `depends_on` resolution
for packs in it. So the bump is a pack-format migration with consumer impact,
not a pin bump, and belongs after RC9. Open Packs #402 (growth-cap wording) is
still a draft and changes nothing in this assessment. Until then the directive
text stays in `AGENTS.md`, which already says it moves when the pin includes it.

## 5. #7155 gate items and Doc Kitty: no code needed

- [O] #7155 item 5 (layer-chain direction gaps) is closed on `main`:
  `test_kernel_does_not_import_higher_layers` and
  `test_charter_does_not_import_its_dependents` exist. Items 1 and 6 already
  carry a "do not add a cap" disposition on the issue.
- [O] #8155 (Doc Kitty 0.8.0 adoption) merged on 13 December as `28626b5f`.
  Its own Deferred list is what remains: lockfile integrity of the codeload
  tarball form (an operator decision) and four link-debt rows.

## 6. Retiring the size ratchet (item A)

[D] Operator ruling "Amend and retire", then acceptance of the amendment the
same day, both relayed by the dispatcher.

- **#8212** carries the charter and ADR amendment only. Delegated review:
  seven findings, all folded; one was a factual error of mine (the ADR said
  the "target 0" lists had no check; the pure-shim list is pinned empty by
  its own test).
- **Removal, in progress.** I briefed a worker subagent; it stopped partway on
  a usage limit, so its work is unreviewed output that I am auditing and
  finishing myself. State when it stopped: 47 files, 2,091 lines removed.
  [O] Beyond the 29 leaves of `_baselines.yaml` it also removed gate-local
  size caps (loop-aware resolution ceiling, root-vacuous-denial exemption
  ceiling, same-tier uniqueness ceiling and hard cap, the charter-pack-path
  baseline count, and `test_global_state_allowlist_sealed.py`, a per-class
  cap module). That matches the brief ("size caps that duplicate allowlists
  with their own exact or stale checks") and each will be named in the PR.
- **For escalation** (cap removed, something no longer caught):
  - `test_egress_consent_boundary.known_ungated_files` was pinned at 0 with
    "never record one": a new unconsented egress file can now be recorded
    with one diff in the gate file instead of two.
  - The retired-surface gate's `BASELINE` count made leaving the burn-down
    one-way: a drained (page, surface) pair put back at or below its landing
    count is no longer caught (the landing-set check allows it).
  - `ALLOWLIST_DRAIN_BY = "2026-12-31"` is described on `main` as
    operator-confirmed. The removal deletes it; put to the dispatcher.
- **Subagent limits.** After 20:30 UTC subagents on this session's model were
  refused; later reviews run on a different model of the same family, which I
  state in each PR.

## 7. Rulings on the removal (#8215) [D, operator, relayed 13 Dec 22:12 UTC]

1. The two lists held empty only by a cap of 0 get an emptiness assertion in
   their own gate. Done: `test_coord_writer_allow_list_is_empty`,
   `test_signature_allowlist_is_empty` (#8215, head `bf0140c2`).
2. Retired-surface burn-down: the lost one-way property is accepted; no
   per-pair rule. The audit below is the follow-up.
3. Own-root ratio floor: removal confirmed.
4. The remaining counts (formatter-exclude count, PT-style ceilings, the
   issue-named census high-water mark, the exact pin) are retired too, in a
   follow-up PR after #8215. **Not started.**
5. `ALLOWLIST_DRAIN_BY` is deleted, stated prominently, with a note against
   ADR 2026-11-06-2. Done in #8215.

Also done on direction: #8202 reduced to its `AGENTS.md` sentence (head
`87d76f7f`); #8212 has the lander's three MINOR folds (head `9d157889`).

## 8. Retired-surface audit (ruling 2)

Source: `scripts/docs/retired_surface_landing.yaml` (the list as it stood when
the gate landed, #7520) against `scripts/docs/retired_surface_burndown.yaml`
on `main` at `dc5ac462`. [RV] counts computed from the two files.

**Totals.** 89 (page, surface) pairs at landing; 70 remain; 19 drained; none
was added. Two pairs were lowered without being drained
(`architecture/diagrams/01_context/README.md` Zeitgeist 4 to 1,
`architecture/vision/README.md` Zeitgeist 2 to 1).

| Surface | Pairs at landing | Pairs now | Lines now | Gone from the product? |
|---|---|---|---|---|
| `/spec-kitty.merge` | 24 | 24 | 33 | Yes: the slash command is `/spec-kitty.consolidate` |
| Zeitgeist | 15 | 6 | 7 | Yes (client removed, #6164) |
| `spec-kitty merge` | 11 | 10 | 16 | Renamed; a stub remains, see below |
| `saas_client` | 8 | 6 | 6 | Package gone; one seam name remains, see below |
| `src/doctrine` | 6 | 6 | 30 | Yes (now `src/charter/offering`) |
| `src/specify_cli/sync` | 4 | 2 | 4 | Yes |
| `spec-kitty auth` | 2 | 2 | 7 | Yes, the command is not registered |
| `src/specify_cli/delivery` | 2 | 1 | 1 | Yes |
| `spec-kitty dashboard` | 2 | 2 | 3 | Yes, not registered |
| `src/specify_cli/dashboard` | 2 | 2 | 2 | Yes |
| `src/specify_cli/saas` | 2 | 2 | 2 | Yes |
| `spec-kitty sync` | 2 | 1 | 9 | Yes, not registered |
| `spec-kitty live-work` | 2 | 2 | 2 | Yes, not registered |
| `src/specify_cli/tracker/saas_service.py` | 1 | 1 | 1 | Yes |
| `spec-kitty moments` | 1 | 1 | 3 | Yes, not registered |
| `src/specify_cli/cli/commands/sync.py` | 1 | 1 | 2 | Yes |
| `/spec-kitty.dashboard` | 1 | 1 | 1 | Yes |
| `src/specify_cli/egress.py`, `tracker/saas_client.py`, `src/specify_cli/auth` | 1 each | 0 | 0 | Yes; drained |

Remaining pairs by section: guides 32, architecture 20, api 8, development 4,
migrations 4, operations 2. Each section has an open, unassigned sub-issue of
epic #3891 (#7523 to #7528); #7522 (context) is closed and its pairs are
drained.

**Is the surface really gone?** [RV]
- Every retired path I checked is absent from `src/` (12 of 12), and
  `tests/architectural/test_no_retired_subsystems.py` keeps them absent.
- `auth`, `dashboard`, `sync`, `live-work` and `moments` are not registered
  commands.
- **`spec-kitty merge` is still registered**, as a deprecated stub whose help
  reads "[REMOVED] Renamed to `spec-kitty consolidate` -- this stub always
  fails." Deliberate. *Needs a decision:* when the stub goes.
- **`specify_cli.invocation.adapters` still exports
  `register_saas_client_factory` and `get_saas_client`**; the module says the
  factory "is never called in production". A hosted-era seam with no
  open-core user. *Needs a decision:* remove it, or keep it as the
  consumer-side seam the charter still allows.
- Eight `src/` files mention Zeitgeist or `saas_client` in comments that
  explain a removal. History; not cruft worth a change.

**The docs residue is the burn-down itself.** The clear cruft is the rename:
34 pairs (49 lines) say `/spec-kitty.merge` or `spec-kitty merge` where the
product says `consolidate`, 32 of them in `guides/`. [R] One ordinary PR
after #8215 lands, since until then each drained pair also needs the central
count lowered. The other 36 pairs describe removed hosted surfaces or the old
`src/doctrine` tree in architecture and API pages; those need rewriting by
someone who knows what the page should now say, which is what #7523 to #7528
are for.

**Full pair list** (landing lines, current lines):

| Page | Surface | Landing lines | Current lines |
|---|---|---|---|
| `api/batch-api-contract.md` | `spec-kitty auth` | 1 | 1 |
| `api/batch-api-contract.md` | `src/specify_cli/delivery` | 1 | 1 |
| `api/batch-api-contract.md` | `src/specify_cli/sync` | 3 | 3 |
| `api/batch-api-contract.md` | `src/specify_cli/tracker/saas_service.py` | 1 | 1 |
| `api/configuration.md` | `Zeitgeist` | 1 | drained |
| `api/configuration.md` | `spec-kitty moments` | 3 | 3 |
| `api/environment-variables.md` | `spec-kitty merge` | 1 | 1 |
| `api/file-structure.md` | `/spec-kitty.merge` | 1 | 1 |
| `api/skills/spk-gate-mission-review.md` | `spec-kitty merge` | 1 | 1 |
| `architecture/00_landscape/README.md` | `Zeitgeist` | 1 | 1 |
| `architecture/00_landscape/README.md` | `saas_client` | 1 | 1 |
| `architecture/00_landscape/README.md` | `spec-kitty dashboard` | 1 | 1 |
| `architecture/00_landscape/README.md` | `src/doctrine` | 3 | 3 |
| `architecture/00_landscape/README.md` | `src/specify_cli/dashboard` | 1 | 1 |
| `architecture/04_implementation_mapping/README.md` | `Zeitgeist` | 2 | 2 |
| `architecture/04_implementation_mapping/README.md` | `saas_client` | 1 | 1 |
| `architecture/04_implementation_mapping/README.md` | `src/specify_cli/dashboard` | 1 | 1 |
| `architecture/04_implementation_mapping/README.md` | `src/specify_cli/saas` | 1 | 1 |
| `architecture/05_ownership_map.md` | `Zeitgeist` | 1 | 1 |
| `architecture/05_ownership_map.md` | `saas_client` | 1 | 1 |
| `architecture/05_ownership_map.md` | `src/doctrine` | 3 | 3 |
| `architecture/05_ownership_map.md` | `src/specify_cli/saas` | 1 | 1 |
| `architecture/05_ownership_map.md` | `src/specify_cli/sync` | 1 | 1 |
| `architecture/README.md` | `Zeitgeist` | 3 | drained |
| `architecture/diagrams/01_context/README.md` | `Zeitgeist` | 4 | 1 |
| `architecture/diagrams/01_context/README.md` | `saas_client` | 1 | 1 |
| `architecture/diagrams/02_containers/README.md` | `Zeitgeist` | 1 | drained |
| `architecture/diagrams/02_containers/runtime-execution-domain.md` | `Zeitgeist` | 1 | drained |
| `architecture/documentation-mission.md` | `/spec-kitty.merge` | 1 | 1 |
| `architecture/mission-type-resolution.md` | `src/doctrine` | 2 | 2 |
| `architecture/vision/README.md` | `Zeitgeist` | 2 | 1 |
| `architecture/vision/README.md` | `saas_client` | 1 | 1 |
| `context/README.md` | `Zeitgeist` | 2 | drained |
| `context/identity.md` | `saas_client` | 1 | drained |
| `context/identity.md` | `src/specify_cli/egress.py` | 1 | drained |
| `context/identity.md` | `src/specify_cli/tracker/saas_client.py` | 1 | drained |
| `context/orchestration.md` | `Zeitgeist` | 1 | drained |
| `context/orchestration.md` | `spec-kitty merge` | 1 | drained |
| `context/orchestration.md` | `src/specify_cli/auth` | 1 | drained |
| `context/orchestration.md` | `src/specify_cli/delivery` | 1 | drained |
| `context/orchestration.md` | `src/specify_cli/sync` | 2 | drained |
| `context/product-lines.md` | `Zeitgeist` | 2 | drained |
| `context/team-kitty.md` | `Zeitgeist` | 8 | drained |
| `context/team-kitty.md` | `saas_client` | 1 | drained |
| `context/team-kitty.md` | `spec-kitty sync` | 1 | drained |
| `context/team-kitty.md` | `src/specify_cli/sync` | 1 | drained |
| `development/agent-fleet.md` | `Zeitgeist` | 2 | drained |
| `development/how-to/manage-issue-tracker.md` | `Zeitgeist` | 1 | 1 |
| `development/how-to/manage-issue-tracker.md` | `saas_client` | 1 | 1 |
| `development/how-to/review-gates.md` | `src/doctrine` | 1 | 1 |
| `development/testing/testing-parallel.md` | `src/specify_cli/cli/commands/sync.py` | 2 | 2 |
| `guides/how-to/collaboration/run-an-autonomous-mission.md` | `spec-kitty merge` | 2 | 2 |
| `guides/how-to/governance/use-retrospective-learning.md` | `spec-kitty merge` | 3 | 3 |
| `guides/how-to/harnesses/amazon-q.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/augment.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/claude-code.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/copilot.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/cursor.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/gemini.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/kilocode.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/opencode.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/qwen.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/harnesses/setup-lint-hooks.md` | `spec-kitty live-work` | 1 | 1 |
| `guides/how-to/harnesses/windsurf.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/installation/install-spec-kitty.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/missions/accept-and-merge.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/missions/keep-main-clean.md` | `spec-kitty merge` | 2 | 2 |
| `guides/how-to/missions/merge-mission.md` | `spec-kitty merge` | 1 | 1 |
| `guides/how-to/monitoring/use-dashboard.md` | `/spec-kitty.dashboard` | 1 | 1 |
| `guides/how-to/monitoring/use-dashboard.md` | `spec-kitty dashboard` | 2 | 2 |
| `guides/how-to/recovery/recover-from-implementation-crash.md` | `spec-kitty merge` | 1 | 1 |
| `guides/how-to/scenarios/agency-client-demo.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/claude-cursor-collaboration.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/multi-agent-mission-development.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/parallel-implementation-tracking.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/research-mission-example.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/solo-developer-workflow.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/how-to/scenarios/worktree-parallel-missions.md` | `/spec-kitty.merge` | 6 | 6 |
| `guides/tutorials/claude-code-integration.md` | `/spec-kitty.merge` | 4 | 4 |
| `guides/tutorials/claude-code-workflow.md` | `/spec-kitty.merge` | 1 | 1 |
| `guides/tutorials/claude-code-workflow.md` | `spec-kitty merge` | 1 | 1 |
| `guides/tutorials/your-first-mission.md` | `/spec-kitty.merge` | 2 | 2 |
| `guides/tutorials/your-first-mission.md` | `spec-kitty merge` | 1 | 1 |
| `migrations/charter-pack-cutover.md` | `spec-kitty live-work` | 1 | 1 |
| `migrations/from-charter-2x.md` | `src/doctrine` | 1 | 1 |
| `migrations/relocate-builtin-doctrine-packs.md` | `src/doctrine` | 20 | 20 |
| `migrations/tracker-egress-refusal.md` | `spec-kitty sync` | 9 | 9 |
| `operations/manual-test-plan.md` | `spec-kitty auth` | 6 | 6 |
| `operations/manual-test-plan.md` | `spec-kitty merge` | 3 | 3 |

## 9. Later rulings and work after the audit [D, relayed 13 Dec]

- **RC9 scope.** RC9 PRs are #8213, #8212, #8211, #8215, #8202 and #8214, plus
  the docs-site bump (#8220). Everything else below continues in queue order
  and must not delay them.
- **`spec-kitty merge` stub**: removed in #8218, with a changelog fragment.
- **`spec-kitty agent mission merge`**: renamed to
  `spec-kitty agent mission consolidate`, no alias, breaking fragment (#8218).
- **`--skip-retrospective`**: dropped on purpose. Guide section deleted, two
  docstrings in `retrospective/lifecycle_events.py` corrected (#8218).
- **Invocation propagator**: remove the whole thing (seam, executor parameter,
  wiring, policy table, egress-gate rows, tests) in its own PR. This supersedes
  D-1 (SC-008, #3109), which kept it as a dormant seam; the PR and changelog
  say so.
- **Page rewrites (#7523 to #7528)**: mine after #8218. Rewrite each page to
  what is true now; escalate a page whose target content is unclear.
- **Remaining counts** (formatter-exclude count, PT-style ceilings, the
  issue-named census high-water mark, the exact pin of 17): retire in a
  follow-up after #8215, keeping or escalating any with a present-day purpose.
- **Docs site** (#8220) [RV]: pin `b570498c`; `site-toolkit-verify` 349 files
  match; 2321 passed, 2 skipped on `tests/docs` plus the site-job tests. Not
  run locally: `make docs-site` (no docker daemon); CI's docs-site job is the
  evidence. Watch: hubs over 50 pages are now paged by default.
- **#8218 CI** [RV]: two tests used the removed `merge` name as their sample
  leaf command (`test_resolve_single_leaf_command_value_options.py`,
  `test_lazy_command_module_imports.py`); both now use `consolidate`.
  `tests/cli`: 992 passed, 5 skipped.

**Findings still open, for their owners.** Lazy `charter.activation.api`
(charter seam owner); the C-012 carve-out as a retirement candidate;
`write_record` belongs in test support; internal pack tactics still prescribe
`_baselines.yaml`; `docs/migrations/tracker-egress-refusal.md` has a stale
statement; `RATIO_EXEMPT_MODULES` is misnamed after the ratio floor went.

## 10. After the RC9 set (13 Dec, 23:50 UTC)

- **#8218 CI** [RV]: a third test pinned the old name, the frozen Mission
  command contract (`test_mission_cli_golden_contract.py`); updated.
  `tests/specify_cli/cli/commands/agent`: 3275 passed, 5 skipped, 3 xfailed.
- **#8222** [RV]: 744 passed, 4 skipped, 3 xfailed on the invocation tests;
  gates 181 passed, 2 xfailed. Review: premise holds at the parent commit; the
  egress gate's seam check is now idle and its docstring says so. Not checked:
  importers outside this repository.
- **#8224** [RV]: `tests/ci` plus pyproject shape 3440 passed, 2 skipped. Kept:
  `len(_WRITE_DIR_CONSUMER_MODULES) >= 23`, a scope floor; put to the operator.
- **#8225** [RV]: retired-surface gate clean; `tests/docs` 2263 passed,
  2 skipped. **Escalated** [R]: five pages whose subject is the retired name
  (`relocate-builtin-doctrine-packs`, `tracker-egress-refusal`,
  `use-dashboard`, `batch-api-contract`, `manual-test-plan`). Recommendation:
  the first three keep the name on purpose; the last two move to the archive.
- **Stream C closing list**: all three items already covered (sections 1, 5).
- **Lesson** [I]: a new worktree borrowed another worktree's environment and
  had no synced packs; that produced one false failure and one false error.

## 11. Landing (14 Dec, to 03:00 UTC)

- **RC9 set merged**: #8211, #8212, #8213, #8214, #8215, #8202, #8220.
- **#8211 was reworked** [D, lander's review]. The first version stopped
  enumerating all 15 loose `mission_runtime` modules, 11 of which were guarded
  and passing; my note on `mission_resolver_port` was also wrong. The landed
  version follows the root's re-exports and skips nothing. Three rows removed;
  `mission_resolver_port` stays as honest dark debt. [RV] a planted
  unreferenced module fails the guard; 29 passed; `tests/ci` 3440 passed,
  2 skipped.
- **#8215 folds** [D, lander]: ADR amendment cites the ratio-floor ruling; four
  statements that said "shrink-only" or "follow-up change" corrected. Rebased
  twice onto main. The deleted sealed-allowlist test lost only caps: its class
  and reason checks are duplicated by the census gate (lines 330-338).
- **#8214 folds** [D, lander]: four stale comments deleted, one fixture and one
  test renamed. Not changed: `docs/migrations/tracker-egress-refusal.md`, one
  of the five escalated pages.
- **#8218** [RV]: its delegated review found a real bug, fixed:
  `agent mission consolidate --auto-retry` re-ran the old subcommand name. CI
  then found the skill-digest file stale for two renamed skill references.
- **Mistakes of mine worth keeping** [I]: (1) a CI monitor that counted
  cancelled runs as failures raised a false alarm after a base retarget;
  (2) a shell chain ran an edit in the middle of a stopped rebase because the
  pipe hid the rebase's exit code; (3) a mechanical rename missed a command
  string built as a list.

**Open with the operator (through the dispatcher).**
1. Five pages whose subject is the retired name (section 10).
2. Emptiness assertions for dead-modules categories 4 and 6 and the loop-aware
   allowlist (lander's question; my recommendation: yes).
3. The `>= 23` scan-scope floor left in #8224.
4. The charter (lines 579, 582), `.kittify/config.yaml` and a PowerShell
   template still name `spec-kitty merge`.

**For other owners.** The built-in glossary pack names a path under the retired
doctrine prefix (`spec-kitty-open-packs`); `migration/legacy_charter_gate.py`
still exempts the unregistered `live-work hook`; nine coverage-baseline rows
are stale (#8198 carries that cleanup).

## 12. Close (14 Dec, 10:50 UTC)

All fourteen PRs of this stream are merged. After the RC9 set, the operator ruled
on the four open questions [D, 14 Dec]: the five pages (keep three as deliberate
exceptions, archive two: #8237), the `>= 23` floor (keep, as an adjustable
expectation: #8224), emptiness assertions (#8235) and the charter wording (#8236).
The operator then let ready PRs land before the RC9 candidate, so the whole
non-RC9 stack landed too.

- **#8225 fold** [RV]: running `spec-kitty init` against a cp1252
  `.claude/settings.json` showed init prints a note and continues (exit 0, file
  byte-identical); only `agent config sync --sync-hooks` refuses. The page says so.
- **Mistake of mine** [I]: that `init` run, in a scratch directory, also installed
  45 skill folders and 14 command files under `/root/.claude` in this container.
  Deleting them was refused by the permission system; the question is with the
  user. Next time, run such a check with a throwaway `HOME`.
- **Still open, for other owners** (unchanged from section 11): the built-in
  glossary pack names a path under the retired doctrine prefix
  (`spec-kitty-open-packs`); `migration/legacy_charter_gate.py` exempts the
  unregistered `live-work hook`; nine coverage-baseline rows are stale (#8198);
  `docs/architecture/event-ledger-writers-and-readers.md` still lists
  `invocation/propagator.py` (frozen page, `spec-kitty-events`); the
  tracker-egress note's remedies still name removed commands, as history (#7527).
