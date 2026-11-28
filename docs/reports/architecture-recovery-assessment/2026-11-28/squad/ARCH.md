---
doc_status: draft
updated: '2026-11-28'
---

# Squad review, lens ARCH (architecture)

Reviewer ARCH, profile `architect-alphonso` (its verb "decide" yields to the envelope: this file recommends; the architect decides). Checked at head: core `/home/user/spec-kitty`, `EV:` = `spec-kitty-events` (`646e330b`), `CH:` = `spec-kitty-charter` (`06cdfbe94`), `OP:` = `spec-kitty-open-packs`. Java was read statically; nothing was built or run. Tags: [read] mine at head; [inferred] my synthesis. All 17 findings are in `ARCH-findings.csv`.

## 1. Verdict

1. The revised target is coherent in its core: one ledger, decisions recorded and git facts observed, one operation per transition, four kinds of state. I would act on that.
2. It is **not yet one design at the two service boundaries.** The assessment opened the charter repository in one record; three target statements contradict accepted records there.
3. **The lifecycle definition "as data" already exists and has an owner.** Charter decided it, has a schema for it, and the foundation pack ships it. The assessment counts three copies of the lane machine; there are four, and the fourth is the target. Decision D36 is posed on a wrong premise.
4. **The open point is framed too narrowly.** Both repositories accepted, on 2026-11-06 to 2026-11-08, a ledger written as a blob on the Mission's own branch by a commit from git objects, with no checkout. That is neither (B) nor (D) as `13` describes them, and it removes most of (D)'s stated cost.
5. **The choice can be deferred behind a port that already exists** in the write contract (`destinationRef`). Step T8b can be split so that binding the service does not wait for D1.
6. **A date matters more than the plan shows:** the `mission-write` contract is one step from 1.0.0 in a shape the target would break in five ways.
7. Events owns today less than the target gives it: it relays rows the CLI builds, under core's lock, into core's file, judged by a hand port of core's table.
8. Two constraints that carry Human in Charge (AC-24, AC-26) are weakened by the extension and are not listed as changed.
9. Nothing here overturns the sequence of `14` up to T6. T7, T8a, T8b, T10 and T12 change.
10. Confidence: high on 3, 4 and 7 (read in records and code); medium on 5 and 6; medium on 8.

## 2. Coherence of the target (question 1)

### 2.1 The lifecycle definition has an owner already (major, ARCH-01)

`13` §7 gives the work-package lifecycle definition to core, "as data", "one for all mission types". `14` D36 proposes that Events owns the format. Neither read the charter repository.

| Fact | Reference |
|---|---|
| Charter's accepted record makes a lifecycle its own declared, reusable state machine in a pack, kind `lifecycle`, with states, transitions, guards and emit actions | `CH:docs/adr/0050-mission-types-and-lifecycles-as-declared-state-machines.md:305-317` [read] |
| "The charter is the single source of truth for intent and declarations"; "running, wiring and enforcing the machine is the client's concern" | `CH:` same file `:213-218` [read] |
| A mission type references a lifecycle from a step; "a type may pick a lighter one" | `:324-328` [read] |
| The schema exists | `CH:contracts/packs/schemas/lifecycle.schema.json` [read: present] |
| The instance exists: nine states, `initial: planned`, no sentinel, guards by reference | `OP:packs/foundation/lifecycles/work-package.lifecycle.yaml:1-60` [read]; five guard files beside it |
| Core does not read it | no `lifecycle` kind in `src/charter/offering/artifact_kinds.py`; no `.lifecycle.yaml` reader under `src/` [read: grep] |

So there are four copies: core `status/wp_state.py`, the Python events package, Java `LaneMachine.java` ("ported from core's `WPState.check_transition`", `EV:service/command-cli/.../domain/authority/LaneMachine.java:10` [read]), and the pack artefact. The fourth is the intended target and is unused: incomplete extraction in the sense of R22.

