---
doc_status: draft
updated: '2026-11-28'
---

# Control surfaces of the core CLI

Assessor C1, profile `analyst-annie` (it forbids architecture choices; the envelope asks for a target and wins). References are to `spec-kitty` at head, paths relative to `src/specify_cli/` unless a repository or a longer path is given. Tags: [read], [executed], [inferred]. Tables: [interfaces.csv](interfaces.csv) (24 interface families), [operations-matrix.csv](operations-matrix.csv) (46 rows, one per operation and interface).

## 1. Conclusion

1. **Core has no application layer.** The command function is the operation. Other interfaces reach an operation by calling another interface's command function, in five places by capturing its printed output and parsing it again. Where that was not possible, they re-implemented the operation.
2. **Three operations have a second implementation**: landing a Mission, finalising work packages, recording an analysis report. Claiming a work package has one status core and three different pre-claim sequences.
3. **The guards of the work-package state machine live in the wrong layer.** Twelve command guards, the owned-file evidence check, the pre-review gate and the reviewer-independence check sit inside the `move-task` command. Two other doors (`agent status emit`, `orchestrator-api transition`) reach the same transition with the state machine's guards only. An approval through those doors needs three caller-supplied strings.
4. **The first edition's finding on landing is confirmed and narrowed.** `orchestrator-api consolidate-mission` runs most pre-mutation refusals. It has no lock, no approved claim, no check after the merge, no rollback and no recovery, and a different default strategy.
5. **The contract is on the wrong side.** The versioned API has two known callers; both still call a verb that no longer exists, and no repository outside core names its replacement. The unversioned `agent` commands and their JSON output are what generated prompts, 45 skills and the API itself depend on.
6. **Two parts already have the target shape**: decisions (`decisions/service.py`, wrapped "1:1" by both adapters) and Ops (`invocation/executor.py`). They show the consolidation is ordinary work, not a redesign.

Confidence: high on 1 to 4 (read line by line), medium-high on 5 (grep over the sibling clones; an unknown external caller cannot be excluded).

## 2. What was covered

