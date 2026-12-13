# Stream E: tracker updates

Operation Unfinished Business, Phase II. 13 December 2026. Records only; no
fix and no code PR came from this stream. Evidence pins: Core `80cb46df`
(Unfinished Business) and `07efe7d464f1` (Evolutionary Bridge).

## Records touched

| Record | New or updated | What was recorded |
|---|---|---|
| #8176 | new | Placement: `resolve_placement_only` falls back to the checked-out branch when `meta.json` is absent; `spec-commit` and `setup-plan` commit to the target. Confirmed defect, with the reproduction and the Captain's ruling. Legacy owns the fix. |
| #5319 | updated | The protected-branch refusal offers the override for a wrongly placed write (#8176); the ruling never to recommend bypassing protection. |
| #8152 | updated | Item 2: the `-5` reproduction, the unreconciled `"abc"` observation, the start-version explanation refuted, PR #8156 does not resolve it. More evidence from stream D to follow. |
| #8095 | updated | F1 confirmed at runtime for lifecycle rows; agrees with the retire ruling and draft PR #8172. Stream D still researching consumers and ledger adoption. |
| PR #8171 | updated | F3 (the floor gated only `upgrade`): the lab's independent observation, one untested hypothesis, and where stream D's results will go. No separate issue. |
| #8149 | updated | Narrowing: `--keep-branch` flow confirmed, default-flow traceback refuted and withdrawn, `--keep-branch` as the first regression test; reconciled with the Legacy runner's comments and #8162. |
| #8177 | new | Architectural question: Core and Events disagree on force for moves back to `planned`; duplicated status value types and three `Lane` enums. |
| #8178 | new | Architectural question: two mission-template walks with opposite project vs user-global order; four hand-synchronised copies of asset precedence. |
| #5411 | updated | Architectural question: `core.paths` and `charter.resolution` give opposite roots for a submodule without `.kittify`. |
| #8179 | new | Architectural question: ADR 2026-08-02-1 and the dormant kernel wheel manifest against the cancelled doctrine and charter wheels. |
| #5630 | updated | Layer ledgers keyed by subpackage report adherence while upward imports grew (46 to 93, 93 to 131); counterfactuals; options and limits. |
| #5198 | updated | Seven baseline caps above their live value; the growth-only foreign-coverage baseline; the drain date nothing reads. |
| #5105 | updated | Root conftest coupling: no layer's suite runs alone with the root harness loaded; `import specify_cli.status` needs the built-in pack. |

## Decisions made while recording

- **No issue for F3 or F1.** Draft PRs #8171 and #8172 already carry them.
- **No issue for the runtime-root resolver.** Draft PR #8167 is the record.
- **Transition rules and status types share one issue** (#8177): same owner
  and contract, and the type question depends on the rule question.
- **Items 4 and 5 are marked as in progress** by lab streams A to C on each
  record, so their draft PRs can link the record and not open a second one.
- Placement and migration records name Legacy as owner; none recommends a
  protection bypass.

## Not established by this stream

- Nothing was re-run. Every claim cites a lab record and keeps that record's
  limits (for example, the placement probe covered default-created Missions
  only; the #8149 narrowing used an unprotected target).
- #8096 was read and not updated: the lab has no new evidence for it yet.
- The search covered open issues by title and targeted queries on closed
  ones. A closed duplicate with different wording could have been missed.
- Labels were set on the new issues; priority was left to triage.

## Later rounds (same day)

| Record | New or updated | What was recorded |
|---|---|---|
| #7155 | updated | The Smells and Tidy-up survey is taken on by the lab's Phase II streams: architecture-document items with module disentanglement, test and gate items with decalcification; related PRs will link to it. Labels, milestone and assignees unchanged. |
| #8096 | updated | Stream D: reproduced on `main` with a 3.2.7-born `lanes` Mission (15 rows become 13, exit 0, `validate` passes); `coord` control refuses; `materialize` and `normalize-lifecycle` hide the loss. Confirmed defect; no PR references it. |
| #8152 | updated | Stream D: the `"abc"` contradiction resolved (both observers right; no preview/apply divergence); only negative integers proceed; `1001` refused with differing codes; every repair is silent; exit codes differ across the four upgrade forms. Supersedes the open question in the earlier comment. |
| #8095 | updated | Stream D: retiring is right and executing the migration is harmful (resume probe returns `MISSION_RESUME_MALFORMED`); two gaps in draft PR #8172 (rows an old pre-release may have rewritten, a hypothesis; the same adoption pattern for `3.2.8_provision_kitty_env`). |
| PR #8171 | updated | Stream D: the standalone `migrate` matrix on real 3.2.6 and 3.2.7 projects; the three integrity conditions quoted from §1.2 of the record. |

Stream D's record: `stream-D.md` in this directory (commit `b653f1f6`).

## Operator response round (13 December)

| Record | New or updated | What was recorded |
|---|---|---|
| #8191 | new | Upgrade prints "Held for manual review (not committed): .gitignore" although its commit contains `.gitignore` and it exits 0. Confirmed defect. No milestone, no release allocation. |
| #8192 | new | `doctor cutover` reports a 3.2.7-born `lanes` Mission as not cut over after a supported upgrade. Confirmed defect. No milestone, no release allocation. |
| #8152 | updated | Operator ruling: establishing an absent stamp must be reported; establishing absent metadata is distinct from repairing invalid metadata; every preview interface describes the persistent changes and the eligibility decision. Stream D section 8.2: the integrity-runner branch (now draft PR #8183) meets it for the real run and the text dry-run, not for the JSON previews. |
| #8096 | updated | Operator framing: a confirmed integrity concern; no supported producer of the damage does not excuse committing reduced history; rebuilding projections does not restore the evidence. Draft PR #8187 now references the issue. |
| PR #8172 | updated | Operator ruling: retiring is appropriate; keep focused verification of historical rewritten rows or justify their exclusion; do not keep the transformation for its tests; obligation and implementation have different lifetimes. Stream D section 8.3 evidence. |

The two side findings held back in the previous round are now #8191 and
#8192. The earlier note that #8096 was not updated no longer holds.

Legacy opened pull requests against records from this file after they were
filed: #8188 (for #8176), #8187 (for #8096), #8183 (for #8152 item 2). Lab
pull requests link #8177 (#8182) and #8178 (#8190).
