---
title: 'Upgrading a Project Older Than 3.2.7'
description: 'Spec Kitty upgrades projects from 3.2.7 or later. Upgrade an older project through 3.2.7 first, then to the current release.'
doc_status: active
kind: How-To
audience:
- profile: external/project-owner
  guidance_text: Written for the Project Owner reader.
updated: '2026-12-13T00:00:00Z'
related:
- guides/how-to/installation/upgrade-project
- changelog/CHANGELOG
---

# Upgrading a project older than 3.2.7

Use this page when `spec-kitty upgrade` or `spec-kitty init` refuses with `UPGRADE_FLOOR_REFUSED`,
or when another command says the project was last upgraded by a release older than 3.2.7 and
cannot run.

## What changed

The current release upgrades a project only if Spec Kitty 3.2.7 or later last upgraded it.
The upgrade steps (migrations) for older projects were removed from the current release.
They are still in the releases that shipped them, so you upgrade an older project in two
hops. The version that last upgraded a project is recorded as `spec_kitty.version` in
`.kittify/metadata.yaml`.

## Upgrade in two hops

1. Install Spec Kitty 3.2.7, the latest 3.x release:

   ```bash
   pipx install --force spec-kitty-cli==3.2.7
   ```

2. In your project, upgrade to 3.2.7 and commit the result:

   ```bash
   spec-kitty upgrade
   git status
   git add -A && git commit -m "chore: upgrade Spec Kitty project to 3.2.7"
   ```

3. Reinstall the current release and upgrade again:

   ```bash
   pipx install --force --pip-args=--pre spec-kitty-cli
   spec-kitty upgrade
   ```

If you use `pip` or `uv` instead of `pipx`, install `spec-kitty-cli==3.2.7` the same way you
installed Spec Kitty, then the current release.

## What still works before you upgrade

On a project below 3.2.7, the current release runs only commands that it knows leave your
tracked project files and event logs alone:

- `spec-kitty doctor` checks without a repair flag (`--fix`, `--apply`, `--prune`, `--repair`,
  `--close-stale`);
- `spec-kitty migrate ledger`, and the `--dry-run` form of the other `spec-kitty migrate`
  commands;
- `spec-kitty migrate repin-hooks`, which rewrites only this clone's `.git/hooks`. Use it if
  commits fail after you reinstalled Spec Kitty;
- `spec-kitty agent tasks status`, `spec-kitty charter status`, `spec-kitty agent config list`,
  `spec-kitty agent config status`, `spec-kitty verify-setup` and `spec-kitty service status`;
- the read-only `spec-kitty orchestrator-api` queries (for example `mission-state`). A verb
  that changes state is refused with text on stderr and exit code 1, without its JSON envelope;
- help and version.

Every other command refuses until the project is upgraded through 3.2.7. A command that
changes the project would work on files that no supported upgrade produced. A command runs
here only once it is known to write nothing, so a few commands that write only local files
are refused as well (for example `spec-kitty charter lint`, which saves a report).

`spec-kitty init` refuses too. Running it on an existing project below 3.2.7 used to record the
current release's version without upgrading anything, after which `spec-kitty upgrade` skipped
every step the project still needed. To start over instead of upgrading, back up `.kittify/`,
remove it, and run `spec-kitty init` again; the new configuration does not carry over your old
charter or settings.

