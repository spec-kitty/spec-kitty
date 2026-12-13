"""#8051: a re-run after a gate-FAIL rollback lands without ``consolidate --abort`` first.

A coordination Mission whose reconciliation gate FAILs is rolled back in full, and the rollback
re-baselines the consolidation record (#6770). The record keeps the coordination anchor of the
failed attempt, because the claim needs it. The next ``spec-kitty consolidate`` finds the record
and runs as a resume. Its late teardown window used to start at that anchor, so it spanned the
rework made between the two attempts and refused ``COORD_LATE_PROJECTION_REFUSED`` over the
Mission's own planning file, after the landing had verified.

Nothing of the failed attempt is left after a full restore, so this run's late window starts
where a first run's does (the windows only: the run keeps a resume's tolerances).

The case drives the REAL CLI in an isolated HOME on a real git repository, with the fixture of
``test_other_mission_status_recovery_7887`` (the printed recovery there clears the record with
``--abort`` before the re-run; this case leaves that step out).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import _BANNER, _git, _Mission, lanes_of, on_target
from tests.integration.test_other_mission_status_recovery_7887 import (
    _CODE,
    _OTHER_EVENTS,
    _approve,
    _blob,
    _checkout_named_in,
    _consolidate,
    _implement,
    _recovery_commands,
    _review,
    _run,
    _setup,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]


@pytest.fixture(autouse=True)
def _wide_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "2000")


def _fail_then_rework(tmp_path: Path) -> tuple[_Mission, Path, str | None]:
    """Gate FAIL and full rollback, then the rework as printed but WITHOUT the ``consolidate --abort`` step."""
    mission = _setup(tmp_path)
    before = _blob(mission, "main", _OTHER_EVENTS)
    _implement(mission, stray={_OTHER_EVENTS: '{"rewritten": true}\n'})
    _review(mission)

    rc, output = _consolidate(mission)
    assert rc != 0 and _CODE in output and "Rebaselined the consolidation record" in output, output[-4000:]
    move_back, implement, undo_cmd, commit, submit, clear, _rerun = _recovery_commands(output, _OTHER_EVENTS)
    assert "--abort" in clear, clear

    _run(mission, move_back, mission.repo, "operator")
    lane_checkout = _checkout_named_in(_run(mission, implement, mission.repo, "alice").stdout)
    _run(mission, undo_cmd, lane_checkout, "alice")
    _run(mission, commit, lane_checkout, "alice")
    _run(mission, submit, mission.repo, "alice")
    _approve(mission)
    return mission, lane_checkout, before


def _assert_landed(mission: _Mission, rc: int, output: str, before: str | None) -> None:
    assert "COORD_LATE_PROJECTION_REFUSED" not in output, output[-4000:]
    assert rc == 0 and _BANNER in output, output[-4000:]
    assert lanes_of(mission) == {"WP01": "done"}
    assert on_target(mission, "src/m1/real.py"), "the approved work must land"
    assert _blob(mission, "main", _OTHER_EVENTS) == before, "the other Mission's status file must be as it was"


def test_rerun_without_abort_lands_after_a_gate_fail_rollback(tmp_path: Path) -> None:
    mission, _lane_checkout, before = _fail_then_rework(tmp_path)

    rc, output = _consolidate(mission)

    _assert_landed(mission, rc, output, before)


def test_rerun_lands_after_a_claim_time_refusal_in_between(tmp_path: Path) -> None:
    """A re-run that refuses at the claim moves nothing, so the run after it is still the first one after the rollback.

    The refused claim re-persists the target tip, which used to hide that the record had been
    re-baselined: the next run then counted from the failed attempt's coordination tip again.
    """
    mission, lane_checkout, before = _fail_then_rework(tmp_path)
    (lane_checkout / "src" / "m1" / "late.py").write_text("Y = 2\n", encoding="utf-8")
    _git(lane_checkout, "add", "--", "src")
    _git(lane_checkout, "commit", "-qm", "a commit after the approval")
    rc, output = _consolidate(mission)
    assert rc != 0 and "LANE_MOVED_AFTER_APPROVAL" in output, output[-4000:]
    _git(lane_checkout, "reset", "-q", "--hard", "HEAD~1")  # the operator drops it: the lane is at its approval stamp again

    rc, output = _consolidate(mission)

    _assert_landed(mission, rc, output, before)
