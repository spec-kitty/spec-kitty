# Stream C, Phase II: decalcification (implementation)

Operation Unfinished Business, Phase II. 13 December 2026. Core pin:
`origin/main` at `80cb46df`. Implementation runner; mandate in `DISPATCH.md`
(Stream C). Evidence used: `../submission.md`, `../stream-D.md`, `../stream-C.md`.

**Labels.** [HE] historical evidence, [O] current observation (source read),
[RV] runtime verification (I ran it), [I] interpretation, [H] hypothesis,
[R] recommendation, [D] decision recorded by the operator.

**Method and limits.**
- I ran everything marked [RV] myself. No delegated workers.
- Review: the dispatcher relayed a fresh-context review of #8196 and of #8198
  (both APPROVE; same model family, separate session, with access to the
  branch). I did not see the reviews themselves, only the relayed findings,
  which are folded in. #8203 has not been reviewed.
- Eight dispatcher messages reached me late, in one batch, after #8203 was
  open. Work before that point followed the original brief only.
- The clone is shallow. I make no history claims from `git log`.
- Not run anywhere: `make test-full`, bare `tests/architectural/`, Windows.
- CI: #8196 and #8198 showed no failed check before their last push. #8203's
  first push had one failed shard (§4), fixed in its third commit. The runs for
  the last pushes were not finished when this was written.

## Result in one paragraph

[RV] The kernel, glossary and charter suites now run under the real root
conftest with every higher layer made unimportable: 1,136, 202 and 8,268 tests
pass where all of them errored in setup on `main`. That is better isolation,
not full independence: 46 kernel and 186 charter tests still import a higher
layer themselves. Seven budgets are back at their live size and nine stale
baseline rows are gone. A switch the harness
set for every test turned out to have no reader in the product; the harness and
fourteen fixtures that existed only to flip it are removed. Three draft PRs.
[I] The import-time pack read named in the mandate is a symptom, not the
coupling: the cost is the module graph, and it is not safely fixable in this
stream. CI path selection has one demonstrated gap (harness files select no
test shard); I changed nothing there.

## Draft PRs

| PR | Branch | Change | State |
|---|---|---|---|
| #8196 | `claude/ub2-harness-layer-independence` | Root seams patch on import in lower-layer suites; `tests/_factories` defers its application imports | Draft, 3 commits, review folded in; allocated to RC9 [D, relayed] |
| #8198 | `claude/ub2-baseline-drift` | 7 budgets set to live; 9 stale foreign-coverage rows removed; drain date described honestly | Draft, 2 commits, review folded in; allocated to RC9 [D, relayed] |
| #8203 | `claude/ub2-dead-saas-sync-flag` | Dead `SPEC_KITTY_ENABLE_SAAS_SYNC` setting removed from the root harness with 14 flag-only fixtures | Draft, 3 commits, not reviewed |

None is merged by me. None overlaps a stream A or B file. Overlap with Legacy
is stated per PR below.

## 1. Root conftest: the harness was the coupling (#8196)

**Baseline, reproduced** [RV]. Probe plugin (kept outside the repository):
remove the named layers from `sys.modules` at session start and block their
import. Fast tier.

| Suite | Blocked | `main` | #8196 |
|---|---|---|---|
| `tests/kernel` | all above kernel | 0 passed, 1,182 errors | 1,136 passed, 42 failed, 4 collection errors |
| `tests/glossary` | runtime, mission_runtime, specify_cli | 0 passed, 204 errors | 202 passed (1 not evidence, below) |
| `tests/charter` + `tests/charter_offering` | all above charter | 0 passed, 7,935 errors | 8,268 passed, 112 failed, 74 errors |

[RV] The kernel figure equals stream D's `--noconftest` figure, so the harness
no longer costs the kernel suite anything. [RV, found by the reviewer] One
glossary pass is vacuous: `test_legacy_specify_cli_glossary_shim_is_gone`
imports `specify_cli` and expects `ModuleNotFoundError`, which my block itself
raises. 201 glossary tests are independent, 1 is not. [RV, sample of three files] The
charter remainder is tests that import `specify_cli` or `mission_runtime`
themselves.

