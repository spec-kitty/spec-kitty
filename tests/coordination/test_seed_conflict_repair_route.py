"""Conflicting reconstruction-seed rows under one ``event_id`` have a named repair.

Two clones (or two releases) could restate the same legacy state differently under
one seed ``event_id``; a merge that kept both rows leaves a committed log the status
write guard refuses (``COORD_STATUS_SURFACE_UNREADABLE``). The refusal names the
command that repairs it. That command keeps the same row whatever the order of the
rows, so two clones that repair independently agree, and the row it keeps is the one
the printed manual steps lead to, so a clone repaired by hand agrees too.

The Mission is built with the real ``agent mission create`` core and ``finalize-tasks``;
the status writes and the repair run the real CLI entry points in a real git repository.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from specify_cli.migration import backfill_runtime_state as b
from tests.coordination.test_status_log_loss_every_surface_8096 import (
    _claimed_mission,
    _commit_log_rows,
    _committed_ids,
    _log,
    _move,
    _quiet_status_fanout,
)
from tests.specify_cli.cli.commands.agent.test_finalize_topology_settlement import DefaultMission, git

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.non_sandbox]
__all__ = ["_quiet_status_fanout"]

_CODE = "COORD_STATUS_SURFACE_UNREADABLE"
_SEED_AT = "2020-01-01T00:00:00+00:00"


def _seed(mission: DefaultMission, *, shell_pid: int, string_actor: bool = False, omit_null_evidence: bool = False) -> dict[str, object]:
    """WP02's claim seed as a release that still copied the claiming process's pid wrote it."""
    row: dict[str, object] = b._claim_carrier(
        slug=mission.slug,
        seed_namespace=mission.slug,
        mission_id=None,
        wp_id="WP02",
        at=_SEED_AT,
        policy_metadata={"agent": "implementer-ivan", "shell_pid": shell_pid, "shell_pid_created_at": "1735689600.0"},
    ).to_dict()
    if string_actor:
        row["actor"] = b.BACKFILL_ACTOR  # the shape written before the structured system actor existed
    if omit_null_evidence:
        assert row.pop("evidence", None) is None  # a writer that left null members out
    return row


def _status_json_after_materialize(mission: DefaultMission) -> str:
    from specify_cli.cli.commands.agent.status import app

    done = CliRunner().invoke(app, ["materialize", "--mission", mission.slug])
    assert done.exit_code == 0, done.output
    return (mission.root_mission_dir / "status.json").read_text(encoding="utf-8")


def _row_the_manual_steps_keep(mission: DefaultMission, other_lines: list[str], seed_lines: list[str]) -> dict[str, object]:
    """Follow the refusal's printed steps (1) to (3) literally, then put the checkout back."""
    log = _log(mission)
    copy = _status_json_after_materialize(mission)  # step 1
    same: list[str] = []
    for line in seed_lines:  # step 2
        log.write_text("\n".join([*other_lines, line]) + "\n", encoding="utf-8")
        if _status_json_after_materialize(mission) == copy:
            same.append(line)
    assert same, "the steps found no row to keep"
    git(mission.root, "checkout", "--", str(mission.root_mission_dir))
    git(mission.root, "clean", "-fdq", "--", str(mission.root_mission_dir))
    kept: dict[str, object] = json.loads(min(same))  # step 3: the smallest line as plain text
    return kept


def _repair(mission: DefaultMission) -> Result:
    from specify_cli.cli.commands.doctor import app

    return CliRunner().invoke(app, ["mission-state", "--fix", "--mission", mission.slug])


def _flat(output: str) -> str:
    return " ".join(output.split())


_PAIRS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "old-string-actor-vs-new": ({"shell_pid": 4242, "string_actor": True}, {"shell_pid": 7777}),
    "one-row-omits-a-null-key": ({"shell_pid": 4242, "omit_null_evidence": True}, {"shell_pid": 7777}),
    "smaller-pid-omits-nothing": ({"shell_pid": 4242}, {"shell_pid": 7777, "omit_null_evidence": True}),
}


