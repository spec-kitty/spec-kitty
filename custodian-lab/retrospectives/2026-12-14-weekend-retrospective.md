# WTF debrief — weekend engineering retrospective

**Custodian Lab · requested by K5::Custodian**
**Period:** Friday 11 December 2026 11:00 UTC (12:00 CET) → Monday 14 December 2026 ~18:50 UTC
**Scope:** Core (`spec-kitty`), Charter, Events, Open Packs, Wayfinder, Doc Kitty
**Method:** read-only. GitHub REST (`pulls?state=closed`, `merged_at` ≥ period start, per-PR `files` and `commits`). No tests or experiments were run. Performance figures are quoted from PR bodies, not re-measured here.

---

## 0. Headline

- **265 PRs merged** across five repositories. Events merged nothing in the period.
- **Core shrank:** about −13.7k lines of production code net, −32.9k lines of tests net. That is roughly 1 line added for every 2.3 removed in production code, and 1 for every 3 in tests.
- **Charter grew:** about +22.7k lines of production code and +8.9k of tests. This is feature work (I-1 applicable environments, scoped tokens, per-closure composition).
- **Nothing was released or published.** RC9 is not tagged. Five Core contributions are still pending (§1.7).

---

## 1. Landed contributions

### 1.1 Counts and reconciliation

| Repository | Merged PRs | of which automated (regen/recapture/restamp/release) |
|---|---:|---:|
| spec-kitty (Core) | 142 | 13 |
| spec-kitty-charter | 49 | 1 |
| spec-kitty-open-packs | 33 | 2 |
| wayfinder | 26 | 0 |
| doc-kitty | 15 | 4 |
| spec-kitty-events | 0 | 0 |
| **Total** | **265** | **20** |

Merges per day, all repositories: Fri 38 · Sat 96 · Sun 77 · Mon (to ~18:50 UTC) 54.

**Reconciling "52 landed".** The Core landing session counted from its own start, about 2026-12-13 18:00 UTC.

