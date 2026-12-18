# Squad findings and dispositions

Three squads ran under `procedure:adversarial-squad-deployment` on 2026-12-18. The orchestrating session started and briefed each delegate, so the delegates are not independent of it or of each other. Each delegate loaded its own profile with `spec-kitty agent profile show` and `spec-kitty charter context`.

Dispositions follow the procedure's contract:
- **accepted**: the artefact changed accordingly;
- **changed**: the concern is resolved another way;
- **deferred**: deferred with a rationale.

"First-hand" marks claims the orchestrating session checked itself.

## 1. Post-spec squad, on the first version of the spec

Lenses:
- `reviewer-renata`: non-vacuity;
- `analyst-annie`: duplicated authority and contradiction;
- `architect-alphonso`: scope boundary.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | The definition of incumbent governance covers every `init`-ed project, because `init` seeds `activation.yaml` | Reviewer, architect | **accepted**. Checked first-hand (a fresh `init` writes `activation.yaml` with only `mission_type_activations`). The spec now keys on *authored* governance (Domain Language, FR-008, US4 scenario 2) |
| 2 | FR-004 did not say whether an explicit `on_unavailable: refuse` still refuses next/implement/review; the create half was already true | Reviewer, analyst | **accepted**. FR-017 says an explicit `refuse` is honoured and only the default changes |
| 3 | FR-012 duplicated the existing floor authority (`upgrade/floor.py`) | Analyst | **changed**. The Operator replaced the floor raise with one consolidated migration and the floor stays at 3.2.7 (FR-006). Checked first-hand |
| 4 | FR-011's tombstone was a second retirement mechanism beside supersession | Analyst | **changed**. There is no tombstone. The ledger's existing `retired_records` keeps the history (FR-007, a ratchet). Checked first-hand (`upgrade/ledger.py:509`) |
| 5 | FR-008 would refuse substeps and on-demand steps, which #8334 and every Open Packs Mission Type carry | Architect, analyst, reviewer | **accepted**. FR-013 distinguishes carried fields from refused ones. Every current Open Packs type must load (US7). Checked first-hand (5 of 6 Open Packs types author `substeps`; none authors a lifecycle key) |
| 6 | FR-009's "produces code" has no field in the packs contract | Architect | **deferred**. FR-014 reads capabilities from the definition with a documented default. If a field the contract does not yet define is needed, the plan names it as a request to Open Packs and Charter |
| 7 | FR-013 as written would make Core the author of software-dev step guidance | Architect | **accepted**. FR-011: Core shells, with step guidance from the recorded definition |
| 8 | SC-001 was mostly already met by four of six operations | Reviewer | **changed**. The success criteria were rewritten for the deletion-first scope |
| 9 | Absence probes need a sentinel; the production entry point is needed for dispatch | Reviewer | **accepted** for planning. FR-015's control is `dispatch --help` with the engine blocked, which fails on the base revision (checked first-hand). The plan adds sentinel fixtures |
| 10 | The migration test must use the production registry, and an unapplied retired migration must not be silently skipped | Reviewer | **accepted**. FR-006 and SC-003 use real upgrade fixtures at 3.2.7, rc8 and rc9 |
| 11 | "Count falls" was vacuous | Reviewer | **changed**. NFR-001 and SC-001 now require zero references |
| 12 | NFR-001's byte-identical baseline was undefined | Reviewer | **changed**. That NFR is gone, because the deletion-first scope changes ungoverned behaviour by design |
| 13 | The 3 s bound is vacuous while the client is missing | Reviewer | **deferred** to plan. A hanging test double at the consult seam |
| 14 | "Residue" was used bare | Analyst | **accepted**. The text now says "leftover state" |
| 15 | G-12 (loud failures) had no requirement | Analyst | **changed**. Scope conflict goes with the engine; config integrity was kept by #8317 |
| 16 | Split FR-013/014 into a sibling Mission | Architect | **changed** by the correction. One deletion Mission; the plan decomposes it |
| 17 | NFR-003 must extend existing code owners | Analyst | **accepted**. NFR-003 rewritten |

