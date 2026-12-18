---
description: Execute a work package implementation
---
# /spec-kitty.implement - Execute Work Package Implementation

**Version**: 0.12.0+

<!-- spdd:reasons-block:start -->
<!-- spdd:reasons-block:end -->

## Purpose

Execute the implementation of a work package according to its prompt file.
Follow test-first practice where it earns lasting value (DIRECTIVE_034), respect
file ownership boundaries, and apply safety guardrails for bulk operations.

---

## Working Directory

**IMPORTANT**: Work in the checkout `spec-kitty agent action implement WPxx --agent <name>`
prints: a lane worktree for lane topologies, or, for a `single_branch` mission, the write checkout
(the repository root checkout, which must be on the mission's write branch and clean; only one WP
may be in progress at a time). A harness isolation worktree is yours for reading or scratch work,
but WP deliverables are committed in the printed checkout. Read status through
`spec-kitty agent tasks status --mission <handle>`, never from a checkout's status files. If a
command reports `DESTROYED_LANE` or `LANE_WORK_TIP_UNKNOWN`, follow the `lane-recovery` tactic.

**One writer per checkout.** Concurrent implementers and reviewers each work in their own checkout
(a lane worktree, or a harness isolation worktree). On `single_branch` the repository root checkout has
one writer at a time: `implement` refuses a second claim there (`WRITE_CHECKOUT_OCCUPIED`) while
`agent action implement` and `agent action review` warn when another actor is working in it.

Prefer to stay within
your `owned_files` boundaries. If a small, well-justified change to a file outside the map is
genuinely needed to deliver the WP (e.g. a one-line prerequisite or a stale assertion that
pins a now-deleted internal), make it and record a one-line rationale in the commit message -
that is better than a convoluted in-bounds workaround or a duplicated local re-implementation.
The finalize ownership-overlap gate remains the guard against *parallel* WPs colliding on the
same file.

**In repos with multiple missions, pass `--mission <handle>` to every command that accepts `--mission`.** The `<handle>` can be the mission's `mission_id` (ULID), `mid8` (first 8 chars of the ULID), or `mission_slug`. The resolver disambiguates by `mission_id` and returns a structured `MISSION_AMBIGUOUS_SELECTOR` error on ambiguity - there is no silent fallback.

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Governance Payload Contract

The prompt produced by `spec-kitty agent action implement` is guaranteed to
carry the following surfaces. Trust the prompt; do not consult external
governance sources unless explicitly cited by a fetch command + when-doing
rule in the prompt.

**Guaranteed bodies** (verbatim in the prompt when under the token budget; the
resolver substitutes a `spec-kitty charter context --include section:<slug>`
fetch + when-doing stanza only when the budget would otherwise be exceeded):

- **Terminology Canon** - from `.kittify/charter/charter.md` - governs every
  identifier rename or new term you introduce.
- **Code Review Checklist** - from `.kittify/charter/charter.md` - enumerates
  the gates the reviewer will measure your diff against.
- **Regression Vigilance** - from `.kittify/charter/charter.md` - the project's
  explicit guard against terminology and structural drift.
- Any additional action-critical sections the mission declares are appended
  automatically.

