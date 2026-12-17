---
title: Ops vs. Missions
description: 'What separates a lightweight, governed ad-hoc Op from a full spec-to-consolidate Mission, and a concrete rule for choosing between them.'
doc_status: active
kind: Explanation
updated: '2026-12-17T00:00:00Z'
audience:
- profile: external/tech-lead-evaluator
  guidance_text: Read this to see the two units of governed work and the rule for choosing between them.
- profile: internal/lead-developer
  guidance_text: Read this before starting work, to choose an Op or a Mission and to close an Op you opened.
related:
- context/mission-types
- api/profile-invocation
- architecture/governed-profile-invocation
---
# Ops vs. Missions

Spec Kitty has two distinct units of governed work. Confusing them is the single
most common source of "why didn't this get tracked/reviewed/landed" confusion for
users past their first mission.

## The two units of work

**An Op** is a lightweight, governed ad-hoc invocation started with
`spec-kitty dispatch "<request>"`. It does **not** create a mission, a spec, a
plan, a work package, a branch, or a worktree. Concretely, `spec-kitty dispatch`
(`src/specify_cli/cli/commands/dispatch.py`):

1. Routes the request text to an agent profile via `ActionRouter` (or uses the
   profile you pass with `--profile`).
2. Loads governance/Charter context for that `(profile, action)` pair.
3. Opens an **Op record** — a single append-only JSONL file at
   `kitty-ops/<invocation_id>.jsonl` — and writes a `started` event with a fresh
   ULID invocation ID.
4. Returns synchronously with that context. It never spawns an LLM call itself;
   the calling agent does the actual work.

The Op stays **open** until you close it explicitly:

```bash
spec-kitty profile-invocation complete --invocation-id <id> --outcome <done|failed|abandoned>
```

That command appends a `completed` event to the same JSONL file (see
`src/specify_cli/invocation/executor.py`'s `ProfileInvocationExecutor.invoke()` /
`complete_invocation()`). The record belongs to the checkout the command ran in
(the repository root checkout or a linked worktree). Unclosed Ops in every checkout
of the repository are surfaced by `spec-kitty doctor ops` and eventually swept to
`abandoned`, each closure on the spine of the checkout that owns the record. There is no lane, no `for_review` state, and no
consolidation step — an Op is a single governed unit of work with a start event and an
end event, nothing else.

**A Mission** is the canonical product term for a full spec-to-consolidate workflow
unit: specify → plan → tasks → implement → review → consolidate (accept, for some
mission types). Starting one (`/spec-kitty.specify`, which runs `spec-kitty agent mission create`) creates a
persistent mission directory under `kitty-specs/<mission-slug>/` with `spec.md`,
`plan.md`, `tasks.md`, work-package files, and a `meta.json` carrying a durable
`mission_id`. Work packages move through the 9-lane status state machine
(`planned` → `claimed` → `in_progress` → `for_review` → `in_review` → `approved`
→ `done`, with `blocked`/`canceled` as side states), each transition is an
append-only event in `status.events.jsonl`, and `spec-kitty implement` prepares
the work package's workspace: a lane worktree and branch per execution lane for a
lanes topology, or the write checkout for a `single_branch` Mission. A Mission is designed to
survive across many sessions, multiple agents, and a review/consolidation gate; an Op is
designed to be opened and closed inside a single turn of work.

## Decision rule

