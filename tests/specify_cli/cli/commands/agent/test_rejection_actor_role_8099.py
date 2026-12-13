"""#8099: a review rejection records its actor with the role its own ``review_result`` names.

A rejection straight out of ``for_review`` (``move-task --to planned --review-feedback-file``)
recorded ``actor.role == "implementer"`` while the same event's ``review_result`` named that
actor as the reviewer with ``changes_requested``. A forced operator rewind out of ``for_review``
carries no verdict and stays an implementer act (#6955). Drives the real ``move-task`` entry point.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.specify_cli.cli.commands.agent import _rework_loop_harness as h

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


@pytest.mark.parametrize("route", ("for_review_to_planned", "in_review_to_planned"))
def test_a_rejection_records_the_reviewer_role(route: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = h.build_mission(tmp_path, monkeypatch)
    h.drive_to_for_review(m)

    idx = h.reject(m, route, h.REVIEWER)
    event = h.events(m)[idx]

    assert event["review_result"]["verdict"] == "changes_requested"
    assert event["actor"]["role"] == "reviewer", event["actor"]


def test_a_forced_rewind_without_a_verdict_stays_an_implementer_act(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = h.build_mission(tmp_path, monkeypatch)
    h.drive_to_for_review(m)

    result = h.move(m, h.WP, "in_progress", h.IMPLEMENTER, "--force", "--note", "pulling my submission back")

    assert result.exit_code == 0, result.output
    event = [e for e in h.events(m) if e.get("to_lane") == "in_progress" and e.get("from_lane") == "for_review"][-1]
    assert event.get("review_result") is None
    assert event["actor"]["role"] == "implementer", event["actor"]
