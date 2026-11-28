---
doc_status: draft
updated: '2026-11-28'
---

# Squad review, lens PLAN: the sequence of `14` section 5

Reviewer PLAN, profile `planner-priti`. The profile produces work packages; the envelope forbids them, so this proposes changes to a sequence only. Nothing is scheduled; the architect decides. Tags: [read] and [executed] are mine at head; [relayed] is from the named deliverable; [inferred] is my synthesis. The brief names "T1 to T21"; `14` has T1 to T20, with T8 in two parts (21 rows). I reviewed those.

## 1. Verdict

1. The order of `14` is sound in its logic: tests and surfaces before structure, identity before independence, guards moved once. I would keep it.
2. It is not yet a plan against the two services. "Waits for an Events release" hides three different bars, and only the lowest is close.
3. The write service is released (`service-v0.1.0-rc.2`) but not pinned and not called by any status path. It writes today's file format, not the target ledger.
4. T6, T7, T10 and T11 are marked as not waiting for a service. Each does: T6 for an events package release, T7 for an interpreter nobody has built, T10 for a type-lock compile the Charter repository does not name, T11 for a read service that reads the ledger.
5. T12's verification (corpus equivalence) contradicts the Charter repository's own accepted sequencing, where the design is the oracle and core integrates last.
6. T1 as revised is no longer free: two items moved into it had named consumers in the first edition.
7. The plan has no release cut. Under D22 and "no general release ships both shapes", 4.0.0 general availability waits for capabilities in two other repositories that do not exist yet.
8. Work is in flight in Events (coordination write by ref, the writer cut-over) that `14` section 5.3 says nobody should finish. Nobody is told.
9. About half of the sequence can start now: T16a, T17, T18, T1 (narrowed), T2, T3, T4, T5, T13, T19's additive part and every probe.
10. Fourteen findings: nine major, four minor, one note (F1 to F14; grades in section 5). Confidence: high on the readiness facts, medium on the proposed splits.

## 2. What "ready for use" must mean, and the distance today

Checked on 2026-11-28 by static reading.

| Bar | Needed by | Must mean | State today | Distance |
|---|---|---|---|---|
| **EV-0** events package | T6 | a PyPI release of `spec-kitty-events` with the disposed vocabulary and one envelope; core's range moved | core requires `>=11.3.0,<12` (`spec-kitty:pyproject.toml:80` [read]); latest tag `v11.3.0` [executed `git tag`] | one ordinary release; a major if kinds are removed |
| **EV-1** bind the writer as it is | T8a | a service tag carrying `command-cli` for four targets and the jar; `mission-write` at a released, non-snapshot version; the pin vendored with attestation; the launcher called from the status path; core CI conformance green against the pin; refusal codes shown | `rc.2` (2026-11-01) builds `native-command-cli`; `rc.1` does not [executed `git show <tag>:.github/workflows/service.yml`]. Contract is `1.0.1-SNAPSHOT`, "not yet released", meant for `rc.3` (`spec-kitty-events:contracts/mission-write/CHANGELOG.md:6-27` [read]). Core pins only the read service (`spec-kitty:pins/README.md:28-33` [read]). `ServiceLauncher` is imported only by `cli/commands/service.py:44` [executed grep]. The binding "at the lane-transition cut-over (#6195)" is not made (`src/specify_cli/status/write_service_protocol.py:11-13` [read]). `coordination_ref_commit` is refused until "migration step 4" (`spec-kitty-events:service/command-cli/README.md:19-21` [read]) | near: one release candidate, one pin, one binding. Serves Missions without a coordination branch only, until step 4 |
| **EV-2** interpret a definition | T7 | a published schema for the lifecycle definition; a generic interpreter; a corpus owned by Events; principal and agent in the contract | guards are Java classes ported "at the pinned core commit" (`service/command-cli/README.md:25-27`; `domain/authority/Guards.java`, `claim/ClaimRules.java` [read]); the pin is core `512567ee` (`service/core-pin.json` [read]). No principal field in `contracts/mission-write/schemas` [executed grep] | not started; needs D28 and D36 first |
| **EV-3** the target ledger | T8b, T9, T11 | one stream per Mission with an expected version; storage at the decided location; a judge for the join at `sync`; an upcaster for status rows and an adoption event; attachments (under B); the read service reading that ledger and usable by consumers | no hit for expected version or attachment in `contracts/mission-write` or `service/command-cli/src/main` [executed grep]; upcasting exists in the Python package only (`src/spec_kitty_events/cloudevents/_upcast.py`). The read service is pinned "for CI conformance only: the CLI never launches it" (`pins/README.md:30-31`) | far; waits for D1 |
| **CH-1** the charter switch | T12 | per the Charter repository: the service answers the cutover reads and writes from its own domain first; then core vendors the generated client, builds the proxy and runs a per-operation shadow (`spec-kitty-charter:docs/adr/0055-*.md`, D1 [read]); a pin; a launch policy | tags `service-v0.1.0-rc.3`, `contract-charter-v0.2.0-rc.3` [executed]; contract `0.2.0-SNAPSHOT` at head. In core: no pin; `CHARTER_SERVICE = ServicePolicy(... launchable=False ...)` (`src/specify_cli/services/policies.py:58` [read]); 529 import lines of `charter.*` in `src/specify_cli` outside the two `api` seams [executed grep] | medium to far; phase 2 has not started in core |
| **CH-2** mission types compiled | T10 (final form) | the Charter service compiles a mission type into the lock that `decide` reads | no mention of a type lock under `spec-kitty-charter/docs/adr`, `contracts` or `service` [executed grep; one hit is an unrelated scenario file] | not planned there, as far as reading shows |