**What coupled them** [O]. Three autouse fixtures imported the module they
patch for every test in the tree: `specify_cli.cli.console`,
`specify_cli.core.context_validation`, `charter.activation._io`.

**Change.** In the four suites below the application the seams patch their
module if it is loaded, or at the moment a test loads it
(`tests/_support/on_import.py`). Other suites are unchanged. No seam is
removed. [HE, from review] The charter working-directory tripwire already had
an after-import loader proxy; the final version moves that proxy into
`on_import.py` and both use it, so no second mechanism and no modified loader
object.

**Two simpler designs tried and dropped** [RV].
- A plain `sys.modules` check left 34 tests unseamed when their file ran alone
  (the CLI is first imported inside the test body).
- A check of the test file's text for a higher layer's name missed imports
  carried by test helpers.

**Hidden inter-module test dependency found and fixed** [RV].
`tests/_factories/__init__.py` imported `mission_runtime` and the CLI at module
level. The charter-level helper `tests._factories.activation_ledger` (86
importers) therefore loaded the application. Deferring the two imports moved
the blocked charter figure from 7,716 to 8,268.

**Verification** [RV]. 10,940 passed on the four suites and harness tests;
`make test-fast` 3,287; 1,212 on the other factory importers; all 658 files of
the four suites pass alone under `FORCE_COLOR=3`, and a second probe found no
test whose loaded seam module was unpatched. Planted breaks: eager seams, and
a helper that drops late callbacks; both detected.

**My error, recorded.** The first push failed CI's always-on architectural
fast gate: the new tests deleted from `sys.modules` by hand, which
`test_no_manual_global_state_mutation.py` refuses. I had run the gates I
judged implicated and not that one. Fixed in a second commit; I then ran CI's
exact fast-gate command locally for every branch (824 or 825 passed).

**Left in the root conftest, on purpose** [O].
- `import specify_cli` at configure (wrong-checkout check). It also seeds
  `os.environ` from `.kitty.env`, home tier included, before the per-worker
  home is isolated. Replacing it would move that side effect. Filed by the
  dispatcher as #8197.
- `assert_pack_tree_current` imports `charter.offering.packs` at configure for
  every run. It is the #6451 guard.
- `runtime.next._tmp_namespace` at module level, for the session reaper. The
  module imports only `kernel`. [R, for stream A] It could live below
  `runtime`.
- The session-autouse `test_venv` fixture builds a virtual environment for
  every session, a kernel-only one included. Cached, it costs nothing
  measurable (one-test kernel run: 1.1 s wall).

**Not addressed.** [O] 49 kernel tests and about 190 charter tests are
consumer tests filed under the provider's suite. Moving them changes CI shard
membership.

## 2. Product behaviour as the coupling: `import specify_cli.status` (reported, not changed)

- [RV] The import loads 170 `charter` modules and 137 `specify_cli` modules
  and opens 34 files under `packs/built-in/`. Wall time about 0.9 s.
- [RV] Two module-scope values in `charter` read the pack at import:
  `charter/activation/activations.py:89` (`ALLOWED_MISSION_TYPES`) and
  `charter/activation/synthesizer/interview_mapping.py:182`.
- [RV] The read itself is about 30 ms. The cost is the module graph.
- [HE] The read is a recorded carve-out (C-012), pinned by
  `tests/charter/test_charter_import_time_io.py`. Its stated reason is that the
  value "must stay an importable frozenset VALUE for the unowned
  `test_activation_registry_schema.py`". [RV] That test file no longer exists.
  The constraint that generated the carve-out has lost its named consumer.
- [RV] The chain into `status` is `status/models.py` ->
  `specify_cli.mission_metadata` -> `charter.activation.api`. Deferring that
  one import changed nothing: the next carrier is
  `specify_cli/retrospective/generator.py`. Same 170 modules, same 34 reads.

