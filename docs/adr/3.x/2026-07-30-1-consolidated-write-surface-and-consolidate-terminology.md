---
title: 'ADR: CONSOLIDATED Write-Surface Wiring and `consolidate` as Canonical Lane-Consolidation Terminology'
description: 'Wires `TopologySurface.CONSOLIDATED` to the integrated tree with the phase derived internally, and fixes `consolidate` as the canonical word for the lane-consolidation sense.'
status: Accepted
doc_status: active
kind: ADR
date: '2026-07-30'
updated: '2026-12-13T00:00:00Z'
---

## Context and Problem Statement

PR #3076 shipped the write-side placement seam but deferred the CONSOLIDATED half of it.
ADR [2026-07-23-1](./2026-07-23-1-surface-vocabulary-two-domains-and-topology-surface-rename.md)
declared `TopologySurface.CONSOLIDATED` as a member and gave `translate_surface` a
**total** arm for it — every `TopologySurface` member has a translation entry, asserted
by `assert_surface_totality`. But `SurfaceLocations.consolidated` (the field that arm
reads) has never been populated in production: `translate_surface(CONSOLIDATED, …)`
raises `ValueError` rather than resolving anything, because no caller has ever supplied
the location. `resolve_placement_only` instead resolves PRIMARY-kind writes to the
mission's Target Ref (`target_branch`) unconditionally, regardless of lifecycle phase.

