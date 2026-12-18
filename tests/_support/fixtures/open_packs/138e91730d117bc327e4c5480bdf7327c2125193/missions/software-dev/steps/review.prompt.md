---
description: Review a work package implementation
---
# /spec-kitty.review - Review Work Package Implementation

**Version**: 0.12.0+

## Purpose

Review the implementation of a work package against its prompt file, acceptance
criteria, and owned-file boundaries. Verify correctness, test coverage, and
compliance with any applicable guardrails (e.g., bulk edit occurrence maps).

---

## Working Directory

**IMPORTANT**: Work in the checkout `spec-kitty agent action review WPxx --agent <name>`
prints: a lane worktree, or the write checkout for `single_branch`. Prefer to stay within
your `owned_files` boundaries; any out-of-map change must be small, justified, and carry a
one-line rationale in the commit message.

**One writer per checkout.** Do not edit files in a checkout another actor is implementing in; on
`single_branch` the repository root checkout has one writer at a time, and `agent action review`
warns, naming them, when another actor works there. Review from your own checkout (a lane worktree,
or a harness isolation worktree) instead.

**In repos with multiple missions, pass `--mission <handle>` to every command that accepts `--mission`.** The `<handle>` can be the mission's `mission_id` (ULID), `mid8` (first 8 chars of the ULID), or `mission_slug`. The resolver disambiguates by `mission_id` and returns a structured `MISSION_AMBIGUOUS_SELECTOR` error on ambiguity - there is no silent fallback.

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Governance Payload Contract

The prompt produced by `spec-kitty agent action review` is guaranteed to carry
the following surfaces. Trust the prompt; do not consult external governance
sources unless explicitly cited by a fetch command + when-doing rule in the
prompt.

**Guaranteed bodies** (verbatim in the prompt when under the token budget; the
resolver substitutes a `spec-kitty charter context --include section:<slug>`
fetch + when-doing stanza only when the budget would otherwise be exceeded):

- **Terminology Canon** - from `.kittify/charter/charter.md` - governs the
  identifiers and term usage you assess in the diff.
- **Code Review Checklist** - from `.kittify/charter/charter.md` - your
  primary gate set when judging the WP.
- **Regression Vigilance** - from `.kittify/charter/charter.md` - the
  project's explicit drift guard; apply when the diff renames or introduces
  identifier-bearing terms.
- Any additional action-critical sections the mission declares are appended
  automatically.