@pytest.mark.parametrize("pair", sorted(_PAIRS))
@pytest.mark.parametrize("first", ["ours", "theirs"])
def test_the_refusal_names_a_repair_that_keeps_one_row_and_restores_status_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, pair: str) -> None:
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    ours, theirs = (_seed(mission, **kwargs) for kwargs in _PAIRS[pair])
    seeds = [ours, theirs] if first == "ours" else [theirs, ours]
    live_rows = _log(mission).read_text(encoding="utf-8").splitlines()
    seed_lines = [json.dumps(seed, sort_keys=True) for seed in seeds]
    _commit_log_rows(mission, [*live_rows, *seed_lines])
    committed = set(_committed_ids(mission))
    by_hand = _row_the_manual_steps_keep(mission, live_rows, seed_lines)
    status_before = _status_json_after_materialize(mission)
    git(mission.root, "checkout", "--", str(mission.root_mission_dir))
    git(mission.root, "clean", "-fdq", "--", str(mission.root_mission_dir))

    refused = _move(mission, "blocked")

    assert refused.exit_code != 0, refused.output
    message = _flat(refused.output)
    assert _CODE in message and "Both rows are migration seeds" in message
    command = f"spec-kitty doctor mission-state --fix --mission {mission.slug}"
    assert command in message

    repaired = _repair(mission)

    assert repaired.exit_code == 0, repaired.output
    rows = [json.loads(line) for line in _log(mission).read_text(encoding="utf-8").splitlines()]
    kept = [row for row in rows if row["event_id"] == ours["event_id"]]
    assert len(kept) == 1, "the repair must leave one row for the seed id"
    # The command and the printed manual steps keep the same row, whichever row came first.
    assert kept[0]["policy_metadata"] == by_hand["policy_metadata"] and kept[0]["actor"] == by_hand["actor"]
    dropped = theirs if by_hand == ours else ours
    assert {row["event_id"] for row in rows} == committed, "the repair must not drop any event id"
    quarantine = mission.root / ".kittify" / "mission-state-audit" / "quarantine"
    quarantined = [json.loads(line) for path in quarantine.rglob("status.events.jsonl") for line in path.read_text(encoding="utf-8").splitlines()]
    assert dropped in quarantined, "the dropped row must be kept verbatim in the audit trail"
    assert _status_json_after_materialize(mission) == status_before, "the repair changed what the Mission reduces to"

    git(mission.root, "add", "-A")
    git(mission.root, "commit", "-qm", "repair conflicting seed rows")
    moved = _move(mission, "blocked")

    assert moved.exit_code == 0, moved.output
    assert committed < set(_committed_ids(mission))


def test_conflicting_rows_a_live_actor_wrote_get_no_seed_repair_advice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Which live row is the event cannot be decided by a tool, so no command is offered for it."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    rows = _log(mission).read_text(encoding="utf-8").splitlines()
    forged = json.dumps({**json.loads(rows[-1]), "to_lane": "approved"}, sort_keys=True)
    _commit_log_rows(mission, [*rows, forged])

    refused = _move(mission, "blocked")

    assert refused.exit_code != 0, refused.output
    message = _flat(refused.output)
    assert _CODE in message and "different payload" in message
    assert "migration seeds" not in message and "doctor mission-state" not in message


def test_on_a_coordination_worktree_the_refusal_gives_steps_and_not_a_command_that_cannot_reach_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``doctor mission-state --fix`` repairs the repository root checkout only, so it is not offered here."""
    from specify_cli.coordination.status_surface_guard import committed_events_missing_from_worktree
    from specify_cli.coordination.transaction_errors import BookkeepingStatusSurfaceUnreadable

    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    linked = tmp_path / "linked"
    git(mission.root, "worktree", "add", "-q", "--detach", str(linked))
    log = linked / _log(mission).relative_to(mission.root)
    rows = log.read_text(encoding="utf-8").splitlines()
    seeds = [json.dumps(_seed(mission, shell_pid=pid), sort_keys=True) for pid in (4242, 7777)]
    log.write_text("\n".join([*rows, *seeds]) + "\n", encoding="utf-8")
    git(linked, "commit", "-qam", "merge kept both seed rows")

    with pytest.raises(BookkeepingStatusSurfaceUnreadable) as refused:
        committed_events_missing_from_worktree(linked, log)

    message = str(refused.value)
    assert "Both rows are migration seeds" in message and "By hand" in message
    # The steps are the ones `_row_the_manual_steps_keep` follows.
    assert f"spec-kitty agent status materialize --mission {mission.slug}" in message
    assert "status.json is the same as the copy" in message and "sorts first as plain text" in message
    assert "Run `spec-kitty doctor mission-state" not in message
