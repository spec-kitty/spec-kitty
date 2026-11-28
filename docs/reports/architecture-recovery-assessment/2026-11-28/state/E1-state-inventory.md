---
doc_status: draft
updated: '2026-11-28'
---

# E1: operational Mission state today, and how much of it the event log holds

Part E1 of the extension (R25). Profile `python-pedro`; its "implement and run the full quality gate" duty yields to the envelope: this file assesses and nothing was changed outside a disposable clone. References are `repo:path:line` at core head `17a511ad83`, tagged [read], [executed] or [inferred]. Tables: `E1-state-fields.csv` (38 fields), `E1-event-vocabulary.csv` (34 kinds). It builds on `mechanisms/M3.md` and `M4.md`.

## 1. Conclusion

1. **The event log is authoritative for one thing: the work-package lane, with its claim, review verdict, approval stamp, subtask completion and notes.** For that, the log is sufficient. Rebuilding lanes from `status.events.jsonl` alone reproduced the committed snapshot in 816 of 817 Missions and the CLI's answer in 38 of 40 sampled Missions [executed].
2. **No Mission-level operational fact is derived from the log.** Identity, type, target, topology, acceptance, landing, discard, retention and `mission_number` are read from `meta.json`. Step position is read from a gitignored run file. Lane membership is read from `lanes.json`. The log carries a creation-time copy of some of these that nothing reads and that has gone stale.
3. **Work-package existence and dependencies are read from Markdown, not from the log.** A work package with ledger rows and no task file disappears from the CLI. The `WPCreated` copy of the dependencies differs from the frontmatter for 105 of 2,338 work packages.
4. **The vocabulary is half there.** The events package already defines `MissionStarted`, `MissionCompleted`, `MissionCancelled`, `MissionClosed`, `PhaseEntered`; core writes none of them. Nothing defines acceptance, landing, topology settlement, retarget or lane membership as an event. The write-service contract covers lane transitions and annotations only.
5. **Seven event kinds are written and never read** (`SpecifyStarted/Completed`, `PlanStarted/Completed`, `TasksStarted/Completed`, `WPCreated`), and `MissionCreated` is read only to avoid writing it twice.
6. **`status.json` and the runtime fields in frontmatter are disposable today.** With both deleted, every sampled status read answered as before. With the log deleted and the snapshot kept, every answer was wrong and the validator passed. Details in section 5.3.
7. **The log is not one ledger.** It has four row shapes and two aggregate keys for the same Mission in 551 of 856 logs; a second per-Mission log (`mission-events.jsonl`) holds gate facts for the research type; a third (the run journal) is clone-local.

The preference in R25 is feasible for work packages with little change, and requires new events plus a move of authority for everything at Mission level.

## 2. Method

A `git clone --shared` of core in the scratch folder, pack trees copied in, run with `PYTHONPATH=<clone>/src`. Scripts: `<scratch>/ar-E1/tools/`.

- **A** `rebuild.py`: `reduce(read_events(dir))` from `specify_cli.status` for all 860 Mission directories (856 with a log), compared with `status.json`, frontmatter, `lanes.json`, `meta.json` and lifecycle rows.
- **B** `snap.py`: `materialize_snapshot(dir)`, no write, against the 817 committed `status.json`.
- **C** `cli_cmp.py`: `spec-kitty agent tasks status --mission <m> --json` against the rebuild, 40 Missions, `random.Random(20261128)`.
- **D** `delete_exp.py`: seven read commands over eight Missions (seven seeded from C, one unaccepted), re-run after each of six deletions.
- **E** `spec-kitty next --mission <m> --json` in the clone, which has no `.kittify/runtime/`, against the run files of the original checkout.
- **F** ordering and continuity counts over the 856 logs.

Counts measure spread in core's own corpus, which is skewed to software-dev (R5, R15); they locate problems and do not rank needs.

## 3. Where operational state lives

`E1-state-fields.csv` has one row per field with stores, writer, readers and evidence. The summary:

