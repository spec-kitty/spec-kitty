---
title: "Operation Pawl and Claw: ratchet assessment, first synthesis"
description: "Which mechanisms in Core restrict change in one direction, what they protect, how they have actually been adjusted, and what to do about each."
doc_status: draft
updated: 2026-12-13
---

# Operation Pawl and Claw: ratchet assessment, first synthesis

Custodian Laboratory, 13 December 2026. Commissioned by the Captain under K5,
relayed by the lab dispatcher. Core `origin/main` at `230580366`. Nothing here
is a decision. This is not an inventory and proposes no registry, gate,
template or recurring audit.

**Labels.** [HE] historical evidence (commit, issue, ADR). [O] source
observation. [RV] run here. [I] interpretation. [H] hypothesis. [R]
recommendation.

**Limits.** One runner, no delegate. The clone's history starts 2026-11-02
(3,003 commits), so "over time" means the last six weeks plus what comments,
ADRs and Crime Scene record of earlier changes. Core, plus the two pack trees
as fetched into Core (`packs/built-in`, `packs/internal`); the Open Packs
repository's own tooling, Charter, Events and Doc Kitty were not examined.
Wayfinder was read at `c915394` for prior findings: Crime Scene has a record
(`docs/research/crime-scene/`); Counterflow is a stream of Evolutionary Bridge
(`docs/research/evolutionary-bridge-2026-12/`); Decalcification has no
research record of its own there and is only referred to. No experiment was
run beyond one already-made observation on PR #8189.

## Prior rulings and research this builds on

- **ADR `2026-09-14-1` (census-floor ratchet adjudication), Accepted.** Four
  census ratchets were judged one by one: a count floor deleted outright, a
  golden-count ban retired, a marker baseline already gone, shard maps kept
  for their partition properties only. [HE] The precedent for judging a
  ratchet by what it protects already exists.
- **ADR `2026-09-30-1` (allowlist ratchets are priced debt), Accepted.** An
  allowlist ratchet costs CI on every run and keeps a known defect alive. The
  default end state of a defect-class gate is an empty allowlist; a transient
  allowlist needs an issue, an owner and an exit date; "a ratchet with no
  owner or exit date is a finding, not a baseline to re-pin". [HE] Its
  confirmation clause expects the count of non-zero baseline entries to go
  down over 4.x.
- **Crime Scene, Core report** (Wayfinder). It counted 52 commits touching
  `_baselines.yaml` over the full history and noted that entries carry long
  narrative justifications; its synthesis says shrink-only baselines "stop
  growth and leave the stock"; it flagged the git-spawn ceiling as a proxy
  cost paid inside data-loss fixes (E-3) and corroborated an earlier
  "Incentives" table naming helper tests, diff-cover, red-first and shrink-only
  ratchets. [HE] This synthesis agrees with all four and adds what happened
  since: the spawn ceiling was demoted to advisory (section G).

[I] So the question "are ratchets good?" is already settled in governance:
they are priced debt, judged case by case. What this assessment adds is how
the mechanisms have behaved since those rulings, and where the rulings' own
requirements (owner, exit date) have turned into unread text.

## Answer in brief

1. **Most of what is called a ratchet in Core is an adjustable budget with a
   one-line toll, and it is adjusted routinely.** [HE] The central baseline
   file fails on growth until the author edits the number and writes a
   `# justification:` in the same PR. Raises are recorded and unremarkable.
2. **The interaction hypothesis is mostly not supported.** [HE] A legitimate
   increase does not force an unrelated reduction: it forces a justified edit
   of the cap. One weaker chain is real and observed: a gate that measures by
   test location or import form makes authors add a second test for behaviour
   another test already covers.
3. **The real costs sit elsewhere:** in descriptions that claim more than the
   mechanism does ("shrink-only", "drain by"), in historical measurements kept
   as limits (ratios, floors), and in two gates whose measurement conflicts
   with another rule.
4. **Several ratchets demonstrably protect value** and should be kept as they
   are. They are listed under "Negative findings and counterexamples".

## The mechanisms, by kind

### A. Size caps on hand-edited allowlists (`tests/architectural/_baselines.yaml`)

- **What it is.** 29 enforced leaves. Growth above the cap fails; shrinkage
  records a note; raising the cap needs the YAML edit and a justification
  comment in the same PR. [O: file header, `test_ratchet_baselines.py`]
- **Kind.** Adjustable engineering budget with a visible toll. Not shrink-only
  in mechanism, whatever the comments say.