## 3. The partition (R29)

| Class | Steps and probes | Note |
|---|---|---|
| **Now** | P2 (on paper), P3, P5, P6, P7, P8, P10, P12, P14, P15, P16; the local part of P1, P9, P11; P4. T16a (register, freeze), T17, T18, T2, T3, T5 (S1 to S5, S6a), T13, T1 narrowed (finding 6) | P10 and P4 have calendar lead time: start first |
| **Now, with a transitional arrangement** | **T4**: both guard evaluations for one release candidate; needs an open-packs pin bump, not a service. **T19**: additive fields, then report-only independence; ends at a client release. **T10**: only if core compiles the type lock itself until CH-2; end: T12 or a later named step | T10's arrangement is not named in `14` |
| **Waits for Events** | T6: EV-0. T8a: EV-1. T7: EV-2. T8b, T9 (attachments, acceptance events), T11 (produce seam removed "after the read service reads the ledger"): EV-3. P13 in full: the service-side upcaster | P2 needs a draft of the definition, which has no owner (D36) |
| **Waits for Charter** | T12: CH-1. T10's final form: CH-2. T14 follows T12 | |
| **Waits for a decision** | everything: D17 (probes), D33 (T16b). T19, T7: D28. T7, T8b: D36. T6: D35, D31. T8b, T9, T11, T14, T15, T20: D1 with D2 and D30. T9: D3, D29, D18, D12, D13, D32. T11: D8, D15. T12: D6, D7, D19. T13: D10. T14: D9, D24 | D17 and D33 are the only two that stop tomorrow's work |

## 4. Step by step

Rows only where `14` or `07` leaves something open; T2, T3, T4, T9, T13 to T15 and T20 stand as written. T17 and T18 stand, with an unstated cost in CI time (F7). "GP" is the guarantee catalogue of `11`.

| Step | Product works after | Prerequisites | Deletes | Verify (GP) | Reverse | Finding |
|---|---|---|---|---|---|---|
| T16 | yes, no product code | D33 gates all of it; the rules live in the internal pack, so an open-packs change and pin bump | nothing; freezes four ratchets | the register itself | yes | F7 |
| T1 | **not shown** for the two additions | "nothing" is wrong | copies; the frontmatter mirror; committed `status.json` | none named | revert | F6 |
| T5 | yes; API callers may be refused | T2, T17; a client release for S3 | second executor, second claim path | GP-20 door table | revert | F8 |
| T19 | yes | D28; T5; **an external client release** between report and enforce | nothing | S-09, S-29 | additive: drop the field | F9 |
| T6 | yes, with a name-preserving fold | EV-0 (unlisted); P8; D35; T5 | `decisions.events.jsonl`, sentinels, `meta.json` authority | GP-18, 19, 23, 24 | not cheap after a release candidate is consumed | F3 |
| T7 | yes | EV-2 (unlisted); D36; T19 | core's legal-edge tables | Events corpus; AC-31 | pin back | F2, F4 |
| T8a | yes | EV-1 | nothing | S-28 | unpin | F1 |
| T8b | two shapes from here | D1, P11, P13, T7, T8a, EV-3 | Python appenders | GP-21, 22 | format field | F1, F5 |
| T10 | yes | T4, T6, **CH-2 or a transitional compiler** | run cursor, engine, four definition generations | GP-27, 28 | revert before release | F10 |
| T11 | one shape again | as listed; **a tagged last release with `consolidate`**; EV-3 for the read side | the old shape, 5,000 tests, 29 gates | all GP of `11` §2.1 on the new shape | not after release | F11 |
| T12 | yes, behind a shadow | CH-1; D6, D7, D19 | Python charter, 490 test files | **restate** (F12) | revert until switch | F12 |

## 5. Findings

### Major

