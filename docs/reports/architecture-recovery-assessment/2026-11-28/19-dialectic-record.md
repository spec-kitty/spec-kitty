---
doc_status: draft
updated: '2026-11-29'
---

# 19. Record of the dialectical squads on the response of 2026-11-29

Recorder: profile `minutes-mahad`. This file records and aggregates. It decides nothing and adds no position. Sources: twelve papers under `dialectic/`. Ids (D1-1 and so on) match `19-disagreements.csv`, which carries the evidence of each side in full.

Marks. **[checked]**: the recorder re-read the source or re-ran the read-only command on 2026-11-29, core at `5b1c26de4e`. **[relayed]**: stated by a paper, not re-checked. **[rebuttal only]**: first raised in a rebuttal; the rebuttals were written in parallel, so the other side never saw it.

Core's head moved during the exercise: the papers report 12,346 commits since `v3.2.7` and 1,382 since `v4.0.0rc8`; the recorder's run gives 12,355 and 1,391 [checked].

## Topic 1. The final 3.x cut, the freeze, the start of 4.x

### 1.1 The decision under test

"the tag before the freeze should be the latest 3.X release, not the first 4.X. After the 3.X final cut ( non-RC release if viable and functional ), we cut to the 4.X cycle"

**The two sides read this sentence in opposite ways.** 1A: the present `main`, released as the final stable 3.x. 1B: the existing `v3.2.7` declared the final 3.x, and the stop on `main` tagged without a release. Both say only the product owner can choose.

### 1.2 Agreed without pressure

Agreement between opposed advocates is evidence. Each line was reached by both sides from their own reading of the code.

- The stop is a tag on the stop commit of `main`. **The freeze begins there whether or not anything is published.**
- Releasing `main` under a 3.x number is not a renumbering: migration selection drops the 4.0.0 candidate migrations, the release gate refuses the tag, and projects stamped by a candidate refuse the lower version.
- The repair for selection is one rule where the target is compared, with an amendment to ADR `2026-10-17-1`. Shipped migrations are not edited.
- No installer offers a 3.x to a candidate user; they stay on rc8. Nothing is yanked.
- A stable 4.0.0 on the present `main` is off the table (1B withdrew it).
- A stable release from `main` creates a maintenance line: a branch at the tag, security and data-loss fixes only, each by recorded exception, ending at the first stable release of the new cycle, with a nightly of its own.
- `main` removes commands since 3.2.7; as a minor release that breaks the project's own versioning rule (1A concedes).
- Neither side has usage figures.

### 1.3 Disagreements

**D1-1. What "the latest 3.X release" names.** 1A: "The response changes its name, not its commit"; a release from the 3.2.x line "is not a tag before that freeze" (`v3.2.7` is not an ancestor of `main`). 1B: "The latest 3.x release already exists: v3.2.7"; core's charter gives the phrase "a recorded referent", and a new 3.x "reopens a line the charter closed". Status: **open**. 1A: if v3.2.7 may stand, "I have no remaining argument for cutting." Settles it: one sentence from the product owner. Decision: product owner.

**D1-2. The migration upper-bound change under the freeze.** 1A: "an exception the product owner must grant before the tag"; narrowed: "without that exception, releasing `main` as 3.x is not viable, and I do not recommend it." 1B: "product code in the upgrade engine, written under a freeze, for a line that then closes"; it "has to keep that guarantee [#6431] on every later 4.x upgrade, from projects stamped 3.x that the new rule touched." Status: **narrowed** (form agreed, acceptability not). Settles it: the architect's statement of the rule; one run of a 3.2.7 project upgraded by a 3.x wheel, then a `4.0.0rc10` wheel, every step "already in place". Decision: product owner (exception), architect (form).

