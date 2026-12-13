"""Seed rows are the same in every clone of one Mission.

A seed row's ``event_id`` is derived from the Mission, the work package and the
field, so it is the same in every clone. The event-log merge
(``status.event_log_merge.merge_event_payloads``) refuses two rows that share an
id over different payloads, and so does the status write guard. The backfill used
to copy the claiming process's ``shell_pid`` / ``shell_pid_created_at`` from each
clone's WP frontmatter into the claim seed, and to derive every seed's ``at`` from
``shell_pid_created_at`` when the work package had no lane history. Two clones
that had each claimed the work package then wrote rows that could not be merged.

These tests build the two clones as two directories that differ only in those two
frontmatter fields. They do not cover clones whose ``agent`` or earliest lane event
differ: those still write different rows, and the repair route exists for them
(``tests/coordination/test_seed_conflict_repair_route.py``).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from specify_cli.migration import backfill_runtime_state as b
from specify_cli.status import materialize_snapshot
from specify_cli.status.event_log_merge import EventLogMergeError, merge_event_log_texts
from tests.unit.migration._backfill_fixture import MISSION_ID, build_mission

pytestmark = [pytest.mark.fast]

_CREATED_AT = "2026-01-01T00:00:00+00:00"


def _log(feature_dir: Path) -> str:
    return (feature_dir / "status.events.jsonl").read_text(encoding="utf-8")


def _seed_rows(feature_dir: Path) -> list[dict[str, object]]:
    rows = [json.loads(line) for line in _log(feature_dir).splitlines() if line.strip()]
    return [row for row in rows if isinstance(row.get("actor"), dict) and row["actor"].get("tool") == b.BACKFILL_ACTOR]


def _two_clones(tmp_path: Path, **kwargs: object) -> tuple[Path, Path]:
    """Two checkouts of one Mission whose WP01 was claimed by a different local process in each."""
    clone_a = build_mission(tmp_path / "a", shell_pid=4242, shell_pid_created_at="1735689600.0", **kwargs)  # type: ignore[arg-type]
    clone_b = build_mission(tmp_path / "b", shell_pid=7777, shell_pid_created_at="1735700000.0", **kwargs)  # type: ignore[arg-type]
    return clone_a, clone_b


@pytest.mark.parametrize("with_transitions", [True, False], ids=["with-lane-history", "no-lane-history"])
def test_two_clones_with_different_local_claims_write_identical_seed_rows(tmp_path: Path, with_transitions: bool) -> None:
    clone_a, clone_b = _two_clones(tmp_path, with_transitions=with_transitions, meta_created_at=_CREATED_AT)

    assert b.backfill_runtime_state(clone_a).seeded_count > 0
    assert b.backfill_runtime_state(clone_b).seeded_count > 0

    assert _seed_rows(clone_a) == _seed_rows(clone_b)
    assert _log(clone_a) == _log(clone_b)
    # The merge that refused before ("Conflicting payloads found for event_id") now unions the two logs.
    assert merge_event_log_texts(_log(clone_a), _log(clone_b)) == merge_event_log_texts(_log(clone_a))
    assert b.verify_backfill(clone_a).ok and b.verify_backfill(clone_b).ok


def test_the_claim_seed_carries_the_agent_and_no_process_identity(tmp_path: Path) -> None:
    feature_dir = build_mission(tmp_path)

    b.backfill_runtime_state(feature_dir)

    claim_id = b._seed_id(MISSION_ID, "WP01", "claim")
    (claim,) = [row for row in _seed_rows(feature_dir) if row["event_id"] == claim_id]
    assert claim["policy_metadata"] == {"agent": "claude:opus:pedro"}
    snapshot = materialize_snapshot(feature_dir).work_packages["WP01"]
    assert snapshot["agent"] == "claude:opus:pedro"
    assert snapshot.get("shell_pid") is None and snapshot.get("shell_pid_created_at") is None


def test_a_work_package_with_only_a_process_identity_is_not_seeded_and_still_verifies(tmp_path: Path) -> None:
    """Nothing clone-independent to record: no seed row, and verify does not demand one."""
    feature_dir = build_mission(
        tmp_path,
        with_claim=False,
        with_review=False,
        with_subtasks=False,
        assignee="",
        tracker_refs=(),
        meta_created_at=_CREATED_AT,
    )
    wp_file = feature_dir / "tasks" / "WP01-demo.md"
    wp_file.write_text(
        wp_file.read_text(encoding="utf-8").replace("assignee: \n", 'shell_pid: 4242\nshell_pid_created_at: "1735689600.0"\n'),
        encoding="utf-8",
    )
    assert b.read_legacy_runtime(feature_dir)["WP01"].shell_pid == 4242
    before = _log(feature_dir)

    assert b.backfill_runtime_state(feature_dir).seeded_count == 0

    assert _log(feature_dir) == before
    assert b.verify_backfill(feature_dir).ok is True


def test_without_a_mission_creation_time_the_claim_is_still_seeded(tmp_path: Path) -> None:
    """``meta.json`` without ``created_at``: the process start time anchors the seeds, so no state is dropped."""
    feature_dir = build_mission(tmp_path, with_transitions=False, shell_pid_created_at="1735689600.0")

    assert b.backfill_runtime_state(feature_dir).seeded_count > 0

    assert {row["at"] for row in _seed_rows(feature_dir)} == {"2025-01-01T00:00:00+00:00"}
    assert materialize_snapshot(feature_dir).work_packages["WP01"]["agent"] == "claude:opus:pedro"


# --- Rows an earlier release wrote -----------------------------------------------


def _write_host_slot_claim(feature_dir: Path, *, shell_pid: int, at: str | None = None, actor: object | None = None) -> None:
    """Rewrite the claim seed as the earlier contract wrote it: with the claiming process's two slots."""
    claim_id = b._seed_id(MISSION_ID, "WP01", "claim")
    rows = [json.loads(line) for line in _log(feature_dir).splitlines() if line.strip()]
    for row in rows:
        if row["event_id"] == claim_id:
            row["policy_metadata"] = {**row["policy_metadata"], "shell_pid": shell_pid, "shell_pid_created_at": "1735689600.0"}
            if at is not None:
                row["at"] = at
            if actor is not None:
                row["actor"] = actor
    (feature_dir / "status.events.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


@pytest.mark.parametrize("actor", [None, b.BACKFILL_ACTOR], ids=["structured-actor", "string-actor"])
def test_a_claim_seed_another_clone_wrote_with_its_own_process_identity_verifies(tmp_path: Path, actor: object | None) -> None:
    """The stored row holds another clone's pid (not this checkout's 44821) and an older ``at``: still sound."""
    feature_dir = build_mission(tmp_path)
    b.backfill_runtime_state(feature_dir)
    _write_host_slot_claim(feature_dir, shell_pid=7777, at="2025-06-01T00:00:00+00:00", actor=actor)

    result = b.verify_backfill(feature_dir)

    assert result.ok is True, result.mismatches
    assert b.backfill_runtime_state(feature_dir).seeded_count == 0, "an already-seeded Mission is not seeded again"


def test_a_changed_agent_in_such_a_row_is_still_a_mismatch(tmp_path: Path) -> None:
    feature_dir = build_mission(tmp_path)
    b.backfill_runtime_state(feature_dir)
    _write_host_slot_claim(feature_dir, shell_pid=7777)
    claim_id = b._seed_id(MISSION_ID, "WP01", "claim")
    rows = [json.loads(line) for line in _log(feature_dir).splitlines()]
    for row in rows:
        if row["event_id"] == claim_id:
            row["policy_metadata"]["agent"] = "someone-else"
    (feature_dir / "status.events.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")

    result = b.verify_backfill(feature_dir)

    assert result.ok is False
    assert any("claim mismatch" in mismatch for mismatch in result.mismatches)


def test_two_rows_of_the_earlier_contract_still_cannot_be_merged(tmp_path: Path) -> None:
    """The negative case the repair route exists for: rows already written with different pids."""
    clone_a, clone_b = _two_clones(tmp_path)
    for clone, pid in ((clone_a, 4242), (clone_b, 7777)):
        b.backfill_runtime_state(clone)
        _write_host_slot_claim(clone, shell_pid=pid)

    with pytest.raises(EventLogMergeError, match="Conflicting payloads"):
        merge_event_log_texts(_log(clone_a), _log(clone_b))
