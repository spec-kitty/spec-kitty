---
doc_status: draft
updated: '2026-11-28'
---

# Executive summary

**Bottom line.** This is the second edition of a read-only assessment of what the Spec Kitty 4.0 release should keep. It is complete in itself: a reader can decide from it without the first edition. The first edition's diagnosis stands. What the product promises is sound and small, the implementation is larger than those needs require by an estimated third to a half of the main repository, and every mechanism examined runs three to six generations of its own solution at once. After reading it the architect gave seven further rulings and asked for three things to be examined: the test suite, the competing entry points of the command line, and whether the state of a Mission can be derived wholly from the event ledger. The answers are: the test suite obstructs in part, through its arrangement and the rules given to agents, not through wrong failures on small changes; three operations are implemented twice and one transition has three entry points with different checks; and Mission state can be derived from the ledger, which for work packages it already is. One point at the centre is not settled and is reported as open below. Nothing here authorises work.

| Measure | Value | Source |
|---|---|---|
| Documented capabilities; rated core | 32; 12 | `needs/capabilities.csv` |
| Python lines in the main repository ("core") | 524,936 | `01` section 5 |
| Excess over what the needs require | a third to a half of core (an estimate) | `02` conclusion |
| Generations of one solution live at once, per mechanism | 3 to 6 | `02` section 3 |
| Test files; test functions | 4,369; 51,300 to 51,700 | `10` section 2 |
| Test functions that reach a private name; that enter through the command line alone | 27%; 5% | `10` section 1 |
| Guarantees the suite holds; asserted today at a behavioural boundary | 41; 22, six of them nightly only | `11` section 1 |
| Sampled tests classed "retain" that survive the proposed changes unchanged | 5 of 15 | `challenge/extension-challenge.md` 2.2 |
| Operations with a second implementation; entry points for moving a work package | 3; 3, with different checks | `12` section 1 |
| Missions whose work-package state is rebuilt from the ledger alone | 816 of 817 | `13` section 2 |
| First-edition decisions: stand / changed / unnecessary / need validation; new | 13 / 8 / 3 / 3, of 27; 9 | `14` section 1 |
| Roadmap steps that do not wait for the open point | 15, and every probe | `14` section 1 |

A Mission is Spec Kitty's unit of planned work, from agreed intent to an accepted result. A work package is one bounded piece of a Mission. "Core" is the main repository, `spec-kitty`. The event ledger is the append-only history of what happened to a Mission; the first edition called it "the record".

**What we found.**

1. **The diagnosis stands; four positions of the first target fall.** The new rulings make the Events and Charter services intended architecture and keep the nine work-package states. So "no service on the command path", "six states", "a Python library writes the ledger" and "about 8 programmatic verbs" are withdrawn (`14` sections 1 and 3).
2. **The test suite is a store of 41 guarantees in a form that must change.** A third of the tests are bound to today's internal structure. Yet the small steps are not blocked, and a true regression is seen at the right level (`10` section 1).
3. **Core has no layer of operations between its commands and its rules.** The command function is the operation, so other entry points copy it or implement it again. An approval through two of three entry points meets no check that the approver is not the author (`12` section 1).
4. **Mission state can be derived from the ledger, on one correction.** Facts that git already holds, such as "landed", are observed and never recorded as state. Everything at Mission level still needs new events (`13` section 1).
5. **The order changes.** Three phases of test work come before every structural step from the fourth on. The step that was the unlock is now the step that waits (`14` section 1).

**Open at the centre.** Where the ledger lives is not settled. If it is kept on its own git ref, it does not travel with the work when a pull request is merged on a forge or comes from a fork, and a forge rule or an agent sandbox may refuse its push. If it is kept as a file on the Mission branch, it travels, and the problems the first edition set out to remove come back. One probe decides (`13` section 5). Until then three steps wait, the large deletion among them.

**What we need from the architect.**

- **Adopt the guarantee catalogue and replace the test rules for agents** (D33). The present rules price a removal above an addition, and every later step is judged against the catalogue.
- **Authorise the probes, the forge and fork probe first** (D17, P11). It is the one experiment that decides where the ledger lives.
- **Rule on identity** (D28): two fields on every event, the principal that delegates and the agent that acted. The one external client records every approval under one actor, so the independence check cannot be consolidated before this.
- **Rule on where the ledger lives, after the probe** (D1 with D2 and D30). Together with integration on approval (D3) it decides whether about 96,000 lines in five packages are replaced as a set or only tidied.

# Part A. The answers in brief, and what changed

## A.1 The eleven questions

| # | Question | Answer | Part |
|---|---|---|---|
| 1 | How problematic is the current architecture? | Seriously, in a narrow and recoverable way. The needs are sound; the implementation is one and a half to two times what they require | B |
| 2 | Which mechanisms add unnecessary complexity? | All eight examined, each to a different share. One shape repeats: a declared mechanism beside the older one it was meant to replace | B |
| 3 | Which capabilities are genuinely needed? | All 12 rated core and all 16 rated important. No capability of either rating is removed | C |
| 4 | What could a simpler architecture look like? | One ledger as the only authority for operational state, a branch per work package, one operation per governed transition, lifecycles as data, two services that each own one store | D |
| 5 | What prevents moving towards it? | 77 present arrangements, 19 of them found by the extension; one root; and tests, gates and rules that make a deletion read as a regression | G |
| 6 | How to get there in steps? | 21 steps and 16 probes; 15 steps do not wait for the open point | H |
| 7 | Is the test suite an obstruction? | In part. It obstructs through private reach, hand-written layout, gates that pin structure, and rules for agents. It does not block small steps, and it catches a real regression. The 41 guarantees are what must be preserved | F |
| 8 | Which control surfaces compete? | Landing, finalising work packages and recording an analysis report exist twice; moving a work package has three entry points with different checks; claiming has six. The target is one operation per governed transition, with thin adapters | E |
| 9 | Can Mission state be fully event-sourced? | Yes for work packages, today. For Mission-level state the events are missing. How the ledger relates to the Mission ref is open | D |
| 10 | In what order? | Register and rules, one test driver, boundary tests; then rerouting of entry points; then identity; then the ledger and lifecycle changes; the large deletion last | H |
| 11 | Which decisions disappeared, changed or need validation? | 3 are ruled and withdrawn, 8 change, 3 need validation, 13 stand, 9 are new | I |

## A.2 What changed since the first edition

The first edition is the nine deliverables `01` to `09` and their report. It stays as issued. The extension added deliverables `10` to `14` and a second challenge. In the tables of this report, a column "Since 1st ed." marks each row: same, changed, withdrawn, needs validation, or new.

| Subject | First edition | Second edition | Why |
|---|---|---|---|
| Who writes the ledger | a Python library in process (a default) | the Events write service; the Python writers are the transitional arrangement | ruling R22 |
| Work-package states | six, "blocked" as a flag | the nine state names stay; two placeholder states go; a forced move becomes its own event | ruling R24 |
| Where the ledger lives | a git ref no checkout holds (conditional) | **open**: that ref, or a tracked file on the Mission branch | forge and fork flows (`13` section 5) |
| "Landed" | an event | observed from git, never recorded | it had two sources (`13` section 5) |
| Rules in force | a compiled bundle committed with the repository, no service | the Charter service through its seam; a committed bundle may stay as a view; needs validation | ruling R22 |
| Programmatic interface | about 8 verbs | the verbs stay as adapters; the second implementations go | ruling R23 |
| Checks behind every entry point | all at once, early | in three groups: git and check guards now, independence after identity, ledger guards with the lifecycle definition | `12` section 6 |
| Test work | a "verify" per step | three phases before the structural steps; tests retire as sets with each step | `10`, `11` |
| The unlock | the step that moves the ledger (T8) | T8 is the step that waits; twelve steps come before it | `14` section 5 |
| Missions in flight | no import | the history is read through a converter and continued; the workspace shape is still decision D8 | `13` section 10 |
| Size of core after the change | about 147,000 lines | not recomputed; needs validation | `14` section 3 |

Three decisions are no longer questions: the writer (D4), the number of states (D5), and whether other systems consume events through the Events service (D21).

<div style="page-break-before: always"></div>

# Part B. How problematic the current architecture is, and what adds complexity

This part describes the **current implementation**. It proposes nothing.

## B.1 The answer

The consolidated judgement is: seriously, in a narrow and recoverable way (`02`). Five statements carry it.

1. **The needs are sound and small.** The problem is in the implementation, not in what the product promises.
2. **The implementation is about one and a half to two times what the needs require.** Summing the deletions the eight assessors name gives about 110,000 lines that serve no need a simpler mechanism would not meet. A further 78,000, the Python charter, are one of two complete implementations of the same thing.
3. **Every mechanism runs several generations of its own solution.** In no case was the older generation removed when the newer arrived.
4. **The incoherence produces defects, not only cost** (section B.4).
5. **It compounds.** Each fix adds a rule and names a new exception. Five decision records about landing carry 41 amendment headings.

The shares are estimates read from each assessor's alternatives, not measurements. Counted lines are pointers for where to look; by the architect's ruling they are not evidence of excess.

## B.2 Where the code is

| Package in core | Lines | Carries |
|---|---|---|
| Command layer (`src/specify_cli/cli`) | 107,407 | every capability's commands, and many rules |
| Charter (`src/charter`) | 77,725 | governance rules, roles, mission-type definitions |
| Landing (`consolidation`) | 36,414 | "only reviewed work lands" |
| Upgrade (`upgrade`) | 33,155 | 144 registered migrations |
| Status (`status`) | 21,397 | the record of work-package state |
| Step runtime (`src/runtime`) | 17,627 | "what next" |
| Agent-tool files (`tool_surface`, `skills`) | 17,229 | commands inside each agent tool |
| Lanes (`lanes`) | 16,574 | isolation of parallel work |
| Coordination (`coordination`) | 15,036 | where status is written |
| About 70 other packages | 182,372 | review, acceptance, migration, helpers and others |
| **Total** | **524,936** | |

The command layer is the largest package: 194 files, 245 commands under 57 top-level names (`12` section 2). It is where rules without an owning module ended up.

Outside core the same capabilities are carried again: an events package and two Java services in `spec-kitty-events`, and a Java charter service of about 137,000 main lines in `spec-kitty-charter`. By ruling R22 these services are **intended architecture**. What is current is that neither is bound: the write service is built and no command calls it, and the charter service has no client in core. That is incomplete extraction, not excess (`14` section 4).

## B.3 Root causes

| # | Cause | Mechanisms it inflates |
|---|---|---|
| RC1 | Status and planning records are tracked files on branches that carry code | workspaces, lifecycle, events, landing |
| RC2 | Built-in mission types predate the extension points and were never moved onto them | mission types, charter, execution, the command layer |
| RC3 | Moves begun and not finished, with both sides live: events to a service, charter to a service, agent files to a reconciler | events, charter, execution, upgrade |
| RC4 | An approval is an event about a shared, moving branch, not a named commit of one unit | landing |
| RC5 | No single Mission value answers target, branches, identity and status location | the command layer |
| RC6 | No upgrade floor: old shapes stay valid inputs | upgrade, and through it three others |
| RC7 | No human identity: the actor is a string the caller asserts | execution, landing |

The extension adds one cause of the same rank: **core has no application layer** (`12`). The command function is the operation. Other entry points call a command function, in five places capturing its printed output, or implement the operation again.

## B.4 Defects that exist today

