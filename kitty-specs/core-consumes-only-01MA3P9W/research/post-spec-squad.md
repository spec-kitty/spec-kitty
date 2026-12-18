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
| 3 | FR-012 duplicated the existing floor authority (`upgrade/floor.py`) | Analyst | **changed**. The Captain replaced the floor raise with one consolidated migration and the floor stays at 3.2.7 (FR-006). Checked first-hand |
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

## 2. Correction squad, on the A→E sequence after the Captain's correction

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
| 5 | New guarantee: in-flight Missions across upgrade | Opposed, demolition | **accepted**. US5, FR-009, FR-010, following the Captain's answer |
| 6 | G-7: the gate binding resolves through the DRG | Opposed, demolition | **accepted**. Checked first-hand: the only binding is `in_progress->for_review → spec-kitty-pre-review` in the review step contract, which Open Packs authors as a lifecycle guard. FR-016 moves it to Core's configured lifecycle (R-1) |
| 7 | Raise the floor to rc9 and delete the migrations | Opposed, demolition, architect | **changed** by the Captain: one consolidated migration, floor stays at 3.2.7 (FR-006) |
| 8 | Utilities must move in the same change | Demolition, architect | **accepted** for planning. Repository-root resolution and encoding recovery already moved (`87e2ae84`, `8f0c79d0`, checked first-hand); `hasher`, constants and `invocation_context` remain |
| 9 | Retained slice shrinks to about 1,100 lines | Demolition | **accepted** as a planning input, not verified per call site |
| 10 | No `documentation` Mission Type exists | Architect | **rejected** after a first-hand check: `writing/missions/documentation` exists in Open Packs |
| 11 | #8334 survives the cut unchanged; nothing in it becomes redundant | Architect | **accepted**. C-002 |
| 12 | Open Packs software-dev substeps name `spec-kitty charter context` | Architect | **accepted**. FR-012 keeps a thin guidance command (BDtH D-8) |
| 13 | `floor.py`'s ledger-shortfall premise needs re-qualification | Architect | **deferred** to plan. It is still relevant with the floor at 3.2.7 |
| 14 | Things that end with the deletion: interview, doctor charter-packs, activation commands, org floors, project packs, profile projection, routing, SPDD, glossary bridge | Architect | **accepted** as stated losses for the release notes. Retrospective policy is process and needs a plan decision |

## 3. Installer squad, on the Captain's answer about Mission Type provisioning

Lenses:
- `architect-alphonso`: domain fit;
- `researcher-robbie`: Charter facts;
- `reviewer-renata`: opposed.

| # | Finding | Lens | Disposition |
|---|---|---|---|
| 1 | The CLI must not carry or default packs (ADR-0007 §1, §5) | All three | **accepted**. C-004, C-007 |
| 2 | Default registration of the foundation pack is the Spec Kitty aggregator's (product composition), not the Charter service's | Architect, opposed | **accepted**. Checked first-hand: Wayfinder candidate-realisations, "The intended product composition", Decided. C-007. Put to the Captain as a qualification |
| 3 | Charter ships no installer and no seeding today; built-in packs are placed by hand; no Mission Type is in force on a fresh activation | Researcher | **accepted** as fact. Provisioning is outside this Mission |
| 4 | "Latest" should be latest at install, pinned, with later moves reported | Architect, opposed | **deferred**. This belongs to the aggregator and Charter, and is recorded in Wayfinder #74 |
| 5 | The ungoverned path still needs an explicit supply aid with no default | Architect, opposed | **accepted**. FR-004, FR-005 |
| 6 | Registering is not establishing; a preset is adopted explicitly | Architect, researcher | **accepted** as context. Not Core's to do |
| 7 | "Foundation + software" collapses to foundation | Architect | **accepted** (`foundation/missions/software-dev`) |