[I] No single safe correction exists. The status value types reach charter
activation through at least two hub modules. This is stream A and B material
(`status/models.py` is in #8182). **Abandoned here**, for that reason and
because overturning a recorded carve-out is a decision, not housekeeping.
[R] When the carve-out is next touched, cite the missing test: the reason
given for it no longer holds.

## 3. Baseline drift (#8198)

- [RV] 29 enforced leaves in `_baselines.yaml`; 7 sat above live; all 7
  lowered. The largest: `destructive_op_allowlist` 61 against 10. I checked
  each gate: all seven bound hand-edited allowlists, where the cap is the only
  thing that makes growth cost a visible diff.
- [RV] Foreign-coverage baseline: 9 stale package rows removed
  (`truly_dark_packages` 16 to 15, `in_matrix_dark_packages` 21 to 13;
  `specify_cli.widen` is no longer a package).
- **Withdrawn after review** [D, relayed: dispatcher decision, operator
  ratified]. My first version added a test that failed on a stale row. It was
  new enforcement the governing ADR (`2026-09-26-1`, "shrink-only") does not
  establish, and it would have failed a change that gives a dark package its
  first test. The test, its helper and the helper's test are removed; a
  provenance note asks for a stale row to be removed when noticed. [I] I had
  weighed this and chosen wrongly: I treated nine stale rows as demonstrating
  the benefit of a check, when they demonstrated only the need for a one-time
  cleanup.
- [D, relayed] The caps are engineering budgets, not shrink-only ratchets:
  raising one with a reason is the ordinary response to a legitimate new
  entry, and no offsetting removal is expected. The PR says so on each edited
  line. The stale narrative above the destructive-op budget (entries the
  allowlist no longer holds) is replaced.
- [O] `ALLOWLIST_DRAIN_BY = "2026-12-31"` has no reader. The comment now says
  so. [I] I did not add a deadline check: a date-triggered failure on `main` is
  a consequence the operator has not chosen. #7310 is open and owns the drain;
  33 entries remain and the date is 18 days away.
- Verification [RV]: first version 3,585 passed on the implicated gates and
  `tests/ci`, `make test-fast` 3,287. Final version, on a local merge with
  `main` at `390f2df0`: 106 on the five files it touches or that read them,
  fast-gate partition 825; all 29 leaves equal live.
- Sequencing [relayed]: Legacy's #8172 removes three dead-symbol rows, so
  whichever lands second sets `allowlist_entries` to 219.

**Left, with reasons.**
- `dark_roots` keeps the stale row `next::specify_cli.runtime`. It is the
  non-vacuity sentinel of `test_foreign_coverage_guard.py` and sits in lines
  Legacy's draft #8172 edits.
- `own_root_ratios` floors sit below live (`agent` 0.025 against 0.39). The
  ratio is a proxy; I did not tighten it. The registry row `dossier` has no
  floor at all.
- Shrinkage in `_baselines.yaml` still only records a note, by design.

## 4. Obsolete fixtures and a dead switch (#8203)

- [RV] `SPEC_KITTY_ENABLE_SAAS_SYNC` has no reader in `src/**/*.py` and none in
  the installed dependencies. The modules the harness comment names as its
  readers (`saas_sync_config.py`, `saas_readiness.py`) do not exist.
- [O] The root conftest still set it at configure and again per test, "to keep
  legacy sync/auth tests enabled". 81 test files mention it.
- #8203 removes the two root settings and 14 autouse fixtures whose whole body
  set the flag. Their docstrings describe gates that no longer exist
  (`SAAS_SYNC_UNAUTHENTICATED`, a daemon-owner short circuit).
- Verification [RV], with the variable unset in the process environment:
  1,353 passed on the 71 test files that mention the flag (one failure there is
  environmental: `git show` of an old commit fails in this shallow clone, with
  or without the change); `tests/docs` 2,256; the 12 touched modules 173;
  `make test-fast` 3,287; fast-gate partition 824.
- **Incomplete:** `tests/integration` was stopped by a 25-minute limit at about
  92% (1,605 passed, 0 failed). `tests/e2e` was not run. Both lost one
  flag-only conftest fixture.
- **My second error, caught by CI** [RV]. The first push failed
  `module-tests (core_misc shard 3/5)`: one test in
  `tests/specify_cli/tool_surface/providers/test_agent_profiles.py` indexed
  `os.environ["SPEC_KITTY_ENABLE_SAAS_SYNC"]` to check that a profile assessment
  leaves the environment alone. It had passed in my multi-file run because a
  `scripts/docs` module collected in the same worker sets the variable at
  import. So "1,353 passed" above was not clean evidence: collection order had
  supplied the value. I reproduced the failure with the file run alone, changed
  the two reads to `os.environ.get` (the check is kept), and re-verified in
  isolation: 146 of 146 files pass alone with the variable unset (all 83 files
  of `tests/docs` and the 63 other files that mention it). [I] For a removal
  of ambient state, only one-process-per-file runs are evidence; a shared run
  can be held up by the very pollution being removed.
- No planted break: the change deletes writes of a variable with no reader,
  so there is no behaviour for a break to target. The evidence is the two
  searches and the unchanged assertions.
- [RV] A gate caught the removal at once: the manual global-state gate counts
  hand-written `os.environ` writes and fails on a count that is too high as
  well as too low. Its row and sealed cap went down by one in a second commit.
  [I] That gate is exact in both directions by its own recorded design. I do
  not generalise from it: the same idea on the dark-package lists was
  withdrawn (§3).

**Residue left, listed for a follow-up** [O].
- 49 `monkeypatch.setenv(...)` statements inside larger test functions and
  about 20 environment-dict entries. Inert.
- Test support that binds the flag to "0" in child processes
  (`tests/upgrade/preview_support/process.py`) and four tests that assert on
  that binding.
- `scripts/docs/check_cli_reference_freshness.py`, `check_docs_freshness.py`,
  `build_cli_reference.py` and `_typer_walker.py` require or set the flag; two
  exit with an environment error when it was not preset.
- User-facing pages still document it (`docs/api/environment-variables.md`,
  `docs/development/contributing.md`, `docs/development/how-to/cloud-session-setup.md`),
  and `tests/docs/test_env_var_scope_warning.py` asserts one of them names it.
- `.github/workflows/ci-windows.yml` sets it.

[I] The documentation part is user-facing: the reference documents a variable
that does nothing. [relayed] The dispatcher classed the whole residue as
routine removal of retired hosted-surface residue (#6164) and asked for one
follow-up PR after #8203, with a changelog fragment. **Not done in this
session**; the inventory above is its starting point.

**Other items seen, not changed.**
- [O] `tests/charter/synthesizer/test_synthesis_lock.py::test_restamp_warns_and_skips_when_git_is_unusable`
  calls `monkeypatch.undo()` in its body, which also drops the harness seams
  for the rest of that test. Same on `main`.
- [HE] Phase I class (4) items stand as they were: the dossier-sync no-op in
  `status/__init__.py` and its single test, and the `schema_utils` re-export.
  `status/__init__.py` is in stream B's area now; not attempted.
- [O] Stream D's private-name finding (9 tests import
  `_mid8_from_primary_meta`): no sweep, as D recommended.

## 5. CI selection by path pattern: cost and gaps (report only)

Read from `scripts/ci/gate_selection.py`, the registry and the recorded shard
timings; selection simulated with `select_modules` [RV]. One real run
inspected: the checks on #8196.

**Cost** [RV]. 20 module rows, 41 shards, 7,346 recorded test-seconds in all.
Selected for one changed file:

| Changed file | Rows selected | Recorded seconds |
|---|---|---|
| `src/kernel/clock.py` | kernel, core_misc, unit | 743 (10%) |
| `src/charter/activation/api.py` | charter | 1,098 (15%) |
| `src/glossary/attachment.py` | glossary | 3 |
| `src/mission_runtime/resolution.py` | execution_context, next | 826 (11%) |
| `src/specify_cli/status/store.py` | status, core_misc, execution_context, unit | 1,582 (22%) |
| `src/specify_cli/mission_metadata.py` | missions | 14 |
| `tests/conftest.py`, `tests/_support/**`, `tests/_factories/**`, `tests/utils.py`, `pytest.ini`, `pyproject.toml` | none | 0 |

**Gap 1, demonstrated** [RV]. A change to the root conftest, the shared test
support or `pytest.ini` selects no module row. #8196 changes how every test in
four suites is set up, and its CI ran the architectural battery and no
`module-tests` shard. `tests/_support` is an out-of-matrix directory, so the
new test file there runs only in the nightly.

**Gap 2, known and recorded** [RV, approximate: registry globs matched by
prefix]. A lower-layer change does not select most rows whose own source
imports that layer:
- `kernel`: 19 rows import it, 16 not selected (among them consolidation,
  2,109 s, and charter, 1,098 s).
- `charter.activation`: 17 import it, 16 not selected.
- `mission_runtime`: 17 import it, 15 not selected.
- `glossary`: 10 import it, none selected.
[HE] The registry's fan-out comments record that this was repaired case by
case after nightly reds (#6221, #6166). The nightly runs everything.

[I] Gap 2 is a trade of per-PR minutes against nightly latency. I have no
data on how many nightly reds a wider selection would have caught, so the
benefit of changing it is not demonstrated. **No change made.**

[R] Gap 1 is different in kind: the files in question affect every suite, and
changes to them are rare. Selecting all rows when `tests/conftest.py`,
`tests/_support/**` or `pytest.ini` changes would cost about 41 shards on
those few PRs. It is a router change in files the CI owner and RC9 work
depend on, so I report it and did not make it. Until then, a harness PR needs
a manual `CI Modules` run in `full` mode before landing; #8196 says so.

## 6. Abandoned or disproved

| Item | Why |
|---|---|
| Replace `import specify_cli` in `pytest_configure` with a spec lookup | It would move the `.kitty.env` seeding to after home isolation: a behaviour change |
| Gate the seams on `sys.modules` alone | 34 tests lose the console seam when run alone [RV] |
| Gate the seams on the test file's text | Blind to imports carried by test helpers [RV] |
| Make the mission-type vocabulary lazy | Recorded carve-out; charter code; and it would not remove the coupling (§2) [RV] |
| Defer `mission_metadata`'s charter import | No effect; another carrier takes over [RV] |
| Deadline check for the read-door drain date | Enforcement nobody chose |
| Tighten `own_root_ratios` | Proxy metric |
| Remove the `dark_roots` stale row | Collides with Legacy #8172 |
| Sweep all 81 files that mention the dead flag | Not attempted in #8203 so it stays reviewable; requested as a follow-up (§8) |
| Stale-row hard fail for the dark-package lists | Built, then withdrawn on review: enforcement the ADR does not establish (§3) |
| Patch `exec_module` on the loader object | Replaced on review by the proxy the tripwire already had (§1) |
| Change CI selection | Benefit shown for one gap only, in router files others own |
| Move consumer tests out of the lower-layer suites | Changes shard membership and coverage attribution |

## 7. For the operator or dispatcher

1. #8196 and #8198: review folded in. [R] #8203 still wants a fresh-context
   review. For #8196 one `CI Modules` run in `full` mode before landing (the
   dispatcher reports it has asked the lander for this).
2. Drain date (2026-12-31, #7310): no date-triggered gate [relayed, dispatcher,
   under Purpose before proxy]. The comment-only change stands.
3. `SPEC_KITTY_ENABLE_SAAS_SYNC` residue: follow-up PR requested, not done.
7. The three PRs are still drafts. The relaxation "flip ready after closeout
   and green CI" reached me only as a relayed message, and my brief says
   draft, so I left the flip to the dispatcher. History is not squashed: a
   rewrite of a pushed branch was refused in this session.
4. Sequencing with Legacy: after #8172 lands, drop the stale `dark_roots` row
   and move the sentinel; set `allowlist_entries` to 219 in whichever lands
   second.
5. For streams A and B: the C-012 carve-out's stated reason is gone (§2);
   `runtime.next._tmp_namespace` depends on `kernel` only (§1).
6. Router rule for harness files (§5, gap 1): the dispatcher is filing it as
   an issue.

## 8. Asked of this stream and not done

| Item | State |
|---|---|
| Follow-up PR for the flag residue (docs, four scripts, `ci-windows.yml`, about 70 test bindings, changelog fragment) | Not started. Inventory in §4 |
| #7155 tests and gates items (for example the unratcheted C901 whole-file exemption baseline) | Not started. The message arrived late |
| Doc Kitty 0.8.0 assessment (#8155) | Not started; it was conditional on capacity |
| Remove the `import specify_cli.status` pack dependency if incidental | Investigated: incidental, through the module graph, with no single safe cut (§2). Not removed |
| Closeout: squash history, rebase, flip ready | Not done; see §7 item 4a |

## Commit trailer note

The first commit of #8196 carries the session's standard co-author trailer,
which names the assistant product. An amend was refused in this session.
Every later commit omits the product name.

## Addendum: after the final summary (same day)

Later dispatcher messages added the "Paw and Claw" commission (retire
compensating mechanisms instead of tuning them). What I did and did not do:

- [relayed] #8196 and #8198 were flipped to ready by the dispatcher; the
  lander squashes at landing. #8203 goes to the lander's review squad.
- [RV] #8202 (stream A's header rewording, handed to me) is consistent with
  #8198 and not redundant; a trial merge of the two heads is clean. Unchanged.
- [RV] Open Packs pin: core pins built-in at `a79c3631`; open-packs `main` is
  804 commits ahead (300 or more changed files). The Purpose-before-proxy
  directive is on open-packs `main` and absent from core's fetched trees;
  open-packs #402 is an open draft. [R] Bump later, as its own allocated PR:
  the content ships to every consumer, and core already binds the directive
  through `CLAUDE.md`. Not verified: digest, `requires_core`, a trial vendor.
- Status to charter chain, for allocation: carrier one is
  `status/models.py` -> `mission_metadata` -> `charter.activation.api`
  (`read_mission_type`, one use). Carrier two is `status/models.py` ->
  `retrospective.schema`, whose package root imports `generator.py`, which
  imports the activation API. [RV] Deferring carrier one alone changed nothing;
  both together were not tried.

**Retiring the size ratchet: stopped before starting, escalated.** The
dispatcher approved one PR deleting `tests/architectural/test_ratchet_baselines.py`,
`_baselines.yaml`, `own_root_ratios`, the stale drain promises and the quota
text, as routine removal. Scoping it showed it is not routine [O]:

- The charter's **"Burn-down Policy (binding per HiC §5a.2 / C-004)"**
  (`.kittify/charter/charter.md`, about line 788) says every mutable
  architectural allowlist "is governed by a baseline in
  `tests/architectural/_baselines.yaml`. Growth above baseline FAILS CI", and
  clause (b) sets the Cat-7 quota ("shrinks by >= 2 entries per major release;
  target 0 by 4.0"). Deleting the file and the quota text removes what a
  binding charter section requires.
- ADR `2026-09-30-1` (allowlist ratchets are priced debt) is built on the same
  file.
- 49 files outside reports and archives name the file or the meta-test,
  among them five gate modules, a how-to and the CI gate reference.

[I] This is a change to a governance contract. The commission itself says to
escalate those, and the charter can only be amended by the operator. No branch
was created and nothing was changed. [R] The operator decides whether to amend
the Burn-down Policy; the removal PR follows that amendment, on top of #8198.
Reducing #8202 to its `AGENTS.md` bullet depends on the same decision and was
not done.

Handed to a fresh runner with this file as the brief: the flag-residue
follow-up PR (§4), the retire-first baseline work once the charter question is
answered, the reachability guard against the package-root rule, the #7155
items, the Doc Kitty #8155 assessment.
