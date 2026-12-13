# Stream C: parallel implementation tracks

Operation Unfinished Business, 13 December 2026. Core pin: `origin/main` at
`80cb46df`. `spec-kitty-events` 11.5.0 as installed from the lockfile.

**Labels.** [HE] historical evidence, [O] current observation (source read),
[RV] runtime verification (I or a delegate ran it), [I] interpretation,
[H] hypothesis, [R] recommendation.

**Method and its limits.**
- I ran the transition and mission-discovery probes myself. Three delegated
  read-only workers (same model, fresh context, no shared conclusions) covered
  activation, facades and ledgers, and status models. Their [RV] claims are
  theirs; I re-ran only the ones marked "re-run" below. They are not an
  independent review of this record.
- The clone is shallow (about 50 commits). History claims rest on in-file
  comments, ADRs and the changelog, not on `git log`.
- The Events Java service (`RowRules.java`) is in `spec-kitty-events`, which
  this session could not read. The "third copy" of transition legality is not
  examined here.
- Issue state (#6535, #7310, #6195) was not checked on the tracker.

**Coexistence classes.** (1) different responsibilities; (2) active
compatibility or recovery obligation; (3) legitimate transition; (4) redundant
but harmless; (5) avoidable liability.

## Verdict on the hypothesis

[I] **Partly confirmed, mostly disproved in the form stated.** The form
"extraction left a new implementation beside its unretired predecessor" holds
in three places: the status value types copied into Events, the two
mission-template discovery walks, and the second SPDD activation reader. It
does not hold for the areas the dispatch named as prime suspects: the
activation ledger and its legacy reader, the two status emit shells, the
`specify_cli.status` and `charter` facades, `kind_vocabulary`, and the kept
below-floor migrations each carry a distinct responsibility or a recorded
obligation.

[I] The more common pattern is different from the hypothesis: **a transition
whose exit condition lost its date or its owner**, not a forgotten
predecessor. Five of the candidates below are that.

## 1. Transition legality: the copies agree on edges and disagree on force

The Evolutionary Bridge reported three copies and "no edge-table diff was
made". The diff, for the two Python copies:

- [RV] Core's derived edge set (`status/transitions.py:53`, from the `WPState`
  objects) has 29 edges. The Events mirror (`spec_kitty_events/status.py:605`)
  has 30. The only difference is the package-only initial edge
  `(None, planned)`. **The edge tables are equal.**
- [RV] **The rules around the table are not equal.** Events' `validate_transition`
  refuses, without `force`, four backward edges that are in its own table: the
  "review-rejection family" `in_progress|for_review|in_review|approved -> planned`
  (`status.py:651-658`, `:711-721`). Core's state machine accepts three of
  those unforced, given evidence.
- [O] Core defers to the Events rule in one place only: the `move-task` planner
  (`cli/commands/agent/tasks_transition_core.py:253-293`, `:386-394`), which
  promotes the row to `force=True` when Events requires it.
- [RV] The status pipeline itself does not defer. A direct
  `emit_status_transition(... to_lane="planned", reason=...)` from
  `in_progress` wrote a row with `force: false`. Events' validator calls that
  row invalid; Core's fold accepts it.
- [O] The stated reason for the deference is stale: the comments name "the
  SaaS ingestion endpoint" and rejection "at sync" (`:262-270`, `:387-392`),
  a transport removed in #6164.

[I] Class (3), with a real semantic fork inside it. "Three copies, one stale
pin, not yet a shown disagreement" should now read: **equal edge tables, a
shown disagreement on when force is required, reconciled in one command and
nowhere else.** `force` is not incidental here: the approved bound and the
hollow-review warning count forced transitions.

