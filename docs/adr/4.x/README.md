---
title: '4.x Architectural Decision Records'
description: 'Index for Spec Kitty 4.x architectural decision records: where new ADRs land from the 4.0.0 cycle onward, the naming convention, and how to register one.'
doc_status: active
kind: Hub
updated: '2026-11-01T00:00:00Z'
audience:
- profile: internal/system-architect
  guidance_text: Written for the System Architect reader.
---

# 4.x ADRs

Architectural Decision Records for the 4.x line. **New ADRs land here.**

## Era history

The 4.x line began with the 4.0.0 release-candidate cycle (`4.0.0rc1`, 2026-09-13). The
cycle's intent is declared in [`docs/changelog/4.0.0.md`](../../changelog/4.0.0.md) and
executed against the [4.0.0 milestone roadmap](../../plans/4-0-0-milestone-roadmap.md).

This folder opened on 2026-09-30. ADRs written earlier in the 4.0.0 cycle (dated
2026-09-13 to 2026-09-29) stay in [`docs/adr/3.x/`](../3.x/README.md): ADRs are immutable
and moving them would break every link to them. Read the two folders together for the
full 4.0.0 decision record.

## Naming

- `YYYY-MM-DD-N-descriptive-title-with-dashes.md` where `N` is `1, 2, 3, …` per ADR landed on a given date.

Do not add the row to the index table below in your PR: after merge, the
`ci/regen-docs-index` bot pull request adds it (`freshen_adr_inventory --all`)
and regenerates the page-inventory lockfile and the docs retrieval index.

## Status Conventions

- `Accepted` means the decision remains current policy.
- `Superseded` means a newer ADR replaced the decision; keep the file for history, but do not implement from it.
- `Deprecated` means the direction is in active retirement and should not receive new work.

## Template

