---
title: "Operation Unfinished Business: consolidated submission"
description: "Historical intent, current shape, parallel tracks and test calcification of Core's emerging modules, with executed evidence, housekeeping PRs and decisions."
doc_status: draft
updated: 2026-12-13
---

# Operation Unfinished Business: consolidated submission

Parent undertaking: Operation Evolutionary Bridge. Commissioned by K5::Custodian
with the Captain's authorisation, 13 December 2026. Prepared by the Custodian
Laboratory dispatcher for relay to K4::Navigator. Nothing here is an approved
decision.

**Evidence base.** Core `origin/main` at `80cb46df` (4.0.0rc9), spec-kitty-events
11.5.0. Stream records sit beside this file: `stream-A.md` (history), `stream-B.md`
(current shape), `stream-C.md` (parallel tracks), `stream-D.md` (verification),
`probe-placement-seam.md` (runtime probe). Labels: **[HE]** historical evidence,
**[O]** current observation, **[RV]** runtime verification, **[I]**
interpretation, **[H]** hypothesis, **[R]** recommendation.

**Who did what.** Each stream was a separate fresh-context worker on the same
model family; the two PR reviews and the placement probe were further fresh
sessions. That is fresh-context independence, not independent-model or human
review. Stream A was read-only and ran nothing.

## Executive summary

1. **The hypothesis is mostly disproved as stated.** History shows no extraction
   wave that left forgotten predecessors: the glossary and `next` shims were
   deleted on 2026-07-03 [HE]. kernel, charter and glossary can be tested on their
   own in substance [RV]. Most suspected pairs are one implementation plus a
   gated re-export or a deliberate error contract [O/RV].
2. **What the evidence does show is transitions that lost their exit, and
   descriptions that ran ahead of the code.** The two "shrink-only" layer ledgers
   report adherence while upward imports doubled [RV]; baselines carry caps above
   their live values and a growth-only list with stale entries [RV]; a drain date
   nothing reads; an Accepted ADR and a kernel manifest describing wheels that no
   longer exist [O].