**What the plan should do.** Restate D36: the format is Charter's `lifecycle` kind; the question left is who interprets it and how a Mission pins it. T7 becomes "retire three coded tables against the pack artefact", not "write a definition document". The corpus of (definition, stream, command, verdict) stays with Events.

### 2.2 Is the state set closed or data? (major, ARCH-02)

Three accepted positions pull apart.

| Position | Source |
|---|---|
| The nine state names stay | R24 as read by `14` D5 |
| "There is exactly one canonical wire/event lane vocabulary. This contract package owns that vocabulary"; status "durable" | `EV:contracts/lane-vocabulary.md:3, 14-19` [read]; the Java `Lane` enum |
| A lifecycle is swappable per mission type | `CH:` ADR-0050 decision 18; decision 21 notes that a lifecycle with other states "cannot be used by core without a change on that side" |

A generic interpreter over a closed enum is a table, not an engine (R10). An engine needs state names as data in the envelope and the fold. T6 fixes the envelope before this is decided.

**What the plan should do.** Add one decision before T6: is the work-package lifecycle selectable per mission type in 4.0. My recommendation: the format is data and the fold treats state names as data, knowing only `initial` and `terminal`; 4.0 ships one lifecycle; the events lane contract becomes "the registered default". The alternative (one fixed lifecycle) is cheaper and then T7 needs no interpreter.

### 2.3 Guards: the closed set against executable guards (major, ARCH-03)

`13` §8 draws guards from "a closed set of nine kinds", one of them open (`check_passed`); D27 stands on it. Charter's accepted record says a transition names guard artefacts, each `implemented_by` an executable asset or a closed built-in, run to a fixed interface, failing closed (`CH:docs/adr/0054-guards-are-enforced-checks-implemented-by-executable-assets.md:79-146` [read]). The pack ships them (`OP:packs/foundation/guards/review-approved.guard.yaml:6`, `implemented_by: builtin:review-approved` [read]).

An executable guard cannot run at the writer: the write service "never runs code from the repository it writes" (`EV:docs/adr/0007-write-service-commits-coordination-status-by-ref.md`, D-1 [read]). It runs in the core operation and reaches the ledger as a report. So `13`'s third class, "reported", is not the edge case. It is the extension mechanism, and it is "as weak as today's flag" until identity exists.

**What the plan should do.** Replace the three classes by four: built-in and ledger-pure (writer); built-in and git-observable (core operation); executable asset (core operation runs it; the report names the asset digest and its inputs); human report. D27 changes: the closed set is the list of built-ins, not of all guards. D28 gains weight.

### 2.4 Who answers "landed" to a reader that is not the CLI? (major, ARCH-04)

`14` rules that other systems consume through Events (D21) and that `done` and "landed" are derived from git by core (`13` §4, §9; D35). Then a consumer of the Events read API never sees `done`. The CLI and the read API give different answers for one Mission: a second derivation, which R25 forbids in spirit.

The read service can observe git: its accepted record reads the ledger from git objects (`EV:docs/adr/0008-*`, Accepted [read]), though the released build reads "no git state beyond the one `HEAD` file" (`EV:service/README.md:5` [read]).

**What the plan should do.** Give Rule L one owner. Recommended: the Events fold takes git observations as an input port and implements Rule L once; core's `decide` calls it. Otherwise say that the read API reports `approved` plus a witness and that every consumer must apply Rule L itself. This also sharpens D35: `done` is written by the one client, by the pack lifecycle (`approved -> done`, `OP:...work-package.lifecycle.yaml:63`) and by the events lane contract; deriving it touches three repositories.

### 2.5 Smaller pulls