| Class | Fields |
|---|---|
| **Only in the ledger** | work-package lane history; done and canceled; force; subtask completion; work-package window; Mission reopened and follow-up; decision points (the index file is a projection) |
| **In the ledger and elsewhere; the ledger copy is read** | lane (also `status.json`, frontmatter `lane`); claim and resolved binding (also frontmatter `agent`, `shell_pid`, `model`, `role`); review verdict (also frontmatter `review_status`, `reviewed_by`); notes (also frontmatter `history`); tracker refs; approval stamp (also the lane-tip ref) |
| **In the ledger and elsewhere; the other copy is read** | Mission id, slug, type, name, purpose, target branch (`meta.json` wins; `MissionCreated` is unread); work-package existence and title (task files win); planned dependencies (frontmatter wins; `WPCreated.depends_on` is unread); landing (`meta.json` `merged_at` wins, with a log-derived fallback) |
| **Only outside the ledger** | topology and its settlement, coordination and Mission branch; `mission_number`; acceptance record and its history; discard; retention and waivers; `status_phase`; step position and pending inputs of `next`; research gate facts; execution-lane membership; workspace binding; review lock; consolidation run journal; six `refs/spec-kitty/*` namespaces; locks; Op records |

Sources [read]: `spec-kitty:src/specify_cli/mission_metadata.py:87-151`; `status/models.py:586-640`, `:758-800`; `workspace/context.py:157`; `consolidation/state.py:189`; `review/lock.py:80`; `runtime/next/_internal_runtime/schema.py:476`.

Three observations that matter for R25.

**An out-of-ledger field decides where the ledger is read.** The status read door picks one of five sources from topology and landing state in `meta.json` (`status/read_surface.py:74-86`, `:223`) [read]. The ledger cannot be located from the ledger.

**The registry of state surfaces is incomplete.** `state/contract.py` lists 62 surfaces [executed: `STATE_SURFACES`]. It omits `lanes.json`, `mission-events.jsonl`, `decisions/index.json`, `retrospective.yaml`, both matrices, review-cycle files and every git ref namespace, and still lists the retired `.kittify/merge-state.json`.

**Eight state files need a git merge driver.** `.gitattributes:13-20` registers drivers for the event log, the decision log, `meta.json`, traces, both matrices, review-cycle files and the decision index [read]. Each is a store written on several branches and joined by git.

## 4. The event vocabulary

`E1-event-vocabulary.csv` lists every kind. The shape of it:

| Group | Kinds | Written by core | Read by core |
|---|---|---|---|
| Lane transition (flat row, no type, no version) | 1, with 17 `policy_metadata` keys observed | yes, 31,679 rows | yes: the fold, consolidation, review range |
| `InnerStateChanged` annotation | 1, with 15 delta keys observed | yes, 18,357 rows | yes: the fold, the subtask gate |
| Lifecycle envelope `"5.0.0"` | 12 | 9 seen in the corpus | 3 (`MissionReopened`, `FollowUpRecorded`, `ReviewerSelfApproval`); `MissionCreated` for de-duplication only |
| Decision points | 5 named, 2 seen | yes | yes: rebuilds `decisions/index.json` |
| Retrospective (own flat shape, `type` not `event_type`, a line count as `lamport`) | 3 | yes | yes |
| `mission-events.jsonl` | `MissionNextInvoked`; `source_documented`, `gate_passed` | yes | only the two gate kinds, by the research guards |
| Run journal (clone-local) | 6 `mission_next` kinds | yes | the runtime only |
| Op records | started, completed | yes, 4,005 files | invocation commands |
| Package Mission lifecycle: `MissionStarted`, `MissionCompleted`, `MissionCancelled`, `MissionClosed`, `PhaseEntered`, `MissionOriginBound`, `ReviewRollback` | 7 | **no** | no |
| Package project kinds (`WPAssigned`, `DependencyResolved`, ...) and hosted or observation vocabulary | about 45 | no | no |

Sources: `spec-kitty-events:src/spec_kitty_events/lifecycle.py:27-60`, `project_lifecycle.py:65-81`, `producer_contract/data/` (36 schemas) [read]; `spec-kitty:src/specify_cli/status/lifecycle_events.py:104-160` [read]; a grep of each constant over `spec-kitty:src` [executed].

