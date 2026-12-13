---
title: "WTF is up with the Evolutionary Bridge"
description: "Consolidated executive debrief of the Custodian lab's research streams A–E, the triage notes and the independent review, 13 December 2026. Evidence and recommendations only."
doc_status: draft
updated: 2026-12-13T00:00:00Z
type: Context
kind: Reference
tags: [research, core, modularity, events, charter, upgrade, custodian-lab, debrief]
audience:
  - profile: architect
    guidance_text: Parts A and B and the decisions in the last part bear on the architecture; nothing here is decided.
  - profile: kitty-maintainer
    guidance_text: Parts C, D and E and the ordered next actions cover rc9 and what follows it.
related:
  - research/evolutionary-bridge-2026-12
  - research/evolutionary-bridge-2026-12/synthesis
  - architecture/observed-implementation
  - architecture/logical-architecture
  - architecture/candidate-realisations
---

# WTF is up with the Evolutionary Bridge

**Spec Kitty · Executive debrief** (scope report, long form, Markdown only)

| AS OF | SCOPE | FOR |
|---|---|---|
| 2026-12-13, about 11:30Z | Core `07efe7d464f1`, Charter `9e5949a23be7`, Events `86df42496c94`, Wayfinder `47f7d41f4ffb` | The Captain · the Architect · Core maintainers |

Five research streams looked at whether Core can evolve towards the intended
architecture in small steps, and at what stands in the way of the rc9 release
candidate. This page gathers all of their findings, the triage runner's partial
notes and the independent review. It is evidence and advice. Nothing in it is
an architectural decision, and nothing in it has been approved.

**Labels.** **[O]** observation, **[I]** interpretation, **[H]** hypothesis,
**[R]** recommendation. An observation is the named stream's unless it carries
✔, which marks a cited line the writer re-read at the Core pin. **Review:**
gives the independent reviewer's verdict where one exists.

## Executive summary

