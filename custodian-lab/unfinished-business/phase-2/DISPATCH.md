# Dispatch: Operation Unfinished Business, Phase II (Restoration)

13 December 2026. Authority: the human operator (Captain), after consultation
with the Custodian engineering advisor. Relayed in substance by the lab
dispatcher. The Phase I submission (`../submission.md`) is accepted as research
evidence; its negative result (no forgotten predecessors, no test-enforced
parallel historical tracks) is to be preserved.

## Mandate
Implement module disentanglement and the next round of test and verification
decalcification. Do not wait for RC9/RC10/4.0 allocation before implementing.
Engineering execution, landing order and release allocation are separate
decisions; material changes affecting the RC9 candidate need coordination
through the operator before landing. No publication, tag or freeze.

## Coordination
The Legacy dispatcher runs in a separate environment. No cross-environment
sessions. Use GitHub issues/PRs, repository history, and requests relayed by the
operator: when information is missing, send the lab dispatcher a concise
request for Legacy. Legacy owns RC9 remediation, including placement, migration
and integrity. Inspect open PRs and issues before changing overlapping code;
release-critical Legacy corrections win where changes genuinely compete.

## Captain's placement ruling [D]
Work-package specs, planning artefacts and internal operational updates must
not be pushed to protected main. Destinations: the topic branch for
single-branch arrangements; the coordination worktree for lanes+coord and
coord+single-lane. Implementation contributions and coordination updates have
distinct placement responsibilities. Missing Mission metadata must never
silently select a destination. Branch protection is not a substitute for
correct placement; never recommend bypassing it. The lab does NOT implement
this fix: record the reproduction in the tracker against Legacy work.

## Streams
- **A. Module disentanglement (implement).** kernel, glossary, charter,
  runtime, mission_runtime, specify_cli hubs. Deferred upward imports, public
  entry points, composition/initialisation, shared path resolution, packaging
  assumptions, duplicate types, transitional compatibility, dependencies via
  shared infrastructure. Implement the two small moves below mission_runtime
  (base-location constant; refusal vocabulary) where responsibilities and
  consumer contracts support it, then further coherent increments. Remove
  dependencies, reuse abstractions, correct direction, consolidate genuinely
  identical responsibilities. No new abstraction just for graph cosmetics; no
  presumption of separate distribution.
  Also: describe the layer ledgers honestly; do not auto re-key them; retire
  allowances through dependency correction where possible, otherwise state each
  allowance's responsibility and termination condition. Reconcile ADR
  2026-08-02-1 and wheel descriptions with recovered intent; remove obsolete
  packaging metadata/machinery with no consumer; if the distribution model is
  genuinely unresolved, present the decision.
- **B. Duplicate responsibilities (investigate, implement where settled).**
  (1) Core/Events transition rules: never copy one table into the other;
  separate domain legality, actor authorisation, event admissibility; record
  Events-consumer compatibility; refer semantic decisions to the operator.
  (2) Template precedence: project ordinarily beats user-global; separate
  explicit operator selection from default discovery; if public contracts
  conflict, present the decision. (3) Status types: consolidate where
  compatibility allows. (4) Runtime root: reconcile with #8167, no duplicate
  change. (5) Repo roots: separate git-repository context from Spec Kitty
  project context; a submodule may have its own git root inside an enclosing
  project; examine what each consumer asks; prepare a coherent separation, not
  a universal answer.
- **C. Decalcification (implement now).** Root conftest's eager imports are
  evidence of coupling, not a count target. Global fixture initialisation,
  unnecessary application imports, cross-responsibility fixtures, hidden
  inter-module test dependencies, private patching, duplicate verification,
  incidental-structure tests, obsolete fixtures, exception ledgers, CI
  selection and cost. Make lower-level tests independent of unrelated
  application setup; prefer local/explicit fixtures. Preserve behaviour,
  negative cases, integrity, recovery, compatibility. Do not delete expensive
  tests for being expensive; fix expensive product behaviour. Retire redundant
  production paths together with their verification. No deletion quotas,
  import-count targets, coverage targets, new fixture framework, registries or
  finer policing without demonstrated benefit.
- **D. Migration and integrity research (investigate only).** Floor 3.2.7 on
  real 3.2.7 installs and representative data; standalone `migrate` commands
  vs the compatibility boundary (diagnostics vs recovery vs provisioning vs
  historical mutation; protect by integrity condition, not command name). F1
  lifecycle envelope migration: necessity, postcondition, truthfulness of
  ledger adoption, downstream consumers, consequences, appropriate treatment.
  #8152 item 2: resolve the "abc" contradiction by controlled comparison
  (start state, revision, invocation, preview interface, result). #8096: supported
  recovery vs external damage; corruption never excuses silent loss of recorded
  events. Historical migration closure: active transformation, provisioning,
  repair, shared implementation, historical evidence; blockers to retirement.
  No fixes; Legacy owns remediation.
- **E. Issue tracker runner (records only).** For each material finding
  (placement defect, migration findings, module entanglement, verification
  liabilities): search issues/PRs, update existing records, file new ones only
  when not represented; reproduction, intended vs actual behaviour,
  consequences, remedies and limits, Legacy ownership/overlap; distinguish
  confirmed defect, architectural question, hypothesis. No duplicate issues, no
  fixes, no compulsory milestones, no count targets.

## Rules for implementing streams
Branch `claude/ub2-<slug>` from current origin/main, one coherent change per
PR, opened as DRAFT, never merged by the author. Check open PRs (including other
lab PRs) for file overlap first. Follow Core's test policy and Purpose before
proxy. Record the actual sequence, commands and counts. The lab dispatcher
arranges proportionate fresh-context review; the landing run lands.

## Reporting
Preserve labels [HE]/[O]/[RV]/[I]/[H]/[R]/[D]. Report disproved or abandoned
opportunities and why. No new general reconnaissance report. Output feeds the
next Navigator submission.