**Which transitions produce which events.**

| State change | Event | Where the state is then read |
|---|---|---|
| Work-package lane move, through any door | one lane row, plus one annotation on a claim | the fold |
| Subtask marked, note added, binding resolved, tracker ref set | annotation | the fold |
| Mission created | `MissionCreated`, `SpecifyStarted` | `meta.json` |
| Plan set up, tasks finalised | `SpecifyCompleted`, `PlanStarted`, `PlanCompleted`, `TasksStarted`, `WPCreated` per work package, `TasksCompleted` | file presence; task files |
| Decision opened or resolved | `DecisionPoint*` | fold to `decisions/index.json` |
| `next` advances | `MissionNextInvoked` (tracked), run-journal rows (clone-local) | `state.json` (clone-local) |
| Mission reopened, follow-up recorded | `MissionReopened`, `FollowUpRecorded` | the log |
| **Mission accepted** | **none** | `meta.json` (`mission_metadata.py:1080`) |
| **Mission landed** | **none at Mission level**; work packages get `done` rows | `meta.json` `merged_at` |
| **Mission discarded** | **none** | `meta.json` `discarded_at` (`:1147`) |
| **Topology chosen, settled, flattened; target retargeted** | **none** | `meta.json` |
| **Lane membership computed** | **none** | `lanes.json` |

**Envelope.** Core writes four shapes into one file; none is the package's 3.0.0 envelope. Lane rows and annotations have no type and no version. Lifecycle rows key `aggregate_id` on the `mission_id` for `MissionCreated`, on the slug for every other Mission row, and on a bare `WP04` for `WPCreated` (`lifecycle_events.py:607`, `:684`, `:827`) [read]. All 551 logs with lifecycle rows mix the two Mission keys [executed: step A].

## 5. Sufficiency: what the experiment showed

### 5.1 Rebuilding from the log alone

| Check | Result |
|---|---|
| Lanes: rebuild against committed `status.json` | 816 of 817 Missions agree on every work package. One differs (`coord-commit-integrity-01KY5JS8`, WP03: snapshot `approved`, log `done`) |
| Whole snapshot: `materialize_snapshot` against the committed file, ignoring `materialized_at` | 669 identical, **148 differ**. 139 committed files lack the binding, notes and subtask fields the log now yields or carry an older `shell_pid`; 118 have an empty `mission_number`; 2 have a stale `event_count` |
| CLI lanes against the rebuild | 38 of 40 agree. 2 differ because the CLI lists work packages from task files (`023-...` WP07; `035-...` six work packages have ledger rows and no file) |
| Work-package set: ledger against task files | differs in 7 of 856 Missions; `WPCreated` set differs from task files in 4; `lanes.json` set differs in 6 |
| Frontmatter `lane` against the log | present in 102 of 4,216 files; **wrong in 27** |
| `MissionCreated` against `meta.json` | absent in 309 logs. Where present: id, slug, type agree always; `target_branch` differs in 36; `friendly_name` in 8; `mission_number` in 321 (set at landing) |
| Dependencies: `WPCreated.depends_on` against frontmatter | differ for 105 of 2,338 work packages |
| Phase events against artefacts | `spec.md` exists with no `SpecifyCompleted` in 338 Missions; `plan.md` with no `PlanCompleted` in 471 |
| Landing | 322 Missions have `merged_at`; **341 more are all-`done` in the log with no `merged_at`**; none of the 322 fails the all-done test |

All [executed: steps A, B, C].

The snapshot is not a pure function of the log: `materialize_snapshot` takes `mission_number` and `mission_type` from `meta.json` and reads the schema version of the existing `status.json` to decide which fields to emit (`status/reducer.py:397-431`, `:380`) [read]. It is committed 817 times, and 18% of the committed copies are not what the log reduces to.

### 5.2 Fields that cannot be reconstructed from the log