**Bottom line.** One defect bears on rc9. On test fixtures, after a Mission
has landed, the command that records a late acceptance verdict
(`acceptance-verdict`) either reports success while writing the verdict where
nobody reads it, or fails with a raw error (#8149). Stream D advises keeping
the existing ruling that it is fixed before rc9. No fix is in progress and it
has no owner. The upgrade floor, the oldest version a project can upgrade
from, is 3.2.7 and behaved as documented on stream C's fixtures. The
operator's recollection that Core was deliberately modularised is half right:
the packages exist, but only two of five can stand alone. Integrating Charter
at today's contract would move more of Core's governance code than it removes.
No stream of the previous (Legacy) effort has a live owner. The independent
review found the synthesis materially sound where it could check and asked
for four statements to be corrected before it is cited; the dispatcher has
since corrected the synthesis (`65f5e92`). The review read source only
and ran nothing, so the two runtime claims below have not been settled by a
run.

| Measure | Value | Source |
|---|---|---|
| Streams reporting | 5, plus triage notes and 1 review (source reading only) | Appendix |
| #8149 CLI variants run | 5: 2 false success, 2 raw refusal, 1 lands on local `main` | Part D |
| Upgrade floor | 3.2.7 | Part C, `runner.py:159` ✔ |
| Migrations shipped | 111 in 3.2.7, 41 now, 12 kept below the floor | Part C |
| Imports from the two runtime packages back into the main CLI package, which stop them standing alone | `mission_runtime` 93, `runtime` 131 | Part A, recounted by the review |
| Core governance code removable by Charter integration | at most about 40% of about 107K lines (estimate) | Part B |
| Created since the 2026-12-09 cutoff | 124 items: 32 issues, 92 pull requests | Part D |
| Charter pull requests open | 23, of which 1 has a landing pass (the maintainer's check before merge) | Part E |

**What happened.**

1. **Synthetic fixtures show a landed Mission failing to record a late
   verdict.** Stream D ran five variants through the real CLI. The review
   confirmed the cause in source and could not run it. The default flow
   itself, a real `consolidate` (the command that lands finished work), was
   not run (Part D).
2. **The upgrade floor is 3.2.7 and holds.** Upgrade, idempotent re-run and
   below-floor refusal all behaved as documented on fixtures built from the
   real 3.2.7 release. One migration retained from before the floor is
   recorded as done without ever running (Part C).
3. **Modularisation was deliberate and stopped part-way.** `kernel` and
   `charter` import alone. The two runtime packages cannot: they and about 57
   parts of the main package depend on each other (Part A).
4. **Stream B reads three Wayfinder descriptions as contradicted by the
   code at the pinned commits.** The sharpest is who decides which status
   moves are legal. The review confirmed one, rated two as partly supported
   and that headline as overstated (Part B).
5. **Legacy left no live owner.** Release preparation, Core landing and Charter
   landing all wait for an assignment (Part E).

**Still open.** Two workers disagree on whether a corrupt `schema_version`
upgrades silently (#8152 item 2); see [Open risks](#open-risks).

**What we need from the Captain.**

- **An owner for the #8149 fix and for release preparation (#8128).** Neither
  has one, and rc9 waits on both.
- **A ruling on #8096 and a fixture for #8152 item 2.** Both are parked by
  default, and both concern a command that reports success on damaged state.
- **Three upgrade-floor answers:** whether "3.7x" meant 3.2.7, whether the
  floor should also gate the `migrate` subcommands, and whether
  `migrate_lifecycle_envelope` is meant to run on 3.2.7 projects.
- **Whether the Wayfinder corrections and the open allocation (which
  component holds transition legality, not yet decided) go to the Architect
  now.** They are the first step of the 5.0 opportunities below.

The full list is in [Decisions for the Captain](#decisions-for-the-captain).

## Part A. Modularisation archaeology

**Question.** Was Core deliberately split into bounded modules with single
entry points, to ease extraction? **Answer [I]:** the intent is documented;
the result is physical packages, one real single entry point, and two modules
that can actually stand alone.

### A1. Evidence that it was deliberate

- [O] `docs/architecture/05_ownership_map.md:74-80` ✔: the original slice model
  "framed an extraction roadmap (missions #612–#615). Only glossary … and part
  of runtime … were extracted".
- [O] Issues #612, #613 and #614 were opened 2026-04-13 under epic #391. All
  are closed.
- [O] First commits: `src/kernel` `7e736be26` and the layer rules `623057f97`
  (2026-03-30); `src/runtime` `6be974fe4` and `src/glossary` `ae2f2af54`
  (2026-06-01); `src/mission_runtime` `c5a10ce56` (2026-06-08).
- [I] "Single entry point" was an explicit goal only for `mission_runtime`
  (`src/mission_runtime/__init__.py:5-8`) and later the charter seam (#6188).
  It was not a general design rule.

### A2. The four levels, per module

| Module | Physical | Encapsulation | Coherent responsibility | Extractable |
|---|---|---|---|---|
| `kernel` | yes | no: 40 submodules reached, root exports 3 names | weakening: domain types used as cycle-breakers | yes, with caveats |
| `charter` | yes | partial: seam mostly bypassed, 231 baseline reaches ✔ | yes | importable alone; contract not frozen |
| `glossary` | yes | no: 11 submodules reached | yes | nearly |
| `mission_runtime` | yes | **yes, gated: every inbound import uses the root** | yes | **no: 93 upward imports** |
| `runtime` | yes | no: 38 inbound private imports | partial | **no: 131 upward imports** |
| `specify_cli.status` | subpackage | mostly: 995 of 1,068 imports use the root | yes | no |
| `specify_cli.coordination` | subpackage | no | partial | no |
| `specify_cli.invocation` | subpackage | no root surface | yes | plausible |

### A3. Counterevidence

- [O] **One import cycle.** `mission_runtime`, `runtime` and about 57
  `specify_cli` subpackages form one strongly connected component (59 units on
  module-level imports alone).
- [O] **Upward edges are ledgered exceptions** (`test_layer_rules.py:88-200`,
  `_baselines.yaml:21-22`). Their inversion epic, #2173, is closed with the
  edges present.
- [O] **Import experiment.** With `specify_cli` blocked, `kernel`, `charter`
  and `glossary` import; `mission_runtime` fails at `artifacts.py:19`.
- [O] **Two private hubs.** `specify_cli.missions._read_path_resolver` has 201
  external imports and `specify_cli.core.paths` has 341. [I] They are the real
  shared kernel of mission resolution.
- [O] **Kernel's wheel would not install.** `src/kernel/pyproject.toml`
  declares `dependencies = []` ✔ while kernel imports `ruamel`, `platformdirs`
  and `re2`.
- [O] **Extraction was reversed once.** The doctrine package was folded back
  into `charter/offering` (`58105021d`, 2026-08-29), and the ADR moving charter
  to its own repository is superseded.

### A4. Recommendations

- [R] **Retain** the gates that are enforced and true: kernel has no
  first-party imports, charter does not import `specify_cli`, `mission_runtime`
  is root-only, and `kernel.git` and `kernel.clock` each have one owner.
  [O] One caution: ADR `2026-08-02-1` records that the layer gate was once
  green with a real `charter` to `specify_cli` violation present.
- [R] **Stop describing** `runtime` and `mission_runtime` as layers below
  `specify_cli`, or reopen the port work explicitly.
- [R] **Fix or retire** `src/kernel/pyproject.toml`.
- [R] **Extract nothing new.**
- [H] Moving `_read_path_resolver` and the needed part of `core.paths` down
  would remove most of the 93 edges. Not measured.

**Review: confirmed on the sampled numbers** (93, 131, 40, the import
experiment, the kernel dependencies). It adds three caveats:

- 90 of the 93 edges are deferred imports inside functions and 3 are at module
  level. Stream A reported 92 lazy. This bears on how cheap the hypothesis
  above is.
- Stream A reports 820 inbound imports through the root, from a scan it
  describes as of `src/`. The reviewer counts 415 in `src` and guesses that
  820 includes tests. The two counts are not reconciled.
- Bare `import runtime` succeeds with `specify_cli` blocked, so "not
  extractable" holds for its submodules, not at the package root.

The cycle size, the 231 baseline and the two hub counts were not checked by
the review.

**Limit.** Stream A could not attach Wayfinder, so its findings are not
de-duplicated against the Untangled Kitty and Hidden Treasure records.

## Part B. Domain correspondence

**Question.** Where do the components already do what Wayfinder's intended
architecture asks, and where does the evidence contradict Wayfinder's pages?
Nothing was run in this stream.

### B1. What already works

- [O] **The status fold has one source.** Core's reducer imports it from Events
  (`C:src/specify_cli/status/reducer.py:17-18`). This is a real removal.
- [O] **One function builds charter context.** All four Core callers use
  `build_charter_context` (`C:src/charter/activation/context.py:161`). [I] It
  sits on no declared interface.
- [O] **One status read door**, with 33 allowlisted legacy readers due to
  drain by 2026-12-31.

### B2. What each contract guarantees a consumer

| Contract | Guarantee today |
|---|---|
| Events contracts | **Strongest.** Envelope 3.0.0, fail-closed rules, 266 transition parity cases, 383 upcast cases; Core pins `>=11.5.0,<12` |
| Charter OpenAPI | **Meaningful, not yet a commitment.** 79 operations at `0.2.0-SNAPSHOT`; a minor release may break; no Python client |
| Status read API | One door; the Java read service is pinned for CI conformance only |
| `charter.offering.api` | **None.** Its own text says "not as a runtime door" |
| `status/adapters.py` | **None in open Core.** No default handler and no caller that registers one |

### B3. Evidence that challenges Wayfinder

1. **Transition legality is defined in three places.**
   - [O] Core's `transitions.py:3-7` ✔ names the state objects in `wp_state.py`
     the "SOLE authority".
   - [O] The Events Python table is a mirror pinned at an old Core commit
     (`512567ee`).
   - [O] The Events Java command service calls itself "the lane authority".
   - [O] They differ on at least one family: Events requires `force` for moves
     back to `planned` and Core does not, so Core probes the Events validator
     before emitting (`C:…/agent/tasks_transition_core.py:253-293`).
   - [O] Events' accepted ADR-0002 says "Consumers, core included, adapt".
   - [I] In practice the event package already settles shared meaning for
     backward edges, which is not what Wayfinder's ADR-0006 §1 describes.
   - **Review: partly; headline overstated.** The Events Python mirror
     disclaims authority in the same lines, the Core probe is narrow (one
     backward-edge question), ADR-0002 speaks of the events domain and not of
     lane legality, and no edge-table comparison across the three copies was
     made. The reviewer would word it "three copies, two of which name Core as
     source" and label "disagree" an interpretation.
2. **The planned write service moves domain rules.** [O] Core ADR 2026-10-22-1
   D-3 says the CLI owns the decision, yet the service validates against the
   lane machine. Not reviewed.
3. **Events' contract is described; its meaning is not.** [O] The technical
   contract is extensive and tested. [I] The missing part is the semantic
   contract, and `logical-architecture.md` should say which it means.
4. **Charter carries Core's workflow vocabulary.** [O] `BuiltinGuard.java:8-25`
   is a closed list named after Core's lane predicates, and resolution is keyed
   by mission type and action. **Review: partly.** The list names guards that a
   client implements; Charter does not implement them.
5. **Prompt rendering is not in Charter.** [O] "The charter serves it and does
   not render" (`EffectiveStepPrompt.yaml:5`). **Review: confirmed**;
   `candidate-realisations.md:302` is the row to correct.
6. **Independent deployment is not there yet.** [O] The security scheme is
   still one token per worktree with a required `Charter-Worktree` header,
   which Charter's ADR-0086 forbids assuming.
7. **Integration relocates more than it removes.** [I] At today's contract it
   would remove at most about 40% of about 107K lines of governance code, add
   a daemon dependency and give up offline use. About 60K lines (interview,
   synthesizer, compiler, renderers, ledger, glossary runtime) have no Charter
   counterpart. **Review:** the sizes come from module docstrings and should
   not carry weight in a decision.

### B4. Competing mechanisms

- [O] Four homes for activation in Core, and a fifth in Charter that is
  declared authoritative.
- [O] Five pack-path resolvers and four profile-selection paths.
- [O] Status in three stores: the log, `status.json` and a frontmatter mirror.
- [H] Removal candidates, each needing its own check: Core's duplicated
  `Lane` and `StatusEvent` types, Events' second reducer, Core's legacy
  activation model, and Charter's pre-1.0 upgrade-on-read.

### B5. For the Navigator (Charter and Open Packs)

- [O] Version pins are documented and not honoured as built.
- [O] Stale text still names Python as the oracle and describes shadow mode.
- [O] The divergence register holds 118 entries and gates nothing.
- [O] Events has no charter or activation event family.

## Part C. Migration and upgrade closure

**Question.** What is the upgrade floor, and does it hold? Fixtures were
disposable projects built with the real PyPI release `spec-kitty-cli==3.2.7`.

### C1. The floor

- [O] `UPGRADE_FLOOR_VERSION = "3.2.7"` at `runner.py:159` ✔, documented in
  `docs/migrations/upgrade-floor.md`. **Review: confirmed.**
- [O] No code, document or PyPI release knows a "3.7x". 3.2.7 is the last 3.x
  release.
- [O] No ADR records the floor, and `CHANGELOG.md` has no 3.2.7 section
  although users are sent to that release. **Review: confirmed.**

| Check | Result |
|---|---|
| 3.2.7 to rc9, one Mission | Exit 0, 11 migrations applied, stamped `4.0.0rc9` |
| Second `upgrade --yes` | Exit 0, nothing applied, tree hash identical |
| Stamped 3.2.6, three flag variants | Exit 1, `UPGRADE_FLOOR_REFUSED`, no mutation |
| Refusal message | Names the install command, the steps and the document |

**Review:** these four behaviours were not checked.

### C2. Findings

- **F1. A kept migration is recorded as done without running.**
  - [O] `migrate_lifecycle_envelope` is recorded `success` on every 3.2.7
    upgrade by ledger adoption, while its `detect()` stays True. A test pins
    this (`tests/upgrade/test_backfill_ledger.py:176` ✔).
  - [O] rc9 still writes the row shape the migration calls legacy
    (`status/lifecycle_events.py:325`).
  - [I] No data is lost, because readers accept the rows. The ledger claims a
    transformation that did not happen.
  - **Review: partly.** The mechanism is confirmed. That `detect()` is True on
    a real 3.2.7 project, and that rc9 still writes the legacy shape, were not
    checked.
  - **Disagreement.** Stream C, and the synthesis as first written, call the
    manifest's reason
    for keeping it false (`order_manifest.txt:47` ✔: "3.2.7 projects have not
    run it"). The reviewer reads that sentence as true and its purpose as
    defeated. The corrected synthesis adopts the reviewer's reading.
- **F2. `.kitty.env` provisioning is settled the same way.** [O] The doctor
  remedy `spec-kitty migrate` (`_env_file_doctor.py:257` ✔) opens an unrelated
  prompt. [O] `doctor env-file` did not flag the absent file on the fixture,
  so the impact is limited to when that check fires. The review confirmed the
  text, not the behaviour.
- **F3. The floor gates only `upgrade`.** [O] On a project stamped 3.2.6,
  `migrate activation-ledger`, `migrate normalize-lifecycle`,
  `migrate backfill-runtime-state` and `agent mission create` all exited 0 and
  changed the tree. The document promises refusal only for `upgrade`, so this
  is a question of scope. [H] Running one of them and then hopping through
  3.2.7 hands that release a layout it does not know. Not tested.
- **F4. Stale references in kept text.** [O] Manifest comments and two
  docstrings name migrations that no longer ship.

### C3. Not verified

- A project older than 3.2.7 through the two hops.
- Re-application of the clone-local steps on a fresh clone.
- The floor's own tests were located, not run.

## Part D. Counterflow and Doc Kitty 0.8.0

**Question.** What changed since the 2026-12-09 cutoff, and is Doc Kitty 0.8.0
safe to adopt?

### D1. #8149: a late verdict after landing (rc9 concern)

[O] Run through `agent mission acceptance-verdict` from a separate worktree.
The fixture state was synthetic: built with the #3033 test helpers and real
git, not a full `consolidate` run.

| Target | Coordination branch | Exit | Where the verdict went |
|---|---|---|---|
| `main` | kept | 0, `committed` | Coordination branch only; `main` still reads `deferred` |
| `main` | removed | 1 | Nowhere; raw `CoordinationBranchDeleted` traceback |
| `feat/x`, merged and kept | kept | 0, `committed` | Coordination branch only |
| `feat/x`, merged and kept | removed | 1 | Nowhere; same traceback |
| `feat/x`, deleted | kept | 0 | Local `main`, from a worktree not on `main` |

- [O] A Mission that targets `main` never becomes PUBLISHED:
  `lifecycle_phase.py:294-300` ✔ returns CONSOLIDATED while the target ref
  exists, and `main` always exists.
- [O] The refusal tells the operator to run `upgrade` to stamp `merged_at`.
  The text is chosen from status-log evidence alone
  (`surface_resolver.py:216-230` ✔), so it says "meta.json has no merged_at"
  even when the field is present.
- [O] The reporter's workaround works: delete the merged feature branch (last
  row). A Mission that targets `main` has no such option.
- [O] The triage runner independently reproduced the false success through
  the real CLI on the feature-branch case before it was stood down.
- [I] A removed coordination branch with target `main` is the normal end state
  after `consolidate`, so the documented way to close a deferred criterion
  after landing appears to have no working route on the default flow. The
  first row is the house failure class "silent and exit 0" (a command that
  loses work while reporting success); the second is its loud twin.
- [R] Classify a landed Mission by its landing marker, or by the target tip
  being contained in the primary branch. Render the removed-branch case as a
  refusal. Make the first regression test the real flow: consolidate to
  `main`, teardown, then `acceptance-verdict`. Check #4169 and #7991 against
  the same fix.
- **Review: partly.** The PUBLISHED rule and the remedy text are confirmed in
  source. Exit codes, "committed" and the raw traceback are consistent with
  source and were not run. That teardown is the normal end state is inferred.
  "Confirmed on the default flow" overstates synthetic fixtures.

### D2. Other named issues

- **#8098: real, not integrity.** [O] On a fixture stamped 3.2.7 that lacked
  `charter.yaml`, the upgrade reports success and still leaves none. Stream D
  found no product path that produces that state at 3.2.7 or later.
  [O] `accept.py:107-110` ✔ tells users to run `upgrade` for a backfill that
  no longer ships. [R] Correct the text with rc9; a repair command is 4.x
  work.
- **#8152 item 2: the workers disagree.**
  - [O] Triage runner, 3.2.7 project, `schema_version` of `-5` or `"abc"`: the
    preview reports `BLOCK_PROJECT_CORRUPT` (6) or `BLOCK_PROJECT_MIGRATION`
    (4), and `upgrade --yes` exits 0 and re-stamps schema 3.
  - [O] Stream D, non-numeric value at 4.0.0rc8: the preview reports
    `BLOCK_PROJECT_MIGRATION` and the real run upgrades. Stream D calls this
    consistent and item 2 not reproduced.
  - [I] (writer) The two may have seen the same behaviour and read
    `BLOCK_PROJECT_MIGRATION` differently. Only the triage runner reports the
    `CORRUPT` block.
  - **Review: not settled by execution; source favours the triage runner.**
    The planner marks such a value corrupt, the apply path has no matching
    refusal and re-stamps, and nothing ties this to a 3.2.7 start. The
    first synthesis's "probably the starting version" is unsupported and
    has been withdrawn. One
    qualification: the reviewer found the corrupt block only on the
    `--plan-json` path and did not establish that plain `--dry-run` blocks.
  - [O] PR #8156 types the refusal code only and should not close #8152.
- **#8051: rc9 utility.** [O] A re-run after a gate-FAIL rollback refuses
  `COORD_LATE_PROJECTION_REFUSED`. Nothing is lost and `consolidate --abort`
  recovers. [R] Name the workaround in the rc9 notes (#8128).
- **#8096: needs a ruling.** [O] A status write outside coordination can
  commit a log that has lost events. [I] It needs an edited or truncated
  working-tree log, so it is not an rc9 blocker.
- **#8095 and #8099: the notes differ.**
  - Stream D proposes folding or closing #8095. The triage runner traces #8095
    and #8098 to one cause, the ledger-adoption rule of F1. Stream D ties
    #8098 to the removed backfill migration instead.
  - Stream D hypothesises #8099 (a reviewer recorded with role `implementer`)
    is cosmetic, and asks for a check before rc9 of whether
    `actor_identities_independent` reads `role`. The triage runner found
    #8099 still present at the pin and not fixed by #8066.

### D3. Since the cutoff

- [O] 124 items were created: 32 issues and 92 pull requests. 85 of the pull
  requests are already closed.
- [O] #8056 (editing `owned_files` after approval authorises another Mission's
  change) was ruled tracked, not rc9, and has no milestone.
- [O] #8123, #8124, #8125, #8152 and #7993 form one upgrade-eligibility
  cluster that wants one owner.
- [O] Triage runner: 8 Charter items in the 4.0.0 release-scope milestone are
  candidates to move out of it.

### D4. Doc Kitty 0.8.0

- [O] PR #8155 bumps the docs site from 0.7.0 to 0.8.0 with 51 checks green.
  [R] Adopt it as it stands; do not duplicate it. No local mechanism can
  retire yet.
- [O] The lockfile now resolves a GitHub tarball with no integrity hash. The
  commit SHA is in the URL.
- [O] About 36 MB of PDFs and about 25 seconds are added to each Pages build,
  on a required step.
- Not reviewed.

## Part E. Legacy ownership reconciliation

**Question.** Who owns what the Legacy effort left behind? [O] Nobody: all its
sessions are archived.

| Item | State | Needs |
|---|---|---|
| rc9 release notes, #8128 | Draft, green; waits for an approved baseline | An owner; the #8149, #8098 and #8051 outcomes |
| Core 4.0.0 milestone | 15 open, 509 closed; P1s #8149, #5744, #5197, #2466 | Scope calls |
| Core #8156, #8155, #8150 | Ready and green | A landing pass and merge |
| Core #8157, #8158 | Drafts of an active session that is not the lab's | Leave |
| Core #8115, #7975 (forks) | Blocked; no checks ran | Workflow approval and review |
| Charter landing queue | 23 open; only #741 has a landing pass | A new Charter lander |
| Charter #715 (P1) | Sonar analysis failed 10 nights while the run shows green | A token or organisation fix |
| Charter rc.4 tags | Agreed, not pushed; #196 (tag protection, P1) must precede the final tag | The Captain |

- [O] **Main CI.** Nightly #140 on `f9389039` passed. Push checks on
  `07efe7d4` pass and it has had no nightly. Three aggregate-gate failures
  from old source runs are not diagnosed.
- [O] **Scheduled tasks.** The archived Charter lander left two enabled, one
  able to merge. Both were disabled at 11:16Z on the Captain's instruction
  (the writer read this from the task list). They still exist. The synthesis
  predates this and lists them as enabled.
- [O] **Ambiguities.** Charter landing has two past claimants and no live one.
  Independent sessions are opening Charter pull requests outside any
  dispatcher, and #739 and #742 already duplicated once. The sessions behind
  #8128 and the 0.8.0 release were not visible, so either may still be live.
- [O] **Unanswered operator questions.** Core #7675 and #7679 sit at P1 with
  the question of whether they gate general availability unanswered. Stream
  E's report lists about a dozen further open questions, nearly all Charter's.
- **Limit.** Only the last 32 events of the former dispatcher and the first
  100 sessions were read. Not reviewed.

## Aggregated conclusions

### rc9 concerns

1. **#8149** is the one finding that argues for holding rc9. It has no fix PR
   and no owner.
2. **#8098:** correct the false remedy text in `accept.py`.
3. **#8051:** name the `consolidate --abort` workaround in the notes.
4. **#8152 item 2** and **#8096:** each needs a decision on whether it rides
   with rc9. The evidence does not settle either.
5. [I] **No stream found a floor defect that bears on rc9.** F1 to F3 stand
   as findings for after rc9, and the two-hop path was not run.

### After rc9

- F1 and F2: decide what the ledger-adoption rule should settle, and fix the
  doctor remedy.
- F3: decide whether the floor gates `migrate` subcommands.
- Record the floor in an ADR and add the 3.2.7 changelog section.
- Land #8155; decide the lockfile and PDF questions.
- Fix or retire `src/kernel/pyproject.toml`; correct the layer description.
- Give #8056 and the upgrade-eligibility cluster a milestone and one owner.

### 5.0 opportunities

Smallest steps first. None is needed before rc9.

1. Correct the two Wayfinder rows (B3 items 3 and 5) and record "who holds
   transition legality" as one open allocation.
2. Write the governance fingerprint on Mission status rows. This answers "what
   applied" with no service.
3. Declare `build_charter_context` as Core's port and drain the 231 reaches.
4. Keep one source for the transition edge table across Core and Events.
   Depends on step 1. The review calls the inference behind this the weakest
   in the synthesis.
5. Charter: a stateless resolve, and an input not shaped as mission type and
   action.
6. Only after steps 3 and 5: route offering reads and delete the matching
   Core modules in the same increment.
7. If the runtime packages should stand alone, move the two hubs down (A4).

### Ordered next actions

| # | Action | Owner |
|---|---|---|
| 1 | Assign the #8149 fix; first test is the real consolidate-to-`main` flow | The Captain assigns; none today |
| 2 | Run the two runtime claims not yet settled: #8149 on a real `consolidate`, #8152 item 2 on a stated fixture | Independent reviewer, once it can install the CLI |
| 3 | Assign release preparation; fold #8149, #8098 and #8051 into #8128 | Custodian release runner (to be named) |
| 4 | Correct the `accept.py` remedy text; check whether `actor_identities_independent` reads `role` (#8099) | Core maintainer, with rc9 |
| 5 | Landing pass on #8156, #8155 and #8150; workflow approval for #8115 and #7975 | Core lander; the Captain merges |
| 6 | Stand up a Charter lander for the pull requests with no landing pass (stream E counts 20 unassigned; 3 more stack on #741) | The Captain assigns |
| 7 | Milestone #8056, #8096 and the eligibility cluster | Custodian triage |
| 8 | Wayfinder corrections and the open allocation | Curator proposes; the Architect decides |
| 9 | Relay B5 to Charter and Open Packs | The Captain, to the Navigator |

### Decisions for the Captain

1. Who owns the #8149 fix, and who owns release preparation (#8128).
2. Charter lander tasks: both are disabled. Delete them, or keep them for a
   successor.
3. Upgrade floor: was "3.7x" a slip for 3.2.7; should the floor gate `migrate`
   subcommands (F3); should an ADR record it.
4. F1: is `migrate_lifecycle_envelope` meant to run on 3.2.7 projects.
5. #8096: rc9 or later. #8152 item 2: which fixture counts.
6. #8155: accept the lockfile without an integrity hash or switch to
   `git+https`; keep or drop the 30 MB `guides` PDF.
7. Whether the Wayfinder corrections and the open allocation go to the
   Architect now.

## Open risks

| Risk | Why it matters | Issue | Owner |
|---|---|---|---|
| A late acceptance verdict is reported as recorded and is not on `main` | A criterion closed after landing still reads `deferred`; the release would ship it | #8149, P1 | Unassigned |
| An upgrade proceeds on a corrupt schema that the preview blocked | The preview and the real run disagree, and the run reports success | #8152 item 2 | The Captain decides the fixture |
| A status write commits a log that has lost events | Recorded history is lost without an error | #8096, P2 | The Captain rules |
| The upgrade ledger records migrations that never ran | The ledger cannot be trusted as a record of what was transformed | #8095, #8098 | Unassigned |
| A below-floor project is changed by `migrate` subcommands | The documented hop through 3.2.7 may meet an unknown layout (untested) | None filed | The Captain decides scope |
| rc9 has no release owner | Notes stay a draft and the baseline is never approved | #8128 | Unassigned |
| Charter's queue has no lander | About 20 pull requests wait; duplicate runners have already collided | Charter #726–#759 | Unassigned |
| The runtime findings rest on synthetic fixtures and unrun source reading | #8149's scope could be narrower or wider than reported | None filed | Independent reviewer |

## Appendix: method, sources and caveats

**Format followed.** The executive debrief, long form, in scope mode ("WTF is
up with …"). The format is defined, including the title convention, in:

- Open Packs, internal pack:
  [`executive-debrief.styleguide.yaml`](https://github.com/spec-kitty/spec-kitty-open-packs/blob/6572c0b9152aec6eb8261fdf44468430bfad960f/packs/internal/styleguides/executive-debrief.styleguide.yaml),
  [`executive-debrief-generation.procedure.yaml`](https://github.com/spec-kitty/spec-kitty-open-packs/blob/6572c0b9152aec6eb8261fdf44468430bfad960f/packs/internal/procedures/executive-debrief-generation.procedure.yaml)
  and, for voice,
  [`report-writing.styleguide.yaml`](https://github.com/spec-kitty/spec-kitty-open-packs/blob/6572c0b9152aec6eb8261fdf44468430bfad960f/packs/internal/styleguides/report-writing.styleguide.yaml);
- Core:
  [`docs/development/reporting/debrief-styleguide.md`](https://github.com/spec-kitty/spec-kitty/blob/07efe7d464f11b93125319da7e1bec306b0e97cd/docs/development/reporting/debrief-styleguide.md);
- precedent here: the
  [executive debrief of 12 December](../productivity-stack-2026-12/executive-debrief.md).

**Departures from it, each deliberate.**

- **No collector run.** The format requires every count to come from its
  GitHub collector. This debrief reports research findings, so its counts come
  from the workers' reports and are attributed by part. None was recounted by
  the writer.
- **No PDF and no cover.** The commission asked for Markdown in this folder.
  The cover fields are the table under the title. The procedure prefers a
  short note in a planning repository; this page is longer than that.
- **Headings.** One page title, then second-level parts, to fit the Doc Kitty
  convention.
- **Parts follow the streams** as commissioned, not themes chosen by the
  writer. "What we need from leadership" is addressed to the Captain.

**Method.** Five read-only research workers, one stood-down triage runner and
one independent reviewer, each a separate cloud session with a fresh context,
reported to a dispatching session. The writer read each final report in the
worker's transcript and the dispatcher's [synthesis](synthesis.md) as first
written (`c3b669e`); the dispatcher corrected it after the review (`65f5e92`),
and where this page says "the synthesis" was reviewed it means the first
version. The writer also re-read eleven cited locations at the Core pin (marked ✔). An
editorial and fact review was made by a separate actor and its findings were
applied. Session identifiers and model
names are withheld, as in earlier records.

**Independence.** Every stream was started by the same dispatcher, so
agreement between streams is not independent corroboration. The reviewer was
briefed separately but checked only parts of the synthesis.

**Caveats.**

- **The review ran nothing.** Its setup step was denied, so it read source and
  counted imports. Runtime verification of #8149 and #8152 item 2 is pending.
- **Not reviewed at all:** #8098, #8051, #8096, Doc Kitty, B3 items 2, 3 and
  6, the contract and mechanism lists, and Part E.
- **Synthetic fixtures.** No full `consolidate` run was used for #8149.
- **Shallow history.** Clones held 50 commits, so history comes from the
  GitHub API, PyPI and ADRs.
- **Estimates.** Governance sizes come from module docstrings, not the call
  graph. Hosted consumers were not inspected.
- **Triage notes are partial.** The runner was stood down mid-task; its notes
  were not written up as a report and its fixtures are in a scratch directory
  only.
- **Stream B's observations** come from four sub-readers; the stream re-read
  only some at source.
- **Issue and pull request states** are as the workers read them between
  11:07Z and 11:20Z on 13 December. "Closed" does not mean verified fixed.