**D1-3. The stable bar.** 1A: "no worse than 3.2.7 on what 3.2.7 does, a proven upgrade from 3.2.7, and no waiver". 1B: green nightly on the exact SHA, "every built-in mission type completable or removed from `init`, no open P1 of the data-loss class"; a stable 3.x "would ship with its own maintenance branch's first two obligations already open" (#7300, #7887). Status: **narrowed**: 1A withdrew its bar as sufficient for those two defects. Settles it: whether they reproduce on 3.2.7 (not run); a ruling on whether they block a stable label. Decision: product owner.

**D1-4. Whom a stable 3.x serves.** 1A: stable users get the commits they never received. 1B: "The stable channel is what protects those users today." Status: **open**. Settles it: download counts by version. Decision: product owner.

**D1-5. Name of an unpublished stop tag.** 1A [rebuttal only]: in the 3.x series. 1B: no version, for example `stop/2026-11`. Status: **open**. Decision: product owner.

**Closed:** D1-6, stable 4.0.0 with a 5.x cycle, **conceded by B**. D1-7, the pins as a cost, **conceded by B** (checked only at a pin bump). D1-8, the migration count, **conceded by A** ("nineteen" withdrawn for 28).

### 1.4 Unanswered

- The release gate refuses any new 3.x tag, on `main` or on `release/3.2.6.x`. Both found it; neither says whether the check is changed or waived.
- [rebuttal only] 1A: under 1B's reading "non-RC release if viable and functional" has nothing to test, since v3.2.7 shipped in September.
- [rebuttal only] 1B: the #6431 guarantee across later 4.x upgrades; and three conditions for any stable 3.x (exception granted, 1A's upgrade check passes on the built wheel, #7300 and #7887 fixed or named release-blocking).
- Recorder's check on 1A's fallback: `release.yml` runs on any pushed tag matching `v*.*.*` [checked], so a tag of that shape starts the publish workflow. Neither paper addresses it.

### 1.5 Facts the product owner did not have

- Selection keeps a migration only when its `target_version` is at or below the run's target (`upgrade/registry.py`, `_within_target`, "an UPPER bound (#6431)") [checked].
- 28 migrations declare a 4.0.0rcN target (1, 7, 1, 3, 13, 3 for rc1, rc5 to rc9); 19 as literals and 9 through a constant, which explains the two counts [checked].
- `validate_upgrade_target` refuses a target below the project's stamp [checked]. Six ecosystem repositories are stamped rc8 or rc9 [checked].
- `validate_version_progression` refuses any version not above the latest tag; the same text is on `release/3.2.6.x` [checked].
- Package index: stable 3.2.7 (2026-09-09); rc1 to rc8 published, none yanked; `4.1.5` and `4.2.0a1` published and yanked in April 2026 [checked].
- Pins say `>=4.0.0rc7,<5` and `>=4.0.0rc8,<5`; `check_requires_core` is called only by the two vendor commands [checked].
- Core's charter: "3.x, Closed. The last release was 3.2.7"; the 3.3.x cycle "retired ... without shipping" [checked].
- The nightly on `main` failed on runs 111 to 116, six in a row; the papers say three or four [checked].
- #7300 (2026-11-06) and #7887 (2026-11-26) are open P1 consolidation defects; #4034 was opened the day before 3.2.7 was uploaded [checked]. Whether 3.2.7 has any of them: established by nobody.

### 1.6 Questions

| # | Question | Blocks | Default |
|---|---|---|---|
| Q1 | Is the final 3.x a new release from `main`, or v3.2.7 with an unpublished stop tag? | topic 1; the tag's name | tag the stop, publish nothing, freeze |
| Q2 | If new: is the upper-bound change granted before the tag? | any 3.x from `main` | not granted; no 3.x from `main` |
| Q3 | Do #7300 and #7887 block a stable label? Are research and documentation Missions a limitation or the first exception? | the bar; A/18 decision 2 | no stable label |
| Q4 | Is `4.0.0rc10` cut from the same content after the stop? | candidate users' path | they wait on rc8 |
| Q5 | If stable: is the maintenance line accepted, until when, and which number (3.3.0 or 3.4.0)? | freeze text | no release |

## Topic 2. Removing and rebuilding the test surfaces first

### 2.1 The decision under test

"we cut to the 4.X cycle, start remediating the friction-inducing parts, preferably by removing and rebuilding the test surfaces first."

### 2.2 Agreed without pressure

Both sides reached the same first steps and the same guard from opposite briefs.

- **Neither defends "delete, then rebuild".** 2A: read literally, "the response would lose the 19 guarantees. I do not defend that reading."
- Order: change the agent rules; register tests and gates in the steer's three categories, category carried as data; write boundary tests on unchanged code for GP-02, GP-09, GP-13, GP-18, GP-28.
- Removal is by named set, after each guard is silenced once and the boundary test is seen to fail.
- Charter tests retire with the switched read. The integration does not need removal to start.
- The diff-coverage gate must not fail a removal-only change. `DIRECTIVE_041` changes through `spec-kitty-open-packs` and a pin bump.
- A green or waived nightly precedes the first removal. The driver is built when a second test needs it.
- The work needs a recorded exception to A/18 A.4 with a fixed list. 2A no longer insists on "leg".

### 2.3 Disagreements

**D2-1. May a set leave the per-change gate, or be deleted, while its mechanism stays?** 2A: "frozen code has little use for change detectors" (X3a: 41 unit failures restated one rule 8 boundary tests caught). 2B: "The code that changes under the freeze is exactly the Charter leg's code"; module tests still find defects (E1a: 3 of 15). Status: **narrowed; the rebuttals crossed.** 2A now: "the first move is out of the per-pull-request matrix into the nightly lane ... Deletion waits for the mechanism, as 2B wants." 2B now: "I accept removal before the mechanism goes for sets outside the Charter leg's change footprint", with a green nightly. Settles it: one trial set of more than 30 tests, hidden guarantees counted (2B concedes near 2 in 30; 2A at 1 in 5). Decision: architect; product owner for the exception.

**D2-2. The stopping condition.** 2A withdrew "all 41"; now "every failure-scenario row and every nightly-only row has a per-pull-request statement". 2B: the five failure scenarios plus guarantees touched by the pre-release's switched reads; "It is not 'the suite rebuilt'". Status: **narrowed** (2B's rebuttal still answers "all 41"). Settles it: sizing the difference; timing the driver and first ten tests; whether the catalogue is a precondition of the pre-release. Decision: product owner.

