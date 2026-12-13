# Stream D: migration and integrity research

Operation Unfinished Business, Phase II. Custodian Laboratory, 13 December 2026.
Fresh-context research runner. Investigation and disposable experiments only: no
production change, no pull request, no issue change. Legacy owns remediation.

**Labels.** [O] source or tracker read. [RV] executed here. [I] interpretation.
[H] hypothesis, not tested. [R] recommendation.

## 0. Method and fixtures

- **Real installs, each in its own venv [RV]:** `spec-kitty-cli==3.2.7` and
  `==3.2.6` from PyPI; Core `origin/main` `80cb46dfe` (4.0.0rc9) installed
  editable; Core `07efe7d464f1` (the Evolutionary Bridge pin) for one revision
  comparison.
- **`base`:** a project made by real 3.2.7 (`init --ai claude`), with two
  Missions made and worked by 3.2.7: `demo-one` (`coord`, the 3.2.7 default,
  WP01 at `in_review`) and `demo-two` (`--topology lanes`, WP01 at
  `for_review`). 3.2.7 refused `mission create` on `main`, so the work is on a
  branch `work`. I forced two `for_review` moves (`--force`) past 3.2.7's own
  lane-branch `kitty-specs/` gate.
- **`low`:** a project and one Mission made by real 3.2.6.
- **`fresh9`:** a project made by rc9 `init`.
- Every experiment ran on a copy. One shared disposable `HOME`. Linux only.
- The session exports `SPEC_KITTY_NON_INTERACTIVE`, `SPEC_KITTY_NO_NAG` and
  `SPEC_KITTY_NO_UPGRADE_CHECK`.

Reproduction scripts are in section 7.

## 1. Upgrade floor 3.2.7

### 1.1 What the floor guarantees on real projects [RV]

| Behaviour | Result |
|---|---|
| `upgrade --dry-run` on `base` | Exit 0. Tree hash identical before and after. |
| `upgrade --yes` on `base` | Exit 0, one commit of 7 files, `version: 4.0.0rc9`. |
| Second `upgrade --yes` | Exit 0, tree hash and `HEAD` unchanged. |
| 3.2.7-born Missions after the upgrade | Both read and advance under rc9: `tasks status`, `move-task ... approved` (coord), `action review` (lanes), `status validate` PASS. |
| Real 3.2.6 project, four upgrade forms | All refuse `UPGRADE_FLOOR_REFUSED`. Tree hash and `HEAD` unchanged. |
| Two hops: 3.2.6, real 3.2.7 `upgrade`, rc9 `upgrade` | Both exit 0; a third run changes nothing. This was "not verified" in the earlier record. |
| Fresh clone of the upgraded project, then `upgrade` | Exit 0. Recorded steps go from 12 to 21 of 41; local merge-driver config keys from at most 1 to 14; the tracked tree stays clean. Clone-local steps re-apply. Also "not verified" before. |

This repeats the four floor behaviours the Evolutionary Bridge review could not
run, on real 3.2.7 and 3.2.6 installs. They hold.

**What the floor does not cover [RV].**

- **The same refusal has three process exit codes.** On `low`: `upgrade --yes`
  and `--dry-run` exit 1; `--dry-run --json` exits 0 with `exit_code: 1` in the
  body; `--plan-json` exits 2 (`invalid_target`), and its embedded
  compatibility block says `ALLOW` / `compatible`. This is #8152 item 1
  (Phase II owns it).