That gap is now load-bearing (issue #3033, P0). After a mission is consolidated
(lane-consolidation, "E1") and then published to trunk ("E2"), the Target Ref branch is
**deleted** — `spec-kitty merge`'s local consolidation only ever *keeps* lane branches
deleted, but the operator-driven publish-to-trunk step (PR + merge to the Primary Branch)
deletes the Target Ref itself. Post-consolidation evidence writes (an acceptance-matrix
verdict, a tracer finding, an issue-matrix update, a retrospective) still resolve against
that deleted ref, so `safe-commit`'s HEAD-vs-ref guard can never be satisfied and the
write fails or is refused. `spec-kitty review --mode post-merge` is the operator-visible
symptom; it performs no commit itself, so the fix is not there.

A second, narrower gap sits underneath the first: the codebase's overloaded `merge` (a
three-sense term already disambiguated by ADR
[2026-07-23-2](./2026-07-23-2-post-consolidation-deferral-and-external-enforcement.md) —
lane consolidation / branch integration / publish-to-origin) has **no single-word
canonical replacement** for the lane-consolidation sense. Every line of new code or prose
that needs to name that sense precisely has to reach for a multi-word disambiguating
phrase ("local lane consolidation") rather than one word, which is exactly the friction
that lets "merge" creep back in for that sense (mission #3080). This mission
(`post-merge-write-authoring-finish-01KYRRM5`) lands only the "do not make it worse"
**foundation** of #3080 — this ADR's terminology decision, a glossary update, and a CI
drift-ratchet guard — sequenced before any of the functional CONSOLIDATED-wiring work.
The full command/code/docs rename (`spec-kitty merge`, `MergeState`,
`baseline_merge_commit`, …) stays #3080; this ADR explicitly does not perform it.

## Decision Drivers

* **Single write resolver** (ADR [2026-06-24-1](./2026-06-24-1-kind-and-topology-aware-artifact-placement.md)
  C-006) — `resolve_placement_only` is the one write authority; the fix must not add a
  parallel/second resolver, and must not thread a phase parameter through
  `PlacementSeam.write_target` or `commit_for_mission` (both must independently
  re-derive the identical phase from the same durable signal).
* **Squash-robustness** — a squash publish-to-trunk rewrites history, so the E1
  consolidation commit is not a commit-ancestor of the Primary Branch tip; any resolution
  keyed on commit ancestry produces a false refusal on the common publish path.
* **Terminology precision, extended** — ADR 2026-07-23-2 already applies "always name
  the sense" discipline to `merge`; this ADR extends that discipline by giving the
  lane-consolidation sense a canonical single word, so future code and prose can comply
  cheaply instead of reaching for a phrase every time.
* **Scope discipline** (C-005, C-012) — land the CONSOLIDATED wiring and the terminology
  foundation without widening into the full #3080 rename or into per-artifact-kind
  branching inside the resolver (which would reintroduce the call-site kind-conditioning
  C-006 forbids).

## Decision Outcome

**Chosen: wire `TopologySurface.CONSOLIDATED` as the phase-resolved integrated-tree
surface, and adopt `consolidate` / `consolidation` as the canonical term for the
lane-consolidation sense.** Two decisions, recorded together because the second becomes
load-bearing exactly where the first makes it real: wiring CONSOLIDATED is the point at
which the codebase needs to say "the tree lane consolidation produced" precisely and
repeatedly, in artifact names, log messages, and error text.

### Decision 1 — CONSOLIDATED surface wiring (design)

`SurfaceLocations.consolidated` is populated so `translate_surface(CONSOLIDATED, …)`
resolves the *integrated tree*, wherever it currently lives:

1. **Phase is derived internally, inside `resolve_placement_only`.** No phase parameter
   is threaded through `PlacementSeam.write_target` or `commit_for_mission` — both
   re-derive the identical phase from the same durable `meta.json` signal
   (`baseline_merge_commit`, landed on the Target Ref at E1) plus the Target Ref's
   existence. This preserves the single-write-resolver invariant: a threaded parameter
   would let the probe and the materializer disagree (probe says "routable", commit
   resolves to the deleted Target Ref — a split-brain that reproduces #3073-shaped
   residue). `resolve_placement_only` is the only resolver that computes phase; it is an
   input the resolver derives, not a second resolver.
2. **E1 (lane-consolidated, Target Ref still exists):** `consolidated` = the Target Ref
   tree — the same tree PRIMARY-kind writes already resolve to today. No behavior change
   on this leg.
3. **E2 (published-to-trunk, Target Ref deleted):** `consolidated` = the
   **repository-root checkout**, gated by a **content-presence** predicate — the
   mission's own committed artifact tree is present at `HEAD` (e.g. via `git cat-file -e
   HEAD:kitty-specs/<mission_slug>/meta.json`, or an equivalent committed marker) —
   **not commit ancestry**. A squash publish-to-trunk rewrites history so the E1
   consolidation commit is not a commit-ancestor of the Primary Branch; content-presence
   succeeds regardless of commit topology (squash, rebase, or merge-commit), and it does
   not hard-code "main" — it accepts any checkout that carries the consolidated content.
4. **E2 disambiguation** — "Target Ref absent" alone does not mean E2: a *pre-
   consolidation* mission whose Target Ref was never materialized also has an absent
   branch. E2 requires `baseline_merge_commit` present **and** the Target Ref absent
   **and** terminal-completion evidence a consolidation produces (all work packages
   `done` in the status event log and/or `mission_number` assigned). The foundation
   reader `get_feature_target_branch` stays unrouted — the branch-existence probe lives
   in the phase reader this wiring adds, not in that reader.
5. **Off-checkout refusal (FR-006).** When the phase signal says "consolidated" but the
   content-presence check fails on the *current* checkout, the write refuses with a
   recovery instruction rather than forcing a checkout (C-004). The named recovery
   branch is **derived, not hard-coded and not a SHA**: it reads the same
   branch-derived default the codebase already uses elsewhere for "the Primary Branch,
   whatever it is called" (`git symbolic-ref refs/remotes/origin/HEAD`, the pattern
   already in production at `src/specify_cli/core/git_ops.py:_origin_head_branch` and
   `src/specify_cli/git/protection_policy.py`) — never a literal `"main"` string and
   never a commit SHA, so the message stays correct on a repository whose default branch
   is not `main`.
6. **E2 routing is scoped, not blanket** (operator HiC decision, recorded here for
   citability). The CONSOLIDATED-surface routing this ADR wires applies to
   PRIMARY-kind writes and to the three coord-partition kinds named in scope —
   `ISSUE_MATRIX`, `TRACER_FILE`, `ACCEPTANCE_MATRIX` — **only**. `STATUS_STATE` and
   `DECISION_LOG` are **not** re-routed to CONSOLIDATED in E2: although both kinds pass
   through the same shared `resolve_placement_only` (per C-005, sharing one resolver is
   the point, not an exception to it), their pre-mission resolution is left unchanged by
   this wiring. This is deliberately non-regressive (C-005): `DECISION_LOG` is
   in-mission and is not an E2 write target by design, and `STATUS_STATE`'s existing
   resolution is out of this mission's scope (`emit.py` placement-routing, #3071, is
   explicitly excluded). Scoping the CONSOLIDATED destination to the four named kinds,
   rather than making every shared-resolver caller inherit E2 routing implicitly, avoids
   the per-kind branching C-006 forbids while still keeping the two untouched kinds
   verifiably unaffected.
7. **No new field.** This is not a ref-swap around CONSOLIDATED and it introduces no new
   `merge_target_branch` field; `translate_surface`'s existing total arm for
   `CONSOLIDATED` already exists (ADR 2026-07-23-1) — this decision is its first
   production wiring.

This decision extends ADR 2026-07-23-2, which named the `post-consolidation` phase and
the `CONSOLIDATED` surface and wired only the acceptance-verification side (negative
invariants deferred to a post-consolidation Op); it did not wire the write-routing side.
It re-affirms ADR 2026-06-24-1's C-006 (single write resolver): CONSOLIDATED is populated
inside the existing resolver, not by a parallel one.

### Decision 2 — `consolidate` / `consolidation` is canonical for the lane-consolidation sense (terminology, #3080 foundation)

`consolidate` / `consolidation` becomes the **canonical term** for `merge` **Sense 1** —
the `spec-kitty merge` local operation that folds completed lane branches into the mission
branch (glossary: [Lane Consolidation](../../context/orchestration.md#lane-consolidation)).
The other two senses are unaffected and keep their existing canonical names:

* `merge` / "branch integration" stays canonical for `git merge`
  ([Branch Integration / Git Merge](../../context/orchestration.md#branch-integration--git-merge)).
* "publish" stays canonical for the operator-only push-to-origin step
  ([Publish to origin/main](../../context/orchestration.md#publish-to-originmain)).

The bare word "merge" for the lane-consolidation sense becomes a **legacy alias**:
existing occurrences are grandfathered (they do not need to be rewritten by this
mission), but new code, new symbols, and touched prose must say "consolidate" /
"consolidation" for this sense (boyscouting, C-012). This is the same disambiguation
discipline ADR 2026-07-23-2 already applied when it named `CONSOLIDATED` instead of
`MERGED` for the surface member — this ADR gives that same choice a canonical prose word.

**Foundation now, full rename in #3080.** This ADR and its accompanying glossary update
(FR-015) and CI drift-ratchet guard (FR-016) are the entire scope landed here. They do
**not** rename `spec-kitty merge`, `MergeState`, `baseline_merge_commit`, or any other
existing public symbol — that full command/code/docs rename is issue #3080's scope.
Landing it here would explode this mission's scope for no P0 benefit; the foundation
exists so the overload cannot get *worse* while #3080 is pending, not so it is fully
resolved today.

## Consequences

### Positive

* #3033 (P0) is fixed at its root: post-consolidation evidence writes resolve through a
  wired CONSOLIDATED surface instead of an unconditionally-resolved, possibly-deleted
  Target Ref.
* The fix is squash-robust: a squash publish-to-trunk does not produce a false refusal,
  because E2 resolution never depends on commit ancestry.
* `STATUS_STATE` / `DECISION_LOG` resolution is unchanged, so the shared-resolver
  consequence (C-005) is non-regressive by construction rather than by incidental luck.
* Future code and prose gain a canonical, single-word way to name the lane-consolidation
  sense, lowering the cost of complying with the terminology canon and making genuine new
  drift ("lane merge", "merge the lanes", …) visible to a CI gate (FR-016) instead of
  silently accumulating.
* No new abort path is introduced into consolidation (consistent with ADR 2026-07-23-2);
  the off-checkout case (Decision 1 §5) is a refusal at write time, not a consolidation-
  time gate.

### Negative / accepted trade-offs

* The lane-consolidation sense of "merge" remains legally present in existing code and
  prose until #3080 lands the full rename — this ADR accepts a grandfathered baseline
  rather than forcing an immediate, scope-exploding rewrite.
* The content-presence predicate (Decision 1 §3) is a git subprocess call, only paid on
  the E2 leg (Target Ref absent) — NFR-004 requires it add no new subprocess on the
  pre-consolidation happy path, which the phase-gating in §1/§4 satisfies by construction
  but which a future change to the predicate must preserve.

### Neutral

* `SurfaceLocations.consolidated` was already declared (a `Path | None` field) ahead of
  this ADR; wiring it does not change its type or its place in the dataclass.

## Alternatives considered

* **Record a new `merge_target_branch` / `consolidation_ref` field at E1 and swap the
  Target Ref for it at E2.** Rejected: unnecessary scope. The content-presence predicate
  needs no new durable field beyond `baseline_merge_commit`, which already exists; a
  ref-swap is also the shape C-002 explicitly forbids ("NOT a ref-swap around
  CONSOLIDATED").
* **Commit-ancestry check (`git merge-base --is-ancestor baseline_merge_commit HEAD`) for
  E2.** Rejected: breaks under a squash publish-to-trunk, the common publish mode — the
  exact false-negative this ADR's Decision 1 §3 exists to avoid.
* **`git branch --contains` to find the checkout.** Rejected: the merge-base is an
  ancestor of every descendant branch, so this is maximally ambiguous and cannot
  distinguish a valid CONSOLIDATED home from an unrelated descendant.
* **Route `STATUS_STATE` / `DECISION_LOG` to CONSOLIDATED in E2 for symmetry with the
  other four kinds.** Rejected: out of scope (C-005 excludes `emit.py` placement-routing,
  #3071) and `DECISION_LOG` is intentionally in-mission-only; routing them would be an
  unrequested behavior change smuggled in under "consistency."
* **Do the full #3080 rename now, alongside the CONSOLIDATED wiring.** Rejected: C-012
  is explicit that this mission lands only the tidy-first foundation; renaming
  `spec-kitty merge` / `MergeState` / `baseline_merge_commit` touches a much larger,
  independently-scoped surface (command help text, CLI flags, serialized state shapes)
  that belongs to #3080, not to a P0 write-routing fix.
* **Pick "integrate" instead of "consolidate" as the canonical word.** Rejected: "branch
  integration" is already the canonical name for `merge` Sense 2 (the `git merge` step);
  reusing "integrate" for Sense 1 would create a new overload instead of resolving one.

## Amendment 2026-12-13 — "the Target Ref still exists" no longer means "not yet published" (#8149)

**Problem.** Decision 1 §2-§4 split E1 from E2 on the Target Ref's existence alone. A feature
branch that merged into the Primary Branch by pull request and was kept therefore held its
Mission in E1 indefinitely. E1 kept the topology placement for coordination-partition writes, so an
`acceptance-verdict` (or any coordination write) after consolidation committed to a coordination
branch that nothing integrates again. It reported `committed` with exit 0 (#8149). With the
coordination branch torn down, the same write fell back to the Target Ref, was refused because
the Primary Branch was checked out, and left the matrix modified.

**Decision.** `resolve_lifecycle_phase` (still the one phase authority, Decision 1 §1) separates
three states after `baseline_merge_commit` is recorded and while the Target Ref exists:

1. **`CONSOLIDATING` (new).** Consolidation has not closed. Either a `consolidate` run is
   executing in this process (`mission_runtime.consolidation_run` marks the CLI and
   orchestrator-api entry points), or consolidate's transaction record
   (`.kittify/runtime/merge/<mission_id>/state.json`) is still open, or the Mission does not
   read as landed (`mission reopen` cleared `merged_at`). The run marker covers the steps
   before the claim opens the record: preflight, and a re-run that finishes a refused
   teardown, which integrates the retained coordination branch. This is consolidate's own late-bookkeeping
   window and an interrupted run that `--resume` finishes. The coordination branch is still
   projected onto the target, so the coordination placement is unchanged. The record layout's one
   home moves to `mission_runtime.landing.consolidation_runtime_dir`, which
   `specify_cli.consolidation.workspace` now delegates to, because `mission_runtime` may not
   import the consolidation package.
2. **`PUBLISHED` (E2), widened.** Consolidation has closed and the landing reached the Primary
   Branch. Either the Target Ref is the Primary Branch, or the Primary Branch tip (local, or its
   `origin` tracking ref, so a merge done on the remote counts before a pull) carries the
   Mission's `meta.json` with the same `baseline_merge_commit`. This is content presence, so a
   squash merge counts (§3). The original proof (Target Ref absent with terminal evidence, §4) is
   unchanged.
3. **`CONSOLIDATED` (E1), narrowed.** Consolidation has closed and the landing has not reached
   the Primary Branch.

**Placement once consolidation has closed** (`resolve_placement_only`, `PlacementSeam.write_dir`
and the readers agree, as before):

- **A coordination-kind write lands on the invoking checkout's branch** (operator ruling
  2026-12-13, after the supported journey was reproduced: a Mission targeting protected `main`
  could not record a later verdict at all). That branch must carry the Mission's landing: its
  `HEAD` holds the Mission's `meta.json` with the recorded `baseline_merge_commit`. That is
  content, never ref existence, so a topic branch made from the target or the Primary Branch
  qualifies under any name. The commit goes through the one direct post-consolidation path
  (`write_seam._commit_post_consolidation_write`), never the coordination router.
- This covers every coordination-partition kind: `ISSUE_MATRIX`, `TRACER_FILE`,
  `ACCEPTANCE_MATRIX`, `REVIEW_CYCLE`, the `STATUS_STATE` write and `DECISION_LOG`.
- **§6 is reversed for `DECISION_LOG` once consolidation has closed** (operator ruling
  2026-12-13, recorded on #8149). Nothing integrates the coordination branch again, so a
  decision-log write there would be stranded. Before the close, §6 is unchanged. The runtime
  decision-log writer follows `write_target(DECISION_LOG)`.
- PRIMARY kinds keep the §2/§3 placement: the Target Ref under E1, the Primary Branch under E2.
- **The rule holds for every topology** (operator ruling 2026-12-13, given during the landing
  pass). On a Mission without coordination topology (`single_branch`, `lanes`), these records
  are likewise committed on a topic branch after the close and not on the target branch: on a
  protected target the write refuses with `PROTECTED_BRANCH_REFUSED`, and from a topic branch
  that carries the landing it commits there. Pinned for the acceptance matrix, the issue
  matrix and the tracer on a published `single_branch` Mission; `lanes` takes the same path
  (the closed-phase gate is probed before the topology) and has no pin of its own.
- **One gate decides it for every entry point** (`commit_router.closed_phase_write_destination`,
  over `mission_runtime.assert_consolidated_write_checkout`): the write seam, the commit router
  (`commit_for_mission`, which also carries the `STATUS_STATE` and `REVIEW_CYCLE` writes),
  `spec-kitty safe-commit` and the runtime decision log. Protection reads the mission-scoped
  policy everywhere, so a `--commit-to-target` Mission's own target is not protected for its own
  writes. The router commits in the invoking checkout with the standard capability, so the commit
  guard checks protection a second time.
- **Refusals happen before anything is committed.** The write seam and the decision log refuse
  before anything is written; a router caller that wrote its file first keeps the restore it
  already had (`write_seam.restore_uncommitted_write`).
  - `CONSOLIDATED_CHECKOUT_MISMATCH` when the invoking branch does not carry the landing. It
    names a branch that does: the target, or the Primary Branch once published.
  - `PROTECTED_BRANCH_REFUSED` when the invoking branch is protected (for example `main`
    itself). It names the route: `git switch -c <topic>`, run again, integrate by pull request.
    The protected-flow capability of the direct commit path never bypasses this, and
    `spec-kitty safe-commit` of a coordination-kind file refuses with the same text.
  - **This reverses #3033's direct-to-`main` write for coordination kinds** (operator ruling
    2026-12-13, asked again once the conflict was found). Since #3033 a published Mission's
    coordination write committed onto protected `main` through `POST_CONSOLIDATION_WRITE`.
    It now refuses there. PRIMARY kinds keep that path unchanged.
  - `write_dir` and the readers never refuse. When the invoking branch does not carry the
    landing they fall back to the repository root checkout's consolidated surface.
- A commit the router refuses after staging restores the acceptance matrix, through the
  restore the issue-verdict writer used (`write_seam.restore_uncommitted_write`).
- Reads follow writes. `resolve_artifact_surface` (and through it `PlacementSeam.read_dir` and
  the accept gates) resolves these kinds in the same checkout, stamped `CONSOLIDATED`. The
  issue-matrix ref read follows `resolve_placement_only`. Neither reads a retained coordination
  branch. Coordination content written before the close is on the target already, through
  consolidate's projection. The `STATUS_STATE` read is unchanged (SC-005).
- Invariant: a write whose destination is a coordination branch that no later step integrates
  never reports `committed`.

**Not changed.** `PRE_CONSOLIDATION`, the Target-Ref-absent rules, PRIMARY-kind placement, an owned Mission's commit ref
(its fact reads no phase), and the off-checkout refusal (§5). The refusal now also says to bring
the Primary Branch up to date when the merge happened on the remote.

**Signals and their fallbacks.**
- **The consolidation record is per-clone, untracked runtime state.** Another clone sees no
  record, and a stale or abandoned record classifies the Mission CONSOLIDATING. Either way the
  fallback is the pre-#8149 coordination placement, never worse than before this amendment.
  `consolidate --abort` clears the record. A rollback that restored the target also removes the
  `baseline_merge_commit` its landing wrote, so the Mission reads PRE_CONSOLIDATION. A landing an
  earlier attempt verified is kept, so the Mission reads closed.
- **The origin tracking ref can be stale.** It only widens E2, which now decides only PRIMARY-kind
  placement and the readers' fallback. Coordination writes follow the invoking checkout's branch in
  both closed phases, so a stale ref never places one on a branch nothing integrates.

**Residuals.**
- The publish probe reads only the local Primary Branch and its `origin` tracking ref. A merge
  into an intermediate branch, a remote with another name, or no fetch keeps the Mission
  CONSOLIDATED, which affects PRIMARY-kind writes only (they go to the kept Target Ref).
- A coordination write from a topic branch that carries the landing commits there. It reaches
  the record only once that branch is integrated (by pull request), which is the operator's
  supported route on a protected Primary Branch.
- A Mission with a baseline but no `merged_at` (a legacy one, or reopened) and an abandoned
  consolidation record both stay CONSOLIDATING, on the old placement.
- **An abandoned record on a landed Mission is the original #8149 symptom.** The Mission has
  landed, its record (`.kittify/runtime/merge/<mission_id>/state.json`) is still open, and a
  coordination write from a topic branch commits to the coordination branch with exit 0. The
  placement is kept, because a `consolidate` re-run outside the run marker depends on it and
  the record alone cannot tell an interrupted run from an abandoned one. `agent
  acceptance-verdict` and `agent issue-verdict` print a warning on stderr in that state. It
  names the record, the branch written to and both ways out: `spec-kitty consolidate --resume`,
  or `--abort` and recording again from a topic branch. The other coordination writers do not
  warn.
- The CLI status writers (`move-task`, `agent status emit`) still cannot record after close. They
  refuse cleanly before writing (`DESTINATION_REF_NOT_FOUND`, a root-checkout protection check, or
  an "unregistered husk" message on E1), which predates this amendment (#8186).
- A raw `commit_for_mission` caller that writes its file before committing keeps it modified
  when the closed-phase gate refuses; the acceptance matrix and issue-verdict writers restore it.
- A mixed PRIMARY plus coordination batch still splits into one commit per partition. Its
  top-level status reports the caller-partition group's outcome, and the per-group outcomes are in
  `surfaces`. After close the coordination group lands on the invoking branch, while the PRIMARY
  group keeps the §2/§3 placement and may be refused.
- `accept --mode pr --merge-commit` records the landing in the middle of its run (#8161). On a
  default Mission settled to `lanes_with_coord`, the residual this amendment predicted does not
  occur. `accept` exits 0 with clean checkouts,
  commits its records (the landing record in `meta.json` included) on the Mission branch, which is
  also its coordination branch, and names `spec-kitty consolidate` as the route, which lands them
  on the target. Why the residual commit does not take the closed-phase path there is not
  established. Pinned through the real CLI by
  `tests/integration/test_8161_accept_pr_merge_commit_coordination.py`.

**Consequence.** An E1 Mission that was consolidated before this change, kept its coordination
branch and received coordination writes after the close has those commits stranded there. They
were never integrated, and they are no longer read as the Mission's state. `issue-verdict`'s
stranded-commit report (#7990) stays as a backstop.

## More Information

**Extends:** [2026-07-23-2 — Post-Consolidation Deferral and External Enforcement of
Negative Invariants](./2026-07-23-2-post-consolidation-deferral-and-external-enforcement.md)
(named `post-consolidation` / `CONSOLIDATED` and wired the acceptance-verification side;
this ADR wires the write-routing side and gives the lane-consolidation sense its
canonical word).

**Re-affirms:** [2026-06-24-1 — Kind- and Topology-Aware Artifact Placement](./2026-06-24-1-kind-and-topology-aware-artifact-placement.md)
C-006 (single write resolver — phase is derived inside `resolve_placement_only`, never a
second resolver, never a threaded parameter).

**Cites:** [2026-07-23-1 — Surface Vocabulary: Two Domains and `TopologySurface`
Rename](./2026-07-23-1-surface-vocabulary-two-domains-and-topology-surface-rename.md)
(declared `TopologySurface.CONSOLIDATED` and its total `translate_surface` arm, wired by
this ADR).

**Glossary:** [Lane Consolidation](../../context/orchestration.md#lane-consolidation)
canonicalizes `consolidate` / `consolidation` for this sense (FR-015); [Branch
Integration / Git Merge](../../context/orchestration.md#branch-integration--git-merge)
and [Publish to origin/main](../../context/orchestration.md#publish-to-originmain) are
unchanged.

**Issues:** [#3033](https://github.com/Priivacy-ai/spec-kitty/issues/3033) (P0 — post-
consolidation writes fail against a deleted Target Ref; Decision 1),
[#3073](https://github.com/Priivacy-ai/spec-kitty/issues/3073) (no-residue-on-refusal;
downstream of the CONSOLIDATED wiring, not this ADR's decision),
[#3080](https://github.com/Priivacy-ai/spec-kitty/issues/3080) (the full `consolidate`
rename; this ADR lands only its foundation — Decision 2), [#2653](https://github.com/Priivacy-ai/spec-kitty/issues/2653)
(the original `primary`/`merge` disambiguation this ADR's terminology decision extends).

**Mission:** `kitty-specs/post-merge-write-authoring-finish-01KYRRM5/` (WP01, FR-014/
FR-015/FR-016; the CONSOLIDATED wiring itself is executed by this mission's later work
packages — IC-03 through IC-07 of `plan.md`). Research: `research.md` D1-D5. Contract:
`contracts/authoring-commands.md` (Terminology foundation section).

**Canonical seams:** [`src/mission_runtime/resolution.py`](../../../src/mission_runtime/resolution.py)
(`resolve_placement_only`, `SurfaceLocations`, `translate_surface`,
`resolve_artifact_surface`), [`src/mission_runtime/artifacts.py`](../../../src/mission_runtime/artifacts.py)
(`TopologySurface.CONSOLIDATED`, `MissionArtifactKind`), [`src/specify_cli/coordination/write_seam.py`](../../../src/specify_cli/coordination/write_seam.py)
(post-consolidation write routing), [`src/specify_cli/core/git_ops.py`](../../../src/specify_cli/core/git_ops.py)
(`_origin_head_branch` — the existing `git symbolic-ref refs/remotes/origin/HEAD`
pattern the FR-006 recovery message reuses).
