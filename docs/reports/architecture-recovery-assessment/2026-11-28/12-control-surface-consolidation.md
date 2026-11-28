---
doc_status: draft
updated: '2026-11-28'
---

# 12. Control-surface consolidation

Consolidator K6, profile `architect-alphonso` (its verb "decide" yields to the envelope: this file recommends). Inputs: the surfaces paper C1 (`surfaces/`), the challenge CH2 (`challenge/`), E2 (`state/`), and deliverable 13. Paths are relative to core's `src/specify_cli/` at head `48e0e58cf0` unless a repository is named; `ORC:` is `spec-kitty-orchestrator`, `MCP:` is `spec-kitty-mcp`, `EV:` is `spec-kitty-events`. Tags: [read] (by me), [executed], [inferred], [relayed X]. The table of operations is `12-control-surface-consolidation.csv`.

## 1. Conclusion

1. **Core has no application layer; the command function is the operation.** Other interfaces call a command function, in five places capturing its printed output, or implement the operation again. Every finding below follows from that structure [relayed C1; CH2 found no error of fact in ten checks].
2. **Three operations have a second implementation** (landing, finalising work packages, recording an analysis report), and **one transition has three doors with different guards**. An approval through two of the doors needs three caller-supplied strings and meets no independence check.
3. **The target is one application-level operation per governed transition, owned by the Mission coordination layer in core**, with adapters that parse, call and render. The Events write service enforces the guards computable from the ledger; Charter owns governance state. The verbs stay; the second implementations go (R23).
4. **The surfaces paper's order needs one correction, and it is a major one.** Putting the independence guard on every door refuses **every** approval of the one external client, not some: `spec-kitty-orchestrator` uses one actor for a whole run. The identity model must come first. This file gives it (section 5) and reorders the steps (section 6).
5. **Guards move in three groups, not one.** Guards that need git or a check result move into the one core operation now and never again. Guards computable from the ledger move once, with the lifecycle definition. Independence moves after identity.
6. **Five steps are safe before any structural change** (S1 to S5): each routes an existing entry point to one existing function and invests in no mechanism the first edition proposes to replace.

Confidence: high on 1, 2 and 6; high on the fact in 4 (read in the client), medium on the identity model as the remedy (one client seen); medium on 5.

## 2. Interfaces and operations in brief

The command layer is `cli/`: 194 files, 107,407 lines, 245 leaf commands under 57 top-level names [relayed C1, executed]. C1 traced about a third of it to the function that does the work. The bodies of the planning commands, `doctor`, `migrate` and the charter commands were not read: a second implementation may hide there.

| Family | Size | Label |
|---|---|---|
| Top-level lifecycle commands | 13 leaves | `specify`, `plan`, `tasks`: transitional shims with no stated end (`cli/commands/lifecycle.py:1-5` [read]); `implement` calls itself an internal compatibility surface |
| `agent` tree | 54 leaves | intended adapters that hold the business rules |
| `orchestrator-api` | 27 verbs, contract 1.31.0 (`orchestrator_api/envelope.py:244` [read]) | intended as adapter; half second implementation |
| `mission`, `mission-type`; `doctor`, `migrate`, `upgrade` | 9 leaves under two names; 40 leaves | `mission` is a legacy alias; each repair mode exists for one store |
| Slash commands, command skills, 45 doctrine skills | 14 names for 17 tools | generated adapters that restate command sequences |
| Git drivers and hooks; files, printed git remedies, environment variables, lowering flags | 8 leaves; about 10 file kinds, 56 message sites, 62 names, 12 flags | current; mostly undeclared interface |

The matrix has 46 rows over 20 operations. Six operations have three or more doors; claiming has six. Two already have the target shape: decisions (`decisions/service.py`) and Ops (`invocation/executor.py`), each wrapped by thin adapters. They show the consolidation is ordinary work.

## 3. Findings by class

### 3.1 Equivalent operations with several implementations