- Core merged **58** PRs from that point to the time of reporting.
- **7** of those are automated: six docs-index regenerations (#8185, #8206, #8217, #8223, #8245, #8253) and one shard-timing recapture (#8232).
- That leaves **51 authored PRs**, consistent with the reported 52. The one-PR difference is most likely the landing session's count boundary or #8259, which merged at 18:41 Monday. It was not investigated further.
- Over the **whole requested period**, Core merged **142 PRs (129 authored)**. **84** of them predate the landing session's start, so the "52" covers about 40% of Core's weekend output.

### 1.2 Core (`spec-kitty`) — grouped by objective

**A. Integrity of consolidation, status and placement (correctness fixes)**

- #8047: refuses a landing that changes another Mission's files outside its declared scope (R-7).
- #8101 (#8097, #5334): a `kill -9`'d consolidate no longer blocks the next run. The merge lock is now an OS advisory lock that dies with the process, and `--resume` finishes a landing that already happened instead of undoing it.
- #8187 (#8096): a status log that lost committed events can no longer be committed, and `status validate` now reports the loss. Before this, the loss was committed with exit 0.
- #8188, #8239 (#8176): placement refuses instead of falling back to the checked-out branch when `meta.json` is absent. The coordination seed commit lands where it says.
- #8162 (#8149): after consolidation closes, coordination writes go to the consolidated surface.
- #8210 (#8051): a re-run after a gate-FAIL rollback lands without `--abort`.
- #8111: done-bookkeeping writes a snapshot that `status validate` accepts.
- #8102, #8127 (#7302): commits held only by a removed worktree are kept. Merge-workspace cleanup goes through the destructive guard.
- #8084 (#8083): absorption proofs run only git's built-in merge.
- #8052, #8053: strict accept with canceled lanes. A canceled lane's tip is kept while a live lane depends on it.
- #8048 (#7971): issue-verdict never reports OK for an undelivered verdict.
- #8066 (#8006, #7902): one actor classifier; a system write is never the implementer.
- #8164: review rejection records the reviewer role.
- #8169 (#5744): one `kitty-specs` rule for the commit guard and `move-task`.
- #8251 (#7876): `move-task for_review` auto-commits owned files only.
- #8249 (#8219): `accept` after a closed consolidation is refused by name.
- #8246 (#7927): a behind lane is refreshed by merge, never by `git rebase`.
- #8248 (#7907): repo-relative review `feedback_path`.
- #8221: backfill seed rows are identical across clones, and the conflict has a named repair.

**B. Upgrade floor and migration pruning (release-shaping)**

- #8132: **upgrade only from 3.2.7 or later.** Migrations below the floor are deleted. The PR is +1,283 / −40,780 lines.
- #8171, #8145, #8180, #8183, #8207, #8247, #8250, #8252, #8156: follow-through.
  - Below the floor, mutating commands are gated and `init` refuses.
  - Previews and the real run agree, including on invalid metadata.
  - The upgrade-target refusal has a typed code.
  - Metadata with no recorded version is judged by the ledger.
- #8041 (R-3): `upgrade` refuses on a Mission branch or under `.worktrees/`.
- #8088: removes two superseded gitignore backfill migrations.
- #8172 (#8095): `migrate_lifecycle_envelope` is retired, and rewritten rows stay readable.
- #8142: fixes the nightly reds the floor left behind.

**C. Removal of dead or compensatory machinery ("Operation Decalcification II", "Retire the Scaffolding")**

- #8082: removes a retrospective **completion gate** that called itself the authority but that no production path reached (~5k lines).
- #8086: retires `doctor shim-registry` and the shim registry. **Breaking.** The rulebook now disallows shims.
- #8222: removes the inert invocation SaaS propagator, its client seam and its policy table. #8091 removes tracker sync-publish and unread hosted config fields. #8203 and #8214 remove the dead SaaS-sync flag from the harness, docs, CI and tests.
- #8089: retires the assert-scoped wall-clock collection scan, which ran in every pytest process and rescanned the whole tree on any test edit (~3.5k lines).
- #8215: retires the central architectural size baseline and the own-root ratio floor, under the Allowlist Policy amendment in #8212. #8224 retires five more gate-local counts. #8235 asserts that three allowlists are empty by design.
- #8157, #8166, #8116, #8078, #8090, #8131, #8104, #8063: expired re-export shims, the genesis-lane gate, test-only resolvers and helpers, and pack residue.
- #8077: one `atomic_write`, in `kernel.atomic`.
- #8218: **breaking.** The `merge` command names are gone; `consolidate` is the only name.

**D. Test-suite remediation (verification quality)**

- Tests removed for pinning upstream pack prompt wording: #8092, #8093, #8094 (~2.6k lines).
- Tests removed for asserting their own fixtures or data, or for being unable to fail: #8071, #8072, #8074, #8075, #8073, #8105, #8106, #8108, #8112, #8064.
- #8070: retires the 2.x branch flag and the test files it kept skipped.
- #8158: checks the runtime-bridge seams' structure instead of a census of moved names.
- #8061, #8062: test files renamed for what they verify. #8194: the layer ledgers are described as allowlists.
- #8196: lower-layer suites no longer import the application for setup.
- #8113, #8114, #8049: review-command and 69 unit-tier command tests, plus the git-spawn budget test, now run on every PR.

**E. Architecture and responsibility separation**

- #8182: six status evidence and review types are imported from `spec_kitty_events.diary` instead of being copied.
- #8213: importing `status` loads no charter activation.
- #8181, #8193, #8167: the kernel owns the Mission base-location name and the git main-worktree answer, and `get_runtime_root` delegates to the kernel.
- #8189: one home for resolution refusal types. #8190: one tier walk for both asset resolvers.
- #8067: one definition of reviewed lanes and one readiness loop.

**F. Release and governance controls**

- #8040 (R-4, #5043): a release refuses to publish over different bytes, and the GitHub release follows PyPI.
- #8209: pins `gh-action-pypi-publish`.
- #8039 (R-5): the Legacy 4.0.0 gate is scoped to local integrity and release controls.
- #8043 (R-2): `orchestrator-api consolidate-mission` becomes opt-in experimental.
- #8170 (#5197): honours `commit.gpgsign` and never requires it.
- #8212: the Burn-down Policy becomes the Allowlist Policy.
- #8240 (#7908): `charter context` delivers the whole Policy Summary or marks it incomplete.

**G. Docs and docs site**

- #8155, #8220: doc-kitty v0.8.0 → v0.8.1. #8168: the installed toolkit is verified against its pinned commit.
- #8208: patched astro, dompurify and cross-spawn.
- #8225, #8237, #8236, #8163: stale and hosted-era pages corrected or archived.

### 1.3 Charter (`spec-kitty-charter`) — 49 PRs

- **I-1 applicable environments** (#741, #748, #751, #754, #760, #749): facets, applicability on six kinds, conditional overrides that mark rather than hide, profile selection from the marking pass, directive enforcement on effective reads, and the book-project journey.
- **Authority model:**
  - #746: scoped bearer tokens (publish/compose/modify/consult; ADR-0087). A consumer token can no longer write.
  - #758: modify authority cannot undo established choices.
  - #714, #726: a human-pinned role stays human.
  - #736: a non-composing activation returns 422.
- **Composition:**
  - #745: per-closure composition (B3), so an unrelated pack's incompatibility no longer refuses everything.
  - #755: additive presets.
  - #733: `GET /activations`.
  - #737, #765, #767, #771: provenance and tags, robust pack-item reads, one parse per graph document.
- **Service robustness:** #742, #743, #744, #753 (consumer quickstart, diagnosable 400/503), #740.
- **Performance (claimed in PRs):**
  - #735: context walk 21.5 s → 8.7 s.
  - #750: 57 → 26 calls per context walk.
- **Supply chain:** #703 and #708 verify the Gradle distribution and the GraalVM archive by SHA-256. #716, #770 and #772 check the Python client recipe against the built jar. #776 lints the contract before `verifyAll`.
- **Decisions and plans:**
  - ADR-0086 (deployer decides how the service runs), proposed and accepted in #711 and #730.
  - Ecosystem and domain model gap analysis (#719), E4/Open Book plans (#721, #762, #764), and the "Purpose before proxy" adoption (#700).

### 1.4 Open Packs — 33 PRs

- Almost all content: anti-pattern remedies are quoted from their owning procedures (about 12 PRs).
- Directive force is recalibrated:
  - DIRECTIVE_034 test-first is a default (#367).
  - Review independence is described by the review performed (#396).
  - Role separation is proportionate (#401).
  - Allowlists are named apart from closed grandfathered lists (#402).
- Source attributions added (ZOMBIES, Penguin Pragmatic, Quadruple-A).
- Two feature PRs:
  - #394 (**breaking**): applicable environments on real artefacts, the content side of Charter I-1.
  - #404: a release carries a registration index.
- Batch restamps 3.12.3 and 3.12.4 (#393, #397). Docs site on doc-kitty 0.8.0 (#395).

### 1.5 Wayfinder — 26 PRs (architecture and decision records, no code)

- Operations Untangled Kitty, Hidden Treasure, Clear Deck, First Assembly and Parallax (#26–#29, #52): undertakings, OCDD, the capability review, and the reconciled reference.
- Architect rulings recorded (B2/B3, proportionate review, Option A on review rejection).
- Roadmap reconciled (#50). Research: a 72-hour direction check (#49) and Pawl and Claw on ratchet friction (#48).
- Every active page now requires a verified stamp (#43).

### 1.6 Doc Kitty — 15 PRs

- Releases **0.8.0** (#488) and **0.8.1** (#491) are tagged in the repository. They were consumed by Core, Charter, Open Packs and Wayfinder.
- Features:
  - Print layer with section and whole-site PDFs (#462, #484).
  - TOM evidence index (#455).
  - Paged hubs (#459).
  - `dockitty-adr-index` binary (#471).
  - Status-conditional required fields (#470).
  - Kitty Variation doctrine staged (#469).
  - PlantUML rendered in the toolkit, which clears four advisories (#490).

### 1.7 Pending — not landed, not released

- **Core:**
  - The fix for #8241.
  - #8261.
  - A fix for #8260.
  - The nightly-reds fix (#8228 / #8230 / #8231).
- **RC9:** not tagged, nothing published to PyPI.
- **Events:** no merges. The read-service pin remains `service-v0.1.0-rc.1`, and the write-service pin is still waiting.

---

## 2. Engineering outcomes

**Architectural disentanglement.**

- *Demonstrated:*
  - Status no longer transitively loads charter activation (#8213).
  - Status evidence and review types now come from the Events package instead of being copied (#8182).
  - Kernel ownership of paths, worktree and runtime-root answers was tightened (#8181, #8193, #8167).
  - Lower-layer test suites no longer need the application (#8196).
- *In Charter:* closures are composed independently (#745) and authorities are separated into scopes (#746). Both are real responsibility separations at the service boundary.

**Removal of obsolete and compensatory machinery — what disappeared entirely.** These mechanisms are gone, not relocated:

1. The **retrospective completion gate** chain (`retrospective/gate.py`, `mode.py`, `retrospective_hook.py`, `retrospective_terminus.py`). It was a self-declared authority with no caller.
2. The **compatibility-shim registry** and `doctor shim-registry`. Shims are now disallowed.
3. The **SaaS invocation propagator**, its client-factory seam and its projection policy table, plus the **SaaS-sync flag** everywhere.
4. The **assert-scoped wall-clock collection scan**, which ran in every pytest process. Its cache and CI step went with it.
5. The **central architectural size baseline** (`_baselines.yaml`) and the own-root ratio floor, plus five gate-local counts.
6. **105 migration modules** below the 3.2.7 floor, plus `upgrade/compat.py`, `feature_meta.py`, `skill_update.py` and the legacy codex-hash and residue-successor helpers.
7. `migrate_lifecycle_envelope`. The rows it rewrote stay readable.
8. The **`merge` command names**.
9. Three expired re-export shims (`specify_cli.missions`, the mission CLI module, `charter.primitives`).

In total, Core deleted **125 source files** and **147 test files** and added 13 source files.

**Operational integrity and recovery (demonstrated by fix and test, per PR).**

- A killed consolidate can now be recovered with a command (#8101).
- Status-log event loss is refused at write and commit, and reported by validate (#8187).
- Placement never silently falls back to the wrong branch (#8188).
- Worktree removal keeps commits only it held (#8102).
- Rollback re-runs work without `--abort` (#8210).
- Releases cannot publish divergent bytes (#8040).

These close real, reproduced defects. They are not hypothetical hardening.

**Verification quality and maintainability.**

- About 50k test lines were removed. Most were tests of deleted code. A distinct share (~5k) pinned upstream wording, their own fixtures, or could not fail.
- Gates moved from counting proxies (size baselines, ratio floors, name censuses) to structural or allowlist checks.
- More command tests now run per PR rather than nightly only (#8113, #8114).
- *Unverified here:* whether coverage of live behaviour changed. That rests on per-PR diff-cover and the reviewers' claims, not on any measurement in this report.

**Development and operational friction.**

- *Measured in PR bodies:*
  - Upgrade preview setup dropped from ~14 s × 26 cases to once per process (#8069).
  - Pack validation no longer re-parses 245 files per call (~850 ms each) (#8065).
  - Cascade activation parses each file once per walk (#8068).
  - The wall-clock scan's whole-tree rescan on every test edit is gone (#8089).
- *Charter:* context walk 21.5 s → 8.7 s (#735). Calls per walk 57 → 26 (#750).
- *Counter-signal:* the consolidate git-spawn budget had to be **raised** (517 measured, ceiling 530, #8129), and an owned-checkout performance budget was recalibrated after #8045 (#8141). Integrity checks have a real cost.

**Charter integration readiness.**

- The Charter service now has:
  - Scoped tokens.
  - A consumer quickstart.
  - Diagnosable errors.
  - A verified build supply chain.
  - A generated Python client checked against the built jar.
  - A content counterpart in Open Packs (#394).
- *Not yet:* Core does not consume the service. That remains successor-architecture work by charter ruling, and no Core PR in the period wires it. Readiness has improved on the producer side only.

**Release readiness.**

- *Improved:* publish integrity (#8040), the scoped Legacy gate (#8039), an upgrade floor with a smaller migration surface (#8132 and follow-ups), and experimental gating of `consolidate-mission` (#8043).
- *Open:* RC9 is untagged. Four Core fixes are pending (§1.7). The nightly still had reds attributable to the floor change (#8142, #8259, plus the pending #8228/#8230/#8231). The #5043 token fix needs a maintainer action.

---

## 3. Quantitative perspective

**Classification rule.** The order matters; the first match wins.

1. **generated**: the whole PR, if its title is a regenerate, recapture, restamp or release; otherwise any of these files:
   - lockfiles (`uv.lock`, `package-lock.json`, …);
   - `CHANGELOG.md`, `docs/changelog/unreleased/`;
   - `.github/ci-shard-timings.json`;
   - agent copies (`.claude/`, `.agents/`, …);
   - `fixtures/`, snapshots, `generated/`;
   - docs retrieval indexes, inventories and ADR indexes.
2. **process**: `kitty-specs/`, `.kittify/`.
3. **test**: `tests/`, `test_*`, `*_test.*`, `*.test.*`, `src/test/`, `*Test.java`, `.feature` files.
4. **docs**: `docs/`, `*.md`, `*.mdx`, `*.rst`, README.
5. **production**: everything else, including source, workflows and build config.

Line counts are PR diff additions and deletions as merged. Stacked PRs can count a line twice; the effect is small.

| Repo | Production | Tests | Docs | Generated | Process |
|---|---|---|---|---|---|
| Core | +10,653 / −24,306 (**−13,653**) | +16,827 / −49,689 (**−32,862**) | +1,775 / −828 (+947) | +132,958 / −134,177 (−1,219) | +56 / −28 |
| Charter | +26,413 / −3,676 (**+22,737**) | +11,603 / −2,715 (**+8,888**) | +9,546 / −716 (+8,830) | +4,384 / −120 (+4,264) | +675 / −21 |
| Open Packs | +1,677 / −1,078 (+599)¹ | +44 / −22 | +451 / −367 | +7,974 / −6,366 (+1,608) | — |
| Wayfinder | +84 / −69 | — | +50,812 / −8,329 (+42,483) | +9,660 / −1,246 | — |
| Doc Kitty | +7,800 / −342 (+7,458) | +7,235 / −52 (+7,183) | +2,378 / −70 | +4,664 / −1,482 | +11,929² |

¹ Open Packs "production" is mostly YAML doctrine content, not code.
² Doc Kitty's `.kittify/` and `kitty-specs/` entries are mission artefacts from its own adoption.

Core's "generated" figure is almost entirely the three shard-timing recaptures (#8130, #8150, #8232: about 130k lines churned). It is not authored work.

**Core removals of note:**

- 105 migration modules (`src/**/migrations/m_*.py`).
- 125 source files and 147 test files deleted.
- The largest subtree deletion is `src/specify_cli/upgrade`, net −16.3k, from the floor work.
- Deleted mechanisms are listed in §2.

**Dependencies:** none were removed from Core's runtime set. Docs-site: astro-plantuml was dropped in doc-kitty (#490), and patched JS dependencies came in via #8208.

**Activity and agent contribution (descriptive):**

- 1,823 commits on merged PR branches. Commit author: "Claude" on 1,602, Stijn Dejongh on 201, the CI bot on 13, others on 8.
- 58 distinct Claude Code sessions are identifiable by trailer.
- 73 PRs carry no session trailer. These are mostly bot regenerations and squashes made without one.

---

## 4. Overall assessment

**More reliable now than on Friday (demonstrated):**

- Recovering a killed or failed consolidation needs no hand edits.
- Lost status events cannot be silently committed.
- Placement no longer guesses a branch.
- A release cannot publish different bytes than it built.
- Upgrade has an explicit floor, and previews agree with the real run.

**Easier or with less machinery (demonstrated):**

- Core lost several self-described authorities that nothing consulted: the completion gate, the shim registry, the SaaS propagator, the size baseline and the wall-clock scan.
- About 40k lines of migration code and tests are gone.
- Shims are now disallowed.
- One command name (`consolidate`) replaces two.

**Expected but not yet shown:**

- Lower per-PR CI time and fewer false reds from the retired scan, gates and wording pins. No CI duration comparison was made here.
- Fewer future upgrade defects, because of the smaller migration surface.

**Material liabilities that remain:**

1. RC9 is unreleased, with four pending Core fixes and recent nightly reds.
2. The integrity guarantees added many refusal codes and layered rules (see the length of the consolidation sections in CLAUDE.md). Their cost shows in the raised git-spawn budget.
3. Core does not consume the Charter service yet, and Events shipped nothing.
4. #5043 needs a maintainer token action.
5. Two **breaking** CLI removals (#8086, #8218) need release-note coverage.
6. Charter grew about 31k lines in one weekend, under a new authority model that is a fresh surface for defects.

**Did we reduce future work, or mostly pay down defects?** Both, unevenly by repository.

- **Core** mostly paid down accumulated defects and removed machinery. The defect fixes close debt, and the deletions reduce *future* work: fewer migrations to keep green, fewer proxy gates to satisfy, no shims to track. That reduction is structural and likely durable.
- **Charter** went the other way: new capability and new surface. That surface will generate its own work.
- **Wayfinder and Open Packs** mainly reduce ambiguity in decision records and doctrine. That is an input to less rework, not yet evidence of it.

---

## 5. Contributions leaderboard 🏆

Every PR was opened under the operator's account (`stijn-dejongh`), except one community PR. So a leaderboard by PR author is not informative, and this one is built from commit metadata instead. These numbers describe how the work was done; they do not measure contribution value.

**By repository (merged PRs).**

| Rank | Repository | PRs |
|---:|---|---:|
| 🥇 | spec-kitty (Core) | 142 |
| 🥈 | spec-kitty-charter | 49 |
| 🥉 | spec-kitty-open-packs | 33 |
| 4 | wayfinder | 26 |
| 5 | doc-kitty | 15 |
| 6 | spec-kitty-events | 0 💤 |

**By commit author (commits on merged PR branches).**

| Rank | Author | Commits |
|---:|---|---:|
| 🥇 | Claude (agent sessions) | 1,602 |
| 🥈 | Stijn Dejongh (operator) | 201 |
| 🥉 | spec-kitty-ci-bot | 13 |
| — | Arav Kekane, Rahul Dewasi, NginxL, barry, Vamika Singhal (community; Vamika opened Core's one non-operator PR) | 6 |

**By agent session (merged PRs touched, from `Claude-Session` trailers).**

| Rank | Session (prefix) | PRs | Repos |
|---:|---|---:|---|
| 🥇 | 019C2Tk4AmrK | 32 | Core |
| 🥈 | 01E5wJU9dv86 | 22 | Charter, Open Packs |
| 🥉 | 01JuXv6eDSze (this lab's dispatcher) | 21 | Core, Open Packs, Doc Kitty |
| 4 | 019C2Tk5TZB5 | 20 | Core |
| 5 | 01E5wJUCHXrq | 13 | Charter |
| 6 | 01E5wJUAKSeY | 11 | Charter |
| 7 | 01E5wJU9bj9w | 9 | Open Packs |
| 8 | 019C2Tk2VFnb | 8 | Core |

**By model trailer (PRs carrying the trailer).** Generic "Claude": 133; Opus 5.5: 131; Fable 5.2: 8; Sonnet 5.5: 3; Codebuff: 1.

**Honourable mentions.**

- 🧹 **Biggest broom:** #8132, upgrade floor, −40,780 lines.
- 🏗️ **Biggest build:** Charter #741, I-1 applicable environments, +10,876 lines.
- ⚡ **Fastest win:** Charter #735, context walk 21.5 s → 8.7 s.
- 🪦 **Most honest deletion:** #8082. It removed a gate that claimed to be the authority but that nothing ever called.