**Guaranteed citations** (catalog IDs always present in the prompt once a
profile is loaded for the WP's `role`):

- Every `DIRECTIVE_NNN` declared in the loaded agent profile's
  `directive-references` list (for example, `implementer-ivan` cites
  `DIRECTIVE_010` - Specification Fidelity Requirement, `DIRECTIVE_043` -
  Close Defect Classes by Construction, `DIRECTIVE_051` - Supply-Chain Install
  Safety).
- Every tactic-id declared in the loaded agent profile's `tactic-references`
  list.

**Guaranteed authority pointers** (path + when-doing conditional):

- Any paths declared in the charter's `authority_paths:` block are emitted,
  each with a when-doing conditional describing when to consult it (for
  example canonical-terminology or architectural-intent directories the
  project configures).

**Fetch commands** (shown in Spec Kitty's form; another Charter consumer has its own. The prompt may substitute these for bodies that exceed the
token budget; whenever a fetch command appears, the accompanying
"When you <verb>, run this and apply" line specifies the trigger):

- `spec-kitty charter context --include directive:DIRECTIVE_NNN`
- `spec-kitty charter context --include tactic:<id>`
- `spec-kitty charter context --include section:<slug>`

## Execution Steps

> **Analysis-report gate (software-dev).** `spec-kitty agent action implement`
> refuses to claim a work package until a
> current analysis report exists - it fails with `analysis_report_required`
> otherwise. Run `/spec-kitty.analyze` and record the report first; if the
> spec, plan, tasks or charter changed after the recorded `analysis-report.md`
> it is stale and must be re-run. `spec-kitty next` issues the analyze step
> before implement for exactly this reason.

### 1. Setup

Run:

```bash
spec-kitty agent context resolve --action implement --mission <handle> --json
```

Then execute the returned `check_prerequisites` command and capture
`mission_dir`. All paths must be absolute.

The output of `spec-kitty agent action implement ...` is the authoritative work
package prompt and execution context. The `bootstrap` substep already loaded
charter context for the implement action; do **not** load it again for the
same action. Targeted fetches of single artifacts from your Charter (with Spec Kitty, `spec-kitty charter context --include ...`) stay
allowed. Do not rummage through unrelated files looking for a "newer" prompt
unless the command output tells you to. The **Governance Payload Contract**
section above documents what the prompt is guaranteed to carry.

### 2. Load Work Package Prompt

Read the WP prompt file from `mission_dir/tasks/WPxx-slug.md`.
Parse frontmatter for:
- `owned_files` -- prefer to modify files matching these globs; out-of-map edits are allowed when small and well-justified (record a one-line rationale)
- `authoritative_surface` -- primary directory for this WP
- `execution_mode` -- `code_change` or `planning_artifact`
- `subtasks` -- ordered list of subtask IDs
- `dependencies` -- WPs that must be done first
- `role` -- the role this WP asks for (e.g., `implementer`); the profile is selected from it
- `agent_profile` -- optional override; empty unless the operator pinned a profile for this WP
- `agent` -- CLI agent/tool identifier (e.g., `claude`, `codex`)
- `model` -- optional model override (e.g., `claude-sonnet-4-6`)

### 2a. Load Agent Profile

Before proceeding, load an agent profile with the `/spk-charter-profile-load` skill and apply its guidance for the rest of this implementation session. If your host cannot run skills, do what the skill does: run `spec-kitty agent profile show <profile-id>` and apply the profile it prints.

If the frontmatter sets `agent_profile`, load that profile. Otherwise:
Select the profile from the WP's `role`: use the profile the active preset activates for that role if there is one; otherwise run `spec-kitty agent profile list` and load a profile whose `role` is it (or, failing that, whose `alt-roles` include it), preferring one whose specialization context matches the WP's languages and `authoritative_surface`.

### 3. Verify Dependencies

Confirm all dependency WPs are `approved` or `done` with
`spec-kitty agent tasks status --mission <handle>` before proceeding. Do not read the event
log from your checkout; the CLI reads the resolved status surface.
If any are not approved or done, stop and report which dependencies are blocking.

### 4. Implement Subtasks

Work through each subtask in order:
1. Read the subtask guidance from the WP prompt
2. Write tests first when the subtask changes behavior with a lasting regression
   risk (DIRECTIVE_034 owns the list: product logic; scripts that gate or
   classify; invariants; security or permission policy). If the WP's
   requirement row is labelled `[evidenced-by-run]`, record the named run or
   gate in the WP's evidence: a run ID or URL; for a gate, its name plus the ID
   or URL of its run on this change. CI workflow runs go in
   `workflow-evidence.md`. If you judge a row labelled otherwise to be
   configuration or glue work, raise it with the orchestrator; do not relabel
   it and do not skip the test
3. Implement the code to pass the tests, or to produce the recorded evidence
4. Verify tests pass, or that the evidence is recorded, before moving to the
   next subtask

In tests, substitute only allow-listed seams; run code the system under test
owns for real (DIRECTIVE_054).

### 4a. Supply-Chain Security Check (dependency changes)

If this WP adds, upgrades, or removes a dependency (any ecosystem - npm/yarn/pnpm, pip/uv, Maven/Gradle, etc.), run the `supply-chain-install-safety` tactic's checklist before the quality gate, per `DIRECTIVE_051` - this mirrors the `supply-chain-security-check` substep of the `implement` step. Use the matching ecosystem toolguide, when its language pack is installed (for example `javascript::toolguide:javascript-supply-chain`, `python::toolguide:python-supply-chain` or `java::toolguide:java-supply-chain`) for the exact commands and file names.

- **Risk disclosure**: record what was checked and the resulting decision for every control DIRECTIVE_051 names in the WP implementation notes or commit message, so a reviewer does not have to re-derive the analysis.

Skipping the checklist for a dependency change is a gap the reviewer will flag, not a neutral outcome.

### 5. Self-Check

After all subtasks are complete:
- All tests pass
- Any files modified outside `owned_files` are small, justified, and have a one-line rationale in the commit message
- Code follows project conventions (run linter if configured)
- **Diff-scoped lint/format sweep (MANDATORY before moving to `for_review`)** -
  catches lint regressions before they reach the cycle-1 reviewer. Run the
  project's own lint and format commands over the changed files only, using the
  project's own tool configuration and execution environment, so the
  implementer does not drown in pre-existing warnings owned by other work
  packages.
  ```bash
  CHANGED=$(git diff --name-only --diff-filter=AMR HEAD || true)
  if [ -n "$CHANGED" ]; then
    # Run the project's configured lint and format checks over $CHANGED.
    echo "$CHANGED"
  fi
  ```
  - The project's own lint and format commands MUST pass. If they do not, fix
    (or auto-fix) introduced findings and re-run the check.
  - Paste the final commands, their exit codes, and any findings into your
    handoff note (e.g. `"diff-scoped lint: 0 issues"`).
  - On cycle-N re-implementation, diff against the WP's planning base - the
    mission's target branch from the setup JSON - instead of `HEAD`, so earlier
    cycle changes are included:
    `git diff --name-only "$(git merge-base HEAD "$TARGET_BRANCH")"`, where
    `$TARGET_BRANCH` is the mission's `target_branch`/`merge_target_branch`.

---

## Bulk Edit Occurrence Classification

If this mission has `change_mode: bulk_edit` in its `meta.json`, an occurrence
classification artifact is required before implementation can begin.

**What to check**:
1. Read `meta.json` in the mission directory - look for `"change_mode": "bulk_edit"`
2. If present, verify `occurrence_map.yaml` exists in the same directory
3. The occurrence map names the `target` (term, replacement, operation) and gives
   each category an action: `rename`, `manual_review`, `do_not_change` or
   `rename_if_user_visible`

**During implementation**:
- Consult the occurrence map before modifying any file
- Respect category actions: do NOT modify occurrences in categories marked `do_not_change`
- For `manual_review` categories, document your decision in the WP review notes
- For `rename_if_user_visible`, only change user-facing text (docs, UI, error messages)
- Check the `exceptions` section for files/patterns with overriding rules

**If the gate blocks you**:
The system will refuse to start implementation if the occurrence map is missing or
incomplete. Create `occurrence_map.yaml` with `target`, `categories` and optionally
`exceptions`. `categories` must classify all eight standard categories:
`code_symbols`, `import_paths`, `filesystem_paths`, `serialized_keys`,
`cli_commands`, `user_facing_strings`, `tests_fixtures` and `logs_telemetry`.
The `occurrence-classification-workflow` tactic and the `spk-practice-bulk-edit`
skill walk through it. Re-run the implement command.

**If an inference warning fires**:
The system may warn that spec content looks like a bulk edit even without `change_mode` set.
Either set `change_mode: "bulk_edit"` in meta.json, or re-run with `--acknowledge-not-bulk-edit`.

---

## Bulk Edit Safety

**WHEN THIS APPLIES**: Any work package that performs bulk renaming, terminology
cutover, or mass find-and-replace across multiple files. If your WP does NOT
involve bulk text replacement, skip this section.

### Pre-Edit: Occurrence Classification

Before performing bulk renames or term replacements:

1. **Search** the codebase for ALL occurrences of the target term:
   ```bash
   grep -rn "target_term" src/ tests/ docs/ --include="*.py" --include="*.md" --include="*.yaml" --include="*.json"
   ```

2. **Classify** each occurrence by the category it falls in, using the
   categories and actions in `occurrence_map.yaml`. When the mission has no
   map yet, write one with the `occurrence-classification-workflow` tactic
   (load it from your Charter; with Spec Kitty: `spec-kitty charter context --include tactic:occurrence-classification-workflow`)
   or the `spk-practice-bulk-edit` skill. Put per-file overrides in the map's
   `exceptions` list, each with a `path`, an `action` and a `reason`.

3. **Record per-file decisions** for `manual_review` categories in the WP
   implementation notes, using the same category names and actions as the map.

4. **Get classification confirmed** before proceeding with edits.

5. **Apply edits category by category**, verifying each category independently.

### Post-Edit: Verification

After completing bulk renames:

1. **Search for remaining occurrences** of the old term:
   ```bash
   grep -rn "old_term" src/ tests/ docs/ --include="*.py" --include="*.md" --include="*.yaml" --include="*.json"
   ```

2. **For each remaining occurrence**, classify it:
   - **Intentional preservation**: Document why it was kept (e.g., external API name, backward compat)
   - **Missed rename**: Fix it
   - **New occurrence**: Introduced by parallel work -- rename if appropriate

3. **Search the project's own template sources** explicitly: the templates,
   scaffolds and project pack files (for example under `.kittify/charter-packs/`)
   that this project authors itself. Edit those SOURCE files, never a generated
   copy.

4. **Search the project-authored agent files** explicitly: the agent instruction
   files this project writes itself (for example `AGENTS.md` or `CLAUDE.md`) and
   any custom command or skill it added. Skip the commands and skills Spec Kitty
   installs into the agent directories (`spec-kitty agent config list` names
   them): they are regenerated, so an old term in them is not this WP's to fix.
   For example:
   ```bash
   grep -rn "old_term" AGENTS.md CLAUDE.md
   ```

5. **Produce a verification report**:
   - Total occurrences found: N
   - Intentionally preserved: M (with reasons for each)
   - Missed renames fixed: K
   - Template directories checked: yes/no
   - Agent directories checked: yes/no
   - Doc directories checked: yes/no

---

### 6. Prepare for Review Hand-off

Before moving this WP to `for_review`, switch the WP prompt frontmatter to the
reviewer role, so the reviewing agent selects a reviewer profile from it. Name the
role, not a profile: which profile fills the role is the preset's (or the operator's)
choice.