| Operation | Implementations | Evidence |
|---|---|---|
| Land a Mission | `consolidate` runs `_run_lane_based_consolidation` under a lock; the API verb runs its own `_execute_lane_merge` for Missions with code lanes, and calls the command's executor with the console captured for planning-only Missions | `consolidation/executor.py:991` [read]; `orchestrator_api/consolidation.py:679-828`, `:273-300` [relayed C1] |
| Finalise work packages | `agent mission finalize-tasks` (lanes, settlement, planning pin; about 7,600 lines) and `agent tasks finalize-tasks` (writes dependencies into frontmatter; 622 lines), under one verb name | `cli/commands/agent/mission_finalize.py:1584`; `agent/tasks_finalize.py:573` [relayed C1] |
| Record an analysis report | the command writes and commits inline; the API has its own write | `orchestrator_api/design_phase.py:751, 893-897` [relayed C1] |
| Claim a work package | one status core, three sequences in front of it; the code names "the third claim path" | `cli/commands/agent/workflow.py:2027` [read] |

### 3.2 Different validation, authorisation or integrity for one operation

**Moving a work package.** Three doors reach the same transactional emit.

| Guard | `agent tasks move-task` | `agent status emit` | `orchestrator-api transition` |
|---|---|---|---|
| Edge table, dependency readiness, `for_review` commit gate | yes | yes | yes |
| Implementation evidence | commits to owned files, from git | a caller flag, else "any earlier event for this work package" (`status/emit.py:549-551` [read]) | the same; `--implementation-evidence-present` is an assertion (`orchestrator_api/wp_lifecycle.py:852-854` [read]) |
| Pre-review regression gate; actor is the assignee; feedback file on rejection; issue matrix | yes | no | no |
| Approver independent of implementer | yes (`cli/commands/agent/tasks_move_task.py:1440-1484` [read]) | no | no |
| Policy metadata | no | no | required for five lanes (`wp_lifecycle.py:78-89` [read]) |
| Allocates a workspace on `claimed` | no | no | yes |

The independence rule reappears at `accept` and at landing, because an earlier door does not carry it.

**Landing a Mission.** For a Mission with code lanes the API verb applies the refusals that can be asked before any branch moves and none of the guarantees that need state across the run: no lock, no run record, no approved claim, no check after the merge, no rollback (`orchestrator_api/consolidation.py:586` says so itself [read]). Three default strategies exist for one operation: squash for `consolidate`, merge for the API (`:1052` [read]) and merge for `agent mission merge` [relayed C1; CH2 C-07].

**Elsewhere** [relayed C1]: the Charter precondition runs on `agent action implement` only; the review lock and origin fast-forward on `agent action review` only; at `accept` the API is the stricter door; cancelling a work package is unguarded on every door; a Mission is discarded by a marker in `meta.json` with no event.

### 3.3 Duplicated rules and transition logic

| Rule | Copies [relayed C1] |
|---|---|
| Subtasks complete before review | `agent/tasks_transition_core.py:883` and `status/emit.py:495`, which "mirrors the CLI door exactly" |
| Who owns a work package; dependency readiness | two sites; the in-lock guard plus four pre-flights |
| "Implementation evidence present" | three meanings: owned-file commits, any earlier event, a caller's flag |
| All work packages approved or done; fully canceled lanes do not land | each in the command path and again in the API ("host parity") |
| The edge table itself | core, the Python events package, and Java `LaneMachine.java` [relayed E2] |

### 3.4 Legacy beside replacement

`specify`, `plan`, `tasks` (shims); `implement` (internal by its own help, named in 4 prompts and 24 skills and guides); `agent mission merge` and `agent mission accept`; the `mission` group; four `[REMOVED]` stubs still registered; `agent tasks finalize-tasks`; three hidden aliases [relayed C1]. And the API's own rename: `merge-mission` became `consolidate-mission` with no alias (`orchestrator_api/consolidation.py:1040-1044`, `commands.py:619` [read]), while both known clients still call the old name (`ORC:src/spec_kitty_orchestrator/host/client.py:399`; `MCP:src/tools.zig:739` [read]).

One marker reads both ways. `MissionStatus.transition` (`status/aggregate.py:668` [read]) has one caller module, the weakest door (`cli/commands/agent/status.py:503` [read]). It is a generation marker and also the nearest thing to the target operation. It sits in the status package, which deliverable 13 empties; the operation belongs in the coordination layer.

### 3.5 Internals that became contracts

All [relayed C1].

