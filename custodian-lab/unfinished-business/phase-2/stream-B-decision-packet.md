# Stream B decisions 2–10: decision packet (13 Dec 2026)

Sorted per Operation Second Watch §7. Evidence: `stream-B.md` and the #8177 / #8178 / #5411 issue records.

## A. Needed to unblock current Core restoration (operator ruling requested)

| # | Decision | Options | Lab recommendation |
|---|---|---|---|
| 3 | Asset precedence contract: `mission_packs` sits **above** user-global in what `next` runs today. That contradicts `docs/api/missions.md` and the 2.0.0 changelog. Includes the built-in restriction and malformed-config behaviour. | (i) ratify the running order and correct the docs; (ii) restore the documented order (a behaviour change) | Reconcile against the K5 ruling (explicit > project > user-global > distribution). If mission packs are project-scoped, (i) is consistent with it. Ruling needed before any behaviour change; #8190 deliberately preserves current behaviour. |
| 7 | Project resolution in a git submodule without its own `.kittify/`: is the enclosing superproject the Spec Kitty project, or is there none? | enclosing project / no project / refuse | Ties to #5411's three contexts. #8193 preserves current behaviour (the submodule's own git root). Ruling needed before any change. |
| 8 | Charter resolution from inside a submodule | follows 7 | Decide together with 7. |
| 9 | `get_status_read_root` inside a submodule | follows 7 | Decide together with 7. |

## B. Relevant to the deferred Events undertaking (park; no ruling needed now)

| # | Decision | Note |
|---|---|---|
| 2 | Force vs fold continuity on terminal lanes, including the late `in_review → planned` that reopens a done WP whether forced or not | Part of #8177 / Option A (spec-kitty-events#331, parked). The K5 framing stands: force is not authority to apply stale transitions. |
| 4 | `StatusEvent.reason_source` ownership | Events contract field |
| 5 | Ownership of the lane and subtask vocabularies (Core vs Events) | Events boundary |
| 6 | Events 11.5.1 parser strictness at the next lockfile bump | Settle when the lock moves; #8182 is verified on 11.5.0 |

## C. Routine, covered by delegated engineering authority (no ruling sought)

| # | Decision | Disposition |
|---|---|---|
| 10 | Landing order of #8182, #8190 and #8193 | All three are independent and merge clean in any order (verified by review). The landing run decides. |
