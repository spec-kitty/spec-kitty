---
doc_status: draft
updated: '2026-11-29'
---

# 3A. Rebuttal to 3B

The two papers agree on more than they dispute: a new repository, doc-kitty, the founding records, an authority index, pointers and no restatement, drafts kept from agents. 3B adds a fact I did not have and which strengthens the case: the planning and QA repositories are private. I answer its three strongest points, then say what is left.

## 1. F1: "the seventh place has already been built once"

Accepted as evidence; I conceded it. 3B's own conclusion is the right one: "Only different rules would change that outcome." The rules that differ, taken from both papers:

- The planning site's records are "not binding" until ratified through a queue nobody ran. Wayfinder's founding records are product-owner statements on the day they are placed.
- That site had no reader obliged to cite it. Wayfinder's first use is fixed: the seven supersessions of A/18 section F cite it.
- That site described surfaces. Wayfinder describes none.

What F1 does not show is that a small site fails. It shows that an unratified, uncited, descriptive one did. I add one obligation 3B leaves out: the planning site is marked historical in the same act, or F1 repeats with two sites.

## 2. F3: a fourth assurance vocabulary without a ratifier

This point is right against my paper as written. I proposed bringing GP-01 to GP-41 and the AC rows in as candidates. **I withdraw that.** Of the 41, 14 are stated on git and 6 in git or nine-lane wording (A/17 section 5.1); those are reference-configuration guarantees and belong to the component that provides the configuration. Listing them in Wayfinder would do what the steer warns against: raise them towards universal semantics.

**Narrowed position:** Wayfinder states only guarantees no single component can own, as 3B's row 4 says, and every one is `draft` until ratified. The catalogue stays in A/11 as evidence.

What I keep: the quality attributes of steer section 9 and the seven fitness criteria of direction section 9. They are product-owner text, owned by no component, and the response names them ("high level architectural Quality Attributes"). They are not a new vocabulary; they are the existing one without an address. 3B's four things have no place for them.

## 3. F4 and distribution by "a line in its charter and its agent guide"

3B's mechanism is a pinned link checked by `check-links`, and 3B marks its own limit: links catch dead pointers, not contradictions. I accept the link as the minimum. It is not enough for the response's word "distributed". A link tells a repository that Wayfinder exists; it does not tell it which criteria are its responsibility, and nothing shows a criterion that no repository took up.

So I keep allocation: each cross-component guarantee names the repositories that owe a check, and a repository cites the identifier where it already cites promises. 3B's row 4 ("the owning repository of each check, a pointer to the check") is the same table read from the other end. The remaining difference is small: whether the pointer is written by hand in Wayfinder or generated from citations in the repositories. Generated is the form that does not go stale; doc-kitty's generated-section contract (ADR-0087, `active` [read]) already gives the stamp and drift gate. I adopt 3B's proposal to generate the authority index the same way.

## What I withdraw or narrow

- Withdrawn: importing the guarantee catalogue and the AC rows.
- Narrowed: "approved current architecture" is the authority index plus decisions in force, plus one page of the seven responsibilities quoted from the direction. No description of any component.
- Narrowed: reports. 3B's count (174 files in this assessment, 1,806 in the reconnaissance) and the build-exclusion route make moving them whole cheaper than I assumed. I no longer argue for selecting among them.
- Corrected: I did not check visibility. Wayfinder has to be public, and a public pointer to a private `PP-` identifier is opaque.

## What remains disagreed

1. **Founding records as `active` ADRs "from the day they are placed".** I disagree. The reconciliation found three sentences of the direction that do not survive as written (A/17 section 0, item 3), and the steer itself revises earlier readings. An `active` verbatim ADR gives every sentence force, and doc-kitty ADRs are immutable. I hold: verbatim in `context/` as `durable` records; ADR 0001 states what is adopted and in which reading. Settled by: the product owner saying whether the direction binds sentence by sentence.
2. **Quality attributes.** In (mine) or absent (3B's four things). Settled by question 1 of both papers, plus one more: are the steer's six principles and the direction's seven criteria Wayfinder content?
3. **Who ratifies cross-component guarantees.** 3B asks whether the Product Promise ratifiers do. I say no: `ratifiers.yaml` is empty, the store is private, and the steer assigns product guarantees to the product owner. Settled by a ruling; it must precede the first `active` guarantee.
4. **Planned design.** 3B allows it as an optional fifth section. The response asks for it first ("capture our planned design"). I hold it is required, as `plans/`, draft until decided. Settled by the product owner's reading of their own sentence.

## What would settle the rest

The first three supersession lines written in core. If they cite Wayfinder records and core's guide drops its restatements in the same change, the design works at either paper's size. If not, neither size matters.
