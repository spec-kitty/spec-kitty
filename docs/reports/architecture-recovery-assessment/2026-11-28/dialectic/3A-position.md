---
doc_status: draft
updated: '2026-11-29'
---

# 3A. Position: `spec-kitty/wayfinder` is warranted now

Topic 3, side 3A. Profile `architect-alphonso`: this recommends; the architect decides. Nothing was created. A = this assessment's folder; W = `docs/reports/wayfinder-reconnaissance/2026-11-28/`.

## Position in five lines

1. The steer names an authority that has no repository: "ecosystem architectural direction and product-owner decisions" (steer §3, last table row). Wayfinder is that row's home, and only that row's.
2. It is needed now, not later: every supersession the planning reset recommends needs a citable target, and today that target is a report folder (A/18 decision 7; AUT §6 decision 1).
3. It writes prose only on what no component owns. For everything a component owns it holds one pointer row and no restatement (AUT §5).
4. Quality attributes and acceptance criteria are distributed as identifiers that repositories cite, never as text they receive.
5. Smallest first shape: about fifteen pages in doc-kitty's convention, three of them the founding records verbatim.

## 1. Why now, and why not an existing place

**The gap is recorded, not inferred.** AUT §6: "Cross-component responsibilities have no repository in the table"; default if undecided: "amendments cite a scratch file; core's charter and guide keep the 4.0.0 GA wording and agents keep following it". A/18 section F lists seven supersessions and five standing documents waiting on that target.

**Core is the wrong home.** The steer makes core a consumer whose records "must not silently override" component authority (§3). A core record that supersedes Charter and Events timing would repeat the pattern AUT §5 describes. Core also already holds 2,104 report files, 85 MB, under `docs/reports/` [executed: `find | wc -l`, `du -sh`], which drew the product owner's objection.

**The planning repository is the wrong home.** It holds the programme process (`PROGRAM.md`), backlog, infrastructure, and a 113-file doc-kitty site of the "Kitty Shared Architecture v0.11", last committed 2026-09-27 [executed: `git log -1 -- architecture`], which the reconnaissance found binds nothing and names no core revision (W knowledge-model §4, F-A1-036). Its decision rule (a `type:decision` issue, never a named person) conflicts with core's (W open-human-decisions C1). The steer would inherit both problems.

**The Product Promise store is the wrong home.** `spec-kitty-qa/product_promises/` holds two candidate pages, five minted identifiers and `ratifiers: {}` [read: `ids.txt`, `ratifiers.yaml`]. It has no place for a responsibility table or a decision in force.

## 2. What it holds, and what it does not

| Holds (authoritative here) | Source that exists today |
|---|---|
| Founding records, verbatim: direction, steer, response of 2026-11-29 | `A/direction/*.md` |
| The responsibility decomposition (seven logical responsibilities) and the authority table | direction §2; steer §3 |
| The precedence rule across repositories and the supersession procedure | steer §3 steps 1 to 5; AUT §5 |
| Ecosystem quality attributes | steer §9 (six principles); direction §9 (seven fitness criteria) |
| Cross-component guarantees and acceptance criteria, each with a category and an owner | GP-01 to GP-41 (A/11); AC rows and scenarios (A/08 §2, §4), as candidates |
| Product-owner decisions in force, one per subject | A/18 decisions 1 to 7 as they are ruled |
| Planned design: the sequence, and the open decisions with their gate | steer §1; `18-questions-triage.csv` |

| Holds only a pointer | Never holds |
|---|---|
| Where each component's authority lives: repository, decision folder, contract path, tracker | A restatement of a component's contracts, lifecycle, module structure or glossary |
| Decisions in force per cross-repository subject (the 16 rows of `18-authority-conflicts.csv` first) | Status, backlog, triage, issue lists |
| Product Promises by identifier | Promise page text; scenarios; tests |
| | Reports as norms; implementation plans of one component |

The response says "approved current architecture". I read it at the level the steer's table works at: responsibilities, authorities, guarantees, decisions in force. I do not read it as a description of core's present internals. Evidence for that reading: copies drifted in every case observed (97 of 295 lines; 3 of 7 files; 2 of 7 blocks; W knowledge-model §4), and A/08 §5 says the first content "should be the target's constraints and the decisions ... not a model of the present". If the product owner means a component-level description, this paper's shape is too small and its drift protection does not cover it.

## 3. How it relates to the component repositories

One rule, taken from AUT §5: **a cross-repository subject has one home record; every other repository holds a pointer and no restatement.** Wayfinder is home only for the steer table's last row. Charter remains home for governance, lifecycle definitions and assets; Events for contracts, persistence, replay. A Wayfinder page that needs a Charter fact links the Charter record at a commit.

Where a component record and a Wayfinder record conflict, the steer already ranks them: "Component authority remains subject to the overarching product direction. A component-local decision cannot independently redefine the responsibilities of the entire ecosystem."

## 4. Distribution without copies

"Distributed to the different repositories" works as allocation, not delivery.

- Each quality attribute, guarantee and acceptance criterion gets a stable identifier and an `allocated_to` list naming repositories by the steer's concerns.
- A receiving repository gets **an identifier to cite**, not text. It cites it where it already cites such things: scenario tags and its `PROMISES.md`. The mechanism exists: scenarios cite `@promise:<id>` and the store generates `promise-index.json` from them (`spec-kitty-qa/product_promises/README.md` [read]).
- The repository owns the scenario and the check; Wayfinder the statement and the allocation.
- Checked in one direction first: a generated table in Wayfinder lists, per identifier, which allocated repositories cite it and which do not. The reconnaissance built such tables by script over files (W knowledge-model §2, §6). That script is not authorised and not required for the first shape.