| Id | Grade | Finding |
|---|---|---|
| ARCH-11 | minor | Events is not one fold itself: the write fold is "deliberately separate from the read service's `StatusReducer`" (`EV:service/command-cli/README.md:24-26` [read]), beside the Python `diary`. T6 or T7 should name the single fold inside Events |
| ARCH-12 | minor | `type.lock.yaml` exists in no repository [read: grep over core `src/` and `CH:`]. "Charter compiles it" is a capability on no record. Charter allows a read that aggregates a type with its lifecycle (ADR-0050 decision 19): the lock is a pinned copy of that read, written by core at `create`, digest in `mission.created` |
| ARCH-13 | minor | The lock must pin the lifecycle and the guard assets too. Otherwise a pack upgrade changes the rules of a Mission in flight, and "governed transitions" (R8) weakens silently |
Notes ARCH-14 (ordering) and ARCH-15 (the independence double move) are in the CSV.

## 3. The boundaries with the two services (question 2)

### 3.1 Events

| Responsibility the target gives Events | Today | Evidence |
|---|---|---|
| Envelope and registry | **partly**: accepted and in the Python package; the writer still appends core's flat rows "as the CLI built it" | `EV:contracts/mission-write/schemas/EventRow.yaml:2-7` [read] |
| Single writer of the ledger | **not yet**: no caller in core's status path; pin not vendored | `src/specify_cli/services/policies.py:56` (launchable) [read]; `write_service` is named only under `services/` and `status/write_service_protocol.py` [read: grep]; `pins/README.md:33` [read] |
| Append with an expected stream version | **not yet**: one `O_APPEND` under "the Mission lock core's Python writer takes"; no version in the contract | `EV:service/command-cli/README.md:11-13` [read]; no such field under `EV:contracts/mission-write/` [read: grep] |
| Write to a ref with no checkout | **decided, not built**: `coordination_ref_commit` is refused "until migration step 4" | `EV:.../application/write/WriteLocation.java:13, 27` [read] |
| Generic interpreter of ledger-pure guards | **not yet**: a hand port; it reads task frontmatter | `LaneMachine.java:10`; `adapter/out/mission/DiskMissionFacts.java`, `Frontmatter.java` [read: present] |
| Fold and read API | **partly**: read service `service-v0.1.0-rc.1`, pinned for CI only, never launched | `pins/README.md:28-31` [read] |
| Mission-level events; attachments; two identity fields | **not yet**: types registered, no writer; attachments on no record; one `actor` string | `EV:contracts/mission-write/schemas/RequestContext.yaml:30` [read] |
| Corpus owned by Events | **reversed today**: core is the oracle | `EV:service/core-pin.json` ("write-core-parity oracles") [read] |

**Transitional copies and their ends.** The Python appenders and `wp_state.py`: until core's status path calls the launcher (T8b). Core as parity oracle: until the corpus is keyed on the lifecycle artefact. The writer's frontmatter read (against AC-29): until `wp.created` is authoritative (T6).

**What "ready" must mean for T8b.** A `service-v*` release that (1) serves the ref-commit surface, (2) carries a write contract with the fields of 3.3, (3) is pinned in `pins/`, (4) is started by the launcher from the one operation with named refusals, (5) passes a corpus that Events owns and core runs as a required check. Today: (1) to (3) and (5) are open; the launcher of (4) exists unbound.

### 3.2 Charter

| Responsibility | Today | Evidence |
|---|---|---|
| Packs, kinds, validation | **owns** | `service-v0.1.0-rc.3`, `contract-packs-v0.1.0-rc.2` tags [read] |
| Mission-type content, lifecycles, guards as declarations | **owns the declaration**; core does not consume it | 2.1 |
| Activation | **partly, and the two repositories state authority in opposite directions** | below |
| Serving core at run time | **not yet**: policy `launchable=False`; no pin; contract `0.2.0-SNAPSHOT` | `src/specify_cli/services/policies.py:58` [read]; `CH:contracts/charter/openapi.yaml:4` [read] |