**D2-3. Timing.** 2A: before core-side Charter work, beside Charter-side preparation (that the wait absorbs it "is conjecture"). 2B: inside the Charter leg, slice by slice; "legs grow". Status: **narrowed**. Settles it: `CH:` #128 and #549 lifted with a date, against the measured length of the test work. Decision: product owner; Charter repository for the lift.

**D2-4. Form of the exception.** 2A: one exception, list fixed on opening; [rebuttal only] 2B's first three steps "need the product owner's exception under A.4 exactly as mine do". 2B: rules under A/18 decision 7; footprint work as integration; the rest per set. Status: **open**. Decision: product owner.

**Closed in part:** D2-5, "every later step pays the suite's tax", **conceded by A** for the Charter leg. D2-6, "rebuild becomes the next programme", **conceded by B**: "That is bounded."

### 2.4 Unanswered

- [rebuttal only] 2A: six guarantees have their only boundary assertion in the nightly (GP-04, GP-07, GP-17, GP-19, GP-36, GP-37). "An oracle nobody sees before a merge is not one."
- [rebuttal only] 2B: "The archive tag replays old tests against old code and protects nothing new."
- Conceded by both, answered by neither: tests written today pin today's verdicts, and three (GP-08, GP-10, GP-11) change by a decision not yet taken.
- Nine documented capabilities, a human accepting the Mission among them, have no catalogue entry. Only 2A's stopping condition mentions them.

### 2.5 Facts the product owner did not have

