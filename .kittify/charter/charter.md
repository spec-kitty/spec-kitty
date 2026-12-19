# Spec Kitty Charter

> Created: 2026-01-27
> Version: 1.16.1
> Updated: 2026-12-19 — the `spec-kitty-services` companion wheel is retired (ADR
> [`2026-10-29-1`](../../docs/adr/4.x/2026-10-29-1-the-events-domain-and-its-java-services-live-in-spec-kitty-events.md)
> Amendment 2026-12-19; the Operator chose the retirement on 2026-12-19). Every companion ever
> published carried no service binary. Amended in place: External Contract Packages no longer says
> the companion carries the pinned bytes. No rule changes. Earlier notes stay as history. Version
> 1.16.1: an editorial correction. Proposed amendment: the Operator accepts it by merging this change.
> Updated: 2026-12-18 — the tracker integration is retired (#8348, ADR
> [`2026-12-17-1`](../../docs/adr/4.x/2026-12-17-1-the-tracker-integration-is-retired.md); the
> Operator authorised the retirement and asked for this amendment on 2026-12-18).
> `spec-kitty-tracker` is no longer a dependency of the CLI, so the charter stops naming it as an
> external contract package. Amended in place: External Contract Packages (`spec-kitty-events` is
> the one external contract package; the `spec-kitty-tracker` ownership paragraph is removed; the
> read-service pin now reads `service-v0.1.0-rc.5`, re-vendored by #8319, #6986) and Internal
> Runtime Boundary (the CLI may consume `spec-kitty-events` only). The shared-package rules
> themselves are unchanged. Earlier notes stay as history. Version 1.16.0 (1.15.0 landed first,
> #8324): a substantive governance change. Proposed amendment: the Operator accepts it by merging
> this change.
> Updated: 2026-12-18 — the retired agent fleet leaves the charter (Operation Ghost Fleet,
> operator commission of 2026-12-17). Collaboration Strategy no longer links the fleet's page
> or keeps `ready-for-squad` as a workflow label, and the PR process points at the in-repo PR
> template and PR landing runbook instead of the fleet-era planning repository's `PROGRAM.md`.
> Programme PR Workflow also no longer says nothing on GitHub enforces the workflow: the `main`
> rulesets require a pull request, linear history, resolved review threads and three status
> checks (as read on 2026-12-17). The 2026-10-19 note stays as history. Version 1.15.0 (drafted as 1.13.0, which
> #8337 reserved for it; the Captain chose 1.15.0 in the landing session on 2026-12-18, because 1.14.0 landed
> first): a substantive governance change.
> Proposed amendment: the operator accepts it by merging this change.
> Updated: 2026-12-18 — the test-suite rule stands on its own after core stopped loading the
> internal pack (#8331, Operation Saving Grace, operator decision 2026-12-17; the Captain
> approved this follow-up, including the Doctrine Pack Tiers correction, on 2026-12-18). The
> rule "No full heavy-suite runs in mission work" (`NO_FULL_HEAVY_SUITES_IN_MISSION`) is this
> charter's own rule; it no longer points at the internal pack as its source, and its substance
> is unchanged. Amended in place: Agent Operating Discipline (the rule's attribution),
> Governance by Workflow Action (the Review action's citation) and Doctrine Pack Tiers (core
> no longer pins, fetches or loads the internal pack; its source stays in
> `spec-kitty-open-packs`, and the placement rule and the packaging invariant are unchanged).
> Earlier notes stay as history. Version 1.14.0 (1.13.0 is held by #8324): a substantive
> governance change. Proposed amendment: the operator accepts it by merging this change.
> Updated: 2026-12-17 — internal package distribution is provider-neutral (the Captain's
> Operation Clean Sweep supplement §2, Internal package distribution policy, 2026-12-17). PyPI
> is not a publication destination or a required distribution mechanism for packages Open Kitty
> produces. The charter states the lasting guarantee: each release is an identifiable,
> accessible, verifiable and consumable artifact published by an automated release workflow. It
> no longer names a provider. The current provider (GitHub Releases with checksums and the
> release index `https://open-kitty.github.io/spec-kitty/simple/`) is an operational choice
> recorded in ADR [`2026-12-15-1`](../../docs/adr/4.x/2026-12-15-1-distribution-moves-from-pypi-to-github-releases.md), the release workflow and `RELEASE_CHECKLIST.md`; it is not a charter
> constraint. External dependencies keep their upstream registries. Amended in place:
> Deployment and Constraints (the PyPI distribution line), Shared Package Boundaries (internal
> shared packages are consumed as released artifacts from their supported distribution channel,
> not as "PyPI packages"; this changes no dependency or lockfile, and the move of
> `spec-kitty-events` off PyPI stays with its own transition) and Doctrine Pack Tiers (built-in
> ships in the CLI wheel). Earlier notes stay as history. Version 1.12.0: a substantive
> governance change. Proposed amendment: the operator accepts it by merging this change.
> Updated: 2026-12-13 — the Burn-down Policy becomes the Allowlist Policy (operator ruling
> 2026-12-13, "Amend and retire"; ADR `2026-09-30-1`, Amendment 2026-12-13). An allowlist is
> held by its own gate; an entry names an owner and the condition under which it ends, with a
> date only where someone will act on it. The policy no longer requires a tracker issue per
> entry, a central size baseline (`tests/architectural/_baselines.yaml`), a shrink quota or a
> "target 0 by 4.0" commitment: the caps were raised and lowered as routine and nothing read
> the dates. Standing Order #5 asks for an owner and an ending condition instead of an issue,
> an owner and an exit date. The 2026-09-30 note below stays as history and is superseded on
> these points. Version 1.11.0: a substantive governance change. Accepted by the operator on
> 2026-12-13.
> Updated: 2026-12-10 — the GA scope is reconciled with the Legacy closure objective (operator
> direction 2026-12-09; decisions DL7, DL8 and DL14 of 2026-12-10, pending Architect
> ratification). The Legacy line (rc9 → 4.0.0) gates on local CLI integrity and the
> release-process controls only; nothing that requires integrating the Charter service or the
> Events services into Legacy gates 4.0.0. The charter-seam and mission-status-API legs the
> 2026-10-12 and 2026-10-25 notes added to the GA gate, and the 2026-11-25 "4.0 deliverable"
> status of the activation switch, become successor-architecture work after 4.0.0; core adapts
> to the intended upstream contracts and adds no service integration merely to satisfy the
> earlier criteria. The stale rc5/rc6 release-stage line is removed. Those earlier notes stay as
> history and are superseded on these points. Version 1.10.0: a substantive governance change.
> Proposed amendment: the operator accepts it by merging this change.
> Updated: 2026-12-08 — the engineering directive "Purpose before proxy" is binding (operator
> instruction 2026-12-08, #8032; text in `AGENTS.md` until its single home in the
> `spec-kitty-open-packs` built-in foundation pack is pinned). Operator ruling 2026-12-08: where
> charter text conflicts with the directive, the directive wins and the text is amended; mandatory
> checks, integrity protections and release requirements stay in force. Amended here: ATDD-First
> Discipline (C-011) no longer requires a separate red-first commit for every work package;
> Standing Order #4 and Governance by Workflow Action (Implement) ask for a test that detects the
> defect, not a commit order; Readable and Consistent PRs asks the review to state its actual
> independence. Version 1.9.0: a substantive governance change. Proposed amendment: the operator
> accepts it by merging this change.
> Updated: 2026-11-25 — `charter.activation`'s switch to the charter surface is a 4.0
> deliverable, not a post-GA rework (ADR `2026-10-16-1`, Amendments 2026-10-19 and 2026-10-20;
> operator ruling 2026-11-25 on PR #7840). Version 1.8.0: a change in stated direction is a
> substantive governance change (operator ruling 2026-11-25). Proposed amendment: the operator
> accepts it by merging this change.
> Updated: 2026-11-01 — the events cut-over is done (#6915): core pins the read service from
> `spec-kitty-events` `service-v0.1.0-rc.1` (`pins/read-service.source.yaml`, CI conformance only);
> `services/`, the moving `contracts/` modules and tools, and the three workflows that built and
> released them are removed, and the ADR D-9 freeze gate with them (ADR `2026-10-29-1`).
> Updated: 2026-10-29 — the events domain's Java services (the Mission Status
> Read API and the Mission Write API / event-log write core) and the events contracts move to
> `spec-kitty-events`, which becomes the canonical owner of the events domain; core will consume a
> released, pinned `service-v*` build by tag and per-asset sha256, fetched on first use and
> fail-closed; the events paths (`services/` and the other frozen set of ADR D-9) are frozen in core until their removal (operator and CEO ruling
> 2026-10-29; ADR `2026-10-29-1`).
> Updated: 2026-10-25 — charter direction and hosted surfaces brought in line with the
> recorded decisions: the Python charter stays in core until it is retired and is replaced
> in place behind `charter.offering.api`, not extracted to its own repository (ADR
> `2026-10-16-1`, Amendment 2026-10-19; ADR `2026-10-12-2` Superseded by
> `spec-kitty-charter` ADR-0008 and ADR-0010; #645 closed via #6188); the GA gate's
> charter leg is the frozen seam plus a green conformance corpus (epic #6099, re-scoped);
> the hosted command-line entries are removed from open-core, not hidden (#6164; ADR
> `2026-10-06-1`, Amendment 2026-10-14).
> Updated: 2026-10-19 — the autonomous agent fleet (SkyKitty) is switched off (#6503):
> Collaboration Strategy, Standing Order #7, Governance by Workflow Action (Merge), Agent
> Push Authorization and PR Requirements no longer say fleet agents or a programme merge
> agent own CI, review or merge. Current practice: draft PR first, the lean modular CI and
> in-session reviewers (human or agent) own review, the operator merges.
> Updated: 2026-10-12 — 4.x October direction (operator ruling): 4.0.0 GA is
> done-when-done, no longer date-gated (RCs keep shipping to early adopters off
> `main`; red-CI-no-release per RC, Standing Order #9); the GA gate expands from
> local-integrity-only to also gate on charter modular extraction (#645) and the
> mission-status API backend; the charter is slated to become an independently
> released external contract package in its own repository (direction; #3101, ADR
> `2026-08-02-1`, ADR `2026-04-25-1`); Team Kitty is re-framed as "Multiplayer
> Mode", the consumer side of the open-core Mission Status Read API — the
> "no-build-toward" rule is scoped-lifted for consumer UI/multiplayer on that API
> and for the produce/drain adapter seam, while the hosted backend surfaces stay
> frozen (ADR `2026-10-06-1` amendment); and `packs/internal/` + `packs/built-in/`
> now name `spec-kitty-open-packs` as their source home (source-location move only;
> the no-bundle invariant is unchanged, ADR `2026-08-16-3` not reversed).
> Updated: 2026-10-06 — Purpose now states the product purpose. Team Kitty is
> no longer actively supported (owner ruling, ADR `2026-10-06-1`), so the 4.x
> line no longer names hosted collaboration as current work, the SaaS
> Docker-mode section binds only requested hosted work, and the CLI-SaaS
> contract section says no new hosted work starts unasked.
> Updated: 2026-09-30 — allowlist ratchets are priced debt (ADR `2026-09-30-1`,
> owner ruling): Standing Order #5 no longer names a shrink-only allowlist as part
> of the fix and prefers an empty-allowlist invariant; Burn-down Policy (a) gives
> every baseline entry an owner and a drain date.
> Updated: 2026-09-30 — re-anchored Architecture: Branch and Release Strategy to the
> active 4.x line (4.0.0 rc-stage); the 3.x section still read "current version 3.x
> (3.1.0a3+)", which led docs updates to treat 3.2.x as the live cycle.
> Updated: 2026-09-28 — dogfooded the squad-doctrine-single-owner-01M3KBP7
> retirement sweep: applied the `4.0.0rc5_retire_single_owner_doctrine_ids`
> migration to this project's own `.kittify/charter/` surfaces, then reworded
> Standing Order #1 to reference the `adversarial-squad-deployment` procedure
> instead of restating its point-cut list (single owner, #5218).
> Updated: 2026-09-27 — added the `NO_FULL_HEAVY_SUITES_IN_MISSION` binding
> pointer under Agent Operating Discipline and corrected the Review action's
> "run the FULL compliance suite" wording, which conflicted with the Testing
> Requirements section and the internal-pack directive: mission work
> (implement/review/fold/closeout) never runs a full architectural/e2e/
> performance/`test-full` sweep locally — CI owns that.
> Updated: 2026-09-20 — documented the doctrine pack-tier boundary (`built-in` consumer vs `internal` in-house) under Architecture: Shared Package Boundaries (ADR 2026-08-16-3)
> Updated: 2026-08-08 — activated the writing-comms & diagramming doctrine set (see "Writing, Communication & Diagramming Doctrine"; rehome-writing-comms-doctrine / PR #2918)
> Updated: 2026-07-01 — interactive charter intake (doctrine-catfooding-2196-01KWE16N)
>
> **v1.3.0 note:** retains the full v1.1.5 substance; adds the activated catfooding
> doctrine set and an interactive-intake pass that foregrounds actionable governance. `config.yaml` `activated_*` keys were
> produced by the canonical `spec-kitty charter activate --cascade all` CLI
> (DIRECTIVE_044 compliant). The interactive charter intake (2026-07-01) wired
> `directive→artifact` `suggests` edges from DIRECTIVE_043/044/045 so **all 14
> catfooding artifacts are directive-reachable and resolve in `references.yaml`**,
> and states the nine standing orders as actionable policy in the section below
> (superseding the earlier deferral-and-status framing).

## Purpose

Spec Kitty is building the operating system for Governed AI Delivery: it helps
individuals and teams reduce the time from agreed intent to a verified, useful result,
with human-led decision-making and accountability at the centre of the work. Changes are
judged by whether they shorten that path without weakening what it requires: a clear purpose, verification proportionate to
the risk of the work, and evidence that the result was useful.

This charter captures the technical standards, architectural principles, and development practices for Spec Kitty. All changes and pull requests should align with these principles.

---

## Governing Principles

These bind every action; detail lives in the referenced doctrine and the sections below.

- **Single canonical authority.** Every rule, surface, and identity has ONE owning
  source. Reconcile (extend/reference) existing doctrine rather than add a second
  authority; prefer require-canonical + migration over no-canonical-field fallback
  branches; chase unification, not parity with a dead quirk. (Principle — reviewers
  weigh it; not an automated rejection.) → `DIRECTIVE_044`, `canonical-source-unification`.
- **Architectural alignment.** Respect the declared architecture — shared-package
  boundaries (external contract packages vs the internal runtime) and the integrity of
  module seams. New surfaces align to the existing structure, not around it.
  → `DIRECTIVE_001` (architectural-integrity), the Architecture sections below.
- **Domain-driven splits + tiered rigour.** Model bounded contexts; keep aggregates
  well-formed; apply MORE rigour to core domain logic than to glue/IO.
  → `domain-driven-design` paradigm, `tiered-standards` + `aggregate-design-rules` styleguides.
- **ATDD-first.** Drive features outside-in from acceptance criteria, writing the test
  first where it gives useful feedback; the acceptance test is the contract. → `acceptance-test-first`, the ATDD-First Discipline section below.
- **Glossary & terminology adherence.** Use the canonical terms; keep domain language
  precise across specs, code, and docs; the terminology canon (Mission, not Feature) is
  enforced. → the Terminology Canon section below, `contextive` toolguide.

## Quality & Tech-Debt Standing Orders

Nine standing practices that keep spec-driven missions honest, now activated
doctrine (15 artifacts) and compiled into this charter. Each rule below is
binding actionable guidance; the full how-to lives in the referenced doctrine
artifact. **Throughline:** never trust a green check, a clean diff, or a confident
summary — verify against live code, witness the bug in a real run, and let
independent adversarial perspectives try to break the work *before* it lands, at
the cheapest point in the lifecycle.

1. **Adversarial squad cadence.** Run a profile-loaded adversarial squad at the
   planning point-cuts the procedure defines, casting the profiles whose focus
   answers that point-cut's question. Optional and advisory, never a hard gate.
   → `adversarial-squad-deployment` procedure (the single owner of when, who,
   and how).
2. **Campsite cleaning & incremental debt paydown.** *Open* a mission/WP by
   campsite-cleaning the surfaces it will touch **first** — resolve their Sonar
   findings, extract/decompose over-long functions/files, refactor the methods
   about to change — *before* the functional change, as a tidy-first enabler
   (behavior-preserving, focused tests, a distinct preceding step; dispatch a
   campsite scout on god-surfaces). Then fold only *domain-matched* debt at each
   point-cut; freeze current offenders as a baseline when a litter class cannot be
   cleared in-mission (debt stops growing while you chip at it). → `DIRECTIVE_025`.
3. **Mission tracer files.** Seed three tracer files (tooling-friction, approach,
   design-decisions) at planning, append during implementation, assess at close —
   friction and rationale feed the next mission. → `mission-tracer-files` procedure.
4. **Test remediation & bug-fix discipline.** Judge the test, not git-blame
   (stale → re-pin, stub → delete, valid → fix the product); reproduce the defect
   through the pre-existing entry point and show the test detects it (it fails on the
   pre-fix sources); report the actual sequence and never retro-manufacture a red
   commit (Purpose before proxy); require live evidence over "looks fixed";
   use realistic data; never retry-to-green. → `DIRECTIVE_041`, `DIRECTIVE_034`.
5. **Architectural gate discipline.** Close defect classes by construction with a
   NON-VACUOUS call-site gate (concrete floor + self-mutation test); prefer an
   empty-allowlist invariant, and add a gate only when it can start empty or in the
   mission that drains it. Any transient allowlist is priced debt (it re-runs on
   every CI run and keeps a known defect alive): each entry names an owner and the
   condition under which it ends, and the list is drained. A gate-unmask cannot self-validate. After merge, run the
   full arch-gate sweep with a cross-base pre-existing check. → `DIRECTIVE_043`,
   `architectural-gate-non-vacuity`, `frozen-baseline-shrink-only-ratchet`,
   `post-merge-arch-gate-adjudication`; ADR `2026-09-30-1`.
6. **Canonical sources & unification.** Use canonical templates/skills/CLI, never
   improvise or copy an older mission; chase unification, not parity; a missing
   command is a gap to file upstream; guard the terminology canon. → `DIRECTIVE_044`,
   `canonical-source-unification`, `terminology-guard`.
7. **Git & workflow discipline.** PRs only, the operator merges;
   read intent before any high-risk op; isolate PR-touching agents in a worktree;
   no version numbers in scope. → `DIRECTIVE_045`, `pr-agent-worktree-isolation`.
8. **Mission hygiene.** Reviewer and implementer are distinct roles; every addressed
   issue gets an issue-matrix row + claim + tracker comment naming the mission;
   give implementers ownership-map leeway (no-overlap is the real guard); apply
   tiered rigour. → `planning-and-tracking` styleguide,
   `reviewer-implementer-role-separation`, `ownership-map-leeway`.
9. **Red-main & release discipline.** A red mainline is an honest signal of a
   known release-blocking (P0) defect — never green-wash it (no reverting an
   honest red, no declining a bug's reproduction test). Mainline CI status is the
   authoritative release gate: **red CI == no release**. When a P0 is filed or
   accepted, land a failing reproduction test; do not spend expensive QA or manual
   testing on a red base; work red main down as top priority. Transparency over
   convenience — it's broken, we hate it, but it's the truth, so we do not hide it.
   → `red-main-release-discipline` procedure, ADR `2026-07-17-1`.

All 15 catfooding artifacts are activated (`.kittify/config.yaml`) and
directive-reachable, so each resolves in the compiled reference set
(`references.yaml`). This section states the rules; the referenced artifacts carry
the detailed procedures, examples, and anti-patterns.

### Reconciling change-scope tensions (small diff ↔ boy-scout ↔ locality)

Three activated rules each bound the size of a change from a *different* angle, and
by design they are **not fully compatible** — the tension is real and intentionally
left unresolved at the rule level, then reconciled per-change:

- **`change-apply-smallest-viable-diff`** (tactic) minimizes the *diff itself* — the
  smallest file set and smallest edit within each file that achieves the stated goal;
  stop once the goal is met.
- **`DIRECTIVE_025` Boy Scout Rule** licenses *opportunistic in-place improvement* of
  areas you already touched — fix the failing test/lint/type error surfaced there by
  default, and at planning point-cuts fold *domain-matched* debt. This pulls the change
  *larger*.
- **`DIRECTIVE_024` Locality of Change** minimizes *blast radius* — keep edits close to
  the problem, separate opportunistic cleanup from functional work, resist scope creep.

These genuinely pull in different directions, so the default pack does **not** pick a
silent winner. `RECONCILE_CHANGE_SCOPE_TENSIONS` (directive, advisory — active) is the
single place to weigh all three on a specific change, with this resolution order:

1. **Smallest-viable-diff picks the file set and edit size first** — the minimal files
   and minimal edit for the stated goal.
2. **Boy Scout Rule then governs cleanup strictly *inside* that file set** — fix
   touched-area breakage and apply proportional tidy-up, **without adding files** to the
   set chosen in step 1.
3. **Locality of Change is the brake** — it stops either rule from *growing the file
   set*. Any extension beyond the touched area must be directly connected to the goal,
   proportional, and carry a one-line rationale (a tracker reference for anything
   genuinely broad).

Record what was folded in and what was deferred, and why, in task/review context rather
than silently picking a side. The reconciler resolves the tension for a given change; it
does **not** retire, weaken, or supersede any of the three rules — all remain
independently valid and co-activatable. Note the interaction with Standing Order #2's
*tidy-first* sequencing: an opening campsite-clean is a **distinct, behavior-preserving
step that precedes** the functional change (and may legitimately open its own surfaces
for that purpose); the reconciliation order above governs the *functional* change that
follows. → `RECONCILE_CHANGE_SCOPE_TENSIONS`, `DIRECTIVE_024`, `DIRECTIVE_025`,
`change-apply-smallest-viable-diff`.

## Agent Operating Discipline

How agents and orchestrators should work so quality and context survive long missions.

- **Model discipline.** Match model strength to the task: the strongest model for hard
  judgment — sizing, fakeability, code-truth, review, architecture — and a cheaper model
  for grounded or mechanical passes. Never run high-stakes review or design on a light
  model. → `model-task-routing`.
- **Delegate to preserve context.** Use subagents for work that can run in an isolated
  context — a work package in its own worktree, a review against a fixed diff, a focused
  investigation — so the orchestrator's context stays clean. Each delegation LOADS the
  relevant doctrine profile (not merely a persona name). Compact after task pivots; do not
  combine architecture, debugging, and implementation in one long context.
  → `autonomous-operation-protocol`.
- **No full heavy-suite runs in mission work.** During implement, review,
  fold/rework, and closeout/pre-PR — by the orchestrator and every dispatched
  implementer/reviewer subagent — never run a full-directory or whole-repo
  sweep of `tests/architectural/`, an e2e/full-integration suite, a
  performance/stress/timing suite, or `make test-full`; run the targeted
  files, the specific named architectural gate files the change implicates,
  and the owning module's fast tier instead, and record commands + counts in
  the PR. CI (the module matrix, `ci-nightly`, the aggregate gate) owns the
  full/cross-cutting/nightly runs; exception only on an explicit operator
  request. This is this charter's own rule, named
  `NO_FULL_HEAVY_SUITES_IN_MISSION` (it was first stated in the internal pack,
  which core no longer loads); it reconciles with (not duplicates)
  `no-parallel-duplicate-test-runs` and `red-main-release-discipline`.

## Collaboration Strategy

How missions are executed between the operator (human-in-command) and the governed
agents working in session.

- **Dispatch a governed profile to run the mission.** The operator delegates mission
  execution to a governed orchestrator; planning and tracker work runs under
  `planner-priti` (profile LOADED, not a persona name). The orchestrator **claims** the
  mission's tickets (assign the operator + a comment naming the mission), **plans**
  (spec → plan → tasks, with an adversarial squad at each planning point-cut), and
  **runs** the implement→review loop to completion.
- **Issue branch first.** Completed mission work is opened from an
  `issue-<n>-<slug>` branch as a pull request targeting `main`, with compact history.
- **Draft PR first.** The implementer runs the required tests and self-review, then
  opens the PR as a draft; the lean modular CI and in-session reviewers (human or agent)
  own review.
- **The operator merges.** Implementers never merge. → git/workflow discipline
  (`DIRECTIVE_045`), Agent Operating Discipline above.

## Governance by Workflow Action

Quick map from workflow action to the rules that bind it (load the action's doctrine
context for the detail).

- **Specify / Plan** — reconcile-don't-duplicate (check for an existing authority before
  adding one); run an adversarial squad at each planning point-cut (advisory, never a
  gate); fold only domain-matched debt; model bounded contexts with tiered rigour; assign
  no version numbers in scope.
- **Implement** — acceptance-test-first where it gives useful feedback, and a fix's test
  shown to detect the defect through the pre-existing entry point; close defect
  classes with non-vacuous gates; use canonical sources (no improvise); keep the
  terminology canon; append the mission tracer files.
- **Review** — reviewer ≠ implementer; validate against the diff's full targeted
  test surface (every file/module the change touches, not a hand-picked subset of
  it) plus the specific named architectural gate files it implicates — never a
  full `tests/architectural/`/e2e/performance/`test-full` sweep during mission
  work (`NO_FULL_HEAVY_SUITES_IN_MISSION`, under Agent Operating Discipline); verify no duplicate authority, no
  dead code, and live evidence; apply tiered rigour; grant ownership-map
  leeway (no-overlap is the real guard).
- **Merge** — PRs only, the operator merges; isolated PR-review
  agents; post-merge full arch-gate sweep with a cross-base pre-existing check;
  issue-matrix + tracker hygiene.

## Writing, Communication & Diagramming Doctrine

Activated 2026-08-08 from the built-in writing-comms doctrine set ("The Magnificent
7", rehomed via PR #2918). These rules bind agent-authored prose, documentation, and
diagrams; the full how-to lives in each referenced artifact. Enforcement levels are
noted where they bind harder than advisory.

- **Audience-oriented writing.** Any artifact meant for a human reader must name its
  target persona *before* drafting and calibrate vocabulary, detail, and structure to
  that reader — not to the author's own familiarity. Prefer persona-specific variants
  over one artifact that serves everyone and therefore no one. Pick a reader from the
  shipped persona catalog rather than inventing one ad hoc. → `DIRECTIVE_047`
  (advisory), `writing-audience-catalog` tactic (+ audience personas:
  software-engineer, line-manager, nontech-educator, automation-agent,
  agentic-framework-core-team), `plain-language` + `professional-communications`
  styleguides.
- **Documentation structure.** Builds on the already-active common-docs doctrine
  (`DIRECTIVE_042`, `common-docs` styleguide, `common-docs-*` tactics). One document is
  exactly one Divio quadrant (Tutorial / How-To / Reference / Explanation), declared in
  frontmatter; every non-decorative image/diagram carries descriptive alt text; every
  page carries an `updated: YYYY-MM-DD` freshness date (pages without one are treated
  as stale); code is the source of truth and docs mirror *shipped* behaviour (a
  doc/code disagreement is a doc defect). → `divio-type-discipline`,
  `docs-accessibility`, `docs-freshness-sla`, `publication-authority` styleguides.
- **Diagramming.** Model and reason about architecture with the C4 model's progressive
  zoom — System Context → Container → Component → Code — so each diagram serves one
  audience at one level instead of one all-in-one picture. Draw only the levels that
  earn their keep. This composes with the already-active Mermaid and PlantUML rendering
  toolguides and the `architecture-diagram-review-checklist` tactic. → `USE_C4_MODEL_TECHNIQUES`
  (lenient-adherence), `mermaid-diagramming` + `plantuml-diagramming` toolguides.
- **Communication governance.** Cite the current canonical version of any versioned
  artifact (glossary, spec, doctrine, released document), never a cached/stale copy —
  stale analysis is confidently wrong, not merely lower-quality. A specialist agent
  opens with a short role/scope declaration so a mismatch can be caught early.
  Authentication credentials (tokens, keys, passwords, session cookies) must never be
  logged, echoed, or written into output, errors, or artifacts. → `DIRECTIVE_048`
  version-governance (**required**), `DIRECTIVE_049` agent self-introduction (advisory),
  `DIRECTIVE_050` credential-handling (**required**).
- **Supporting workflows.** Run continuous term capture/triage against the living
  glossary so terminology drift is caught early rather than in a big periodic cleanup;
  every factual claim in a research output is traceable to a named source (an unsourced
  claim is a hypothesis and must be labelled one). → `glossary-maintenance-workflow`
  procedure, `research-citation-discipline` styleguide.
- **Charter-blessed profiles.** The writing-comms specialist profiles are activated for
  governed delegation: `comms-cleo` (professional communications), `diagram-daisy`
  (diagramming), `analyst-annie` (analysis), `lexical-larry` (glossary/terminology),
  `minutes-mahad` (meeting minutes), `scribe-sally` (documentation), and
  `synthesizer-sam` (synthesis). The meeting-minutes format styleguide and pipeline
  procedure were intentionally left un-activated.

## Technical Standards

### Languages and Frameworks

**Python 3.11+** is required for all CLI and library code.

**Key dependencies:**
- **typer** - CLI framework
- **rich** - Console output
- **ruamel.yaml** - YAML parsing (frontmatter)
- **pytest** - Testing framework
- **mypy** - Type checking (strict mode)

### Testing Requirements

- **pytest** with **90%+ test coverage** for new code
- **mypy --strict** must pass (no type errors)
- **Integration tests** for CLI commands
- **Unit tests** for core logic
- **Run only the affected test packages, not the full suite, whenever the change is scoped to a known surface.** The repository's test suite has ~17,000 tests and a full run is expensive in wall-clock time and orchestrator context budget. Per-WP and per-PR validation should target the directories that bound the change (e.g., `tests/specify_cli/audit/` for an audit-detector change, `tests/specify_cli/cli/commands/test_sync*.py` for a sync surface change). The full `pytest tests/` gate is reserved for: (a) post-merge mission-level validation against the merged mission branch, (b) explicit cross-cutting changes that touch shared infrastructure, and (c) release-candidate verification. Each WP must declare its targeted test surface in the WP prompt's validation section so reviewers can confirm scope. This applies with particular force to the computationally heavy suites (architectural, e2e, performance/stress/timing) — see `NO_FULL_HEAVY_SUITES_IN_MISSION`.

### Performance and Scale

- CLI operations must complete in **< 2 seconds** for typical projects
- Dashboard must support **100+ work packages** without lag
- Git operations should be efficient (no unnecessary clones/checkouts)

### Deployment and Constraints

- **Cross-platform:** Linux, macOS, Windows 10+
- **Python 3.11+** (no legacy Python 2 support)
- **Git required** (all worktree features depend on Git)
- **Verifiable release artifacts** via automated release workflow: every release is identifiable,
  accessible, verifiable (checksums) and consumable with standard Python tooling. The current
  provider is an operational choice (ADR [`2026-12-15-1`](../../docs/adr/4.x/2026-12-15-1-distribution-moves-from-pypi-to-github-releases.md)), not a charter constraint.

---

## Architecture: Shared Package Boundaries

### External Contract Packages

`spec-kitty-events` is a true external package dependency of the Spec Kitty CLI (the tracker integration and its `spec-kitty-tracker` dependency were retired, ADR `2026-12-17-1`). Treat it like a normal third-party Python library with Spec Kitty-owned governance:

- Consume released artifacts from the package's supported distribution channel through the normal dependency graph.
- Do not vendor its source into the CLI package.
- Do not commit path dependencies, editable installs, or moving branch refs for production or release builds.
- Use SemVer-compatible dependency ranges in library/package metadata where compatibility allows; keep exact artifact resolution in lockfiles and release records.
- Validate cross-repo behavior with consumer tests and compatibility fixtures rather than forcing every sibling package to release in lockstep.

`spec-kitty-events` owns event envelopes, payload schemas, committed fixtures, replay helpers, and event compatibility rules.

**Events services (2026-10-29, ADR `2026-10-29-1`).** `spec-kitty-events` also owns the events
domain's Java services: the Mission Status Read API, the Mission Write API / event-log write
core, the shared `domain-model` and `event-log` libraries, and the `mission-status` and
`mission-write` contracts. It releases them on a separate `service-vX.Y.Z` line (per-OS GraalVM
native binaries, a JVM jar, contract bundles and conformance fixtures, each with a sha256). Core
consumes `spec-kitty-events` as two artifact kinds:

- **the Python package**, a SemVer range plus `uv.lock`, unchanged;
- **the pinned service build**, which core pins with one lockfile per service
  (`pins/<service>.source.yaml`: tag, commit and per-asset sha256), bumped only through
  `spec-kitty service vendor`. The mechanism is built (#6590). The read-service pin is vendored:
  `pins/read-service.source.yaml`, first `service-v0.1.0-rc.1` (#6915), now
  `open-kitty/spec-kitty-events` `service-v0.1.0-rc.5` (#6986, #8319).

The `spec-kitty-cli` wheel stays pure: it ships the pins, never a service binary (the
`spec-kitty-services` companion wheel is retired, ADR `2026-10-29-1` Amendment 2026-12-19). The CLI fetches the host binary on
first need, executes it only when its digest matches the pin, and fails closed with a named code
and remedy when it cannot. There is no Python fallback writer. The read service is pinned for CI
conformance only, and the CLI never launches it. `make dev-setup` fetches the pinned extras only,
CI jobs fetch through the `sync-services` action, and `release.yml` verifies the service pins
before it builds. The client side stays in core: the EventBridge port,
`write_service_protocol`, the launcher, `kernel.locks`, and the Python oracle tests. Core's copies
are removed (#6915): `services/`, the `contracts/` modules and tools (the five handoff fixtures
`contracts/fixtures/fixture_0*.json` remain), and the `mission-status-api.yml`, `contracts.yml`
and `contracts-release.yml` workflows. The ADR D-9 freeze gate went with them;
`tests/architectural/test_events_cutover_absent.py` keeps them absent. Java work on these modules
is done in `spec-kitty-events`. `docs/architecture/event-ledger-writers-and-readers.md` stays frozen
in core; corrections to it are made in `spec-kitty-events` (ADR `2026-10-29-1` D-1). Still pending: the write-service pin (it waits for a
`spec-kitty-events` release carrying `command-cli`), the charter-service pin, and binding the
EventBridge to the launcher (#6195).

**Charter (direction; successor-architecture work, not a Legacy 4.0.0 gate — see Release Versioning).** The charter is **not** a third
external contract package, and nothing Python moves to `spec-kitty-charter`. The Python
charter stays in core until it is retired: the offering's reads cut over to the
`spec-kitty-charter` service through `charter.offering.api` (core's frozen seam), and the
Python offering is replaced in place, not extracted; `charter.activation` stays in core, and
its switch to the charter surface is successor-architecture work, not a Legacy 4.0.0 gate
(update note 2026-12-10, which supersedes the 2026-11-25 "4.0 deliverable" wording): after the
charter contract's 1.0.0 remote cutover the charter service is authoritative for activation and
the activation ledger is its mapped local copy (ADR `2026-10-16-1`, Amendments 2026-10-19 and
2026-10-20). The frozen seam plus a green conformance corpus (epic #6099, re-scoped) is likewise
successor-architecture work after 4.0.0; the move of the
`specify_cli → charter` imports onto the seam is done (#645, closed via #6188). ADR
`2026-10-03-1` (Amendment 2026-10-19) governs the seam routing. ADR `2026-10-12-2` (extraction
to its own repository) is **Superseded** by `spec-kitty-charter` ADR-0008 and ADR-0010.
`charter` stays an in-tree layer of the enforced chain
(`kernel <- charter <- {glossary, runtime, mission_runtime} <- specify_cli`); **no gate, layer
rule or `pyproject.toml` package set changes for it.**

### Internal Runtime Boundary

Mission runtime behavior is CLI-owned implementation code, not an external shared dependency for the CLI release path.

- Runtime code used by `spec-kitty next` and mission execution should live inside this repository.
- CLI runtime code may consume `spec-kitty-events` as an external package contract where needed.
- The CLI must not require the standalone `spec-kitty-runtime` PyPI package at runtime.
- Do not add release gates that require publishing `spec-kitty-runtime` before the CLI can ship.
- If SaaS needs analogous mission execution behavior, establish an explicit SaaS-owned boundary or a new shared contract through a reviewed issue before reintroducing a shared runtime package.

### Doctrine Pack Tiers: `built-in` (consumer) vs `internal` (in-house)

Doctrine packs are tiered by audience, and the boundary is binding (ADR
[`2026-08-16-3`](../../docs/adr/3.x/2026-08-16-3-spec-kitty-internal-is-a-public-org-pack-not-force-shipped.md);
explainer `packs/internal/README.md` in `spec-kitty-open-packs`):

- **`packs/built-in/` is public product doctrine** shipped to every consumer in
  the CLI wheel (single-rooted, resolved by a kernel ancestor-walk). Only
  doctrine that should govern *every downstream Spec Kitty user* belongs here.
- **`internal` is the org-tier maintainer pack** — how *we* (the Spec Kitty
  core team) land PRs, triage the tracker, calibrate P0/escalation, keep main
  honest, run our own glossary. Its source is `spec-kitty-open-packs`
  (`packs/internal`). Core no longer pins, fetches or loads it (#8331,
  operator decision 2026-12-17): this repository holds no
  `packs/internal.source.yaml`, `make sync-packs` does not fetch it, and
  `.kittify/config.yaml` registers no org pack. It **must never ship**:
  `pyproject.toml` narrows the wheel/sdist `packs` include to `packs/built-in/`,
  guarded by `tests/cross_cutting/packaging/test_packaging_safety.py`, which also
  checks that nothing under `packs/internal/` ships.

**Source home: `spec-kitty-open-packs`.** The *source* of both packs is the
`spec-kitty-open-packs` repository (`packs/built-in`, `packs/internal`). Core pins only the
built-in pack, by commit in the lockfile `packs/built-in.source.yaml`, and `make sync-packs`
fetches, digest-verifies and places that tree instead of committing it (#6451, ADR
`2026-08-16-2` Amendment 2026-10-19; consumer-side runtime fetch stays deferred, #3022).
Built-in content stays present, byte-identical, in every consumer install, and
`packs/internal/` stays excluded from the wheel/sdist. This is **not** a reversal of ADR
`2026-08-16-3` (internal is a public org pack, not force-shipped).

**Rule of placement.** Before adding doctrine to a pack, ask *"does this govern
consumers, or only how the core team works?"* Product behavior → `built-in`;
in-house / maintainer / dogfooding guidance → `internal`. Do **not** put
maintainer-only doctrine in `built-in` — it would be force-shipped to every
consumer. The two packs also differ in shape: `internal/` uses a single
`drg/fragment.yaml` (not sharded `*.graph.yaml`) plus an `org-charter.yaml`.
Editing either pack trips the pack-manifest regen gate — run
`spec-kitty charter pack regenerate-graph` after the edit.

### Development Workflow Requirements

For external package contract changes:

1. Change the owning package repository first.
2. Publish or prepare a versioned package artifact with compatibility notes.
3. Update CLI dependency constraints or lockfiles to consume that artifact.
4. Run CLI consumer tests that cover the changed contract.
5. Do not merge temporary path, git, branch, or editable-install overrides.

---

## Architecture: Branch and Release Strategy

### Current Branch Strategy (4.x)

**Active development** happens on `main`. The current line is **4.x**: the 4.0.0 cycle is at
release-candidate stage; the release line from rc9 to 4.0.0 is the **Legacy** closure (see Release Versioning below). The cycle's intent is declared in
[`docs/changelog/4.0.0.md`](../../docs/changelog/4.0.0.md) and executed against the
[4.0.0 milestone roadmap](../../docs/plans/4-0-0-milestone-roadmap.md); work deferred past
4.0.0 goes to the **CLI 4.x stable** milestone.

**Branch layout:**
- **`main`** — Active development. All new features, bug fixes, and releases target `main`.
- **`remotes/origin/1.x-maintenance`** — Historical. The 1.x local-only CLI is in maintenance mode. Only security and critical bug fixes are accepted.

The former `2.x` branch was merged into `main` when the SaaS transformation reached maturity. There is no separate `2.x` branch.

### Release Versioning

- **4.x** — Current active line: governed delivery from agreed intent to a verified result. **4.0.0 GA ships "done when done" — it is not date-gated.** Release candidates keep shipping to early adopters off `main` in the meantime, and red-CI-no-release (Standing Order #9) still holds per release candidate. **The Legacy line (rc9 → 4.0.0) gates on two things only:** (a) **local CLI integrity** — the CLI never reports success while it loses, overwrites or strands local work; and (b) **the release-process controls** — red-CI-no-release (Standing Order #9), the required checks, and the owner-and-controller-executed publication steps of `RELEASE_CHECKLIST.md`. **Nothing that requires integrating the Charter service or the Events services into Legacy gates 4.0.0.** The service legs that the October direction added to the GA gate — the charter seam (`charter.offering.api` frozen with a green conformance corpus against the `spec-kitty-charter` service, epic #6099, and the activation switch to the charter surface) and the mission-status API backend (ADR `2026-10-01-2`) — are **successor-architecture work**: they continue after 4.0.0 and are not built into Legacy merely to satisfy those earlier criteria. Work already landed stays (the `specify_cli → charter` import move onto the seam, #645 via #6188; the pinned read service for CI conformance, #6915). The remaining open-core structural finish continues on 4.x after GA. Team Kitty is re-framed as **"Multiplayer Mode"**, the **consumer** side of that open-core producer API (UI/multiplayer surfaces consume it across its public contract); the standing "do not build toward Team Kitty" rule is **scoped-lifted** for (i) consumer-side UI/multiplayer built on the Mission Status Read API and (ii) the event-dispatch / produce-drain adapter seam (`status/adapters.py`), while everything else hosted (zeitgeist auth, the hosted backend, the SaaS surface) stays frozen unless the operator asks (ADR `2026-10-06-1`, Amendment 2026-10-12). The hosted CLI entries, their clients and the drain posture were removed from open-core in #6164 (code preserved in `spec-kitty/event-router`); nothing hosted ships. The sync transport was retired in August 2026.
- **3.x** — Closed. The last release was **3.2.7** (2026-09-10). The planned 3.3.x cycle was retired on 2026-08-23 without shipping; its open work was re-triaged into 4.0.0 or CLI 4.x stable. Documents scoped to 3.2.x/3.3.x are historical records.
- **1.x** — Historical maintenance branch. YAML activity logs, local-only operation, no spec-kitty-events dependency.

### Development Principles

- All new features target `main`
- Breaking changes are allowed during pre-release alpha/beta cycles
- The `spec-kitty agent mission branch-context --json` command resolves the deterministic branch contract for any mission
- Do not hardcode branch names in templates or scaffolding; use the resolved branch context

### Programme PR Workflow

**All changes must land on `main` through a pull request. Direct pushes to `main` are never allowed — not for mission merges, hotfixes, doc updates, or any other reason.**

GitHub enforces it: the `main` rulesets require a pull request, forbid force-pushes and
deletion, require linear history and resolved review threads, and require three status
checks (`Clean install verification`, `router gate`, `CI Modules gate`). They require no
approving review count; the operator merges. The PR shape is
[`.github/PULL_REQUEST_TEMPLATE.md`](../../.github/PULL_REQUEST_TEMPLATE.md) and the landing
steps are in [PR landing](../../docs/development/how-to/pr-landing.md).

### Agent Push Authorization (binding)

Agents are **not allowed** to push directly to `origin/main` under any circumstances. This includes `spec-kitty consolidate`.

**Required workflow for mission merges:**
1. Run `spec-kitty consolidate` locally — this merges lane branches into local `main`.
2. Create the ticket branch: `git checkout -b issue-<n>-<slug>`
3. Push it: `git push origin issue-<n>-<slug>`
4. Open a PR targeting `main`: `gh pr create --title "..." --body "..."`
5. Do **not** merge it; the operator owns that step.

**Required workflow for all other changes (hotfixes, docs, config):**
1. Start work on a named branch, never on `main` directly.
2. Push the branch and open a PR.
3. Never push `main` directly.

**When `safe_commit` refuses on a locally guarded branch, agents must:**
1. Use the mission lane branch/worktree as intended by the workflow.
2. If planning artifacts need to land on `main`, create an `issue-<n>-<slug>` branch instead of bypassing the guard.
3. Never silently work around the guard with raw git commands or `SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS=1`.

### Historical Context

The 1.x/2.x branch split was originally documented in [ADR-12: Two-Branch Strategy for SaaS Transformation](../../docs/adr/2.x/2026-01-27-12-two-branch-strategy-for-saas-transformation.md). That strategy served its purpose during the SaaS transformation and is now superseded by single-branch development on `main`.

---

## Code Quality

### Pull Request Requirements

- Use the exact PR body sections of `.github/PULL_REQUEST_TEMPLATE.md`.
- Run the tests the repository's test policy requires (`AGENTS.md`, "Test policy") and open
  complete work as a draft PR.
- Implementers never merge; the lean modular CI and in-session reviewers (human or
  agent) own review, and the operator merges.

**Readable and consistent PRs are binding** (directive `046-readable-consistent-prs`, active). Every mission branch / PR an agent hands the operator must be:

- **Linear** — rebased onto the current upstream base and compacted into a small set of logically-sliced commits (rebase over merge; a non-reordering, behaviour-preserving snapshot chain per the `clean-linear-commit-history` tactic, never an interactive reorder).
- **Consistent / complete** — the intended scope is finished; only genuinely high-effort / mission-sized work is deferred, and only as a tracked follow-up with a rationale.
- **Independently reviewed** — the aggregate diff has had an independent review before, or in parallel to, opening the draft PR, with real findings folded in while it is still a draft; an adversarial review squad is the recommended mechanism (not a mandated gate). The review is proportionate to the risk of the change. A review described as independent states its actual independence: who or what reviewed, and what context, instructions and model it shared with the implementer; a delegated review (for example a subagent of the implementing session) is not called independent without that statement (Purpose before proxy).

The standing close-out sequence that produces such a PR — accept → resolve issue verdicts → aggregate review squad → local merge → compact history → rebase onto upstream → draft PR + pre-merge squad → hand off — is captured as the `mission-wrap-up-sequence` procedure (active). The operator, not the agent, performs the mainline merge (`045-prs-only-and-read-intent`).

### Code Review Checklist

- Tests added for new functionality
- Type annotations present (mypy --strict passes)
- Docstrings for public APIs
- No security issues (credentials, secrets handling)
- Breaking changes documented in CHANGELOG.md

### Quality Gates

- Required pytest surface passes (targeted packages for scoped changes; full suite only for the cases named in Testing Requirements)
- Type checking passes (mypy --strict)
- No regressions in existing functionality
- Documentation updated (README, CLI help text)

### Documentation Standards

- **CLI commands:** Help text must be clear and include examples
- **Public APIs:** Docstrings with parameter types and return values
- **Breaking changes:** Update migration guide in docs/
- **Architecture decisions:** Capture in ADRs (architecture/decisions/)

### Branch-Intent Terminology Governance

- Use **`repository root checkout`** for the non-worktree checkout where planning commands run.
- Use **`current branch`**, **`target branch`**, **`planning_base_branch`**, and **`merge_target_branch`** for branch semantics.
- Do **not** use **`main repository`**, **`main repo`**, or **`main repository root`** in user-facing docs or prompts.
- Do **not** use **`main`** as a generic default branch name. Only use `main` when the actual branch is `main`.
- When a document needs to talk about location and branch in the same sentence, name both explicitly instead of implying one from the other.

### Identifier Safety Rules

1. Database names, lane identifiers, and other storage-facing slugs generated from user, branch, lane, mission, or tracker input must remain ASCII-only and deterministic. Sanitizers must use an explicit ASCII allowlist such as `[A-Za-z0-9_]` or opt Python regular expressions into ASCII semantics with `re.ASCII`; do not rely on default Unicode `\w` or `\W` behavior for database-safe identifiers.
2. Any change to identifier normalization or slug sanitization must include regression coverage for non-ASCII input, including at least one accented Latin example and one case that proves the produced storage identifier is `.isascii()`.

---

## User Customization Preservation

### Ownership Boundaries for Mutating Flows

- This section governs **Spec Kitty development itself**. It is a maintainer rule for the Spec Kitty codebase and release process; it is not a substitute for end-user project charters, which users generate for their own repositories.
- Package-owned mutation flows (`init`, `upgrade`, install/remove/sync commands, shipped-asset refresh, and migrations) must treat user-authored custom commands, custom skills, and project overrides as **user-owned assets** by default.
- No mutating flow may overwrite, delete, rename, or chmod a user-owned customization unless the exact path is explicitly package-managed or manifest-tracked.
- Name-based heuristics alone are not sufficient proof of package ownership. Historical broad matching of `spec-kitty.*` command names has created a real risk of clobbering user-authored slash commands that were never shipped by Spec Kitty.
- When package-managed files share a directory with user-authored files, cleanup and migration logic must scope destructive changes only to known package-owned paths and leave unknown or third-party files untouched.
- If ownership cannot be proven from manifest data or an explicit managed-path contract, the safe behavior is to preserve the file and emit a warning instead of deleting or rewriting it.

### Proof Trail

- `src/specify_cli/runtime/merge.py` already encodes the intended ownership model for runtime assets: package-managed paths may be refreshed, while user-owned data must be preserved.
- `src/specify_cli/skills/command_installer.py` already codifies the same boundary for shared skills roots: third-party paths under `.agents/skills/` are never touched unless they are manifest-owned.
- `src/specify_cli/upgrade/migrations/m_3_1_2_globalize_commands.py` is the motivating hazard: broad `spec-kitty.*` filename matching can incorrectly classify user-authored custom slash commands as shipped assets and remove them.
- Any future migration, installer, or cleanup path that mutates user-visible command or skill directories must document its ownership proof and show why it cannot hit custom user files.

---

## Local Docker Development Governance (`spec-kitty-saas`)

The SaaS repository serves the hosted Team Kitty product, which is no longer actively
supported. This section binds only work the operator explicitly requests there. When such
work touches the SaaS repository, all contributors and agents must use a two-mode Docker workflow:

1. **`dev-live` mode** for active implementation loops
- Live code volumes
- Django autoreload
- Vite dev server
- Primary commands: `make docker-app-up-live`, `make docker-app-down-live`

2. **`prod-like` mode** for pre-merge and pre-deploy validation
- Image-based parity stack
- Primary commands: `make docker-app-up`, `make docker-auth-check`, `make docker-app-down`

Mandatory gate:
- A `prod-like` authenticated preflight must pass before considering SaaS integration work complete.

Operational reference:
- `spec-kitty-saas/docs/docker-development-modes.md` (sibling SaaS repo checkout)

---

## Central CLI-SaaS API Contract

- Hosted backend work (zeitgeist auth, the hosted backend, the SaaS surface) stays frozen unless the operator asks (ADR `2026-10-06-1`, Amendment 2026-10-12); consumer-side work on the Mission Status Read API is not hosted work. Any change that alters the hosted wire surface must still update the contract below.
- The published current-state CLI↔SaaS contract lives at `../spec-kitty-saas/contracts/cli-saas-current-api.yaml`.
- Any CLI change that alters hosted routes, request/response bodies, auth headers, websocket behavior, sync payloads, or tracker control-plane semantics must update that contract in the same change.
- ADRs, PRDs, and roadmap notes may describe future APIs, but the authoritative reference for what the CLI actually speaks to SaaS today is that contract file.

---

## Tracker Ticket Assignment Rule

1. When an agent starts implementing work from a tracker-backed issue for this repository, the agent must assign that ticket to the Human-in-Charge (HiC) before or as part of beginning the implementation. For Spec Kitty today, GitHub issues are the active tracker case and must follow this rule.

## Pre-existing Failure Reporting Rule

1. When an agent encounters pre-existing test failures while working in this repository, the agent MUST open a GitHub issue reporting them before treating those failures as accepted baseline context or continuing past them. The issue must include the command run, the relevant failure summary, and why the agent believes the failures are pre-existing rather than introduced by its current change.

---

## Governance

### Amendment Process

Any maintainer can propose amendments via pull request. Changes are discussed and merged following standard PR review process.

**For major architectural changes:**
1. Write ADR (Architecture Decision Record)
2. Open PR with ADR + implementation
3. Discuss trade-offs and alternatives
4. Merge after review

### Compliance Validation

Code reviewers validate compliance during PR review. Charter violations should be flagged and addressed before merge.

### Exception Handling

Exceptions discussed case-by-case. Strong justification required.

**If exceptions become common:** Update charter instead of creating more exceptions.

---

## Attribution

**Spec Kitty** derives from GitHub's [Spec Kit](https://github.com/github/spec-kit). As the Spec Kit MIT license requires, `LICENSE` keeps GitHub's original copyright notice (`Copyright GitHub, Inc.`) next to Spec Kitty, Inc.'s, and both notices ship with every copy, including the wheel.

**License:** MIT for Spec Kitty's own code. See [`LICENSE`](../../LICENSE). Third-party components bundled in this repository (HumanLayer's `show-me` skill, MIT) keep their own terms; see [`NOTICE`](../../NOTICE).

---

## Terminology Canon (Mission vs Feature)

- Canonical product term is **Mission** (plural: **Missions**).
- `Feature` / `Features` are prohibited in canonical, operator, and user-facing language for active systems.
- Hard-break policy: do not introduce or preserve `feature*` aliases (API/query params, routes, fields, flags, env vars, command names, or docs) when the domain object is a Mission.
- Use `Mission` / `Missions` as the only canonical term in active codepaths and interfaces.
- Historical archived artifacts may retain legacy wording only as immutable snapshots and must be explicitly marked legacy.

### Regression Vigilance (2026-04-06)

The `--feature` → `--mission` rename has been a persistent source of regressions. Mission 065 swept ~45 user-facing references, but the pattern keeps recurring because:
1. New code copies from old code that still uses `feature` as variable names (the internal Python parameter name is `feature` even when the CLI flag is `--mission`)
2. Error messages and guidance strings are written ad-hoc without checking the canon
3. Subagent-implemented code may not see this charter

**Hyper-vigilance rules:**
- Every PR that adds a new `typer.Option` or `argparse.add_argument` for a mission slug MUST use `--mission` as the primary name. `--feature` is only acceptable as a hidden secondary alias.
- Every PR that adds an error message mentioning a CLI flag MUST reference `--mission`, not `--feature`.
- Every PR that adds a command example in templates or docstrings MUST use `--mission`.
- Code reviewers MUST grep for `--feature` in new/changed lines and reject any non-alias usage.
- The upstream contract at `src/specify_cli/core/upstream_contract.json` lists `--feature` as a **forbidden CLI flag** for new code. This is authoritative.

---

## Charter Resolution Hints

These declarations are mirrored in `charter.yaml`, which the action-scoped governance resolver
reads (surfaced via `spec-kitty charter context`, per FR-007 / FR-008 of mission
`wp-prompt-governance-payload-01KRR8HS`), so that `spec-kitty charter context --action <name>`
does not need to fall back to runtime defaults. Keep this block up to date as the project adopts new
template sets, tools, or authority directories.

```yaml
template_set: software-dev-default
available_tools: [git, spec-kitty, pytest, mypy, ruff]
authority_paths:
  # Common Docs fold complete: legacy homes dropped, canonical new homes only
  # (matches charter.yaml/governance.yaml).
  - docs/context/             # canonical terminology (FR-009)
  - docs/adr/3.x/             # architectural decisions through the early 4.0.0 cycle
  - docs/adr/4.x/             # canonical architectural decisions (new ADRs land here)
```

---

## Allowlist Policy (binding; formerly "Burn-down Policy", HiC §5a.2 / C-004)

(a) An architectural allowlist is held by its own gate: a site that is not on the
list fails. A gate that also fails on an entry that no longer matches anything
keeps that check; this policy adds none. No separate size cap and no central
baseline file governs a list.

(b) An allowlist entry is debt (ADR `2026-09-30-1`): it names an owner and the
condition under which it ends. It carries a date only where someone will act on
that date. A gate with no allowlist remains the preferred closing state.

(c) This policy sets no shrink quota, no drain date and no "target 0 by a
release" commitment. A list ends when the ending conditions of its entries are met.

(Amended 2026-12-13, operator ruling "Amend and retire". The former policy
required a baseline in `tests/architectural/_baselines.yaml` for every mutable
allowlist, a tracker issue and a drain date for every baseline entry, a Cat-7
quota of two entries per major release and "target 0 by 4.0" for two lists.)

---

## `__all__` Declaration Convention (binding per C-007)

Every module under `src/charter/` and `src/kernel/` MUST declare `__all__`.
The symbol-level dead-code gate (`tests/architectural/test_no_dead_symbols.py`)
walks `__all__` and asserts every name has at least one caller in `src/`.

Future expansion to other subpackages is a per-mission scope decision.

---

## ATDD-First Discipline (binding per C-011)

Every implementation work package delivers acceptance tests that pin the
user-observable behaviour it delivers, and those tests must be able to detect
its absence: they fail on the WP's `planning_base_branch` sources and pass on
the WP's final commit. The reviewer verifies that red→green, by running the
tests against the base sources.

Write the acceptance test first where that gives useful feedback, design
discovery or defect reproduction; for a bug fix it usually does. A separate,
earlier test commit is not required, and one is never manufactured after the
fact to look test-first. Report the actual development sequence and evidence
in the WP and the PR. (Amended 2026-12-08 under the "Purpose before proxy"
directive, operator ruling: the directive wins over the former
separate-red-first-commit rule.)

This mirrors Mission B's executable-contract pattern (the 7-file ATDD spec
at `bd95f1f5` was the canonical contract).
