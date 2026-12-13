# Stream A: historical intent and emergent domains

Operation Unfinished Business, Custodian Laboratory. 13 December 2026.
Read-only research. Nothing here is a decision.

**Labels.** [HE] historical evidence (issue, PR, ADR, commit, as written at the
time). [O] current observation of the tree. [RV] runtime verification. [I]
interpretation. [H] hypothesis. [R] recommendation.
**No [RV] claims are made in this stream**: it read records and source, and ran no
behaviour probe. `make sync-packs` was not run because no test was run.

**Pins and method.** Core branch `claude/jolly-noether-nsp4d6`. The clone arrived
shallow (first commit 2026-10-29); I deepened `origin/main` to 2026-03-20
(`git fetch --shallow-since=2026-03-20`, 18,676 commits). Issues and PRs were read
through `gh api` on `spec-kitty/spec-kitty`. Wayfinder records were read at branch
`claude/jolly-noether-nsp4d6` by a delegated reader working from my brief, so its
extraction is not an independent review.

## 1. Summary

1. **The modules were not born from one extraction programme.** [HE][I] Each of the
   five top-level packages has a different origin and a different problem behind it
   (section 3). Epic #391 was a general tech-debt rollup, not an extraction epic;
   the extraction roadmap was the ownership map of #610 (PR #683, 2026-04-19).
