---
doc_status: draft
updated: '2026-11-29'
---

# 3B rebuttal: Wayfinder, Topic 3

Profile `curator-carla`. This answers `3A-position.md`. My position paper is unchanged.

Most of the ground is now shared. Both papers keep only pointers to what a component owns. Both read "approved current architecture" as responsibilities, authorities and decisions in force. Both place the founding records verbatim and use `doc_status` as the line between a proposal and an approval. Both leave the reports outside the rendered docs. The disagreement is narrower than our two titles suggest.

## Its three strongest points

**1. "Every supersession the planning reset recommends needs a citable target, and today that target is a report folder."** This is right. It is also the strongest reason to found the repository now rather than later: A/18 §F lists seven supersessions and five standing documents that wait on it. 3A's test is the right one: "core's two record corrections ... cite Wayfinder ADRs. If they do not, the repository has no reader and should stop." I adopt that test as the first of my six-month signals. It can be checked in weeks, not months.

**2. Distribution as allocation: an identifier and an `allocated_to` list, with no text delivered.** This is better than my proposal of a pointer line in each charter. A repository cites an identifier where it already cites such things, the way scenarios cite `@promise:<id>`, so no text exists to drift. I accept it, with one limit. The working example, `promise-index.json`, sits in a private repository (`gh api repos/spec-kitty/spec-kitty-qa`: `private=true`). A public component citing a Wayfinder identifier works. A public reader following a `PP-` identifier gets nothing.

**3. Hand-written content limited to what the product owner decides; pointer tables kept small (16 subjects, 7 authorities); "anything larger is generated or absent."** This answers my F5 better than my drift gate does. At that size, a human re-read is cheaper than a generator plus a `--check`.

## What I withdraw or narrow

- **Withdrawn:** a generated authority index as part of the first shape. The pointer tables are hand-written; generation waits until they outgrow a re-read.
- **Withdrawn:** my excluded history folder inside `docs/`. 3A's `research/` at top level, outside `docs/`, does the same job by convention and follows doc-kitty's own layout. I also accept 3A's split: the final reports and CSVs move, and the working evidence waits for a separate ruling.
- **Narrowed:** "quality attributes" in the response. The six principles of steer §9 and the fitness criteria of direction §9 are product-owner decisions. They belong in Wayfinder as statements, and my F3 does not cover them.
- **Narrowed:** "seventh place". 3A concedes the count falls only if planning's v0.11 architecture is marked historical in the same act. On that condition, I drop the objection.

## What remains disagreed

**A. The guarantee catalogue.** 3A's `architecture/guarantees.md` takes in all of GP-01 to GP-41 as candidates. A/11 §2.1 is headed "Work, branches and landing". A rough grep finds 18 of the 41 rows naming a branch, worktree, lane, landing, merge or commit (`grep "^| GP-" … | grep -ic`). The steer calls these reference-configuration guarantees, and the authority table assigns them to workspace infrastructure. Listing them in Wayfinder, even as candidates, restates what a component owns. It also gives the git provider's guarantees the ecosystem standing that steer §7 withholds: "Do not automatically elevate them into universal engine semantics."
*Settled by:* classifying the 41 rows into the steer's three categories before any of them is placed. Only the entries owned by no single component enter Wayfinder. The rest are allocated to their owner, and Wayfinder holds at most an `allocated_to` row.

**B. Two identifier schemes for one kind of thing.** If Wayfinder mints identifiers for guarantees while `spec-kitty-qa` mints `PP-` identifiers for promises, a user-observable guarantee could end up with both. The steer's warning about identifiers without ratification (§8) then applies twice.
*Settled by:* one rule. A guarantee a user can observe is a Product Promise and has only a `PP-` identifier. Wayfinder identifiers are for architectural guarantees only. One ratifier is named for each kind (3A question 4, my question 4).

**C. Whether candidates belong in `architecture/` at all.** doc-kitty's convention says "Architecture describes the present", and 3A quotes it. Unratified guarantees are plans, not the present. They belong under `plans/` as `draft` until ruled.
*Settled by:* the product owner's answer to which act makes a page `active` (3A question 2, my question 3). Until that answer exists, nothing in `architecture/` should be anything but `draft`.

## What I would ask the product owner to add

One sentence in the founding ADR `0001-precedence-and-home-records`: "Wayfinder restates nothing a component owns; a reference-configuration guarantee is allocated, not listed." With that sentence and A to C settled, the two shapes are the same repository.
