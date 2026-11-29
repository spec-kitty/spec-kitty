---
doc_status: draft
updated: '2026-11-29'
---

# 3B position: `spec-kitty/wayfinder` is the right container at the wrong size

Profile `curator-carla`. `A/` is `docs/reports/architecture-recovery-assessment/2026-11-28/`; `W/` is `docs/reports/wayfinder-reconnaissance/2026-11-28/`.

## Position in five lines

1. The intent is right: one public, citable home for ecosystem direction, cross-component guarantees and the pointer to where every other authority lives. No existing repository can be that home, because the two candidates are private.
2. The size in the response is wrong. "Approved current architecture" and "quality attributes and acceptance criteria" read as content, and content held outside its owner is the failure the evidence shows most often.
3. The ecosystem already ran this experiment: a doc-kitty architecture site of 57 decision records sits in the planning repository. It binds nothing, has not changed since 2026-09-27, and describes surfaces core removed.
4. Wayfinder should hold four things: the founding records, an authority index, the cross-component decisions, and the cross-component guarantees. Every row either decides something no component owns or points to the component that owns it. It never restates.
5. A test for six months: the 20 questions of the reconnaissance, re-asked. Today 2 of 20 are answerable from one source.

## 1. What already exists, and why a new repository is still defensible

- **The planning repository is private** (`gh api repos/spec-kitty/spec-kitty-planning`: `private=true`), and so is `spec-kitty-qa` (`private=true`). Core, Charter, Events, open-packs and doc-kitty are public (same call, `private=false`). An authority that public records cite has to be readable by their readers. So neither existing store can take the role as it stands. I concede this point to the response.
- **Planning has another purpose:** "the programme repo for the `EXPERIMENTAL-spec-kitty-*` rebuild", with a swarm, a controller and Team Kitty (`spec-kitty-planning/README.md`). Core records that the hosted surfaces were removed (#6164; `core:CLAUDE.md`, Team Kitty section). As the home of ecosystem direction it would carry a scope core contradicts (`W/synthesis/open-human-decisions.md` C4).
- **Product Promises already reserve a cross-product slot.** `spec-kitty-qa/product_promises/README.md` reserves `_shared/<area>/<slug>.md` for "promises shared by several products" and `ratifiers.yaml`, "empty until QAD-0009". It also says: "Promise wording, slugs and status never leave this repository."

## 2. Failure scenarios, each with evidence

**F1. The seventh place has already been built once.** `spec-kitty-planning/architecture/` is a doc-kitty docsite: "the Kitty Shared Architecture v0.11: the target architecture for the Spec Kitty product family". It has 113 Markdown pages and 57 files under `docs/adr/` (`find`, `ls | wc -l`). Its ADR index says the records are "**not binding**" until they are ratified through the `type:decision` queue. Every commit touching it is dated 2026-09-27 (`git log -- architecture`). It still describes `team-kitty-containers.md`, `zeitgeist-gateway.md` and `zeitgeist-reworked.md`. It "binds nothing and names no core revision" (F-A1-036). Same shape as the response asks for; two months later, history that looks like authority. Only different rules would change that outcome.

**F2. "Approved current architecture" restates, then drifts, and gives the present an authority the steer withdraws.**
- Copies drift in every observed case: a "frozen" document differs from its twin in 97 of 295 lines (F-A1-021); a vendored contract differs in 3 of 7 files (F-B2-029); shared OpenAPI blocks differ in 2 of 7 (F-B2-030).
- Core's recorded rule is that the enforced pair prevails over every prose map, and the other maps are "derived views" (`core:CLAUDE.md`, Modularity SSOT). A prose description in Wayfinder would be one more map that loses on conflict, or a second normative source that needs a precedence ruling first (`W/synthesis/knowledge-model.md` §4, shape C).
- Writing down the present also blesses it. A/08 §5 warns that Wayfinder's "first content should be the target's constraints and the decisions of `09`, not a model of the present: lanes, topologies and the placement seam are proposed for removal." Writing them up as approved renews "historical decisions continuing to exercise authority" (steer §2).

**F3. Quality attributes and acceptance criteria would become a fourth assurance vocabulary.** These already exist:
- Product Promise pages and identifiers (`spec-kitty-qa`);
- Charter's 74 contract scenario entries (F-D2-006);
- Events' conformance fixtures and replay set (F-D2-005);
- core's Mission acceptance matrix (F-E1-032);
- the guarantee catalogue GP-01 to GP-41 (A/11);
- the acceptance scenarios AC-01 onward (A/08 §4).

The steer warns: "Do not confuse the existence of an identifier with ratification of a Product Promise" (§8). A Wayfinder list of acceptance criteria would add identifiers without a ratifier: `ratifiers.yaml` is still empty, and Wayfinder has no ratification process at all.

**F4. "Distributed to the repositories" can turn into distribution by copy.** If Wayfinder text is copied into each component, it drifts the way F2 shows. doc-kitty's own consumers already run four toolkit versions (F-B2-028).

**F5. With no enforcement, agents either treat it as authority or ignore it.** None of 13 acceptance checks looks beyond the Mission's own repository (F-E1-032). Agents read the component's charter and agent guide first, where superseded decisions keep living (A/18 §F). A/08 §5 adds: "a register that needs a doctor is a compensator." doc-kitty already makes the difference mechanical: a `draft` page is "WIP, not authoritative" and is left out of the agent API (`doc-kitty/docs/context/convention.md`). A Wayfinder page published `active` without a decision behind it would reach agents as authority.

## 3. The alternative: Wayfinder limited to four things

**The rule.** A Wayfinder row either decides something that the steer's table assigns to "Ecosystem architectural direction and product-owner decisions" (steer §3), or it points, by repository, path and commit, to the component record that does. Whatever a component owns gets a pointer, never a sentence of restatement. This is the lightest rule of A/18 §F applied to one repository: "one home record ... others hold a pointer, no restatement."

**The minimum that must exist:**

| # | Content | Form | Status rule |
|---|---|---|---|
| 1 | Founding records: the steer, the direction and the response of 2026-11-29, verbatim | `adr/` (kind `ADR`), one record each | `active` from the day they are placed. This answers decision 7 of A/18 |
| 2 | Authority index: one row per concern in steer §3, with the owning repository and its home record pinned to a commit | one generated page with doc-kitty's stamp (`source_digest`) and `--check` drift gate (ADR-0087, accepted 2026-11-23). No new tool | generated; never hand-edited |
| 3 | Cross-component decision register: only decisions that cross repositories, and supersessions across repositories (the reconnaissance found 6 of 10 supersession chains cross repositories, F-A1-027) | one row per decision: id, scope, home record, superseded-by | a row is `active` only when the record it points to is |
| 4 | Cross-component guarantees: only those no single component can own (Human in Charge across surfaces; correlation between a request and its outcome across Charter, Events and the engine) | id, statement, the owning repository of each check, a pointer to the check | `draft` until ratified. A user-observable guarantee is a Product Promise: the row points to its `PP-` id in `_shared/` and does not copy its wording |

The **planned design** may be added as a fifth section, written in the "proposal" view the reconnaissance found necessary (`knowledge-model.md` §3, "four views"). It stays `draft`, out of the agent API, until a decision record makes a part of it `active`.

**What must never be put there:**
- a description of a component's present internal structure, under any name;
- copies of contracts, ADRs, glossary entries or promise wording;
- tests, scenarios or fixtures;
- tracker state, backlog or programme status;
- reference-configuration detail, such as git landing and lanes;
- investigation reports as normative pages (see §5).

**Distribution without copies.** A component receives one thing: a line in its charter and its agent guide, of the form "cross-component subjects: see `spec-kitty/wayfinder` <record> at <commit>". It also gets the pointer rows of the authority index that name it. The check is the one that already exists, doc-kitty's `check-links`, run where the component already validates its docs. That is a link to a pinned record, not a gate on behaviour. Conjecture: link checks catch dead pointers, not contradictions. Contradictions need the human re-read of §6.

**"Approved current architecture", read narrowly.** It is the authority index plus the decision register: which component records are approved and in force. It is not a description.

## 4. Relation to Product Promises and the three assurance categories

| Steer §8 category | Statement lives | Verification lives | Wayfinder holds |
|---|---|---|---|
| Universal Product Promises | `spec-kitty-qa` pages; `_shared/` for cross-product ones | each product's scenarios | a pointer to the `PP-` id |
| Architectural guarantees | Wayfinder, for those that cross components; the component, for the rest | the owning repository's checks | the statement, for cross-component ones only |
| Reference-configuration guarantees | the component that provides the configuration (for example the git workspace provider in core) | that component | nothing, or one pointer |
| Implementation-specific tests | nowhere outside the component | the component | nothing |

One open edge: `spec-kitty-qa` is private, so a public pointer to a `PP-` id is opaque to a public reader. That is a question for the product owner, not a reason to copy the wording.

## 5. The report folders in core

The reports are evidence, not authority. core holds 2,104 files under `docs/reports/`: 174 in this assessment and 1,806 in the reconnaissance (`find | wc -l`). In Wayfinder's site they would bury four tables and reach agents through the agent API.

My recommendation: after the open pull request lands, move them to one folder in Wayfinder that the site build excludes. doc-kitty supports native exclusion; Events excludes `docs/changelog/unreleased/` the same way (`spec-kitty-events/CLAUDE.md`). One `Hub` page indexes the folder and marks it history. core keeps a one-line pointer. Leaving them in core is cheaper and keeps the objection alive; the product owner's call.

## 6. What would show, six months on, whether it works

| Signal | Working | Stale |
|---|---|---|
| The 20 reconnaissance questions (F-H06b-013), re-asked | most answerable from one Wayfinder row plus the record it points to | still about 2 of 20 |
| Authority-index drift gate | green, regenerated whenever a component supersedes a home record | waived, or the index is hand-edited |
| `active` pages without a decision record | none | any |
| Pages that describe a component instead of pointing to it | none on a re-read | they appear, as in planning's site |
| Component charters and agent guides | name Wayfinder for cross-component subjects; a re-read finds no contradiction | they restate or contradict, as core's records do today (A/18 §F) |
| Last change | follows the cross-component decisions | months idle while components keep deciding: the planning site's history |

## What I concede

- A new public repository is defensible. The private status of planning and QA rules out the alternatives the brief suggested to me.
- doc-kitty is the right toolkit: it already provides `doc_status`-based authority, a generated-section drift gate and exclusion.
- The steer and the direction need a citable home now, and Wayfinder is a reasonable one.
- Nobody, me included, has measured the cost of keeping the index true (`knowledge-model.md` §6).

## What would change my mind

- A descriptive architecture site in this ecosystem that stayed current for six months. The only case, planning's, did not.
- A decision to make the planning repository public and remove its programme scope. Then a separate repository would be one container too many.
- A ratification process for Wayfinder content that exists before the first `active` page, and that agents demonstrably consult.

## Questions for the product owner

1. Does "approved current architecture" mean an index of the component records in force, or a description of the present structure?
2. Is Wayfinder public?
3. Which process makes a Wayfinder page `active`: an operator merge, a `type:decision` issue, or another? There should be one rule.
4. Who ratifies cross-component guarantees: the Product Promise ratifiers (`ratifiers.yaml`, QAD-0009), or Wayfinder's own process?
5. Do the report folders move to an excluded history folder in Wayfinder, or stay in core?
