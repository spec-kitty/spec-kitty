---
doc_status: draft
updated: '2026-11-28'
---

# TD. Architectural gates and ratchets

Assessor TD, profile `architect-alphonso` (its verb "decide" yields to the envelope: this file recommends). Row ids `TD-000` to `TD-344` are the rows of `TD-gates.csv`. Step ids T1 to T15 are those of `07`; constraint ids AC-01 to AC-27 those of `08`. Tags: [read], [executed], [inferred] are mine at head; [relayed] is from the reconnaissance (W).

## 1. Conclusion

1. **The gate battery is not mainly an architecture description.** Of 345 gate files, 125 (36%) protect something the target also wants, 129 (37%) are hygiene of CI, tests and documents, 62 (18%) discipline a mechanism that the roadmap removes or that is already retired, 15 (4%) pin a decomposition, 14 (4%) protect a past incident.
2. **The hypothesis of R21 holds for a bounded part.** Under the roadmap 85 files (25%, about 31,000 lines) are deleted or fail although no invariant of the target is violated: 68 die with their subject, 17 fail on a change that preserves every guarantee. Another 71 hold a rule the target keeps but name a subject that moves. 189 are untouched.
3. **"Keep the gates green" means "keep the present structure"** for 77 files and for the meta-gates that pin the gate set (section 5). It is sound for the other 268.
4. **The ratchets shrink towards the present design's clean form, not towards the target.** 30 capped counts hold 1,015 exceptions; none has an owner or an end as data; at least four drain towards a mechanism the roadmap deletes.
5. **No existing gate checks one of the 27 proposed constraints in full.** 15 are checked in part, 12 not at all. The battery checks direction, single ownership inside a mechanism and absence of retired names; not necessity, ends, or equality of doors.
6. **The tooling suffices for the static constraints.** Behavioural door tables, registers with ends and cross-repository checks have one or two precedents each.
7. **Twenty gates hold fifteen failure scenarios a replacement must still handle** (section 9). They are rewritten before the mechanism under them is removed, not after.

## 2. Method and denominators

| Item | Value |
|---|---|
| Gate files (`test_*.py`) | 345: 310 under `tests/architectural`, 34 under `tests/contract`, 1 under `tests/lint`; `tests/architecture` holds only `__init__.py` [executed: `os.walk` with `ast.parse`, `__pycache__` excluded] |
| Size | 3,664 test functions, 137,410 lines; 99 support modules (27,098 lines); 106 data files (9,586 lines) [executed] |
| Classified | all 345, from the file name and the first 170 characters of the module docstring (CSV column `basis`) |
| Seeded sample | 55 files, `random.seed(20261128)`, `random.sample(range(345), 55)`: docstring head, every test name, the top-level constants [executed] |
| Chosen for the roadmap | 20 more by docstring (800 characters); `test_layer_rules.py`, `conftest.py`, `_baselines.yaml` and three short gates read in part or whole [read] |

**Deviation.** The brief asked for the sample to be opened fully. I read heads, test names and constants, not every line. No gate was run, so the column `outcome_under_steps` is [inferred] throughout.

## 3. Classification

| Class | Files | Tests | Lines | What it protects | Examples |
|---|---|---|---|---|---|
| Invariant of the intended architecture | 125 | 1,485 | 57,117 | a rule the target keeps | below |
| Hygiene | 129 | 1,488 | 48,649 | CI wiring 39, test-suite discipline 36, the gates' own tooling 19, documents 16, code 8, other 11 | TD-091 (one gate-selection authority), TD-195 (no manual global state in tests), TD-241 (the ratchet meta-test) |
| Obsolete or transitional mechanism | 62 | 478 | 22,351 | a mechanism of `06` marked for removal, or a retirement kept retired | below |
| Pins the present structure | 15 | 117 | 5,139 | file splits, call-site lists, re-export identity, message strings | TD-297, TD-013, TD-166, TD-283 |
| Past incident | 14 | 96 | 4,154 | a named failure, mostly behavioural | section 9 |

