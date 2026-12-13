# Stream D: verification architecture and calcification

Operation Unfinished Business, Custodian Laboratory. 13 December 2026.
Fresh-context research worker. Core pinned at `origin/main` `80cb46dfe`.

Labels: **[HE]** historical evidence, **[O]** current observation (source read),
**[RV]** runtime verification (executed here), **[I]** interpretation,
**[H]** hypothesis, **[R]** recommendation.

## Verdict on the hypothesis

The hypothesis was: incomplete extraction left parallel implementation tracks
whose coexistence the test framework enforces unnecessarily.

**Mostly disproved for the test framework; confirmed in two specific places.**

- **Disproved.** The lower layers are tested as real, separate obligations.
  `kernel`, `charter` and `glossary` import and run their own tests with every
  higher layer made unimportable [RV]. A private rename in `mission_runtime`
  broke 9 of 1,116 tests [RV]. Decalcification Phase I already retired the
  redundant and wording-only gates [HE].
- **Confirmed, 1.** The two "shrink-only" outbound ledgers report adherence
  while the violation they describe roughly doubled [HE][RV].
- **Confirmed, 2.** One duplicated resolver was held in place by a parity test
  instead of being removed. Fixed in draft PR #8167 [RV].
- **A different problem than the one hypothesised.** What binds the modules
  together in verification is the shared test harness, not parallel history:
  the root `conftest.py` makes every test in every layer depend on
  `specify_cli`, `charter` and `runtime` [RV].

## 1. The outbound ledgers report shrinkage while the inversion grows

`tests/architectural/test_layer_rules.py` holds two ledgers of allowed upward
imports: `mission_runtime -> specify_cli` and `runtime -> specify_cli`. Each is
described as shrink-only, with a stale-entry check and a size cap in
`_baselines.yaml` [O].

Each entry is a first-level subpackage name (`core`, `status`, ...), not an
import site. Any number of new imports from an already listed subpackage pass
[O].

Import statements into `specify_cli`, counted by one AST script over `src/` at
four commits from the gate's own history [HE][RV]:

| Commit (date) | `mission_runtime`: imports / files / ledger rows | `runtime`: imports / files / ledger rows |
|---|---|---|
| `855000444c` (2026-07-08, mission_runtime ledger lands) | 46 / 2 / 10 | 63 / 8 / ungated |
| `c0054153b9` (2026-09-06, runtime ledger lands) | 72 / 4 / 10 | 93 / 15 / 23 |
| `b89f353c89` (2026-10-09) | 86 / 6 / 10 | 107 / 19 / 22 |
| `80cb46dfe` (2026-12-13, main) | 93 / 7 / 10 | 131 / 18 / 22 |

- `mission_runtime` upward imports doubled (46 to 93) under a ledger whose row
  count never moved. The ledger's own comment still says the edges live in
  `resolution.py` "plus a single edge in `artifacts.py`"; they are in 7 files.
- `runtime` went from 93 to 131 while its ledger "shrank" from 23 to 22 rows.
- 49 of the 131 `runtime` imports are at module level, not deferred.

**Counterfactual [RV].** On a throwaway branch I added six new function-local
upward imports (three in `mission_runtime/read_dir_degrade.py`, which had none;
three in `runtime/next/run_lock.py`, which had none), all from listed
subpackages. `test_layer_rules.py`, `test_ratchet_baselines.py` and
`test_mission_runtime_surface.py`: 133 passed, 0 failed.

**Second counterfactual [RV].** The same edges at module level created a real
import cycle (`ImportError: cannot import name 'WP_ID_PATTERN' from partially
initialized module`). The layer gate and the cold-import surface test still
passed. Two tests in `test_ratchet_baselines.py` failed, only because they
happen to import a sibling gate module in an order that trips the cycle. The
detection was incidental.

[I] The ledgers protect one real thing: no upward import into a subpackage not
yet listed (this includes the hard ban on `specify_cli.cli`). They do not
measure, cap or shrink the inversion. The landscape statement "runtime and
mission_runtime sit below specify_cli" is reported green while it is false and
getting less true. This is the "ledger lets a violation persist while
reporting adherence" case the dispatch asked about.

**Counterexample: a ledger that works [O][HE].** The charter activation
boundary baseline (`charter_activation_boundary_baseline.yaml`) is keyed by
exact `(file, module)` pair. A new reach fails and a drained row fails. It
holds 227 rows today, down from 235 (the cap in `_baselines.yaml` still says
231; see the addendum). Granularity is the difference, not the ledger idea.

[O] Drain dates are prose only. `ALLOWLIST_DRAIN_BY = "2026-12-31"` in
`test_status_read_single_door.py` is a constant nothing reads (33 rows
remain). The activation baseline says "Drain target: 4.0.0 GA", which the
charter note of 2026-12-10 moved out of Legacy scope. [I] Not a defect in
itself; the comments now state obligations no one holds.