- A research Mission is blocked at its gathering step. The check waits for events that no source writes (`02`; `11` GP-30).
- The programmatic interface lands a Mission through a second executor with no claim, no gate and no rollback, in the code's own words (`orchestrator_api/consolidation.py:586`).
- An approval through `agent status emit` or the programmatic interface needs three strings from the caller and meets no independence check. On those entry points "implementation evidence" is any earlier event for the work package (`status/emit.py:549-551`).
- The landing verb of the interface was renamed with no alias. Both known clients still call the old name.
- A completed Mission of the `plan` type answers "not started" in a fresh clone of the same commit, because the step position is kept per clone (`13` section 2).
- 148 of 817 committed status snapshots are not what their own log reduces to (`13` section 2).

## B.5 The eight mechanisms

"Essential share" is the consolidator's rough reading of each assessor's alternatives. Packages overlap between rows, so the rows do not add up.

| Mechanism | The need | What exists | Essential share | Generations live |
|---|---|---|---|---|
| Workspaces: lanes, worktrees, topology, coordination | isolated working copies for parallel work | 44,500 lines; 4 topologies; about 120 refusal codes | a third to a half | 5, a sixth proposed |
| Mission types and step runtime | a kind of work as data; one loop that gates steps | 27,000 lines; 7 step lists | half to two thirds | 6 |
| Mission and work-package lifecycle | know where things stand; refuse illegal moves | about 64,000 lines around an 883-line state machine; 17 stores | about half | 3 |
| Event handling | a durable, ordered record | Python in core, a shared package, two Java services | about a third | 3 |
| Charter integration | the right rules to an agent at each step | 78,000 Python lines; about 137,000 Java | a fifth to a third | 3 for activation |
| Execution coordination | decide, hand out, record, ask | about 75,000 lines; 7 ways to drive work; 17 tools | two thirds to three quarters | 3 inside the loop |
| Landing and approval evidence | what lands is what was approved, by another | about 64,500 lines; 15 phases; about 60 refusal codes | a third of the whole | 3 |
| Upgrade and compatibility | bring an older project to the current shape | about 67,000 lines; 144 migrations | a third to a half | 5 |

A topology is the stored choice of how a Mission uses branches. A lane is a branch and working copy that several work packages may share. A refusal code is the name of a reason the tool gives for declining an operation.

The architect asked whether lanes, worktrees, landing and topology management are independently necessary. Worktrees are. The rest is interaction between abstractions: RC1 and RC4 (`02` section 4).

## B.6 One shape repeats

A generic, declared mechanism exists. Beside it runs the older one it was meant to replace. The older one still decides on the common path. So the main path never exercises the extension mechanism, and every rule has two homes (`03` conclusion). Four examples:

- **Built-in types bypass their own extension point.** The exit checks of the four built-in mission types sit in a Python table keyed by the type names (`runtime/next/runtime_bridge_cores.py:859-864`). The declared file that would carry them ships in the same packs. An experiment removed the `plan` entry: the pack definition governed, and every test that drives a plan Mission passed (`10` section 8).
- **The guarantee depends on the door.** The command that lands a Mission runs a claim, a gate and a rollback. The programmatic verb runs none of them (`orchestrator_api/consolidation.py:586`).
- **A gate that gates nothing.** The start-up check for an outdated project compares against a minimum and a maximum that are both 3 (`migration/schema_version.py:22-23`).
- **Software vocabulary inside a generic mechanism.** Two work packages share a lane when their text shares a substring such as "api" (`lanes/compute.py:302`).

The duplication catalogue holds 74 cases in ten patterns. The ranking is a judgement.

| Rank | Pattern | Cases | Removed by |
|---|---|---|---|
| 1 | Compensation for the interaction of the tool's own git surfaces | 9 | status off the code branches; one branch model |
| 2 | One rule implemented in parallel, across languages or repositories | 7 | finishing each move |
| 3 | Built-in types and tools bypass the extension mechanism | 10 | built-ins declared as data |
| 4 | Entry points that enforce different rule sets | 7 | one operation behind every door |
| 5 | Several stores for one fact | 9 | one authority per fact |
| 6 | Unfinished extraction kept in parallel | 6 | completing each split |
| 7 | A domain rule restated at call sites | 7 | one Mission value; shared predicates |
| 8 | Transitional arrangements with no end | 6 | an upgrade floor |
| 9 | Indirection with nothing behind it | 7 | deletion |
| 10 | Vocabulary and parameter redundancy | 6 | one vocabulary |

The fourth pattern is the most dangerous, not the largest. It makes a guarantee depend on which entry point was used. Part E examines it.

## B.7 Several generations at once

"Legacy" marks a generation with no intended future. "Transitional" marks one that exists to move between two shapes. "Intended" marks the destination.

| Subject | Generations live, oldest first | Labels |
|---|---|---|
| Workspace placement | status in the lane worktree; coordination worktree; partition by kind; single branch; size default | oldest is legacy |
| Mission-type definition | `mission.yaml` with a class; a state-machine residue; runtime graph; step contracts; pack descriptors; workflows (dormant) | oldest is legacy, still read |
| Status storage | a field in the work-package file; a log per Mission with a Python fold; the Events write service (built, not bound) | first legacy; second transitional; third intended |
| The state machine | core; the Python events package; a hand port in Java | three copies; one definition is the target |
| Activation of rules | selection lists and legacy keys; activation ledger; Charter service | last is intended |
| Landing gate | reachability; content attribution; presence, cancellation and line checks | current |
| Agent-tool files | per-version migrations; an installer with a manifest; a declarative plan | oldest is legacy |
| "What has run" in an upgrade | version window; two-part ledger; adoption; reconcilers; operator backfills | oldest is legacy |

Seven arrangements were introduced as temporary and have no end in force (`02` section 3).

# Part C. Which capabilities are genuinely needed

## C.1 The promise

Needs were taken from the documentation and the prompts, not from how Spec Kitty's own repositories use the tool. Twelve journeys and 32 needs cover everything the README, tutorials, guides and prompts promise: 12 rated core, 16 important, three optional, one speculative.

No documented need names lanes, a coordination branch, a topology, a partition or an approval stamp. The documentation promises outcomes. Worktrees are the one mechanism the README promises by name (`needs/needs-and-journeys.md`).

Each core capability is carried by more than one mechanism today.

| Core capability | Mechanisms that carry it today |
|---|---|
| Bring a repository under Spec Kitty | 3 |
| The workflow inside the user's agent tool | 5 |
| Intent to an agreed specification by interview | 4 |
| A plan and bounded work packages with dependencies | 4 |
| "What next", and resume in a new session | 6 |
| State of each unit recorded in the repository | 5 |
| Several agents on one Mission without overwriting | 6 |
| Review by someone other than the author | 6 |
| A human accepts the Mission | 4 |
| Only reviewed work lands; preview, resume, undo | 7 |
| Rules stated once, applied at every step | 6 |
| Progress visible to a person and a tool | 5 |

By ruling R24 two concepts are also kept as such: the work-package lifecycle and the Mission state machine. Their implementation may change; their purpose stays.

## C.2 What is not accidental

A separate assessor argued the case for what exists. Of 36 proposed removals, the reason holds and the proposal loses it for 7; the reason is kept by other means for 15; the reason no longer holds for 9; no reason was found for 5.

| Id | Mechanism | The failure that returns |
|---|---|---|
| S1 | Ordering rules and the merge driver for the status log | two clones write one Mission; a stale approval is read after a rejection |
| S2 | Landing locally, without a forge | the solo journey ends at a local landing |
| S3 | Protection of lanes that mix work packages | a canceled sibling's commits land, unless one branch holds one unit of review |
| S4 | The check of where a lane's tests load code from | tests in a lane pass against another checkout's code |
| S5 | Native command files for twelve tools | a user's tool reads neither open format |
| S6 | Narrowing the rule set by allow list; skills absent by default | a version bump of a pack brings rules into force with no human act |
| S7 | The frozen step definition | an upgrade in the middle of a Mission changes its step list |

The extension adds the same kind of finding from the tests. Two guarantees sat behind tests that were rightly classed as removable, and nobody had named them: an approval that names no commit authorises no landing, and a work-package branch starts from one resolved base that contains its dependencies (`challenge/extension-challenge.md` 2.1). The observed rate is 2 in 30; more are to be expected.

## C.3 Gaps in both directions

Three documented journeys have nothing placed to serve them at head: read-only progress for an outsider, tracker issues turned into work, and publishing a landed Mission. In the other direction, closing, reopening and archiving a Mission, and the choice of a topology, exist with no journey behind them.

Nine capabilities have no entry in the guarantee catalogue, among them "a human accepts the Mission". The test assessors sampled what the roadmap touches. Before a step touches one of the nine, its guarantee is written first (`11` section 2.3).

Low use of a mission type, a topology or a capability inside Spec Kitty's own repositories was not taken as evidence that it is unnecessary.

<div style="page-break-before: always"></div>

# Part D. What a simpler coherent architecture could look like

Everything in this part is the **intended target**: a proposal. Nothing in it is built. A line that depends on an open decision says so.

## D.1 The target on one page

| Concept | Carried by | Since 1st ed. |
|---|---|---|
| Mission | a Mission branch that holds the planning folder; planning documents state intent only | same |
| Work package | a branch cut from the Mission tip | same; integration on approval is conditional (D3, D29) |
| Event ledger: the one authority for operational state | one stream per Mission, in append order, written only by the Events write service. **Location open (D1)** | changed |
| Operational state | derived: a fold of the ledger plus observation of git; held in memory or an untracked cache; never committed | changed |
| Work-package lifecycle | one definition as data: the nine state names, the legal moves, the checks per move, the evidence required. A forced move is a separate override event | changed |
| Mission lifecycle | steps and their checks from the mission type, compiled by Charter into a lock file per Mission; fixed outer states | changed |
| Acceptance | one event that names the accepted commit and the commits listed as unreviewed | same |
| Landing | one checked move of the target branch. Observed from git, not recorded; "done" is derived (D35) | changed |
| Identity | two asserted fields on every event: the principal that delegates and the agent that acted (D28) | new |
| Governance | the Charter service, reached through one seam in core; the Python charter in core is transitional | changed |
| Telemetry | untracked local files; no check reads them | new |

A fold is a function that reads the events in order and returns the current state. A git ref is a named pointer to a commit; a branch is one kind.

| Layer | Owns |
|---|---|
| Interfaces: command line, generated agent commands, programmatic interface | parse, call one operation, render; supply no fact the operation can observe |
| Mission coordination (core) | one operation per governed transition; the work-package lifecycle definition; checks that need git or a reported result; "what next"; the acceptance listing |
| Execution infrastructure (core) | branches, worktrees, tool files, checks, the git mechanics of integration and landing; holds no state |
| Events service | the event format and registry; append; the generic interpreter for checks computable from the ledger; the fold and the read interface; attachments; reading of old rows |
| Charter service | packs, activation, precedence, the organisation floor, mission-type content |

Design rules, as revised (`14` section 2):

| Rule | First edition | Now |
|---|---|---|
| R-a | no mutable Mission state in any working tree | **split.** No operational state outside the ledger: ruled (R25). "Not in a working tree" holds under one of the two locations only |
| R-b | one owner per domain rule, reached by every entry point through the same operation | stands |
| R-c | no native process on the per-command path | **withdrawn** (R22). A service is the only writer of its store; the command refuses with a named code when it is absent; no fallback |
| R-d | an event that names a commit is shared only together with that commit | stands under the ref location |
| R-e | core compares no identifier that comes from a pack with a literal | stands |
| R-f | (new) | git facts, "landed" and "integrated", are observed and never recorded as state |
| R-g | (new) | a decision is judged once, at its operation; a git fact is observed again by the same function |