## 2. Correction squad, on the A→E sequence after the Operator's correction

Lenses:
- `implementer-ivan`: demolition-first;
- `reviewer-renata`: opposed, defending each prerequisite with the consumer guarantee it protects;
- `architect-alphonso`: vertical slices after deletion.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | #8316's reader already loads Open Packs software-dev, research, qa and documentation, so the adapter gap that delayed deletion is closed | Demolition | **accepted**. FR-003 and FR-004 |
| 2 | CLI start-up fails without charter through about 24 import sites; the change set is about 90 files, shallow | Demolition | **accepted** as sizing for the plan. `dispatch --help` with charter blocked was checked first-hand |
| 3 | No #74 prerequisite has to land before the deletion. Nine guarantees ship with it; the rest fall or follow | Opposed | **accepted**. The spec has no phase before the deletion |
| 4 | Leaks 1 and 3, A2, A4, G-4 and scope conflict become moot when the incumbent is deleted | Opposed, demolition | **accepted**. Removed from scope |
| 5 | New guarantee: in-flight Missions across upgrade | Opposed, demolition | **accepted**. US5, FR-009, FR-010, following the Operator's answer |
| 6 | G-7: the gate binding resolves through the DRG | Opposed, demolition | **accepted**. Checked first-hand: the only binding is `in_progress->for_review → spec-kitty-pre-review` in the review step contract, which Open Packs authors as a lifecycle guard. FR-016 moves it to Core's configured lifecycle (R-1) |
| 7 | Raise the floor to rc9 and delete the migrations | Opposed, demolition, architect | **changed** by the Operator: one consolidated migration, floor stays at 3.2.7 (FR-006) |
| 8 | Utilities must move in the same change | Demolition, architect | **accepted** for planning. Repository-root resolution and encoding recovery already moved (`87e2ae84`, `8f0c79d0`, checked first-hand); `hasher`, constants and `invocation_context` remain |
| 9 | Retained slice shrinks to about 1,100 lines | Demolition | **accepted** as a planning input, not verified per call site |
| 10 | No `documentation` Mission Type exists | Architect | **rejected** after a first-hand check: `writing/missions/documentation` exists in Open Packs |
| 11 | #8334 survives the cut unchanged; nothing in it becomes redundant | Architect | **accepted**. C-002 |
| 12 | Open Packs software-dev substeps name `spec-kitty charter context` | Architect | **accepted**. FR-012 keeps a thin guidance command (BDtH D-8) |
| 13 | `floor.py`'s ledger-shortfall premise needs re-qualification | Architect | **deferred** to plan. It is still relevant with the floor at 3.2.7 |
| 14 | Things that end with the deletion: interview, doctor charter-packs, activation commands, org floors, project packs, profile projection, routing, SPDD, glossary bridge | Architect | **accepted** as stated losses for the release notes. Retrospective policy is process and needs a plan decision |

## 3. Installer squad, on the Operator's answer about Mission Type provisioning

Lenses:
- `architect-alphonso`: domain fit;
- `researcher-robbie`: Charter facts;
- `reviewer-renata`: opposed.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | The CLI must not carry or default packs (ADR-0007 §1, §5) | All three | **accepted**. C-004, C-007 |
| 2 | Default registration of the foundation pack is the Spec Kitty aggregator's (product composition), not the Charter service's | Architect, opposed | **accepted**. Checked first-hand: Wayfinder candidate-realisations, "The intended product composition", Decided. C-007. Put to the Operator as a qualification |
| 3 | Charter ships no installer and no seeding today; built-in packs are placed by hand; no Mission Type is in force on a fresh activation | Researcher | **accepted** as fact. Provisioning is outside this Mission |
| 4 | "Latest" should be latest at install, pinned, with later moves reported | Architect, opposed | **deferred**. This belongs to the aggregator and Charter, and is recorded in Wayfinder #74 |
| 5 | The ungoverned path still needs an explicit supply aid with no default | Architect, opposed | **accepted**. FR-004, FR-005 |
| 6 | Registering is not establishing; a preset is adopted explicitly | Architect, researcher | **accepted** as context. Not Core's to do |
| 7 | "Foundation + software" collapses to foundation | Architect | **accepted** (`foundation/missions/software-dev`) |