- 4,369 `test_*.py` files and 1,443,771 lines under `tests/`; 524,936 under `src/` [checked].
- `tests/architectural`: 393 Python files, 310 test files, 309 at top level. The brief's 393 and 2A's 309 count different things [checked].
- The rules order the coupled shape: `CLAUDE.md:396` "Every new branch/helper needs tests in the same PR"; `DIRECTIVE_041` reserves "outright deletion for provably zero-coverage or superseded tests"; the per-change diff-cover gate is 90% [checked].
- `out_of_matrix_test_dirs` exists; such directories run in the nightly only, and the nightly is red [checked].
- A/18 A.4 lists "test restructuring" under "may not" [checked].
- 855 test files import `charter.*`; 589 test files sit under the two charter test trees [checked].
- 22 of 41 guarantees at a boundary (six nightly only), 8 in part, 9 at function or gate level, 2 nowhere: A/11's text [checked], marked there as inferred [relayed].
- 27% of test functions reach a private name; the experiment results; the rebuild's size (100 to 150 tests, 20 to 60 serial minutes) [relayed].

### 2.6 Questions

| # | Question | Blocks | Default |
|---|---|---|---|
| Q6 | Does "removing ... first" mean the agreed order, or removal before replacement? | topic 2 | the agreed order |
| Q7 | Is the agent-rule change, with a removal exemption from diff-cover, the first act? | every test written in 4.x | agents keep the present shape |
| Q8 | One exception with a fixed list, or split? | A/18 A.4 | "test restructuring" stays forbidden |
| Q9 | Per-change boundary tests before the pre-release: five plus Charter-touched, or also the six nightly-only? | stopping condition | the narrower list |
| Q10 | May a set leave the per-change gate while its mechanism stays? | removals outside the Charter footprint | no |
| Q11 | Who ratifies the 41 sentences and their categories? | the register | none is ratified |

## Topic 3. A new repository `spec-kitty/wayfinder`

### 3.1 The decision under test

"capture our planned design, and approved current architecture in a new repository, named `spec-kitty/wayfinder`, which uses the `doc-kitty` system and conventions. It may also store the high level architectural Quality Attributes and acceptance criteria, which can then be distributed to the different repositories, according to their respective responsibilities and bounded contexts."

### 3.2 Agreed without pressure

The side briefed to oppose conceded the repository; the side briefed to defend it conceded the size.

- **A new, public repository in doc-kitty's convention.** 3B: the planning and QA repositories are private, which "rules out the alternatives the brief suggested to me".
- It is home only for the steer table's last row; for what a component owns it holds a pointer and "no restatement".
- "Approved current architecture" means responsibilities, authorities and decisions in force. **No description of any component as built.**
- The founding records are placed verbatim. `doc_status` separates proposal from approval; `draft` pages do not reach agents.
- Distribution is allocation: an identifier and the repositories that owe a check. No text is delivered.
- The principles of steer section 9 and the fitness criteria of direction section 9 are Wayfinder content (3B narrowed to this).
- The planning repository's "Kitty Shared Architecture v0.11" is marked historical in the same act.
- The first test: core's record corrections cite Wayfinder. 3A: "If they do not, the repository has no reader and should stop."
- Reports are evidence, in a top-level `research/` outside the rendered docs.

### 3.3 Disagreements

**D3-1. The catalogue GP-01 to GP-41 in Wayfinder.** 3A proposed it as candidates. 3B: "a fourth assurance vocabulary"; many rows are the git provider's. Status: **conceded by A**: "I withdraw that." Only guarantees no single component can own are stated, `draft` until ratified.

**D3-2. Founding records as `active` ADRs.** 3B: "`active` from the day they are placed". 3A [rebuttal only]: "An `active` verbatim ADR gives every sentence force, and doc-kitty ADRs are immutable"; three sentences of the direction "do not survive as written" (A/17 section 0). It holds: `durable` in `context/`, with ADR 0001 stating what is adopted. Status: **open**. Settles it: whether the direction binds sentence by sentence. Decision: product owner.

**D3-3. Ratifier and identifiers.** 3A [rebuttal only]: not the Product Promise ratifiers; "the steer assigns product guarantees to the product owner". 3B [rebuttal only]: "A guarantee a user can observe is a Product Promise and has only a `PP-` identifier ... One ratifier is named for each kind." Status: **open**; the two do not contradict each other. Decision: product owner.