## D.2 Four kinds of state, kept apart

Ruling R25 asks that no second authoritative store of operational state exists. Deliverable `13` places every present store in one of four categories.

| Category | Owner | Where | Rule |
|---|---|---|---|
| Immutable event history | Events | the ledger: streams and attachments | append only; one writer |
| Derived operational state | Events (the fold); core (queries, observation of git) | memory; an optional untracked cache | a pure function of the history and of git objects; never committed |
| Versioned planning artefacts | authors, through coordination operations | git, on the Mission branch | intent only; written before the operation that consumes them |
| Transient execution telemetry | execution infrastructure | untracked local files | no state derives from it; no check reads it |

Where today's stores go:

| Store today | Category or fate |
|---|---|
| `meta.json` | identity, type and creation-time policy: planning artefact. Target after a retarget, acceptance, discard: events. Landing markers: derived from git |
| The status log and the decisions log | history, in the Mission stream |
| `status.json`, the status block in `tasks.md`, other snapshots | projections; not committed |
| Work-package files | definition fields: planning artefact. Runtime fields: retire |
| Review feedback, both matrices, the retrospective | history: attachments of the event that produced them (under the ref location) |
| Run state of "what next" | the cursor retires; the journal is telemetry; the frozen step definition is a planning artefact |
| The landing run record | retires with no successor, while landing is one move of one ref |
| Workspace files, the review lock, Op traces | telemetry, or derived from git |

## D.3 Can Mission state be fully event-sourced?

**Feasible, in two unequal parts** (`13` section 1).

For work packages the ledger is already the authority and is sufficient. In an experiment the work-package states of 816 of 817 Missions were rebuilt from the log alone. With the committed snapshot deleted, no answer changed. With the log deleted and the snapshot kept, every answer was wrong and the validator passed. So the snapshot is disposable and must never be a fallback.

For everything at Mission level the ledger holds nothing that is read. Acceptance, discard, retarget, the choice of topology and the step position live in `meta.json`, in markers or per clone. That part needs new events and a move of authority.

**What is missing.**

- **Events for Mission-level decisions.** Nine kinds are added, among them acceptance, retarget, a revised work-package plan, an override, a reported check, and adoption of an old stream. Landing is deliberately not one of them.
- **A disposition for the existing vocabulary first.** Core writes four row shapes into one file. Seven kinds are written and never read; seven are defined and never written. Deliverable `13` section 3 gives each kind a disposition: keep, split, reuse, or retire.
- **An identity model.** A check that compares identities is only as strong as the identities.
- **A home for four facts** the second challenge found without one: a retarget, a plan changed after finalising, the display number of a Mission, and discard.
- **The decision on where the ledger lives** (next section).

**How the state machines relate to events (R24).** A lifecycle event is produced only by a transition of an explicit machine. There are two: the work-package lifecycle, one definition for all mission types, owned by the coordination layer as data; and the Mission lifecycle, whose steps come from the mission type. One generic interpreter at the writer enforces them. Checks fall into three classes.

| Class of check | Examples | Who can verify | Where it runs |
|---|---|---|---|
| Computable from the ledger | a legal move, dependency readiness, an exclusive claim, independence of identities | the writer | at the Events write service; no entry point bypasses it |
| Observable in git | a named commit exists, changes owned files, is an ancestor of a tip | anyone holding the repository | inside the one core operation, never as a caller's flag; observed again at acceptance |
| Reported | a test run passed | nobody afterwards | recorded as an assertion by an identity; as weak as today's flag until identities are more than strings |

Legacy history does not fit a strict writer as it is: 268 logs hold a row that does not follow from the previous one, and 798 of 3,705 approvals carry a commit stamp. The proposal reads old logs through a converter and continues them after one adoption event. An approval with no stamp then authorises no landing (`13` section 10).

## D.4 The open point: the ledger and the Mission ref

This is the one question at the centre that the assessment does not settle. The architect's preference (R25) is one authority and no second store. Whether a design gives that depends on how the repository is actually worked.

| | (B) one ledger ref per repository, written by the Events write service | (D) a tracked file on the Mission branch |
|---|---|---|
| Authority | the ref | the file at the Mission tip, then in the target tree |
| Travels with a pull request | **no** | yes |
| Bookkeeping commits on the code branch | none | one per event |
| Needs a push nobody makes by default | yes | no |
| Lifecycle documents (feedback, matrices, retrospective) | attachments in the ledger's tree | return to the code branch |
| What comes back | nothing | a Mission tip that moves on every event; a definition of bookkeeping paths at acceptance; a join of the file between clones by git |

**What is settled either way.** "Landed" is observed, not recorded (Rule L of `13`). A Mission is landed when a commit on the target contains the accepted commit. The rule was checked in a scratch repository against a forge landing in three modes: merge commit, squash and rebase. It is recommended under both locations.

**What is not settled.** Under (B), each repository has one authority, its own ledger ref. Three cases remain.

| Flow | Under (B) | Status |
|---|---|---|
| One remote; participants may push the ledger ref | the ledger is pushed with the Mission branch; a forge landing is observed | one authority, if the push is allowed. Not measured |
| The same, push refused by a forge rule or a sandbox | events stay local; acceptance refuses while the ledger is unshared | unusable in that setting |
| A fork; the contributor cannot push upstream | upstream has the code and no record | three answers: import by replay (mechanics checked, judging not built); a sealed copy that travels in the branch (not built); or not supported in 4.0 |

Deliverable `13` recommends (B), with "not supported" as the floor for forks and import by replay as the mechanism, on one condition it could not establish from code: that the ledger ref can be pushed where the product is meant to run. Probe P11 tests exactly that. If the push fails in ordinary settings, (D) with Rule L is the coherent choice. Decisions D1 and D2 are now one decision, with D30 for forks.

A second question hangs on it: may an approval that is not yet shared integrate work into the Mission branch (D29)? If such an approval is later rejected when histories are joined, the integration has already happened. Detecting it from git works in an experiment; whether to permit it is the architect's.

## D.5 What the two candidates agreed on, and where each choice stands

One candidate was written to delete first, the other to consolidate in place. They reached the same four structural choices without seeing each other.

| # | Choice | Standing now | Since 1st ed. |
|---|---|---|---|
| 1 | The ledger is on a git ref that no checkout holds | **open** (D1 with D2) | needs validation |
| 2 | One branch per work package | stands; a pilot measures the cost | same |
| 3 | Approved work is integrated into the Mission branch on approval | **conditional** on D3 and D29 | same |
| 4 | Landing is a tree-equality check and one checked move of the target | stands; landing is observed | changed |

Two rounds of challenge followed. The first graded seven findings major; none overturned the four choices. The second graded eight major. Their combined status:

| Finding | Status | Still the architect's |
|---|---|---|
| Integration on approval moves the join problem to the Mission branch | answered by experiment: join by merge; unreviewed commits listed at acceptance | D3, D29 |
| Nobody pushes the ledger; a forge merge or a fork leaves it behind | **open** | D1, D2, D30 |
| "Landed" has two sources | closed: observed from git | D35 |
| Lifecycle documents on the Mission branch bring back bookkeeping commits | closed under (B): attachments; returns under (D) | D1 |
| An interrupted operation whose ref another actor moved | holds only while landing is one ref update; settled by building it | probe P12 |
| The one external client uses one actor for a whole run | identity precedes independence | D28 |
| Checks a caller may assert keep the weaker door | three classes of check, each with one place | none |
| Existing event kinds had no disposition | answered: one per kind | none |
| "Retain" is not "survives" | carried through this report | none |
| One end state of 25,000 to 40,000 lines did not follow | withdrawn in the first edition | none |
| Narrowing by allow list and the test-origin check were lost | answered: both kept | D7 |
| Importing Missions in flight was underpriced | split: history by converter; workspace shape open | D8 |

## D.6 The main forks, with their alternatives

| Fork | Position now | Alternative | Decided by | Since 1st ed. |
|---|---|---|---|---|
| Where the ledger lives | open | ref (B) or file (D) | D1, D2, P11 | needs validation |
| Ledger granularity | one ref per repository | one per Mission | D16; a subject under (B) only | same |
| Unit of isolation | a branch per work package | thin lanes | a pilot (P4) | same |
| When work integrates | on approval | at acceptance | D3, D29 | same |
| Landing strategy | a merge commit that names the accepted commit | squash by default | D13 | same |
| Work-package states | nine | none: ruled | R24 | withdrawn as a fork |
| Ledger writer | the Events write service | none: ruled | R22 | withdrawn as a fork |
| Charter delivery | the Charter service through the seam | a committed bundle kept as a view | D19, D6 | needs validation |
| Activation | pack list, exclusions, a pinned list per pack, opt-in kinds | exclusions alone | D7 | same |
| Agent tools | data rows, one ownership manifest | two open formats only | D10 | same |
| Programmatic contract | the present verbs as thin adapters | a trust level for orchestrators | D11, D28 | changed |
| Who accepts | interactive unless a standing delegation is recorded | an asserted actor | D12 | same |
| Self-approval | recorded, shown at acceptance, not counted as independent | forbidden by a project | D34 | new |

<div style="page-break-before: always"></div>

## D.7 Dispositions

No capability rated core or important is removed. The cut is in the mechanisms. A disposition describes the present mechanism, never the capability behind it. The first edition counted 19 removed, 12 replaced, 9 consolidated, 9 simplified, 5 retained and 5 to investigate, of 59 mechanisms. The extension changed 12 dispositions and marks 5 as needing validation (`14-revisions.csv`); the totals were not recounted. The dispositions of the workspace and landing mechanisms stand on a condition: their guarantees are green at the boundary first.

| Mechanism | Disposition | Reason | Confidence | Waits on | Since 1st ed. |
|---|---|---|---|---|---|
| Topology grid | remove | exists because status is a tracked file on code branches | medium-high | D1, D8 | same |
| Coordination branch and worktree | remove | a second copy for status writes | high | D1 | same |
| Partition and placement layer | remove | no artefact needs a surface decision once status is off the tree | medium-high | D1 | same |
| Execution lanes | replace | one branch per work package | medium | D3 | same |
| Status log as a tracked file | replace; the location is open | the root of the other deletions | medium | D1 | needs validation |
| Nine states, placeholders, force | retain the states; remove the placeholders; force becomes an event | ruling R24 | medium-high | D35 | changed |
| Three state machines | consolidate into one definition, interpreted at the Events service | rulings R22, R24 | medium | D36 | changed |
| Events write service on the command path | retain: intended; binding it is the step | ruling R22 | medium | an Events release | changed |
| Python charter in core | transitional; replaced by the Charter service through the seam | ruling R22 | medium | D6 | changed |

| Mechanism | Disposition | Reason | Confidence | Waits on | Since 1st ed. |
|---|---|---|---|---|---|
| Per-worktree charter daemon; context state | "remove" withdrawn as stated | the accepted design of the charter repository | low | a reading of the charter repository | needs validation |
| Per-type Python tables | replace | a closed set of declared checks | medium | none | same |
| Claim, gate checks, attribution, approval bound | replace | approval names a commit; landing is tree equality | medium | D3, D8, D18 | same |
| Rollback authority and run record | remove, while landing is one ref update | one checked move | medium | probe P12 | needs validation |
| Owned-file evidence; independence | evidence observed from git in core; independence at the writer, after identity | the one client sends one actor | medium | D28 | changed |
| Programmatic interface | consolidate: thin adapters over the same operations | ruling R23 | medium | D11 | changed |
| Migration registry and ledger | remove | a floor, one converter, reconcilers | medium | D9 | same |
| The command layer | simplify | modules parse, call one operation, render | medium-low | none | same |