The invariant class by subject: contract 29 (28 of the 34 files of `tests/contract`), one owner of a primitive 26, charter seam 11, safety of destructive and protected operations 9, layer direction 8, pack data 8, security 6, one vocabulary 5, one writer of a store 5, other 18.

The transitional class by subject: 19 "tombstones" that keep a retired name absent (TD-201, TD-074, TD-126); 10 on the placement partition (TD-200, TD-243, TD-275); 5 on lanes (TD-120 to TD-122); 5 on charter-in-core paths; 3 each on the coordination surface, the shim registry and the migration registry; 14 on other mechanisms (topology inference TD-294, the status read door TD-285, the two status shells TD-193).

Origin [executed, regex over the 345 files]: 294 docstring heads cite a work package, a requirement id or an issue number; 68 files hard-code a `src/<package>/.../<module>.py` literal. A gate is usually the last work package of the Mission that built the mechanism.

## 4. The roadmap against the gates

**W**: fails although no invariant of the target is violated. **D**: the subject is deleted and the gate goes with it. **R**: the rule is still wanted; the gate is pointed at the new subject and rightly fails if the step breaks the rule.

| Step | W | D | R | Gates that would wrongly fail or die (examples) | Gates that rightly hold |
|---|---|---|---|---|---|
| T1 | 0 | 3 | 0 | TD-047, TD-271, TD-299 check a shim registry that is empty (`docs/migrations/shim-registry.yaml`, `shims: []` [read]) | |
| T2 | 2 | 2 | 3 | TD-210 lists adopted modules by path; TD-235 names two allowed caller files (`test_protection_resolver_call_sites.py:13-18` [read]) | TD-108, TD-144, TD-165: one reader of `meta.json`, one handle resolver |
| T3 | 0 | 1 | 8 | TD-063 (a census of reach-through paths) | TD-026 to TD-030, TD-258, TD-259 **are** the gate T3 asks for (cap 231) |
| T4 | 1 | 0 | 3 | TD-013 pins the import DAG inside the `runtime_bridge` split that holds `_GUARD_TABLES` | TD-168 bans the `software-dev` default in listed readers; TD-169 |
| T5 | 4 | 0 | 4 | TD-297 pins three file splits of `workflow.py`, `implement.py`, `acceptance`; TD-193; TD-037 and TD-214 pin CI path routes of command modules | TD-039, TD-110, TD-116, TD-336 |
| T6 | 1 | 3 | 15 | TD-288 (recipe strings), TD-059, TD-125, TD-151 | TD-000, TD-253 (no state from frontmatter), TD-303, the read-contract tests TD-323 to TD-331 |
| T7 | 4 | 1 | 4 | TD-283 forbids imports of `specify_cli.status.*` submodules; TD-043; TD-284 pins prose about wall-clock ordering | TD-072, TD-282 (one writer per log), TD-332 (refusal parity of the two writers) |
| T8 | 0 | 3 | 12 | TD-287, TD-125 | TD-170 (no lost event under concurrent writers), TD-196 |
| T9 | 4 | 7 | 10 | TD-045 (printed `git commit` recipes), TD-305, TD-092; the five lane gates | TD-077 (same result from any checkout), TD-311, TD-335 |
| T10 | 1 | 4 | 8 | TD-257, TD-260, TD-139, TD-056 | TD-333, TD-334 (`next` never advances implicitly), TD-340 |
| T11 | 8 | 29 | 12 | the placement, coordination, topology, read-door and owned-checkout gates; TD-166 (`mission_runtime` surface); TD-001, TD-066 | TD-061, TD-175 (destructive operations), TD-076, TD-099, TD-124 |
| T12 | 0 | 23 | 22 | TD-014, TD-017 to TD-019, TD-024, TD-025, TD-119, TD-219 | 22 gates on kinds, DRG identity and pack data whose rule moves to the charter system or open-packs (relocate) |
| T13 | 0 | 0 | 3 | | TD-044, TD-273, TD-276 |
| T14 | 1 | 6 | 4 | TD-162 to TD-164, TD-167, TD-301, TD-302 | TD-060 (no upgrade removes a deny entry), TD-130, TD-143 |

