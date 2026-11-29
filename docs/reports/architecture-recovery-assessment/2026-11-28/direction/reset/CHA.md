---
doc_status: draft
updated: '2026-11-29'
---

# CHA. Charter finalisation and integration, and the 4.x pre-release (items B and C)

Profile `architect-alphonso`: I recommend; the architect decides. No design, no implementation.

Prefixes: `CH:` spec-kitty-charter, `core:` spec-kitty, `OP:` spec-kitty-open-packs. Tags: [read] read now (records at the clone head of 2026-11-28; issues live on 2026-11-29), [executed] a grep or listing, [relayed], [inferred]. "Operator" is the tracker's word for the product owner; every ruling quoted is by `stijn-dejongh` (MEMBER) unless said otherwise.

## 0. Conclusion

1. **The service side is nearly done; the integration side has no plan in the authority.** The Charter repository built phase 1: every cutover read has a contract operation (`CH:` #94 closed 2026-11-19 [read]); 78 of 81 operations are `ready` in the switch-gate register (`CH:contracts/charter/scenarios/switch-gate.yaml` [executed]). By its own rule it does not plan core work "until incorporation" (`CH:docs/development/issue-tracker.md:72-77` [read]). Core's steps are parked at P3 in Post-cutover (`CH:` #361, #73, #74, #76 [read]). The first thing the Charter leg needs is that plan, written in the Charter repository.
2. **Nothing of the integration exists in core.** No charter pin, no generated client, no proxy, no mapping module; the launch policy is off (section 2 [executed]).
3. **Charter's own records put a served answer far away.** "The first route switched to the service needs 1.0.0" (`CH:` ADR-0022 D6, a *default* decision [read]). The evidence for 1.0.0 includes the hosted-first reshape (`CH:` #127, open, breaking) and "the last two minors held no `### Breaking` subsection"; the next candidate carries 12 breaking changes (`CH:docs/plans/release-candidates-2026-11-25.md` [read]). Read literally, a pre-release in which governance reaches the agent through the service is three or four contract minors away. This is the decision that sizes the leg (P1).
4. **Core's records disagree with later Charter records on five points**: the gate, the shadow, one switch-over or per operation, who wins on activation, and what an absent activation key means. Under the steer the Charter records own four of them. Core's texts need explicit supersession; one core issue already says its amendment is deferred for want of facts (`core:` #6099, 2026-11-25 [read]).
5. **The pin freeze ends itself at integration, but as worded it blocks the way there.** It protects the Python loader. The service cannot read the frozen trees' model, and the Python loader cannot read the new one. It needs narrowing to "the Python reader's pins", not lifting (section 4).
6. **Most of the Python charter merely coexists.** The integration requires changing a handful of gates and the tests of the superseded activation model. The 500-odd test files bound to Python objects block the later deletion, not the integration.

## 1. What the Charter repository says remains

### 1.1 Finalisation of the service

| Requirement | Record or issue | State | Waits on |
|---|---|---|---|
| Next candidates: charter `0.2.0-rc.4`, packs `0.1.0-rc.3`, service `0.1.0-rc.4` | `CH:docs/plans/release-candidates-2026-11-25.md` [read]; last tags are the pre-releases of 2026-11-20, service `0.1.0-rc.3` [read, live] | proposed; no tag cut | `OP:` #343 "Charter main fails the packs" green (open, updated 2026-11-29 [read]); then the operator, who alone pushes tags |
| Tag ruleset before any **final** tag | `CH:` #196 [read]; ADR-0046 amendment 2026-11-25 | open; a repository setting | operator |
| First final contract and service release | `CH:` #45; `CH:` #468: "the operator cuts a 0.x release when the feature set is to their liking" (2026-11-12) [read] | open | operator |
| Hosted-first reshape; enum decisions | `CH:` #127 (ADR-0020 D12), #130, #133 [read] | open; #127 untouched since 2026-11-03, breaking, "must be reshaped before 1.0.0" | scheduling; rulings |
| Contract 1.0.0 | `CH:` #128; ADR-0022 D6 [read] | open. Ruling of 2026-11-07: "no cutover step yet. Not even a first operation routed to the service". The conditions it names (#103, #407, #99, #97, #408) are all closed [read, live]; no record lifts the ruling | operator; core's client and proxy (evidence item 1) |
| Project pack written by core registers | `CH:` #452 [read] | open, P1, slice E; refused in the usability run of 2026-11-09; moved to Post-cutover on 2026-11-25 as "a change to core" | core |
| Start-up, offline, budgets, packaging | ADR-0011 d1 "no Python fallback and no cached last-good answer"; ADR-0033: "Offline work keeps a usable charter"; ADR-0057: budgets report-only; ADR-0046: four natives and the jar; `CH:` #71 closed [read] | decided and built; start-up time unmeasured [relayed, A/15 CG-10] | core's seam (#73) |

### 1.2 Integration into core, as the Charter repository frames it

| Requirement | Record or issue | State | Waits on |
|---|---|---|---|
| Order: service first, then core | ADR-0055 D1 (2026-11-03): "Only then does core change its integration: it vendors the generated client, builds the anti-corruption layer and the routing proxy" [read] | phase 1 built | a released contract |
| Client and proxy; every operation starts in-process | `CH:` #13 (slice E); ADR-0021 D2, D3 [read] | open; "Depends on slice D (#468)" | the release; core |
| Launcher per worktree | `CH:` #70 [read] | open; "needed by the **first route switch**, not before" (2026-10-20) | core; security review (core ADR `2026-10-03-1`) |
| Gate per switch | ADR-0059 D1 (2026-11-04), register amendment 2026-11-12 [read] | built and checked | none |
| Switch per operation, fail closed | ADR-0021 D5; `CH:` #69 re-scoped 2026-11-12 [read] | not started | 1.0.0 (ADR-0022 D6) |
| Authority for activation | ADR-0033 (2026-10-26) [read]; section 3 | decided here; core's text differs | supersession in core |
| Id spelling at the seam | `CH:docs/plans/milestones.md`: "blocks the first core integration: pull it into slice E" [read]; rule of 2026-11-25: core writes declared ids through the generated client (`CH:docs/development/contract-consumers.md` [read]) | open | core |
| Seam fails closed; Java authoritative; Python reads removed | `CH:` #73, #74, #76 [read] | Post-cutover, P3, "planned at incorporation" | the incorporation plan |
| Core reads lifecycle, guards, mission types from the active charter | `CH:` #361 children #336 to #342 [read] | Post-cutover, P3, parked 2026-11-11 | after the cutover, by Charter's own placement |

The milestone "4.x cutover" is defined as Python reads "removed or inactive" (`CH:docs/plans/milestones.md` [read]), yet the issues that do that sit in Post-cutover. The live tracker shows 5 open issues in "4.0 GA (contract adopted)" and 13 in "4.x cutover" [read, live].

## 2. What core must do, as a consumer

| Piece | Core today | Reference |
|---|---|---|
| Service pin | none for charter | `core:pins/README.md`: "The write service and the charter service are not pinned yet" [read] |
| Seam and launcher | `charter.offering.api` exists, in-process, types "transitional"; a generic launcher exists, the charter policy is `launchable=False`, "recorded for shape only" | `core:src/charter/offering/api.py`; `core:src/specify_cli/services/policies.py:58` [read] |
| Generated client | none | `core:` #6523 open, labelled `deferred` [read, live] |
| Proxy | none | `core:` #6522 open [read, live] |
| Mapping of the activation file to `ActivationConfig` | named in rulings, absent in code | `core:` #6518 [read]; no such file [executed] |
| Written gate | still "a frozen seam and a green conformance corpus" | `core:` #6915 gap 14, open [read] |
| Retiring the Python charter | 77,725 lines under `core:src/charter` (offering 30,136; activation 45,426) [executed] | `CH:` #76 |

`core:` #6915 decision 3 (2026-10-31): "The charter service is in 4.0.0 GA scope. GA can't proceed until it is fully wired up: released, launched by core, and called through the client and routing proxy." [read]

## 3. Conflicts, with the steer's authority rule applied

| # | Point | Core text | Charter text | Owner | Older still applies? | To supersede explicitly |
|---|---|---|---|---|---|---|
| C1 | **The gate** | "the conformance corpus is the only gate" (`core:` ADR `2026-10-03-1`, Amendment 2026-10-19 [read]); `core:` #6099: "The corpus is the only gate for the later switch-over"; `core:` #6286 open | ADR-0055 D3 (2026-11-03): the design is the oracle. ADR-0059 D1 (2026-11-04): scenarios and contract tests gate; "Core's ADR `2026-10-03-1` still names the conformance corpus as the only gate. Core amends it to match; this repository does not." [read] | Charter | no | the clause in the core ADR; #6099's title and done criteria; #6286 (close, or keep as core's own regression net with no gating role); CLAUDE.md and charter.md wording |
| C2 | **Shadow** | "Run Java in shadow mode"; "Make Java authoritative only when conformance is a blocking gate" (`core:` ADR `2026-10-03-1` body [read]); #6522 names three routes | ADR-0059 D1: "no shadow comparison and no observation period gate a switch"; `CH:` #14 re-scoped 2026-11-12 to "optional, diagnostics-only", Post-cutover P3 [read] | Charter | no | the read cut-over sequence in the core ADR; #6522's scope |
| C3 | **One switch-over or per operation** | "'Java authoritative' and 'Java reads complete' ship together" (Amendment 2026-10-19 [read]) | ADR-0021 D5 (accepted 2026-10-27) amends ADR-0010 d4: "one operation at a time"; `CH:` #69 retitled 2026-11-12 [read] | Charter for the mechanism; **cross-component** for what one release switches (P3) | no | the same amendment |
| C4 | **Authority for activation** | "After the charter contract's 1.0.0 remote cutover, the charter service is authoritative for activation, and core's activation ledger … is the mapped local copy" (`core:` ADR `2026-10-16-1`, Amendment 2026-10-20, ruling R2 [read]); repeated in #6518, #6519, CLAUDE.md | ADR-0033 (2026-10-26) d1: "The local `activation.yaml` is the source of truth. It acts as a write-through cache"; d3: "Local wins, visibly"; it supersedes ADR-0020 d5 ("the service wins") [read] | Charter; it also carries a product guarantee ("a hosted service must never change it on its own") | no: ADR-0033 is later and reverses the premise R2 answered | R2's sentence in both core ADRs; #6518's "Current homes" bullet; #6519; and, inside Charter, ADR-0020's "Requests to core" still records "the service is authoritative after the 1.0.0 cutover" [read] |
| C5 | **Absent activation key** | "An absent key stays absent"; for most kinds an absent key "puts everything in force" (`core:` ADR `2026-10-19-1`, Amendments 2026-10-25, 2026-10-31; CLAUDE.md [read]) | ADR-0053 d10 (2026-11-02): "An absent activation key means none, not the per-kind default"; ADR-0033's amendment: "This is a breaking change" [read] | Charter for the meaning; **product owner** for what happens to existing projects | no for the model; yes as today's behaviour until a switch | the core amendments' premise; a migration statement (P4) |
| C6 | **Timing** | #6915 d3 and #6518 (2026-10-20): 4.0 GA deliverable | `CH:docs/plans/milestones.md`: core's integration "is no longer part of GA" (ADR-0055 D1) [read] | product owner; the steer has ruled | neither | #6915 d3, #6518's placement, the name of Charter milestone 4 |
| C7 | **Org enforcement, skill prefix** | core reads `org-charter.yaml`, `required_<plural>`, `skill_namespace` (`core:` #7610 [read]) | retired; must-have preset items; "The charter model has no home for it" (ADR-0073, via #7610 [read]) | Charter for the model; **cross-component** for how skills are named on disk | no | core ADR `2026-09-27-1` (pack skills namespace) [inferred, not re-read] |
| C8 | **Where the lifecycle is read** | hardcoded in `wp_state.py`; no reader | ADR-0050 d19: "Core keeps executing it"; d17 read path proposed; `CH:` #338 Post-cutover [read] | Charter declares; who interprets is **cross-component** | no text conflict | nothing; a placement question (P5) |

`core:` #6099 (2026-11-25) defers the core ADR amendment until three facts are on record: "what was paused on 2026-11-04, and on whose ruling; which charter ADR defines the switch gate …; what allows the cutover to resume" [read]. The gate is ADR-0059 D1. The pause is, on the evidence, the #128 ruling of 2026-11-07; I found none dated 2026-11-04 [inferred]. The third is P1 and P2.

## 4. The pin freeze

**The rulings** [all read, live]:

- `core:` #6987, 2026-11-01: "Core's open-packs pin follows the charter service's inclusion into core." And: "not now. Core is not ready for the new pack shapes".
- `core:` #7610, 2026-11-18, "Standing operator ruling": core's charter evaluation and activation code "is **not** to be aligned with the new open-packs structure or contracts … That alignment happens only when core's charter resolution is cut over to the charter service." Pins: built-in `a79c3631`, internal `ecda7b00`.
- `core:` #7610 and #6987, 2026-11-25: "There will not be a built-in pack bump in core until the charter-service is integrated."
- Charter's side agrees in principle: "core aligns once the API is functional and released, through the generated client" (`CH:.kittify/charter/charter.md:91-96` [read]). No Charter or open-packs record sets a freeze; `CH:` #306 waits on it.

**What it protects.** The Python loader. At open-packs `86d9284` core reported 22 schema errors and mission-type discovery returned `()` (`core:` #6987, comment by Ivan-Melck (MEMBER), 2026-11-01 [read]). Moving `internal` drops the required floor and orphans the `kitty-*` skills (#7610 [read]).

**Why it now obstructs.** The service reads only the new model: it refuses `org-charter.yaml` as `retired` (#7610 [read]). On open-packs head, `packs/built-in` is "a distribution pack: it holds no artifacts", depending on six members (`OP:packs/built-in.source.yaml` [read]). So an integrated core has two readers on two pack trees. Read as "core pins no newer pack tree", the freeze forbids giving the service its packs.

**Narrowing needed, no lifting:**

1. The freeze covers the pins the **Python reader** consumes. They stay where they are until the Python reads go.
2. A separate pin for the packs the **service** loads is not "a built-in pack bump". It names one open-packs commit for `built-in` and its members. Core's fetch tooling takes one subtree per pin today (`core:packs/*.source.yaml` [read]); several is integration work.
3. The freeze ends per switched read, and wholly at the last one. `core:` #7610, #7611, #6693 and #7714 close there.
4. The plan's exception (the Python charter reading the foundation pack's lifecycle files, T7a under TA-8 [read, A/15]) is **not** needed for the integration and builds a reader that is due to be retired. I recommend against it (steer 4.1).

Whether the service's packs ship in the wheel, as the frozen built-in tree does (CLAUDE.md [read]), or are fetched is undecided; offline installs depend on it (P6).

## 5. Duplicated mechanisms and obstructing tests

| Mechanism in core | Size or place | The integration requires | Until then |
|---|---|---|---|
| Python offering reads | 30,136 lines [executed] | nothing while a route is in-process; inactive once switched | coexists; deletion is `CH:` #76 |
| Activation engine, cascade, effective set | part of 45,426 lines [executed] | an in-process backend adapted to the contract's DTOs (ADR-0021 D3) | coexists; two cascade implementations give different answers by design (divergence register) |
| Pack loading, pack pins, manifest regeneration | `core:packs/`, `make sync-packs` | a second pack source for the service (section 4) | the frozen pair coexists |
| Lifecycle and guard tables | `wp_state.py`; 71 files [relayed, D/17] | **nothing** for this leg | untouched; no second format in core |

**Tests and gates**, by name and count; not opened one by one [executed unless marked].

| Group | Count | Verdict |
|---|---|---|
| Test files importing `charter.*` | 855; 518 import `charter.offering.*`, 4 import the seam (the plan counts 490 on Python objects [relayed]) | do **not** fail an integration: they test Python code that stays. They obstruct deletion. They need relocation or retirement at `CH:` #76, with the meaningful failure scenarios kept (steer §8) |
| Seam shape gates: `test_charter_offering_public_surface.py`, `test_doctrine_census.py`, `test_charter_facades_reexport_offering.py` | 3 | **will fail** when seam types become generated DTOs. They pin structure. Change is required |
| Layer and packaging gates: `test_shared_package_boundary.py`, `test_pyproject_shape.py`, `test_packaging_safety.py` | 3 | **will fail** on a generated client package and a service pack source [inferred]. They guard real properties; amend them, do not waive |
| Pack-tree gates: `test_builtin_pack_provenance_ratchet.py`, `test_pack_trees_untracked.py`, `test_org_pack_chain_single_authority.py`, `test_pack_level_single_authority.py` | 4 or more | assume one pack reader and core's pack model [inferred]; a second pin trips them |
| Tests of the superseded activation model: absent key means all, `required_<plural>`, `org-charter.yaml`, `skill_namespace`; `tests/charter/conformance/test_activation_ledger_conformance.py` | not counted | **would wrongly fail** a switched activation read (C4, C5, C7): evidence of the old model, not of intent |
| Core scenarios `tests/scenarios/charter`, `charter-activation` | 10 tagged promises, 17 "PROPOSED, NOT RATIFIED" [relayed, D/17 §5.1] | the user-level evidence; four identifiers carry two verdicts (bound in core, retired in Charter) [relayed] and need one each before they gate |

## 6. Required integration work against general remediation

| Work | Required for the Charter integration? | Reason |
|---|---|---|
| Cut the candidates; ruleset; first final 0.x release | yes (Charter) | core pins a release, never `main` |
| Incorporation plan and superseding record in the Charter repository | yes (Charter) | none exists; Rule 5 |
| Supersede the core texts of C1 to C4, C6 | yes (records only) | they instruct the opposite |
| Charter service pin, service pack source, launch policy on, security review | yes | nothing starts the service |
| Generated client; proxy; mapping of the activation file | yes | ADR-0021 D2, D3 |
| Declared ids at the seam; `CH:` #452 | yes for projects with a project pack | the service cannot hold their activation |
| Cold-start register and compare of `activation.yaml` | yes | ADR-0033 d2, d3 |
| Amend the seam, packaging and pack gates of section 5 | yes | they fail on a correct integration |
| Reading must-have presets; ending `org-charter.yaml` reads (#7610) | yes, **through the service only** | ruling of 2026-11-18 |
| Remaining imports onto the seam (plan T3; 529 lines [relayed]) | only for callers of a read being switched | otherwise general remediation |
| Core reads lifecycle and guards (T7a, `CH:` #338 to #340); built-ins on declared guards (T4b); type lock (T10a, T10b) | no for this leg | Post-cutover in Charter's tracker; needs cross-component rulings (P5) |
| Deleting the Python charter (`CH:` #76) | no for the pre-release | point of no return |

## 7. The 4.x pre-release

### 7.1 Criteria the product owner can tick

**For a user**

- [ ] A clean install on each native target and on the jar route installs the CLI and obtains the pinned charter service with a verified digest, online and from `SPEC_KITTY_SERVICE_ASSET_DIR`.
- [ ] `init`, then a Mission from specify to consolidate on the reference configuration, with nobody starting a service by hand.
- [ ] The governance an agent receives for an action comes from the service: turning a directive off changes the next action context.
- [ ] With the service unable to start, the command stops with a named error and a remedy; nothing is answered from Python for a switched read.
- [ ] `spec-kitty upgrade` on an rc9 project leaves its governance in force as before, or reports each change; nothing drops silently (ADR-0033 d7).

**For the integration**

- [ ] The switched operations are named in one list in the Charter repository; each is `ready` in the register.
- [ ] Every switched read is answered by the service, fail closed. Every other read is answered in-process and listed as such.
- [ ] `activation.yaml` is the source of truth, registered on cold start; a divergence is shown before it is re-registered (ADR-0033 d1 to d3).
- [ ] Core pins one service release and one contract release; the handshake refuses another minor (ADR-0022 D3).
- [ ] The core texts of section 3 are superseded; no core record instructs the opposite of a Charter record.

**Evidence**

- [ ] Charter's `@contract` scenarios and `verifyAll` green at the pinned release, for the switched list.
- [ ] Core's charter and activation scenarios green **through the service**, each promise identifier with one verdict.
- [ ] A clean-install run per target; a start-up time measured and stated.
- [ ] The divergence register lists every intended difference a user can meet.

**Explicitly not required:** GA readiness; contract 1.0.0 unless P1 says so; every read switched; the Python charter deleted; the shadow route; Events integration; lifecycles read from the pack; a non-software Mission; the structural recovery; hosted deployment; the remediation backlog.

### 7.2 Limitations and transitional arrangements it ships with

| Arrangement | A user notices | Ends at |
|---|---|---|
| Python charter present; some reads in-process | two sources can differ; `doctor` should say which read is served where | the last switched read, then `CH:` #76 |
| Two pack trees (frozen pair; service packs) | pack content differs between the two | the last switched read |
| Lifecycle and guards hardcoded in core | one lifecycle; a custom mission type cannot change the lane machine | a later leg (`CH:` #338) |
| Project packs possibly unregistrable | project-authored directives missing from served answers, or a refusal | `CH:` #452 |
| Activation meaning changes (C5, C7) | governance in force may differ after upgrade | P4 |

### 7.3 Name and version: options

| Option | Signals | Cost |
|---|---|---|
| `4.0.0rc10` | continues the 4.0.0 line | contradicts "not committed to 4.0.0" |
| `4.0.0a1` or `4.0.0b1` | a step back in maturity | sorts **below** `4.0.0rc9` in Python version ordering, so installers will not select it [inferred]. Not viable |
| `4.1.0a1` (then `b`, `rc`) | a new 4.x line whose theme is the Charter integration | sorts above a `4.0.0` final, so `4.0.0` is in effect skipped or must be decided |

I lean to `4.1.0a1`: it makes no 4.0.0 or GA claim, and "alpha" matches a product with two readers. The choice is the product owner's.

## 8. Order and dependencies

**Before core starts (Charter repository and product owner):**

1. P1 and P2 ruled; recorded as a Charter ADR that also lifts the #128 ruling of 2026-11-07.
2. The incorporation plan in the Charter repository: the switched list, the order, the pack source for the service, the fate of #73, #74, #76 and #452 (moved out of "P3, parked").
3. `OP:` #343 green; candidates cut; ruleset (#196); a release core can pin, final or candidate as P1 allows.
4. Supersession of the core texts (section 3): records only.

**In parallel:** the pin-freeze narrowing; the gate amendments; one verdict per promise identifier; the migration statement for C5 and C7.

**Open-packs:** #343; one commit from which `built-in` and its members are taken for the service. Open-packs already pins a charter release and gates every pack on it (`OP:charter.lock.yaml` [read]).

**Core, in order:** charter pin and service pack source → launch policy and security review → generated client and proxy with everything in-process → mapping and cold-start register of `activation.yaml` → the first switched set → the criteria of 7.1.

**The smallest first integration** [recommendation]: on a project with no project pack, core launches the pinned service, registers the project's `activation.yaml`, and serves **one** read from it: the effective action context for `software-dev/implement` (`getEffectiveActionContext`, `ready` [executed]). It is the read whose answer reaches the agent. Stop there and look before widening.

**Stopping conditions for the leg.** Stop and return to the product owner if: the first switched read needs a change to the Python charter beyond its adapter; the gate amendments exceed section 5's list; a second pack source cannot coexist with the frozen pair; or start-up makes a simple Mission feel slow (steer §9). The leg is done when 7.1 is ticked, not when the Python charter is gone.

## 9. Decisions for the product owner

| # | Decision | Blocks | Default if not taken |
|---|---|---|---|
| **P1** | May a core **pre-release** route operations to the service on a pinned 0.y contract, with 1.0.0 remaining the gate for a final release? Or does ADR-0022 D6 stand as written? A Charter record decides; D6 is a default, not a ruling | the size of the leg; criterion "governance reaches the agent through the service" | D6 stands: the pre-release can carry client, proxy and launcher with every read in-process. The service is installed and unused, and the leg lengthens by #127 and two non-breaking minors |
| **P2** | Lift the ruling of 2026-11-07 on `CH:` #128 ("no cutover step yet"), now that its named conditions are closed, and say what resumes | everything in core | the ruling stands; core cannot start; `core:` #6099's amendment stays deferred |
| **P3** | What does the pre-release switch: one read family (my recommendation), every `ready` read, or reads and activation writes together? | the switched list; how long two readers live | per-operation switching with no stated set: a mixed state of unknown duration |
| **P4** | Existing projects and the changed activation meaning (absent key means none; `org-charter.yaml` and `skill_namespace` retired): migrate on upgrade, refuse with a remedy, or keep old behaviour for unswitched reads only? A breaking change by Charter's own words | the upgrade criterion; C5, C7 | users' governance changes silently at the first switched activation read |
| **P5** | Is reading lifecycle and guard definitions from the pack part of this leg, or the first step after the pre-release? Charter's tracker says after. The steer says complete the integration and build no competing format. Who interprets is cross-component | T7a, T4b, T10a; whether the pre-release claims configurable lifecycles | after the pre-release; core keeps its tables; no reader is added to the Python charter |
| **P6** | Narrow the pin freeze as in section 4, and say whether the service's packs ship in the wheel or are fetched | the pack source; offline installs | the freeze is read literally; the service has no packs core may give it |
| **P7** | The pre-release's version line (7.3) | tagging; the tracker milestone that replaces "4.0.0 release scope" for this work | `4.0.0rc10`, which restates the trajectory the steer withdrew |

## 10. Limits

- Nothing was built or run. Counts are greps at the clone heads (core `75b92046bf`, Charter `06cdfbe9`, open-packs `f9a55751`).
- Read in full: Charter ADR-0055, ADR-0033 and the plans cited; core ADR `2026-10-16-1`. Read in part, at the decisions cited: ADR-0059, ADR-0050, ADR-0020, ADR-0022, ADR-0021, ADR-0011, ADR-0046, ADR-0057, ADR-0053 (d10); core ADRs `2026-10-03-1` and `2026-10-19-1`. Not read: ADR-0054, ADR-0073.
- Issues read live with comments: `CH:` #468, #128, #127, #70, #69, #13, #196, #45 (tail), #361, #452, #14, #74, #76, #338; `core:` #6518, #6915, #6519, #7610, #6987, #6099. Others by title and state only.
- Not read: `CH:` #549's comments (the hold of 2026-11-22); `OP:` #343's body; the gate and test files of section 5.
- I found no lifecycle read exercised by a `@contract` scenario (grep for `artifacts/lifecycle`, no hit); the kind is in the served taxonomy. Whether a lifecycle body can be read through the service today is not established.