- **The `--json` output of `agent` commands**: 143 options in 71 modules; the API scans printed lines for the first JSON object and deletes keys its contract does not list.
- **Private functions**: the API imports underscore-prefixed names of the command layer, among them `_mark_wp_merged_done` and `_run_lane_based_consolidation`; 14 or 15 modules outside `cli/` import from `cli/commands` (CH2 C-10).
- **Patch seams**: command modules re-export names so that test patches keep intercepting; the suite fixes the module layout.
- **Python internals of the status package**, imported by `spec-kitty-events` to generate parity fixtures.
- **Git layout, files, variables**: 56 messages print git commands as the remedy; help text tells the operator to correct `lanes.json` by hand; of 62 environment variable names 15 are documented and three lower a guard.

### 3.6 Declared contracts that nothing consumes

`consolidate-mission` is named by no file in ten sibling repositories; 17 of 27 API verbs are called by neither known client; the status produce seam has no registrant [relayed C1]. Under R15 this is not evidence that programmatic control is unneeded. It shows that a version number did not keep clients current.

## 4. Target

One application-level operation per governed transition (R24). An adapter parses input, calls one operation and renders the result. No adapter calls another adapter. No adapter may supply a fact the operation can observe.

| Layer | Owns |
|---|---|
| **Mission coordination layer (core)** | the operations; the work-package lifecycle definition as data; guards that need git or a reported check; `decide`; the acceptance listing |
| **Events** | the append; the generic interpreter that enforces ledger-pure guards (edge legality, continuity, dependency readiness, exclusive claim, independence of identities); the fold |
| **Charter** | governance state and mission-type content, including the guard lists of steps |

C1 gives the edge table to Events; E2 gives the definition to coordination and its enforcement to Events. I follow E2 (deliverable 13, section 7): one definition as data, interpreted at the writer.

| Operation | Guards it owns | Records | Adapters: intended | transitional (end) | legacy, retire |
|---|---|---|---|---|---|
| `create_mission` | duplicates, protected target, type exists (Charter lookup) | `mission.created` | `agent mission create`; API `specify`; slash command | top-level `specify` (4.0) | `mission run` alias |
| `set_up_plan` | step exit conditions | step event | `agent mission setup-plan`; API `plan` | top-level `plan` (4.0) | |
| `finalise_work_packages` | dependencies, ownership overlap | `wp.created`, `wp.plan.revised` | `agent mission finalize-tasks`; API `tasks` | top-level `tasks` (4.0) | `agent tasks finalize-tasks` |
| `claim_work_package` | dependencies, ancestry, Charter precondition, bulk-edit, exclusive claim; calls workspace allocation | claim transition with principal and agent | `agent action implement`; API `start-implementation` | | top-level `implement` as a door; API `transition --to claimed` |
| `submit_for_review` | subtasks; implementation evidence in **one** meaning, observed from git; the named checks | transition naming the submitted commit | `move-task --to for_review`; API `transition` | | evidence flags on the API |
| `claim_review` | review claim is exclusive; freshness | transition | `agent action review`; API `start-review` | | the review lock file |
| `record_review_verdict` | independence of agents; feedback on rejection; issue matrix | verdict transition, or `wp.reviewer.selfapproved`; feedback as attachment | `move-task --to approved or planned`; API `transition` | | approval as a bare lane name |
| `cancel`, `block`, `reopen` work package | actor and reason | transition | all doors | | |
| `override_work_package` | actor, reason; operator act | `wp.override.recorded` | **`agent status emit` becomes this**, renamed or not | | `--force` on other doors |
| `accept_mission` | readiness, evidence, freshness, listing | `mission.accepted` | `accept`; API `accept-mission` | | `agent mission accept` |
| `land_mission` | accepted commit is current; one compare-and-swap of the target | nothing; landing is observed (deliverable 13, Rule L) | `consolidate`; API `consolidate-mission` | API alias `merge-mission` (API 2.0) | `agent mission merge`; `merge` stub |
| `close`, `cancel`, `reopen` Mission | landed, or confirmed | events | `mission-type close` | `mission` alias (4.0) | discard marker |
| `advance_step` | step exit conditions from the type lock | step event | `next`; API `next`, calling the function | | output capture |
| decisions; Ops | as today | as today | as today (already thin) | | |
| `activate_governance` | plan, then commit | activation state | `charter activate` | core's `charter.activation` (ADR `2026-10-16-1`) | |
| `rebuild_projection` | none | nothing | one command | | two `materialize` commands; reconcile; most `doctor --fix` modes, when state derives from the ledger |