Where the assessor, the steelman and the challenges disagree, all views are shown.

| Item | Assessor | Steelman | Challenge | Disposition chosen |
|---|---|---|---|---|
| Workflow inside the agent tool | two open formats only | holds; the proposal loses it | row schema unproven | retain through data rows; the desk check comes first |
| Parallel work without overwriting | keep lanes | S3 holds | note | a branch per work package; lanes are the fallback |
| Only reviewed work lands | tree equality | S2 holds | major, argued | retain with a weaker, stated guarantee (D18) |
| Choosing which rules apply | exclusions only | S6 holds | major | keep narrowing by a pinned list |
| Test-origin check | delete | S4 holds | lost in silence by both candidates | retain |
| Ordering rules for the log | delete | S1 holds | answered under (B) | remove under (B); a join by git returns under (D) |
| State machine | consolidate in Python | none | second challenge: the Python destination is withdrawn | one definition at the Events service |
| Independence check | one guard in the events system | none | second challenge: breaks the one client | after identity |
| Later gates repeat earlier checks | surfaces paper: a defect | none | design paper: facts are re-checked | a decision once; a git fact observed again |
| Tests classed "retain" | 5,300 tests and 189 gates stay | none | too high | upper bounds |

## D.8 What the target is worse at

The consolidated design says so itself. It is worse at avoiding conflicts by construction, at cancelling after approval, at proof against a dishonest agent, at per-tool features, and at one-command upgrade from old versions.

The landing guarantee changes. Today the gate tries to prove, line by line, that what lands was approved. In the target it is "a human accepted the named tip, with the unreviewed commits listed". Whether that is acceptable is decision D18, and it now also decides the expected results of three boundary tests. Identities stay asserted strings: the independence check catches mis-wiring and unintended self-approval, not a caller that lies.

The first edition estimated that core would fall from 524,936 to about 147,000 lines. The service bindings, the unchanged state set and the new application layer alter that estimate. It was not recomputed and needs validation.

# Part E. Which control surfaces compete

Ruling R23 asks for no competing implementations of one responsibility. The aim is not fewer interfaces.

## E.1 What competes today

The command layer has 245 commands. A trace of about a third of it found 46 entry-point rows over 20 operations (`12`). Six operations have three or more entry points; claiming a work package has six.

| Class of finding | Example |
|---|---|
| One operation, two implementations | landing; finalising work packages (about 7,600 lines and 622 lines under one verb name); recording an analysis report |
| One operation, different checks per entry point | moving a work package (table below); landing; three default landing strategies |
| A rule copied | "subtasks complete before review" in two places; "implementation evidence" with three meanings; the table of legal moves in core, a Python package and Java |
| Legacy beside its replacement | top-level `specify`, `plan`, `tasks` as shims with no stated end; four removed commands still registered |
| Internals that became contracts | the machine output of 143 command options; 56 messages that print git commands as the remedy; 62 environment variables, three of which lower a guard |
| Declared contracts nothing consumes | 17 of 27 programmatic verbs are called by neither known client |

<div style="page-break-before: always"></div>

Moving a work package, by entry point:

| Check | `agent tasks move-task` | `agent status emit` | Programmatic `transition` |
|---|---|---|---|
| Legal move, dependency readiness, commits before review | yes | yes | yes |
| Implementation evidence | commits to owned files, from git | a caller flag, or any earlier event | the same; the flag is an assertion |
| Test gate before review; feedback file on rejection | yes | no | no |
| Approver independent of implementer | yes | no | no |

The independence rule reappears at acceptance and at landing because an earlier entry point does not carry it. Two operations already have the target shape, decisions and Ops, each wrapped by thin adapters. They show the consolidation is ordinary work.

## E.2 The single operations

One application-level operation per governed transition, owned by the Mission coordination layer in core. An adapter parses input, calls one operation and renders the result. No adapter calls another adapter, and none may supply a fact the operation can observe.

| Operation | Checks it owns | Legacy entry points to retire |
|---|---|---|
| Create a Mission | duplicates, protected target, type exists | the `mission run` alias |
| Set up the plan | step exit conditions | |
| Finalise work packages | dependencies, ownership overlap | `agent tasks finalize-tasks` |
| Claim a work package | dependencies, ancestry, the Charter precondition, exclusive claim | top-level `implement` as a door; the programmatic claim by `transition` |
| Submit for review | subtasks; implementation evidence in one meaning, observed from git | the evidence flags on the interface |
| Claim a review | the review claim is exclusive; freshness | the review lock file |
| Record a review verdict | independence of agents; feedback on rejection | approval as a bare state name |
| Cancel, block, reopen a work package | actor and reason | |
| Override a work package | actor, reason; an operator act | `--force` on other doors |
| Accept a Mission | readiness, evidence, freshness, the listing | `agent mission accept` |
| Land a Mission | the accepted commit is current; one checked move | `agent mission merge`; the old verb name |
| Close, cancel, reopen a Mission | landed, or confirmed | the discard marker |
| Advance a step | step exit conditions from the type | output capture |
| Decisions; Ops | as today | |
| Activate governance | plan, then commit | |
| Rebuild a projection | none | two rebuild commands; most repair modes |

The operator door stays. `agent status emit` is the documented recovery route; it becomes the one recorded override, not a peer of the ordinary move.

## E.3 Identity before independence

The one external client, `spec-kitty-orchestrator`, is "instantiated once per orchestration run with a fixed actor identity" (`host/client.py:98-118` in that repository). Every approval it records is therefore by the implementing identity. Putting the independence check on every entry point would refuse all of them, not some.

The client already selects a reviewing agent distinct from the implementing agent and holds both ids. The proposed model uses that: two fields on every recorded transition, the **principal** that delegates and answers for the act, and the **agent** that acted. Independence compares agents; equal principals are allowed. A self-review is recorded as its own named fact, shown at acceptance, and not counted as independent.

The named alternative is a trust level: an orchestrator is a trusted principal that may assert review facts. It needs no client change, and it keeps two guarantees for one operation. The model was not built, and one client was seen.

## E.4 Order of the consolidation

| Step | Change | A consumer notices |
|---|---|---|
| S1 | the programmatic landing verb calls the one landing executor | landing can refuse after the merge and roll back |
| S2 | the old verb name restored as an alias, or a version 2.0 declared | both clients can land again |
| S3 | one claim sequence behind every door | claims that succeeded may refuse |
| S4 | removed commands and the second finalise deleted; one rebuild command | scripts that call them already fail |
| S5 | design verbs call functions that return values | nothing, if payloads are kept |
| S7 | identity on every transition | additive |
| S6a | checks that need git or a result move into the operations | an orchestrator that asserts evidence is refused where git disagrees |
| S6b | independence in the one verdict operation, reporting first, then enforcing | a self-approval is recorded as one |
| S6c | ledger checks as data at the writer | nothing further |
| S8 | acceptance, cancellation and retarget as events; landing observed | readers of `meta.json` markers |

S1 to S5 are safe before any structural change: each routes an existing entry point to one existing function. Independence is the one deliberate double move, taken in core at S6b because the hazard is live, and restated as data at S6c.

# Part F. Is the test suite an obstruction

Ruling R21 made this a hypothesis to test in both directions. Coverage, counts and a green run are not evidence of architectural correctness, and an inconvenient test is not thereby a bad one.

## F.1 The answer

**The suite obstructs through its arrangement, its naming and its rules, not through wrong failures on small changes** (`10` section 1).

| For the hypothesis | Against it |
|---|---|
| 27% of test functions reference a private name of the source; 13 of 14 sampled ones break under a rename that changes no behaviour | switching one mirrored status field off failed 4 of 468 tests, all tests of that mirror |
| 5% of test functions enter through the command line alone; the roadmap rewrites what is behind that boundary | removing one per-type table entry failed 15 of 206, and 3 of those found a real defect |
| about 1,100 test files name `meta.json`, 670 the status log, 500 the worktree layout | with the approval check silenced, 8 of 16 boundary tests failed with "must be refused, got exit 0" |
| removing two topology names failed 49 tests; 31 failed on the name alone | 125 gate files protect something the target also wants |
| 85 of 345 architectural gate files would die or fail with no invariant violated | of 30 negative classifications sampled by the challenge, 27 are right, 2 hide a guarantee, 1 is too harsh, none is wrong |
| the rules given to agents price removal above addition | |

## F.2 "Retain" is not "survives"

The positive numbers give no comfort. The challenge drew 15 tests and gates that the assessors classed "retain" or "unaffected". Five survive the proposed changes unchanged, six with an edit, four not at all. So "retain" means "the guarantee is wanted". It is not a forecast that the test survives.

Every "stays" figure in this report is therefore an upper bound: the 5,300 tests said to stay around workspaces and landing, and the 189 gate files classed untouched. Two of five sampled "untouched" gates fail. A share from 15 draws carries about 25 points either way; a larger sample that found two thirds surviving would withdraw this caution (probe P15).

## F.3 How it obstructs

- **Coupling to structure.** 42% of test functions sit in a file with a private import at module level, so one rename fails the whole file before any test runs. One shared test factory lists the topology names (`tests/_factories/coord_mission.py:120-122`); after one vocabulary change, none of 1,150 files could be collected.
- **Operational state copied by hand.** About 850 test files write `meta.json` themselves. The place where state lives has several hundred private copies.
- **Gates that pin the present shape.** For 77 gate files "keep the gates green" means "keep the present structure". Deleting a gate is an edit in three to five guarded files. Of 68 gates that die with their subject, 48 would keep passing with nothing to scan and read as assurance. Thirty ratchets hold 1,015 exceptions with no owner or end. Deleting a test file is itself gated.
- **Duplication inside one tier.** The rule "an illegal transition is refused" is asserted in 97 test functions in 17 module-level files, 4 at a command, none in a scenario. 34 packages have two or more test directories.
- **Incentives.** The rules ask for a test with every new helper, score changed lines for coverage, allow deletion only of tests proven superseded one by one, and make every failure a removal causes the agent's to fix. Eight of ten rules name tests and lines, never a guarantee.

## F.4 What the experiments showed

Run in disposable clones, on named files. Three were re-run by the challenge with the recorded counts.

| Simulated change | Failed | Genuine regressions | What it shows |
|---|---|---|---|
| Two topology names removed | 49 of 206, after 79 files failed to collect | 0 shown | 31 fail on the name alone |
| Second landing executor deleted | 16 of 131 run; 10 of 36 files did not collect | 0 | the verb must stay as a thin adapter |
| Approval check never refuses | 49 of 148 | 8, at the boundary | 41 unit failures restate one rule |
| One per-type table entry removed (re-run) | 15 of 206 | 3 | a real difference in message form between two guard paths |
| Mirrored status field off (re-run) | 4 of 468 | 0 | all four test the mirror |
| 70 migrations below 3.2 deleted | 59 files did not collect | 0 shown | one rule is tested on the whole present set |

A red test today does not tell a regression from a rename. A unit tier can go red while the guarantee stands.

## F.5 The guarantees to preserve

The unit of preservation is the guarantee, not the test. The four test assessors named 64 guarantees in four lists and the challenge added 2; they reduce to 41 (`11`). The full catalogue is in the appendix.

| Asserted today | Guarantees |
|---|---|
| At a command, on real git, or in a corpus | 22, six of them in nightly runs only |
| In part | 8 |
| Only at function or gate level | 9 |
| Nowhere | 2 |

