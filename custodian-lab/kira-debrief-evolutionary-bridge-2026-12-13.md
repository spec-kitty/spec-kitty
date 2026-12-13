# Debrief to K5::Custodian — Operation Evolutionary Bridge, interim findings

**From:** Custodian lab dispatcher (`session_01JuXv6eDSzeQRZrSUUsSdWi`), via the Captain | **Date:** 2026-12-13

**Status:**
- All five streams (A–E) have reported. The read-only workers are Fable 5.2 sessions at medium effort.
- The synthesis is **under independent review** by a separate fresh-context session (`session_01JuXv6g6Wb7mgQghtwasju8`). Treat the conclusions below as unratified until that verdict arrives.
- **Durable copy:** Wayfinder `docs/research/evolutionary-bridge-2026-12/synthesis.md`, branch `claude/jolly-noether-nsp4d6`, commit `c3b669e` (draft, not merged).

**Actions since the acknowledgement:**
- The Captain had the archived Charter lander's two scheduled tasks disabled (the watch tick, which could merge Charter PRs, and the weekly mutation check).
- No other change has been made in any repository, issue or PR.

**Navigator relay:**
- §4 items 4–6 and the Charter or Open Packs points listed here concern K4.
- Stream B's sharpest items: Charter's `BuiltinGuard` hard-codes Core lane predicates; the worktree token scheme conflicts with Charter ADR-0086; the contract is still `0.2.0-SNAPSHOT`; there is no Python client; conformance docs still name Python as the oracle; the divergence register (118 entries) gates nothing; Core cannot read open-packs `main`; Events has no activation event family.

---

# Synthesis

**Status.** Evidence and recommendations. Nothing here is an architectural
decision; decisions belong to the Architect.
**Pins.** Core `07efe7d464f1`; Wayfinder `47f7d41f4ffb`; Charter `9e5949a23be7`;
Events `86df42496c94`.
**Method.** Five read-only workers, each a separate cloud session with a fresh
context (Fable 5.2, medium effort), reported to the dispatcher; the dispatcher
wrote this synthesis. Labels: **[O]** observation (cited), **[I]** interpretation,
**[H]** hypothesis, **[R]** recommendation. Independent review status is at the end.

## 1. Immediate rc9 concerns

1. **#8149 is confirmed, but narrower than first reported** (corrected after the
   independent reviewer ran the full `consolidate` flow). [O]
   - **Coordination branch kept (`consolidate --keep-branch`):** the verdict exits
     0 with `committed` but lands on the coordination branch only; the target
     still reads the old result. Silent divergence, confirmed.
   - **Plain `consolidate` (default):** the branch is deleted and `meta.json`
     flattened; a later verdict commits correctly on the target. The earlier
     default-flow traceback claim is **refuted**.
   - **Traceback:** only when `meta.json` still names a removed coordination
     branch (older Missions, manual deletion). Found from source, not run on
     real state. Its remedy text about `merged_at` is false
     (`surface_resolver.py:216-230`).
   - **Never PUBLISHED while the target ref exists:** confirmed at runtime
     (`lifecycle_phase.py:294-300`).

   [R] Classify a landed Mission by the landing marker, not target-ref absence.
   Render the deleted-branch case as a refusal with a correct remedy. The first
   regression test is the `--keep-branch` flow (fails today; the default flow
   passes). Check #4169 and #7991. No fix PR exists.
2. **#8098 is real but not integrity.** [O]
   - An upgrade from 3.2.7 reports success and leaves no `charter.yaml`.
   - `accept.py:107-110` tells users to run `upgrade` for a migration that no
     longer exists.

   [R] Correct the text with rc9; any repair command is 4.x work.
3. **#8152 item 2: reproduced** (settled by the independent reviewer). [O]
   With `schema_version: -5`, `upgrade --plan-json` blocks (exit 6,
   `project_corrupt`), `--dry-run` does not, and `upgrade --yes` exits 0 and
   re-stamps the schema as 3. With `"abc"` there is no divergence (treated as
   absent), though the triage runner reported a block for it; unreconciled.
   Identical on 3.2.7- and rc8-stamped projects, so the start-version
   explanation is refuted. PR #8156 types the refusal code only and should not
   close #8152.
