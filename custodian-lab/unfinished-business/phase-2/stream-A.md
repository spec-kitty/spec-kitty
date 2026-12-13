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

## Addendum, 13 December (after review and operator guidance)

This section supersedes the PR heads and the "Decisions" list above where they
differ. Reviews were fresh-context runs on the same model family: the
dispatcher's on #8181, #8189, #8194 and #8195, and one pre-PR reviewer of my
own on #8181, #8189 and #8195. That is not independent review.

### Closeout state

- `main` moved 12 commits (to `230580366`). Each branch now carries a merge of
  `main`. A rebased, squashed history was prepared and qualified locally, but
  the force-push it needs was refused in this environment, so the branches keep
  their original commits plus the merge and the review commits. The trees are
  identical to the rebased ones that were tested (`git diff` empty). [RV]
- #8194 is stacked on #8181 (it merges that branch). Land #8181 first.
- Operator landing order (relayed): #8162 first, then #8181 and #8189 are
  rebased and qualified against the resulting `main`; where they conflict,
  #8162's integrity correction is kept.
- The operator accepted the kernel-manifest removal in #8195 (relayed by the
  dispatcher). The ADR amendment stays Proposed.
- Import counts in this record are observations, not targets. No allowance was
  retired, and none was manufactured.

Review findings folded in: stale `artifacts.py` wording in two ledger comments;
the deliberate absence of a tier marker on the subprocess test; row conditions
in #8194 that did not cover every listed import; "shrink-only" in
`docs/architecture/04_implementation_mapping/README.md`; `kernel.project_layout`
no longer claims `charter` uses the constant (it still spells its own
literal); the amendment's tense and its "body unchanged" claim; the
packs-extraction plan's reference to the removed manifest.

**What the cold-import test proves, exactly:** `import mission_runtime` loads
no `specify_cli` module. It does not show that any submodule is independent:
submodules still import `specify_cli` inside functions and need it at call
time.

Requalification on the merged state [RV]:

| Branch | Runs |
|---|---|
| #8181 + #8194 (ledger branch contains both) | `make test-fast` 3,288 passed, 7 skipped; kernel, mission_runtime, core, runtime, next, docs and seven gate files 9,036 passed, 13 skipped; ruff, format, mypy clean |
| #8195 | `make test-fast` 3,288 passed, 7 skipped; docs, packaging, pyproject shape, kernel 3,735 passed, 6 skipped; ruff, format, spelling clean |
| #8189 | `make test-fast` 3,288 passed, 7 skipped; mission_runtime, missions, coordination, runtime, next, status, docs and five gate files 11,121 passed, 22 skipped; ruff, format, mypy clean |

### Guidance items checked and not duplicated

- **Upgrade floor 3.2.7.** Already recorded on `main` in
  `docs/migrations/upgrade-floor.md` (updated 2026-12-11); Legacy #8171 and
  #8128 edit the same page. Nothing added. [O]
- **#7155 item 3 (hosted-surface docs).** Already remediated on `main`: the
  context diagram marks Team Kitty SaaS and the Zeitgeist relay as removed in
  #6164; `docs/architecture/index.md` and `zeitgeist-session-identity.md` no
  longer exist. [O]
- **#7155 item 5 (missing layer pairs).** `test_layer_rules.py` already checks
  that kernel and charter import none of the layers above them. [O]
- **#7155 item 6.** The description half is #8194. The "mass caps" half was not
  done, per the operator's preference for disentanglement over finer
  administration.

## ADR 2026-08-02-1: proposed wording and evidence, for the Navigator

