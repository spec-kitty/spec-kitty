---
doc_status: draft
updated: '2026-11-28'
---

# TR-core-ci: triage of 95 issues (CI, tests, docs)

Proposals only. Nothing was written to GitHub. Rows are in `TR-core-ci-triage.csv`.

## 1. Counts

Denominator: 95 open issues.

| Relation | n | | Proposed action | n |
|---|---|---|---|---|
| independent and still valid | 60 | | keep as is | 48 |
| informs a decision (D10, D33, D42, D43, D1, D40) | 14 | | edit | 18 |
| duplicate or overlap | 9 | | link to a plan step | 16 |
| would be superseded (T11, T12c, T14) | 4 | | hold | 7 |
| conflicts with the plan's direction | 4 | | merge into another issue | 6 |
| carries a plan step (EG-5, T5a/T18) | 2 | | close now / split / close as superseded | 0 |
| stale or unclear | 1 | | | |
| defect the plan remediates | 1 | | | |

"Invest now": yes 55, minimal fix only 27, no 13. Track: N 31, D 9, E 3, NT 2, C 1, none 49.

Bodies read: all 95, through the REST API, the first 700 to 1,500 characters; three in full (#7468, #7152, #6133); sub-issue lists of four epics (#4437, #6166, #3891, #6100). Labels, milestones and dates come from the slice. Linked pull requests were not opened.

## 2. The ten that matter most

1. **#6101** (QA ownership; slim e2e and integration into Gherkin). Pulls against T16a, T17, T18. Edit: keep ownership, hold the slimming.
2. **#7874** (21 contract modules, no per-PR home). The plan's "oracle in a nightly tier" risk, incl. GP-27. Link to T16a, T18.
3. **#7869** (home for `tests/orchestrator_api`). The GP-20 door table; 691 s serial. Write tier-1 door cases at T18; no new row.
4. **#7468** (cross-repo checks pipeline). It is EG-5. Edit: add the write-service pin and the Events-owned corpus.
5. **#4732** (out-of-matrix promotions). Split: promote trees that hold a guarantee, hold trees on retired mechanisms.
6. **#1059** (compatibility inventory). It is R17 and the TA list. Rescope to a register with owner and end; P2.
7. **#7675** (docsite version stance). A bare install gets 3.2.7, without `consolidate`. Evidence for D42, T21, T22.
8. **#5349 and #3448** (red-first proof; self-documenting repo). Feed D33 and T16b. Fold into the T16b rule text.
9. **#7152 and #7158** (corpus parity, remote probe). Relevant to P11b, D1, D40, EG-12. Link; one investigation.
10. **#6189, #6214, #7785** (module fan-out). Two derivations compete (census, import graph). Choose one first.

## 3. Conflicts and work that may be wasted

| Issue | Why | Action |
|---|---|---|
| #6101 | slims per-PR pytest tiers into a nightly Gherkin tier before the catalogue exists | edit, hold the slimming |
| #4732 | promotes trees (lanes, coordination, consolidation, Python charter) that retire as sets | edit, split |
| #5752 | widens the commit-recipe gate; TD-045 classes it as pinning message strings, remove at T9/T11 | hold; delete the two allowlist entries only |
| #7532 | raises coverage reach; coverage is not evidence (R21) | priority P3 |
| #7647 | a drift linter over per-tool copies that T13 generates (D10) | hold the agent-key rules |
| #5526, #3978, #7527 | Python charter shards, per-migration test, migration runbooks: replaced at T12c, T14 | hold or minimal fix |
| #6189, #6214 | the census derivation if the import graph wins | hold |

Nothing is proposed for closing now. Linked pull requests were not checked.

## 4. Evidence the tracker holds that the assessment lacked

- **#7452**: two consolidation PRs "merged with green per-PR CI, and both left `main` red"; authors "re-pinned the in-matrix sibling tests and missed the out-of-matrix ones". Confirms that structure, not behaviour, hides failures; supports T16a.
- **#7874**: 21 contract modules run nightly only, among them `test_next_no_implicit_success` (GP-27). Confirms the "six nightly only" count and names more.
- **#7869**: 87 tests, 691 s serial. A measured cost for D43.
- **#5075**: mutation plugins "go obsolete when patched symbols move (3 of 5 inert, TypeErrors counted as kills)". Private reach, from a third source.
- **#5349**: 65 `fix:` commits bundle test and fix; one test "passes on the unfixed code". Corroborates D33 rule 6 and vacuous tests.
- **#6101**: operator direction (2026-10-12) to slim integration and e2e into Gherkin; the plan was not written against it.
- **#5497, #1059, #6050**: allowlists, inventories and tombstone gates with no owner or end (O62).
- **#7820, #7871**: a registry edit selects no shard; meta-gates are not self-covering.

## 5. Proposed additions (proposed, pending the architect's decision)

Common: milestone "Infra & Enablers 4.x", label `domain:ci`, `tech-debt`.

| # | Title | Body (what / why / done-when) | Pri | Plan ids | Track | Gate |
|---|---|---|---|---|---|---|
| A1 | Test suite: register of gates and ratchets with class, owner and end | Turn the gate table into a register; freeze four ratchets that drain towards removed mechanisms. / 30 ratchets have no owner or end (O62). / Register exists, each entry classed. | P2 | T16a | N | none |
| A2 | Test suite: one driver for Mission layout, verbs are the target operations | Build the driver (`create`, `start`, `submit`, `verdict`, `accept`, `land`, `abort`). / About 850 files write `meta.json` by hand. / A tier-1 test runs through it only. | P2 | T17, AC-34 | N | none |
| A3 | Boundary tests for GP-02, 09, 13, 18, 28 on today's code | Add tier-1 tests for the five hidden guarantees. / They are asserted only by unit tests or not at all. / Green per pull request. | P2 | T18 | N | D43 |
| A4 | Red test for GP-30: a research Mission cannot pass gathering | Failing boundary test through the strong door. / The guard reads rows no writer writes. / Recorded as the one intended red. | P2 | T18, T4a | N | none |
| A5 | Tier-1 statements for GP-04, 07, 17, 19, 36, 37 per pull request | Move each from nightly to tier 1. / The oracle must run before merge. / Each runs per PR. | P2 | T18 | N | D43 |
| A6 | Rules for agents on tests: replace in open-packs and bump the pin | Replace the test rules (11 section 5). / Present rules price a removal above an addition. / Rules ship, AC-35 and AC-36 pass. File in `spec-kitty-open-packs`. | P2 | T16b | D | D33 |
| A7 | New tests: no underscore name, no patch of another module's name | A diff-scoped lint for new tests. / 27% of tests reach a private name. / Rule fails on a seeded violation. | P3 | rules 2 and 3 | N | none |

New label: none needed. Optional once: `plan:recovery` to find these issues; the tracker rules would have to admit it.

## 6. Epics

- **#6101**: re-scope as in section 2.
- **#3891** (docs refresh): sequence mechanism pages after D42; children #7524, #7525, #7526, #7527 carry holds.
- **#6166, #4437, #3535, #6133**: keep; add links (T7a/T4b, T16a, D42/T21/T22, T17 driver).

## 7. Limits

- Bodies were read in part (700 to 1,500 characters) for 92 issues.
- Linked pull requests and comments were not read.
- Gate classification (#5497, #5752) rests on `TD-gates.csv`, not on the gate files.
