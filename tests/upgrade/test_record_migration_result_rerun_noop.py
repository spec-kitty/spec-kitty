"""A re-run recording an already-ledgered result is a no-op (#1838 / #1872 / #4972).

``ProjectMetadata.save()`` writes no ``migrations.applied``, so nothing in
``metadata.yaml`` can say whether a result was recorded before. The runner
takes its "new record" signal from the ledger write.
"""

from __future__ import annotations

from pathlib import Path

from kernel.clock import now_utc

from specify_cli.upgrade.metadata import ProjectMetadata
from specify_cli.upgrade.migrations.m_4_0_0rc5_decision_index_merge_driver import DecisionIndexMergeDriverMigration
from specify_cli.upgrade.runner import MigrationRunner


def _load(project: Path) -> ProjectMetadata:
    metadata = ProjectMetadata.load(project / ".kittify")
    assert metadata is not None
    return metadata


def test_second_run_recording_same_skip_returns_false_and_leaves_metadata_bytes(tmp_path: Path) -> None:
    kittify = tmp_path / ".kittify"
    kittify.mkdir()
    ProjectMetadata(version="4.0.0rc8", initialized_at=now_utc()).save(kittify)
    runner = MigrationRunner(tmp_path)
    migration = DecisionIndexMergeDriverMigration()

    first = runner._record_migration_result(_load(tmp_path), tmp_path, migration, "skipped")
    after_first = (kittify / "metadata.yaml").read_bytes()
    second = runner._record_migration_result(_load(tmp_path), tmp_path, migration, "skipped")

    assert first is True
    assert second is False
    assert (kittify / "metadata.yaml").read_bytes() == after_first
