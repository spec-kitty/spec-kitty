---
doc_status: draft
updated: '2026-11-29'
---

# Topic 1, side 1B: rebuttal

Profile `reviewer-renata`. This answers the three strongest points of 1A-position.md. Each re-checked item says what I ran or read.

## 1. "The tag before the freeze is the stop commit of `main`; the 3.2.x line is not a tag before that freeze" (1A §1)

This is a strong point, and I accept half of it. The freeze is a freeze of `main`, so the stop has to be a tag on `main`'s stop commit. My option C already tagged that commit; we agree on where the tag goes. We disagree on what the tag is: a published stable 3.x release, or a tag with no release.

The record 1A cites cuts the other way on the second half. Core's charter, the binding document, says: "**3.x** — Closed. The last release was **3.2.7** (2026-09-10). The planned 3.3.x cycle was retired … without shipping" (`.kittify/charter/charter.md:522` [read]). So "the latest 3.X release" already has a recorded referent. Releasing a new 3.x from `main` reopens a line the charter closed, and by the charter's own rule that needs a charter version bump (1A concedes this, §2). That is not a reason against 1A's reading. It does mean the two readings are equally textual, and only the product owner can choose between them (my question 1 and 1A's question 1 are the same question).

## 2. "A stable 4.0.0 puts the major on the implementation the steer declines to commit to; a 3.x stop keeps 4.0.0 for the Charter-integrated release" (1A §1)

I accept this, and I **withdraw option D as my fallback**. The steer's "not committed to the existing 4.0.0 release trajectory" (steer §1) weighs against spending 4.0.0 on the present code. A/18 C.4's naming problem also resolves cleanly under 1A: the next candidate would be `4.0.0rc10`. 1A's question 3 (cut `4.0.0rc10` from the same content straight after) also removes most of my §2.3 point: candidate users would not be stranded on rc8.

## 3. "Stable users get 12,346 commits they never received, and the cost is two code changes" (1A §1, §4)

This is the core of 1A's case. I narrow my objections, but I do not withdraw them.

**Withdrawn or narrowed:**
- Pins (my §2.5): withdrawn as a cost. They are checked only when a pin is bumped (`pack_vendor.py:116-131`; `services/vendor.py:189-191`), as 1A shows.
- `merge` (my §2.6): withdrawn in part. It still resolves as a hidden alias of `consolidate` (`cli/commands/__init__.py:298-300, 565` [read]). The dashboard and hosted removals stand; 1A concedes them.
- Migration edits (my §2.1): narrowed. 1A's repair is one selection rule plus an ADR amendment, not editing shipped migrations. I accept that form.

**What remains disagreed:**
- **The rule change is product code in the upgrade engine, written under a freeze, for a line that then closes.** The bound exists to stop `upgrade --target X` from applying work it then stamps as X (#6431, `registry.py:115-119`). Any exception for a lower-numbered successor has to keep that guarantee on every later 4.x upgrade, from projects stamped 3.x that the new rule touched. That makes it the first freeze exception before the freeze begins, on the engine with the most recorded fragility.
- **The bar lets known data-loss defects through.** 1A's bar line 4 asks for "no worse than 3.2.7", and its maintenance branch takes "defects where the CLI reports success while it loses, overwrites or strands local work" (§5). #7300 and #7887 are exactly that class. Both are open P1s found on the 4.0.0 line, after 3.2.7 [live: `gh api`, created 2026-11-06 and 2026-11-26]. A 3.2.7 user who upgrades gains `consolidate` and with it these defects. So the stable release would ship with its own maintenance branch's first two obligations already open. That is the expanding programme the steer rules out, on a second line, with a second nightly target (1A §5 concedes the nightly cost).
- **The benefit has not been measured.** Neither side has usage figures (1A concedes this, §"What I concede").

## Where I now stand

Tag the stop commit of `main` and start the freeze there. This is 1A's own fallback when its bar fails (1A §3, last paragraph), so we agree on the default. Cut `4.0.0rc10` from the same content if candidate users should not wait. Publish a stable 3.x **only if** three things hold before the tag:
1. the upper-bound rule is granted as an exception and keeps the #6431 guarantee;
2. 1A's bar line 2 passes on the built wheel;
3. #7300 and #7887 are either fixed by exception or named as release-blocking.
I reject 3.x without those conditions. I no longer offer 4.0.0 stable.

## What would settle it

- The product owner's answer: does "the latest 3.X release" mean a new release from `main`, or v3.2.7 as the charter records it?
- One run of 1A's bar line 2 (a project stamped 3.2.7 upgraded by a 3.x-numbered wheel with the rule change, then by a 4.0.0rc10 wheel), showing every step "already in place" at both points.
- PyPI download counts by version, stable against candidate.
- A ruling on whether #7300 and #7887 block a stable label.