The failure scenarios come first, because each is asserted today through a mechanism a step removes. Examples: a commit made after approval does not land without a new approval; canceled or rejected work does not land; a refused or interrupted landing leaves every branch where it was; a branch another actor moved is never overwritten; no event is lost under concurrent writers; an upgrade never gives a held Mission a new identity.

Three limits apply.

- Three verdicts change by decision, not by regression: under the proposed landing, "a commit after approval is refused" becomes "it is listed at acceptance and a human accepts the tip" (D18).
- Three failure modes of the new design are in nobody's list and cannot be written first: an event rejected at a join after it moved a branch; an interrupted operation whose ref another actor then moved; a ledger that did not travel with a merged pull request.
- One guarantee is red today: a research Mission's sources cannot be recorded by a user.

## F.6 The target shape and the rules

Five tiers, each with a limit on what it may know (`11` section 3).

| Tier | Asserts | Runs |
|---|---|---|
| 1. Boundary: real commands, real git | the 41 guarantees, failure scenarios first | per pull request |
| 2. Scenarios, on the built package | the user promises | nightly |
| 3. Contract and conformance | one corpus per owner: Events, Charter; in core the table of checks by entry point | per pull request, in the owning repository |
| 4. Module | pure rules and algorithms, through public functions | per pull request |
| 5. Fitness checks | the architectural constraints, from a register with class, owner and end | per pull request |

The first tier holds the oracle for structural steps, because a result must be seen before a merge. One test driver writes the on-disk layout; its verbs are the operations of Part E. That is where "tests first" and "surfaces first" are the same work.

Nine rules for agents replace the present ones (`11` section 5). The first is: protect guarantees, not tests. "Keep the tests green" is not an instruction. A step that retires a mechanism retires its tests and gates as a set, after the guarantees they held are green at the boundary. A failing test is classified before it is fixed, and "obsolete with the mechanism this step retires" is a legal class. None of this is enacted; adopting it is decision D33.

<div style="page-break-before: always"></div>

# Part G. What prevents moving towards it

## G.1 The obstruction map

The first edition listed 58 present arrangements that impede the target. The extension adds 19 and changes 7; none is withdrawn (`14` section 4).

| Kind of obstruction | Rows | Since 1st ed. |
|---|---|---|
| Shared state or implicit dependency | 13 | same |
| Compatibility mechanism | 12 | same |
| Duplicated rule | 8 | same |
| Competing authority | 7 | same |
| Unnecessary abstraction | 6 | same |
| Hardcoded special case | 5 | same |
| Distributed responsibility | 4 | same |
| Bypassed extension mechanism | 3 | same |
| Tests, gates and rules for agents | 9 | new |
| Control surfaces | 4 | new |
| State outside the ledger; the ledger's travel | 6 | new |

Six readings matter.

1. **One obstruction is still the root for workspaces and landing.** The status log is a tracked file on code branches. Its remedy is now open with D1.
2. **The Events write service is not an obstruction; its not being bound is.** The same holds for the charter service.
3. **The suite is part of the map.** The first edition's "a verify per step and no test work" does not stand. The last large step alone meets about 5,000 tests and 29 dying gates, an extrapolation.
4. **Core has no application layer**, so each new event would otherwise gain three writers.
5. **Mission-level state is outside the ledger**, and legacy history is not a chain a strict writer accepts.
6. **Three things have no owner yet**: identity, the format of the lifecycle definition, and the join of two histories.

## G.2 Breaking changes, as trade-offs

Existing user data and capabilities are not disposable. Each row names who is affected and what the migration costs. Consumers were named from references in code and documents; none was asked.

| Change | Who and what is affected | Migration and cost | Since 1st ed. |
|---|---|---|---|
| The ledger is written by the service; status files are no longer committed | every project; `fleet-kitty`; `spec-kitty-planning`; a hosted reader; the orchestrator; 12 pack prompts | landed Missions stay as text; an export of the status snapshot for one release candidate | changed: no state is renamed |
| The ledger moves to a ref (under (B) only) | the same; forks; settings where the push is refused | decision D1; D30 for forks | needs validation |
| Lanes, topologies and the coordination branch go | Missions in flight; the orchestrator | decision D8 | same |
| Integration on approval; tree-equality landing: a late cancel is a revert | operators; step prompts; two recovery guides | no data migration; documentation rewritten | same |
| Programmatic landing through one executor; the verb name | both known clients, broken on the verb name today | an alias; a flag keeps the history shape | new |
| One claim sequence | orchestrators: claims that succeeded may refuse | the refusals carry codes; one client update | new |
| Evidence observed, not asserted | the orchestrator passes both evidence flags; unknown scripts | flags accepted and ignored with a notice for one minor version | new |
| Identity and independence | the orchestrator (all approvals today); users who approve their own work with one tool | additive field first; a report-only period; a recorded override remains | new |
| "Done" derived from landing | the orchestrator writes "done" on approval; step prompts | "done" accepted as an alias for one minor version | new |
| Shims and aliases retired | README, tutorials, 45 skills, habits | aliases with a notice for one release | new |
| Activation model: older selection files ignored | every project with a charter; organisation packs | one converter; it keeps a project's narrowing | same |
| One mission-type format | projects with custom types; the pack composer | a converter in the charter system | same |
| Tools as rows; no user-wide installs | users of 17 tools | the reconciler removes what it owns | same |
| Upgrade floor at 3.2.x | users below 3.2; four pack prompts | two commands through a pinned older release | same |

The first edition's row "the interface goes from 27 verbs to about 8" is withdrawn. No persistent data is lost by S1 to S5 or by the identity step. Unknown callers of the interface cannot be excluded.

## G.3 Missions in flight

This is still the change with no cheap answer, and it is now two questions. The **history** of an unfinished Mission can be read through a converter and continued after an adoption event. The **workspace shape**, lanes and topology, cannot continue on the new command line.

| Option for the workspace shape | Cost | Protection |
|---|---|---|
| No import (the default): the Mission lands on the last release with the present landing command | no code; per open Mission one extra landing and a pinned old command line | today's gate |
| Bounded import: only Missions whose lanes each hold one work package | readers of the old shape stay until 4.1.0: thousands of lines, an estimate | only a fresh acceptance |
| Full import | the landing problem, rebuilt | none |

The 859 landed Missions in core stay as files in history under every option. How many users hold Missions in flight across an upgrade is unknown and decides the matter (probe P10).

# Part H. How to get there in steps

The roadmap is a proposal. No work item exists, nothing is scheduled and no effort is estimated.

## H.1 In what order, and why

Test-suite remediation, control-surface consolidation and the structural changes interleave. Neither of the first two is "first" in full.

1. **Register and rules** (T16). The gates and ratchets get a register with class, owner and end; the guarantee catalogue is ratified; the rules for agents are replaced. No product code changes.
2. **One test driver** (T17), whose verbs are the target operations. It fixes the operation names before anything moves.
3. **Boundary tests on today's implementation** (T18), first for the guarantees held today only below the boundary.
4. **Rerouting of entry points** (T5). Each new event must be written from one operation, not from three doors.
5. **Identity, then independence** (T19). The other order breaks the one client by design.
6. **The ledger and lifecycle changes** (T6, T7), then the service binding (T8), then the work-package branches and landing (T9).
7. **The large deletion** (T11), with its test directories and gates as sets, against the guarantee list.

Why not another order. With structure first, nothing tells a regression from a rename. With all tests first, the tests pin today's entry points, three verdicts later change by decision, and three failure modes of the new design cannot be written yet. With all surfaces first, the checks are consolidated over stores and an identity model about to change.

<div style="page-break-before: always"></div>

## H.2 The sequence

"D1" says whether the step waits for the decision on the ledger's location.

| Step | What it does | What it deletes | Waits for | D1 | Since 1st ed. |
|---|---|---|---|---|---|
| T16 | register of gates and ratchets; catalogue ratified; rules replaced | nothing; four ratchets frozen | D33 | no | new |
| T17 | one test driver in the per-pull-request tier | nothing | T16 | no | new |
| T18 | boundary tests on today's implementation | nothing | T17 | no | new |
| T1 | retire copies and unread stores; stop writing the mirrored status field; stop committing the snapshot | the copied built-in definitions; one of two resolver modules; one type-name literal; a store with no reader | nothing | no | changed |
| T2 | one Mission value; one predicate per rule | about 22 target-branch resolvers; 34 restatements of "approved or done" | nothing | no | same |
| T3 | the charter seam carries the traffic | nothing yet | nothing | no | same |
| T4 | built-in types on the declared path | the per-type Python tables, the fixed command list, the research defect | P7; three guarantees from T18 | no | changed |
| T5 | one landing executor, one claim sequence, no output capture; git and check guards into the operations | the second landing executor; the second claim path; the second finalise; four removed commands; the effect of the evidence flags | T2, T17 | no | changed |
| T19 | identity on every transition; then independence, reporting first | the second identity model | D28, T5 | no | new |
| T6 | one event format, one stream per Mission; acceptance, cancellation and retarget as events; landing observed | six event kinds named for one type's steps; a second decisions family; the markers in `meta.json` as authority | P8, D35, T5 | no | changed |
| T7 | the work-package lifecycle as a definition; one interpreter at the service | the hand-kept copies of the table of legal moves; core's own interpreter stays until T8b | D36, T19, T6 | no | changed |

| Step | What it does | What it deletes | Waits for | D1 | Since 1st ed. |
|---|---|---|---|---|---|
| T8a | the write-service release, its pin, the launcher and refusal codes | nothing | an Events release | no | new |
| T8b | the service writes the ledger for new Missions at the decided location | the Python writers, in the same release | D1, P11, P13, T7, T8a | **yes** | changed |
| T9 | work-package branches, acceptance, landing as one checked move | the landing run record | D3, D29, D18, D12, D13, D32, T8b | **yes** | changed |
| T10 | "what next" without stored position; one type format | the run cursor; four older definition generations | T4, T6 | no | changed |
| T11 | remove the old Mission shape as a set | topologies, coordination, placement, lanes, the landing subsystem; about 5,000 tests and 29 gates (extrapolated) | T9, T10, D8, D15 | **yes**, its extent | changed |
| T12 | the charter switch, through the Charter service | the Python charter, with the tests of its objects | T3, D6, D7, D19 | no | needs validation |
| T13 | agent tools as data rows | per-tool tables | P3, D10 | no | same |
| T14 | the baseline cut | the migration registry; legacy readers in 26 files; per-migration tests | T11 to T13, D9, D24 | follows T11 | same |
| T20 | fold the 34 parallel test directories; one list of retired names with an end | the duplicate test homes | T11 | follows T11 | new |
| T15 | in 4.1.0, remove the aliases | the aliases | T11, T14 | follows | same |

## H.3 What the open point stops, and what it does not

**Proceed regardless:** every probe, T16 to T18, T1 to T5, T19, T6, T7, T8a, T10, T12 and T13. They change who writes, what is written and through which operation, not where the ledger is stored. They hold most of the consolidation and none of the large deletion.

| Step that waits | What waits | Under (B), the ref | Under (D), the file |
|---|---|---|---|
| T8b | the storage and the sharing operation | a push of a ref no checkout holds; the fork answer | written by commit; the Mission tip moves on every event |
| T9 | the design of acceptance; where lifecycle documents live | attachments in the ledger tree | bookkeeping paths defined at acceptance |
| T11 | its extent | coordination branch, placement, ordering rules and merge driver all go | the coordination copy goes; a join of the file by git stays |
| T14, T15, T20 | they follow T11 | | |