**Guaranteed citations** (catalog IDs always present in the prompt once a
reviewer profile is loaded for the WP's `reviewer` role):

- Every `DIRECTIVE_NNN` declared in the loaded reviewer profile's
  `directive-references` list (for example, `reviewer-renata` cites
  `DIRECTIVE_032` - Conceptual Alignment).
- Every tactic-id declared in the loaded reviewer profile's
  `tactic-references` list (for example, `reviewer-renata` cites the
  `language-driven-design` tactic).

When you assess a WP that renames identifiers or terms, the prompt cites
DIRECTIVE_032 (Conceptual Alignment) by ID; consult its rule body inline or
via the paired fetch command and apply.

**Guaranteed authority pointers** (path + when-doing conditional):

- `docs/context/` - canonical terminology. Consult when the diff
  introduces or renames a domain term.
- `docs/adr/` - architectural intent, filed by era (for example
  `docs/adr/4.x/`). Consult when the diff changes a structural boundary
  (package layout, public API surface, dependency edges).
- Any additional paths declared in the charter's `authority_paths:` block are
  emitted alongside these defaults.

**Fetch commands** (shown in Spec Kitty's form; another Charter consumer has its own. The prompt may substitute these for bodies that exceed the
token budget; whenever a fetch command appears, the accompanying
"When you <verb>, run this and apply" line specifies the trigger):

- `spec-kitty charter context --include directive:DIRECTIVE_NNN`
- `spec-kitty charter context --include tactic:<id>`
- `spec-kitty charter context --include section:<slug>`

## Review Steps

### 1. Setup

Run:

```bash
spec-kitty agent context resolve --action review --mission <handle> --json
```

Then execute the returned `check_prerequisites` command and capture
`mission_dir`. All paths must be absolute.

The output of `spec-kitty agent action review ...` is the authoritative work
package prompt and review context. The `bootstrap` substep already loaded
charter context for the review action; do **not** load it again for the same
action. Targeted fetches of single artifacts from your Charter (with Spec Kitty, `spec-kitty charter context --include ...`) stay
allowed. Do not go hunting for alternate prompt files unless the command
output tells you to. The **Governance Payload Contract** section above
documents what the prompt is guaranteed to carry.

### 2. Load Work Package Prompt

Read the WP prompt file from `mission_dir/tasks/WPxx-slug.md`.
Parse frontmatter for:
- `owned_files` -- the expected modification surface; out-of-map edits are acceptable when small and accompanied by a one-line rationale
- `authoritative_surface` -- primary directory for this WP
- `execution_mode` -- `code_change` or `planning_artifact`
- `subtasks` -- ordered list of subtask IDs
- `dependencies` -- WPs that must be done first

### 2a. Load Agent Profile

Before proceeding with the review, load a reviewer profile with the
`/spk-charter-profile-load` skill and apply its reviewer guidance and self-review gates
for the rest of this review session.
If your host cannot run skills, do what the skill does: run
`spec-kitty agent profile show <profile-id>` and apply the profile it prints.

The implementing agent should have set `role: "reviewer"` in the WP frontmatter before
it moved the WP to `for_review`. If the frontmatter sets `agent_profile`, load that
profile. Otherwise: Select the profile from the WP's `role`: use the profile the active preset activates for that role if there is one; otherwise run `spec-kitty agent profile list` and load a profile whose `role` is it (or, failing that, whose `alt-roles` include it), preferring one whose specialization context matches the WP's languages and `authoritative_surface`.
If `role` still says `implementer`, review under the reviewer role anyway and note the
oversight in your review comments.

<!-- spdd:reasons-block:start -->
<!-- spdd:reasons-block:end -->

### 3. Verify Implementation

For each subtask:
1. Confirm the subtask has been implemented as specified
2. Check that tests exist and pass (for code_change subtasks)
3. Verify any files modified outside `owned_files` are small, justified, and carry a one-line rationale (do not reject a well-justified, rationale-logged crossing)

### 3a. Supply-Chain Security Evidence Check (dependency changes)

If the diff adds, upgrades, or removes a dependency (any ecosystem), verify the implementer's evidence trail against `DIRECTIVE_051` and the `supply-chain-install-safety` tactic - this mirrors the `supply-chain-security-review` substep of the `review` step:

- A result for every control DIRECTIVE_051 names is documented, not assumed or waved through.
- Any adversarial-squad or reviewer challenge to a supply-chain finding has an explicit disposition, per the `adversarial-squad-deployment` procedure's findings-disposition contract (load it from your Charter; with Spec Kitty: `spec-kitty charter context --include procedure:adversarial-squad-deployment`), traceable to an evidence location. Do not approve a WP that silently drops a contested finding.
- Missing or unexamined evidence for a dependency change is a review gap to call out, not something to wave through.

### 4. Check Quality

- All tests pass
- Code follows project conventions (run linter if configured)
- No unintended side effects or regressions
- Changes are well-documented where appropriate
- [ ] **Error-path reachability (deletion test)**: For each test that validates
  an error path, verify the test would fail if the implementation fix were
  deleted. A test that validates only the *structure* of an exception handler
  (e.g., that a `try/except` exists) without exercising the real dependency is
  insufficient. Apply the deletion test: temporarily delete the implementation
  change, run the test, confirm it fails. If it does not fail, the error path
  is untested - the test validates structure, not behaviour. Restore the fix
  before proceeding.

### 4a. Anti-pattern Checklist (WP-Level Cheap Version of Mission-Review)

For each item below, state PASS / FAIL / N/A in your verdict. A FAIL on any
item blocks approval.

1. **Dead code**: every new public function, class, or module created by this
   WP has at least one live caller from production code, excluding tests. For
   each new module, run targeted import/call-site greps, for example
   `grep -r -e "from <new_module> import" -e "import <new_module>" src/ --include="*.<ext>"`.
   Zero production hits means dead code.
2. **Synthetic-fixture test**: every test marked as covering an FR listed in
   this WP's frontmatter actually invokes the production code path that would
   produce the asserted shape. A test that constructs a literal dict matching
   the assertion is a synthetic fixture. Ask: if I delete the implementation
   code, does this test still pass? If yes, the FR is untested.
3. **Silent empty return**: search every new code path for `except ...:
   return ""`, `return None`, `return []`, `return {}`, or `pass`. Each hit
   must have a documented reason; absent that, it is a silent failure
   candidate.
4. **FR coverage**: every functional requirement in `requirement_refs`
   (`FR-###`, including a letter-suffixed `FR-###a`) has at least one test
   assertion that references the behavior it names, not just a comment or
   frontmatter entry. `SC-###` refs are tracked, not gated, and a
   `<mission-slug>#<ID>` ref cites another mission, so neither needs a test
   here. An FR labelled `[evidenced-by-run]` is covered by the run or gate it
   names and passes 4b item 4; it needs no test (DIRECTIVE_034).
5. **Frozen surface**: no commit in this WP modifies a file the spec,
   contract, or WP prompt marks as frozen or untouchable. For each frozen file,
   `git log --oneline <base>..HEAD -- <frozen-file>` must be empty.
6. **Locked decision**: no new code path contradicts a `MUST NOT` clause in
   `spec.md`, `plan.md`, or `contracts/`. Grep the diff for forbidden patterns
   named by those clauses.
7. **Shared-file ownership**: any file modified by this WP that is also
   modified by another WP, visible in `lanes.json`, shared lane metadata, or
   the same consolidation, has an explicit coordination note in the move-task
   reason or review feedback.
8. **Production fragility**: any new `raise` in a production code path has a
   documented fail-loud rationale. A bare `raise` in a request handler, worker,
   or CLI path that can fire on a transient race is a fragility risk.
9. **Mock boundary**: no test double in this WP's tests sits on code the system
   under test owns; every double is on an allow-listed seam of DIRECTIVE_054
   (load it from your Charter; with Spec Kitty: `spec-kitty charter context --include directive:DIRECTIVE_054`).
   A call-count or call-argument assertion on an owned collaborator is a FAIL
   (a spy on an allow-listed seam may assert what crossed that seam, DIRECTIVE_054).
10. **Change detector**: no new test in this WP only restates configuration or
    structure (it would fail only when someone changes the configuration on
    purpose). Such a new test is a FAIL: it is waste, not ATDD compliance. A
    touched pre-existing test of that kind may be retired per DIRECTIVE_041
    once its evidence is recorded. The evidence for configuration and glue work
    is a real run or an existing gate (DIRECTIVE_034; the long-term-value
    question in tactic `acceptance-criteria-non-vacuity`). Configuration that
    encodes security or permission policy is exempt; it takes a test that fails on a violating variant or a
    repository-wide policy check with a recorded red (DIRECTIVE_034; item 5 of
    4b below).

### 4b. Criterion Non-Vacuity Check

Load tactic `acceptance-criteria-non-vacuity` from your Charter (with Spec Kitty: `spec-kitty charter context --include tactic:acceptance-criteria-non-vacuity`)
and apply its three rules plus the evidence check below. State PASS / FAIL / N/A
for each:

1. **Same-fixture positive control**: every refusal/absence assertion in this
   WP's tests is paired with a companion assertion, on the same fixture, that
   proves the probe can observe the thing it says is missing.
2. **Half-by-half proof for compound fixes**: for any fix made of several
   independent changes, reverting each part in turn turns a test red; no part
   is unexercised.
3. **Production-path non-vacuity**: non-vacuity tests call the production
   entry point (the CLI command, the public function actually invoked), not
   only a helper.
4. **Evidence exists**: for each id in this WP's `requirement_refs` whose
   spec.md row is labelled `[evidenced-by-run]`, the row names a run or gate,
   and the record exists (the WP's evidence or `workflow-evidence.md` holds the
   run ID or URL; for a gate, the gate's name and the ID or URL of its run on
   this change) and that run or gate runs the changed configuration itself
   (visible in the run's log) and would fail, or not run the changed part at all,
   without the change; a run of other jobs on the same change does not count
   (DIRECTIVE_034 owns the rule), and the row is
   configuration or glue work. An `[evidenced-by-run]` row whose FR adds
   product logic, a script that gates or classifies, an invariant, or security
   or permission policy is a FAIL (the lasting-regression-risk classes are
   owned by DIRECTIVE_034).
5. **Policy check covers the change**: for each security or permission
   configuration row in this WP's `requirement_refs` that takes a policy check
   instead of a test that fails on a violating variant (labelled `[build]` for a new check or
   `[folded]` naming an existing one), the check is named and a recorded red
   shows it failing on a variant of the changed configuration that violates the
   policy. A named check with no recorded red, or one that would stay green on
   that variant, is a FAIL (DIRECTIVE_034).

Additionally: every FR row in this WP's `requirement_refs` marked *no-op
passable? yes* names a control that exists in the diff.

---

## Bulk Edit Compliance (if applicable)

If this mission has `change_mode: bulk_edit` in `meta.json`:

1. **Verify occurrence map exists**: `occurrence_map.yaml` must be present in the mission directory
2. **Reference during review**: The occurrence map is the governing artifact for this bulk edit
3. **Check category compliance**:
   - Verify changes respect `do_not_change` categories - reject if these were modified
   - Verify `manual_review` categories have documented justification
   - Flag any changed files that fall outside classified categories
4. **Check exceptions**: Verify exception files/patterns were not modified
5. **If occurrence map is missing**: Reject the review - bulk edit missions require classification

The system enforces map existence automatically, but as a reviewer you should verify
that the *substance* of the changes aligns with the classification, not just that the
file exists.

---

## Output

After completing review:
- Approve or reject each subtask with clear reasoning
- If rejecting, provide specific feedback on what needs to change
- Commit any review notes or annotations

### On Approval

Move the WP forward:
```bash
spec-kitty agent tasks move-task WPxx --to approved --actor <name> --mission <handle> --note "Review passed"
```

### On Rejection

Before rejecting, switch the WP frontmatter back to the implementer role so the next
implementation cycle selects an implementer profile again:

1. Update the WP frontmatter:
   ```yaml
   role: "implementer"
   agent_profile: ""  # clear any reviewer override
   ```

2. Leave `agent_profile` empty unless the operator pinned a profile for this WP; the
   profile is selected from the role (a language specialist, such as the python
   pack's `python-pedro` when that pack is installed, fills `implementer` when its
   context matches).

3. Write your review feedback to a file, then commit the updated frontmatter together
   with your review notes **before** running:
   ```bash
   spec-kitty agent tasks move-task WPxx --to in_progress --actor <name> --mission <handle> \
     --review-feedback-file <feedback.md>
   ```
   A rejection should carry its rationale (`--review-feedback-file`); record it
   before moving the WP back (see `move-task --help`).

The implementing agent will then load the correct profile via `/spk-charter-profile-load`
and resume work with the proper agent profile and self-review gates.

**Next step**: `spec-kitty next --agent <name> --mission <handle>` will advance to the next phase.