The command layer is `cli/`: 194 files, 107,407 lines, and 245 leaf commands under 57 top-level names [executed: walk of the Typer tree with every callback's module and line; `find`/`wc`].

| Depth | What | Share of `cli/` |
|---|---|---|
| Entry point traced to the function that does the work, guards read | work-package transitions and claims (`agent/tasks*.py`, `agent/status.py`, `agent/workflow*.py`, `implement*.py`), landing and acceptance wrappers, lifecycle shims, Mission close, and all of `orchestrator_api/` (5,855 lines, outside `cli/`) | about 25,000 lines, a quarter, read in part; perhaps 6,000 lines read closely |
| Wiring only (which function an entry calls) | decisions, Ops, `next`, record-analysis, charter activation writers, the two `materialize` commands | about 10,000 lines |
| Enumerated, not traced | `doctor` (25 leaves), `migrate` (14), `upgrade`, `init`, `charter` beyond activation (12,135 lines), `tracker`, `glossary`, `retrospect`, the 9,000 lines of `agent/mission_finalize*.py` and `mission_setup_plan.py` bodies | the rest |

So: every command is mapped to its callback; about a third of the layer has a traced call chain; the bodies of the planning commands, the repair modes and the charter commands are not read. Findings below are limited to what was traced.

## 3. Inventory in brief

| Family | Size | Stability | Label |
|---|---|---|---|
| Top-level lifecycle commands | 13 leaves | documented | `specify`, `plan`, `tasks` are transitional shims with no stated end (`cli/commands/lifecycle.py:1-5`); `implement` calls itself internal (`cli/commands/implement.py:422-431`) |
| `agent` tree | 54 leaves | undeclared, but what prompts call | intended adapters, holding the business rules |
| `orchestrator-api` | 27 verbs, contract 1.31.0 (`orchestrator_api/envelope.py:244`) | declared, versioned | intended as adapter; half second implementation |
| `mission` and `mission-type` | 9 leaves under two names | documented | `mission` is a "backward-compatibility shim" (`cli/commands/mission.py:1-10`) |
| `doctor`, `migrate`, `upgrade` | 40 leaves, 9 write flags on `doctor` | documented | repair and transition |
| Generated slash commands and command skills | 14 names for 17 tools | generated | adapters that restate command sequences |
| Hidden git drivers and hooks | 8 leaves | persisted in each clone's git configuration | current |
| Files, printed git remedies, environment variables, lowering flags | about 10 file kinds, 56 message sites, 62 variable names, about 12 flags | mostly undeclared | see 4.5 |
| Python imports from other repositories | about 10 sites in `spec-kitty-events` | undeclared | transitional |

## 4. Findings

### 4.1 Operations with more than one implementation

| Operation | Implementations | Evidence |
|---|---|---|
| Land a Mission | `consolidate` runs `_run_lane_based_consolidation` (lock, 15 phases). The API runs its own `_execute_lane_merge`. | `consolidation/executor.py:991, 1222, 535`; `orchestrator_api/consolidation.py:679-828` [read] |
| Finalise work packages | `agent mission finalize-tasks` (lanes, topology settlement, planning pin; about 7,600 lines) and `agent tasks finalize-tasks` (parses `tasks.md`, writes dependencies into frontmatter; 622 lines). Same verb name. | `cli/commands/agent/mission_finalize.py:1584`; `agent/tasks.py:1396`, `agent/tasks_finalize.py:573` [read] |
| Record an analysis report | the command writes and commits inline; the API has its own `_do_record_analysis_write` and imports three private preflight helpers from the command module | `cli/commands/agent/mission_record_analysis.py:447-570`; `orchestrator_api/design_phase.py:751, 893-897` [read] |
| Claim a work package | one status core, three sequences in front of it. The code names them: "the third claim path". | `status/work_package_lifecycle.py:288`; `cli/commands/implement.py:375`; `agent/workflow.py:1776, 2027`; `orchestrator_api/wp_lifecycle.py:536` [read] |
| Rebuild the status snapshot | `materialize` writes `.kittify/derived/<slug>/`; `agent status materialize` writes the committed `status.json` | `cli/commands/materialize.py:108`; `agent/status.py:602` [read: entry] |
| Mission status aggregate | `MissionStatus.transition` is declared "the sole write entry point". One module uses it. | `status/aggregate.py:668`; `cli/commands/agent/status.py:499-503` [executed: grep, 1 caller module] |

The last row is a generation marker (R14): an aggregate root was introduced as the single door and adopted by the weakest door only.

### 4.2 Interfaces that apply different guarantees to one operation

**Moving a work package.** Three doors reach `emit_status_transition_transactional` (`coordination/status_transition.py:1626`).

| Guard | `agent tasks move-task` | `agent status emit` | `orchestrator-api transition` |
|---|---|---|---|
| Edge table, dependency readiness in lock | yes | yes | yes |
| `for_review` commit gate | yes | yes (`agent/status.py:493`) | yes (`wp_lifecycle.py:911`) |
| Subtasks complete | computed, twice (4.3) | inferred unless forced | inferred; also a caller flag |
| Implementation evidence | commits to owned files, from git (`agent/tasks_move_task.py:1190-1332`) | caller flag, else "any earlier event for this work package" (`status/emit.py:549-551`) | same; `--implementation-evidence-present` is an assertion (`wp_lifecycle.py:852-854`) |
| Pre-review regression gate | yes (`agent/tasks_move_task_gates.py:1695`) | no | no |
| Actor is the assignee | yes (`agent/tasks_transition_core.py:540`) | no | no |
| Rejection needs a feedback file; review-cycle record written | yes (`:703`, `:611`) | no | no |
| Approver independent of implementer | yes (`agent/tasks_move_task.py:1440-1484`) | no | no |
| Issue matrix, done ancestry, review currency | yes (`agent/tasks_transition_core.py:904-930`) | no | no |
| Policy metadata | no | no | required for five lanes (`wp_lifecycle.py:78-89`) |
| Allocates a workspace on `claimed` | no | no | yes (`wp_lifecycle.py:913-920`) |

All [read]. Through the last two doors an approval passes the state machine with a `review_result` holding a reviewer, a verdict and a reference: three strings (`status/wp_state.py:710-721`). The independence rule then reappears at `accept` and `consolidate` (`orchestrator_api/consolidation.py:660`; `cli/commands/accept.py:1405`). This is the mechanism behind the first edition's case 3.8: later gates repeat a rule because an earlier door does not carry it.

**Landing a Mission.**

| Guarantee | `consolidate` | `orchestrator-api consolidate-mission` |
|---|---|---|
| Protected-target, retarget and skip-worktree refusals; evidence and independence; origin freshness; merge gates; approval bound up front | yes | yes (`orchestrator_api/consolidation.py:708-715, 751, 762, 134`) |
| Global merge lock | `consolidation/executor.py:1222` | none |
| Run record, `--resume`, `--abort`, `--dry-run` | yes | none ("no resume state on this path", `:783`) |
| Approved claim with the mixed-lane and canceled-content axes | yes | none |
| Reconciliation check after the merge | yes | none: "merges lanes with no claim and no gate behind it (and no rollback)" (`:586`) |
| Rollback | one authority (`consolidation/rollback.py`) | none; a failure after the first lane~ merge leaves the branches moved |
| Coordination teardown and bookkeeping projection | yes | no; deletes the Mission branch only (`:779-781`) |
| Default strategy | squash (`consolidation/config.py:7`) | merge (`:1052`) |
| Attestations, `--dependency-ref` | yes | none |
| Records `done` | its own bookkeeping phase | the command module's private `_mark_wp_merged_done` (`:691, 818`) |

So the precise statement is: for a Mission with code lanes the API verb applies the refusals that can be asked before any branch moves, and none of the guarantees that need state across the run. For a planning-only Mission the same verb already calls the command's executor, with its console captured (`:273-300`). One verb, two landing implementations, chosen by the shape of `lanes.json`. The file's own comments record each pre-check being added after a defect (#4796, #5814, #5939, #4934), which is how a mirror converges: one incident at a time.

**The same shape elsewhere.**

| Operation | Difference | Evidence |
|---|---|---|
| Claim | Charter precondition and sparse-checkout preflight: `agent action implement` only. Bulk-edit gate and protected status-commit refusal: the two CLI paths only. Claim-ancestry gate: `agent action implement` and the API, not top-level `implement`. | [executed: grep cross-tabulation over the entry modules]; `agent/workflow.py:1904-1930`; `implement_phases.py:368-374` |
| Claim a review | review lock, origin fast-forward and bulk-edit diff gate: `agent action review` only | `agent/workflow.py:2718` onwards; `orchestrator_api/wp_lifecycle.py:709-760` |
| Accept | here the API is the stricter door: strict metadata is pinned, while the command has `--lenient`, `--no-commit` and waivers. The API restates "all work packages approved or done". | `orchestrator_api/consolidation.py:951-956, 972`; `cli/commands/agent/mission_accept_merge.py:85-130` |
| Cancel a work package | unguarded in the state machine on every door; the API asks for no policy on a terminal lane | `status/wp_state.py:420-422`; `wp_lifecycle.py:78-89` |
| Land, via `agent mission merge` | same executor, but its default strategy is merge, not squash | `cli/commands/agent/mission_accept_merge.py:301` |
| Identity | CLI: `tool:model:profile` plus a dispatch binding to an Op. API: free-text `--actor` plus policy metadata naming the orchestrator. Two identity models on one event. | `agent/workflow.py:1953-1966`; `orchestrator_api/envelope.py:262-270` |
| Discard a Mission | `git branch -D` and a `discarded_at` marker in `meta.json`; no event | `cli/commands/mission_type.py:615, 929`; `mission_metadata.py:1147` |

### 4.3 Rules stated more than once

| Rule | Copies |
|---|---|
| Subtasks must be complete before review | `agent/tasks_transition_core.py:883` with a legacy `tasks.md` fallback, and `status/emit.py:495`, whose docstring says it "mirrors the CLI door exactly" |
| Who owns a work package | `agent/tasks_transition_core.py:540` and `status/work_package_lifecycle.py:151`; a comment explains a change made "to keep the two ownership checks consistent" |
| Dependency readiness | the in-lock guard, plus pre-flights in `implement_phases.py:394`, `agent/workflow_executor.py`, `orchestrator_api/wp_lifecycle.py:591`, `orchestrator_api/commands.py` (`list-ready`) |
| "Implementation evidence present" | three meanings: owned-file commits (`consolidation/wp_evidence.py:942`), any earlier event (`status/emit.py:549`), a caller's flag |
| All work packages approved or done | `acceptance/__init__.py:1522` and `orchestrator_api/consolidation.py:951` |
| Fully canceled lanes do not land | `consolidation/phase_advance.py:407` and `orchestrator_api/consolidation.py:743, 797, 815` ("host parity") |
| Protected-branch escape variable | the same constant in `git/protection_policy.py:62`, `coordination/commit_router.py:196`, `coordination/policy.py:71` |
| Which lanes need what | `_transition_requires_policy` beside `WPState.is_run_affecting`, with a note not to merge them (`wp_lifecycle.py:83-86`) |

### 4.4 Legacy interfaces active beside their replacement

| Interface | Marks it as legacy | Still called by |
|---|---|---|
| `specify`, `plan`, `tasks` | "shims" in the module docstring | README and tutorials; the API's `specify` verb goes through the shim |
| `implement` | "Internal ... compatibility surface" in its own help | `agent action implement` in process; 4 prompt and 24 skill and guide mentions [executed] |
| `agent mission merge`, `agent mission accept` | older verb, parameter named `feature`, docstring cites `tasks_cli.py` | not named in built-in prompts [executed] |
| `mission` group | shim module | docs (13 mentions) |
| `merge`, `mission switch`, `agent status migrate`, `agent status reconcile` | `[REMOVED]` stubs, still registered | 11 mentions of `spec-kitty~ merge` in skills and guides |
| `agent tasks finalize-tasks` | superseded by the Mission-level command | not named in built-in prompts |
| `agent check-prerequisites`, `agent profile get`, `profiles get` | hidden aliases | unknown |
| API verb names | `merge-mission` was renamed with no alias (`orchestrator_api/consolidation.py:1043`) | `spec-kitty-orchestrator:src/spec_kitty_orchestrator/host/client.py:399`; `spec-kitty-mcp:src/tools.zig`; tracker docs still say `merge-feature` |

### 4.5 Internal mechanisms that became public contracts

- **The `--json` output of `agent` commands.** 143 `--json` options in 71 modules [executed]. The API parses it: `_extract_json_payload` scans printed lines for the first JSON object (`orchestrator_api/design_phase.py:111-131`), then deletes keys the contract does not list (`:252-253`). Prompts parse it too.
- **Private functions.** The API imports eight underscore-prefixed names from the command layer, among them `_mark_wp_merged_done`, `_run_lane_based_consolidation`, `_create_mission_for_specify_json` [executed]. Fourteen modules outside `cli/` import from `cli/commands` [executed]: the dependency runs from the domain into its adapters.
- **Patch seams.** Command modules re-export names so that existing test patches keep intercepting (`agent/tasks.py:42-49`; `agent/tasks_move_task.py:2373-2377`). The module layout is thereby fixed by the suite.
- **Python internals of the status package**, imported by `spec-kitty-events` to generate parity fixtures and by a Java test's peer script (`spec-kitty-events:scripts/conformance/generate_transition_parity.py:1581-1587`).
- **Git layout.** Fifty-six messages print git commands as the remedy [executed]; `refs/spec-kitty/lane-tip/*` and branch names are therefore operator interface.
- **Files.** Help text tells the operator to correct `lanes.json` "by hand" (`agent/mission_finalize.py:1625`). Work-package frontmatter carries guard inputs (`owned_files`, `subtasks`, `dependencies`).
- **Environment variables.** 62 names in source, 15 in user documentation [executed]. Three lower a guard.

### 4.6 Declared contracts that nothing consumes

- `consolidate-mission`: no file in ten sibling repositories names it [executed].
- Seventeen of 27 API verbs (design, decision, `next`, `specify`, `plan`, `tasks`) are not called by either known client [executed: grep of `host/client.py` and `tools.zig`].
- The status produce seam (`status/adapters.py:150-175`) has no registrant in the sibling repositories checked.
- `MIN_PROVIDER_VERSION = "0.1.0"` (`orchestrator_api/envelope.py:245`) gates nothing a client was found to send [inferred].

Under R15 this is not evidence that programmatic control is unneeded. It is evidence that a version number did not keep clients current, and that the API's freedom to change is larger than its cere~mony suggests.

### 4.7 The common cause

Each finding follows from one structure: `cli/commands/agent/*.py` is both adapter and application layer. `tasks_transition_core.py` describes itself as a "pure transition-decision core" and is one; it is placed inside the command package, typed to `move-task`'s inputs, and reproduces the command's historical order, including "the OLD partial-write-on-refusal timing". A good function in the wrong place cannot be shared.

## 5. Target

One application-level operation per governed transition of the Mission and work-package state machines (R24). Adapters parse input, call, render. No adapter calls another adapter. Owner columns follow R22: the Events service owns the edge table, in-lock guards and the append; the coordination layer in core owns guards that need git, workspace or planning facts; Charter owns governance state.

| Operation | Inputs | Guards it owns | Records | Owner | Adapters |
|---|---|---|---|---|---|
| `create_mission` | name, type, target | duplicates, protected target, type exists | `MissionCreated`; planning scaffold | coordination (exists: `core/mission_creation.py:265`); type lookup by Charter | `agent mission create`, API `specify`, slash command. `specify` shim: transitional, end at 4.0 |
| `finalise_work_packages` | Mission | dependencies, ownership overlap, settlement | work-package set as events; lane plan | coordination | `agent mission finalize-tasks`, API `tasks`. `agent tasks finalize-tasks`: retire |
| `claim_work_package` | Mission, work package, actor, Op | dependencies, ancestry, Charter precondition, bulk-edit, exclusive claim | `claimed`, `in_progress` | coordination; workspace allocation is execution infrastructure it calls | `agent action implement`, API `start-implementation`. Top-level `implement`: retire as a door |
| `submit_for_review` | work package, actor | subtasks, implementation evidence (one meaning), regression gate | `for_review` with the reviewed commit | coordination computes facts; Events validates the edge | `move-task --to for_review`, API `transition` |
| `claim_review` | work package, reviewer | review lock, freshness | `in_review` | coordination | `agent action review`, API `start-review` |
| `record_review_verdict` | work package, verdict, feedback, reviewer | independence, feedback on rejection, issue matrix | `approved` or `planned`, with the feedback as event payload or referenced artefact | coordination | `move-task --to approved or planned`, API `transition`. A verdict is an operation, not a lane name |
| `cancel_work_package`, `block`, `reopen` | work package, actor, reason | reason and actor required | event | Events edge; coordination | all doors |
| `transition_work_package` (generic) | work package, lane, actor, force, reason | dispatches to the named operations; force is one recorded act | event | Events | `agent status emit` becomes this, or is retired |
| `accept_mission` | Mission, actor, mode | readiness, evidence, freshness | `MissionAccepted` event (today: `meta.json`) | coordination | `accept`, API `accept-mission`. `agent mission accept`: retire |
| `land_mission` | Mission, options | the whole landing proof | landing event, `done` | coordination | `consolidate`, API `consolidate-mission`. `agent mission merge`, `merge`: retire |
| `close_mission`, `discard_mission`, `reopen_mission` | Mission, actor | landed, or confirmed | events (today: a marker for discard) | coordination | `mission-type close`; `mission` alias: transitional, end at 4.0 |
| `open_decision`, `resolve`, `defer`, `cancel` | as today | as today | as today | coordination (`decisions/service.py`) | intended, already thin |
| `open_op`, `close_op` | as today | as today | as today, moving to Events | coordination (`invocation/executor.py`) | intended |
| `advance_step` | Mission, result or answer | step exit conditions from the Mission type | step event | coordination; a generic engine (R24) | `next`, API `next` calling the function, not the command |
| `activate_governance` | kind, id | plan then commit | activation state | Charter | `charter activate`; core's `charter.activation` is transitional per ADR `2026-10-16-1` |
| Repair | n/a | n/a | n/a | n/a | With state derived from the ledger (R25), `materialize`, reconcile and most `doctor --fix` modes have nothing to repair. Keep one rebuild-projection command |

Generated slash commands and skills stay adapters over the agent commands; they should name operations, not sequences.

## 6. Order

**Before any structural change** (each step routes existing entry points to one existing function; the step is reversible):

| Step | Change | A consumer in another repository notices |
|---|---|---|
| S1 | API `consolidate-mission` calls the one executor for every Mission, as it already does for planning-only Missions (`orchestrator_api/consolidation.py:290`) and as `agent mission merge` does | landing can now refuse after the merge and roll back; default strategy becomes the project's; new refusal codes in `data`; slower. Neither client calls this verb name today |
| S2 | Restore `merge-mission` as an alias, or declare contract 2.0 and update both clients | `spec-kitty-orchestrator` and `spec-kitty-mcp` work again |
| S3 | API `start-implementation` and top-level `implement` call the claim sequence of `agent action implement` | the API gains the Charter precondition, the bulk-edit gate and the protected-branch refusal: calls that succeeded may refuse |
| S4 | `agent mission merge` passes no strategy; remove the four stubs and `agent tasks finalize-tasks`; one `materialize` | scripts that call stubs already fail |
| S5 | API design verbs call functions that return values; delete the output capture | nothing, if payloads are kept |

**With a structural change:**

| Step | Depends on | Notices |
|---|---|---|
| S6 | Move the transition guards out of `cli/commands/agent/` into the operations of section 5; route `agent status emit` and API `transition` through them. Needs the decision which guards the Events write service owns (deliverable 13) and which facts are computed in core. | `transition --to approved` by the implementer starts to refuse; `--subtasks-complete` and `--implementation-evidence-present` lose effect. This is the largest behaviour change for an orchestrator |
| S7 | One identity model on events: actor, and the Op or the policy as provenance | policy becomes optional or universal |
| S8 | Acceptance, discard and landing recorded as events (R25) | readers of `meta.json` markers |

**After:** declare the JSON output of the remaining agent commands as the one contract (or make the API the only machine door and the agent commands its renderers); remove operational fields from hand-edited files; cut the environment switches to a documented set; generate slash commands from operations.

S1 to S5 should precede the replacement of consolidation and lanes proposed in the first edition. S1 does not invest in the present executor: it deletes its mirror (about 600 lines of `orchestrator_api/consolidation.py`), so whichever landing mechanism wins has one caller surface. S6 should not precede the Events binding, or the guards move twice.

The suite is the practical obstacle to S6: guards are tested through patches on command-module names (4.5). Moving them breaks patches, not behaviour. That belongs to deliverable 10.

## 7. Breaking changes (R16)

| Change | Consequence | Affected | Migration |
|---|---|---|---|
| API transition applies the full guards | orchestrators that self-approve or assert evidence are refused | `spec-kitty-orchestrator` (`host/client.py:320, 524`), `spec-kitty-mcp`, unknown external scripts | a recorded `--force` with reason remains; contract 2.0; one update per client |
| API landing through the one executor | new refusals, resume state, different default history shape | same two clients | pass `--strategy merge` to keep history shape |
| Retire shims and aliases | documented commands disappear | users' habits, README, tutorials, 45 skills | keep as aliases for one release with a notice (transitional, end: next minor) |
| Discard and acceptance as events | `meta.json` markers stop being written | dashboards and doctors that read them | project the markers from events for one release |

No persistent data is lost by S1 to S5.

## 8. Uncertainty

Would change a decision:

- Whether an orchestrator is meant to be a trusted principal that may assert facts (`--implementation-evidence-present`). If yes, the API door is deliberately weaker and the target needs a named trust level, not equal guards. No record read states this.
- Whether external callers of the API exist outside the ecosystem. If many, S2 must be an alias and S6 a major version.
- Whether `agent status emit` is needed as a raw door for recovery. If yes, it should be a `doctor`-class command that records an operator act, not a peer of `move-task`.

Safe to settle by experiment in a disposable clone: that S1 passes the API conformance fixtures; that an implementer can approve its own work package through `agent status emit` today (read here, not executed); which tests fail on S4.

Not established: the bodies of `finalize-tasks`, `setup-plan`, `doctor`, `migrate` and the charter commands. A second implementation may hide there too.