[R] Do not add a new gate. Choose one:
1. Say what the two ledgers are: a subpackage allowlist, not a shrink-only
   ratchet. Correct the comments, `CLAUDE.md` ("shrink-only ... outbound
   ledgers") and the landscape wording. Cost: documentation only.
2. If the inversion is meant to shrink, rekey the two ledgers by
   `(file, module)` pair, as the activation baseline already is. This reuses
   an existing mechanism and freezes today's 93 and 131.

Either is a decision for the Architect; option 2 touches files RC9 work also
touches (`src/runtime/next/**`), so it is not housekeeping.

## 2. Independent modules: can they be tested independently?

Probe [RV]: a pytest plugin removed the named higher layers from
`sys.modules` at session start and blocked their import. Fast tier only
(`-m "not slow"`).

| Suite | Blocked | With root `conftest.py` | With `--noconftest` |
|---|---|---|---|
| `tests/kernel` | everything above kernel | 0 passed, 1,182 errors | 1,136 passed, 45 failed, 4 collection errors |
| `tests/glossary` | runtime, mission_runtime, specify_cli | 0 passed, 204 errors | 202 passed, 1 failed |
| `tests/charter` + `tests/charter_offering` | everything above charter | not run | 7,342 passed, 236 failed, 368 errors |

Standalone import with `specify_cli` blocked [RV]: `kernel`, `charter`,
`charter.offering.api`, `charter.activation.api` and `glossary` import and load
nothing above them. `import mission_runtime` fails. `runtime` and
`runtime.next` import only because the roots are lazy.

What this shows:

- **The layer claims for kernel, charter and glossary are true at runtime**, not
  only in the static gate. This supports the Evolutionary Bridge
  recommendation to retain those gates.
- **The harness is the coupling.** Before any test runs, the root
  `tests/conftest.py` has imported 94 modules from `charter`, `runtime` and
  `specify_cli` (it imports `runtime.next._tmp_namespace` at module level and
  `specify_cli`, `charter.activation._io` and CLI modules inside autouse
  fixtures). With it loaded, no layer's suite can run without the whole
  application. The Evolutionary Bridge synthesis rated kernel "extractable,
  with caveats"; this is a caveat it did not record.
- **The remaining failures are mostly placement, not parallel history.** In
  `tests/kernel`, 49 tests need a higher layer. I read six of the files: they
  test that `specify_cli` callers agree with or are wired to a kernel
  authority (`test_user_dirs_convergence.py`, `test_user_dirs_legacy_wiring.py`,
  `test_content_digest.py`, `test_byte_identity_mapping.py`). These are
  meaningful guarantees; they are consumer tests filed under the provider. One
  was a true parallel track (section 3).
- For charter, 216 of the non-passing tests need a higher layer; 273 errors
  are fixtures from the dropped conftest and say nothing about coupling.

[I] "Independently testable" holds for the test bodies of kernel, glossary and
most of charter, and fails for the harness. For `mission_runtime` and `runtime`
it fails by construction: they cannot be imported without `specify_cli`, so
their suites are application integration suites whatever directory they live
in.

**CI selection [O].** `scripts/ci/gate_selection.py` and
`.github/ci-module-registry.yml` select by hand-maintained path globs and
fan-out tables, not by the import graph. CI "modules" are not the layers:
`src/mission_runtime/**` and `src/runtime/next/**` are roots of both `next` and
`execution_context`; `src/kernel/**` selects `kernel`, `core_misc` and `unit`.
A kernel change therefore does not run, per pull request, the suites of most
kernel consumers (for example `consolidation`, which depends on `kernel.git`);
the nightly does. The fan-out comments record that this was repaired case by
case after reds reached the nightly (#6221, #6166). [I] The layering is
verified as a boundary but not used as a selection rule. That is a known,
recorded trade-off, not calcification.

## 3. Old and new implementations: distinct obligations or parallel history?

**Confirmed case, fixed [RV].** `specify_cli.paths.get_runtime_root()` and
`kernel.paths.get_runtime_state_root()` each held the same resolution rule.
They diverged once; `tests/kernel/test_runtime_root_resolver_parity.py` was
added to keep the copies equal. The `specify_cli` module already imported
`kernel.paths`, so nothing forced a copy. The parity test also stubs both
platform switches, so it could never see the one input on which the copies
differ (`sys.platform` on one side, `os.name` on the other).

Counterfactual: replacing the copy with a call to the kernel resolver failed 7
of 259 tests. All 7 simulated Windows through the copy's own private switch
(`windows_paths._current_platform`, `sys.platform`) or its `platformdirs`
module attribute. None failed on a resolved directory in a consistent
simulation. One further test (`..._falls_back_when_platformdirs_breaks`) kept
passing for the wrong reason: its expected value equals the POSIX default.

**Draft PR #8167** (`claude/ub-runtime-root-single-resolver`): the copy is
removed, the tests drive the kernel seam, the weak fallback test pins
`Path.home()`, the parity cases stay with literal expectations. Negative
control: a disagreeing rule fails 16 tests. Runs: 1,431 and 613 passed on the
blast radius, 70 on the implicated gates, `make test-fast` 3,287 passed.
Not run: Windows CI. One reviewable difference: the Windows decision for the
directory now comes from `os.name == "nt"`. No open pull request touches these
files (#8162, #8159, #8128, #8115, #7975 checked).

**Not parallel history [O].** The other old/new pairs I examined are one
implementation plus a re-export, with tests on the canonical side:
`resolve_mid8` (moved to `mission_runtime.identity`, re-exported by
`specify_cli.lanes.branch_naming`); the charter facades. The "shim is gone"
tests (`test_legacy_specify_cli_glossary_shim_is_gone` and its siblings) are
permanent absence checks. [I] They cost little and guard a real regression
(a silent re-introduction), though the same repository also has a generic
retired-subsystem gate; whether both are needed was Phase I's question and I
did not reopen it.

## 4. Structural attachment: private names and incidental structure

Counterfactual [RV]: renamed the private helper
`mission_runtime.resolution._mid8_from_primary_meta` consistently across
`src/`. `tests/mission_runtime` plus every test naming it: 1,107 passed, 9
failed. All 9 are `ImportError` on the private name. The behaviour they check
(a malformed `meta.json` degrades to an empty mid8) is meaningful; the anchor
is incidental.

[O] Scale of the same pattern, by grep (approximate, not a verdict per test):

- `mission_runtime`: the root-only import rule is enforced for `src/` only.
  79 test files import its submodules directly (446 use the root); 33 import
  private names.
- `runtime`: 43 string-patch sites on 16 private attributes.
- `kernel`: none patched; 6 private-name imports.

[I] This disproves heavy structural attachment for these modules: under 1% of
the affected tests moved with a private rename. The attachment that exists is
concentrated in tests of fail-closed helpers that have no public entry point.
[R] No sweep. When such a helper is next changed, test it through the public
function that calls it.

## 5. Reconciliation with earlier records

- **Decalcification Phase I [HE].** Commit `2ac72f0ee4` (2026-12-10) retired
  gates with a retired subject, a stronger twin or a wording-only check, and
  `80cb46dfe` removed three expired shims. I found no further gate of those
  classes in the layer, ledger and boundary files I read, and did not repeat
  that survey.
- **Operation Switchyard.** Its findings on CI-structure gates (SO-17, moved
  to AD-10) and the shim-registry doctor (SO-8, parked) stand; nothing here
  changes them.
- **Evolutionary Bridge.** Confirms its counts on main: 93 `mission_runtime`
  imports (my AST count: 1 at module top level, where the synthesis says 3;
  the difference is likely class-body or `TYPE_CHECKING` placement and was not
  resolved) and 131 `runtime` imports. Adds the history: these are not frozen
  exceptions, they grew under the ledger. Adds the harness caveat to kernel's
  extractability.

## 6. What stays unverified

- The blocked-layer probe ran the fast tier only, on Linux, and removed the
  root conftest wholesale; a per-layer conftest was not attempted.
- Private-name counts are grep counts. Only one rename was executed.
- `tests/runtime` and `tests/mission_runtime` were not probed under a block,
  because the packages cannot be imported without `specify_cli`.
- CI selection was read from source; no workflow run was inspected.
- Contract tests of the Events and Charter services were not examined; they
  live in other repositories.
- I did not examine `tests/architectural` beyond the layer, ledger, baseline
  and boundary files named above (it holds 282 test files).

## 7. Recommendations

1. [R] Review draft PR #8167 through the lab dispatcher's independent review.
   Low risk, outside RC9 files.
2. [R] Architect decision on the two outbound ledgers: rename them honestly,
   or rekey by `(file, module)`. Until then, do not cite them as evidence that
   the inversion is contained.
3. [R] Record in the extractability assessment that the root test harness
   imports the application for every layer. If any layer is ever to be built
   or tested alone, the harness is the first thing to split; no change is
   proposed now.
4. [R] No action on absence tests, private-name tests or CI selection.

## Method note

Research on `origin/main`. Counterfactuals on local branches
(`throwaway/ub-d-cf1`, `-cf3`, `-cf4`), never pushed, since deleted or
superseded by the PR branch. No test was weakened to make an experiment pass.
No issue was mutated. `make test-full` and bare `tests/architectural/` were
not run.

## Addendum: leads passed on by streams A, B and C

Checked after the record above was sent. Same pin.

**Confirmed [RV]**

- **Caps above live values (C).** Of the 29 enforced leaves in
  `_baselines.yaml`, 7 sit above the live size of what they cap. By design a
  shrink only records a note, so the cap keeps headroom for new entries:

  | Leaf | Cap | Live |
  |---|---|---|
  | `test_mutation_ownership_routing.destructive_op_allowlist` | 61 | 10 |
  | `test_no_dead_symbols.widened_grandfathered_470` | 75 | 64 |
  | `test_no_dead_symbols.allowlist_entries` | 226 | 222 |
  | `test_runtime_charter_activation_boundary.boundary_baseline` | 231 | 227 |
  | `test_no_dead_modules` categories 2, 3, 5 | 3, 2, 3 | 2, 0, 1 |

  [I] Where the gate also checks exact rows (the activation boundary does),
  the loose cap costs nothing. Where the cap is the only bound, it is not a
  ratchet: the destructive-operation allowlist could take 51 new entries
  before its cap objects. Whether its own gate checks entries exactly was not
  examined.
- **Foreign-coverage baseline (C).** `.github/ci-foreign-coverage-baseline.json`
  calls every field shrink-only, and the guard fails only on new members.
  Nothing removes a stale one: `in_matrix_dark_packages` records 21 against 13
  live, and recorded names no longer exist as packages (`kernel.schema_utils`,
  `specify_cli.text_sanitization`, `specify_cli.widen`, `charter.profiles`,
  the root `next::specify_cli.runtime`). A package that returns under a
  recorded name would be accepted as already dark.
- **Drain date (C).** Confirmed in section 1: nothing reads it.
- **Ledgers cap names, not edges (B).** Confirmed by the section 1
  experiments. They also force no import to stay, except that removing the
  last import from a listed subpackage fails the stale-entry check until the
  row is deleted.
- **`import specify_cli.status` reads the built-in pack (B).** The import
  opens 34 YAML files under `packs/built-in/` and loads 170 `charter` modules.
  With `packs/built-in` moved aside, the import raises `BuiltInPackMissing`;
  `kernel`, `charter` and `glossary` still import. So every test that imports
  `specify_cli.status` needs `make sync-packs` for the import alone, whatever
  it tests. I did not count how many status tests need the pack for any other
  reason.

**Layer position of runtime and mission_runtime (A, lead a) [O].** No test
asserts it apart from the two ledgers. `test_layer_rules.py` checks that
kernel, charter and glossary import nothing above them, and that charter does
not import glossary, runtime or mission_runtime. The "below specify_cli"
position exists only as prose: the `landscape` fixture docstring, the ledger
comments, `CLAUDE.md` and four pages under `docs/architecture/`. With A's
finding that upward imports were allowed from the start, [I] the description
is what drifted, not the code; this strengthens option 1 in section 1.

**Cancelled-wheel leftovers (A, lead b) [O].**

- `src/kernel/pyproject.toml` remains, marked dormant, with
  `dependencies = []`. Its only verification is a slow packaging test that it
  does not leak into the CLI wheel; the same test still lists four deleted
  doctrine files, which its own docstring calls "vacuously satisfied".
- No wheel-closure test survives; `test_doctrine_wheel_closure.py` is cited
  only in comments.
- The `charter.offering.api` docstring still calls itself the surface "for
  the `spec-kitty-doctrine` wheel" and "not a runtime door", while `CLAUDE.md`
  and the charter name it core's seam for offering reads. No module outside
  `src/charter/` imports it.

[R] These are small, coherent housekeeping (delete or correct the manifest,
drop the four inert keys, correct the docstring), but each states a direction
that ADR `2026-10-16-1` governs, so the wording is the Architect's. Not
attempted.

**Hub module paths (B) [O].** No architectural gate pins
`specify_cli.core.paths` as a path. Tests string-patch attributes on it at 25
sites in 13 files, and on `missions._read_path_resolver` at 5 sites in 4
files; `test_trio_seam_only.py` names the resolver's path as a literal.
[I] Moving either hub would break those tests on the path alone, a few dozen
edits, small beside the 341 and 201 source imports B reported. Not run as an
experiment.

**Not checked**

- (A, lead c) Charter gates that now guard a line inside one package: the
  offering/activation gates are intra-`charter` since the doctrine move. They
  match a boundary an accepted ADR still names, so I read them as intended; no
  counterfactual was run.
- (C) The "pre-existing, out-of-scope" comment on mission-template discovery
  walk order: I could not find it by that wording and did not check whether a
  test pins either order.
- Draft PR #8166 (C, `status/emit.py`) does not overlap #8167.
