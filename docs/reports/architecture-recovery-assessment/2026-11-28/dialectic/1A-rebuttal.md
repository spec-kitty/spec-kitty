---
doc_status: draft
updated: '2026-11-29'
---

# 1A. Rebuttal to 1B

Profile: planner-priti. The papers agree on nearly every fact; they disagree on what the response asks for.

## 1. Their strongest point: migration selection (1B 2.1)

Agreed in full, and their count is better than mine. I wrote "at least nineteen"; they found 28 migrations with a 4.0.0rcN target, and a gate I did not read that requires targets to be monotonic (`tests/architectural/test_migration_order_manifest.py:60-71`). I withdraw my number and take theirs.

We differ on the label. 1B calls a change to the selection rule "general remediation inside the freeze". I called it an exception the product owner must grant before the tag (my question 6). Neither of us can grant it. I narrow my position to this: **without that exception, releasing `main` as 3.x is not viable, and I do not recommend it.** The rule change is one comparison, but it sits in the authority for what has run on a user's project, and it would be made for a line that then closes.

## 2. Option C: declare v3.2.7 final (1B section 3)

This is where the text decides, and I do not think C survives it. The response says: "After the 3.X final cut ( non-RC release if viable and functional ), we cut to the 4.X cycle" (`A/direction/steer-2026-11-29b.md`). v3.2.7 is already cut and already a non-RC release. A condition "if viable and functional" has nothing to test on a release that shipped in September. The condition only has meaning for code whose viability is in doubt today, and that is `main`. The same sentence corrects a tag the plan put on `main` ("the tag before the freeze should be the latest 3.X release, not the first 4.X"). 1B concedes that under C "non-RC release" becomes "a declaration instead of a cut".

C is still the cheapest act on the table, and 1B is right about that. If the product owner answers their question 1 with "v3.2.7 may be declared final", I have no remaining argument for cutting.

## 3. The label and option D (1B 2.6, section 3)

Conceded as fact: `main` removes commands, and a `<4` constraint or an unpinned upgrade would deliver a breaking change under a minor number. 1B adds the sharper form: the stable channel is what protects 3.2.7 users today. I had argued the opposite, that they are owed the fixes. Both are true of the same users, and I have no usage evidence to weigh them. Nor does 1B.

D is internally the cleanest: every comparison already assumes 4. But 1B states its cost exactly: "not the first 4.X: no". It takes the one instruction the response gives about the number and reverses it. That is the product owner's to offer, not ours to choose. I rank it below A and C for that reason.

## 4. What I withdraw or narrow

- **Withdrawn:** "nineteen" migrations; it is 28.
- **Withdrawn:** my bar line "no worse than 3.2.7" as sufficient for the two consolidation defects. 1B notes #7300 and #7887 were found on the 4.0.0 line. Whether 3.2.7 has them is not established by either paper. If they are regressions, my own bar line 4 fails and no stable release follows.
- **Narrowed:** the fallback. I proposed a 3.x candidate if the bar fails. A published candidate meets the same selection rule and the same release gate (1B 2.4), so it is no cheaper. The fallback is an unpublished tag on the stop commit. That is 1B's option C for `main`, with one difference: I would name it in the 3.x series, as the response asks, and 1B would give it no version.
- **Kept:** candidate users are not "offered a newer 3.x"; they are stranded on rc8, which both papers say. Kept also: the pins are checked only at a bump (1B 2.5 confirms).

## 5. What remains disagreed, and what settles it

| Disagreement | Settled by |
|---|---|
| Does "the 3.X final cut" mean a new release of `main`, or may v3.2.7 stand? | the product owner, one sentence (1B question 1, my question 1) |
| Is the selection-rule change an acceptable exception? | the product owner (my question 6); an architect's statement of its form first |
| Stable bar: "no worse than 3.2.7 plus a proven upgrade" (mine) or "no open data-loss P1, every type completable or removed" (theirs) | whether #7300 and #7887 reproduce on 3.2.7; one run each, not authorised here |
| Whom a stable 3.x serves | download figures by version for 3.2.7 and the candidates; neither side read them |

Agreed by both: the stop does not wait for a release. The freeze begins at the stop commit, tagged, whether or not anything is published.
