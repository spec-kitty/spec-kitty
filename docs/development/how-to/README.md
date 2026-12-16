---
title: How-to (contributor & maintainer tasks)
description: Task-oriented runbooks for contributors and maintainers — landing PRs, review gates, overrides, the issue tracker, contract pinning, and authoring doctrine and pack skills.
doc_status: active
kind: Hub
updated: '2026-10-04T00:00:00Z'
audience:
- profile: internal/maintainer
  guidance_text: Written for the Maintainer reader.
related:
- development
- development/getting-started
- development/reference
---
# How-to (contributor & maintainer tasks)

Step-by-step runbooks for the recurring tasks of contributing to and maintaining
Spec Kitty. Each page is scoped to one job you can pick up and finish.

- [Landing contributor PRs](pr-landing.md) — the claim → isolate → rebase → classify → fold → squad → hand-off maintainer runbook.
- [Pull the safety cord: unclog a deadlocked Actions queue](unclog-ci.md) — pause CI on every PR you are not landing with `pr:pause-ci`, drain the Actions queue, and re-run the keep-set.
- [Review gates: pre-PR / pre-review checklist](review-gates.md) — the hygiene steps to run locally before requesting review.
- [Auditing special-case workarounds](auditing-special-case-workarounds.md) — find, classify and remove the branches that tolerate a wrong input, a private seam or a test double, with the disposition ledger from #6745.
- [Local overrides for cross-package development](local-overrides.md) — dev-only editable installs across `spec-kitty-cli`/`-events`/`-tracker` that must never be committed.
- [Set up a Claude Code cloud session](cloud-session-setup.md) — make the `spec-kitty` CLI, test package and CodeGraph available in a cloud session.
- [Set up a Claude Code cloud environment](cloud-environment-setup.md) — the shared environment underneath: network hosts, variables, the setup script (Java 25, Gradle mirror, core warm-up, released CLI install from the `open-kitty.github.io` release index, with its uv and pip paths), validation and the GitHub side.
- [Run a multi-session orchestration](run-a-multi-session-orchestration.md) — run a dispatcher that spawns triager, runner, reviewer and lander sessions, with the standing rules, brief templates, ledger and loop.
- [Managing the issue tracker](manage-issue-tracker.md) — epics vs. meta-trackers, native sub-issue parenting, and triage conventions.
- [Contract pinning workflow](contract-pinning.md) — pinning the `spec-kitty-events` envelope contract in tests.
- [Cut-over guard: fail-closed pre-merge gate](cutover-guard.md) — what `spec-kitty cutover-guard` checks, how it is wired into CI, and how to register it as a required status check.
- [Consumer census: keep CI fan-out honest](consumer-census.md) — what the committed consumer census is, when its CI gates go red, and how to regenerate it and fix an unrouted consumer.
- [Create a doctrine artifact](create-a-doctrine-artifact.md) — author a new doctrine artifact end to end, including the loose-contract asset kind.
- [Create and activate a pack skill](create-a-pack-skill.md) — author a shared `skill`, set its namespace, activate it into each configured tool, and check it with `doctor skills`.
- [How to enable the internal charter and skills](enable-the-internal-pack.md) — register `packs/internal`, project the `kitty-*` maintainer skills, verify them, and work around two known defects.
- [How to sync and bump the built-in and internal packs](sync-packs.md) — fetch the pinned `packs/built-in` and `packs/internal` trees, work offline, and bump a pin after an upstream change.
- [Add an exemption to an architectural gate](add-architectural-gate-exemption.md) — exempt a site by content (descriptor or `CensusKey`), never by line number.
- [Compress mission history](compress-mission-history.md) — the path-bucket recipe for compressing a noisy mission branch into a clean, reviewable history (not a default landing step).

## See also

- [Development home](../README.md)
- [Contributing to Spec Kitty](../contributing.md)