- **Has it tightened?** In six weeks: 7 lowerings, 1 raise, by a diff of the
  numeric lines. [RV] Every lowering followed a real removal (read-door
  readers moved, caller-less code deleted). [HE: `70c91b798`, `a6a2558e0`,
  `a5af39b65`]
- **Are raises ordinary?** Yes. [HE] `known_line_jumps` 4 to 6 when the 3.2.7
  upgrade floor removed migrations (`c2b66f152`), with a two-line reason. The
  file's comments record earlier ones: 3 to 5 (2026-08-25), 37 to 38
  (#3831/#4088), and a "deliberate bump" 6 to 7 later re-lowered. None shows
  an offsetting reduction elsewhere.
- **Disposition:** retain as an adjustable budget. [R] Clarify purpose: call
  the caps "justified-growth caps", not "shrink-only", in the file header and
  ADR `2026-09-26-1` (see RC9 item 2).

### B. Subpackage allowlists for the layer inversion (`test_layer_rules.py`)

- Covered by Unfinished Business. They bound which subpackages are imported,
  not how many imports exist; upward imports roughly doubled under a constant
  row count. [RV, stream D] Described accurately by draft PR #8194.
- **Kind.** An allowlist whose description was a ratchet and whose mechanism
  was not.
- **Disposition:** clarify purpose (done in #8194). [R] Do not re-key or add
  an import-count cap: the operator prefers disentanglement to finer
  administration, and no count has been breached that anyone meant to hold.

### C. Exact-row allowlists (charter activation boundary, status read door)

- **What they are.** Keyed by (file, module) or by enclosing function; new
  rows and stale rows both fail. [O]
- **Do they work?** Yes. [HE] The read-door list went 45 to 33 in four days in
  November as readers moved to the door. The activation list went 235 to 227.
- **Stale purpose, twice.** [O]
  - The activation baseline's comment says "Drain target: 4.0.0 GA (charter
    extraction precondition, #6099)". The charter's 2026-12-10 note says the
    seam work is successor architecture, not a Legacy 4.0.0 gate. The drain
    target no longer exists as stated.
  - The read-door list says "drain by 2026-12-31"; nothing reads the date.
    [RV, stream D] #8198 now says so in a comment.
- **Kind.** Deliberate shrink-only policy (rows) plus an administrative
  ratchet (the drain promise).
- **Disposition:** retain the row checks; clarify purpose of the two drain
  statements (RC9 item 3). Whether a missed date should ever fail is an
  operator decision; [R] no.

### D. Diff-cover, 90% of changed critical-path lines (`ci-aggregate.yml`)

- **Kind.** A fixed threshold, not a ratchet: it does not move with history.
- **Observed value.** [HE] It found three untested fail-closed branches of an
  integrity check (`2034dedf7`, #8003) and an arm that could never run, which
  was then deleted (`941230000`).
- **Observed cost.** [HE] `87d753f00`: a refusal was "exercised only by an
  out-of-matrix CLI test, so per-PR diff-cover kept reporting the line as
  uncovered. A direct library test now pins it." The behaviour was already
  verified; the gate could not see it because of where the test lives. This is
  the interaction in section "Interaction hypothesis" below.
- **Guidance.** `AGENTS.md` already says to meet the gate with meaningful
  tests and to escalate, not bypass, when only a coverage-only test would pass
  it (Purpose before proxy, 2026-12-08). [O] That is the right counterweight
  and it is recent; there is no evidence yet of how it is used.
- **Disposition:** retain. Address the interaction (longer-term item 1).

### E. Complexity ceiling 15 (ruff `C901`, Sonar `S3776`)

- **Kind.** A threshold with two ordinary escapes: 22 whole-file exemptions in
  `ruff.toml` and 27 per-function `noqa: C901` in `src`. [O] The exemption
  list is not capped by any gate (#7155 item 1) and went 25 to 22 in six
  weeks without one. [RV]
- **Guidance tension.** `AGENTS.md` says both "keep it at <=15 by extracting
  small helpers" and "do not extract only to satisfy a metric". [O] Only four
  commits in six weeks cite complexity at all, so there is no evidence of
  widespread metric-driven extraction in this window. [RV]
- **Disposition:** retain as an adjustable budget. [R] Do not add the
  shrink-only cap #7155 proposes for the exemption list: it is shrinking
  without one, and a cap would be new enforcement for an unbreached
  expectation.
- **Related proxy.** "Repeated literal >= 3 times becomes a constant"
  (`S1192`) is cited 77 times in `src` comments. [O] It produced the
  `KITTY_SPECS_DIR`-style constants that several name-matching gates now key
  on. Not harmful by itself; noted as a proxy that has become load-bearing for
  other gates.

### F. Foreign-coverage baseline (`.github/ci-foreign-coverage-baseline.json`)

Three different things in one file. [O]

- **Dark-package lists.** New members fail. Until #8198 nothing removed a row,
  so 9 of 37 rows were stale. [RV, stream C in #8198]
- **Own-root ratio floors.** A module's share of test files importing its own
  package may not fall more than 8.5% below a *recorded measurement*. This is
  a historical measurement used as a normative limit.
  - [HE] It has resisted legitimate change: the file's own notes record
    "landing recaptures" where a PR that added real-CLI tests lowered the
    ratio and had to re-record it with a paragraph of explanation (PR #5040,
    2026-09-26; PR #5445, 2026-09-30).
  - [O] The floors are now far below live values (for example `agent` 0.025
    against 0.39, per #8198), so today the check rarely binds.
- **Reachability ("truly dark").** A new package or module that no test
  imports fails.
  - [RV] Observed today on #8189: `mission_runtime.refusals` was fully
    exercised through the package root, which is the only import path the
    surface rule (MR-1/MR-2) allows outside the package, and the guard still
    failed until a test imported the submodule by its dotted name.
  - [HE] The same happened in PR #5445 (`mission_runtime.claim_commit`).
  - [I] Two mechanisms disagree about what counts: one says "import from the
    root", the other counts only direct imports.
- **Disposition:** dark-package lists: retain. Ratio floors: relax or replace
  a proxy (decision 2). Reachability: address an interaction (longer-term 2).

### G. Time, size and spawn budgets

- **Shard timings.** Recaptured by an automated commit about weekly. [HE:
  five `chore(ci): automated shard-timings recapture` commits] An adjustable
  budget with its adjustment automated. Healthy.
- **Performance budgets.** [HE] `adb340835` (#8140): a speed-up made the
  planted-regression control stop clearing its limit, so limit, floor and
  plant were re-derived from fresh samples and recorded in ADR `2026-10-05-2`.
  A legitimate *improvement* tripped the budget and was accommodated in one
  commit.
- **Git-spawn budget for `consolidate`.** [HE] Promoted to a per-PR job, then
  made report-only by operator ruling on 2026-12-10 because "a required job
  could stall the pull-request flow on a breach that already landed on main",
  then given a retirement condition and "not promoted to a required gate just
  because the budget gains headroom" (`9d79121a2`, `a295e0423`, #8060).
- **Disposition:** retain as adjustable budgets. These are the clearest
  examples of budgets governed well.

### H. Migration immutability and the upgrade floor

- **Kind.** A deliberate monotonic guarantee: a shipped migration is never
  edited; drift is audit-only; order is fixed by a manifest. [O: `AGENTS.md`,
  ADR `2026-10-17-1`]
- **Accumulation and its exit.** The obligation grows with every release. The
  3.2.7 floor is the exit: migrations below it were removed in one change, and
  the dependent cap was raised with a reason. [HE: `c2b66f152`]
- **Disposition:** retain a monotonic guarantee. The floor is the model for
  how an accumulating obligation gets a retirement rule.

### I. Required checks

- `aggregate-gate` asserts that its `needs:` set equals a named set, so a job
  cannot be added to or dropped from the merge path silently; Sonar is
  reported, not required. [O] Deliberate, and it has been used to *remove* a
  job from the merge path (the spawn budget above).
- **Disposition:** retain a monotonic guarantee.

## Interaction hypothesis

> A legitimate dependency increase forces an unrelated reduction, which forces
> refactoring, which hits coverage, which adds tests, which raises execution
> cost.

| Link | Evidence | Verdict |
|---|---|---|
| Increase forces an unrelated reduction | No instance found. Caps are raised with a justification; no raise in the record is paired with an offsetting cut. [HE] | Not supported |
| Reduction forces refactoring | Not reached. | Not supported |
| Refactoring hits coverage | Plausible wherever a moved line is a changed critical-path line. No instance found in this window. [H] | Unverified |
| Coverage adds tests | Yes, in two forms. Valuable: untested integrity branches (`2034dedf7`). Duplicative: a line already tested out of matrix (`87d753f00`); a module already tested through its package root (#8189, #5445). [HE][RV] | Supported, in part |
| Tests raise execution cost | True in principle. The added tests found here are small unit tests. The budgets that would feel it are recaptured automatically. [I] | Weak |

[I] The chain as stated does not operate. The observed interaction is shorter
and has a different cause: **a gate measures by where a test lives or how it
imports, and the selection rules for the per-PR matrix or another gate's
import rule put the real verification out of its sight.** The author then adds
a second, smaller test. Each instance is cheap. The cost is duplicated
verification and guidance that teaches "add a test the gate can see".

## #8198 (stream C): does lowering caps to live create a ratchet?

- **Caps to live.** No. [I] The mechanism was always "growth needs a justified
  edit"; headroom only meant some growth escaped that. Lowering seven caps
  restores the designed behaviour, and raising stays a one-line, self-serve
  edit with precedent. The largest gap (61 against 10) has no known cause and
  was never a chosen budget. [O, #8198]
- **One caution.** #8198 itself notes that an open PR which used old headroom
  will now need its own cap edit. [R] Its body, and the baseline file header,
  should say plainly that raising a cap with a reason is the expected response
  to legitimate growth, and that no offsetting reduction is asked for. The
  current failure hint already offers both options ("remove the new entry or
  edit `_baselines.yaml` with a justification"); the header says "growth
  requires ... a comment naming why growth is acceptable", which reads as
  exceptional.
- **The stale-row hard fail.** The PR as first written added
  `test_every_recorded_dark_package_is_still_dark`, which makes the
  dark-package lists exact in both directions: a change that gives a dark
  package its first test must also delete its row. [O] That was new
  enforcement on exactly the changes one wants to encourage. The dispatcher
  reports that the test has been dropped on its instruction and that the
  operator ratified the drop. [relayed] The head I fetched (`71be46020`,
  updated 17:09 UTC) still contained it, so the removal had not been pushed
  when I looked. [O] With the test gone, the stale rows are still removed
  once by hand, which is the right size of change.
- **Recommendation:** do not block #8198. Ask for the wording above.

## Open Packs, as far as it feeds the observed chain

Read from the pack trees fetched into Core at the current pins. [O]

- **`frozen-baseline-shrink-only-ratchet` (built-in, ships to every
  consumer).** Its mechanics match Core's baseline file: fail on growth, warn
  on shrink, raise only with a rationale in the same PR. Its last step goes
  further: every debt category "MUST shrink by a minimum number of entries per
  major release, with an explicit target of zero by a stated version", with
  "an owner ... and an exit date for every non-zero category", to be verified
  "at each release cut".
  - [I] This is where Core's drain statements come from. Core follows the
    writing half (targets and dates in comments) and nothing performs the
    verifying half, so the dates go stale (section C). A consumer who adopts
    the tactic gets the same result unless they also build the release-cut
    check, which the tactic does not provide.
  - The name itself says "shrink-only" for a mechanism whose third step is how
    to grow the baseline.
- **`spec-kitty-ratchet-cost` (internal).** States the 2026-09-30 ruling
  faithfully: price the ratchet, close with an empty allowlist, drain as
  campsite work. One of its failure modes reads "Re-pin instead of drain: a
  baseline is lowered or re-pinned by hand while the remaining entries have no
  exit date". [I] Lowering a cap to its live value, as #8198 does, is not that
  failure (nothing is re-pinned to keep debt), but the sentence can be read
  against it. Worth one clarifying clause.
- **Coverage guidance.** `quality-gate-verification` (built-in) says to
  "confirm the repository coverage target for new code is met, or record the
  accepted reason it is not yet met". [O] That already allows the honest
  exit. The internal landing procedure warns against "coverage disguised as a
  duplicate". Neither pushes toward coverage-only tests. No correction needed.
- **Review squad expectations.** Not examined beyond the above; no evidence
  in this window ties a squad finding to a compensatory change.

**Disposition:** clarify purpose in the built-in tactic (name and last step).
Pack content is authored in `spec-kitty-open-packs`, and the built-in tier
governs consumers, so this is a proposal for that repository, not a change
made here (decision 5).

## Output

### 1. Cheap, coherent improvements suitable for RC9

All are wording changes; none adds or removes a check.

1. **Land #8194** (ledger descriptions). Already drafted and reviewed.
2. **Rename the claim, not the mechanism.** Done as draft PR #8202: the
   `_baselines.yaml` header now says a cap is a budget that makes growth
   visible, that raising it with a justification is the ordinary response to
   legitimate growth, that no offsetting reduction is expected, and that a cap
   does not drain a list. Correction to my first draft: ADR `2026-09-26-1`
   uses "shrink-only" for the dark-package lists, where it is accurate (a new
   member fails), so no ADR amendment is proposed.
3. **Correct two drain statements.** The read-door "drain by 2026-12-31" is
   annotated by #8198. The activation-boundary comment's "Drain target: 4.0.0
   GA" (the charter no longer gates Legacy on it) sits on a line #8198 edits,
   so it waits for #8198 to land; one comment line then.
4. **One sentence in `AGENTS.md`'s test policy:** when a per-PR gate reports a
   line or module as unverified and an existing test already verifies it, say
   so in the PR and prefer moving or enrolling that test over writing a second
   one. This extends Purpose before proxy to the one interaction that is
   observed. It needs the operator's agreement, since it is guidance text.

### 2. Material questions for the architect or operator

1. **Reachability against the package-root rule.** Should the truly-dark guard
   count a module as reached when a test exercises it through its package's
   public root? Today the two rules pull in opposite directions (section F).
2. **Own-root ratio floors.** Keep a measured ratio as a limit, replace it
   with the dark-root check alone, or drop it? It has resisted legitimate
   change twice and now sits too low to bind.
3. **Per-PR matrix against diff-cover.** Should a line verified only by an
   out-of-matrix or nightly test count for the per-PR coverage gate, or should
   such tests be enrolled in the matrix when they are the only verification of
   critical-path code?
4. **Drain promises.** Is "drain by release X" a commitment or a description?
   If a commitment, who is told when it is missed; if a description, remove
   the date. ADR `2026-09-30-1` requires an exit date; it does not say what
   happens when the date passes.
5. **The built-in ratchet tactic.** Should the consumer-facing tactic keep
   "MUST shrink by N per major release ... verified at each release cut" when
   Core itself does not perform that verification? Options: soften it to
   "state the owner and the condition under which the list ends", or keep it
   and have Core do it. Also whether to rename it, since it describes a cap
   that can be raised.

### 3. Longer-term candidates

1. Give diff-cover the out-of-matrix evidence for critical paths, or enrol
   those tests; then the duplicate-test pattern stops at its source.
2. Teach the reachability guard about package-root exports (depends on
   decision 1).
3. Split `ci-foreign-coverage-baseline.json` by kind: exact lists and measured
   ratios are governed differently and should not share one description.
4. For accumulating obligations other than migrations (grandfathered dead
   symbols, legacy contract allowlist at 151 rows), decide whether each has an
   exit like the upgrade floor, or is simply accepted residual cost.

### 4. Negative findings and counterexamples

- **No forced offsetting reductions.** Not one raise in the record is paired
  with an unrelated cut.
- **Raising a cap is ordinary.** Four recorded raises with short reasons.
- **Legitimate change accommodated cleanly:** the performance budget after a
  speed-up (#8140); the spawn budget demoted to advisory with a retirement
  condition (#8003, #8060); `known_line_jumps` after the upgrade floor.
- **Gates are retired when their subject goes.** [HE] `2ac72f0ee` removed
  gates with a retired subject, a stronger twin, or a wording-only check;
  `51011fa6d` removed an exclusion step that excluded nothing, with 1,538
  lines of oracle and ledger.
- **Ratchets that protect value:** exact-row allowlists that drained (read
  door 45 to 33; activation 235 to 227); diff-cover on integrity branches;
  migration immutability; the `aggregate-gate` set-equality check.
- **Complexity is not driving visible churn** in this window (four commits).
- **The C901 exemption list shrinks without a cap.**

### 5. Reusable insights

1. **Ask what moves the number, not what the number is.** A threshold with a
   self-serve, justified raise is a budget. The same threshold with no raise
   path, or one that needs an offsetting cut, is a ratchet.
2. **The key decides what a list can protect.** Keyed by site, a list drains
   and catches additions. Keyed by a coarser unit, it reports adherence while
   the thing it names grows.
3. **A measured value is not a limit until someone chooses it.** Recorded
   ratios and counts become limits by default; they need a purpose or they
   only record history and resist change.
4. **Promises with dates and no reader decay into decoration.** Either
   something reads the date or the date should go.
5. **When two gates measure the same thing differently, authors serve the
   stricter measurement.** The fix is to align the measurements, not to add a
   third rule.
6. **An accumulating obligation needs an exit rule.** The upgrade floor is the
   working example.
7. **Descriptions drift toward the stronger claim.** "Shrink-only" was written
   on mechanisms that are caps with a toll. The description, not the
   mechanism, is what misleads the next reader.

## Recorded on the tracker

Findings and proposed dispositions were posted as comments on #5630 (outbound
allowlists), #7155 (survey items 1 and 6), #7310 (read-door drain date) and
#8060 (spawn budget as a counterexample).

## Not done

- The Open Packs repository's own tooling and CI (only the fetched pack
  content was read).
- A count of PRs that edited a cap against PRs that removed an entry to avoid
  editing it. The commit record shows the edits, not the avoided ones.
- Size budgets other than those named, and the docs link-debt file (its own
  header says "Not a ratchet").