[H] If the write service is bound to the launcher (#6195) and enforces the
Events rule, writers other than `move-task` that take these edges unforced
would be refused. I did not enumerate which production writers do; the probe
shows the pipeline permits it.

[R] This belongs with the open allocation "who holds transition legality"
(Evolutionary Bridge §5 step 1). The edge-table diff asked for in step 4 is
done for the Python pair; the remaining diff is the force and guard rules, and
the Java copy.

## 2. Mission-template discovery: two walks, opposite order for two tiers

- [O] `runtime/next/_internal_runtime/discovery.py:205-245` (`_build_tiers`,
  called "Walk A" in the code) orders tiers
  `explicit, env, project_override, project_legacy, org, user_global, project_config, builtin`.
- [O] `runtime/next/runtime_bridge_io.py:643-683` (`_runtime_template_key`,
  "Walk B") orders them
  `..., org, project_config, user_global, builtin` (and built-in before
  user-global for `software-dev`).
- [RV] With the same mission key in a `mission_packs` pack and in
  `~/.kittify/missions/`, Walk B returned the pack's file and Walk A marked the
  user-global file as selected. Same key, two answers.
- [RV] Walk A reads `mission.yaml` only. Against the built-in pack it returns
  no missions and four warnings ("Mission template has no steps"): the runtime
  templates are the `mission-runtime.yaml` sidecars that only Walk B resolves.
- [O] Callers: Walk B feeds `spec-kitty next`; Walk A feeds the custom-mission
  validator (`mission_loader/validator.py:89`), key lookups in the engine
  (`engine.py:194`) and `load_mission_template` by key.
- [O] Each walk has its own `_project_config_pack_paths` with different error
  behaviour: Walk B returns `[]` on unreadable YAML, Walk A raises.
- [HE] `docs/api/missions.md:520,611` and `CHANGELOG.md:8954` document Walk A's
  order as the order `next` follows. Walk B's own docstring states the other.
- [HE] The divergence is known: `tests/runtime/test_bridge_io.py:556-566` calls
  it "a pre-existing, out-of-scope divergence", and the org tier was added to
  four resolver sites by hand with a parity test for that one tier.

[I] Class (5). This is the clearest case of the hypothesis: the internalised
`spec-kitty-runtime` discovery kept beside the bridge's own resolver, with a
parity test for the tier that was added later and none for the tiers that
already differed.

[H] User-visible effect (a custom mission validated against one file and run
from another) is plausible but not reproduced end to end.

[R] Not housekeeping: unifying the order changes which file wins. It needs a
ruling on the intended order first; the documentation and the code disagree,
so one of them is wrong today either way.

## 3. Status value types: Core's originals beside the copy that moved to Events

Delegate findings, not re-run:

- [O] `spec_kitty_events/diary.py:10-14` says it "was moved verbatim from the
  CLI". Core kept the originals in `status/models.py`.
- [RV] `RepoEvidence`, `VerificationResult`, `ReviewApproval`, `DoneEvidence`,
  `ReviewResult` are textually identical and distinct objects. `StatusEvent`
  differs by one Core-only field (`reason_source`).
- [RV] Three `Lane` enums exist: Core (11 members), `diary.Lane` (the same 11)
  and `spec_kitty_events.status.Lane` (10, no `uninitialized`).
- [O] No conversion layer: Core dataclasses are passed duck-typed into the
  Events fold (`status/reducer.py:205`).
- [O] Counterexample inside the same file: `GuardContext`,
  `TransitionRequest`, the snapshot's `retrospective` and `schema_version`,
  and the post-fold projections are Core-only and have their own job.

[I] Class (3) for the value types, drifting to (5): the fold was single-sourced
(a real removal, as the Evolutionary Bridge said) but the types it folds were
not. Duck typing means a field added on one side is not a type error on the
other. Class (1) for the guard and request types.

[R] Not housekeeping. Enum identity and `isinstance` checks make this a
contract change with Events.

## 4. Activation: one reader with a legacy branch, plus one real second reader

Delegate findings; the first probe is theirs:

- [O] There is one resolver (`kernel/activation_ledger_store.py:319-349`). The
  ledger and the legacy keys are mutually exclusive by construction; stray
  legacy keys beside a ledger are a doctor error.
- [RV] The legacy read is not upgrade-only. An unmigrated project (legacy keys,
  no ledger) resolves to the legacy source in ordinary commands, and deny
  writes refuse.
- [HE] That is the recorded design: ADR `2026-10-19-1` amendment, with a named
  exit (#6535).

[I] Class (3) with a named exit. **This disproves the hypothesis for the
candidate the dispatch named**: the legacy reader is a branch of the new
reader, kept for a stated population, not a parallel mechanism.

- [O] `charter/offering/spdd_reasons/activation.py:215-240` is a second reader
  with its own copy of the key set, self-described as "a second, independent
  implementation" because the offering may not import activation. A parity
  test holds the two together, with a documented carve-out.

[I] Class (5), narrow: the layer rule generated the duplicate.

- [O] `charter.activation.kind_vocabulary` is 686 lines and owns the
  artifact-id resolver. Only its kind-token set is a re-export. Class (1).
  `CLAUDE.md` describes the re-export and not the module.
- [HE] The "four activation homes" are four different facts (artifact
  allow/deny; declared packs; catalog languages; context activations), named
  in `docs/architecture/activation-ledger-and-charter-contract.md:142`.
  Class (1). They are "four" only against the charter contract's single
  `ActivationConfig`.
- [RV] Two import doors are in use: 38 files import through
  `charter.activation.api`, 78 reach internals, and 21 symbols are imported
  through both. The objects are identical, so there is no semantic fork.
- [RV] The boundary baseline is exact in both directions (a new reach fails, a
  stale row fails) and holds **227** entries. The cap file still records 231.

[I] The door pair is class (3) whose exit lost its date: the baseline's drain
target is "4.0.0 GA", and the charter note of 2026-12-10 moved the seam work
to the successor architecture.

## 5. Facades and re-exports: mostly obligations

Delegate findings, not re-run:

- `specify_cli.status` is a required door: an architectural test forbids
  submodule imports outside an exempt list. Class (1).
- The `src/charter/*.py` facades carry the runtime -> charter -> offering
  boundary and each has src importers. Class (2).
- `consolidation/reconciliation.py` (265 lines, no logic) is class (3) with no
  written exit: 8 src files import through it, 6 import the split modules
  directly, and about 63 test files reference it. It also passes
  underscore-private names to `orchestrator_api`. Removing it changes import
  paths only, but the risk is test patches that stop intercepting.
- Class (4), small, marker-less re-exports of moved code with live importers:
  `charter/offering/shared/schema_utils.py` (its docstring tells new callers to
  import elsewhere), `core/atomic.py`, `core/no_follow.py`.
- Class (4): `status/__init__.py:949-957` returns a no-op for two retired
  dossier-sync names ("3.2.6 import seam"). No src importer; one test file
  exists only to exercise it.

[I] For import facades the hypothesis is disproved: the ones that look like
shims are gates.

## 6. Capability gates and row shapes

- [RV, re-run] `status/emit.py` detected at import time whether Events has the
  genesis lane. The lane arrived in Events 6.0.0 [HE: the module's own
  comment]; the dependency floor is 11.5.0 (`pyproject.toml:80`). The skip
  branch could not run, and two tests forced the flag false to reach it.
  Class (4), expired by its own comment. **Removed in the draft PR below.**
- [RV, delegate] The neighbouring resolved-binding gate is dead the other way
  round: `WPResolvedBindingChanged` does not exist in Events 11.5.0, so the
  supported arm never runs outside monkeypatched tests. The comment expects it
  in "6.2.0". Class (5) or (3) depending on whether Events still plans the
  event. [R] Ask the Events owner; do not remove on this evidence.
- [RV, delegate] Lifecycle rows (not lane rows): a freshly written
  `WPCreated` row is reported as needing migration by
  `migrate_lifecycle_envelope`'s own dry run. This confirms the Evolutionary
  Bridge F1 claim at runtime and narrows it to lifecycle rows. Lane rows have
  one shape. Class (5).
- [RV, delegate] Frontmatter `lane` is not migration-only: with an existing
  `lane:` key the emit shells rewrite it, and
  `mission_finalize_bootstrap.py:680,729` reads the authored value. Class (3);
  `CLAUDE.md` overstates its retirement.
- [RV, delegate] `feature_slug` is read as a fallback and never written.
  Class (2): the obligation is to old logs on disk, and it also sits in the
  Events contract.

## 7. Counterexamples: things that look parallel and are not

- [O] `src/runtime` (mission control loop) and `src/specify_cli/runtime`
  (user-global `~/.kittify` home management) share a name and nothing else.
- [O] `runtime/next/discovery.py` (claimable-WP preview) and
  `_internal_runtime/discovery.py` (template discovery) likewise.
- [O] The two status emit shells are a flat and a transactional shell over one
  pipeline that validates once. Class (1).
- [O] `status.json` is regenerated from the log; no reader treating it as lane
  authority was found (not exhaustive).
- [O] Every migration kept below the 3.2.7 floor carries a line naming the
  responsibility that keeps it (`order_manifest.txt:25-47`). Two are superseded
  no-ops kept because other shipped migrations import their helpers, and
  shipped migrations may not be edited. Class (2), by policy. The Evolutionary
  Bridge's F1 objection to line 47 stands separately.
- [HE] Switchyard's "runtime imports a migration for ordinary work" (SO-14) is
  no longer true: only migrations import `m_0_9_1_complete_lane_migration`.
- [RV, delegate] The dead-symbol allowlist (222 entries, per-entry stale
  verdicts) and the layer outbound ledgers (exact, stale-entry tests) are
  healthy. They are not letting violations persist unseen.

## 8. Baselines that report adherence while stale (for stream D)

Delegate findings; only the 227/231 figure was cross-checked by a second
delegate:

- [RV] `.github/ci-foreign-coverage-baseline.json` is growth-only with no stale
  check. It records 21 in-matrix dark packages against 13 live, including one
  package that no longer exists, and ratio floors far below live values
  (`agent` 0.025 against 0.39).
- [RV] `tests/architectural/_baselines.yaml` fails on growth and only warns on
  shrinkage. Seven caps sit above live (for example
  `destructive_op_allowlist` 61 against 10).
- [O] The status read-door allowlist names a drain date, 2026-12-31, that no
  code compares with today. 33 entries remain.

[I] These are slack, not parallel tracks. Where the owning gate has its own
exact stale check the slack is harmless; the foreign-coverage baseline has
none.

## Housekeeping prepared

One draft PR, branch `claude/ub-genesis-fanout-gate`, from `origin/main`
(draft PR #8166).

- **Liability removed:** an import-time flag that could only be true, its
  unreachable skip branch, and two tests that existed to force it false.
- **Behaviour preserved:** [RV] the flag evaluates true on the pinned floor;
  the remaining test checks, against the installed package and with no patch,
  that a `genesis -> planned` seed reaches a registered handler; a planted
  early return for genesis makes it fail.
- **Tests run:** `tests/status tests/specify_cli/status` 2865 passed, 7
  skipped; `make test-fast` 3284 passed, 7 skipped.
- **Overlap:** [O] none of the five open PRs (#8162, #8159, #8128, #8115,
  #7975) touches `status/emit.py` or `tests/status/test_emit.py`.
- **Not verified:** nothing outside this repository was checked for imports of
  the removed private flag.

I prepared nothing else. Each remaining class (4) item is small and safe on
this evidence, but they were found by delegates and I did not re-verify them:
the dossier-sync no-op, the `schema_utils` re-export, and the cap numbers.
[R] Candidates for the next housekeeping pass after an independent check.

## Not housekeeping: needs a decision

| Item | Why it needs a ruling |
|---|---|
| Force rule fork (§1) | Part of "who holds transition legality" |
| Discovery walk order (§2) | Changes which file wins; docs and code disagree |
| Status value types (§3) | Contract change with Events |
| Lifecycle row shape (§6) | Tied to F1 and #8095 |
| Resolved-binding gate (§6) | Depends on Events' plans |
| Activation door drain (§4) | Its date was moved by the charter note |

## Reconciliation with earlier records

- **Evolutionary Bridge §4 item 1:** refined (edge tables equal; force rule
  differs; deference is per command, not per pipeline).
- **Evolutionary Bridge §4 "competing mechanisms":** "four activation homes"
  are four facts, not four mechanisms; "status in three stores" is one
  authority, one derived file and one mirror still written under a condition.
  "Five pack-path resolvers" was not recounted; §2 is the material case found.
- **Evolutionary Bridge F1:** confirmed at runtime for lifecycle rows.
- **Hidden Treasure / Switchyard:** SO-14 is resolved on `main`; the duplicate
  `SINGLE_BRANCH_*` evidence codes (SO-11) are unchanged
  (`consolidation/wp_evidence.py:100-114`) and are a deliberate alias map
  (class (2): `single_branch` keeps its published codes).
- **Decalcification:** two commits on `main` today (`80cb46df`, `2a6842bb`)
  removed three re-export shims and a census guard. Nothing here repeats them.

## Addendum: leads from stream A (same day)

The dispatcher relayed stream A's pointers after this record was first pushed.
I followed three and accept the fourth.

**Agreed with A.** [O] No leftover glossary or `next` shim was found by any
probe here; §5 already reads the facades as gates. `core.paths` and
`_read_path_resolver` were not examined in this stream and nothing here
contradicts treating them as an intended shared kernel.

**Doctrine-era duplicate: two asset resolvers.** This is a sixth confirmed
case, and it sits beside §2.
- [RV] `charter/offering/resolver.py` (402 lines) and
  `specify_cli/runtime/resolver.py` (846 lines) both define `_resolve_asset`,
  `resolve_template`, `resolve_command`, `resolve_mission` and four helpers.
  Text similarity per function: four helpers identical (1.00, one 0.90),
  `resolve_template` and `resolve_command` 0.93, `resolve_mission` 0.82,
  `_resolve_asset` 0.77.
- [HE] `specify_cli/runtime/resolver.py:28-38` records that the duplicated
  enum and result types were unified in April 2026 after about 30 CI failures
  from two class identities. The function bodies were not unified.
- [O] Both are live: the offering copy through `charter/activation/resolver.py:70-74`,
  the CLI copy through `runtime_bridge.py:953`, `mission.py:580` and
  `show_origin.py`. The CLI copy has grown beyond the other (configured
  templates, URN resolution).
- [HE] `tests/runtime/test_bridge_io.py:556-566` counts these two plus the two
  discovery walks as "four sites" that had to gain the org tier by hand.

[I] Class (5) for the shared tier walk; class (1) for the CLI-only additions.
Together with §2 this is one finding: **four hand-synchronised copies of
"which mission asset wins"**, with a parity test for one tier.

**Cancelled-wheel leftovers.**
- [O] `src/kernel/pyproject.toml` calls itself dormant groundwork for the
  kernel -> charter wheel cutover (#3101) and declares `dependencies = []`
  and "Zero-dependency".
- [RV] Kernel imports `platformdirs`, `re2` and `ruamel` (AST scan of
  `src/kernel`). The manifest is wrong as written; this reproduces the
  Evolutionary Bridge observation.
- [O] Two mechanisms exist only because the file exists: a wheel `exclude`
  entry (`pyproject.toml:165-169`) and
  `tests/cross_cutting/packaging/test_packaging_safety.py:157-193`. That test
  also checks four paths of the deleted doctrine wheel, which its own
  docstring calls "inert ... vacuously satisfied".
- [HE] ADR `2026-08-02-1` (status Accepted, active) says kernel, doctrine and
  charter wheels cut over together, never in stages. The doctrine manifest was
  deleted and charter extraction was superseded (`CLAUDE.md`, Modularity
  SSOT). By that ADR's own rule the kernel wheel cannot cut over alone.
- [O] `charter/offering/api.py:1-9` still titles itself the public surface
  "for the `spec-kitty-doctrine` wheel", while `CLAUDE.md` now names the same
  module as Core's seam to the charter service. One module, two stated
  purposes; the first is gone.

[I] Class (5), small: a compensating exclude and test for a manifest with no
planned use. [R] Removing the manifest, its exclude line and the five checked
paths is behaviour-preserving for the shipped wheel, but it touches packaging
gates and contradicts an Accepted ADR's text, so it needs the ADR amended or
superseded first. Not prepared.

## Addendum 2: classifications requested by stream B

Stream B (`stream-B.md` §5.3 and §7) asked for the nine repository-root entry
points and the two `meta.json` reader paths on the five-way scale.

### The nine repository-root entry points

[RV] I ran seven of them from six starting points in a disposable fixture
(main checkout root and subdirectory, linked worktree, a submodule without
`.kittify`, a plain git repository without `.kittify`, a `.kittify` directory
with no git), with `SPECIFY_REPO_ROOT` unset. The other two were read only.

| Entry point | What it answers | Class |
|---|---|---|
| `core.paths.locate_project_root` | Which project am I in? Env override, then `.git` pointer walk, then `.kittify` marker. Returns `None`. | (1) |
| `core.paths.resolve_canonical_root` | Same question from the file system only, no env override, no marker fallback. Raises. | (3), see below |
| `charter.resolution.resolve_canonical_repo_root` | Which main checkout owns this git common directory? Asks git. Raises outside a repository. | (1) for charter's layer; (5) where it disagrees, see below |
| `core.paths.get_main_repo_root` | Given a checkout root, follow its worktree pointer. No walk: from a subdirectory it returns the subdirectory [RV]. | (1), a primitive under the others |
| `kernel.git_topology.git_common_dir` | The shared `.git` directory, not a root. | (1), a primitive |
| `task_utils.find_repo_root` | `locate_project_root` plus a plain-git fallback, raising the task CLI's error type. | (4), adapter |
| `core.project_resolver.locate_project_root` | A deferred-import delegate to the `core.paths` function, kept for import-cycle safety. 4 src importers. | (4) |
| `workspace.root_resolver` (re-export of `resolve_canonical_root`) | Re-export left after its own duplicate parser was collapsed. Its docstring states the exit: "re-point before delete". 5 import sites still use it. | (3), exit stated and not taken |
| `charter.activation._project_root_candidates.resolve_project_root` | Not a repository root at all: the project pack layer directory. | (1), name collision only |

`get_status_read_root` is not on B's list but belongs beside them: it
returns the current worktree on purpose (#984). Class (1).

**Where they agree.** [RV] From a main checkout, its subdirectory, a linked
worktree and a plain git repository, every discovery function returned the
same root.

**Where they disagree.**
- [RV] **Submodule without `.kittify` inside a project.** The file walkers
  (`locate_project_root`, `resolve_canonical_root`, `find_repo_root`) returned
  the superproject. `charter.resolution.resolve_canonical_repo_root` returned
  the submodule. Both are documented choices: `core/paths.py:419-423` keeps
  walking past a non-worktree pointer without a marker;
  `charter/resolution.py:102-110` says "never the superproject" (#2011,
  #5353). Two root authorities with opposite rules for one case.
- [RV] **`.kittify` with no git.** The marker-based functions return the
  directory; the git-based ones raise. [I] Different questions, and the
  migration runner already models it (`requires_git_repository`). Not a
  defect.

[I] So the nine are **three real resolvers, two primitives, three adapters or
re-exports and one unrelated function**. The hypothesis holds for the pair
`core.paths` vs `charter.resolution`: the charter layer cannot import
`specify_cli`, so it grew its own canonical-root resolver on a different
mechanism (git, not file parsing). The layer rule generated the duplicate, as
with the SPDD activation reader (§4). The two `core.paths` functions are a
transition inside one module: `resolve_canonical_root` is called "the single
worktree-pointer parser" while `locate_project_root` still walks beside it
with an env override and a marker fallback the other lacks.

[H] The plain-git fallback in `find_repo_root` may be unreachable, because
`locate_project_root` already returned the plain repository in the probe. Not
verified against every input.

[R] The submodule disagreement needs a ruling on which answer is intended
before any consolidation. The two class (4) adapters and the class (3)
re-export are safe to drain mechanically, but that is import-path churn across
status and migration modules that RC9 work also touches. Not prepared.

*Fixture note:* a seventh starting point (a worktree subdirectory) used a
directory that did not exist in the worktree; its row is discarded.

### The two `meta.json` reader paths

- [O] `core.paths.load_meta_fail_closed` answers "decode this directory's
  `meta.json`, typed error on corruption, `None` when absent". It delegates to
  the one parser `mission_metadata.load_meta`, which delegates to the one
  decoder `kernel.meta_decode`.
- [O] `_read_path_resolver.read_primary_meta` answers "which directory holds
  this Mission's primary `meta.json`" (root checkout, topic-branch holder,
  planning-branch holder, canonicalised handle) and then **calls
  `load_meta_fail_closed`** (`_read_path_resolver.py:869,886`).
- [O] `literal_primary_meta` in the same module uses the silent adapter
  `load_meta_or_empty` on purpose: the write-lock key must never raise.
- [O] `task_utils.support.load_meta` is a path-signature adapter over the same
  parser and says so.

[I] **Class (1). Not parallel tracks.** One decoder, one parser, and adapters
that differ by stated error contract; the second "reader path" is a locator
stacked on the first. This disproves the hypothesis for `meta.json`. The cost
stream B saw is real but different: location logic and decoding are imported
from two hub modules, which is B's finding, not a duplicate.
