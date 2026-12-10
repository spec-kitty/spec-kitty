# Migrations

The rules for authoring a migration (the applied-migration ledger, the order manifest,
`clone_local_effect`, `requires_git_repository`, supersession) are in the "Migration Ledger
Model" section of `AGENTS.md` and in ADR
`docs/adr/4.x/2026-10-17-1-explicit-migration-ledger.md`. This page only adds what is local
to this directory.

## Selection and order

- A run applies every declared migration that its ledger partition does not record as
  `success` (ledger-diff). The version window no longer selects anything.
- `order_manifest.txt` is the single execution-order authority. Every registered migration
  appears there exactly once (`tests/architectural/test_migration_order_manifest.py`).
- `target_version` is the package version that first ships the migration. It is an upper
  bound for a run (`upgrade --target X` never applies a migration declared for a later
  version) and a monotonicity cross-check on the manifest, so it must not be newer than the
  `pyproject.toml` version (`tests/architectural/test_migration_chain_integrity.py`).
- Never edit a shipped migration. Supersede it through `SUPERSEDED_MIGRATIONS`
  (`../supersession.py`).

## Writing a migration

```python
# m_4_1_0_my_change.py
from pathlib import Path

from specify_cli.agent_utils.directories import get_agent_dirs_for_project

from ..registry import MigrationRegistry
from .base import BaseMigration, MigrationResult


@MigrationRegistry.register
class MyChangeMigration(BaseMigration):
    migration_id = "4.1.0_my_change"
    description = "Describe the change"
    target_version = "4.1.0"

    def detect(self, project_path: Path) -> bool: ...

    def can_apply(self, project_path: Path) -> tuple[bool, str]: ...

    def apply(self, project_path: Path, dry_run: bool = False) -> MigrationResult:
        for agent_root, subdir in get_agent_dirs_for_project(project_path):
            agent_dir = project_path / agent_root / subdir
            if not agent_dir.exists():
                continue  # respect user deletions; never recreate
            ...
```

Then add the `migration_id` to `order_manifest.txt`.

Key rules:
- Use `get_agent_dirs_for_project`; never hardcode `AGENT_DIRS` (its home is
  `specify_cli/agent_utils/directories.py`).
- Skip missing directories; do not recreate them.
- `apply()` is idempotent.

## Declaring a detect-input predecessor (`sequenced_after`)

`spec-kitty upgrade --dry-run` runs the real, ordered loop but every `apply(dry_run=True)`
returns without writing, so a migration whose `detect()` reads state an earlier migration in
the same run writes would be judged against the pre-run tree and reported `not needed` while
the real run applies it (#6552). If your `detect()` reads something another migration writes,
declare it:

```python
class MyFollowUpMigration(MergeDriverSeedingMigration):
    migration_id = "3.2.6_my_followup"
    # The migrations whose writes this migration's detect() reads. The dry run reports this
    # migration applied once a declared predecessor is applied in the same run.
    sequenced_after = ("3.2.7_some_earlier_seeding_migration",)
```

A migration already shipped in a release must not be edited (DIRECTIVE_044: its `content_hash`
would drift for every project that recorded it). Declare its predecessors in
`SEQUENCED_AFTER` in `src/specify_cli/upgrade/runner.py` instead; `declared_predecessors()`
reads that mapping first, then the class attribute.

Rules:

- **It is not ordering.** `order_manifest.txt` is the single execution-order authority; a
  declaration never reorders a run, and the predecessor must already precede you there
  (`tests/upgrade/test_dry_run_sequenced_verdict.py` audits every declaration).
- **It states an assumption**: the predecessor's write lands in every project where both
  migrations apply. Do not declare a predecessor whose `apply()` conditions the write you
  rely on (for example a clone-local config write it skips outside a git repository).
- **Leaving it empty is safe, not silent**: an undeclared dry-run skip says `not needed on
  the current tree` instead of claiming the project is already in its target state, and the
  real run still decides for itself.
- A declared id that is not selected, or not registered, changes nothing.
- **Retire a declaration with its writer.** A declaration names a predecessor that applies in
  the same run; once that migration is superseded (a recorded no-op) the declaration can never
  fire, so remove it rather than leave dead metadata (#7217).

## See also

- `base.py`: the `BaseMigration` ABC and its ClassVars
- `order_manifest.txt`: execution order
- `spec-kitty migrate ledger`: what has run in this project
