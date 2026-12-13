---
title: "Phase II, stream A: module disentanglement"
description: "What was implemented, what was abandoned and what needs a decision for the module disentanglement, layer ledger and historical packaging items of Operation Unfinished Business Phase II."
doc_status: draft
updated: 2026-12-13
---

# Phase II, stream A: module disentanglement

Operation Unfinished Business Phase II, Custodian Laboratory, 13 December 2026.
Core pin: `origin/main` at `80cb46df` (4.0.0rc9). Nothing here is merged or
approved.

**Labels.** [HE] historical evidence, [O] source observation, [RV] runtime
verification (I ran it unless a stream is named), [I] interpretation,
[H] hypothesis, [R] recommendation.

**Who did what.** One runner implemented and tested every change. No delegate
was used. No PR here has been reviewed by anyone else. Claims marked "stream B"
or "stream D" come from the Phase I records and were not re-run.

## Outcome in one table

| # | Item | Result | Where |
|---|---|---|---|
| 1a | Owner for the base-location constant | Done. `KITTY_SPECS_DIR` owned by new `kernel.project_layout`; `core.constants` re-exports it. `import mission_runtime` now loads no `specify_cli` module. | Draft PR #8181 |
| 1b | One home for the refusal vocabulary | Done for the two base types. `StatusReadPathNotFound` and `MissionSelectorAmbiguous` owned by `mission_runtime`; old paths re-export the same classes. The two coordination subclasses stay where they are, on purpose. | Draft PR #8189 |
| 2 | Further upward-import removals | Four line-for-line swaps to existing owners (in #8181). Everything else examined was abandoned; see "Abandoned". | Draft PR #8181, second commit |
| 3 | Layer ledgers | Described as subpackage allowlists, with limits; 32 rows carry purpose and ending condition. Not re-keyed. No row retired. | Draft PR #8194 |
| 4 | Historical packaging | Proposed ADR amendment; `charter.offering.api` docstring corrected; kernel manifest and its vacuous checks removed in a separable commit. **Operator decision needed.** | Draft PR #8195 |

All four PRs are drafts from `claude/ub2-*` branches off `origin/main`
`80cb46df`. None depends on another. Trial merges (`git merge-tree
--write-tree`) between each pair, and against Legacy #8162 and #8172, report no
conflict. [RV]

## What changed in the import graph

AST scan of `from specify_cli... import` statements. [O]

| Package | `origin/main` | With #8181 and #8189 merged |
|---|---|---|
| `mission_runtime` | 93 statements, 122 names, 7 files, 1 module-level | 87 statements, 116 names, 6 files, 0 module-level |
| `runtime` | 131 statements, 177 names, 18 files, 49 module-level | 120 statements, 165 names, 18 files, 44 module-level |

- The one module-level upward import in `mission_runtime` is gone. A fresh
  interpreter that runs `import mission_runtime` has no `specify_cli` module in
  `sys.modules`; before, stream B counted 17. [RV] A new test pins this and
  fails when the import is restored. [RV]
- [I] These counts are small. The two moves were chosen because the consumer
  contract supported them, not because they move the totals. 87 function-local
  imports remain in `mission_runtime`: it imports alone and still cannot run
  without `specify_cli`.
- No ledger row is retired by either PR: every listed subpackage still has
  live imports. [O]

## PR records

### #8181 `claude/ub2-base-location-constant` (head `574a20af0`)

- `kernel.project_layout.KITTY_SPECS_DIR` is the definition.
  `specify_cli.core.constants` imports it and keeps it in `__all__`; about 100
  importers are untouched, and the gates that match the name in source keep
  matching. [O]
- Second commit: the last three imports of the constant below `specify_cli`
  (`mission_runtime/resolution.py`, `mission_runtime/lifecycle_phase.py`,
  `runtime/next/runtime_bridge_decision_log.py`) read the kernel; the decision
  log takes `resolve_mid8` from `mission_runtime`, which defines it, instead of
  through the `specify_cli.lanes.branch_naming` re-export.
- Those three files are also edited by Legacy #8162. The swaps are single lines
  outside its hunks and the trial merge is clean. [RV] If #8162 changes and
  they conflict, #8162 wins and the second commit is dropped or rebased.
- Tests: `tests/kernel tests/mission_runtime tests/core tests/runtime
  tests/next` 6,508 passed, 11 skipped; 10 architectural gate files 348 passed;
  `make test-fast` 3,287 passed, 7 skipped; second commit 4,445 passed, 3
  skipped; ruff, ruff format, mypy strict clean. [RV]
- One failure seen and classified: a dry-run determinism test failed with
  "Baseline source is dirty" while the change was uncommitted. It needs a clean
  tree and passes after the commit. [RV]

### #8189 `claude/ub2-refusal-vocabulary` (head `6f8cf9bd0`)

- New `mission_runtime/refusals.py` (standard library only). Both classes are
  exported on the `mission_runtime` root beside `ActionContextError`.
  `_read_path_resolver` and `coordination.surface_resolver` re-export them;
  class identity across the three paths is asserted by a new test. [RV]
- Removed: 3 function-local imports and 1 type-only import in
  `mission_runtime/write_target_degrade.py`, 8 statements in six `runtime/next`
  modules. [O]
- Two `# type: ignore[misc, unused-ignore]` suppressions on the coordination
  subclasses are removed: mypy now sees their base class. [RV]
- Two `*_CODE` constants in `_read_path_resolver` lost their only source
  reference (the class bodies). The dead-symbol gate reported them; they are
  removed and five tests compare the literal code instead. The assertions are
  not weaker: they now pin the string.
- **Not moved:** `CoordinationBranchDeleted` and
  `CoordinationWorktreeUnmaterialized`. Their constructors build recovery text
  from landing evidence, the coordination workspace path and branch probes. [O]
  [I] That is coordination's responsibility; moving them would move the
  dependency, not remove it.
- Overlap: Legacy #8162 also edits `mission_runtime/__init__.py` and
  `test_mission_runtime_surface.py`, in other hunks; trial merge clean. [RV]
- Tests: 8,862 passed, 20 skipped across `mission_runtime`, `missions`,
  `coordination`, `runtime`, `next`, `status` and five gate files (2
  dead-symbol failures, then fixed and 415 passed on the affected files);
  `make test-fast` 3,287 passed, 7 skipped; ruff, format, mypy clean. [RV]
- Not re-run after the last two small edits: the full first command.

### #8194 `claude/ub2-layer-ledgers` (head `998136793`)

- Comments, two class docstrings, `AGENTS.md` and the landscape page. No code
  line, row or cap changes.
- States the guarantee (which first-level `specify_cli` subpackages each
  package may import) and the limit (no bound on imports per listed
  subpackage; not a measure of the inversion).
- Two controls, both reverted: a planted `specify_cli.core.paths` import in a
  `mission_runtime` file with no upward import leaves the gate green (80
  passed); a planted `specify_cli.cli` import fails it. [RV]
- Each row has "what it is for" and "Ends when". [I] The ending conditions
  name what would have to exist below `specify_cli`. They are not plans; no
  row has a date or an owner issue, and the comment says so.
- Tests: `test_layer_rules`, `test_ratchet_baselines`, terminology, and
  `tests/docs` 2,481 passed, 2 skipped; `make test-fast` 3,287 passed, 7
  skipped; ruff and format clean. [RV]

### #8195 `claude/ub2-cancelled-wheel-residue` (head `c00cbab04`)

Recovered intent [HE]:

1. 2026-08-02: ADR `2026-08-02-1` Accepted. Kernel, doctrine and charter wheels
   to cut over together, later (#3101).
2. Mission `charter-code-topology-01M152G1`: doctrine moved into
   `charter/offering`; its wheel manifest, build hook and closure test deleted.
3. 2026-10-12: ADR `2026-10-12-2` extends the plan to a charter repository.
4. 2026-10-19: that ADR Superseded (the Python charter stays in core).
5. 2026-10-22: #3101 closed as not planned, with that reason.

[I] The distribution model is resolved for charter. For `kernel` no record
speaks separately, but its manifest existed only as the root of that chain and
has no consumer: no workflow, script or Makefile target builds or reads it,
and the root wheel excluded it. [O]

- Commit 1: "Amendment 2026-12-13" appended to ADR `2026-08-02-1`, **status
  Proposed**; the Accepted body is unchanged. `charter.offering.api` docstring
  no longer calls the module the doctrine wheel's surface.
- Commit 2: `src/kernel/pyproject.toml` deleted, with the root wheel exclude
  entry that existed only for it, the packaging test that could no longer fail
  (`test_wheel_excludes_build_only_files`), and the unreachable `"doctrine/"`
  allowed prefix in the wheel-contents check (stricter now). `kernel` README
  and docstring say "no first-party imports" and name `ruamel.yaml`,
  `platformdirs`, `re2`.
- Two links in the ADR body to the deleted file become code spans, and one
  `site/link-debt.json` entry goes. Same treatment that ADR received for the
  deleted doctrine files (recorded in `tests/docs/test_relative_link_fixer.py`).
- Tests: packaging directory 219 passed (builds wheel and sdist); packaging,
  six architectural gates, `tests/kernel`, `tests/docs`,
  `tests/charter_offering` 8,008 passed, 18 skipped (3 US-spelling failures,
  fixed; `tests/docs` then 2,259 passed, 2 skipped); `make test-fast` 3,287
  passed, 7 skipped; ruff, format, mypy clean. [RV]
- Not verified: that nobody outside the repository builds `spec-kitty-kernel`
  from a checkout or the sdist. It was never published. [O]

## Abandoned or disproved, and why

| Candidate | Finding | Why abandoned |
|---|---|---|
| Redirect upward imports of names that are only re-exported by `specify_cli` | A scan of every name both packages import upward found exactly one whose defining module is lower: `resolve_mid8`. [RV] Done in #8181. | The hypothesis "many upward imports are re-exports of lower-layer names" is disproved. |
| Refusal names in `mission_runtime/resolution.py` (six import blocks) | The two classes sit in multi-name imports from `_read_path_resolver`. | Removing the names leaves the statements; class identity is the same either way; the file is under Legacy #8162. No benefit worth the overlap. |
| Move `ActionContextError` into `refusals.py` | Defined in `resolution.py`, already exported on the package root. | Consumers already import it from one place; moving it only edits a Legacy-churned file. |
| Move `CoordState` (enum) below the seam | `WriteLocation.coord_state_before` is typed with it, so a `mission_runtime` value object names a type defined above. [O] | `probe_coord_state` must stay above (it calls coordination branch probes), and every runtime import of the enum sits in the same statement as the probe. One type-only import would go. Graph cosmetics. |
| Give the Mission record reader an owner below `specify_cli` (`load_meta_fail_closed`, `MissionMetaReadError`) | The most consumed upward names: 17 in `mission_runtime`, 5 in `runtime`. Three layers: `kernel.meta_decode`, `mission_metadata.load_meta`, the fail-closed policy in `core.paths`. [O] | Not a small move: it relocates part of the `core.paths` hub and an integrity-critical read that Legacy's placement remediation depends on. Needs operator allocation and Legacy coordination. [R] |
| Checkout anchor (`get_main_repo_root`, 15 names) | Runs no git; kernel already owns `git_anchor`. [O, stream B] | Stream B owns repository roots in Phase II. Not touched. |
| Status vocabulary (`Lane` and readers; 19 names in `mission_runtime`, 49 in `runtime`) | The largest row in both ledgers. [O] | Stream B owns status types. Not touched. |
| `stored_topology` in `resolution.py` | It is `MissionTopology.from_stored(meta.get("topology"))`, a `mission_runtime` classmethod reached through `specify_cli.migration`. [O] | Correct in principle, but `read_topology` keeps the `migration` row alive, and the file is under #8162. Recorded for after #8162. [R] |
| `split_frontmatter` / `extract_scalar`, `get_mission_type`, shim registry, `mission_v1.events` | Each is defined and owned in `specify_cli`; no lower equivalent exists. [O] | Would need a new abstraction or a move. Not supported by the mandate. |
| Literal `"kitty-specs"` in `charter/activation/_io.py`, `charter/activation/scope.py`, `mission_runtime/owned_checkout.py` | Three more spellings of the same name. [O] | Several architectural gates match the constant's name in source; each site needs checking against them. Left for a follow-up. |
| Re-key the ledgers, or add an edge-counting gate | Would make the inversion measurable. | Excluded by the dispatch. Whether the inversion should shrink is an Architect decision. |
| Correct the kernel manifest instead of deleting it | Would need real dependencies and a build check. | No consumer exists to justify maintaining it. Kept as the alternative in the Proposed amendment. |

[I] Net reading for item 2: outside the two small moves, the upward imports
are genuine uses of `specify_cli`-owned behaviour. Reuse alone removes almost
nothing more. The remaining leverage is in three abstractions the lower
packages depend on and nobody owns below them: the Mission record reader, the
checkout anchor and the status vocabulary. Two belong to stream B; the first
touches Legacy's integrity work.

## Decisions for the operator

1. **Kernel manifest (#8195, commit 2).** Accept the removal with the Proposed
   amendment, or keep the manifest and drop that commit. The amendment states
   both.
2. **ADR `2026-08-02-1` amendment.** It is Proposed. Accepting, rewording or
   superseding the record is the operator's act.
3. **Mission record reader below `specify_cli`.** Whether to allocate it, and
   when relative to Legacy's placement and integrity work. [R] Not before
   #8162 and the placement fix land.
4. **Landing order.** The four PRs are independent. #8181 and #8189 touch
   files Legacy #8162 edits; if the operator wants zero risk to RC9, land them
   after #8162.

## Limits

- Linux only; `make test-full` and Windows CI were not run, per the test
  policy.
- Row descriptions in #8194 were written from an AST listing of imported
  names; no test checks them.
- `test_layer_rules.py` was run on each branch, not on a merge of all four.
- The statement counts for the merged state come from a local merge of #8181
  and #8189 only.
- I did not read `spec-kitty-charter` ADR-0008 or ADR-0010; their content is
  taken from core ADR `2026-10-12-2`'s supersession note and #3101's closing
  comment.
- The commit that deleted the doctrine manifest was not located (the clone is
  shallow); the deletion is cited from the kernel manifest's own comment and
  the packaging test's docstring.