**F1. "An Events release" is three bars; split T8.** (`14` §5.1 rows T8a, T8b; O77.) EV-1 is near and independent of D1. EV-3 is far. `14` puts the deletion of the Python appenders, which ends the period of two writers and satisfies AC-33, behind D1, P11, P13 and T7. Proposed: **T8a** stays (pin, launcher, refusal codes). **T8b-1**: the service is the only writer at today's location for new and old Missions; the Python appenders go. **T8b-2**: storage moves to the decided location, with `sync`. Only T8b-2 waits for D1. Under (D), today's location is close to the target, so T8b-1 is most of the work. Cost: T8b-1 serves Missions with a coordination branch only when Events finishes "migration step 4" (see F5).

**F2. The Java writer already holds a rule set, ported from a pinned core commit.** (`service/core-pin.json`; `service/command-cli/README.md:25-27`.) T5 (S6a: evidence flags lose effect), T19 (independence) and T6 (vocabulary) change core's rules before T7 replaces both copies by one definition. Between them, either the Events parity oracle goes red, or its pin lags, or a bound service (F1) judges by older rules than core. Proposed: each of T5, T19 and T6 lists its Events-side change and the move of `core-pin.json`; or, if T8b-1 is refused, state that no binding happens before T7.

**F3. T6 is not "now".** (`14` §5.1 row T6; §5.3 "proceed regardless".) The envelope and the registry belong to Events (`14` §2). One envelope and a disposed vocabulary are a change to the published package and to `mission-write`. T6 waits for EV-0, and its consumers (`fleet-kitty`, `spec-kitty-planning`, the orchestrator [relayed `07` T6]) read the new rows one release candidate later. Proposed: mark T6 "waits for Events: package release"; split T6a (new Mission-level events written from the T5 operations, additive, now) from T6b (kinds removed, a major of the package).

**F4. T7 is the real critical path, and it runs through another repository and an external client.** T7 waits for D28, D36, T19 and EV-2. T19 enforces only "after a client release" of `spec-kitty-orchestrator`. Proposed: T7 depends on S7 (the two identity fields exist) only, not on S6b enforcing; and the request to Events for EV-2 (definition schema, interpreter, corpus) is made as soon as D28 and D36 are ruled, since it is the longest lead item that no probe shortens.

**F5. Live work in Events conflicts with §5.3, and nobody is told.** `14` §5.3: "none finishes the present strangler path". Events accepted ADR-0007 on 2026-11-08 (the write service commits coordination status onto the branch ref) and is preparing `rc.3` for the writer cut-over (`contracts/mission-write/CHANGELOG.md:8-27`). The coordination branch goes under both (B) and (D) (`14` §5.3, T11 row). So the coordination-ref write is work on code that the plan deletes under every outcome, while `checkout_append` survives under (D). Proposed: one explicit choice for the architect, before more is built: (i) let step 4 land as a transitional arrangement ending at T11, which makes F1's T8b-1 complete; (ii) stop it, and accept two writers for coordination Missions until T8b-2. And a communication step to the Events maintainers in either case.

**F6. T1 lost its "nothing".** `07` T1 excluded two items on purpose: "committed `status.json` (an outside consumer, ST S28); the frontmatter lane mirror (named in 12 non-migration files; T6)". `14` T1 adds both and keeps "Waits for: nothing". `14` §2 also lists "an export of `status.json` for outside readers (one release candidate)" as transitional, which is a prerequisite, not nothing. Proposed: T1 stays the first edition's T1; a new T1b carries the two additions, after P10 names the outside reader, after the 12 readers are repointed, and with the export in place.

**F7. D33 gates everything through T16; split it.** The register, the freeze and the merged guarantee list change no rule and need no ruling beyond authorisation. Replacing the rules for agents touches the charter, `CLAUDE.md` and `DIRECTIVE_041`, whose source is `spec-kitty-open-packs` (`spec-kitty:CLAUDE.md`, pack tiers [read]): a change there and a pin bump, which `14` does not list. Proposed: T16a (register, freeze, catalogue; now) and T16b (rules; D33; open-packs change). T17 and T18 wait for T16a only. State the per-pull-request time T18 adds and who accepts it.

**F12. T12's verification contradicts the Charter repository.** `14` and `11`: "corpus rows first"; `07` T12: "equivalence with the Python charter is shown in CI on the conformance corpus". Charter ADR-0055 D1 and D3: the service is built first, core integrates after, and "the design is the acceptance oracle, not core's Python answers"; ADR-0010 as amended: "the corpus no longer gates the switch" (`spec-kitty-charter:docs/adr/0010-*.md:37, 91` [read]). So the 490 core test files (O66) have no equivalence oracle to retire against, and the shadow period is a second answerer with no end stated in `14`. Proposed: restate T12 in three parts: T12a, now: T3 and the relocation list for the 490 files; T12b, waits for CH-1: client, proxy, per-operation shadow, with an end per operation; T12c: the switch. Its verification is the Charter design oracle plus the tier-1 guarantees GP-33 and GP-34 in core. D19 and D6 need the Charter repository read first, as `14` §8 admits.