1. Topology, coordination branch, Mission branch, settlement, and therefore the location of the log itself.
2. Current target branch after a retarget; current name and purpose after an edit.
3. Acceptance: that it happened, by whom, in which mode, from which commit, the waivers, and the history (capped at 20 entries in `meta.json`, `mission_metadata.py:1134`).
4. Landing: the fact, the commit, the strategy, `mission_number`. The `done` rows imply it but do not carry it; 341 Missions show that "all done" and "recorded as landed" are different sets.
5. Discard.
6. Step position, completed steps, pending inputs and the frozen template hash for `next`. Experiment E: the first-edition Mission (`architecture-recovery-assessment-01M8HPDM`, type `plan`) is `MissionRunCompleted` in the original checkout's run journal; in the clone the same commit answers `mission_state: not_started, preview_step: specify`, although `spec.md`, `research.md`, `plan.md`, `review.md` and six `MissionNextInvoked` rows are committed [executed]. A WP-driven Mission in the same clone answered `accept` with correct progress, because `next` recomputes from the board.
7. Research gate facts (`mission-events.jsonl`).
8. Work-package existence and title for the 309 Missions without `WPCreated`; planned dependencies for all (the event copy is stale).
9. Execution-lane membership and write scope.
10. Review feedback text (the row holds a pointer and a verdict).
11. Retention, waivers, `commit_to_target`, `pr_bound`: policy chosen at creation, which can be classed as intent.

### 5.3 Deleting derived files

Seven read commands (`agent tasks status`, `orchestrator-api mission-state` and `list-ready`, `next` in query mode, `agent status lifecycle`, `agent status validate`, `accept --diagnose`) over eight Missions, 56 answers per run [executed: step D]. Deletions are cumulative for steps 1 to 5.

| Step | Removed | Answers unchanged | What changed |
|---|---|---|---|
| 1 | `status.json` | 45 of 56 | Lanes, readiness, `next`, lifecycle: all unchanged. `status validate` fails 8 of 8 only because the file is absent. `accept --diagnose` differs in 3 only by reporting the deletion as a dirty tree |
| 2 | and `lanes.json` | 45 | Same five commands unchanged. `accept --diagnose` now reports a blocked `lanes_manifest` check: accept refuses without the file |
| 3 | and 15 runtime fields from 43 task-file frontmatters | 43 | No lane, agent, title or readiness changed. The 2 differences are an escaping artefact of my rewrite of the YAML |
| 4 | and `merged_at`, acceptance fields, `status_phase`, `mission_number`, `vcs` from `meta.json` | 36 | Lanes unchanged. `accept --diagnose` changes in 8 of 8: five Missions that stopped before diagnosis on a branch-resolution error in the clone now get a diagnosis as open Missions (which removed field switches the path was not isolated). `next` returns progress it had withheld for 2 |
| 5 | and `tasks.md` | 30 | `next` changes in 8 of 8: Missions with every work package `done` in the log now answer `not_started`, next step `discovery` |
| R | restored; then **only** `status.events.jsonl` removed, `status.json` kept | 10 | Everything. The CLI shows every work package as `genesis`; the orchestrator API shows the same work packages as `planned` and `list-ready` offers finished work packages as ready; `next` answers `blocked`; lifecycle answers `abandoned`; `status validate` **passes** |

So: `status.json` is a projection no answer depends on; the frontmatter runtime fields are dead for these reads; `lanes.json` is needed by accept and execution, not by status reads; `meta.json` and the mere presence of `tasks.md` are live inputs to Mission-level answers; the snapshot is never a fallback for the log, two doors answer differently when the log is missing, and the validator does not notice.

### 5.4 Order and continuity

| Measure over 856 logs | Count |
|---|---|
| Logs whose lane rows are not in `at` order in the file | 46 |
| Logs where a plain last-row-wins fold in file order gives a different lane from the reducer | **6** |
| Logs with at least one row whose `from_lane` is not the previous `to_lane` of that work package, in `(at, event_id)` order | 268 (1,761 rows) |
| Lane rows with `force: true` | 4,256 of 31,679 |
| `approved` rows carrying an approval stamp (`lane_head`) | 798 of 3,705; 639 `approved` rows are forced |