Status: **Proposed**. The text below is the amendment as it stands on
`claude/ub2-cancelled-wheel-residue` (#8195).

### Evidence

| Claim | Evidence | Label |
|---|---|---|
| The cutover was deferred as one unit | ADR `2026-08-02-1`, Decision (b) | [HE] |
| The doctrine wheel groundwork was deleted | Comment block of the former `src/kernel/pyproject.toml`; docstring of the former `test_wheel_excludes_build_only_files`; `src/doctrine` now `src/charter/offering` | [HE] |
| The charter-repository extension was superseded | ADR `2026-10-12-2`, status Superseded 2026-10-19, citing `spec-kitty-charter` ADR-0008 and ADR-0010 (not read directly) | [HE] |
| #3101 closed as not planned | GitHub: closed 2026-10-22, `state_reason: not_planned`, closing comment "no longer the direction" | [HE] |
| No builder, publisher or reader of the kernel manifest in core | `git grep` over `.github`, `scripts`, `Makefile`, `tests`: no hit besides the packaging test that kept it out of the wheel | [O] |
| No reference in any other org repository | Dispatcher's org-wide code search: `spec-kitty-kernel` and `kernel/pyproject.toml` hit `spec-kitty/spec-kitty` only | [RV, dispatcher] |
| The manifest was inaccurate | It declared `dependencies = []`; `kernel` imports `ruamel.yaml` (8 statements), `platformdirs` (4) and `re2` (1) | [O] |
| A wheel built from it installed and some submodules failed to import | Phase I stream B, probe B (10 of 44). My reviewer counted 43 non-init modules and 8 with direct third-party imports; the exact figure was not re-run, so the amendment says "some" | [RV, stream B; count unverified] |
| The import-edge claim (a) still holds | `tests/architectural/test_charter_no_specify_cli_import.py` exists and passes | [RV] |

### Three things kept apart

- **Logical modularity.** `kernel` is the lowest layer; its rule (no
  first-party imports) and its gates are unchanged by the amendment.
- **Independent utility.** `kernel` imports and tests without the layers above
  it (Phase I stream B probe A: 44 of 44 submodules; stream D: 1,136 of 1,185
  tests with higher layers blocked). That is unaffected.
- **Distribution topology.** `kernel` ships inside `spec-kitty-cli` and
  nowhere else. Only this is the amendment's subject. [I] Having no wheel
  consumer is not evidence against the boundary.

### Proposed wording

> ## Amendment 2026-12-13: the wheel cutover was canceled; what stays and what goes
> 
> **Status of this amendment:** Proposed (2026-12-13). The rest of this record stays Accepted
> and its body is unchanged apart from two links to the deleted kernel manifest, which are
> now code spans. Prepared by the Custodian Laboratory (Operation Unfinished
> Business, Phase II, stream A) for the operator's decision; it is not an operator ruling.
> 
> **What happened after this record.** The cutover this record sequenced did not happen and is
> no longer planned:
> 
> - The `spec-kitty-doctrine` manifest and its build hook were deleted, and `src/doctrine` moved
>   to `src/charter/offering` (mission `charter-code-topology-01M152G1`, S2a and S5). The
>   closure test `test_doctrine_wheel_closure.py` went with them.
> - ADR [2026-10-12-2](../4.x/2026-10-12-2-charter-extraction-to-its-own-repository.md) extended
>   this record towards a charter package in its own repository, and was Superseded on
>   2026-10-19 by `spec-kitty-charter` ADR-0008 and ADR-0010: the Python charter stays in core
>   until it is retired, and nothing Python moves out.
> - [#3101](https://github.com/spec-kitty/spec-kitty/issues/3101), the parent of the deferred
>   issue set in (d), was closed as not planned on 2026-10-22 with that reason.
> 
> **What still holds.**
> 
> - **(a) The extractability claim, as scoped.** `src/charter` has no static `specify_cli`
>   import, and `tests/architectural/test_charter_no_specify_cli_import.py` still enforces it.
>   The claim is about import edges only, as (a) already says.
> - **The no-partial rule** of ADR 2026-04-25-1 (C-007). It is a rule of that record and does
>   not depend on this cutover.
> 
> **What this amendment proposes to withdraw.**
> 
> - **(b) and (c): the kernel, doctrine, charter publish sequence and its enforcement
>   analogues.** There is no doctrine wheel and no planned charter wheel, so there is no
>   sequence to keep. The extensions to `test_pyproject_shape.py` and to a clean-install job
>   that (c) describes are not owed.
> - **(d) as a set owned by "the cutover follow-on".** The follow-on does not exist. Each
>   issue stands or falls on its own record.
> - **The Confirmation section.** Its test (three published wheels installed into a fresh
>   environment) cannot be run and is not planned.
> - **Option C is the present state in fact**, although by a different route than the one this
>   record weighed: kernel and charter stay in the root wheel, and the charter is replaced in
>   place by a service behind `charter.offering.api` (ADR
>   [2026-10-03-1](../4.x/2026-10-03-1-charter-read-write-service-strangler.md)).
> 
> **The kernel manifest.** `src/kernel/pyproject.toml` was minted as the root of the
> three-wheel chain. With the chain gone it had no consumer: no workflow built or published
> it, the root wheel excluded it, and nothing imported or read it. It was also inaccurate. It
> declared `dependencies = []` and called the package "zero-dependency", while `kernel`
> imports three third-party packages (`ruamel.yaml`, `platformdirs`, `re2`); a wheel built
> from it installed and some of its submodules then failed to import (Custodian Laboratory,
> stream B, probe B). The change that carries this amendment removes the manifest, the root
> wheel's exclude entry that existed only for it, and the packaging test that existed only
> to keep it out of the wheel.
> 
> **Three things this amendment keeps apart.** *Logical modularity*: `kernel` stays the
> lowest layer, with its rule (no first-party imports) and its gates unchanged. *Independent
> utility*: `kernel` can be imported and tested without the layers above it, and that stays
> true. *Distribution topology*: `kernel` ships inside the `spec-kitty-cli` wheel and nowhere
> else. Only the third is the subject here. Having no wheel of its own says nothing against
> the kernel boundary.
> 
> **What this amendment does not decide.** Whether any part of core should be distributed
> separately in future. No current record asks for it. If that changes, a new record should
> start from the dependencies `kernel` has then, not from the deleted manifest.
> 
> **Alternative for the operator.** Keep the kernel manifest as dormant groundwork. It would
> then need its dependencies declared and a build check, or it stays wrong; and it needs a
> named consumer, which no current record provides.

## Mission record reader: recovered responsibility and a bounded proposal

Investigation only. Nothing was implemented; implementation is deferred until
#8162 and the placement fix (#8176 / #8188) settle. Source read at
`origin/main` `230580366`.

### The responsibility

"Read this Mission's `meta.json`, or tell me precisely why you could not."
Three layers carry it today [O]:

| Layer | Where | What it owns | Imports |
|---|---|---|---|
| L1 decode | `kernel.meta_decode.decode_meta` | What "malformed" means (bad JSON, bad UTF-8, non-object top level). Pure, no file access. | standard library, `kernel.errors` |
| L2 file read | `specify_cli.mission_metadata.load_meta`, `_parse_meta_text`, `parse_meta_file`, `load_meta_strict`, `load_meta_or_empty` | Opening the file, the missing-file contract, the path-named error message | standard library, `kernel.meta_decode`, one filename constant |
| L3 fail-closed contract | `specify_cli.core.paths.load_meta_fail_closed`, `MissionMetaReadError` | Absent file returns `None`; a corrupt or unreadable one raises the typed error | L2, `kernel.errors.GuardedReadError` |

[O] The read functions themselves need nothing from `specify_cli`. What ties
them to the top layer is their host modules:

- `mission_metadata.py` (1,419 lines) also holds the writers, the identity
  types and the git-tracked restore. Its module-level imports are
  `charter.activation.api`, `mission_runtime`, `specify_cli.core.atomic`,
  `specify_cli.core.paths` and `specify_cli.meta_keys`. None is used by the
  read functions.
- `core.paths` and `mission_metadata` import each other. Both sides document a
  "load-bearing" function-local import to survive that cycle, and
  `mission_metadata._load_meta_fail_closed` exists only as a wrapper around it.

### Consumers [O]

| Name | `specify_cli` files | `mission_runtime` | `runtime` | `charter` |
|---|---|---|---|---|
| `load_meta_fail_closed` | 56 | 3 | 4 | 0 |
| `MissionMetaReadError` | 67 | 3 | 6 | 0 |
| `load_meta_or_empty` | 41 | 0 | 3 | 0 |
| `load_meta` (direct) | 32 | 1 | 0 | 0 |

Consumer contracts that must survive any move:

1. `MissionMetaReadError` is both a `GuardedReadError` and a `RuntimeError`,
   with `meta_path`, `cause` and `path`; its message text is asserted by tests.
2. `exc.cause.__cause__` is the raw `OSError` or `UnicodeDecodeError`
   (documented in `_parse_meta_text`).
3. L2's path-named `ValueError` messages are pinned by regression tests.
4. Tests patch `Path.read_text` to simulate an unreadable file, so the read
   must stay a single `read_text` call.
5. Two architectural gates name these functions: the inline-meta-read gate
   (`test_inline_meta_read_gate.py`) and the `load_meta` call-site census
   (`_load_meta_census.py`).

### Redundant readers

- **Two hand-rolled readers in `charter`** [O]:
  `charter/activation/_io.py::_resolve_mission_id` and
  `charter/activation/mission_type_profiles.py::_read_meta_mission_type` each
  do `json.loads(meta_path.read_text(...))`. They are the only two rows of
  `tests/architectural/inline_meta_read_allowlist.yaml`. The recorded reason
  (#2480) is that `charter` may not import `specify_cli.mission_metadata`.
  [I] These are the clearest evidence that the reader sits one layer too high:
  a lower layer re-implemented it because it could not reach it. Both are
  best-effort readers (absent or corrupt gives `None`), so they map onto the
  existing `on_malformed="none"` contract.
- **`mission_metadata._load_meta_fail_closed`**: a private wrapper that exists
  only because of the import cycle. It goes if the cycle goes. [O]
- **Not redundant**, although they look it: `task_utils.support.load_meta` (a
  path-signature adapter that turns a missing file into `TaskCliError`),
  `load_meta_strict`, `load_meta_or_empty`, and
  `_read_path_resolver.read_primary_meta` (it resolves *which* directory, then
  calls the fail-closed reader). Each is a thin adapter over the one parser.
  Phase I stream C reached the same conclusion. [O]

### Ownership question

[I] The reader is a storage operation on a Mission record. Two candidate
owners, and neither is obviously right:

- **`kernel`.** L1 already lives there; `charter` could then drop its two
  hand-rolled readers; nothing in the read path needs more than the standard
  library. Against: `kernel` would name a Mission-domain file and error
  (`MissionMetaReadError`). It already names `.kittify` paths and the
  activation ledger file, so there is precedent, but it widens the kernel's
  domain vocabulary.
- **`mission_runtime`.** It is the Mission domain's lower package and the
  largest lower consumer. Against: `charter` sits below it and still could not
  reach the reader, so the two hand-rolled readers would stay.

This needs an Architect ruling. [R] `kernel`, because only that choice removes
the duplicate readers, and the kernel already owns the decode half.

### Bounded proposal (not to be started before #8162 and #8176 / #8188 settle)

One PR, read path only. No writer, identity type or git-restore code moves.

1. New module beside `kernel.meta_decode` holding: the file read
   (`load_meta` with its three contracts, `parse_meta_file`), the fail-closed
   function and `MissionMetaReadError`. Bodies moved unchanged.
2. `specify_cli.mission_metadata` and `specify_cli.core.paths` re-export every
   moved name. Class identity is preserved, so the 67 files with `except
   MissionMetaReadError` are untouched. `load_meta_strict` and
   `load_meta_or_empty` stay where they are as adapters, or move with it;
   either is safe.
3. The `core.paths` and `mission_metadata` function-local imports of each
   other for this purpose, and `_load_meta_fail_closed`, are removed.
4. `mission_runtime` and `runtime` import the reader and the error from the
   new owner (about 22 names).
5. The two `charter` readers call the shared reader with
   `on_malformed="none"`; the inline-read allowlist drops to zero rows and its
   floor to 0.
6. The two gates are updated to name the new home. Their checks are unchanged.

What it does not do: it does not touch `get_main_repo_root` (stream B), the
target-branch readers, `read_primary_meta`, or any placement decision.

Verification that would be owed: the message-pinned regressions, the
`Path.read_text` patch tests, both gates, a plant-and-catch for the
fail-closed path (corrupt file must raise, absent file must not), and the
`charter` readers' best-effort behaviour on absent and corrupt files.

Risks: (a) the read is integrity-critical and Legacy's placement fix changes
what an absent `meta.json` means to callers, so this must follow that fix, not
race it; (b) tests patch names by module path (`specify_cli.core.paths`
appears in string patches at 25 sites, per Phase I stream D), and a re-export
keeps `import` working but a patch of the old module attribute would no
longer affect a caller that imports from the new home. Those sites must be
enumerated first.

No ledger row would be retired by this alone: `core` and `mission_metadata`
keep other imports from both packages.

## Follow-up for after #8162 lands (not started)

Agreed with the dispatcher on 13 December: do not start this before #8162
lands, and it is not RC9-critical. One PR, import-line swaps only, no behaviour
change, no ledger row retired. (a) #8162 adds two function-local imports of
`KITTY_SPECS_DIR` from `specify_cli.core.constants` to
`mission_runtime/lifecycle_phase.py`; point them at `kernel.project_layout`.
(b) `mission_runtime/resolution.py` calls
`specify_cli.migration.backfill_topology.stored_topology`, whose body is
`MissionTopology.from_stored(meta.get("topology"))`; call the classmethod
directly. `read_topology` stays, so the `migration` row stays. (c) The same
file imports `StatusReadPathNotFound` and `MissionSelectorAmbiguous` from
`_read_path_resolver` in six function-local blocks; take them from
`mission_runtime.refusals` (needs #8189). (d) `charter/activation/_io.py`,
`charter/activation/scope.py` and `mission_runtime/owned_checkout.py` spell
`"kitty-specs"` as a literal; use the kernel constant (needs #8181), after
checking each site against the gates that match the name `KITTY_SPECS_DIR` in
source (`test_trio_seam_only.py`, `test_no_write_side_rederivation.py`,
`test_mission_resolver_walker_gate.py`, `_surface_resolution_scan.py`). Also
note for whoever picks this up: #8189's head moved to `c87b76033` after a
reachability guard (`test_src_reachability_guard.py`) reported
`mission_runtime.refusals` as imported by no test; the vocabulary test now
imports the defining module. Any new module below `specify_cli` needs a test
that imports it directly.

## Addendum 2: handover notes after "Retire the Scaffolding" (13 December, evening)

- **#8194 rows whose ending condition is already met: none.** An AST scan of a
  local merge of #8181 and #8189 still finds live imports for all 10
  `mission_runtime` rows and all 22 `runtime` rows. [O] The closest are the
  rows that hang on one or two imports: `mission_runtime` `mission_metadata`,
  `workspace` and `retrospective` (one import each), and `runtime` `migration`,
  `events` and `bulk_edit` (one each). Removing the last import of any of
  them makes the stale-entry test fail until the row is deleted, which is the
  intended signal.
- **#8202 is handed to stream C** (draft, head `17f16e65c`, not flipped). The
  `AGENTS.md` bullet in it is operator-approved.
- **Ready for the landing run:** #8181 `8f03535f0`, #8189 `c87b76033`, #8194
  `5f7222dd7` (after #8181), #8195 `237db736e`. Landing order: #8162 first.
- **Wayfinder:** the dispatcher opened draft PR spec-kitty/wayfinder#48 from
  the patch under `custodian-lab/pawl-and-claw/wayfinder/`.
- **Open Packs:** proposal and patch under
  `custodian-lab/pawl-and-claw/open-packs/`; not applied by this session.
- **Mission record reader:** still deferred behind #8162 and #8188.