2. **`kernel` was never in the ownership map, and `mission_runtime` post-dates it.**
   [HE] The map had eight slices of `specify_cli`; neither package is one of them.
   Reading today's chain `kernel <- charter <- {glossary, runtime, mission_runtime}
   <- specify_cli` as "the plan" is retrospective.
3. **Independent distribution was intended for the governance side only.** [HE]
   `spec-kitty-doctrine` had a wheel manifest from 2026-03-30; `spec-kitty-kernel`
   got a dormant one on 2026-08-02; charter was to follow. No record found shows a
   wheel, repository or service intent for `glossary`, `runtime` or
   `mission_runtime` after April 2026. For `runtime` the recorded direction is the
   opposite: a standalone `spec-kitty-runtime` PyPI package existed and was
   deliberately retired into the CLI on 2026-04-25.
4. **The upward imports of `runtime` and `mission_runtime` were accepted at birth,
   not left behind by a stalled extraction.** [HE] The design note that placed
   `mission_runtime` says `runtime` "may import `specify_cli.*` except
   `specify_cli.cli` / `specify_cli.next`", and PR #1793 fixed a cold-import cycle
   "via deferred imports" on the day the package landed. The layer description
   "below `specify_cli`" was written later (2026-07-03 and 2026-09-06) together
   with ledgers that record the exceptions.
5. **The hubs `core.paths` and `missions._read_path_resolver` were named a "Shared
   Kernel" in June 2026.** [HE] This is documented intent, six months older than
   the Evolutionary Bridge interpretation that reached the same words.
6. **On the hypothesis** (incomplete extraction left parallel tracks). For the
   extraction wave itself the history **does not support it**: the shims that the
   glossary and runtime moves created were registered, given a removal release and
   deleted on 2026-07-03. [HE] What history does show is a *description* that
   outran the code (layer position of the two runtime packages, a dormant kernel
   wheel manifest, a superseded ownership map), and one real reversal (doctrine).
   Whether parallel *implementations* survive elsewhere is for streams B and C.

## 2. Timeline

All [HE]; commit dates are author dates on `origin/main`.

| Date | Event | Source |
|---|---|---|
| 2026-02-23 / 02-25 | `src/doctrine/` is the home of typed doctrine artifacts; mission 046 adds domain models | ADR `2026-02-23-1`; `kitty-specs/046-*/spec.md` |
| 2026-03-25 | ADR: move stdlib-only glossary value types to `kernel` so doctrine stops importing `specify_cli` | ADR `2.x/2026-03-25-1` |
| 2026-03-27 | ADR: pytestarch makes the direction `kernel <- doctrine <- charter <- specify_cli` executable | ADR `2.x/2026-03-27-1` |
| 2026-03-30 | `src/kernel` (4 modules), `src/constitution`, `src/doctrine/pyproject.toml` (`spec-kitty-doctrine`), `test_layer_rules.py` land (mission 057) | `7e736be266`, `623057f978` |
| 2026-04-05 | constitution renamed charter; `src/charter` and `src/specify_cli/charter` both exist | `e4a1c75bac` (#390) |
| 2026-04-05 | Epic #391 opened: "Tech/Functional Debt Remediation" | #391 |
| 2026-04-07 | Epic #461 opened: Charter as Synthesis and Doctrine Reference Graph | #461 |
| 2026-04-13 | #610 (ownership map), #612 runtime, #613 glossary, #614 integrations, #615 shim rules opened under #391 | issues |
| 2026-04-19 | Ownership map and manifest land; `src/specify_cli/charter` shim deleted | PR #683, `10f3f80b2e` |
| 2026-04-20 | #615 closed (shim registry and rules) | #615 |
| 2026-04-24 | PR #779 opened: runtime extraction to `src/runtime/` with shims; later closed unmerged (2026-06-06) | PR #779 |
| 2026-04-25 | Shared-package-boundary cutover: `spec-kitty-runtime` PyPI package retired, internalised at `specify_cli/next/_internal_runtime/`; events and tracker become external | ADR `3.x/2026-04-25-1` |
| 2026-05-11 | ADR defers #612, #613, #614 out of 3.2.x stabilisation | ADR `3.x/2026-05-11-1` |
| 2026-05-28 | `missions/_read_path_resolver.py` added | `0ba35654ee` |
| 2026-06-01 | `src/glossary` and `src/runtime/next` extracted, with registered shims; #612 and #613 closed the same day | `ae2f2af540`, `6be974fe46` |
| 2026-06-03 | Epic #1666: domain model decided; `mission_runtime/` "net-new umbrella" | #1666; engineering notes doc 06, doc 17 |
| 2026-06-08 | `src/mission_runtime` lands | PR #1793, `c5a10ce564` |
| 2026-06-14 | #391 dissolved; children rehomed under functional epics | #391 closing comment |
| 2026-06-26 | Epic #2173 opened: inject ports for infrastructure | #2173 |
| 2026-06-30 | #614 closed | #614 |
| 2026-07-03 | Five shim namespaces deleted (`specify_cli.next`, `specify_cli.glossary`, three charter shims); `mission_runtime` outbound ledger bound | `93dcbd7548` (#2291, #2290, #2327) |
| 2026-08-02 | ADR: charter extractable in principle; kernel, doctrine, charter wheels must cut over together or not at all. Dormant `src/kernel/pyproject.toml` added | ADR `3.x/2026-08-02-1`; `f0397a973f` |
| 2026-08-29 | `src/doctrine` (265 files) relocated to `src/charter/offering`; dormant doctrine wheel deleted | `2b5335cf81` |
| 2026-09-05 | Convergence: EXPERIMENTAL tree promoted to the public repository | PR #3881 |
| 2026-09-06 | Ownership manifest and its schema gate deleted; map demoted; `runtime` outbound ledger added | PR #3888, `c0054153b9` |
| 2026-09-27 | #2173 closed as completed by operator ruling | #2173 closing comment |
| 2026-10-12 | ADR: charter becomes an external contract package in its own repository | ADR `4.x/2026-10-12-2` |
| 2026-10-13 | #6188: `specify_cli -> charter` imports moved onto `charter.offering.api` | #6188 |
| 2026-10-16 | ADR: offering extracts first; activation rework post-GA | ADR `4.x/2026-10-16-1` |
| 2026-10-19 | Ruling: nothing Python moves to `spec-kitty-charter`; offering replaced in place behind the seam; ADR `2026-10-12-2` superseded | PR #6452; #6099 body |
| 2026-10-22 | #3101 (separate wheels) closed as not planned | #3101 closing comment |

## 3. Per module

### 3.1 `kernel`

- **Original problem.** [HE] Doctrine imported glossary value types from
  `specify_cli` at module level, breaking the rule that doctrine does not depend on
  `specify_cli`. The types were "stdlib-only value objects". A kernel package
  "had already been introduced to hold `atomic.py`, a write utility shared by all
  three higher-level packages" (ADR `2026-03-25-1`).
- **Intended responsibility.** [HE] "Zero-dependency shared utilities used by
  constitution, doctrine, and specify_cli": `paths`, `atomic`, `glossary_types`,
  `glossary_runner` (commit `7e736be266`). The ADR rejected placing the types in
  doctrine because they are "not doctrine primitives".
- **Position and direction.** [HE] Root; "zero outgoing dependencies" (ADR
  `2026-03-27-1`). The same ADR already proposed `networkx` "at the kernel level
  (zero domain-specific dependencies)", so the rule was read as zero *first-party*
  dependencies from the start, not zero third-party. [I]
- **Distribution.** [HE] Not at origin. `spec-kitty-kernel` appears only on
  2026-08-02, as the root of a three-wheel cutover that was then cancelled
  (2026-10-19, 2026-10-22). The manifest is still in the tree and its own header
  calls it dormant. [O]
- **Evolution.** [O] 5 Python files (2026-03-30), 9 (2026-08-02), 16 (2026-09-06),
  45 today. Later additions are owners created by other programmes: `clock`
  (#2173), `kernel.git` and `git.remote` (#5858), `activation_ledger_store`,
  `charter_pack_paths`, `service_pin`, `mission_runtime_shape`.
- **Classification.** [I] Technical capability (a shared kernel in the DDD sense:
  shared primitives and single-owner infrastructure), not a problem domain. The
  March names `glossary_types` and `glossary_runner` were domain vocabulary placed
  low to break an import cycle, a use the ADR states openly. Several later modules
  carry other domains' names the same way. Whether each is a neutral primitive or a
  cycle-breaker is a stream B question; history only shows that the cycle-breaking
  use is as old as the package.

### 3.2 `doctrine`, now `charter.offering`

- **Original problem.** [HE] Governance artifacts (directives, tactics,
  styleguides, toolguides, agent profiles) as typed, schema-checked, loadable
  files, with "on-demand loading of additional depth" (mission 046; ADR
  `2026-02-23-1`).
- **Distribution.** [HE] Intended. `src/doctrine/pyproject.toml` named
  `spec-kitty-doctrine` 1.0.0 on 2026-03-30, and ADR `2026-03-25-1` rejects an
  option because it "abandons the standalone-doctrine goal". The wheel was built
  locally on 2026-08-02 and never published (ADR `2026-08-02-1`, section e).
- **Why it reversed.** [HE] Not for a technical reason found in the record. The
  planning mission `retire-doctrine-term` (PR #3664) decided that `charter` is the
  one word and `doctrine` is "an implementation detail users never needed"; the
  relocation commit `2b5335cf81` then deleted the dormant wheel as "never built or
  published by any CI job". A vocabulary decision removed a package boundary. [I]
- **Residue.** [O][HE] The offering/activation split inside `charter` is the
  surviving form of the doctrine/charter boundary, guarded by an
  offering-does-not-import-activation gate added in the same commit.
- **Classification.** [I] Problem domain (the governance catalogue, "doctrine
  offers" in ADR `2026-07-15-1`), now a subpackage.

### 3.3 `charter`

- **Original problem.** [HE] Two overlapping surfaces, `src/charter` and
  `src/specify_cli/charter`, some shims and some real code, with live imports of
  both (mission `01KPD880`, trackers #611 and #653). The first map entry records
  charter as "already extracted" and it is the map's named exemplar.
- **Position.** [HE] Above doctrine, below `specify_cli`. ADR `2026-03-27-1` adds
  "may import `specify_cli.runtime`", so the first charter rule was not a clean
  layer either. The last real upward edge was removed on 2026-08-02, when the ADR
  also records that the pytestarch rule had been green with that violation present.
- **Distribution, three positions in eleven weeks.** [HE]
  1. 2026-08-02: extractable in principle; one atomic kernel, doctrine, charter
     wheel cutover, deferred.
  2. 2026-10-12: external contract package in its own repository; #645 GA-gating.
  3. 2026-10-19: superseded. The Python charter stays in core until retired; the
     `spec-kitty-charter` service replaces the offering behind
     `charter.offering.api`; activation stays in core.
- **What survived each turn.** [HE][O] The consumer seam. #6188 moved the
  `specify_cli -> charter` imports onto `charter.offering.api` as a precondition of
  the extraction; the extraction was cancelled six days later and the seam was
  re-purposed as the boundary a service sits behind (#6099, re-scoped).
- **Classification.** [I] Problem domain (governance: offering plus activation),
  the only one of the five with a recorded contract, a recorded consumer rule and a
  recorded replacement plan. Its two halves have different recorded futures, so
  "charter" is one package holding two responsibilities by decision, not by
  accident.

### 3.4 `glossary`

- **Original problem.** [HE] "The functional boundary exists conceptually, but not
  structurally" (#613). The semantic-integrity pipeline lived in
  `src/specify_cli/glossary/`.
- **Intended responsibility.** [HE] "Glossary runtime/domain package"; CLI and
  dashboard remain adapters and must not own "state reconstruction, conflict logic,
  chokepoint logic, DRG term indexing, or seed validation". Explicit non-goal:
  redesigning the glossary model.
- **Contracts.** [HE] The kernel seam is preserved by acceptance criterion: shared
  primitive types and the runner registry "stay in `src/kernel/`". The map's one
  recorded seam is doctrine registering a runner through `kernel.glossary_runner`.
- **Distribution.** [HE] Not found. #613 is a package move inside one wheel.
- **Completion.** [HE] Done as scoped: moved 2026-06-01, shim registered for
  removal in 3.3.0, shim deleted 2026-07-03.
- **Classification.** [I] Problem domain (terminology and semantic integrity),
  small and coherent. Its extraction is the one in this set that finished to its
  own acceptance criteria. Hidden Treasure's observation that
  `execute_with_glossary` has no production call site is a question about use, not
  about the boundary, and is not contradicted here.

### 3.5 `runtime`

- **Original problem.** [HE] #612: "The runtime boundary exists conceptually, but
  not as a standalone package." Runtime code sat in `specify_cli/runtime/`,
  `next/`, `next/_internal_runtime/`, `invocation/`, `missions/`, `mission.py`,
  `mission_metadata.py`.
- **Intended responsibility and rule.** [HE] The map: canonical package
  `src/runtime/`; `may_call` charter, doctrine, lifecycle_status, glossary;
  `may_be_called_by` cli_shell only. `lifecycle_status` was to be its own package
  (`src/lifecycle/`), so calling status was a *sideways* call to a sibling.
- **What happened instead.** [HE]
  - Only `next` moved (`6be974fe46`, "Extract next runtime package boundary").
    `invocation`, `missions`, `mission.py`, `mission_metadata` and
    `specify_cli/runtime/` stayed. [O] `src/runtime` today is `next/` plus a root
    `__init__`.
  - `src/lifecycle/` and `src/orchestrator/` were never created (ownership map,
    historical note).
  - The rule that shipped with the move forbids only `specify_cli.cli` and
    `specify_cli.next`. Everything else in `specify_cli` stayed importable.
- **Consequence.** [I] Because status, lanes, missions and paths did not move down
  beside it, every call the map classed as sideways became an upward import the
  moment `next` moved alone. The 2026-09-06 ledger (PR #3888) measured "93 such
  edges across 23 first-level subpackages" and recorded them as a "documented
  allowed-exception set". The upward edges are therefore the direct, visible cost
  of moving one slice of an eight-slice plan, and they were recorded rather than
  hidden.
- **Distribution, reversed before the move.** [HE] A separate `spec-kitty-runtime`
  PyPI package existed. ADR `2026-04-25-1` retired it and internalised the surface,
  because the hybrid produced clean-install failures and release lockstep. PR #779
  (a partial cutover) was rejected and is cited afterwards as the cautionary case.
- **Classification.** [I] Application service (the `next` control loop over
  mission state), named after a layer it does not occupy. "Runtime" in this
  repository also names `specify_cli/runtime/` (install and home-path bootstrap),
  the retired PyPI package, `charter_runtime`, and `mission_runtime`. The name is
  not a bounded context.

### 3.6 `mission_runtime`

- **Original problem.** [HE] "Mission commands today re-derive execution context,
  paths, and work-package status independently, so the same command behaves
  differently depending on the working directory it runs from" (mission
  `execution-state-canonical-surface-01KTG6P9`, epic #1666 slice 2). Eight
  duplicate mission-directory resolvers are named.
- **Intended responsibility.** [HE] "One owned execution-state domain module with a
  clean public API"; "the only sanctioned execution-context resolver"; callers
  receive a resolved context, "not raw path fragments".
- **Position.** [HE] Decided 2026-06-03 by the operator as a "net-new umbrella
  package", for Screaming Architecture and Strangler Fig, with one stated
  constraint: register it in the layer meta-guard so
  `test_no_unregistered_src_packages` passes. The record states no dependency
  direction for it at that point. It had no outbound rule until #2327 (2026-07-03),
  which found it "unruled" and bound a ledger "derived from the actual import
  graph".
- **Encapsulation.** [HE] The root-only import rule is original (FR-005, in the
  package docstring) and is the property Evolutionary Bridge found still holding.
- **Later role.** [HE] ADR `2026-06-24-1` made it the artifact-placement seam;
  #2173 added the `MissionResolver` port there.
- **Distribution.** [HE] Not found, at any date.
- **Classification.** [I] Application service and anti-corruption surface over
  mission state: a *destination for strangling*, declared as such. Epic #1666's own
  domain model puts the durable domain ("Mission Management", owning status) in
  `specify_cli/status` and the cross-domain resolvers in a "Shared Kernel code
  module" that it lists by file: `core/paths.py`, `workspace/root_resolver.py`,
  `mission_metadata`, `missions/_read_path_resolver.py`. So in the documented
  model `mission_runtime` sits *on top of* those modules. Its upward imports are
  the documented shape, not a defect against it. The defect, if there is one, is
  the later sentence that places it below `specify_cli`.

### 3.7 `specify_cli` status, coordination, invocation, path resolution

- **Status.** [HE] Slice `lifecycle_status`, target `src/lifecycle/`, "the highest
  cross-slice caller count in the codebase", assigned to #614. Never moved. Epic
  #1666 then decided (2026-06-03) that status "belongs to Mission Management, not a
  shared context", publishes a facade, and stays in `specify_cli/status`; #1664
  enforced the facade (about 245 deep imports reduced to 21, PR #1793). The
  extraction target was replaced by a facade rule, by decision. [I] Problem domain.
- **Coordination, lanes, merge.** [HE] Slice `orchestrator_sync_tracker_saas`,
  target `src/orchestrator/`, "fragmented across 7 subdirectories", "no near-term
  extraction mission", explicitly out of scope for #612 to #615. The sync and saas
  part was retired by the Convergence. No later extraction intent found. [I] The
  slice name joined unrelated things; it was a transitional grouping.
- **Invocation.** [HE] Listed in #612's scope to move into `src/runtime/`. Not
  moved; no record found saying why.
- **Path resolution.** [HE] Never a slice. Named "Shared Kernel" in June 2026 (see
  3.6). [I] A technical capability that the documented model placed low and the
  package tree keeps high. This is the oldest unresolved gap between model and
  tree in this stream.

## 4. Why extraction stopped, reversed or expanded

| Movement | Cause in the record | Label |
|---|---|---|
| Wave deferred, 2026-05 | Release-scope discipline for 3.2.x: "structural refactors, not release-blocking symptoms" | [HE] ADR `2026-05-11-1` |
| Runtime move narrowed to `next` | Not stated. #612 was re-scoped on 2026-06-01 and closed the same day as the commit | [HE] gap |
| `lifecycle`, `orchestrator` never created | #614 closed 2026-06-30; the status half was superseded by the #1666 facade decision; the integrations half by the Convergence retirement | [HE] for status and sync; closure rationale of #614 not read |
| Epic #391 closed | Tracker restructure ("functional-vs-meta"), not completion of the roadmap | [HE] #391 closing comment |
| Inversion of upward edges not done | Assigned to #2173 by the ledger comments. #2173 closed on the ports it did deliver (`MissionResolver`, clock, surface gate). The ledgers remain | [HE] |
| Doctrine boundary reversed | Vocabulary unification, not a coupling finding | [HE] PR #3664; [I] |
| Charter extraction expanded then cancelled | Replaced by a rewrite-and-replace service decision recorded in another repository | [HE] PR #6452; `spec-kitty-charter` ADR-0008 and ADR-0010 not read |
| Ownership manifest deleted | It named deleted and never-created trees, and "its schema gate pinned that stale vocabulary, so correcting the manifest reddened the gate" | [HE] `05_ownership_map.md`; PR #3888 |

The last row is the one dated, documented case in this stream of **verification
that enforced a stale description**, and it was removed for that stated reason.
[HE] It is evidence that the mechanism in the Operation's hypothesis has occurred
here; it is not evidence that it is occurring now.

## 5. Intended and recorded dependency direction

Three models exist in the record. They are not the same.

```mermaid
flowchart TB
  subgraph M1["A. Ownership map, 2026-04-19 (intent, eight slices of specify_cli)"]
    direction TB
    a_cli[cli_shell] --> a_rt[runtime_mission_execution<br/>target src/runtime]
    a_rt --> a_ch[charter_governance]
    a_rt --> a_do[doctrine]
    a_rt --> a_ls[lifecycle_status<br/>target src/lifecycle, never created]
    a_rt --> a_gl[glossary<br/>target src/glossary]
    a_or[orchestrator_sync_tracker_saas<br/>target src/orchestrator, never created]
    a_mv[migration_versioning<br/>stays in specify_cli]
  end
  subgraph M2["B. Epic 1666 domain model, 2026-06-03 (intent)"]
    direction TB
    b_ex[Execution / Runtime<br/>runtime.next] --> b_mm[Mission Management<br/>status facade, kitty-specs]
    b_mr[mission_runtime umbrella<br/>execution-state surface] --> b_sk[Shared Kernel code module<br/>core.paths, _read_path_resolver,<br/>root_resolver, mission_metadata]
    b_mr --> b_mm
    b_ex --> b_gov[Governance<br/>charter + doctrine]
  end
  subgraph M3["C. Enforced chain today (recorded)"]
    direction TB
    c_sc[specify_cli] --> c_rt[runtime]
    c_sc --> c_mr[mission_runtime]
    c_sc --> c_gl[glossary]
    c_rt --> c_ch[charter]
    c_mr --> c_ch
    c_gl --> c_ch
    c_ch --> c_k[kernel]
    c_rt -. "ledger: 10 specify_cli subpackages" .-> c_sc
    c_mr -. "ledger: 10 specify_cli subpackages" .-> c_sc
  end