[executed: steps A, F]. The six file-order differences are the measure M4 asked for: append order gives the reducer's answer in 850 of 856 logs. The discontinuity count says the committed history is not a chain the present state machine would accept on strict replay; a target that validates on replay needs a rule for legacy rows.

## 6. State machines and events today

**Validated, then recorded, then reduced, then mirrored.** The flat shell takes the per-Mission lock, reduces the whole log once, derives `from_lane` from that fold, computes dependency readiness, calls the pure `prepare_transition`, appends, re-materialises `status.json` and updates the frontmatter mirror (`status/emit.py:996-1037`, `:856-880`; `status/transition_pipeline.py:1-35`, `:313`) [read]. Current state is always the fold; nothing stores it as authority. A failed materialise after a successful append is logged and left (`emit.py:871-876`).

**Guards read facts outside the ledger.** Dependencies and the subtask roster come from task-file frontmatter (`emit.py:323`, `:495-520`); the approval stamp and window come from git (`status/lane_head.py:138`, `transition_pipeline.py:181-201`). The row records the git evidence; it does not record which dependency list it was judged against.

**Copies of the transition rules.** Three implementations in two languages, plus projections: core `status/wp_state.py:244` (authority for the CLI) with a derived table at `status/transitions.py:53`; the package's `_ALLOWED_TRANSITIONS` and `validate_transition` (`spec-kitty-events:src/spec_kitty_events/status.py:605`, `:692`); Java `LaneMachine.java` (59 lines), `Guards.java` (189), `ClaimRules.java` (139) and `TransitionFold.java` (204) under `service/command-cli`, with a second Java fold `StatusReducer.java` (433) on the read side [read; line counts executed]. The Mission-level machine has no such table: the step graph is mission-type data interpreted by the runtime, and its position is not an event in the shared log.

**Order.** The fold sorts by the writer's wall clock `at`, then `event_id`, with a lift for departures from `approved` (`spec-kitty-events:src/spec_kitty_events/diary.py:1943-1970`, called from `spec-kitty:src/specify_cli/status/reducer.py:200-205`) [read]. Rows carry no sequence number and no causal parent.

**Concurrent writers.** In one clone: one lock file per Mission under the git common directory serialises every worktree (`status/locking.py:183-200`, `:319`) [read]. Across branches and clones: no lock; rows are unioned by the `spec-kitty-event-log` merge driver, which refuses a fork between a backward and a forward move (`status/event_log_merge.py:1-40`) [read]. `meta.json` has its own lock and merge driver.

**Interrupted operations.** Appending and committing are separate steps. An append with no commit leaves rows only in a working tree; the coordination write guard refuses the opposite case, a working tree that lost committed rows (`coordination/status_surface_guard.py:46`) [read]. A row that is not valid JSON is refused on read (`status/store.py:341-346`). Consolidation keeps its own resumable journal outside the ledger (`consolidation/state.py:189`).

**An event that names a commit which later changes.** The approval stamp is a commit id inside the row. If the lane is rewritten the stamp is no longer on the lane and consolidation refuses with `APPROVAL_STAMP_NOT_ON_LANE`; a lane that moved on refuses with `LANE_MOVED_AFTER_APPROVAL` (`consolidation/approved_bound.py:10-18`, `:86`) [read]. The remedy is a new approval, which is a new row. `accepted_from_commit` and `merged_commit` sit in `meta.json`; I found no check of them against history [inferred].

## 7. Planning artefacts: intent, and state that leaked in