**D3-4. Planned design.** 3A [rebuttal only]: required, "The response asks for it first". 3B: an optional fifth section. Status: **open**. Decision: product owner.

**D3-5. Authority index, generated or hand-written.** **The rebuttals crossed**: 3A adopted generation (doc-kitty ADR-0087); 3B withdrew it ("a human re-read is cheaper"). Status: **open**. Decision: architect.

**D3-6. Which report files move.** **The rebuttals crossed**: 3A now says move them whole; 3B now says final reports and CSVs only. Status: **open**. Decision: product owner.

**D3-7. Unratified guarantees under `plans/`, not `architecture/`.** 3B [rebuttal only]: "Architecture describes the present". Status: **open**, lighter after D3-1. Decision: architect.

**Closed:** D3-8, "a seventh place", **conceded by B** once v0.11 is marked historical.

### 3.4 Unanswered

- The one prior case, the planning repository's architecture site, went stale in two months. 3A: what differs is "authority and use, both of which depend on the product owner, not on the repository". No counter-example exists.
- A public pointer to a `PP-` identifier is opaque while `spec-kitty-qa` is private. Both name it; neither resolves it.
- Nothing in doc-kitty fails a stale page [relayed]; link checks "catch dead pointers, not contradictions". The allocation check does not exist.
- [rebuttal only] 3B's sentence for ADR 0001: "Wayfinder restates nothing a component owns; a reference-configuration guarantee is allocated, not listed."

### 3.5 Facts the product owner did not have

- `spec-kitty-planning` and `spec-kitty-qa` are private; core, Charter, Events, open-packs and doc-kitty are public [checked].
- Whether `spec-kitty/wayfinder` already exists: **not checked**; the API and the web address answer 403 from this session.
- Planning's architecture site: 113 pages, 57 files under `docs/adr/`, last commit 2026-09-27, "not binding" until ratified [checked].
- Product Promise store: `ratifiers: {}`, five identifiers, `_shared/` reserved, "Promise wording, slugs and status never leave this repository" [checked].
- doc-kitty: `draft` is "WIP, not authoritative" and unpublished; "Plans describe the future. ADRs record the past. Architecture describes the present"; ADRs are immutable once accepted; ADR-0087 is `active` [checked].
- Core `docs/reports/`: 2,118 files, 85 MB; 1,806 in the reconnaissance [checked].
- Catalogue rows naming git landing terms: 3B's keyword grep says 18 of 41; the recorder's re-run gives 16. A/17 section 5.1 says 14 on git, 6 in git or nine-lane wording [checked as text; the classification is inferred there].
- 521 decision records; 2 of 20 questions answerable from one source; copies drifted in each observed case [relayed].

### 3.6 Questions

| # | Question | Blocks | Default |
|---|---|---|---|
| Q12 | Does "approved current architecture" include a description of components as built? | the repository's size | no |
| Q13 | Which single act makes a page `active`, and who performs it? | the first `active` page | all stays `draft` |
| Q14 | Do the founding records bind sentence by sentence? | the first record | `durable`, with an adopting ADR |
| Q15 | Who ratifies cross-component guarantees; is a user-observable one always a `PP-` promise? | any guarantee leaving `draft` | none ratified |
| Q16 | Is planning's v0.11 marked historical at founding? | the "seventh place" objection | not founded until it is |
| Q17 | Which report files move, and when? | reports in core | they stay |

## 7. How the decisions bear on each other and on A/18

**Stop and freeze.** The freeze starts at a tag on the stop commit under either reading. A stable cut adds a second line with its own nightly, and puts the first freeze exception (the migration bound) before the freeze. A/18 A.3 line 1 is unmet today.