Until the probe reports, no step builds the ref beyond a prototype, and none finishes the present path either.

## H.4 What can be deleted or tried now

T1, T2 and T3 wait for nothing. Each is undone by a revert and writes no user data. T16 waits only for D33 and changes no product code.

The probes run in disposable clones or at the desk and wait only for their authorisation (D17). Six are new.

| Probe | What it does | Informs | Since 1st ed. |
|---|---|---|---|
| **P11** | share the ledger against a remote with a rule on every branch, from a sandbox with restricted credentials, and against a fork | **D1** | new |
| P4 | one pilot Mission by hand on work-package branches; count second reviews | D3 | same |
| P6 | replay the tree-equality check over landed Missions | D18 | same |
| P12 | an interrupted single-move landing whose ref another actor then moved | the run record | new |
| P13 | strict replay of the 268 discontinuous logs through the converter | T8b | new |
| P15 | a larger sample of "retain" tests; the 21 strict known-failure markers read one by one | the upper bounds | new |
| P16 | the landing reroute against the interface fixtures; self-approval through the weak door | T5, T19 | new |
| P14 | cost of finding the witness commit on the target's history | landing as observed | new |
| P10 | ask who holds Missions in flight, who reads the on-disk log, who works through forks | D1, D8, D30 | changed |
| P1, P2, P5, P7, P9 | as issued, each widened | D16, T7, sizes, T4, T8b | changed |
| P3, P8 | as issued | D10, T6 | same |

<div style="page-break-before: always"></div>

## H.5 Transitional arrangements and their ends

A temporary mechanism does not become permanent by default. Each has a stated end.

| Arrangement | End | Since 1st ed. |
|---|---|---|
| The Python writers of the ledger and core's Python interpreter of the lifecycle | T8b | new: the labels flipped |
| `meta.json` fields written from events | end of T6 | new |
| An export of the status snapshot for outside readers | one release candidate | new |
| Old-format Missions read through the Events converter | T11 | new |
| Evidence flags on the interface accepted and ignored | one minor version | new |
| A both-shapes parameter on the test driver | T11 | new |
| The Python charter behind its seam | T12 | changed |
| Declared and Python checks evaluated together | one release candidate without a disagreement | same |
| Old and new Mission shape side by side | T11; no general release ships both | same |
| Present command names and verbs as aliases | 4.1.0 | same |
| Last release with the present landing command | no code in core; the architect dates the end of support (D25) | same |
| Pinned 3.2.x stepping stone | no code in core | same |

Withdrawn: the name map for old state names, since no state is renamed, and the local-file adapter behind the event port.

## H.6 Legacy to retire

Retired without any arrangement: the copied missions tree, the status field mirrored into work-package files, an older events file, the committed status snapshot, the second resolver, workflows, the rebase landing strategy, two of the four topologies, legacy activation keys, and the interface's second landing executor (`04` section 11). The extension adds: runtime fields in work-package files, whose removal changed no answer; four removed commands still registered; the second finalise command; per-migration test files; and test fixtures of retired mechanisms (`10` section 12; `12` section 3.4; `13` section 2).

# Part I. Decisions, and what this means for Wayfinder

## I.1 Which decisions disappeared, changed or need validation

| Status | Decisions |
|---|---|
| Unnecessary: ruled | D4 (the writer is the Events write service), D5 (the nine states stay), D21 (other systems consume events through Events) |
| Changed materially | D1 and D2 (one decision; the location is open), D6 (the direction is ruled; a date is left), D8 (split), D11 (a version number is left), D19 (a narrower question), D20 (adopted through the register), D23 (the principle is ruled; no further ruling needed) |
| Need additional validation | D3 (new sub-question D29), D14 (four capabilities have no guarantee in the catalogue), D18 (it now decides three expected test results) |
| Stand | D7, D9, D10, D12, D13, D15, D16, D17, D22, D24, D25, D26, D27 |
| New | D28 to D36 |

That leaves 32 decisions open, counted from `14` section 6.

## I.2 The decisions, in order of what they unblock

All are the architect's. Every decision has a default, assumed so that the sequence could be written. A default is not a recommendation that the ruling be skipped.

| Rank | Id | Question | Default if no ruling | Since 1st ed. |
|---|---|---|---|---|
| 1 | D33 | Adopt the guarantee catalogue and the nine rules for agents, replacing the present test rules? | yes | new |
| 2 | D17 | Are the reversible probes and the reading pass authorised? | yes, in disposable clones and at the desk | same; six probes more |
| 3 | D28 | Identity: principal and agent on every event, or a declared trust level for orchestrators? | two fields | new |
| 4 | D1, D2, D30 | Where does the ledger live: a ref, or a file on the Mission branch? May the tool push it? What about forks? | **none until P11 reports**; for forks, not supported as the floor | changed |
| 5 | D35 | Is landing observed and "done" derived, removing one recorded transition? | yes | new |
| 6 | D36 | Who owns the format of the lifecycle definition and the join of histories? | Events owns the format; core drives the join and Events judges | new |
| 7 | D3, D29 | Is approved work integrated on approval? May an unshared approval do so? | on approval; yes, and one rejected at a join is listed at acceptance | needs validation |
| 8 | D18 | Is "a human accepted the named tip, unreviewed commits listed" an acceptable landing guarantee? | yes | needs validation |
| 9 | D15 | Are the landing, topology, coordination and migration records superseded as sets? | supersede | same |
| 10 | D22 | Does the breaking set land before 4.0.0 general availability? | yes | same |
| 11 | D8 | Missions in flight: land on the old command line, or a bounded import? | no import of the workspace shape; the history is read and continued | changed |
| 12 | D25 | Until when is the last release with the present landing command supported? | until 4.1.0 | same |
| 13 | D9 | Upgrade floor and removal of the `migrate` commands | floor 3.2.x | same |
| 14 | D24 | Is a baseline cut of shipped migrations a permitted retirement? | yes | same |
| 15 | D27 | Do custom mission types in the old formats stop loading? | yes, with a converter | same |
| 16 | D6 | When does core switch to the Charter service, against 4.0.0? | no date stated; the first edition's default was that 4.0.0 waits | changed |

| Rank | Id | Question | Default if no ruling | Since 1st ed. |
|---|---|---|---|---|
| 17 | D19 | Does a committed bundle stay as a view beside the Charter service? | needs the charter repository read | changed |
| 18 | D7 | Is exclusion the only narrowing? | no: also a pinned list per pack and opt-in kinds | same |
| 19 | D11 | Is the breaking set of the interface a version 2.0, or minor versions with notices? | not stated | changed |
| 20 | D12 | Acceptance: interactive unless a standing delegation, or an asserted actor? | interactive | same |
| 21 | D34 | May a Mission be accepted with self-approved work packages? | yes, recorded and shown; a project may forbid it | new |
| 22 | D13 | Default landing strategy | merge commit | same |
| 23 | D32 | May acceptance pin the accepted commit, which then survives branch deletion? | yes | new |
| 24 | D31 | The display number of a Mission: retire as stored state, or derive from landing order? | retire | new |
| 25 | D10 | Is the list of 17 tools a commitment; which tool features stay? | rows; features by desk check | same |
| 26 | D16 | One ledger ref per repository, or per Mission? | per repository | same |
| 27 | D20 | Are the constraints adopted? | yes, through the register | changed |
| 28 | D14 | Optional capabilities, and writing straight to the target | two kept, two reduced, the flag given up | needs validation |
| 29 | D26 | What are the responsibility and significance scores for? | keep untouched until stated | same |

D1 is no longer first. It gated every later step; it now gates three, and twelve steps come before the first of them. Four defaults still challenge something recorded: D13 (squash as the default), D15 (amendment as practice), D9 (upgrade from every version) and D24 (shipped migrations are never edited). Ruling R1 permits the challenge; it does not decide it.

## I.3 What this implies for Wayfinder

Wayfinder is a proposed capability for architectural knowledge and assurance. It stays prospective. By ruling R19 its requirements derive from the problems and decisions found here, and its purpose is to keep a design coherent while it changes, not to protect what exists.

The starting fact is sharper after the extension. The present gates pass with all ten patterns present. No existing gate checks one of the 27 constraints of `08` in full; 15 are checked in part and 12 not at all (`10` section 5).

| Id | Derived requirement | The problem found here |
|---|---|---|
| W-1 | A capability map: each mechanism names the capability it serves | 59 mechanisms for 32 capabilities |
| W-2 | A generation and transition register: one target per subject; older ones transitional with an end, or legacy | three to six generations live; seven arrangements without end |
| W-3 | A rule-ownership register, across repositories for the few rules that cross | one rule in two languages; checks at three levels |
| W-4 | A store register that carries "one authority, one writer" | 62 surfaces were registered and still grew |
| W-5 | A reason on every guard and exception: the failure answered, the owner, the end | reasons were found only by a steelman pass; 30 ratchets with no owner or end |
| W-6 | Decisions in force per subject, superseded as sets | 41 amendment headings on five records |
| W-7 | Scenarios bound to principles, run through every entry point | the guarantee depends on the door |
| W-8 | A recurring necessity review by a human before each release | no check can decide whether a new mechanism repeats an old one |

The extension adds material of the same kind without adding a requirement: a proposed register of gates and ratchets with class, owner and end; a catalogue of guarantees stated without naming a mechanism; and nine constraints and seven scenarios added to those of `08` (`14` section 7). A register that needs its own repair tool is itself a compensating mechanism; that caution from the first edition stands.

# Part J. How far to trust this

## J.1 What was checked, and with what result

- **A seeded sample of source references** (first edition). 20 of 437 evidence rows: 19 true, 1 partly true, none false.
- **The candidates' load-bearing claims** (first edition). Ten per candidate, checked in code: 13 true, 5 partly true, 2 false. Both false claims were corrected.
- **Test classifications** (extension). 30 negative ones drawn with a fixed seed: 27 right, 2 hide a guarantee, 1 too harsh, none wrong. 15 positive ones: 5 unchanged, 6 with an edit, 4 not at all.
- **Experiments re-run** (extension). Three test experiments re-run by the challenger gave the recorded counts.
- **Control-surface differences** (extension). Ten checked in code by the challenger, with no error of fact; the consolidator re-read the client's actor handling.
- **Experiments on the design.** Four in the first edition, among them a two-clone join and a merge landing followed by a safe branch delete. Five in the extension, in scratch repositories: a forge landing in three modes; an import of a fork's ledger by replay; an attachment written with its event; detection of an integration from git; a checked move refused after a foreign move.

## J.2 What was read and never run

No whole test directory, no gate and no build was run. Of 345 gate files, 270 were classed by name. No check, driver, interpreter or converter proposed here was built. The judging of replayed events at a join is not built. The identity model was not built and rests on one client. The charter repository was read in one record; rows on the charter switch need validation. The Java write service was read in two files. The bodies of the planning, repair, migration and charter commands were not read, so a further second implementation may hide there.

## J.3 What is an estimate

- The essential share of each mechanism, and "a third to a half of core".
- The end size of core: not recomputed in this edition.
- "29% of tests would not survive a behaviour-preserving rewrite": from a sample of 30, with a range of 25 to 33%.
- "5,000 tests go, 4,300 are replaced, 5,300 stay": an extrapolation, plus or minus 1,900; "stay" is an upper bound.
- "85 gates die or fail wrongly; 189 untouched": an inference by name; "untouched" is an upper bound.
- 100 to 150 boundary tests as the size of the new tier: a working figure.
- The rankings of patterns and of decisions, which are judgements.