| Document | Intent (keep) | Operational state found in it |
|---|---|---|
| `tasks/WP*.md` frontmatter | `work_package_id`, `title`, `dependencies`, `requirement_refs`, `subtasks` (roster), `owned_files`, `execution_mode`, `task_type`, `agent_profile`, `role`, `phase` | `lane` (102 files), `agent` (1,673), `shell_pid` (1,510), `history` (3,693), `base_commit` (1,609), `review_status` (64), `reviewed_by` (61), `status` (35), `assignee` (21); also `merge_target_branch`, `planning_base_branch`, `branch_strategy` (copies of Mission topology) |
| `tasks.md`, `wps.yaml` | the work-package list and dependencies as planned | a status block in `tasks.md` (the registry calls it derived) |
| `meta.json` | identity, type, name, purpose, `created_at`; policy: retention, waivers, `commit_to_target`, `change_mode` | target and topology as they evolve; acceptance; landing; discard; `mission_number`; `status_phase`; in one Mission 40 ad hoc evidence keys written by hand |
| `lanes.json` | none; it is computed from the task files | lane membership, write scope, a copy of both branches |
| `retrospective.yaml`, matrices, review-cycle files | the content is a deliverable | their status is also in event rows or in `meta.json` |

Counts are non-empty values [executed: step A]. `WPMetadata` still declares the runtime fields (`status/wp_metadata.py:205-330`) [read].

**What breaks if the operational fields are removed from the documents.** For the sampled read commands (steps 3 to 5): removing the runtime fields from frontmatter breaks nothing. Removing acceptance and landing fields from `meta.json` changes what `accept` and `next` say, because those fields are the authority and no event stands behind them. Removing `tasks.md` moves `next` back to the start. Write commands were not measured. Two code paths would need another source: the frontmatter `lane` mirror writer (`status/emit.py:640-672`) and the enumeration of work packages from task files (`cli/commands/agent/tasks_status_cmd.py:500`).

## 8. Telemetry

Recorded today that is neither history of decisions nor state:

| Item | Where | Mixed into |
|---|---|---|
| `shell_pid`, `shell_pid_created_at` | 8,305 lane rows (`policy_metadata`), 3,120 annotations, 1,510 task files | the ledger and the planning files |
| `pre_review_gate` results, `rollback_reset`, `status_history_repair` | `policy_metadata` on lane rows | the ledger |
| Free-text notes (5,230) | annotations, `status.json` | the ledger |
| `MissionNextInvoked` (1,390 rows) | `mission-events.jsonl`, tracked | a log that also holds gate facts |
| Run journal, frozen template, absolute `template_path` of the writer's machine | `.kittify/runtime/runs/<id>/` | the only store of step position |
| Op records (4,005 tracked files) | `kitty-ops/` | own store; optional link to a Mission |
| `materialized_at` | `status.json` | makes a derived, committed file change on every write |
| Lifecycle labels (`stale`, `abandoned`) by day thresholds | computed, `.kittify/derived/` | a function of today's date (`status/lifecycle.py:255-283`) |

The claim is the mixed case: who holds the work package is state, the process id is telemetry, and both are in one row.

## 9. Labels (R17)

- **Current:** lane rows and annotations (work packages); `meta.json` (Mission); run files (step position); task files (existence, dependencies).
- **Transitional, no stated end:** `status_phase` and the frontmatter `lane` mirror (`emit.py:580-592`); `mission-events.jsonl`; the `"5.0.0"` envelope; committed `status.json`.
- **Legacy:** runtime fields in frontmatter; the `tasks.md` status block; `.kittify/canonical-events.jsonl`; `WPCreated.depends_on`.
- **Intended target, present and unused:** the package's Mission lifecycle kinds; the write-service contract.

## 10. Uncertainty

**Would change a decision.**
- Whether the 341 all-`done` Missions without `merged_at` landed before the marker existed or are a live gap. If live, "landed" has two definitions in use today.
- Whether a consumer outside these clones reads `MissionCreated`, the phase events or `WPCreated`. In core they are unread.
- Whether step position for non-WP Missions must be shared. Today a `plan` Mission cannot be resumed from a second clone (step E).

**Safe to settle by experiment.**
- Strict replay of legacy logs through the state machine (268 logs have discontinuities by my count, which does not apply the reducer's lift or seed rules).
- Whether `lanes.json` is recomputable byte for byte from the task files.

**Limits.** The clone has no coordination branches or lane worktrees, so the coordination read sources were not exercised. Java was read, not built. The deletion experiment covers read commands only.
