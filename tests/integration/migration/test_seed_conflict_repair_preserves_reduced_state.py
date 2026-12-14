"""``doctor mission-state --fix`` keeps one row per conflicting seed id without changing the Mission's state.

A reconstruction seed's ``event_id`` is derived from its Mission, work package and
field, so two clones (or two releases) can write different rows under one id, and a
merge can keep both. The repair leaves one row for the id. Two things must hold:

* what the Mission reduces to (the lane and every other reduced slot) is the same
  before and after the repair;
* the row kept is the same whatever the order of the rows, so two clones that
  repair independently end with the same row.

Where no single row can satisfy both, the repair reports the id and writes nothing.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from specify_cli.migration.mission_state import repair_repo
from specify_cli.status import materialize_snapshot, materialize_to_json

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SLUG = "042-demo"
_MISSION_ID = "01JM1SS10NV0D00000000000AA"
_SEED_ID = "7SZJ4PZBVXFXQ9BPFN6QJH0HBJ"
_LIVE_ID = "01AAAAAAAAAAAAAAAAAAAAAAA1"
_SYSTEM = {"model": None, "profile": None, "role": "system", "tool": "migration:backfill_runtime_state"}
_EARLY = "2026-01-01T00:00:00+00:00"
_LATE = "2026-01-02T00:00:00+00:00"

Row = dict[str, Any]


def _lane(event_id: str, to_lane: str, at: str, *, actor: object = "tester", **extra: object) -> Row:
    row: Row = {
        "actor": actor,
        "at": at,
        "event_id": event_id,
        "evidence": None,
        "execution_mode": "worktree",
        "force": False,
        "from_lane": "planned",
        "mission_id": _MISSION_ID,
        "mission_slug": _SLUG,
        "reason": None,
        "review_ref": None,
        "to_lane": to_lane,
        "wp_id": "WP01",
    }
    row.update(extra)
    return row


def _annotation(at: str, delta: dict[str, object]) -> Row:
    return {"actor": _SYSTEM, "at": at, "delta": delta, "event_id": _SEED_ID, "kind": "annotation", "wp_id": "WP01"}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _repo(root: Path, rows: list[Row]) -> Path:
    """A committed repository whose one Mission's event log holds *rows*; returns the Mission directory."""
    mission = root / "kitty-specs" / _SLUG
    (mission / "tasks").mkdir(parents=True)
    meta = {
        "mission_id": _MISSION_ID,
        "mission_slug": _SLUG,
        "slug": _SLUG,
        "mission_type": "software-dev",
        "friendly_name": "Demo",
        "created_at": _EARLY,
        "target_branch": "main",
        "mission_number": None,
    }
    (mission / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (mission / "tasks" / "WP01-demo.md").write_text("---\nwork_package_id: WP01\ntitle: Demo\n---\n\n# WP01\n", encoding="utf-8")
    (mission / "status.events.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    _git(root.parent, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "seed-test@spec-kitty.test")
    _git(root, "config", "user.name", "seed test")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "baseline")
    return mission


def _reduced(mission: Path) -> str:
    return str(materialize_to_json(materialize_snapshot(mission)))


def _log_rows(mission: Path) -> list[Row]:
    return [json.loads(line) for line in (mission / "status.events.jsonl").read_text(encoding="utf-8").splitlines()]


def _claim_seeds_with_different_pids() -> list[Row]:
    return [
        _lane(_SEED_ID, "claimed", _LATE, actor=_SYSTEM, policy_metadata={"agent": "x", "shell_pid": 7}),
        _lane(_SEED_ID, "claimed", _LATE, actor=_SYSTEM, policy_metadata={"agent": "x", "shell_pid": 9}),
    ]


def _claim_seeds_one_omitting_a_null_key() -> list[Row]:
    first, second = _claim_seeds_with_different_pids()
    del first["evidence"]  # an older writer left null members out
    return [first, second]


def _lane_seeds_to_different_lanes() -> list[Row]:
    return [
        _lane(_SEED_ID, "claimed", _LATE, actor=_SYSTEM, policy_metadata={"agent": "x"}),
        _lane(_SEED_ID, "done", _EARLY, actor=_SYSTEM, policy_metadata={"agent": "x"}),
    ]


def _old_string_actor_seed_against_a_new_one() -> list[Row]:
    return [
        _lane(_SEED_ID, "claimed", _LATE, actor="migration:backfill_runtime_state", policy_metadata={"agent": "x", "shell_pid": 7}),
        _lane(_SEED_ID, "claimed", _LATE, actor=_SYSTEM, policy_metadata={"agent": "x"}),
    ]


def _annotation_seeds_with_different_assignees() -> list[Row]:
    return [_annotation(_EARLY, {"assignee": "amy"}), _annotation(_LATE, {"assignee": "zed"})]


_REPAIRABLE = {
    "claim-seeds-different-pids": (_claim_seeds_with_different_pids, []),
    "claim-seeds-one-omits-null-key": (_claim_seeds_one_omitting_a_null_key, []),
    "lane-seeds-different-lanes": (_lane_seeds_to_different_lanes, []),
    "old-string-actor-seed-vs-new": (_old_string_actor_seed_against_a_new_one, []),
    "annotation-seeds-different-assignees": (_annotation_seeds_with_different_assignees, [_lane(_LIVE_ID, "claimed", _LATE)]),
}


@pytest.mark.parametrize("case", sorted(_REPAIRABLE))
def test_the_repair_changes_no_reduced_slot_and_keeps_the_same_row_in_either_order(tmp_path: Path, case: str) -> None:
    seeds, live = _REPAIRABLE[case][0](), _REPAIRABLE[case][1]
    kept: list[Row] = []
    reduced: list[str] = []
    for name, ordered in (("ab", seeds), ("ba", seeds[::-1])):
        mission = _repo(tmp_path / name, [*live, *ordered])
        before = _reduced(mission)

        report = repair_repo(tmp_path / name, mission=_SLUG)

        result = next(m for m in report.missions if m.mission_slug == _SLUG)
        assert result.validation_errors == [], result.validation_errors
        assert _reduced(mission) == before, "the repair changed what the Mission reduces to"
        survivors = [row for row in _log_rows(mission) if row["event_id"] == _SEED_ID]
        assert len(survivors) == 1, "the repair must leave one row for the seed id"
        kept.extend(survivors)
        reduced.append(before)

    assert kept[0] == kept[1], "two clones with the rows in a different order must keep the same row"
    assert reduced[0] == reduced[1]


def _same_time_annotations() -> list[Row]:
    """Both rows write ``assignee`` at one time: the reducer applies them in file order."""
    return [_annotation(_LATE, {"assignee": "amy"}), _annotation(_LATE, {"assignee": "zed"})]


def _annotations_that_each_add_a_slot() -> list[Row]:
    """The reducer uses both rows: each writes a slot the other does not."""
    return [_annotation(_EARLY, {"assignee": "amy"}), _annotation(_LATE, {"tracker_refs": ["#1"]})]


@pytest.mark.parametrize(
    ("seeds", "reason"),
    [
        (_same_time_annotations, "depends on the order of these rows"),
        (_annotations_that_each_add_a_slot, "no single row"),
    ],
    ids=["order-dependent", "both-rows-used"],
)
@pytest.mark.parametrize("reverse", [False, True], ids=["ab", "ba"])
def test_when_no_row_preserves_the_state_the_repair_reports_the_id_and_writes_nothing(tmp_path: Path, seeds: Any, reason: str, reverse: bool) -> None:
    rows = seeds()[::-1] if reverse else seeds()
    mission = _repo(tmp_path / "repo", [_lane(_LIVE_ID, "claimed", _LATE), *rows])
    log_before = (mission / "status.events.jsonl").read_bytes()

    report = repair_repo(tmp_path / "repo", mission=_SLUG)

    result = next(m for m in report.missions if m.mission_slug == _SLUG)
    assert result.status == "error"
    message = " ".join(result.validation_errors)
    assert _SEED_ID in message and reason in message
    assert (mission / "status.events.jsonl").read_bytes() == log_before


def test_conflicting_rows_a_live_actor_wrote_are_not_treated_as_seeds(tmp_path: Path) -> None:
    """A live row is an event someone recorded; the first occurrence stays, as before this repair existed."""
    first, second = _lane(_LIVE_ID, "claimed", _LATE), _lane(_LIVE_ID, "approved", _LATE)
    mission = _repo(tmp_path / "repo", [first, second])
    before = _reduced(mission)

    report = repair_repo(tmp_path / "repo", mission=_SLUG)

    result = next(m for m in report.missions if m.mission_slug == _SLUG)
    assert result.validation_errors == []
    assert [row["to_lane"] for row in _log_rows(mission)] == ["claimed"]
    assert _reduced(mission) == before


def test_a_refused_seed_id_leaves_the_mission_directory_as_the_run_found_it(tmp_path: Path) -> None:
    """``meta.json`` needs a repair too; the refusal must not leave it half done in the way of the next run."""
    repo = tmp_path / "repo"
    mission = _repo(repo, [_lane(_LIVE_ID, "claimed", _LATE), *_same_time_annotations()])
    meta_path = mission / "meta.json"
    meta_path.write_text(json.dumps({**json.loads(meta_path.read_text(encoding="utf-8")), "feature_slug": _SLUG}, indent=2) + "\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-a", "-m", "a meta.json the repair would rewrite")
    meta_before = meta_path.read_bytes()

    first = next(m for m in repair_repo(repo, mission=_SLUG).missions if m.mission_slug == _SLUG)

    assert first.status == "error" and _SEED_ID in " ".join(first.validation_errors)
    assert meta_path.read_bytes() == meta_before
    assert first.file_changes == [] and first.meta_actions == []
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "kitty-specs"], cwd=repo, check=True, capture_output=True, text=True).stdout
    assert dirty == ""
    # The audit manifest of the refused run is committed, as the command asks; then the
    # repair runs again and is not stopped by anything the first run left behind.
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "audit record")
    second = next(m for m in repair_repo(repo, mission=_SLUG).missions if m.mission_slug == _SLUG)
    assert second.status == "error" and _SEED_ID in " ".join(second.validation_errors)


def test_the_dropped_rows_are_quarantined_before_the_log_loses_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run that stops at the log write has already written the quarantine copy."""
    from specify_cli.migration import mission_state

    repo = tmp_path / "repo"
    mission = _repo(repo, _claim_seeds_with_different_pids())
    log_before = (mission / "status.events.jsonl").read_bytes()

    def _stop(*_args: object, **_kwargs: object) -> bool:
        raise OSError("stopped before the log was replaced")

    monkeypatch.setattr(mission_state, "_repair_events_phase", _stop)
    repair_repo(repo, mission=_SLUG)

    assert (mission / "status.events.jsonl").read_bytes() == log_before
    copies = repo.glob(".kittify/mission-state-audit/quarantine/*/*/status.events.jsonl")
    quarantined = [json.loads(line) for path in copies for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(quarantined) == 1 and quarantined[0]["event_id"] == _SEED_ID