The counts of test functions coupled to workspaces and landing (14,554) and to lifecycle, types, charter and upgrade (28,596) are counts of naming and do not add: 8,443 are in both.

## J.4 What was not assessed

- About 79,000 lines in about 40 packages of core have no disposition in any input.
- 74 small test families and unread packages, about 7,300 test functions, have no classification.
- Nine capabilities have no guarantee in the catalogue.
- Consumers outside these repositories were named from references. None was asked.

## J.5 How to read the numbers

The evidence is representative, not exhaustive, by ruling R9. Counts from the code are pointers for where to look, not evidence of unnecessary complexity. Low use inside Spec Kitty's own repositories, which is heavily skewed to one mission type, is not evidence that something is unnecessary; the ledger figures come from that same skewed corpus. Coverage, test counts and a passing suite are not evidence of architectural correctness. Each role was one agent with one lens and one pass.

<div style="page-break-before: always"></div>

# Open risks

No issue was filed for any row. Whether any is already tracked was not checked.

| Risk | Why it matters | Issue | Owner |
|---|---|---|---|
| A Mission merged on a forge, or contributed from a fork, leaves no history where the work landed | the ledger would not be the single authority in the repository's own way of working | none filed | architect (D1, D2, D30) |
| The ledger's push is refused by a forge rule or an agent sandbox | events stay on one machine and acceptance refuses | none filed | architect (D17, probe P11) |
| A program can land a Mission without the checks a person's command applies | the guarantee depends on the entry point used | none filed | architect (step T5) |
| An agent approves its own work through two of three entry points | review by another is a core capability | none filed | architect (D28) |
| The one external client is refused on every approval when the check is consolidated | the consolidation breaks a consumer by design if the order is wrong | none filed | architect (D28, step T19) |
| A set of tests is retired and a guarantee nobody named goes with it | two such were found in a sample of 30 | none filed | architect (D33, D14) |
| Tests said to stay do not | every "stays" figure is an upper bound; 5 of 15 sampled survive unchanged | none filed | architect (D17, probe P15) |
| A user who starts a research Mission cannot pass its gathering step | a built-in kind of work does not complete today | none filed | architect decides |
| A user with a Mission in flight at the upgrade has no supported way to finish it on the new shape | work in flight must not be lost | none filed | architect (D8, D25) |
| The simpler landing lets through content the present checks would refuse | "only reviewed work lands" becomes "a human accepted the tip" | none filed | architect (D18) |
| The 4.0.0 date depends on releases of two other repositories | the write-service binding and the charter switch wait for them | none filed | architect (D6) |
| The roadmap's sizes are wrong | about 79,000 lines had no assessor; the end size was not recomputed | none filed | architect (D17) |

# Appendix: method, sources and caveats

## Method

A read-only assessment and design exercise, commissioned by the architect on 2026-11-28, after the Wayfinder reconnaissance of the same day and reusing its findings. Code references are to core at head on that day unless a repository is named. No production implementation or remediation is authorised, and no history of who caused the present state was written.

First edition, in stages: a needs analysis from the documentation; eight mechanism assessments; a cross-cutting hunt for duplication; two design candidates from opposite stances; a steelman of what exists and a challenge of both candidates; consolidation into nine deliverables; a report. Extension, under rulings R21 to R27: four test papers (anatomy, two impact studies, the architectural gates); a control-surfaces paper; a state inventory and an event-sourced design; a second challenge; consolidation into deliverables `10` to `13`; and `14`, which revises the first edition without editing it. This second edition reports the whole. It adds no finding and no judgement of its own.

Three departures from the debrief procedure, with the architect's authority:

1. **Source of facts.** This debrief reports no GitHub activity, so the collector was not run. Every number and statement traces to a file in the assessment folder instead. Issue and pull-request references are omitted.
2. **Vehicle.** The work ran as Missions of the `plan` type with profile-loaded subagents, not as a dispatch Op.
3. **Placement.** The architect ruled that the documents are stored in the assessment folder on a research branch. The Markdown source of this report is in `report/`. The PDF is written outside the repository and handed over.

The PDF was rendered with the branded generator and each page was inspected. A designer review pass was not run.

## Where each deliverable lives

All paths are under `docs/reports/architecture-recovery-assessment/2026-11-28/`.

| # | Deliverable | File |
|---|---|---|
| 0 | Mandate and rulings R1 to R27 | `00-mandate-and-rulings.md` |
| 1 | Current capability and responsibility map | `01-capability-and-responsibility-map.md`, `.csv` |
| 2 | Essential versus accidental complexity | `02-essential-vs-accidental-complexity.md` |
| 3 | Duplication and competing mechanisms | `03-duplication-and-competing-mechanisms.md`, `.csv` |
| 4 | Candidate simplified architecture | `04-candidate-architecture.md` |
| 5 | Obstruction map | `05-obstruction-map.md`, `.csv` |
| 6 | Capability dispositions | `06-capability-dispositions.md`, `.csv` |
| 7 | Incremental remediation roadmap | `07-remediation-roadmap.md` |
| 8 | Constraints and acceptance scenarios | `08-constraints-and-acceptance-scenarios.md` |
| 9 | Outstanding decisions | `09-open-decisions.md` |
| 10 | Test suite obstruction map | `10-test-suite-obstruction-map.md`, `.csv` |
| 11 | Test suite recovery strategy | `11-test-suite-recovery-strategy.md` |
| 12 | Control-surface consolidation | `12-control-surface-consolidation.md`, `.csv` |
| 13 | Event-sourced Mission state and the coordination model | `13-event-sourced-mission-state.md` |
| 14 | Revisions to target, dispositions, obstructions, roadmap and decisions | `14-revisions.md`, `.csv` |

Working material: `needs/`, `mechanisms/`, `duplication/`, `candidates/`, `challenge/` (both challenges, the steelman, the forks and the check tables), `tests/`, `surfaces/`, `state/`, `dispatch/` (the briefs), and `report/` (both editions).

<div style="page-break-before: always"></div>

## The guarantee catalogue

From `11` section 2. "Now": **B** asserted at a command, on real git or in a corpus; **b** the same, in nightly runs only; **part**; **fn** at function or gate level only; **none**. An asterisk marks a failure scenario.

| Id | Guarantee | Now |
|---|---|---|
| GP-01 | Two agents work on two work packages of one Mission at once; neither sees or overwrites the other's files | part |
| GP-02\* | A work-package branch starts from one resolved base that contains its dependencies, or creation refuses | fn |
| GP-03 | A work package cannot start before each dependency is approved or done; a canceled dependency does not block | part |
| GP-04 | A claim in a shared checkout refuses over the user's uncommitted change; a resume is allowed | b |
| GP-05 | Mission work stays off the target until landing; a protected target is refused before any write | B |
| GP-06\* | Work lands on the branch the operator named and no other | B |
| GP-07 | Approved work lands, from create to landing, by documented commands | b |
| GP-08\* | A commit made after approval does not land without a new approval, also on resume | B |
| GP-09\* | An approval that names no commit authorises no landing, for old rows too | none |
| GP-10\* | Canceled or rejected work does not land | B |
| GP-11\* | A merge that adds content of its own does not land unreviewed | B |
| GP-12\* | A refused or interrupted landing leaves every branch where it was; abort restores | B |
| GP-13\* | A resumed landing records no transition twice and discards no later edit | fn |
| GP-14\* | A branch another actor moved is never overwritten | B |
| GP-15\* | Landing, cleanup and every destructive operation never lose a file, an edit or the only copy of a commit | B |
| GP-16 | A decision that trusts local evidence first checks that the remote has not moved | B |
| GP-17 | The approver is not the author; an empty work package cannot be approved | b |
| GP-18\* | An approval with malformed review evidence is refused and nothing is appended | fn |
| GP-19\* | A rejection recorded after an approval sends the work package back | b |

| Id | Guarantee | Now |
|---|---|---|
| GP-20 | One verdict for one operation through every entry point, with the same code | part |
| GP-21\* | No event is lost or reordered under concurrent writers; a failed write leaves the ledger as it was | B |
| GP-22 | One state-changing command writes the ledger in one place; the same state from any checkout | fn |
| GP-23 | Every transition carries the structured actor of its hop, from the ledger, never from a planning document | B |
| GP-24 | A transition the lifecycle does not allow is refused, with the reason | part |
| GP-25 | A Mission of each built-in type runs from create to its last step by documented commands | part |
| GP-26\* | A step does not complete without the artefacts its type declares; a malformed definition never reads as a passed check | part |
| GP-27 | A bare "what next" is a query and never advances | B |
| GP-28\* | Of two concurrent answers to one decision exactly one is recorded | fn |
| GP-29 | A custom type and a built-in type load and are guarded through one path, with no type name in code | fn |
| GP-30 | A research Mission needs its recorded sources before synthesis, and a user can record them | none |
| GP-31 | With zero or several candidate Missions the tool asks or refuses; it never guesses | part |
| GP-32 | An undeclared requirement reference is refused with one reason at every entry point | fn |
| GP-33\* | A deactivation survives every later promotion, a full upgrade and concurrent runs | B |
| GP-34 | Activation answers are the same for a fixed input, through the seam and in the service | B |
| GP-35 | A project with no activation keys gets the default types and no invented allow list | part |
| GP-36\* | An upgrade never gives a new identity to a Mission that git already holds | b |
| GP-37 | A project at the supported floor converts; a current one is unchanged; an interrupted upgrade loses no user file | b |
| GP-38 | A user's edit to a generated file, hook or config survives upgrade and repair | fn |
| GP-39\* | Hook set-up reaches the real hooks directory; a tool-installed hook never fails the user's commit | B |
| GP-40 | Hostile paths and inputs are refused; no project data leaves the machine from an unlisted module | fn |
| GP-41 | The package ships built-in packs and never internal ones | B |

## All mechanism dispositions

From `06-capability-dispositions.md` section 4, as revised by `14` section 3 and `14-revisions.csv`. A dagger (†) marks a row the extension changed; a double dagger (‡) one that needs validation. Confidence, where given, is the first edition's: H high, MH medium-high, M medium, ML medium-low, L low.

| Id | Workspaces for parallel work | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M1.1 | Topology grid | remove | nothing left to decide once status is off the code branches | MH | D1, D8 |
| M1.2 | Coordination branch and worktree | remove | a second copy for status writes | H | D1 |
| M1.3 | Partition and placement layer | remove | no artefact needs a surface decision | MH | D1 |
| M1.4 | Execution lanes and lane computation | replace | one branch per work package | M | D3 |
| M1.5 | Lane dependency integration, auto-rebase | remove | a dependent is cut from the Mission tip | M | D3 |
| M1.6 | Status exclusion, write guard, planning pin | remove | compensate for status in the lane's tree | MH | D1 |
| M1.7 | Worktree allocation and cleanup | simplify | kept small; cleanup by an ancestry rule | M | |
| M1.8 | Lane work tips and recorder hooks | replace | one rule: never delete a branch with unabsorbed commits | M | D13 |
| M1.9 | Test-origin check | retain | tests in one checkout can load code from another | MH | |
| M1.10 | Owned checkout as a mode | consolidate | becomes the general case | M | |
| M1.11 | Protection policy; writing straight to the target | remove | only landing writes the target | ML | D14 |

All M1 rows stand on the condition that guarantees GP-01 to GP-16 are green at the boundary first.