```

- Solid arrows are "may import". Dotted arrows are the recorded exceptions.
- [HE] Model A has no kernel and no `mission_runtime`. Model B has no layer chain.
  Model C is the only one a test enforces.
- [I] Model C's dotted arrows are model B's solid arrows (`mission_runtime` to
  Shared Kernel and to Mission Management) seen from a chain that put the Shared
  Kernel and Mission Management in the top layer. The contradiction is between two
  documents, and the code follows the older one.
- [O] Both ledgers hold 10 first-level `specify_cli` subpackage names today
  (`tests/architectural/test_layer_rules.py`). The September comment for `runtime`
  says 23 subpackages. I did not trace the reduction.

## 6. Reconciliation with earlier records

| Record | Its claim | This stream |
|---|---|---|
| Evolutionary Bridge synthesis §3 | "Intent is documented: epic #391 and missions #612 to #615" | Narrower. #391 is a debt rollup; the roadmap is #610 and PR #683. #615 is shim governance, not an extraction. [HE] |
| same | `src/kernel` listed with the extraction evidence | Corrected. Kernel predates the roadmap, was never a slice, and was created to break one import cycle. [HE] |
| same | "Upward edges are ledgered exceptions. Their inversion epic, #2173, is closed with the edges present" | True as worded, incomplete. #2173 is a ports epic; the ledgers *delegated* inversion to it. It closed on what it delivered. Inversion was never scheduled work of its own. [HE] |
| same | "Extraction was reversed once" (doctrine) | Three reversals: the `spec-kitty-runtime` package (2026-04-25), doctrine (2026-08-29), charter repository (2026-10-19). [HE] |
| same | "The recollection is half right. Deliberate physical modularisation happened" | Agreed, with a split: deliberate for governance (wheels were the aim), opportunistic for the runtime pair (a strangler destination and a one-slice move). [I] |
| same, [R] | "Stop describing runtime and mission_runtime as layers below `specify_cli`, or explicitly reopen the port work" | History supports the first branch: the description is younger than the code and contradicts the model the code was built to. [I] |
| same | `_read_path_resolver` and `core.paths` are "the real shared kernel" [I] | Upgraded to documented intent: engineering notes doc 06, line 39, June 2026. [HE] |
| Switchyard | "History before 2026-05-01 was not available" | Now covered back to 2026-03-20 from git and to 2026-02 from ADRs and mission 046. |
| Switchyard | "The router is not a lower layer" [O] | Consistent. It was not designed as one. [HE] |
| Hidden Treasure | "kernel groups by guarantee and is clean"; Evolutionary Bridge says "weakening" | Not settled by history. Both readings have a root in March 2026: the package held `atomic` (a guarantee) and `glossary_types` (a domain type placed low) on day one. |
| Hidden Treasure | `charter.offering.api` docstring still says "public surface for the `spec-kitty-doctrine` wheel" | Confirmed as residue of the cancelled wheel. [HE] The docstring text itself was not re-read at this pin. |
| Untangled Kitty | No claim about the modules, by design | Nothing to reconcile. |
| Decalcification | No primary record in the Wayfinder clone; second-hand tables only | Not reconciled. Reported as a gap. |

## 7. Inaccessible material, gaps and contradictions

- **Archived EXPERIMENTAL tracker.** [O] `spec-kitty/EXPERIMENTAL-spec-kitty` is
  private and archived but **reachable** from this session once attached: issues
  #830, #1078 and #115 resolved through `gh api`. Core's docs cite it 3 times, and
  `EXPERIMENTAL-spec-kitty-planning` 5 times. I did not attach or probe the
  planning repository; it does not appear in the attachable list under that name
  (`spec-kitty-planning` and `spec-kitty-planning-archive` do). Its `PROGRAM.md`
  links are therefore unverified.
- **Old organisation links.** [O] Core docs hold about 450 links to
  `Priivacy-ai/spec-kitty/issues`. The issue numbers I used resolve under
  `spec-kitty/spec-kitty`. I did not test whether the old URLs redirect.
- **Not read.** `spec-kitty-charter` ADR-0008 and ADR-0010 (the decisions that
  cancelled the charter extraction); the engineering notes beyond doc 06; research
  D6 of mission `unshim-wave2` (the "pre-decided" ledger rationale); the closing
  discussion of #614; PR #779's review thread.
- **History before 2026-03-20** was not fetched. The first commits of
  `src/doctrine`, `core/paths.py` and `specify_cli/glossary` are older.
- **Contradiction, unresolved.** `05_ownership_map.md` attributes the doctrine
  relocation to "Convergence #3881". The relocation commit is dated 2026-08-29 and
  tagged `(#3664)`, and public PR #3664 is the planning mission, merged
  2026-08-28. Most likely the code moved on the EXPERIMENTAL line and reached
  public `main` through #3881, with the commit's number referring to another
  tracker. [H] I did not verify this.
- **Contradiction, unresolved.** The manifest deletion shows in the path history
  under both `c0054153b9` (2026-09-06, PR #3888) and `a3af5a547c` (2026-09-07),
  whose message says it touches only `kitty-specs/`. Probably parallel history
  joined at the convergence. [H]
- **Evidence standard.** The classifications in section 3 are mine. The record
  uses "domain" only in epic #1666 and the engineering notes; no document classes
  the five packages as bounded contexts.

## 8. Recommendations

For the dispatcher's stream E. None is a decision.

1. [R] **Treat the description as the first liability, not the code.** The
   sentence "runtime and mission_runtime sit below `specify_cli`" (ledger comments,
   CLAUDE.md, the ownership map) is contradicted by the June 2026 model the
   packages were built to. Correcting the wording is within housekeeping authority
   only if it changes no gate; choosing between "peers with recorded outbound
   allowances" and "reopen inversion" is the Architect's.
2. [R] **Do not read the two ledgers as extraction debt without a decision that
   extraction is wanted.** No record after April 2026 asks for `runtime` or
   `mission_runtime` to stand alone. Purpose before proxy applies: shrinking a
   ledger is not a benefit by itself.
3. [R] **If disentangling is wanted, the documented move is the Shared Kernel
   one**: path and identity resolution going down, as epic #1666 named it. Stream B
   should first establish what `core.paths` and `_read_path_resolver` actually hold
   (the dispatch's "recover abstractions before relocating"), because the June note
   lists four modules under that name and treats them as one thing without showing
   that they are.
4. [R] **Retire or re-label `src/kernel/pyproject.toml`.** Its purpose (#3101) was
   closed as not planned on 2026-10-22, and its header still says "planned". This
   agrees with Evolutionary Bridge and adds the closure date.
5. [R] **Keep the three finished things out of scope**: the glossary boundary, the
   `mission_runtime` root-only rule, the charter consumer seam. Each was completed
   to recorded criteria.
6. [R] **Streams C and D should test the hypothesis where history gives it a
   foothold**, not across the whole wave: (a) anything that still asserts the
   layer position of the runtime pair beyond the ledgers; (b) residue of the
   cancelled wheels (docstrings, closure tests such as the
   `test_doctrine_wheel_closure.py` the August ADR mentions, if it survives);
   (c) gates written for the doctrine/charter boundary that now guard an
   intra-package line. I verified none of these as present.