1. Update the WP frontmatter:
   ```yaml
   role: "reviewer"
   agent_profile: ""  # clear any implementer override
   ```

2. Leave `agent_profile` empty unless the operator asked for a specific reviewer
   profile on this WP.

3. Commit the updated frontmatter together with your implementation changes with
   `spec-kitty safe-commit <files> -m "<msg>" --to-branch <lane branch>` **before**
   running `spec-kitty agent tasks move-task WPxx --to for_review`.

### GitHub Actions Workflow Changes

If this WP adds or modifies `.github/workflows/*`, the changed workflow must be
exercised on a real GitHub Actions runner before review hand-off. Per
`DIRECTIVE_045`, the WP agent pushes and reports; the orchestrator opens the
draft PR:

1. Commit with `spec-kitty safe-commit <files> -m "<msg>" --to-branch <lane branch>`,
   then push the WP branch.
2. Report to the orchestrator that this WP needs a draft PR to exercise the
   changed workflow on a real runner.
3. The orchestrator opens the draft PR and iterates until the changed workflow
   has a successful run, then records the successful run ID or Actions URL in
   `kitty-specs/<mission>/workflow-evidence.md`.
4. Only after the orchestrator confirms the recorded evidence does the WP move
   to `for_review`.

The recorded run in `workflow-evidence.md` is the `[evidenced-by-run]` evidence
for the workflow's shape; do not add tests that restate the workflow YAML. Logic
the workflow calls (scripts, routers, gates) still gets tests shown to detect its failure (DIRECTIVE_034).

The reviewer will then use `/spk-charter-profile-load` with the reviewer profile and apply
its self-review gates automatically.

---

## Output

After completing implementation:
- All subtasks done with passing tests
- Bulk edit classification and verification reports (if applicable)
- Commit changes with a descriptive message

**Next step**: `spec-kitty next --agent <name> --mission <handle>` will advance to review.