| Id | Mission types and the step runtime | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M2.1 | Five generations of type definition | consolidate | one format; built-ins authored in it | MH | |
| M2.2 | Per-type Python tables | replace | a closed, versioned set of checks | M | |
| M2.3 | Step engine with run cursor | replace | "what next" from the lock, the artefacts and a fold of step events | M | |
| M2.4 | Frozen template per run | replace | a lock committed per Mission | M | |
| M2.5 | Reserved built-in keys | replace | replacing a built-in is an explicit act | M | |
| M2.6 | Responsibility and significance scoring | investigate | no reason found | L | D26 |
| M2.7 | Fixed command list | replace | one generated command per declared step | H | |

| Id | Mission and work-package lifecycle | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M3.1† | Nine states, two placeholders, force flag | retain the states; remove the placeholders; force becomes an override event | ruling R24 | MH | D35 |
| M3.2† | Three state machines | consolidate into one definition as data, interpreted at the Events write service | rulings R22, R24 | M | D36 |
| M3.3 | Seventeen status stores | consolidate | one ledger stream per Mission | MH | D1 |
| M3.4 | Two write paths, five-source read | remove | exist because the log's place depends on topology | MH | D1 |
| M3.5† | Work-package manifest sources | consolidate: finalising is the one bridge from planning intent to events | the event copy differs from the file for 105 of 2,338 work packages | M | |

| Id | Event handling | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M4.1‡ | Status log as a tracked file | replace; the location is open | the root of the other deletions | M | D1 |
| M4.2‡ | Ordering rules and merge driver | remove under (B); under (D) a join of the file by git returns | append order; replay at the join | M | D1 |
| M4.3† | Produce seam | remove by sequence, after the read service reads the ledger | consumers read through Events | M | probe P10 |
| M4.4† | Events write service on the command path | retain: intended; binding it is the step | ruling R22 | ML | an Events release |
| M4.5 | Events read service | retain | unchanged | L | |
| M4.6 | Hosted vocabulary and an unread events file | remove | no reader in core | MH | |

| Id | Charter and packs | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M5.1† | Python charter in core | transitional; replaced by the Charter service through the seam | ruling R22 | M | D6 |
| M5.2 | Activation model | simplify | pack list, exclusions, pinned list, opt-in kinds | M | D7 |
| M5.3 | Six-tier template chain, two resolvers | consolidate | one precedence order | M | |
| M5.4‡ | Context state | "remove" withdrawn as stated | the charter repository's accepted record keeps it | | a reading of that repository |
| M5.5‡ | Per-worktree daemon, run-time graph | "remove" withdrawn as stated | the daemon is the accepted delivery form | | a reading of that repository |
| M5.6 | Pack skills default | retain | a pack must not add commands to every tool | M | D7 |
| M5.7 | Glossary pipeline | simplify | pack content and an authoring lint | L | D14 |

| Id | Execution coordination and agent tools | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M6.1 | Seven entry points to drive work | consolidate | four operations; every entry point renders them | MH | |
| M6.2† | Programmatic interface package | consolidate: thin adapters over the same operations | ruling R23 | M | D11 |
| M6.3 | Per-tool tables and renderers | simplify | tools as data rows | ML | D10 |
| M6.4 | User-wide installs, session hooks, plugin bundles | investigate | decided per feature after the desk check | L | D10 |
| M6.5 | Dispatch keyword router; Op files | remove | an Op is events in the ledger | M | |

| Id | Landing and approval evidence | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M7.1 | Claim, gate checks, attribution, approval bound | replace | approval names a commit; tree equality | M | D3, D8, D18 |
| M7.2 | Operator attestations | replace | one override event | M | |
| M7.3‡ | Rollback authority, resume recovery, run record | remove, while landing is one ref update | one checked move | | probe P12 |
| M7.4 | Origin-freshness gate | retain | small and needed | H | D2 |
| M7.5 | Merge-attribute guard | remove | given up: listed at acceptance, not refused | L | |
| M7.6 | Landing strategies | simplify | merge default; squash optional; rebase removed | M | D13 |
| M7.7† | Owned-file evidence, review independence | evidence observed from git in core; independence at the writer, after identity | the one client sends one actor | M | D28 |
| M7.8† | Test gate before review | retain as a reported check with an identity | a result cannot be verified afterwards | M | |
| M7.9 | Retention and cleanup | simplify | ancestry rule; one flag | M | |

| Id | Upgrade, compatibility and cross-cutting | Disposition | Reason | Conf. | Waits on |
|---|---|---|---|---|---|
| M8.1 | Migration registry, ledger, order manifest | remove | floor, one converter, reconcilers | M | D9 |
| M8.2 | `migrate` command family | remove | part of the one converter | M | D9 |
| M8.3 | Run-time legacy readers | remove | one shape authority | MH | D9 |
| M8.4† | Empty compatibility registry | keep its schema as the register of transitional arrangements | proposed by the gates paper | H | |
| M8.5 | Doctor family | simplify | one doctor over the stores that remain | M | |
| M8.6† | Import of Missions in flight | history by converter and adoption event; workspace shape as D8 | a strict writer does not continue a broken stream | ML | D8 |
| X.1 | The command layer | simplify | parse, call one operation, render | ML | |
| X.2 | Mission identity and handle resolution | consolidate | one Mission value | MH | |
| X.3 | About 79,000 unassessed lines | investigate | no input gives a disposition | L | D17 |

## Capability dispositions

Of 32 capabilities, 28 are retained. The four others, and the retained ones whose guarantee or carrier changes most:

| Id | Capability | Disposition | What changes | Waits on |
|---|---|---|---|---|
| C20 | Consistent terms | simplify | glossary as pack content and a lint; no guarantee in the catalogue yet | D14 |
| C27 | Upgrade without losing work in flight | simplify | reconcile plus a floor | D8, D9 |
| C31 | Close, reopen, follow up, archive | simplify | no journey found; no guarantee in the catalogue yet | D14 |
| C28 | Start from and report to an issue tracker | investigate | not assessed; left untouched | D14 |
| C10 | A human accepts the Mission | retain | strengthened: names the tip, lists unreviewed commits and self-approvals | D12, D34 |
| C11 | Only reviewed work lands | retain | the guarantee becomes "a human accepted the tip, unreviewed commits named" | D3, D18 |
| C25† | Other systems read progress | retain | the carrier is the Events read interface | |
| C32 | Share Mission state through git | retain | open with the location of the ledger | D1, D2, D30 |

## Obstructions added by the extension

From `14` section 4. Figures are relayed from `10` to `13`.

| Id | Class | Obstruction (current implementation) | Removed by |
|---|---|---|---|
| O59 | tests | 27% of test functions reference a private name; 5% enter through the command line alone | T17, T18; per step |
| O60 | tests | about 850 test files write the layout by hand; one shared factory fails 1,150 files at collection | T17 |
| O61 | tests | 85 of 345 gate files die or fail with no invariant violated | T16; per step |
| O62 | tests | 30 ratchets with no owner or end; deleting a test file is itself gated | T16 |
| O63 | tests | the rules for agents price removal above addition | T16 (D33) |
| O64 | tests | 9 guarantees held only at function or gate level, 2 nowhere; 9 capabilities with no entry | T18 |
| O65 | tests | the scenario, integration and end-to-end tiers run nightly; two scenarios use the weaker door | T17, T18 |
| O66 | tests | about 490 test files reach Python charter objects; the conformance corpus holds about 50 activation cases | before T12 |
| O67 | tests | the migration registry is process-global in tests | before T14 |
| O68 | surfaces | core has no application layer; five sites capture printed output | T5 |
| O69 | surfaces | the one external client records every transition under one actor; two identity models coexist | T19 (D28) |
| O70 | surfaces | the landing verb was renamed with no alias; both known clients call the old name | T5 |
| O71 | surfaces | undeclared contracts: machine output, 56 printed git remedies, 62 environment variables | T5; T15 |
| O72 | state | Mission-level state is outside the ledger | T6 |
| O73 | state | the vocabulary is disordered: four row shapes, 14 kinds unread or unwritten | T6 |
| O74 | state | legacy history is not a chain a strict writer accepts: 268 logs; 2,907 approvals without a stamp | T8b (P13) |
| O75 | state | the ledger ref does not travel with a pull request or a fork; its push can be refused | **D1** (P11) |
| O76 | state | lifecycle operations write four documents on a code-carrying branch | T8b, T9 |
| O77 | state | no owner yet: identity, the lifecycle definition's format, the join; the write-service pin is not vendored | D28, D36; T8a |

## Definitions

- **Disposition.** One of retain, simplify, consolidate, replace, remove, investigate further. It describes the present mechanism, never the capability behind it.
- **The four labels.** Intended target: the proposed design. Current implementation: what exists at head. Transitional: an arrangement that exists to move between the two, with a stated end. Legacy: an arrangement with no intended future.
- **The four kinds of state.** Immutable event history; derived operational state; versioned planning artefacts; transient execution telemetry (section D.2).
- **Ledger.** The event ledger of a Mission. The first edition called it "the record".
- **Guarantee.** One sentence a test can assert without naming a present mechanism.
- **"Retain", for a test.** The guarantee is wanted. It is not a forecast that the test survives.
- **Boundary.** A command, real git, or a published contract; the level at which a guarantee is visible to a user or a client.
- **Door.** An entry point to an operation: a command, a programmatic verb, a generated agent command.
- **Independent agreement.** The same choice reached by the two candidates from opposite stances, before either saw the other.
- **Since 1st ed.** Same, changed, withdrawn, needs validation, or new, as recorded in `14-revisions.csv`.

## Traceability

The full table is `report/traceability-second-edition.csv`: one row per statement, with its kind and source files. The summary's figures were re-checked against their sources after rendering.

| Statement | Kind | Source |
|---|---|---|
| The questions and rulings R1 to R27 | method | `00-mandate-and-rulings.md`; `dispatch/REPORT-2.txt` |
| Capability and line counts | current | `01`; `needs/capabilities.csv` |
| Severity, shares, generations, root causes | current | `02` |
| Patterns and examples | current | `03` |
| First target, forks, first challenge | target | `04`; `challenge/candidate-challenge.md`; `challenge/forks.csv` |
| Obstructions | current | `05`; `14` section 4 |
| Dispositions | disposition | `06`, `.csv`; `14` section 3; `14-revisions.csv` |
| Steps, probes, transitional ends | transitional | `07`; `14` sections 2 and 5 |
| Constraints, scenarios, Wayfinder requirements | target | `08`; `14` section 7 |
| Decisions, defaults, order | decision | `09`; `14` section 6 |
| Test suite: figures, experiments, gates, incentives | current | `10`, `.csv` |
| Guarantees, tiers, rules for agents | target | `11` |
| Control surfaces, operations, identity | current and target | `12`, `.csv` |
| Ledger, four categories, the open point | target | `13` |
| Second challenge: samples, re-runs, findings | method | `challenge/extension-challenge.md`; `challenge/extension-checks.csv` |

## Caveats

- One agent and one pass per role. Estimates, rankings and confidence grades are single judgements.
- Counts quoted from different inputs sometimes differ by a few units because the search pattern differed. Examples: 18 pinned known failures in landing (`02`) against 21 strict markers in the landing directories (`10`); 112 scenarios by one count and 122 by another. This report quotes one and names its source.
- Line counts are of Python files and overlap between capabilities. They are not additive except in the table that says so.
- The step labels T1 to T20 are those of the deliverables. T8 is split into T8a and T8b; the steps are listed in proposed order, not in numeric order.
- The outside observer has received the findings of the earlier reconnaissance. The prediction control of that study is abandoned, by ruling R20; nothing here depends on it.