No step ends the 19 tombstones. Totals over distinct files: W 17 (6,614 lines), D 68 (24,337 lines), R 71 (40,820 lines), untouched 189 [executed over the CSV].

**A dying gate does not always say so.** Of the 68 D gates, 20 carry a non-vacuity test (a scan floor, a named file must exist) and go red when the subject goes; 48 pass with nothing to scan [executed: regex on test names]. The first group turns a deletion into a red build; the second leaves dead gates that read as assurance.

## 5. Where the present structure is made normative

| Mechanism | Evidence | Effect on an agent told to keep gates green |
|---|---|---|
| A gate names the surviving module as the rule | `test_no_legacy_status_emit_callers.py:20-26` allows three files; its failure text says transitions "must use coordination.status_transition + BookkeepingTransaction.append_event" [read] | T5 and T7 replace both shells; a third path is an offender by construction |
| A gate pins a file split | TD-297: three modules split into "shell + pure-core(s) + executor triples", pinned "so a future edit cannot silently reopen either" [read]; TD-013 the same for `runtime_bridge_cores.py` | merging or deleting the parts fails |
| A ledger lists the present upward imports | `test_layer_rules.py:116-140`: ten `specify_cli` subpackages that `mission_runtime` may import, each with the function it serves [read] | removing an edge needs the ledger, the cap and the stale-entry test to agree |
| Source names its gate | five modules of `src/mission_runtime` and `src/specify_cli/lanes/lane_checkout.py` cite their gate file [executed: grep] | the code presents the gate as its contract |
| Meta-gates pin the gate set | every gate file is a key of `.github/ci-shard-timings.json`, checked against collection by TD-172 [executed: grep on four names]; TD-241 requires each leaf of `_baselines.yaml` to have a row in `_SIZE_RATCHETS` and the reverse (`test_ratchet_baselines.py:8-9` [read]); TD-009 proves the battery partition complete; TD-090 requires each gate's read paths declared | deleting one gate is an edit in three to five guarded files |
| A record names the gate as its confirmation | ADRs `2026-11-06-2`, `2026-06-07-1`, `2026-04-03-1` cite gate files [executed: grep] | removing the gate reads as breaking a decision |

## 6. Shrink-only ratchets and exception ledgers

`tests/architectural/_baselines.yaml` caps 30 counts over 19 gate files; the caps sum to 1,015 [executed: YAML load]. There are 24 further YAML ledgers, 21 `_exemptions/*.txt` files (17 without an entry) and in-file allowlists; 233 of the 345 gate files mention an allowlist, baseline, exemption or ledger [executed: regex].

| Ratchet (cap) | Drains towards | Against the target | When its subject is deleted whole |
|---|---|---|---|
| charter activation boundary (231), lazy offering imports (11), orphan reaches (10) | all traffic through the charter seam | **towards the target** (T3) | dies at T12 |
| runtime to `specify_cli` (22), `mission_runtime` to `specify_cli` (10) | a clean layer rule | the present design's clean form; the target deletes one package and most of the other | the stale-entry test is red until the rows go; a `LayerRule` on a missing layer errors (`test_layer_rules.py:529` [read]) |
| status read door, legacy readers (33) | every reader through `resolve_status_read` | **towards a mechanism T11 deletes** | its floor test fails (`test_status_read_single_door.py:261` [read]) |
| destructive-operation allowlist (61) | every destructive call through the guard | rule kept; the listed sites are lane and coordination code | rows go stale; a new census is needed |
| worktree-name guess (3), coordination writer (0), owned checkout (0) | bans around lanes and placement | towards mechanisms T9 and T11 delete | pass with nothing to scan |
| migration chain line jumps (4) | nothing; a frozen list | freezes | dies at T14 |
| dead symbols (231 and 83), dead modules (9) | no unused public name | neutral; it licenses 314 unused public names (near AC-16) | shrinks as packages go |
| example round trip (151), retired-surface burn-down (70), inert slots (36), reference enum (34) | zero of an older shape | freezes or relocates | relocate or die at T12 |