The binding rule is shipped doctrine, not this page:
[DIRECTIVE_053 — Choose Op or Mission Before Starting](https://github.com/spec-kitty/spec-kitty-open-packs/blob/main/packs/built-in/directives/053-choose-op-or-mission-before-starting.directive.yaml)
requires the choice to be made before work starts and re-checked while it runs.
It also requires every Op to be closed. The step-by-step heuristic that applies
the rule is the
[`op-or-mission-selection` tactic](https://github.com/spec-kitty/spec-kitty-open-packs/blob/main/packs/built-in/tactics/op-or-mission-selection.tactic.yaml).
Activate both in a project with:

```bash
spec-kitty charter activate directive 053-choose-op-or-mission-before-starting
spec-kitty charter activate tactic op-or-mission-selection
```

The table and heuristic below explain that rule. If they ever disagree with
the artifacts, the artifacts win.

Use this table to decide before you start:

| If your situation is... | Use |
|---|---|
| A one-off question, review, or piece of advice with no lasting spec/plan/code artifact to track | **Op** (`spec-kitty dispatch`) |
| A small fix or task that doesn't need a spec, a review gate, or multi-session tracking | **Op** (`spec-kitty dispatch`) |
| You want the governance context (Charter, doctrine) injected once, synchronously, without opening a multi-step workflow | **Op** (`spec-kitty dispatch`) |
| The work needs a written spec, an implementation plan, discrete reviewable work packages, or will span more than one sitting | **Mission** (`spec-kitty.specify` → `plan` → `tasks` → `implement` → `review` → `consolidate`) |
| The work needs to be resumable by name/slug across sessions or by a different agent | **Mission** |
| The work needs an explicit review/approval gate before it lands | **Mission** |

A useful heuristic: if you can describe the entire task in one sentence and
expect it done in one sitting, it's an Op. If you'd naturally want to write a
spec for it, or if "let's continue this tomorrow" makes sense, it's a Mission.

Work that is not governed by Spec Kitty at all is neither: it is ad hoc, and
the repository's own governance and review rules still apply to it. The core
team's cloud environment puts this choice in front of every session: a
standing orientation in the user-level `~/.claude/CLAUDE.md` asks the agent to
choose Mission, Op or ad hoc before it starts, to say which, and to close an Op
truthfully. See
[Standing way of working](../development/how-to/cloud-environment-setup.md#what-each-part-does).

The choice can change while you work. If an Op turns up work that is too
large to finish cleanly now, or that needs its own design pass (a spec, an
ADR or an operator decision), stop extending the Op. Close it with the
outcome of what you actually did, then carry the rest into a Mission or a
tracked follow-up. Don't let the Op grow until the work is done.

Ops and Missions are not mutually exclusive: a governed mission action (e.g.
`spec-kitty next --agent <name> --mission <slug>`) uses the same governed-context
model as `dispatch`. Both may write under `kitty-ops/`, but the record kind
differs. `dispatch` opens a standalone **per-invocation Op record** — its own
file at `kitty-ops/<invocation_id>.jsonl` (`src/specify_cli/invocation/writer.py`
/ `executor.py`) — that stays open until you explicitly close it with
`profile-invocation complete`. `spec-kitty next` never opens one of those. It
instead writes paired `started`/`completed` **lifecycle records** — a
different schema, `ProfileInvocationRecord`
(`src/specify_cli/invocation/lifecycle.py`). Each record is its own file,
`kitty-ops/lifecycle/<ulid>.json`, so two branches never edit the same lifecycle
file. The older shared `kitty-ops/lifecycle.jsonl` log is still read, never
written. A lifecycle record closes when `spec-kitty next` reports a result for
it. A record left open by an agent that stopped mid-action is closed by
`spec-kitty doctor ops --close-stale`, which writes an `abandoned` record for
every one older than `--threshold` and does not advance the Mission (#7346).

## Examples

**Op** — a quick governed question, no mission created:

```bash
spec-kitty dispatch "Review this implementation approach for the retry logic" --profile implementer-ivan
# ... agent does the review inline ...
spec-kitty profile-invocation complete --invocation-id 01J... --outcome done
```

**Mission** — a full lifecycle reference, spanning multiple commands and
sessions:

```bash
/spec-kitty.specify   # -> kitty-specs/<mission-slug>/spec.md
/spec-kitty.plan       # -> plan.md
/spec-kitty.tasks      # -> tasks.md + tasks/WP*.md
spec-kitty agent action implement WP01 --agent <name>   # prepares the workspace, work begins
# ... review, approve, repeat per WP ...
spec-kitty consolidate   # lane consolidation into the Mission branch, then branch integration into the local target branch
```

For the mechanism behind governed dispatch in more depth, see
[Profile Invocation Reference](../api/profile-invocation.md) (CLI flags and
trail fields) and
[Understanding Governed Profile Invocation](../architecture/governed-profile-invocation.md)
(the `(profile, action, governance-context)` model). To choose which Mission
type to start, see [Mission Types](mission-types.md).
