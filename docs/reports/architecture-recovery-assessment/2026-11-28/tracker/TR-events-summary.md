---
doc_status: draft
updated: '2026-11-28'
---

# TR-events: triage of spec-kitty-events against the revised plan

Proposals only; nothing was written to GitHub. Slice: 74 open issues, all bodies read (long ones to about 2,000 characters; comments only on #7, #8, #121, #157). No new label is needed: `domain:events`, `priority:P*`, `triage:needs-decision`, milestone `4.0`.

## 1. Counts (denominator 74)

Relation: independent and still valid 32; informs a decision 10; carries a plan step 10; conflicts with the plan's direction 7; defect the plan remediates 5; stale or unclear 4; would be superseded 4; duplicate or overlap 2.
Action: keep as is 29; hold 18; link 12; edit 14; merge 1; close now 0 (none is a duplicate with evidence of a fix). Invest now: yes 9, minimal fix only 8, no 57.

## Events readiness gate: carrier of each item

| Item | Open issue | Gap |
|---|---|---|
| EG-1 release | #153, #149, #253, #296, #196 (support) | none for the candidate itself |
| EG-2 contract version | #151, #216 (support) | none for the release or D37 |
| EG-3, EG-4 pin, binding | none here (core) | |
| EG-5 corpus owned here | #121, #243, #256 | no required check in core; pin direction unchanged |
| EG-6 where agents run | #153, #272, #171 | P17 has none |
| EG-7 by-ref write | #217 | work is in core #7276/#7284, ADR-0007 |
| EG-8 vocabulary major | none | |
| EG-9 principal, agent, witness | #261 (partly) | Mission-level, override, witness events: none |
| EG-10 one fold, lifecycle input | #249, #297, #298, #300 (symptoms) | interpreter and corpus: none |
| EG-11 stream version, location, join | none | |
| EG-12 read by git, Rule L | #157, #169 (filesystem) | git port and Rule L: none |

## 2. The ten issues that matter most

1. **#167 consolidate in the write core.** Rebuilds what T11 removes. Hold; close as superseded when T11 is approved.
2. **#165 history, lifecycle, decision writes.** Ports the 14 kinds before T6b disposes of them. Hold; re-aim.
3. **#163 write API epic.** Four open children need hold or re-aim; EG-9 to EG-11 and D37 have no child. Re-scope.
4. **#166 accept in the write core.** Moves git-dependent guards into Java; T5d keeps them in core. Hold; split.
5. **#261 agent and model provenance.** The events half of T19a (D28), with another field set. Retitle; raise to P1.
6. **#217 core.fsync and the reflog.** The only open item for EG-7. Add P2; link.
7. **#151 contract tooling CI.** The breaking-change check runs in no workflow, so a 1.0.0 cut is unchecked (D37). P2.
8. **#249 and #298 two folds.** Evidence and carrier for EG-10. Link; #249 to P2.
9. **#293 green job, red verdict.** Evidence for R21 and T16a. Keep P1; small fix.
10. **#169 serve getMission.** Needed for P10 readers but aimed at the filesystem and at "equal the Python reference". Re-scope.

## 3. Conflicts and in-flight work

- Conflict with direction: #164 (guard plugins beside declared guards, D27), #166, #167, #168 (native front door, a second control surface, R23), #241 and #242 (harden the frontmatter mirror and WP frontmatter state; T1b, R25), #64 (extends a vocabulary T6b disposes of).
- Work that would be wasted: #132 (fixtures for modules T6b or T11 may remove), #159 (Lamport-primary Java reducer; post-GA in the plan), #240 writer-side items (the Python appender goes at T8b-1).
- Open pull requests: one, #129, a CI canary. No work is in flight on a conflict item; the risk is a start.
- D37: `mission-write` is `1.0.1-SNAPSHOT`, "no `1.0.0` was ever cut" (`contracts/mission-write/CHANGELOG.md`). No issue holds the line.

## 4. Evidence the tracker holds

- #293: "the suite job concluded success" with a red verdict; main red for a week, 7 PRs landed unrun. Confirms R21: a green run is not evidence.
- #298: the Java write fold and `diary.reduce` disagree on three scalar cases. Confirms ARCH-11 (two folds).
- #258: "84 such rows across 22 missions" of unforced `for_review -> approved|done`. T14 and D38 need a converter; evidence for P18.
- #256: the service answers `404 WP_NOT_FOUND` where core accepts, as it needs a tasks file: a writer rule that reads Markdown (R25).
- #171: "core then times out after 15 s, although the old instance is gone within about 7 s". Evidence for P17, EG-6.
- #121: operator ruling 2026-11-07, the BDD suite is a GA gate. Supports EG-5.
- #305, #306: nine follow-ups on a Python reader of Gradle files and Cucumber regex semantics; test tooling that reimplements the tool it checks.

## 5. Proposed additions (proposed, pending the architect's decision)

All: `domain:events`, milestone `4.0`, filed here. Each is "what / why / done-when" in one line.

| Proposed title | What; why; done-when | Prio | Plan ids; track |
|---|---|---|---|
| Hold `mission-write` below 1.0.0 until envelope, principal and lifecycle input are settled | a written hold; a cut freezes the old shape; README and CHANGELOG say so | P1 | D37, EG-2; E (D37) |
| Cut `service-v0.1.0-rc.3` with the by-ref coordination write | `1.0.1-SNAPSHOT` released; EV-1 with EG-7; pin-able, refusals documented | P1 | EG-1, EG-7, T8a; E (D41) |
| Contract: principal, agent, Mission-level events, override and witness events | one design; EG-9; schemas, fixtures, both bindings | P1 | EG-9, T19a, T6a; E (D28, D35) |
| Write service interprets the pack lifecycle for ledger-pure guards; one named fold | replaces the hand port; EV-2; corpus here, `LaneMachine.java` removed | P1 | EG-10, T7b; E (D36) |
| Package major: disposed vocabulary, one envelope | removes kinds and sentinels; EV-0; tag, core range moved | P1 | EG-8, T6b; E (D35, D38) |
| Stream version, ledger at the decided location, join judged at sync | EG-11; contract, service, upcaster; waits for P11b/c, P17, P9 | P2 | EG-11, T8b-2; E (D1) |
| Conformance against the pin as a required check in core; corpus owned here | reverses the pin direction; EG-5 | P2 | EG-5, T5d; E |
| Fetch, start and one write of the natives where agents run | P17 for the write service; latency and offline behaviour reported | P2 | EG-6, P17; E |
| Read service reads the ledger through a git port, applies Rule L | ADR-0008 work replaces the filesystem source; EG-12 | P2 | EG-12; E (D40) |

## 6. Epics

- **#117** (4.x rework): retitle and re-scope around gates EV-0 to EV-3; children A to C are closed; D (#121) and E (#122) stay.
- **#157** (read API): add EG-12 as its end state; hold #227 and #262.
- **#163** (write API): split the open children by hold, re-aim and new children (section 5); close the epic only when EV-3 is met.

## 7. Limits

No linked core issue or pull request was read; I did not check whether core #6195, #7276 or #7284 are open. "Not in src/" for #43 is a grep of the local 11.5.0 checkout. #305 and #306 rest on their bodies, not the code. Gate states are the plan's, not re-measured.