Use the shared template at [`docs/architecture/adr-template.md`](https://github.com/spec-kitty/spec-kitty/blob/main/docs/architecture/adr-template.md) (kept in the repository, not published on the site).

## Index

| Date | Title |
| --- | --- |
| 2026-09-30 | [allowlist ratchets are priced debt](2026-09-30-1-allowlist-ratchets-are-priced-debt.md) |
| 2026-10-01 | [dead-symbol allowlist identity is (module, name)](2026-10-01-1-dead-symbol-allowlist-module-name-identity.md) |
| 2026-10-01 | [a mission status read API replaces the CLI-bundled dashboard (extract and replace)](2026-10-01-2-mission-status-read-api-and-dashboard-extraction.md) |
| 2026-10-01 | [the decision ledger is a PRIMARY-partition kind (reverses the #3928 COORD intent)](2026-10-01-3-decision-ledger-primary-partition.md) |
| 2026-10-03 | [replace charter reads and writes through a staged Java service strangler](2026-10-03-1-charter-read-write-service-strangler.md) |
| 2026-10-04 | [a Mission waives the contracts/ deliverable with a meta.json declaration](2026-10-04-1-mission-contracts-waiver-in-meta-json.md) |
| 2026-10-04 | [a started work package keeps its recorded execution lane on re-finalize](2026-10-04-2-started-work-package-lane-membership-is-frozen.md) |
| 2026-10-04 | [a completed upgrade run reports one outcome](2026-10-04-3-upgrade-reports-one-outcome.md) |
| 2026-10-04 | [upgrade writes project-global state once, in the repository root checkout](2026-10-04-4-upgrade-writes-project-global-state-once.md) |
| 2026-10-04 | [the approval stamp bounds what consolidate treats as approved work](2026-10-04-5-approval-stamp-bounds-the-approved-claim.md) |
| 2026-10-05 | [a bare-slug coordination Mission has one exact directory alias set, and one directory on the target](2026-10-05-1-bare-slug-coordination-directory-alias.md) |
| 2026-10-05 | [owned-checkout and start-up performance tests assert runner-relative ratios](2026-10-05-2-runner-relative-performance-budgets.md) |
| 2026-10-05 | [org packs ship their own built-in override sanction](2026-10-05-3-org-packs-ship-their-builtin-override-sanction.md) |
| 2026-10-06 | [the Team Kitty surfaces are hidden unless hosted drain is on](2026-10-06-1-team-kitty-surfaces-are-hidden-unless-drain-is-on.md) |
| 2026-10-06 | [charter offering, active charter and activation presets](2026-10-06-2-charter-offering-active-charter-and-activation-presets.md) |
| 2026-10-07 | [upgrade never runs the mission-state repair](2026-10-07-1-upgrade-never-runs-mission-state-repair.md) |
| 2026-10-06 | [evidence gates check origin freshness before they trust local evidence](2026-10-06-3-evidence-gates-check-origin-freshness.md) |
| 2026-10-07 | [governed planning application seam and status integration](2026-10-07-2-governed-planning-application-seam.md) |
| 2026-10-07 | [a work package leaves review or approval only through a verdict or a noted force](2026-10-07-3-review-lane-exit-requires-verdict-or-forced-note.md) |
| 2026-10-08 | [advancing a mission run is serialised by a per-run-dir lock and a caller-step compare-and-swap](2026-10-08-1-serialise-run-dir-advance.md) |
| 2026-10-10 | [a scoped workspace handle layers onto the coordination/primary partition (it does not replace it)](2026-10-10-1-scoped-shadow-workspace-write-boundary-layers-onto-the-partition.md) |
| 2026-10-11 | [the archive-freeze gate verifies reducer OUTCOME reproduction, not byte-identity](2026-10-11-1-archive-freeze-verifies-reducer-outcome-not-byte-identity.md) |
| 2026-10-11 | [a Charter Pack declares its level in pack.yaml](2026-10-11-2-a-pack-declares-its-level-in-pack-yaml.md) |
| 2026-10-11 | [acceptance testing and BDD support: Gherkin scenarios, a per-PR tag check and a black-box Cucumber-JVM nightly](2026-10-11-3-acceptance-testing-and-bdd-support.md) |
| 2026-10-12 | [the test baseline is captured at for_review, at the lane fork point, not at the claim](2026-10-12-1-baseline-captured-at-for-review-not-claim.md) |
| 2026-10-12 | [the charter becomes an external contract package in its own repository](2026-10-12-2-charter-extraction-to-its-own-repository.md) |
| 2026-10-13 | [acceptance scenarios link to product promises by identifier only; core checks the scenario contract per pull request and hands on versioned evidence](2026-10-13-1-acceptance-scenarios-link-to-promises-by-identifier-only.md) |
| 2026-10-13 | [the event ledger is the publication seam, on by default, with a versioned row contract and local-log retention](2026-10-13-2-the-event-ledger-is-the-publication-seam-default-on-with-local-retention.md) |
| 2026-10-14 | [an event-native core with one canonical event writer behind a domain port](2026-10-14-1-event-native-core-one-canonical-event-writer.md) |
| 2026-10-15 | [QA and core share ownership of the acceptance scenarios, and engineering tests move into them only through a checked ledger](2026-10-15-1-qa-and-core-share-the-acceptance-scenarios-and-absorb-engineering-tests-through-a-ledger.md) |
| 2026-10-16 | [extract the charter offering layer first as the GA gate leg; the activation rework rides the post-GA stable line](2026-10-16-1-extract-charter-offering-first-activation-rework-post-ga.md) |
| 2026-10-17 | [the applied-migration ledger is an explicit, two-partition record that is the execution authority for what has run](2026-10-17-1-explicit-migration-ledger.md) |
| 2026-10-19 | [one activation ledger persists deactivation, and nothing silently reinstalls it](2026-10-19-1-activation-ledger-persists-deactivation.md) |
| 2026-10-20 | [command skills use spec-conformant spec-kitty-<command> names, and Antigravity gets its commands as skills](2026-10-20-1-command-skills-use-spec-conformant-names.md) |
| 2026-10-22 | [the Java write service is the canonical event writer, one resident service per repository](2026-10-22-1-the-java-write-service-is-the-canonical-event-writer.md) |
| 2026-10-26 | [at done, every issue-matrix row is judged, cited or not](2026-10-26-1-done-judges-every-issue-matrix-row.md) |
| 2026-10-27 | [the write-service protocol is loopback HTTP with a bearer token from the git common dir](2026-10-27-1-the-write-service-protocol-is-loopback-http-with-a-bearer-token.md) |
| 2026-10-27 | [owned-checkout refusals use the C2 error contract](2026-10-27-2-owned-refusals-use-the-c2-error-contract.md) |
| 2026-10-29 | [the events domain and its Java services live in spec-kitty-events; core consumes a released, pinned service](2026-10-29-1-the-events-domain-and-its-java-services-live-in-spec-kitty-events.md) |
| 2026-10-31 | [the docsite is built with doc-kitty, consumed as a pinned git dependency, at directory URLs with every legacy URL redirected](2026-10-31-1-the-docsite-is-built-with-doc-kitty.md) |
| 2026-10-31 | [a charter-write budget for repository-scale projects, and why 2 s is not it](2026-10-31-1-charter-write-budget-for-repository-scale-projects.md) |
| 2026-11-01 | [pull requests touch no shared generated file and land through a merge queue](2026-11-01-1-pull-requests-touch-no-shared-generated-files-and-land-through-a-merge-queue.md) |
| 2026-11-01 | [Op lifecycle records are one file per record](2026-11-01-2-op-lifecycle-records-are-one-file-per-record.md) |
| 2026-11-06 | [a destructive git operation discharges named proof obligations](2026-11-06-1-a-destructive-git-operation-discharges-named-proof-obligations.md) |
| 2026-11-06 | [One status read contract](2026-11-06-2-one-status-read-contract.md) |
| 2026-11-06 | [a default Mission topology is settled once, by size, at the first finalize](2026-11-06-3-topology-is-settled-once-at-first-finalize.md) |
| 2026-11-06 | [a coordination branch is written by commit, not through a coordination worktree](2026-11-06-4-coordination-branch-written-by-commit.md) |
| 2026-11-06 | [consolidation gates hold over a coordination branch with no worktree](2026-11-06-5-gates-over-worktree-less-coordination.md) |
| 2026-11-06 | [the committed ledger of a coordination Mission is the blob on its coordination branch](2026-11-06-6-committed-ledger-is-the-coordination-blob.md) |
| 2026-11-07 | [dossier commit SHAs are branch-relative provenance](2026-11-07-1-dossier-commit-shas-are-branch-relative-provenance.md) |
| 2026-11-08 | [the upgrade worktree pass is plan-then-apply, and every registered migration must converge](2026-11-08-1-upgrade-worktree-pass-is-plan-then-apply-and-migrations-must-converge.md) |
| 2026-11-08 | [work-package windows are recorded at the opening transition](2026-11-08-2-work-package-windows-are-recorded-at-the-opening-transition.md) |
| 2026-12-15 | [distribution moves from PyPI to GitHub Releases and a Pages simple index](2026-12-15-1-distribution-moves-from-pypi-to-github-releases.md) |
| 2026-12-17 | [the tracker integration is retired](2026-12-17-1-the-tracker-integration-is-retired.md) |