## 4. Post-spec squad, on the deletion-first spec

Lenses:
- `reviewer-renata`: non-vacuity;
- `analyst-annie`: contradiction and duplicated authority;
- `architect-alphonso`: scope and boundary.

The briefs were reference-directed, and each delegate listed the sources it read.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | "In-flight" covers every finished Mission: 0 of 867 here have a recorded definition | Reviewer, architect | **accepted**. Checked first-hand. Redefined as unfinished with no recorded definition (Domain Language, FR-009, SC-006), with a finished-only control |
| 2 | The import-boundary check passes if the package is renamed; C-004 has no test | Reviewer | **accepted**. FR-001 and NFR-001 now check by capability: command-tree diff, symbol census, and same output with incumbent material present |
| 3 | The post-migration state is undefined; a stamp-only migration would pass | Reviewer, analyst | **accepted**. FR-006 and US3 add per-fixture before/after assertions, a 3.2.7 fixture lacking records, and "never rewrites authored governance" |
| 4 | The authored-governance detector could key on one marker; "seeded" is undefined | Reviewer | **accepted**. One marker per class, seeded meaning byte-equal to the released `init` output, and the refused commands listed (FR-008). Checked first-hand: this repo's `activation.yaml` holds explicit selections |
| 5 | The migration count of 7 is wrong; others break through shared modules or read the retired pack | Architect, analyst | **accepted**. Checked first-hand (at least 5 more through `_retired_activation`, `command_installer`, `charter_pack_paths`, `pack_tiers`). FR-006 now uses a scope rule, and the plan runs the census |
| 6 | A mandatory migration that rewrites dead state is compensating machinery | Architect | **accepted**. FR-006 carries only needed effects, and "no migration" is a valid outcome |
| 7 | The ring is undefined, and Core's own skills and templates would be deleted | Architect | **accepted**. FR-018 moves Core assets and utilities; FR-001 cites proposal §2.1/§2.2/§2.4 as the inventory |
| 8 | Retiring migrations above the floor needs an amendment to the ledger ADR and the manifest rules | Analyst | **accepted**. FR-019 |
| 9 | The FR-014 default either drops `software-dev`'s code gates or gates research; Core inventing fields is an ownership leak | Analyst, architect | **accepted**. FR-014 derives "code-producing" from the declared steps that iterate work packages, with no table and no default. Checked first-hand: no Open Packs type declares `code_producing` |
| 10 | FR-016 is a ratchet, entrenches the allocation and conflicts with C-005 | Reviewer, architect, analyst | **accepted**. Relabelled [ratchet], one interim constant, removed by R-1, scope "every type as today", a second-type fixture |
| 11 | FR-008 must not gate the cleanup route (D-3, no blanket gates) | Analyst | **accepted**. upgrade, doctor, migrate ledger and status stay open |
| 12 | R-1, R-5 and R-7 are unrecorded; the correction and the version need authority labels | Analyst | **accepted**. "Decisions recorded" |
| 13 | FR-017's default flip needs the pointer owner's agreement | Analyst | **deferred with rationale**. The Operator answered R-3; the pointer key's ownership moves to its schema owner (proposal §4.7), outside Core. Recorded for the plan's open questions |
| 14 | Overlap with #8334's files and provenance | Architect, analyst | **accepted**. C-002 names the files, the provenance owner and the rebase rule; FR-013 accepts the provenance file |
| 15 | `charter context` surface; `agent profile`; the qa `charter pack asset` break; spdd/cave-kitty types | Architect | **accepted** in part. FR-012 names the exact surface. The qa break is in Assumptions. `agent profile` and the extra types are **deferred to plan** |
| 16 | Forward compatibility: Open Packs will add a lifecycle reference, and 4.0.0 will refuse it | Architect | **accepted** as a stated consequence: the plan pins the supported Open Packs revision |
| 17 | FR-003 can pass with a live read; FR-013 can pass with a denylist; FR-014 can pass with the table kept | Reviewer | **accepted**. Mutate-then-delete control, an arbitrary key, the inverse new-id control |
| 18 | FR-012, FR-015 and SC-004 lack instruments (sentinel, CLI record→complete, counting/hanging double, unreadable pointer) | Reviewer | **accepted** (FR-012, FR-015, FR-017 marks) |
| 19 | FR-011 "run" and "removed command" undefined | Reviewer | **accepted**. FR-011 |
| 20 | FR-002's no-op rationale is circumstantial | Reviewer | **accepted**. Direct wheel and `pyproject` assertions |
| 21 | "Only tests of deleted code are removed" is unverifiable | Reviewer | **accepted** as review evidence. The PR maps each removed test file to its deleted module; no new gate |
| 22 | Ungoverned provisioning has no owner; Core's own repo is refused after the cut | Analyst, architect | **accepted** as Assumptions (product composition; maintainers move Core's repo) |
| 23 | Release-note losses (row 14 of §2) have no requirement | Analyst | **deferred** to plan as a documentation work package |
| 24 | "The deleted package" is ambiguous with the `charter` command and `.kittify/charter/` | Analyst | **accepted**. Domain Language entry |
| 25 | Stale guidance in Core's own CLAUDE.md and `charter.md` | Analyst | **deferred** to plan (a documentation work package); Core's charter is the maintainers' |