**F13. There is no release cut.** D22's default is that the breaking set lands before 4.0.0 general availability; "no general release ships both shapes"; T14 follows T11 to T13. Core is at `4.0.0rc9` (`pyproject.toml:3`). Together: general availability waits for EV-2, EV-3, CH-1 and D1. The plan does not say so. Proposed: the revised plan offers the architect three cuts, with what each ships and breaks later. (a) Everything before 4.0.0. (b) 4.0.0 after T5, T19, T6, T8b-1 and T4, with the shape change, the charter switch and the baseline cut as 5.0 or a dated 4.x major-in-effect. (c) 4.0.0 after T11 without T12 (D6). For each: which data or contract breaks after general availability. I recommend none. D22 and D6 should be ruled together and early, not late in the order of §6.3.

### Minor

**F8. T5 holds a repair that should not wait.** S2 (the landing verb alias; both known clients call the old name and cannot land today [relayed `12` §6]) and S4 (stubs) need neither T2 nor T17. Proposed: a T5a, now.

**F9. T19's end is missing.** Name the client version that ends the report-only period, and the rule for callers that never upgrade (D11).

**F10. T10 waits for Charter silently.** `14` §2: the Mission lifecycle is "compiled by Charter into `type.lock.yaml`". The Charter repository does not name that. Either T10 gets a transitional compiler in core with a stated end, or T10 waits for CH-2. Also, T10 deletes the run cursor while step position events are still written by the Python appenders unless T8b-1 has landed: order them.

**F11. T11 and T14 need named, installable releases as prerequisites.** "A last release with `consolidate`" and "a pinned 3.2.x stepping stone" are steps with owners (tag, publish, keep installable, date the end of support), not footnotes.

### Note

**F14. Periods of two at once.** Seven arrangements run two of something: guard evaluations (T4), writers (until T8b), interpreters (T7 to T8b), identity readings (T19), Mission shapes (T8b-2 to T11), charter answerers (T12b to T12c), rule sets across repositories (F2). If T12b overlaps T8b-2 to T11, one release-candidate line carries four. Proposed: the plan states the maximum it accepts at once.

## 6. Critical path, tracks, tomorrow

**Critical path** [inferred]: D17 and D33 → P11 (with P10) → D1 → EV-3 → T8b-2 → T9 → T11 → T14. Beside it, D28 and D36 → EV-2 → T7. The two join at T8b-2. Neither is shortened by work in core.

**Parallel tracks.** Tests (T16a, T17, T18); surfaces (T5a, T2, T5, T19); types (P7, T4, T10); charter (T3, T12a); tools (P3, T13); requests to Events (EV-0, EV-1, EV-2).

**Tomorrow, given D17:** P10 and P4 (lead time), P11's local part, P8, P6, P16; T16a; T2; T3; T5a; the first edition's T1.

**Earliest deletions:** T1, T2, T5 (the second landing executor and claim path), T4 (guard tables); then T8b-1 (the Python appenders), if F1 is accepted. The large set stays T11.

**Work that would be wasted:**

| If done before | Wasted |
|---|---|
| D1 | the ref adapter beyond a prototype; the coordination-ref write in Events (F5) |
| T7 | further porting of Java guards against core |
| T11 | tier-1 tests whose driver verbs name lanes or topologies; fixes to consolidation residuals |
| T12 | any addition to the Python charter; equivalence rows against Python answers (F12) |
| T14 | new migrations for stores T11 deletes; per-migration tests |
| D18 | boundary tests for GP-08, 10, 11 with today's verdicts |

## 7. What is missing from the plan

- **Owners.** No step names a repository or a role. Seven steps need a change outside core: T4 and T16b (open-packs), T6, T7, T8 (events), T12 (charter), T5 and T19 (the orchestrator). A per-step list of repositories and pin bumps is a prerequisite list nobody wrote.
- **Requests to the services.** EV-0 to EV-3, CH-1 and CH-2 are not stated to the two repositories as needs with a bar.
- **Communication.** `12` §7 lists the breaking changes; no step says which release candidate announces which, or how the one external client and the MCP server are told. F5 is the urgent case.
- **Decision order.** D22 with D6 (F13) and the choice of F5 belong at the head of §6.3.
- **A stop rule.** What ends the release-candidate line if P11 or P4 fails late.

## 8. Limits

Static reading only; no experiment. I did not check release assets on the forge: "`rc.2` carries the write service" rests on the workflow at that tag. The Charter repository was read in three records (0010, 0055, 0074 header) and its tags.

**What would change this.** A release asset list showing no `command-cli` in `rc.2` moves EV-1 one release further. A Charter record that plans the type-lock compile removes F10. A ruling that 4.0.0 may ship both shapes removes most of F13.