A project whose `.kittify/metadata.yaml` records no version (its `spec_kitty.version` is
absent, empty or null) is judged by its migration ledger (see below). `spec-kitty upgrade`,
`spec-kitty init`, `spec-kitty migrate` and every command that changes the project apply that one
rule, so `spec-kitty init` no longer records the current release's version on such a project
when its ledger does not show 3.2.7 or later (#8216).

## What the refusal does not cover

A `.kittify/` with no `metadata.yaml` at all is not refused by `spec-kitty init` or by the
commands that change the project: it is the not-initialized state, and `spec-kitty init` on it
backs up existing content and proceeds. `spec-kitty upgrade` refuses it unless its migration
ledger shows 3.2.7 or later (see below), so run `spec-kitty upgrade` before you rely on a project
in that state.

## After the two hops: check the charter's languages

The 3.2.7 upgrade can record `catalog.languages: []` in `.kittify/charter/charter.yaml` for a
project whose older charter files named no languages (#5335). An empty list means "no
language-scoped guidance applies", so language-specific styleguides and toolguides stay off. If
you did not choose that, regenerate the charter from your interview answers with the current
release:

```bash
spec-kitty charter generate --force
```

If the project has no charter interview answers, that command refuses; run
`spec-kitty charter interview` first, then `spec-kitty charter generate --force`.
(`charter generate --no-from-interview` keeps the empty list.)

The regenerated charter no longer records an empty list, so language-scoped guidance is admitted
again. The current release itself never turns missing languages into an empty list.

## Projects from very old releases

Some early releases (for example 0.2.0 and the 2.0.x line) were never published on PyPI.
Spec Kitty 3.2.7 still contains every migration from those releases, so step 2 also upgrades a
project that one of them created. You do not need any intermediate release.

## If the refusal names a version you did not expect

The refusal reads the version from `.kittify/metadata.yaml`. If that file is out of date (for
example, it was restored from an old commit), restore the current file from your project's
history instead of reinstalling 3.2.7.

## If the refusal says the recorded version is not a valid version

A `spec_kitty.version` that is not a version (for example `abc`, or `3.2.6` with text after it)
does not show that the project is at 3.2.7 or later. `spec-kitty upgrade`, `spec-kitty init`
and every command that changes the project refuse it; the commands listed above still run.
Correct the value in `.kittify/metadata.yaml` to the release that last upgraded the project:
`git log -- .kittify/metadata.yaml` shows the file's earlier versions. If that release is older
than 3.2.7, follow the two hops above.

## If the refusal says the project records no version

When `.kittify/metadata.yaml` names no version, `spec-kitty upgrade`, `spec-kitty init` and
every command that changes the project fall back to the project's migration ledger; when the
file is missing, `spec-kitty upgrade` does (`.kittify/migration-ledger.jsonl`, or the per-clone
`.kittify/migrations/clone-local.jsonl`). Every ledger record names the Spec Kitty release that
wrote it, and no release older than 3.2.7 writes a ledger. So the upgrade goes ahead when some
record was written by 3.2.7 or later. It is refused when there is no ledger, when the ledger is
empty, when a line of it is not a valid record, or when no record names 3.2.7 or later.

Restore `.kittify/metadata.yaml` from your project's history and run `spec-kitty upgrade` again.
If the project has never been upgraded by 3.2.7 or later, follow the steps above.

## Records of removed migrations

Your migration ledger keeps the records of migrations this release no longer ships.
`spec-kitty migrate ledger` lists them separately, as steps this release no longer ships. They
are history, not errors, and `spec-kitty upgrade` ignores them.

One such record may not describe a run: `migrate_lifecycle_envelope`. On a project that was at
3.2.7 or later, the migration ledger recorded it as successful when the project adopted the
ledger (or at `spec-kitty init`), but the migration never ran there. It is now removed (#8095).
On such a project the lifecycle logs keep the format the current release writes, and nothing is
missing.

The migration did run if a 4.0.0 pre-release upgraded the project from a version below
3.2.6rc2, before the upgrade floor existed. We know of no project in that state. You can tell
by the files it left: a `status.events.jsonl.pre-migration.bak` beside a Mission's
`status.events.jsonl`, or a `canonical-events.jsonl.pre-migration.bak` in `.kittify/`. On such
a project some lifecycle rows carry an older envelope (`"schema_version": "3.0.0"`, no
`aggregate_type`). The current release reads those rows as they are and does not rewrite them.
Nothing reads the `.pre-migration.bak` files any more; they are copies of the logs from before
the rewrite, and you may delete them once the project works as you expect. While they are
untracked, `spec-kitty doctor mission-state --fix` refuses to run, because it wants those
directories clean; delete or commit them first.
