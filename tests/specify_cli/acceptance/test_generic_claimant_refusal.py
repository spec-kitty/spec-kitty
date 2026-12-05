"""The missing-implementer refusal says when a placeholder actor made the claim (#5781 m1).

A claim by a generic actor (``GENERIC_IMPLEMENTATION_ACTORS``, e.g. ``user``) records no
implementer of record, so the strict accept gate refuses. The refusal names that placeholder
and the remedy (claim under a real agent name) instead of reading as "never claimed".
"""

from __future__ import annotations

import pytest

from specify_cli.acceptance.summary_core import missing_implementer_issue
from specify_cli.status.models import Lane, StatusEvent
from specify_cli.status.review_roles import generic_implementation_claimants

pytestmark = pytest.mark.fast


def _event(n: int, wp_id: str, from_lane: str, to_lane: str, actor: object) -> StatusEvent:
    return StatusEvent(
        event_id=f"01HXYZ{n:020d}",
        mission_slug="m",
        wp_id=wp_id,
        from_lane=Lane(from_lane),
        to_lane=Lane(to_lane),
        at=f"2026-11-20T00:00:{n:02d}+00:00",
        actor=actor,
        force=False,
        execution_mode="worktree",
    )


def test_a_generic_claim_is_named_with_its_remedy() -> None:
    issue = missing_implementer_issue("WP01", "approved", None, mission="m", generic_claimant="user")

    assert issue is not None
    assert "placeholder actor 'user'" in issue
    assert "--actor <name>" in issue and "--agent <name>" in issue


def test_without_a_generic_claim_the_refusal_does_not_mention_one() -> None:
    issue = missing_implementer_issue("WP01", "approved", None, mission="m")

    assert issue is not None
    assert "placeholder" not in issue


def test_an_implementer_of_record_still_clears_the_refusal() -> None:
    assert missing_implementer_issue("WP01", "approved", "claude", mission="m", generic_claimant="user") is None


def test_generic_claimants_records_only_placeholder_claims() -> None:
    transitions = [
        _event(1, "WP01", "planned", "claimed", "user"),
        _event(2, "WP02", "planned", "claimed", "claude"),
        _event(3, "WP03", "in_review", "approved", "user"),
    ]

    assert generic_implementation_claimants(transitions) == {"WP01": "user"}