**Activation authority (major, ARCH-08).** Charter: "the local `activation.yaml` is the source of truth. It acts as a write-through cache"; "local wins, visibly" (`CH:docs/adr/0033-local-active-charter-is-source-of-truth.md:56-63` [read]); the local service "works offline" (ADR-0034). Core's own guide: after the cutover "the charter service is authoritative for activation and the activation ledger is its mapped local copy" (`CLAUDE.md`, citing core ADR `2026-10-16-1` [read]). The target says each service owns one store and "the CLI refuses with a named code when it is absent" (AC-33). For Charter that sentence has no single meaning yet.

**What the plan should do.** State AC-33 per service. For Charter I recommend: the tracked file is the authority for what is in force; the service owns pack content and resolution. That keeps AC-26 (3.4 below) and agrees with ADR-0033. D6 and D19 should carry this question; T12 waits for it.

**"Ready" for T12:** a service release on a contract declared stable, a pin, `launchable=True`, the switch gate of `CH:` ADR-0059 green, and the authority question answered. **For T7, Charter need not be running:** the lifecycle and guard files are pack content. Core can read them from a fetched pack tree now, as a transitional reader that ends at T12.

### 3.3 The write contract is about to freeze in the old shape (major, ARCH-06)

`mission-write` is `1.0.1-SNAPSHOT`; "no `1.0.0` was ever cut"; after 1.0.0 a closed-response change is a major (`EV:contracts/mission-write/CHANGELOG.md:6-20`; `EV:` ADR-0007 header [read]). Its schemas take their source from core's status package (`x-source: src/specify_cli/status/...` in eight schema files [read]). The target needs: commands or enveloped events instead of relayed rows; principal and agent; an expected stream version; the override as its own event instead of `force` on a row; attachments; the lifecycle definition as an input. Each is a breaking change after 1.0.0.

**What the plan should do.** A decision for now, before T8a: hold `mission-write` below 1.0.0 until D28, the envelope and the lifecycle input are settled, or accept a planned 2.0. T8a as written ("an Events release") would otherwise freeze the transitional contract. Depends on Events; costs nothing to decide today.

## 4. The open point (question 3)

### 4.1 The framing misses the option both repositories already accepted (major, ARCH-05)

`13` §5 offers (B) one ledger ref per repository, (C) a service store, (D) a tracked file on the Mission branch, and cites `EV:` ADR-0007 as the fit of (B) with R22. ADR-0007 does not decide (B). Its ref is `refs/heads/<coord>`, a branch; its mechanism is a commit built from git objects with a compare-and-swap, touching "no index, working tree or worktree". Core's records of the same set say that a default Mission has one topic branch, which is also its coordination branch (`docs/adr/4.x/2026-11-06-3-*.md:65-74` [read]), and that its committed ledger is the blob on that branch (`2026-11-06-6-*.md`, D-1; status Proposed [read]).

That is a distinct option. Call it **(E): the ledger is a blob on a Mission-scoped branch, written by the service from git objects; nobody checks that branch out.** Two variants: (E1) the Mission branch itself; (E2) a sibling branch per Mission.

| | (B) repository ref | (D) file, checked-out branch | (E1) Mission branch, no checkout | (E2) sibling branch |
|---|---|---|---|---|
| Travels with a pull request of the Mission branch | no | yes | **yes** | no; an ordinary branch beside it |
| Push allowed where the Mission branch is | separate question | yes | **yes, same ref** | same prefix: likely |
| Fork carries it | only if pushed | yes | **yes** | yes, as a branch |
| Checkout lags its own head | n/a | yes | **no**, under choice 2 of `04` the Mission branch is not checked out | no |
| Commits on the branch that carries code | none | one per event | one per event, each touching the ledger path only (observable from git) | none |
| Stale copy inside work-package branches | none | yes | yes; today's sparse exclusion stays | none |
| Record of a Mission after its branch is deleted | kept | in the target tree | in the target tree | lost unless archived |
| Unrelated Missions contend on one ref | **yes** | no | no | no |
| On an accepted record | no | no | **yes** | today's explicit `coord` |