Three points of the challenge change C1's table.

- **The operator door stays.** `agent status emit` is the documented recovery door (`docs/guides/how-to/recovery/recover-from-implementation-crash.md:80` [read]) and the door of two scenarios [relayed CH2 C-13]. It is kept as the one recorded override, not folded into silence and not a peer of `move-task`.
- **Later gates.** C1 calls repetition at `accept` and landing a defect; E2 re-checks facts there. Both hold once the two things are told apart. A **decision** (a verdict, its independence) is judged once, at the operation, and never re-judged. A **git fact** (the approved commit is still an ancestor) can change and is observed again by the same function. One rule, called at two times, is not a second implementation.
- **What an adapter may assert.** For guards computed from git, nothing: the operation observes them. A reported check is an event with an identity. A second client that writes to the Events service directly meets the ledger-pure guards only; it is outside the contract until identity exists.

## 5. Identity before independence

**The fact.** `HostClient` is "instantiated once per orchestration run with a fixed actor identity" (`ORC:src/spec_kitty_orchestrator/host/client.py:98-118` [read]) and passes `host.actor` on every transition (`ORC:.../loop.py:520-532` [read]). The reviewing agent appears only inside `review_result` and `evidence.review` (`loop.py:570-573`, `:600-608` [read]). So every approval the client records is by the implementing identity. C1's S6 says an implementer's approval "starts to refuse"; for this client all approvals refuse. `MCP:` passes an actor per call (`src/tools.zig:190-289` [read]), so its behaviour depends on its caller.

**The client already knows the answer.** It selects a reviewing agent distinct from the implementing agent and holds both ids (`loop.py:265`; `ORC:.../scheduler.py:152` [read]). In single-agent mode it reviews with the implementing agent by configuration (`ORC:.../config.py:79-80` [read]).

**The model.**

| Element | Rule |
|---|---|
| Two fields on every recorded transition | **principal**: who delegates and answers for the act (a person, or an orchestrator run). **agent**: who acted, as `tool:model:profile`, with the Op as provenance where one exists |
| Independence | the existing predicate (`status/models.py:411` [read]) applied to the **agents** of the implementing claim and of the verdict. Equal principals are allowed: one orchestrator may delegate both |
| Self-review | a different, named fact: `wp.reviewer.selfapproved` (a registered event kind). It is recorded, shown at `accept`, and does not count as an independent verdict. Whether a Mission may be accepted with self-approved work packages is policy in the lifecycle definition |
| Policy metadata | provenance of the principal; no longer a second identity model beside `tool:model:profile` (`orchestrator_api/envelope.py:262-270` [read]) |
| Strength | identities are asserted strings on every door. The guard catches mis-wiring and unintended self-approval, not a caller that lies. Stating a trust level per principal is the alternative, below |

**Named alternative.** A trust level: an orchestrator is a trusted principal that may assert review facts, and the API door is weaker by declaration. It needs no client change. It keeps two guarantees for one operation, which R23 asks to remove, and the record cannot tell a reviewed approval from an asserted one. I recommend the two-field model; the architect decides.

**Workable?** The API change is additive (a per-call `--agent`, a 1.x minor). The client passes ids it already holds. Not built; one client seen.

## 6. Order