## 5. Post-tasks squad, on the first breakdown

Lenses:
- `reviewer-renata`: fakeable DoDs;
- `planner-priti`: decomposition;
- `implementer-ivan`: realism;
- `paula-patterns`: opposed, on whether the breakdown is coexistence in disguise.

The briefs were reference-directed. All four found the first breakdown not ready. It was regenerated cut-first (research R-01), and these dispositions apply to the regenerated WP01–WP11.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | The chain contradicts R-01 and proposal §9.5: deletion came last, after eight WPs of coexistence | Opposed | **accepted**. Cut first: WP01 deletes, WP02–WP04 restore, WP05 qualifies |
| 2 | Copied assets left duplicate trees for eight WPs | Opposed | **accepted**. `git mv` in WP01 |
| 3 | Import-blocked acceptance tests cannot pass until every importer is cut (eager CLI registration) | Reviewer, opposed | **accepted**. The cut is qualified as a whole in WP05; per-Mission tests run on the cut tree in phase 2 |
| 4 | 7 source importers and about 223–279 tests had no owner; CI workflows and scripts unowned | Planner, implementer | **accepted**. Cut WPs are codebase-wide and name them: kernel/paths, discovery, state/contract, lane_checkout, implement_phases, agent_retrospect, path_conventions, CI workflows, scripts, test triage per subsystem |
| 5 | WP02 would turn the shared suite red, with no fixture to supply a definition | Implementer | **accepted**. WP02 T008 adds a shared supply fixture |
| 6 | WP01's `analysis_inputs` / retrospective policy is a redesign, not a move | Implementer | **accepted**. Moved to WP02 T007, with the decision on what `analyze` reads recorded there |
| 7 | WP07 would break the names that kept migrations import from `command_installer` | Implementer | **accepted**. WP03 T011 keeps them stable |
| 8 | Lazy imports hide breakage (`mission-type` → charter `mission_type`; `agent retrospect synthesize`) | Implementer | **accepted**. Named in WP02 and WP03; `synthesize` removed and declared in the removal list |
| 9 | The command-tree check is circular | Reviewer | **accepted**. WP01 T001 pins `removed_commands.json` before the deletion; WP05 T022(b) uses it |
| 10 | The symbol census is name-only | Reviewer | **accepted**. Labelled a tripwire; WP05 T022(c) is the capability evidence, with non-marker sentinels and full-prompt comparison |
| 11 | The seed control is self-referential | Reviewer | **accepted**. WP08 T030 uses golden seeds from released 3.2.7, rc8 and rc9 `init` |
| 12 | The journeys are never re-run after the deletion | Reviewer | **accepted**. WP05 T023 runs them, plus wheel install and golden hashes |
| 13 | WP01 T006 checked names, not bytes | Reviewer | **accepted**. Golden sha256 per installed file (WP01 T002, WP05 T023) |
| 14 | Authored governance is checked only if the optional migration exists | Reviewer | **accepted**. WP04 T019 asserts byte-identical authored governance across the whole upgrade; the retired-id list comes from the census |
| 15 | Refusals tested through helpers; the timeout could live in the double | Reviewer | **accepted**. WP08 T031 has one CLI test per command; T033 measures the bound through the CLI |
| 16 | `--help` is a weak meaning of "runs"; no check that shells carry no guidance | Reviewer | **accepted**. WP09 T036 parses invocations against Click and scans the step-prompt corpus |
| 17 | Fail-open untested; inverse capability case missing | Reviewer | **accepted**. WP07 T028, T029 |
| 18 | Needless edges (WP03→WP04, WP06→WP03) | Planner | **changed**. Not applicable after the regeneration; phase 2 depends only on WP05, plus WP06→WP07 (shared file) and WP06/WP09→WP10 (salvage, orphan copies) |
| 19 | WP03 and WP09 too big | Planner, implementer | **changed**. WP03 split into supply (WP06) and closed-world/capabilities (WP07); the deletion is split across WP01–WP05 |
| 20 | Interim build check before the deletion | Planner | **changed**. Moot: the build is qualified in WP05 |
| 21 | SC-004's governed-create "answered" case needs #8334's definition | Reviewer | **accepted** as scope. WP08 T032: governed create refuses until #8334 supplies one |
| 22 | FR-019's gate clause is a ratchet; T029 floor has no DoD line | Reviewer | **accepted**. WP04 T017/T019 cover the floor; the ADR text is review-checked |
| 23 | `on_unavailable` ownership | Dispatcher | **routed** to the First Contact session as a question (2026-12-18); not decided here |