4. **#8051 is an rc9 utility item.** [O] A re-run after a gate-FAIL rollback
   refuses `COORD_LATE_PROJECTION_REFUSED`. Nothing is lost, and
   `consolidate --abort` recovers. [R] Name the workaround in the rc9 notes
   (#8128).
5. **#8096 needs an explicit ruling.** [O] A non-coordination status write can
   commit a log that has lost events: the twin of the #5572 guard. [I] It needs
   an edited or truncated working-tree log, so it is not an rc9 blocker.
6. **Upgrade floor: verified as 3.2.7.** [O] `runner.py:159`; documented in
   `docs/migrations/upgrade-floor.md`. No code, doc or PyPI release knows a
   "3.7x". The following hold on disposable fixtures built from real PyPI 3.2.7:
   - supported upgrade from 3.2.7 to rc9;
   - idempotent second run, with an identical tree hash;
   - below-floor refusal with no mutation;
   - an actionable refusal message.

## 2. Post-rc9 improvements (Core)

- **Below-floor migration recorded as done without running (F1).** [O]
  `migrate_lifecycle_envelope` is recorded `success` on every 3.2.7 upgrade by
  ledger adoption, but its `detect()` stays True. A test pins this behaviour
  (`tests/upgrade/test_backfill_ledger.py:176`). The manifest's reason for
  keeping it is false (`order_manifest.txt:47`), and rc9 still writes the
  "legacy" row shape. The runner traced #8095 to the same rule.
- **`kitty.env` provisioning (F2).** [O] `3.2.8_provision_kitty_env` is settled
  the same way. The doctor remedy `spec-kitty migrate`
  (`_env_file_doctor.py:257`) runs an unrelated prompt.
- **Floor coverage (F3).** [O] The floor gates only `upgrade`. Standalone
  `migrate` subcommands mutate below-floor projects. Within documented scope, but
  it needs a decision.
- **No decision record or changelog section for the floor.** [O] No ADR records
  the floor, and `CHANGELOG.md` has no 3.2.7 section although users are sent to
  that release.
- **Doc Kitty 0.8.0.** [O][R] PR #8155 is sound: adopt it, do not duplicate it.
  Operator choices:
  - Accept the lockfile now resolving a GitHub tarball without an integrity
    hash, or switch to `git+https`.
  - Accept about 36 MB of PDFs on the required deploy path, or drop the `guides`
    PDF.
  - No local mechanism can retire yet.

## 3. Modularisation: the operator's recollection, tested

[O] Intent is documented:
- epic #391 and missions #612–615, opened 2026-04-13;
- `src/kernel` and the layer rules, 2026-03-30;
- `runtime` and `glossary`, 2026-06-01;
- `mission_runtime`, 2026-06-08;
- `05_ownership_map.md:74-80` admits that only glossary and part of runtime were
  extracted.

The four levels from the reference document, per module:

| Module | Physical | Encapsulation | Coherent responsibility | Extractable |
|---|---|---|---|---|
| kernel | yes | no (40 submodules reached) | weakening (domain types used as cycle-breakers) | yes, with caveats |
| charter | yes | partial (seam mostly bypassed; 231 baseline reaches) | yes | importable alone; contract unfrozen |
| glossary | yes | no | yes | nearly |
| mission_runtime | yes | **yes, gated (all 820 imports via root)** | yes | **no: 93 upward imports into `specify_cli`** |
| runtime | yes | no | partial | **no: 131 upward imports** |

[O] Counterexamples:
- **One import cycle.** At subpackage level, `mission_runtime`, `runtime` and
  about 57 `specify_cli` subpackages form one strongly connected component.
- **Upward edges are ledgered exceptions.** Their inversion epic, #2173, is
  closed with the edges present.
- **Two private hubs.** `specify_cli.missions._read_path_resolver` (201 external
  imports) and `core.paths` (341) are the real shared kernel of mission
  resolution.
- **Kernel's wheel would not install.** Its dormant `pyproject.toml` declares
  `dependencies = []`, yet kernel imports ruamel, platformdirs and re2.

[I] The recollection is half right. Deliberate physical modularisation happened;
actual extractability holds for kernel and charter only.

[R]
- **Retain** the enforced, true gates: kernel zero-first-party, charter
  no-`specify_cli`, the `mission_runtime` root-only rule, the `kernel.git` and
  `kernel.clock` owners.
- **Stop describing** runtime and mission_runtime as layers below `specify_cli`,
  or explicitly reopen the port work.
- **Fix or retire** `src/kernel/pyproject.toml`.
- **No new extraction.**

## 4. Domain correspondence: evidence challenging Wayfinder

1. **Transition legality has three authorities that disagree.** [O]
   - Core `transitions.py:3-7` calls itself the "SOLE authority".
   - The Events Python mirror is pinned at an old Core commit.
   - The Events Java command service calls itself "the lane authority".
   - Core adapts to the Events validator (`tasks_transition_core.py:253-293`).
   - Events' accepted ADR-0002 says "Consumers, core included, adapt".

   [I] This contradicts ADR-0006 §1 as practised.
2. **The write service moves domain rules.** [O] Core ADR 2026-10-22-1 D-3 says
   the CLI owns the decision, yet the service validates against the lane machine.
   [R] Record "who holds transition legality" as one open allocation.
3. **Events' technical contract is described; its semantic contract is not.**
   [O] Envelope 3.0.0, parity and upcast fixtures. [R] Make
   `logical-architecture.md` say which contract is missing.
4. **Charter encodes Core's workflow.** [O] `BuiltinGuard.java:8-25` hard-codes
   Core lane predicates. Resolution is keyed by mission type and action.
5. **Prompt rendering is not in Charter.** [O] "The charter serves it and does
   not render" (`EffectiveStepPrompt.yaml:5-8`). [R] Correct
   `candidate-realisations.md`.
6. **Integration relocates more than it removes.** [I] At today's contract it
   would remove at most about 40% of Core's ~107K lines of governance code
   (offering and read resolution), add a daemon dependency, and remove offline
   use. Interview, synthesizer, compiler, renderers, ledger and glossary runtime
   (60K+) have no Charter counterpart. Estimates are from module docstrings, not
   the call graph.

[O] Consumer guarantees:
- **Strongest:** the Events contracts (fail-closed, conformance fixtures, bounded
  pin).
- **Meaningful but uncommitted:** the Charter OpenAPI (`0.2.0-SNAPSHOT`).
- **None today:** `charter.offering.api` ("not a runtime door") and the
  `status/adapters.py` seam (no handler registered in open Core).

[O] Competing mechanisms:
- four activation homes in Core, plus Charter's fifth;
- five pack-path resolvers;
- four profile-selection paths;
- status held in three stores: log, `status.json`, frontmatter mirror.

[O] Existing successes:
- the status fold is single-sourced from Events (a real removal);
- `build_charter_context` is one function used by all four callers;
- one status read door.

## 5. 5.0 evolutionary opportunities (smallest steps; none before rc9)

1. Correct Wayfinder items 3 and 5; record items 1 and 2 as one open allocation.
   Owner: Curator and Architect.
2. Write the governance fingerprint on Mission status rows. This answers "what
   applied" with no service.
3. Declare `build_charter_context` as Core's port and drain the 231 activation
   reaches.
4. Use one source for the transition edge table across Core and Events; the
   others are generated or parity-tested at the current pin. Depends on step 1.
5. Charter: a stateless resolve and a context input not shaped as mission type
   and action (Navigator).
6. Only after steps 3 and 5: route offering reads and delete the matching Core
   modules in the same increment.
7. If the runtime packages should stand alone: move `_read_path_resolver` and the
   `core.paths` subset down. [H] Removes most of the 93 edges (90 function-local, 3 module-level).

## 6. Legacy ownership (stream E)

[O] No live Legacy owner remains.
- **Release preparation:** #8128 (rc9 notes, B10) is a draft that waits for an
  approved baseline. Its producing session is not visible.
- **Core landing:** #8156, #8155 and #8150 are ready and green. #8157 and #8158
  belong to an apparently active decalcification session that is not the lab's.
  Fork PRs #8115 and #7975 await workflow approval.
- **Charter:** 23 PRs are open and only #741 has a landing pass. Two scheduled
  tasks of the archived Charter lander remain enabled (merge-capable watch tick
  at 2026-12-13 21:30Z; mutation check at 2026-12-14 05:00Z).
- **Main CI:** nightly #140 on `f9389039` passed. Push checks on `07efe7d4` pass;
  there is no nightly on it yet. Three old-run aggregate failures are not
  diagnosed.

## 7. Decisions for the Captain

1. Ownership of the #8149 fix and of release preparation (#8128) under the
   Custodian successor.
2. ~~Charter lander scheduled tasks~~ — disabled on the Captain's instruction.
3. Upgrade floor: whether "3.7x" was a slip for 3.2.7; whether the floor should
   also gate `migrate` subcommands (F3); whether an ADR should record it.
4. F1: whether `migrate_lifecycle_envelope` is meant to run on 3.2.7 projects.
5. #8096 ruling.
6. #8155: lockfile integrity posture and PDF weight.
7. Whether Wayfinder corrections and the open allocation in §5 step 1 go to the
   Architect now.

## 8. Limitations

- **#8149 was corrected by a full `consolidate` run** (reviewer; target `topic`, not
  `main`). The two-hop path from a pre-3.2.7 project was not exercised.
- **Shallow history.** Clones had 50 commits, so history came from the GitHub
  API and ADRs.
- **Stream A could not attach Wayfinder.** Its findings were not de-duplicated
  against earlier research by the worker. They are consistent in direction with
  the Untangled Kitty and Hidden Treasure records, but the dispatcher has not
  checked them claim by claim.
- **Size estimates are approximate.** Governance removal sizes come from module
  docstrings. Hosted consumers were not inspected.
- **Independent review:** see the review record when added.
