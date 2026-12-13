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

| PR | Branch | Change | State (13 Dec, 21:50 UTC) |
|---|---|---|---|
| #8211 | `claude/ub2-reachability-package-root` | Reachability guard enumerates `mission_runtime` as one package; four truly-dark rows removed | Ready, head `cea8e753`, CI green, lander told |
| #8212 | `claude/ub2-retire-size-ratchet` | Charter 1.11.0 (Allowlist Policy) and ADR 2026-09-30-1 Amendment 2026-12-13; accepted by the operator [D] | Ready, head `4e8a0383`, CI green, lander told |
| #8213 | `claude/ub2-status-without-charter` | `import specify_cli.status` loads no charter activation and reads no pack | Draft, CI and delegated review running |
| #8214 | `claude/ub2-saas-sync-flag-residue` | Flag residue removed from docs, four docs scripts, `ci-windows.yml`, 60 test files; base is #8203's branch | Draft, CI and delegated review running |
| (not open) | `claude/ub2-retire-size-ratchet-removal` | Deletes the size-ratchet meta-test, `_baselines.yaml`, the own-root ratio floor and gate-local size caps; stacked on #8212 | Local, uncommitted; see section 6 |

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