| Step | Change | When | A consumer notices |
|---|---|---|---|
| S1 | API `consolidate-mission` calls the one landing executor for every Mission, as it does for planning-only Missions | before structure | landing can refuse after the merge and roll back; the default strategy becomes the project's. Neither client calls this verb name today |
| S2 | restore `merge-mission` as an alias, or declare API 2.0 and update both clients | before structure | both clients can land again |
| S3 | API `start-implementation` and top-level `implement` call the claim sequence of `agent action implement` | before structure | the API gains the Charter precondition, the bulk-edit gate and the protected-branch refusal: calls that succeeded may refuse |
| S4 | `agent mission merge` passes no strategy; remove the four stubs and `agent tasks finalize-tasks`; one `materialize` | before structure | scripts that call stubs already fail |
| S5 | API design verbs call functions that return values; the output capture goes | before structure | nothing, if payloads are kept |
| **S7** | **identity: principal and agent on every transition; `--agent` on the API; the client sends it** | **before S6** | additive |
| S6a | guards that need git or a check move out of `cli/commands/agent/` into the operations; `agent status emit` and API `transition` route through them; the evidence flags lose effect | after S5; needs no Events binding | an orchestrator that asserts evidence is refused where git disagrees |
| S6b | independence in the one verdict operation, first reporting what it would refuse, then enforcing | after S7 and a client release | a self-approval is recorded as one |
| S6c | ledger-pure guards, independence included, as data enforced at the writer | with the lifecycle definition (deliverable 13, E-4) | none beyond S6a and S6b |
| S8 | acceptance, cancellation and retarget as events; landing observed | with deliverable 13, E-2 and E-3 | readers of `meta.json` markers; the client stops writing `done` |

**Disagreement kept.** C1: S6 must not precede the Events binding, or the guards move twice. First edition (`07` T5, `09` D23): every guard into one core operation early. CH2 splits them, and I follow: S6a moves once and stays in core in every design; S6c moves once, later. Independence is the exception: it is one predicate, the hazard is live, and it is taken in core at S6b and restated as data at S6c. That is one deliberate double move.

**Tests.** Guards are tested through patches on command-module names (3.5). S6a breaks patches, not behaviour (deliverable 10). CH2 proposes a test driver whose verbs are the operations of section 4 as the first client of the application layer; it fixes the operation names before S6a.

**Risk of the other orders.** S6 before S7 breaks the one client by design. S6a after the Events binding leaves the weaker doors open through the migration. S1 after the replacement of landing leaves the replacement two caller surfaces.

## 7. Breaking changes (R16)

| Change | Consequence | Affected | Migration and cost |
|---|---|---|---|
| S1, S2: API landing through one executor; the verb name | new refusals, resume state, another default history shape | `ORC:`, `MCP:` (both broken on the verb name today) | pass `--strategy merge` to keep the shape; alias until API 2.0 |
| S3: one claim sequence | claims that succeeded may refuse | orchestrators | the refusals carry codes; one client update |
| S6a: evidence observed, not asserted | `--subtasks-complete` and `--implementation-evidence-present` lose effect | `ORC:.../host/client.py:338-344` passes both flags [read; C1 cites `:320, 524`, of which 524 is in `loop.py`]; unknown scripts | flags accepted and ignored with a notice for one minor; then API 2.0 |
| S7 and S6b: identity and independence | an approval with no distinct reviewing agent is recorded as a self-approval; under a strict policy the Mission is not acceptable | `ORC:` (all approvals today); `MCP:` callers; users who approve their own work with one tool | additive field first; a report-only period; a recorded override remains |
| `done` derived from landing (deliverable 13) | `transition --to done` after approval has no subject | `ORC:.../loop.py:586-598` [read] writes `done` on approval; step prompts; the scheduler | accept `done` as an alias of the verdict for one minor |
| Shims and aliases retired | documented commands disappear | README, tutorials, 45 skills, habits | aliases with a notice for one release; transitional, end at the next minor |
| Acceptance and discard as events | `meta.json` markers stop being authoritative | dashboards and doctors that read them | markers written from the events for one release |

No persistent data is lost by S1 to S5 or S7. Unknown callers of the API cannot be excluded; if many exist, S2 is an alias and S6 a major version.

## 8. Uncertainty

Would change a decision:

- Whether an orchestrator is meant to be a trusted principal. The client's construction says it is one principal that delegates; no record states the intent. A "yes, trusted" ruling selects the named alternative of section 5.
- Whether self-approval is an accepted outcome for single-tool users (decides the default policy, not the model), and whether the override door should live under `doctor`.

Safe to settle in a disposable clone: that S1 passes the API conformance fixtures; which tests fail on S4; that an implementer can approve its own work package through `agent status emit` today (read by C1 and CH2, not executed).