- **`doctor cutover` on the upgraded project** reports the 3.2.7-born `lanes`
  Mission as not cut over ("legacy carries runtime state but snapshot has
  none"). [O] rc9 defers that stamp to `accept` / `consolidate` (#5835). I did
  not run `accept` on it. [H] It converges there.
- **One message contradicts the commit.** The first upgrade printed "Held for
  manual review (not committed): .gitignore" and "Manual review required", then
  auto-committed `.gitignore` (79 lines changed) and exited 0. The help text
  gives exit 1 for "a managed file left for your review". Not investigated; no
  tracker record found by search.

### 1.2 Standalone `migrate` subcommands against the boundary [RV]

Each rc9 subcommand ran once, with default arguments, on a fresh copy of `low`
(3.2.6, below the floor) and of `base` (3.2.7, not yet upgraded). Full output:
section 7, script M.

| Subcommand | On 3.2.6 | On 3.2.7 (not upgraded) | Class |
|---|---|---|---|
| `ledger` | no change | no change | read-only diagnostic |
| `backfill-identity`, `backfill-topology`, `backfill-mission-type`, `backfill-provenance`, `charter-encoding --yes`, `rebaseline-dossier-hashes`, `backfill-wp-status` | no change | no change | conditional data mutation; nothing to do on this data |
| bare `migrate --force` | no change ("4 files unknown, kept") | no change | layout move; nothing to do here |
| `repin-hooks` | rewrote `.git/hooks/pre-commit` | no change | environment provisioning (clone-local) |
| `normalize-lifecycle` | wrote an untracked `status.json` | rewrote ignored derived views only | regenerates derived views |
| `activation-ledger` | moved keys from `config.yaml` into a new `activation.yaml`; "Migration-ledger record: not_recorded" | same | historical data mutation, tracked files, uncommitted |
| `backfill-runtime-state` | stamped `status_phase: "1"` in `meta.json` | stamped both Missions; **appended 2 events** to the `lanes` Mission's `status.events.jsonl`; uncommitted | historical data mutation of the event log |

Not run: `backfill-merge-commit` (needs a merge commit) and
`rewrite-opposed-by` (needs a pack).

- **F3 is confirmed on a real 3.2.6 project**: four subcommands change a
  below-floor project and exit 0.
- **The harm hypothesis is not confirmed for the one case I tried.** rc9
  `activation-ledger` on 3.2.6, then the real 3.2.7 hop: 3.2.7 wrote the keys
  back into `config.yaml` (both files then held them), 3.2.7 `mission create`
  still worked, and the rc9 upgrade exited 0 and left one copy in
  `activation.yaml`. The keys were identical throughout; a project that
  changed activation between the hops was not tested.
- **At the floor the order does not matter for these three.** After
  `normalize-lifecycle`, `backfill-runtime-state` or `activation-ledger` on
  un-upgraded `base`, `upgrade --yes` still exits 0 with the same 25 ledger rows.
- **`backfill-runtime-state` stamps what rc9 says it should not.** [O]
  `cutover_guard.py:112` calls a not-yet-accepted Mission "no `status_phase`
  stamp by design". The subcommand stamps in-flight Missions and, for the
  `coord` Mission, edits the primary `meta.json` without a commit. [I] This is
  a legitimate recovery tool used outside its condition, not a floor bypass.
  Related open records: #4963, #4027.

**Existing Legacy work [O].** Draft PR #8171 (`claude/upgrade-floor-gates`)
gates mutating commands, the `migrate` group and `init` below the floor, keeps
`migrate ledger` and `--dry-run` forms reachable, and also judges
`--project-root`. It covers every below-floor row above. It gates by a
safety-class list keyed on command and flag names
(`compat/safety_modes.py`), with a coverage test that every verb is classified.

**[R] Protection by integrity condition.** The matrix shows the command name
does not predict the effect: the same subcommand is a no-op, a provisioning
step or an event-log write depending on the data. Three conditions cover what
I observed. They are stated for Legacy to weigh against #8171, not as a second
mechanism:

1. **Recorded version below the floor: no write to tracked project state or to
   an event log.** Reads, previews and clone-local provisioning
   (`repin-hooks`) do not touch that state. #8171's list encodes this for
   today's commands; the condition is what a new subcommand should be judged
   by.
2. **A write to `status.events.jsonl` requires the working-tree log to hold
   every event its `HEAD` has committed.** This is the #8096 condition
   (section 4). It would also cover `backfill-runtime-state`.
3. **A data transformation that reports success leaves its own `detect()`
   False, and the next ordinary write keeps it False.** Section 2 is the case
   that fails this.

## 2. F1: `migrate_lifecycle_envelope`

**Existing Legacy work [O].** #8095 carries an operator ruling of 2026-12-13:
retire it. Draft PR #8172 (`claude/retire-lifecycle-envelope`) removes the
migration and its rewrite module. The evidence below supports that ruling and
adds two things the PR does not mention.

### 2.1 Findings on real 3.2.7 data [RV]

1. **`detect()` is True before and after the supported upgrade.** On `base`
   and on the upgraded copy it is True for `.kittify/canonical-events.jsonl`
   and for both Missions' logs. The ledger row reads `"result": "success"`,
   `"cli_version": "4.0.0rc9"`, with the same `applied_at` as the other
   adopted rows. No `.bak` file exists. A fresh rc9 `init` writes the same
   `success` row while `detect()` is True.
2. **The migration cannot reach its stated postcondition on this data.** I
   called `apply()` directly on a copy. It rewrote 3 rows in 3 logs: only the
   rows with a `project_uuid` (`ProjectInitialized`, `MissionCreated`). The
   other lifecycle rows (`SpecifyStarted`, `TasksStarted`, `WPCreated`,
   `TasksCompleted`) carry `project_uuid: null` and are skipped for good
   (`skipped_no_project_uuid`). `detect()` then returns False with 5 of 6
   lifecycle rows of that Mission still 9-key `5.0.0`. "Converged" means
   "nothing left that I can rewrite", not "strict shape everywhere".
3. **The postcondition does not hold after the next write.** One rc9
   `agent mission create` on the migrated copy wrote a `5.0.0` `MissionCreated`
   row and `detect()` was True again. This is the Phase I observation, on
   upgraded real data.
4. **A live rc9 reader requires the untransformed shape.**
   `mission_check_prerequisites.py:117` reports a `MissionCreated` row whose
   `schema_version` is not `"5.0.0"` as a problem. On the rc9-born Mission:
   `check-prerequisites --resume-probe` returned `found` (exit 0) before the
   migration and, after it, `MISSION_RESUME_MALFORMED` (exit 1) with
   "MissionCreated aggregate_type is not 'Mission'" and "schema_version is not
   canonical local version '5.0.0'". The rewrite also drops `aggregate_type`.
5. **No reader of the transformed shape was found [O].** `"3.0.0"` and the
   strict key set are read only by the migration and its rewrite module. With
   the migration executed, `tasks status` and `status validate` still passed
   on the 3.2.7-born Missions.
6. **Where the rows live.** For the `coord` Mission the lifecycle rows are in
   the primary checkout's log; the coordination branch's log holds lane rows
   only. The migration walks the primary checkout, so it reaches them.

### 2.2 Answers to the dispatch questions

| Question | Answer |
|---|---|
| Is the transformation still needed? | No. [RV] Nothing reads the result, the writer does not produce it, and one reader rejects it. |
| Does its postcondition already hold? | No, and it cannot. [RV] `detect()` is True on every project I made (3.2.7, upgraded, fresh rc9). |
| Does ledger adoption represent that truthfully? | No. [RV] The row says `success`, written by rc9, for a step that did not run and whose condition is unmet. |
| Which consumers depend on the transformed state? | None found. [O] One depends on the untransformed state (finding 4). |
| Consequence of leaving it as is? | None for data. [RV] The false record stays. |
| Consequence of executing it? | A regression: the resume probe calls in-flight Missions malformed. [RV] |
| Treatment | Retire, as ruled. Executing is harmful; "treat the evidence differently" alone leaves a step that can never be true. |

### 2.3 What PR #8172 does not cover

- **Rows already rewritten.** [H] A project upgraded by a 4.0.0 pre-release
  from below 3.2.6rc2, before the floor existed, ran this migration. Its
  `MissionCreated` rows are `3.0.0` without `aggregate_type`, and finding 4
  then applies to its unfinished Missions. I produced that state only by
  calling `apply()`, not by installing an old pre-release. After the
  retirement nothing rewrites those rows back, and the reader still rejects
  them. [R] Legacy decides whether the reader should accept both shapes or
  whether that population is empty; the PR text ("no observed impact") should
  not be read as covering it.
- **The adoption rule, not only this migration.** On the upgraded real
  project a second adopted step has the same shape: `3.2.8_provision_kitty_env`
  is `success` with `detect()` True and no `.kitty.env` (F2, now on real
  data). [RV] Neither a 3.2.7 `init` nor the real 3.2.6 to 3.2.7 upgrade
  creates the file, so "version at or above the target" does not imply the
  step's condition even for a migration 3.2.7 shipped. The other ten
  below-floor steps had `detect()` False. PR #8172 re-describes this one as
  shared code, which matches what I saw (`doctor env-file` reports "not
  provisioned" and nothing fails).
- **[R]** For the adoption rule generally: a row written by adoption could say
  so (a distinct result or a note field), so `migrate ledger` does not report
  "already in place" for a step whose `detect()` is True. This is an
  observation for the ledger's owner; ADR `2026-10-17-1` makes the ledger
  append-only, and I propose no change to existing rows.

## 3. #8152 item 2: the `abc` contradiction

**Existing Legacy work [O].** #8152 carries an operator ruling of 2026-12-13
for item 2: "upgrade repairs, reported"; the fix is promised in an
integrity-runner PR. None is open yet. PR #8156 (merged, `b824be67a7`) typed
the refusal code only.

### 3.1 Controlled comparison [RV]

One variable at a time: start state (`base` 3.2.7 or its rc9-upgraded copy),
value of `spec_kitty.schema_version` (committed before each run), revision
(`80cb46dfe` or `07efe7d464f1`), interface. 68 runs; section 7, script S.

| Value | `--plan-json` | `--dry-run` (text) | `--dry-run --json` | `upgrade --yes` | Schema after the real run |
|---|---|---|---|---|---|
| `3` | exit 0, ready, `ALLOW` | exit 0 | exit 0, `ALLOW` | exit 0 | 3 |
| `-5` | **exit 6**, blocked, `BLOCK_PROJECT_CORRUPT` | exit 0, no warning | exit 0, body `BLOCK_PROJECT_CORRUPT` / 6 | **exit 0** | **3** |
| `abc`, `true`, `null`, `[3]`, absent, `0`, `2` | exit 0, **ready**; embedded compatibility `BLOCK_PROJECT_MIGRATION` | exit 0, no warning | exit 0, body `BLOCK_PROJECT_MIGRATION` / 4 | exit 0 | 3 |
| `"3"` (string), `3.5` | exit 0, ready, `ALLOW` | exit 0 | exit 0, `ALLOW` | exit 0 | 3 |
| `99` | exit 5, `BLOCK_CLI_UPGRADE` | exit 5 | exit 5, body 5 | exit 5 | unchanged |
| `1001` | exit 6, `BLOCK_PROJECT_CORRUPT` | exit 5 | exit 5, body `BLOCK_PROJECT_CORRUPT` / 6 | exit 5 | unchanged |

- **Start state:** identical rows for 3.2.7 and for the upgraded project
  (`-5`, `abc`). The start-version explanation stays refuted.
- **Revision:** identical rows at both pins (`-5`, `abc` on `base`). #8156
  changed none of this.

### 3.2 Resolution

Both earlier observers were right; they read different outputs of the same
behaviour.

- For `abc`, `--dry-run --json` does print a block: `decision:
  BLOCK_PROJECT_MIGRATION`, `exit_code: 4`. `--plan-json` prints `decision:
  ready`, and plain `--dry-run` prints nothing about it. All three exit 0.
- That block is the same one an **absent** `schema_version` gets. It means
  "this project needs `upgrade`". For the `upgrade` command it is not a
  refusal, so the real run proceeding is consistent with it.
- [I] The triage runner reported the `--dry-run --json` body ("the preview
  reports ... `BLOCK_PROJECT_MIGRATION` (4)" is its recorded wording). The
  reviewer reported "treated as absent everywhere; no divergence", which is
  also what the table shows. I cannot recover which command each one typed;
  the table leaves no other reading.

So `abc` is **not** a preview/apply divergence. It is a different matter: a
non-integer value is read as absent and re-stamped, with nothing said.

**Corrections to the earlier record.**

- The synthesis says the divergence holds "for negative or out-of-range
  integers". [RV] Only negative integers proceed. `1001` is refused by the
  real run (exit 5). Its preview and real run disagree on the code (6 against
  5), not on whether to proceed.
- For `-5` the plain `--dry-run` does not block and prints no warning. The
  block exists only in `--plan-json` (process exit 6) and in the body of
  `--dry-run --json` (process exit 0).
- Against the ruling "upgrade repairs, **reported**": today the repair is
  silent in every case. [RV] The real run's output for `-5`, `abc`, `"3"` and
  `3.5` never mentions the schema value; it re-stamps `3`.

**[R] for the integrity-runner PR.** State the condition, not the value list:
*a recorded schema version that is not an integer within the supported range
is repaired only with a line that names the old value, and every preview
names the same outcome with the same exit code*. Cases to pin: `-5`, a
non-integer (`abc`), a coercible non-integer (`"3"`, `3.5`), absent, and
`1001`.

## 4. #8096: committed status events lost without a refusal

**Existing Legacy work [O].** #8096 is open, P2, with a reproduction at core
`b7b31eceeb`. No pull request references it.

### 4.1 Reproduction on `origin/main`, with a 3.2.7-born Mission [RV]

`demo-two` (`lanes`, no coordination branch), after the rc9 upgrade. The
committed log held 15 rows.

1. Cut the working-tree log to 11 rows (dropping `in_progress -> for_review`,
   the reviewer's `for_review -> in_review` claim and two annotations).
2. `status validate`: FAIL on materialization drift only, against the stale
   `status.json`.
3. `move-task WP01 --to for_review`: exit 0, no warning, two commits. The
   committed log now holds **13 rows**. The reviewer's claim is gone from the
   branch tip.
4. `status validate`: PASS.

**Control.** The same cut on the `coord` Mission's coordination worktree log
(12 rows to 9), then `move-task WP02 --to claimed`: exit 1,
`COORD_STATUS_SURFACE_DIVERGED`, nothing committed, with a remedy that keeps
the committed events. The guard works where it is called.

Not run: a `single_branch` Mission. [O] The guard call sits inside
`if coord_feature_dir is not None` (`coordination/transaction.py:1070`), so
the same gap is expected there.

### 4.2 Supported recovery against external damage

| State | How it arises | Today | Class |
|---|---|---|---|
| Working-tree log equals `HEAD`'s | Normal; also after any rollback, abort or resume that resets a checkout to its tip | Write proceeds | supported |
| Working-tree log holds extra uncommitted rows | Normal mid-command. Real 3.2.7 leaves it so: after `finalize-tasks` the primary checkout showed `M status.events.jsonl` | Write proceeds | supported; must stay allowed |
| Working-tree log lacks rows `HEAD` committed | Hand edit, editor or tool truncation, a bad conflict resolution | Coordination: refused. Elsewhere: **committed, exit 0** | external damage |
| A torn (non-JSON) line | Interrupted write | Refused on read and write (per #8096; not re-run) | external damage, already handled |

- **I found no supported command that leaves the third state.** [RV] The rc9
  upgrade, the 3.2.7 hop, `normalize-lifecycle` and `backfill-runtime-state`
  only append or regenerate views. So the #5572 predicate, applied to every
  status write, would refuse only damaged state. This is a claim about the
  commands I ran, not about every command.
- **Two supported commands hide the damage.** [RV] With one middle row
  deleted, `agent status materialize` and `migrate normalize-lifecycle` each
  regenerate `status.json` from the damaged log; `status validate` then
  PASSes. Both are legitimate recovery for a stale snapshot. Neither checks
  the log against `HEAD`, so they remove the only signal. `doctor
  mission-state` without a flag changed nothing.
- **Recovery that works [RV in the control, O elsewhere]:** restore the file
  from `HEAD` before the next status write. After that write the rows exist
  only in git history.

**[R]** The dispatch rule is "corruption never excuses silent loss of recorded
events". The condition that enforces it: *a command that writes, or that
regenerates a view from, a status log first requires the working-tree log to
contain every event the branch tip has committed; otherwise it refuses and
names the restore command*. This is the existing
`committed_events_missing_from_worktree` predicate on three more callers (the
non-coordination write, `materialize`, `normalize-lifecycle`), not a new
mechanism. Outside this condition, as #8096 already says: rows never
committed, and deliberate edits that are then committed.

## 5. Historical migration closure

The twelve steps kept below the floor, on the upgraded real 3.2.7 project.
Partition and class come from the registry and the ledger files [RV];
importers from source [O]; "in 3.2.7" from the installed 3.2.7 wheel [RV].

| Step | In 3.2.7 | Ledger partition | `detect()` after upgrade | Class | Blocker to retirement |
|---|---|---|---|---|---|
| `0.13.1_exclude_worktrees` | yes | clone-local | False (True before) | provisioning | None while clones exist; it is live work. Retire only by folding into one provisioning step. |
| `3.1.1_event_log_merge_driver` | yes | clone-local | False | provisioning | Same. |
| `3.2.6_decisions_event_log_merge_driver` | yes | clone-local | False | provisioning | Same. |
| `3.2.6_issue_matrix_driver_repoint` | yes | clone-local | False | provisioning | Same; `4.0.0rc8_retire_issue_matrix_md_row` is ordered after it and undoes one row it writes (seen as `success` on the fresh clone, `skipped` on the original). |
| `3.2.6_meta_traces_merge_drivers` | yes | clone-local | False | provisioning | Same. |
| `3.2.7_review_cycle_merge_driver` | yes | clone-local | False | provisioning | Same. |
| `0.9.1_complete_migration` | yes | tracked | False | shared implementation | `m_3_1_2_globalize_commands` and `m_4_0_0rc5_retire_bundled_dashboard` import its module. Move the shared helpers out first. |
| `3.1.2_globalize_commands` | yes | tracked | False | shared implementation | `asset_preservation/provers.py` and `m_4_0_0rc8_stamp_globalize_commands` import it. Same. |
| `unify_charter_activation_promote_answers` | yes | tracked | False | historical evidence | `4.0.0rc8_promote_interview_selections` reads its ledger record, and `supersession.py` names it. Retire when the successor no longer needs the record. |
| `3.2.7_heal_provenance_paths` | yes | tracked | False | repair, and shared implementation | `charter/offering/provenance.py`, the provenance doctor and two migrations import it. A `charter` module importing a `specify_cli` migration is also an upward import. |
| `3.2.8_provision_kitty_env` | yes | tracked | **True** | shared implementation; not an active step | The env-file doctor, `upgrade/autocommit.py` and one migration import it. Its own effect never happens on a supported project (section 2.3). |
| `migrate_lifecycle_envelope` | **no** | tracked | **True** | none: a transformation with no consumer | None. Retirement is ruled (#8095, PR #8172). See section 2.3 for rows already rewritten. |

- **Six of twelve are live provisioning**, confirmed by the fresh-clone run.
  They predate the floor and should stay; age is not the test.
- **Four are kept for their code, not their effect.** [I] The blocker is the
  rule that a shipped migration is never edited (`DIRECTIVE_044`) together
  with helpers living inside migration modules. Retirement needs the helpers
  moved to a non-migration module first. I did not try it.
- **Standalone commands that carry removed upgrade steps.** [RV]
  `migrate backfill-runtime-state` is the removed `m_zz_runtime_state_backfill`
  as a command, and it is an **active transformation**: rc9 `accept` and
  `consolidate` perform the same cut-over per Mission. It cannot retire while
  3.2.7-born Missions can still be accepted.
- **Not classified here:** the 29 steps at or above 4.0.0rc1. They are above
  the floor and run normally.

## 6. Contradictions and limits

**Contradictions reported, not resolved.**

1. The order manifest keeps `migrate_lifecycle_envelope` as a "historical data
   transformation" that "3.2.7 projects have not run"; the ledger says
   `success`; `detect()` says True. The ruling settles the treatment, not the
   existing rows.
2. "Held for manual review (not committed): .gitignore" against a commit that
   contains `.gitignore` and exit 0 (section 1.1).
3. `--plan-json` on a below-floor project: top level `blocked` /
   `invalid_target`, embedded compatibility `ALLOW` / `compatible`.
4. `--dry-run --json` exits 0 while its body carries exit codes 1, 4 or 6,
   except for `99` and `1001`, where the process exits 5. The help text says a
   completed preview exits 0, so this may be intended; the `1001` body (6)
   still disagrees with its process (5).

**Not verified.**

- Windows and macOS. One Python (3.12).
- A project with a charter, an org pack, or agents other than `claude`.
- A consolidated or accepted 3.2.7-born Mission; `accept` after the upgrade.
- A project that really ran `migrate_lifecycle_envelope` under an old
  pre-release (section 2.3 is a hypothesis about that population).
- #8096 on `single_branch`; the torn-line refusal.
- Projects older than 3.2.6, and 3.2.6 with worked Missions.
- I approved or forced several moves myself; no independent review took place
  in any fixture, and none was needed for these questions.

## 7. Minimal reproductions

Common setup. `K3`, `K6`, `K9` are the `spec-kitty` binaries of venvs holding
`spec-kitty-cli==3.2.7`, `==3.2.6`, and an editable install of Core
`origin/main` after `make sync-packs`.

```bash
export HOME=$(mktemp -d) SPEC_KITTY_NON_INTERACTIVE=1 SPEC_KITTY_NO_NAG=1 SPEC_KITTY_NO_UPGRADE_CHECK=1
git config --global user.name lab; git config --global user.email lab@example.invalid
git config --global init.defaultBranch main
mkdir base && cd base && git init -q && $K3 init --ai claude && git add -A && git commit -qm init
git checkout -qb work
$K3 agent mission create demo-two --topology lanes --json     # slug is printed
# author spec.md, plan.md, tasks.md and tasks/WP01-*.md, WP02-*.md (owned_files + create_intent), commit
$K3 agent mission finalize-tasks --mission <slug> --json
printf '# Analysis Report\n\n## Verdict\nPASS\n' | $K3 agent mission record-analysis --mission <slug> --input-file -
$K3 agent action implement WP01 --mission <slug> --agent claude
# commit one file in .worktrees/<slug>-lane-a
$K3 agent tasks move-task WP01 --to for_review --mission <slug> --agent claude --force
$K3 agent action review WP01 --mission <slug> --agent reviewer
git add -A && git commit -qm "3.2.7 leftovers"
```

**F. Floor.** `$K9 upgrade --dry-run` (tree unchanged), `$K9 upgrade --yes`
twice (second run changes nothing). In a project made by `$K6 init`:
`$K9 upgrade --yes; echo $?` gives 1 and `UPGRADE_FLOOR_REFUSED`.

**L. Lifecycle migration (section 2).** In the upgraded project:

```bash
grep migrate_lifecycle_envelope .kittify/migration-ledger.jsonl        # "result": "success"
python - <<'EOF'            # the rc9 venv's python
from pathlib import Path
from specify_cli.upgrade.migrations.m_3_2_9_migrate_lifecycle_envelope import MigrateLifecycleEnvelopeMigration as M
p = Path(".").resolve(); m = M()
print(m.detect(p))                       # True
print(m.apply(p, dry_run=False).changes_made)   # rewrites only rows with a project_uuid
print(m.detect(p))                       # False
EOF
git add -A && git commit -qm migrated
$K9 agent mission create demo-three --json                  # writes a 5.0.0 row; detect() is True again
$K9 agent mission check-prerequisites --mission <demo-three slug> --resume-probe --json
# resume_state "found", exit 0
# run the apply() block above once more, then the same probe:
# MISSION_RESUME_MALFORMED, exit 1
```

**S. Schema value (section 3).** In a committed copy of the project:

```bash
sed -i 's/^  schema_version:.*/  schema_version: -5/' .kittify/metadata.yaml && git commit -qam schema
$K9 upgrade --plan-json      >/dev/null; echo $?    # 6
$K9 upgrade --dry-run        >/dev/null; echo $?    # 0, no warning
$K9 upgrade --dry-run --json | grep -E '"decision"|"exit_code"'   # BLOCK_PROJECT_CORRUPT, 6; process exit 0
$K9 upgrade --yes            >/dev/null; echo $?    # 0
grep schema_version .kittify/metadata.yaml                          # 3
```

Repeat with `abc`: exits 0, 0, 0 (body `BLOCK_PROJECT_MIGRATION`, 4), 0;
schema 3. With `1001`: exits 6, 5, 5 (body 6), 5; unchanged.

**E. #8096 (section 4).** In the upgraded project, `L` being
`kitty-specs/<lanes slug>/status.events.jsonl`:

```bash
git show HEAD:$L | wc -l                         # 15
head -11 $L > /tmp/t && cp /tmp/t $L
$K9 agent tasks move-task WP01 --to for_review --mission <slug> --agent claude --force; echo $?   # 0
git show HEAD:$L | wc -l                         # 13
$K9 agent status validate --mission <slug>       # PASS
```

Control on a `coord` Mission: cut three rows from
`.worktrees/<slug>-coord/kitty-specs/<slug>/status.events.jsonl`, then any
`move-task`: exit 1, `COORD_STATUS_SURFACE_DIVERGED`.

**M. `migrate` matrix (section 1.2).** For each subcommand, on a fresh copy:
hash the tree outside `.git`, hash the refs, local config, `info/exclude` and
hook names, run `$K9 migrate <sub>`, hash again, then `git status --porcelain`.
On the 3.2.7 copy, commit any change and run `$K9 upgrade --yes`.