3. **Five real parallel tracks were confirmed**, each a candidate liability:
   transition rules forked between Core and Events [RV]; two mission-template
   lookups with opposite priority [RV], part of four hand-synchronised copies of
   "which mission asset wins" [RV]; duplicated status types [RV]; a duplicated
   runtime-root resolver [RV, consolidated in draft PR #8167]; and contradictory
   repo-root answers for a git submodule [RV].
4. **The coupling is in the shared harness, not the tests themselves.** The root
   `tests/conftest.py` imports 94 application modules before any test, so no
   layer runs alone with it loaded [RV]; `import specify_cli.status` needs the
   built-in pack on disk [RV]; CI selects tests by path patterns, not imports [O].
5. **Integrity item found on the way (rc9):** the placement seam falls back to
   the branch the root checkout has when `meta.json` is absent, and real CLI
   commands commit planning files to the target branch before landing [RV].
   Reported to the Captain separately; it belongs to RC9 remediation.
6. **Housekeeping:** two draft PRs, #8166 (approved by fresh review) and #8167
   (approved by fresh review). Neither is merged.

## 1. Historical intent (stream A)

- **Five origins, not one programme** [HE]. #391 was a debt rollup; the plan was
  the #610 ownership map (PR #683, 2026-04-19), eight slices of `specify_cli`.
  `kernel` was created on 2026-03-30 to break a doctrine-to-specify_cli glossary
  type cycle and was never a slice; `mission_runtime` post-dates the map.
- **Independent distribution was intended only for governance** [HE]: a
  spec-kitty-doctrine manifest (2026-03-30), a kernel manifest (2026-08-02),
  charter later. Nothing for glossary, runtime or mission_runtime.
- **Three reversals** [HE]: the spec-kitty-runtime PyPI package retired
  (2026-04-25); doctrine folded into `charter/offering` (2026-08-29); charter
  repository extraction superseded (2026-10-19, #3101 closed not planned).
- **Upward imports were accepted at birth** [HE]. The June 2026 design note let
  runtime import `specify_cli.*` except `cli/next`; PR #1793 landed
  mission_runtime with deferred imports. `src/lifecycle` and `src/orchestrator`
  were never created, so calls the map classed as sideways became upward. The
  "below specify_cli" wording arrived later, with the ledgers (2026-07-03,
  2026-09-06).
- **The path hubs were intended as shared** [HE]: epic #1666's notes name
  `core.paths` and `_read_path_resolver` a "Shared Kernel code module".
- **Classification** [I]: kernel is a technical capability; charter a problem
  domain (governance) that absorbed doctrine; glossary a supporting capability;
  runtime an application service (the control loop); mission_runtime a
  transitional arrangement that became permanent (the placement seam).
- **Corrections to Evolutionary Bridge:** #2173 was a ports epic, not an
  inversion epic; kernel is not extraction evidence; extraction reversed three
  times, not once.

```mermaid
flowchart LR
  subgraph Map["#610 map (Apr 2026)"]
    m1[specify_cli slices] --> m2[lifecycle / orchestrator<br/>never created]
  end
  subgraph Design["#1666 model (Jun 2026)"]
    d1[runtime] -->|may import| d2[specify_cli except cli/next]
    d3[core.paths + _read_path_resolver] -.->|"Shared Kernel"| d1
  end
  subgraph Enforced["Enforced chain (Jul-Sep 2026)"]
    k[kernel] --> c[charter] --> r[runtime / mission_runtime / glossary] --> s[specify_cli]
    r -.->|upward, capped by<br/>subpackage ledgers| s
  end
```

## 2. Current shape (stream B)

- **No import-time cycle crosses a package boundary** [O]. The "one big cycle" is
  an artefact of subpackage granularity; the real knot is function-local (213
  modules).
- **mission_runtime to specify_cli: 93 statements, 1 at module level** (a string
  constant), 90 function-local, 2 type-only [O]. Earlier counts of 3 module-level
  are corrected. With that one constant stubbed and specify_cli unimportable, all
  15 submodules import [RV]. runtime to specify_cli: 131 statements [O].
- **About 60% of what mission_runtime takes upward is not placement logic** [O]:
  exception classes, enums, the `meta.json` reader, one repo-root function.
- **The hubs are grab-bags** [O]. `core.paths` holds seven responsibility groups,
  only one (two functions) logical destination resolution; its most used symbols
  are the `meta.json` reader and its error. `_read_path_resolver` holds nine. Two
  of the four "Shared Kernel" files import mission_runtime at module level, so
  they do not sit below it.
- **Packaging** [RV]: the kernel wheel builds and installs (contrary to earlier
  evidence), but 10 of 44 submodules fail on three undeclared dependencies.

## 3. Parallel implementation tracks (stream C, with D)

| Candidate | Evidence | Class |
|---|---|---|
| Transition rules, Core vs Events | Tables equal bar one start edge; Events refuses four unforced moves back to `planned`, Core accepts three, and Core's pipeline wrote one Events calls invalid. Deference rationale still names the removed SaaS ingestion. [RV] | 5 |
| Mission-template lookup | Two walks with opposite user-global vs project priority; same key selected two files; docs describe the order `next` does not use. [RV] | 5 |
| Asset resolvers in `charter/offering` and `specify_cli/runtime` | Both live; helpers textually identical; types unified Apr 2026, bodies not. With the two walks: four copies, parity test for one tier. [RV] | 5 |
| Status value types | Originals kept beside types moved to `spec_kitty_events.diary`; three `Lane` enums, no conversion. [RV] | 5 |
| Runtime-root resolver | `specify_cli.paths` copy of a kernel function, held by a parity test. [RV] | 5, fixed in #8167 |
| Repo-root entry points (nine) | Three resolvers, two primitives, three adapters, one name collision. Agree on ordinary layouts; a submodule without `.kittify` resolves to the superproject (core.paths) vs the submodule (charter.resolution), both documented. [RV] | 1/3/4; one class 5 contradiction |
| Second activation reader in `charter.offering` | Self-described independent implementation, generated by a layer rule. [O] | 5 (not run) |
| Activation ledger vs legacy reader | One resolver, legacy branch, ADR-recorded exit #6535. [O] | 3, **disproves** |
| `meta.json` readers | One parser and one decoder under every adapter; silent variant is a deliberate error contract. [RV] | 1, **disproves** |
| Status and charter facades, kept old migrations, dead-symbol allowlist | Gated doors; each migration names its obligation; allowlist exact. [O] | 1/2, **disproves** |
| Lifecycle rows | A freshly written row is flagged legacy by its own migration's dry run: confirms Evolutionary Bridge F1 at runtime, for lifecycle rows. [RV] | defect |

Cancelled-wheel residue [O/RV]: `src/kernel/pyproject.toml` declares no
dependencies; a wheel-exclusion test exists because of it and still checks four
deleted doctrine paths; ADR 2026-08-02-1 (Accepted) says the three wheels cut
over together, and two are gone; `charter.offering.api` still describes itself
as the doctrine wheel's surface.

## 4. Verification architecture (stream D)

- **Ledgers that report adherence while the violation grows** [HE/RV]. Keyed by
  first-level subpackage, not import site. mission_runtime upward imports 46 to
  93 (files 2 to 7) with ledger rows constant at 10; runtime 93 to 131 with rows
  23 to 22. Six planted imports left every layer gate green; module-level variants
  created a real cycle the layer gate missed. The only thing the ledgers force is
  deleting a row when a subpackage's last import goes. Counterexample that works:
  the charter-activation baseline, keyed by (file, module), holds 227 rows.
- **Baseline drift** [RV]: 7 of 29 enforced caps sit above their live value
  (largest: destructive-op allowlist cap 61, live 10). Harmless where the gate
  also checks exact rows; not a ratchet where the cap is the only bound (not
  examined per gate). The foreign-coverage baseline is growth-only with no stale
  check (21 recorded vs 13 live, including deleted packages). The status
  read-door drain date 2026-12-31 is read by nothing.
- **Structural attachment is small** [RV]. A private rename in mission_runtime
  broke 9 of 1,116 tests, all on the private name. No gate pins the hub module
  paths; tests string-patch `core.paths` at 25 sites and `_read_path_resolver` at
  5 [O].
- **Layers are testable alone, but the harness prevents it** [RV]. With higher
  layers blocked and no root conftest: kernel 1,136/1,185, glossary 202/203,
  charter 7,342 (216 need a higher layer). With the root conftest: kernel 0/1,182.
  `import specify_cli.status` opens 34 pack files and fails with
  `BuiltInPackMissing` when packs are absent.
- **CI selection by path pattern, not import graph** [O]: a kernel change does not
  run most kernel consumers per PR; the nightly does.
- **No test asserts the runtime pair's position** beyond the ledgers [O]; the
  position is prose only.

## 5. Integrity item: placement falls back to the checked-out branch

Default Mission before landing, target `develop`: after `git checkout develop`
in the root checkout, `spec-kitty spec-commit` exits 0 with
`placement_ref: develop` and commits `spec.md` there; `setup-plan` then commits
`plan.md` and a second `status.events.jsonl` [RV]. A settled lanes_with_coord
Mission does the same once its coordination worktree is removed [RV]. On
protected `main` only the protection guard refuses, and its text offers the
override that lets the write through [RV]. Cause [O]: with `meta.json` absent,
`resolve_placement_only` falls back to the checked-out branch, while
`planning_write_ref` refuses `PLANNING_CHECKOUT_MISSING`. The seam's docstring
"never from the current checkout" holds for the directory, not the branch.
Related open issues: #3088, #7905, #1619. Not tested: explicit-topology Missions
and the decision, analysis, verdict and review-cycle writers.

## 6. Housekeeping completed and submitted

| PR | Change | Review | State |
|---|---|---|---|
| #8166 | Removes an import-time genesis-lane flag in `status/emit.py` that can only read true on the allowed Events range, its unreachable branch and two tests that forced it false. | Fresh review: approve. Planted break caught; 2,865 status tests and 3,284 fast-tier pass; no overlap with open PRs. | Draft, not merged |
| #8167 | `specify_cli.paths.get_runtime_root()` now delegates to the kernel resolver instead of carrying its own copy (same signature). Windows check now uses `os.name`. | Fresh review: approve. Five planted breaks each caught; 5,421 tests across affected directories and 3,287 fast-tier pass; no overlap. Not run on Windows, macOS, Cygwin or MSYS. | Draft, not merged |

No housekeeping overlapping RC9 was prepared. Description corrections (kernel
manifest, enforced-chain wording, seam docstring, `charter.offering.api`
docstring, ADR 2026-08-02-1) were left because their wording belongs to the
Architect or contradicts an Accepted ADR.

## 7. Candidate evolutionary increments (stream E)

Each is independent unless noted. [R] throughout.

1. **Fix the placement fallback** (RC9, integrity). Make
   `resolve_placement_only` refuse when the PRIMARY-partition `meta.json` is
   absent, as `planning_write_ref` already does; correct the protected-branch
   refusal text. Preserves every correct placement; removes a write to the
   target. Belongs to the Legacy dispatcher.
2. **Make the layer ledgers honest.** Either describe them as subpackage
   allowlists, or re-key by (file, module) like the charter-activation baseline,
   which demonstrably ratchets. Re-keying touches `src/runtime/next` files that
   RC9 work also touches; after RC9.
3. **Stale-check the baselines.** Lower the seven caps to live; give the
   foreign-coverage baseline a stale check or remove its dead entries; give the
   drain date a reader or remove it. Preserves every live bound. Low risk,
   independent; needs a check per gate that the cap is not the only bound before
   lowering.
4. **One answer for "which mission asset wins".** Choose the documented
   priority, make both walks and both resolvers call one implementation, extend
   the parity test to every tier. Removes a confirmed behavioural divergence.
   Needs a ruling on the intended order; after RC9.
5. **Settle the transition-rule fork.** Decide whether unforced moves back to
   `planned` are legal; make Core and Events agree, and replace the SaaS-era
   rationale. Touches the status pipeline and a contract; Architect and Events
   compatibility review.
6. **Retire Core's duplicated status types** in favour of
   `spec_kitty_events.diary`, with one conversion point. Depends on 5.
7. **Untangle the root test harness.** Move the 94 eager imports into the test
   directories that need them, so kernel, charter and glossary suites run without
   the application. Preserves every test; removes the harness coupling and makes
   increment 9 measurable. Independent; medium size.
8. **Give the base-location constant and the refusal vocabulary a home below
   mission_runtime** (re-exported where they are today). Removes the only
   import-time upward edge and about a third of upward names, with class
   identity preserved. Small; needs allocation.
9. **Select CI by import graph for kernel and charter changes.** Only after 7.
10. **Retire the cancelled-wheel residue** (kernel manifest, the vacuous
    doctrine-path checks, the doctrine-wheel docstring) once ADR 2026-08-02-1 is
    amended or superseded.

**Not recommended** [R]: moving `core.paths` or `_read_path_resolver` wholesale;
converting more imports to function-local ones to satisfy a count; an
edge-counting gate; extracting any package to its own distribution.

## 8. Decisions for the Captain or Architect

1. Placement-seam integrity item: who fixes it, and whether in RC9.
2. Landing #8166 now, and #8167 after its review.
3. Layer ledgers: honest description or re-key (increment 2).
4. Intended mission-asset priority (increment 4).
5. Whether unforced moves back to `planned` are legal (increment 5).
6. Intended repo-root answer for a git submodule inside a project.
7. Amend or supersede ADR 2026-08-02-1 (increment 10).
8. Release allocation (RC9, RC10 or stable 4.0) for increments 2 to 10.
9. Identity of the Legacy dispatcher, for coordination.

## 9. Limits and unresolved contradictions

- Stream A did not read Charter ADR-0008/0010, the planning PROGRAM.md, history
  before 2026-03-20 or #614's closing rationale; two attribution contradictions
  (doctrine relocation #3664 vs #3881; manifest deletion commit) are unresolved.
  Decalcification has no primary record in Wayfinder.
- Stream C's clone was shallow; its history comes from comments and ADRs. The
  Java transition table was not readable.
- Stream D ran the fast tier on Linux only, executed one rename, and read
  `tests/architectural/` only for layer, ledger, baseline and boundary files.
- Hidden Treasure and Untangled Kitty were not reconciled claim by claim.
- The placement probe used disposable repositories and default-created Missions
  only.