**Tests first against the sequence.** As the advocates left it, "first" means first in 4.x and does not displace freeze, Charter integration, pre-release, Events. Undecided: whether core-side Charter work waits for the test work (D2-3). Two bearings no side argued: the `DIRECTIVE_041` change needs a pack pin bump while A/18 B.5 freezes pins; a 3.x maintenance branch keeps the old suite and its rules alive for as long as it lives.

**Wayfinder and authority.** It gives the steer table's last row a repository and changes no component's authority. It answers the first half of A/18 decision 7; the second half (correcting core's records) becomes its first use. Both sides place only cross-component guarantees there, so the 41-row register stays with topic 2.

**Amendments to A/18, by section.**

- Section 0, decision 1, A.3 "Form": the tag is not `v4.0.0rc9`; its name waits on Q1 and D1-5; a `v*.*.*` tag starts the publish workflow.
- A.3 line 1: state the nightly's condition (red, runs 111 to 116).
- A.4: the named test work moves from "may not" to a recorded exception (Q8); add the maintenance-line rule and the migration-bound exception if granted.
- A.2, decision 2: #7300 and #7887 and the two Mission types against a stable label (Q3).
- B.3: gates to amend enter the register with class and owner. B.5: the pin freeze against the directive's pin bump.
- C.1: the boundary tests the pre-release requires (Q9).
- C.4: reopened. 1A says the next candidate is `4.0.0rc10`; A/18 chose `4.1.0a1`; `4.1.5` is yanked on the index.
- Decision 7, F: the citable home is Wayfinder once founded; until then `A/direction/`.
- G: report files wait on Q17.
- L: add "tag `v4.0.0rc9`", "all 41 at tier 1" and "the catalogue as Wayfinder content".

## 8. Decisions for the product owner, most gating first

| # | Decision | Options as left | Evidence says | Default | Blocks |
|---|---|---|---|---|---|
| 1 | What "the latest 3.X release" names (Q1) | new 3.x from `main`; v3.2.7 final, unpublished stop tag | text supports both; the charter names 3.2.7; a cut needs two code changes | tag, publish nothing, freeze | topic 1 |
| 2 | Migration-bound exception (Q2) | grant; refuse | 28 migrations fall out of scope under 3.x | refuse | a stable 3.x |
| 3 | Stable bar (Q3) | "no worse than 3.2.7"; "no open data-loss P1" | nightly red six runs; two such P1s open | no stable label | a stable 3.x |
| 4 | Meaning of "removing ... first" (Q6) | agreed order; delete first | both reject delete first | agreed order | topic 2 |
| 5 | Agent-rule change first (Q7) | authorise; defer | three rule texts order the coupled shape | defer | tests written in 4.x |
| 6 | Exception for test work (Q8, Q10) | one list; split | A.4 forbids it; rebuttals crossed | retire with mechanism | A/18 A.4 |
| 7 | Tests before the pre-release (Q9) | five plus Charter-touched; plus six nightly-only | difference not sized | narrower | A/18 C.1 |
| 8 | Found Wayfinder, narrow and public (Q12, Q16) | narrow; wider | both agree narrow; prior site went stale | narrow | decision 7 |
| 9 | Approval and ratification (Q13 to Q15) | merge; decision issue; `active` or `durable` | no ratifier exists anywhere | nothing `active` | first citation |
| 10 | Candidates and reports (Q4, Q17) | cut rc10 or wait; move all, part, none | six repositories on rc8 or rc9; 2,118 report files | wait; stay | upgrade path |

## 9. Limits

- Whether `spec-kitty/wayfinder` exists: nobody could reach it.
- Nobody read download figures by version.
- Nothing was run: no upgrade of a 3.2.7 project, no reproduction of #7300 or #7887 on 3.2.7, no trial set, no driver timing. Every "one run settles it" is unrun.
- 1A did not read all 144 migration modules for version checks inside `detect()`.
- The catalogue's split, the 27% figure and the experiment results are relayed from A/10 and A/11.
- The recorder checked at a head nine commits after the papers'; `CH:` #128 and #549 were not re-read.
- Three pairs of rebuttals crossed (D2-1, D3-5, D3-6); only a second round would show where each side now stands.