Under (E1) the lagging checkout that `13` charges to (D) is gone. What stays is real: interleaved ledger commits, the stale copy, and post-landing events against a protected target. (B) has a cost `13` does not list: every event of every Mission swaps one ref.

**What the plan should do.** D1 names four options, not two. P11 measures (E1) and (E2) as well. I do not recommend one here; (E1) deserves to be the incumbent, because two accepted records and the contract's `destinationRef` already encode it. [inferred]

### 4.2 Deferring the choice (major, ARCH-07)

The location is three values: the ref, the path of the stream in its tree, the refspec that `sync` pushes. The contract already carries the first (`EV:contracts/mission-write/schemas/RequestContext.yaml:25, 67` [read]); core ADR `2026-10-22-1` D-6 calls storage a port (`:139` [read]). Rule L does not depend on it. Rule D holds everywhere if restated as "the attachment is in the same commit and tree as the row".

So T8b splits. **T8b-i:** bind the service with the ref-commit surface at the location the accepted records name. It waits for Events' migration step 4, not for D1. **T8b-ii:** move the location if D1 says (B) or (E2): a change of three values and one copy of history. Only T9's bookkeeping definition, `sync` and the extent of T11 wait for D1.

`14` §5.3 says no step "finishes the present strangler path". Step 4 of that path is in flight in Events and is intended architecture (R22). The sentence should go.

## 5. Safe now, and bets (question 4)

**Hold under every open decision; act now.** Rule L and "decisions recorded, git facts observed" (owner per ARCH-04). One operation per transition: S1 to S5 and S6a. No committed projections; no runtime fields in frontmatter. T16 to T18. With one named dependency each: one envelope and one stream per Mission (Events; state names per ARCH-02); two identity fields, additive (Events contract; one client); the pack lifecycle artefact as the one definition (Charter's schema only, no running service).

| Bet | What it bets on |
|---|---|
| (B) | pushability; contention on one ref; against two accepted records |
| The interpreter at the writer | Events accepting a format Charter owns; the definition reaching a resident process |
| "Closed set of nine guard kinds" | contradicts `CH:` ADR-0054 |
| `done` derived (D35) | three repositories and the one client |
| Attachments in the ledger tree; `type.lock.yaml` compiled by Charter | on no record of either service |
| AC-33 for Charter | the authority direction of 3.2 |

## 6. Principles and constraints (question 5)

| Id | Grade | Weakened silently | What to do |
|---|---|---|---|
| ARCH-09 | major | **AC-24** ("only `land` writes the target, and only to a commit an acceptance event names") is not in `14`'s list of changed constraints. Rule L accepts a forge landing of an unaccepted tip as "reported, not refused". Human in Charge at landing then rests on forge settings | Restate AC-24 in two parts: the tool never writes the target otherwise; a landing the tool did not make is observed, reported, and blocks `close` until a named human accepts or overrides |
| ARCH-10 | major | **AC-26** ("a change of the rules in force is a committed diff made by a human act", verified by rebuilding a bundle) loses its verification when the daemon serves every read. Charter allows a registration to replace a whole pack (ADR-0065) | Keep AC-26 by pinning pack ids, versions and digests in the tracked activation file; the service refuses a digest mismatch |
ARCH-16 (the single writer holds per clone only) and ARCH-17 (one schema couples three repositories) are in the CSV.

## 7. Limits

- Charter records 0033, 0050, 0051, 0054 were read in part, the rest by title. Precedence and the organisation floor were not checked.
- Core ADRs `2026-11-06-4` to `-6` are Proposed; `EV:` ADR-0007 and ADR-0008 are Accepted.
- What would change my recommendations: a ruling that the work-package lifecycle is fixed (2.2, 2.3 shrink); a P11 result that the push of an extra ref is unproblematic and that contention on one ref is cheap (4.1 favours (B)).