- **No ledger carries an owner or an end as data.** In the 25 YAML ledgers the strings `expires`, `remove_by` and `until` occur 24 times [executed]; I found none as a schema field. The dead-symbol categories say "Target = 0 by Slice G" in a rationale string, with `requires_issue: false` (`dead_symbol_allowlist.yaml:13-22` [read]). W found an owner on 2 of 30 sampled entries [relayed F-E1-025].
- **A drained ratchet stays as a ban.** Six caps are 0; the gates remain: right for a rule the target keeps, waste for a mechanism that goes.
- **Draining is work.** The caps that point at a mechanism marked for removal (read door, name guess, owned checkout, coordination writer) invite effort that T9 and T11 discard. Freeze them at their present number.
- **Growth needs one justification comment; removal is spread over guarded files** (section 5). That favours adding a row over deleting a mechanism.

## 7. The 27 proposed constraints against the existing gates

| Coverage | Constraints | Nearest existing gate |
|---|---|---|
| In part (15) | AC-01 | TD-168: no `software-dev` default in listed reader modules (nine exemptions) |
| | AC-02 | TD-169, TD-340: built-in type data is coherent and validates; no one-loader check |
| | AC-04 | TD-044, TD-273, TD-274: one composer of skill names, one language vocabulary; nothing for tool ids |
| | AC-06 | 31 one-owner and one-vocabulary gates; none for "approved or done" or target-branch derivation |
| | AC-07 | TD-038, TD-039, TD-110: one console, one error surface, core does not import integration |
| | AC-09 | TD-332 (refusal parity with the write contract), TD-314, TD-343, TD-344; nothing for the charter corpus |
| | AC-10 | TD-072, TD-282, TD-170, TD-000: writers of the event logs are frozen and counted; no register of facts |
| | AC-12 | TD-000, TD-253: no runtime field read from frontmatter |
| | AC-16 | TD-185, TD-187, with 314 allowed exceptions |
| | AC-17 | TD-307, TD-039: one refusal constructor in one scope; no register of codes |
| | AC-20 | TD-271, TD-299: the shim registry, the only register with a removal release; empty, and T1 deletes it |
| | AC-22 | TD-241, TD-079, TD-115: caps and a census; no owner, no end |
| | AC-24 | TD-158: `git update-ref` only in `ref_advance.py` |
| | AC-25 | TD-099: each guard capability is asserted from allow-listed files |
| | AC-27 | TD-116, TD-318, TD-319: JSON boundaries enumerated; identity keys present |
| None (12) | AC-03, AC-05, AC-08, AC-11, AC-13, AC-14, AC-15, AC-18, AC-19, AC-21, AC-23, AC-26 | nearest: TD-196 asserts `git status --porcelain` empty after a second run (AC-11); TD-336 checks API response shape, not that doors agree (AC-08) |

Gates that check nothing the target cares about: the 77 structural files, less the scenarios of section 9. Gates that become fitness checks of the target with a change of subject:

| Existing machinery | Becomes |
|---|---|
| the sole-door scanner (`_sole_door_scan.py`, 627 lines) and the write-site scanner (`_write_site_scan.py`, 411) | AC-06, AC-10, AC-24: a symbol or a store path is used only by its owner |
| the literal scan of TD-168 | AC-01, widened from one literal in listed readers to pack identifiers in core |
| `LayerRule` in TD-124, TD-110 | AC-07: interface modules import the operations facade only |
| TD-241 with its leaf-to-row rule | AC-22: add owner and end to the schema and fail at the end |
| the shim registry schema (TD-271) | AC-20: the transitional register |
| TD-332's parity table | AC-08: one verdict per guard through every door |
| TD-196; the loader with schema rules of TD-058 | AC-11; the pattern for every register of `08` |

## 8. The tooling

| Tool | Spread [executed] | Can express | Cannot express |
|---|---|---|---|
| `pytestarch` `LayerRule` | 7 gate files and `conftest.py` | direction between named packages, with exceptions | dynamic imports (W found one crossing [relayed F-B1-012]); structure inside a package |
| AST scans | 165 files | "X is called, constructed or spelled only in Y"; import and call shapes | whether two functions implement one rule; behaviour |
| Subprocess gates (real git, real CLI) | 90 files | behaviour at a boundary | nothing in principle; they are the slow ones |
| Capped ledgers | 233 files | "no worse than today" | an owner, an end, "towards what" |