## §6 Pre-implement squads (2026-12-18)

Analyze gate (21 findings: 1 critical, 1 high) plus phase-1 lenses: feasibility (implementer-ivan), opposed, verification (reviewer-renata). Then two decision squads the Operator commissioned.

| # | Finding | Source | Disposition |
|---|---|---|---|
| 1 | `kernel/paths.py` imports deleted `pack_tiers`; nothing imports after WP01 | feasibility, blocker | changed: WP01 keeps `kernel` importable |
| 2 | Mission-step slash commands have no source after WP01 | feasibility, opposed | changed: not rendered until WP09; declared in `declared_diffs.json`; no copy into assets (ADR-0007 I-2) |
| 3 | Migration census vacuous while `base.py` cannot import | feasibility | changed: WP04 repairs before census |
| 4 | `init` ledger seeding fails silently until WP04 | feasibility | changed: WP02 notes it; WP05 asserts it |
| 5 | ~166 test files importing the deletion set unassigned | feasibility | changed: WP01 T005 names dirs; WP05 catch-all |
| 6 | `invocation_context` drags `pack_context` | feasibility | changed: WP02 strips it |
| 7 | Unnamed importers (`report_transaction.py`, `mission_type.py`) | feasibility | changed: WP02 |
| 8 | Ownership overlaps (`tests/_support`, `pyproject.toml`) | feasibility | changed: phase-1 is codebase-wide; noted in WP05 |
| 9 | Base capture needs `make sync-packs` | feasibility | changed: WP01 |
| 10 | Stale untracked `packs/built-in`, `src/charter/__pycache__` in lane give false greens | opposed | changed: WP01 cleans lane; WP05 qualifies from a fresh clone |
| 11 | Seven moved skills name removed commands | opposed | escalated → Operator: retire all seven |
| 12 | `.gitattributes` eol rule, Makefile `dev-setup` | opposed | changed: WP01 |
| 13 | FR-008 refusal reads as blanket gate | opposed | escalated → decision squad → Operator: reconsider premise (below) |
| 14 | Instrument (RC9 on PATH) independent of the checkout | opposed | accepted as is |
| 15 | No per-WP test commands | verification | changed: "Tests to run" per WP |
| 16 | T001 pins under-defined (schema, base_sha, generator) | verification | changed: extractor committed, `base_sha` recorded, schema |
| 17 | T022(b) breaks when phase 2 adds commands | verification | changed: `base − removed + added` |
| 18 | FR-015, FR-016, FR-019, NFR-004 unverified | verification | changed: WP03, WP04, WP05 |
| 19 | NFR-001 coverage claims | verification | changed: WP05 states scope; residual reported |
| 20 | Diff-cover ≥90% risk | verification | changed: WP05 local diff-cover run |
| A-CH1 | ATDD-First exception unrecorded | analyze, critical | escalated → Operator: waiver (below) |
| A-F1 | Migration targets 4.0.0 but version is rc10 | analyze, high | escalated → Operator: bump to 4.0.0 (WP10) |
| A-U1..U4, E1, CH3, F2..F7, E2, A1, T1, CH2, CH4..CH6 | ownership, edge cases, NFR-003, ownership proof, wording | analyze | *Corrected in §7 (analyze v2, N4):* commit `75d4775e` changed only the WP prompts (WP06, WP07, WP10, WP11), spec Decisions and research; CH2 (tracer files) was done there. The spec, plan, contract and data-model items (F2–F7, T1, CH4–CH6, A1, U1, U3) were left open and are dispositioned in §7 |