What a repository does **not** receive: a copy of the criterion in its agent guide or charter. AUT §4 shows where that ends: `core:AGENTS.md` and `charter.md` still carry three superseded sentences, flagged on `core:` #6519 and still open.

## 5. Smallest first shape, in doc-kitty's convention

doc-kitty's convention gives most of what is needed without invention [read: `doc-kitty/docs/context/convention.md`]:

- `doc_status` separates proposal from approval: `draft` is "WIP, not authoritative"; `active` is current; `superseded` links its replacement in `related`; `durable` is a never-retire record.
- Draft pages are excluded from the sitemap, the feed and the agent-API. An agent reading the site's agent index sees approved records only.
- "Plans describe the future. ADRs record the past. Architecture describes the present." That is the separation of intent, plan and fact the reconnaissance found missing (N9).
- ADRs are immutable once accepted: supersede, never edit. That answers in-place amendment on 63% of core's 4.x records (F-A1-018).
- `verified [{by, at}]` with the actor convention `human:<id>` records who approved.

```text
docs/
  README.md                       hub
  context/
    direction-2026-11-29.md       durable, verbatim
    steer-2026-11-29.md           durable, verbatim
    response-2026-11-29.md        durable, verbatim
    authority.md                  the steer's table + where each authority lives (pointers)
  architecture/
    responsibilities.md           the seven responsibilities; packaging stated as undetermined
    quality-attributes.md         steer §9, direction §9; identifiers
    guarantees.md                 GP catalogue in the steer's three categories; all "candidate"
  adr/
    0001-precedence-and-home-records.md
    0002-stop-freeze-and-sequence.md      once ruled
    0003-...                              one per ruled decision of A/18 §0
  plans/
    roadmap.md                    the steer's sequence
    open-decisions.md             the questions, by gate
research/                         reports as evidence; outside docs/, not rendered
```

`research/` outside `docs/` follows doc-kitty's own repository, which keeps dated research folders at top level [executed: `ls doc-kitty/research`].

## 6. Who changes it, and what keeps it true

- **Approval.** A page becomes `active` only by a change the product owner or architect merges, with a `verified` entry naming the human. Agents may open drafts; a draft has no force and is not published to agents. This must be ruled before the first record (W open-human-decisions C1 is still open).
- **A ruling in a comment is not in force until a record carries it** (AUT §5, corollary).
- **Kept true by size and by use, not by a doctor.** A/08 §5 warns that "a register that needs a doctor is a compensator". So: hand-written content is limited to what the product owner decides; pointer tables are few (sixteen subjects, seven authorities); anything larger is generated or absent.
- **Use is the test.** Core's two record corrections and its `charter.md` and `AGENTS.md` change (A/18 decision 7) cite Wayfinder ADRs as their "superseded by" target. If they do not, the repository has no reader and should stop.

## 7. The common questions

- **Where the steer and direction live:** Wayfinder `docs/context/`, verbatim, `durable`. Until the repository exists they stay in `A/direction/`, and that path is cited.
- **The report folders in core:** the final reports and CSVs of the two assessments move to Wayfinder `research/` as evidence without normative force; core keeps a pointer. The findings and working files (most of the 2,104) need a separate ruling: I do not recommend moving 85 MB into a repository meant to stay small. Nothing is deleted by this paper.
- **Product Promises and the three categories:** Wayfinder states universal architectural guarantees and classifies each catalogue entry into the steer's three categories. Product Promise pages stay in `spec-kitty-qa`, cited by identifier. Reference-configuration guarantees are allocated to the repository that owns the configuration. Implementation-specific tests are never listed. Ratification of a promise stays where QAD-0009 puts it; "do not confuse the existence of an identifier with ratification" (steer §8) applies to Wayfinder identifiers equally.
- **Six months on, working:** core, Charter and Events records cite Wayfinder ADRs in supersession lines; no ruling of the period exists only in an issue comment; the 16 conflict subjects each show one home record; `active` pages number in the tens. **Stale:** `updated` dates stand still while rulings continue elsewhere; pages remain `draft`; a component decision contradicts an `active` page with no supersession; agents' guides restate its content.

## What I concede

- The reconnaissance evidence argues against the brief's full scope and for references only (W knowledge-model §4, shape B against C). My shape is B plus the prose no component owns. A fuller "current architecture" is not defensible from that evidence.
- A prior doc-kitty architecture site in the planning repository went unbound and stale. The convention did not save it. What differs here is authority and use, both of which depend on the product owner, not on the repository.
- It is a seventh place with decision records. The count falls only if planning's target architecture is marked historical in the same act.
- A/08 §5 narrows the cross-repository index to two needs (W-3, W-6): support for a small Wayfinder only.
- `stale_after` is validated as a date; I found no gate that fails on expiry [read: `validate-frontmatter.mjs`]. Nothing in doc-kitty detects a true-looking stale page.
- Not verified: whether `spec-kitty/wayfinder` already exists (API access refused).
- The allocation check does not exist. Until it does, distribution is by convention.

## What would change my mind

- The product owner preferring to re-found the planning repository and retire its v0.11 architecture: then the same shape belongs there.
- Evidence that agents do not read a separate repository at session start, while they do read each repository's guide: then pointers in the guides matter more than the home, and a restatement risk returns.
- The first three supersessions being written without citing it.

## Questions for the product owner

1. Does "approved current architecture" mean responsibilities, authorities and decisions in force, or also a description of each component as built?
2. Who may mark a Wayfinder page `active`: you alone, or also the architect role acting for you? Is a merge the act of approval?
3. Does the planning repository's "Kitty Shared Architecture v0.11" become a historical record when Wayfinder is founded?
4. Do the catalogue entries GP-01 to GP-41 enter as candidates under their present identifiers, or wait for ratification before they appear at all?
5. Which report files move: the final reports and CSVs only, or the working evidence as well?