The constraints of `08` need four things with one or two precedents here: registers with a schema checked against source (the dead-symbol loader); one scenario table run through every door (TD-077, TD-332); checks bound to a release (the shim registry); checks across repositories (the contract snapshots). Semantic duplication stays a human judgement (`08` conclusion 3).

## 9. Failure scenarios a replacement must still handle

Each is asserted today through a mechanism the roadmap removes or moves, and must exist as a boundary test **before** that step.

| Gate | Guarantee, as a new test could state it | Step |
|---|---|---|
| TD-052 | After a landing is rolled back, no work package reads as landed while its content is absent from the target (#2786) | T9, T11 |
| TD-250 | Resuming an interrupted landing never records a transition that is already recorded (#2711) | T9 |
| TD-159 | A landing whose result differs from the approved content is refused, whatever the strategy (#2709) | T9 |
| TD-158 | Moving a branch never leaves a checkout of that branch behind its own HEAD (#1826) | T9 |
| TD-077 | The same command gives the same work-package state and the same transition from any checkout of the Mission | T9, T11 |
| TD-308 | One state-changing command writes the record in exactly one place | T8 |
| TD-170 | Two concurrent writers of one Mission lose no event (#5819, #5883) | T8 |
| TD-000, TD-253 | Actor, role and runtime fields come from the record, never from a planning document | T6 |
| TD-332 | Every writer of the record refuses the same inputs with the same code | T7 |
| TD-099 | No flag or capability turns "refused on a protected branch" into "allowed" (PR #1850) | T9, T11 |
| TD-076 | A decision that trusts local evidence first checks that the remote has not moved | T9 |
| TD-061, TD-175, TD-220 | No destructive file or git operation runs outside the one guarded route | T11 |
| TD-060 | No upgrade and no preset removes a user's deny entry | T12, T14 |
| TD-070, TD-295 | No project data leaves the machine from an unlisted module (#3030) | none; retain |
| TD-302, TD-130 | An interrupted upgrade loses no user file; a corrupt bytecode file does not stop the CLI | T14 |

## 10. Recommendations

| # | Recommendation | Disposition count | Confidence |
|---|---|---|---|
| 1 | Keep the CSV as a gate register (class, subject, end). Scope "keep the gates green" to the invariant and hygiene classes; each roadmap step lists the gates it deletes | all 345 | high |
| 2 | Retain as they are | 150 | medium |
| 3 | Remove with the mechanism, in the same commit, after the scenario of section 9 (if any) is restated | 60 | medium |
| 4 | Relocate to the owning component (charter system, open-packs, events) when its step lands | 38 | medium |
| 5 | Rewrite against a behavioural boundary before the step | 15 | high for the need, low for the effort estimate |
| 6 | Consolidate: the 19 tombstones into one list of retired names that ends at T14; the CI-wiring and home-pin gates into fewer modules | 66 | medium |
| 7 | Simplify the gate tooling's own tests | 11 | low |
| 8 | Replace three call-site pins with a fitness check; investigate two | 5 | low |
| 9 | Give every ratchet an owner and an end; freeze the four that drain towards a mechanism marked for removal | 30 caps | high |
| 10 | Order: 1, 5 and 9 precede T5; 3 and 4 accompany each step; 6 follows T11 | | medium |

**What would change my mind.** A run of the D and W gates in a disposable clone after a simulated deletion: if many of the 48 "silent" gates go red, each step costs more and the register matters more. A line-by-line reading that finds closed file lists in many invariant-class gates would move them from R to W; I did not measure this.

## Limits

- Classification rests on names and docstring heads for 270 of 345 files; a docstring states intent, not what the assertions do. Outcomes under the roadmap are inferred; nothing was executed.
- The 99 support modules, the gates of the other repositories and which gates run per pull request (W: 39 of 310 [relayed F-E1-002]) were not assessed.