### ATDD-First decision squad

- **Intent lens:** strict red→green is performative for WP01–WP04 (the only test that fails on base is "package absent"; WP02's T010 passes on base since #8316); the guarantee moves to WP01's pinned base data and WP05's T022, which fail on base. Recommended waiving WP01–WP04 only; keep C-011 for WP06–WP10 with base = the WP05-qualified tree. Stated what stays unverified: no journey runs WP01–WP04; the cut is not bisectable per WP.
- **Opposed lens:** red-on-base is weak for new commands (red by ImportError, not behaviour); the positive control carries the weight. A waiver is acceptable only with eight retained evidence checks: FR-001/SC-001/NFR-001 sentinel seen on the pre-WP01 base; goldens provably from base; FR-014 inverse case red on base; FR-017 consult-before-advance red on base for the behavioural reason; NFR-002 bound in `src/`; FR-008 seeds from released `init`; upgrade fixtures from released versions; FR-007/FR-016 detection shown by removal. "Base" must be named, since `planning_base_branch` moves.
- **Ruling (Operator, verbatim):** "Architect-approved waiver of strict ATDD-first for this Mission. This is a waiver of a prescribed development technique, not of the required assurance obligations. For WP01–WP04, use the recorded baseline and the WP05 qualification checks rather than manufacturing red-green sequences during destructive disentanglement. For WP06–WP10, retain discretion to use test-first development where it provides meaningful design feedback or stronger behavioural evidence. Do not prohibit it, and do not require it merely for procedural compliance. Retain the named evidence checks where they establish consequential behavioural distinctions, including FR-017. Demonstrate the relevant failure reason rather than incidental absence of implementation. The Mission remains accountable for preserving required guarantees and qualifying newly introduced behaviour. Record both reviewers' reasoning and this contextual disposition. Neither the general directive nor its applicability to unrelated undertakings is amended by this waiver."

### Authored-governance decision squad

- **Architecture-intent lens:** a stop is justified (silent "ungoverned" would be ADR-0007's forbidden silent fallback), but refusing six work commands is the wrong place and size; it keeps a census of the deleted format alive in Core (C-003); detection belongs to `upgrade`; adoption belongs to Charter; contradiction between FR-001 and FR-008.
- **Consumer-journey lens:** refusal right in principle; announced too late (after upgrade); "re-initialise" misdirects; byte-equality may falsely refuse rc8-migrated projects; adopt cannot yet carry the team's own material.
- **Ruling (Operator, verbatim):** "Reconsider the premise of the authored-governance migration problem. We have a successor ecosystem specifically designed to author, distribute, establish and consume governance material. Why are we treating incumbent governance as runtime state requiring technical salvage rather than intellectual material that can be re-authored as native pack artefacts? Reusable material can be authored in Open Packs. Project-specific material can be authored in project-local packs. Charter can subsequently establish the appropriate governance. Investigate that route before introducing additional migration, detection or runtime refusal machinery. Preserve intellectual material and meaningful obligations, not their incumbent representation. We are undertaking a fundamental capability replacement, not attempting to make 4.0 impersonate RC9. If the successor ecosystem cannot yet support this straightforward transition, identify the missing capability in the responsible domain rather than compensating for it inside Core."
- **Disposition:** deferred_with_rationale: FR-008 and WP08 T030/T031 on hold; a re-authoring-route squad is investigating. Phase 1 proceeds.

## §7 Re-authoring investigation and analyze v2 (2026-12-18)

### Re-authoring route (the Operator's round-4 question)

- **Feasibility lens (successor-ecosystem route):** every step belongs outside Core. Authors separate rules from history and inputs; reusable rules become Open Packs artefacts (guides, the `pack-authoring` pack, CI validation against Charter-owned schemas, not Core's CLI); the configured org pack is already a pack, registered through Charter's `PUT /api/v1/packs/{id}`; project-specific material becomes a `pack_level: project` pack (Open Packs overview "three layers"; Charter ADR-0065 D3 makes org and project packs writable); `charter.md`'s binding rules become directives and procedures, history stays in git; `activation.yaml` selections carry across as Charter selections and exclusions (249 of 259 mechanically; persistent deactivation, Charter ADR-0013); Core marks the project governed by the First Contact pointer. Core's part: read the pointer, consult, deliver, say "no provider established". Not Core's: FR-008's detection, refusal and "clean up and re-initialise".
- **Opposed lens (what the route loses):** governance stops applying at the upgrade; that is ordinary ungoverned state under D-3, not a silent fallback, provided the operator is told at the change itself. A changelog does not meet that test for harness-run upgrades; the upgrade's own output does. No material is destroyed (FR-006); the real destruction risk was FR-008's own "remove the material" advice. Verdict: sound, with an existence-only notice in `upgrade` (human and JSON), no runtime refusal, Core's own repository crossing as a release qualification, and the reversibility of an upgrade to be checked.
- **Why the default registration path is not itself the gap:** Charter #452 refused Core's synthesized project pack because of its incumbent representation (no `pack.yaml`, singular folders, a different graph format). A pack re-authored natively goes through the same default registration as any `project` pack. Remaining limitations are reported by the dispatcher in their domains (Charter, Open Packs), not compensated for in Core.
- **Ruling (Operator, verbatim):** "Accept the re-authoring investigation and retire FR-008's detection, refusal and cleanup/re-initialisation machinery. Adopt the first reviewer's notification proposal: During upgrade, report existing incumbent governance paths that will no longer be consumed. Preserve the files unchanged. Communicate this in both human-readable and structured JSON output. Explain the re-authoring and Charter establishment route, referencing the appropriate guide. This is an informational migration notice, not a governance assessment, refusal condition or additional confirmation gate. Do not inspect the semantic contents, compare them against defaults, infer applicability or introduce persistent migration state merely to track acknowledgement. Without an established provider, Core operates as an ungoverned consumer. This is an ordinary supported arrangement under ADR-0007. Ensure the re-authoring guidance distinguishes reusable Open Packs contributions from project-local material. Report any remaining adoption limitations in the responsible domain. Excellent investigation. Preserve the reasoning behind the removal of FR-008, including the original concern and why the revised responsibility allocation makes the proposed machinery unnecessary. Proceed."
- **Disposition:** changed. FR-008 rewritten as the upgrade notice (spec US4, FR-008, Decisions recorded with the reasoning); WP08 T030/T031 removed; WP10 T044 added; WP11 documents the route. Gap routing is the coordinator's (dispatcher).

### Further Operator rulings relayed by the dispatcher (about 08:05 UTC)

- **`on_unavailable`:** absent and explicit `refuse` equivalent for operations requiring the unavailable input; inspection and recovery usable; Core owns operational failure handling, not governance exemptions; policy semantics referred to Charter/First Contact (open-kitty/wayfinder#83). Applied: FR-017, US8, contract, data-model, WP08 T032.
- **Installer:** Charter provides an independently useful installation arrangement that provisions and registers the foundation pack; registration does not imply establishment; amendment routed to K4. Applied: recorded in spec; WP06 and WP10 state that they provision and register no pack.

### Analyze v2 (verdict ready: 0 critical, 0 high, 5 medium, 13 low)

| # | Finding | Disposition |
|---|---|---|
| D1 | FR-008 pending; WP08 prompt still builds the refusal | changed: FR-008 rewritten; WP08 T030/T031 removed; spec, contract, quickstart, data-model, plan IC-04 updated |
| U1 | T043 edits files WP08 does not own | changed: `prompt_builder.py`, `runtime_bridge.py`, `runtime_bridge_engine.py`, `mission_creation.py` added to WP08 |
| U3 | WP07 glob matched nothing; readers unowned | changed: WP07 owns the real reader paths; readers in WP06/WP08 files are out-of-map edits |
| N1 | Retained evidence checks not written into phase 2 | changed: WP07 (FR-014 inverse), WP08 (FR-017/T043, T032, NFR-002); base = WP05-approved tip, recorded by SHA |
| N2 | 4.0.0 bump touches more files | changed: WP10 owns the services pin, companion `pyproject.toml`, `uv.lock`; `validate_release.py` as out-of-map if needed |
| F3 | FR-003 no-op column | changed: regression guard; non-vacuity from WP05 |
| F4 | Contract "Removed" list | changed: pinned in `removed_commands.json`; `agent retrospect synthesize` added; `make sync-packs` moved to build evidence |
| F6 | Plan inventory | changed: `drg_writers`, three `kernel` modules, `lane_packs.py` |
| F7 | FR-007 "7 ids" | changed: the census's retired ids, detection shown once |
| A1 | WP08 T032 SC-004 note | changed: settled |
| T1 | "per-feature tests" | changed: "per-Mission tests" |
| CH4 | `__all__` rule for moved kernel modules | changed: WP01 |
| CH5 | NFR-002 3 s vs charter < 2 s | changed: stated as the atypical unreachable-provider path |
| CH6 | "Tests to run" only in phase 1 | changed: WP06–WP11 |
| N3 | finalize not re-run | changed: finalize-tasks re-run with this change |
| N4 | §6 row overstated | changed: corrected above |
| N5 | FR-018 control vs retired skills | changed: control excludes the seven retired skills |
| N6 | `added_commands.json` shape | changed: `{path, option?, wp}`; WP10 appends `mission-type record` and `upgrade --in-flight`; each phase-2 WP re-runs T022(b) |
