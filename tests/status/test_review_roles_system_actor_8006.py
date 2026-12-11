"""#8006, #7902: who the implementer of record is when no agent's claim names one.

Crash recovery records its own lane moves with the structured system actor ``recovery``
(``role: system``). Those moves are the tool's, not an agent's (#8006): the implementer of
record stays the agent that claimed the work. When no claim names an agent at all (only a
system claim, or only a placeholder ``user`` claim, #7902), the agent that submits the work
for review is the implementer of record, so an approval can be judged against someone.
"""

from __future__ import annotations

from typing import cast

import pytest

from specify_cli.status.actor import build_system_actor
from specify_cli.status.models import ActorField, Lane, StatusEvent
from specify_cli.status.work_package_lifecycle import ActorClass, classify_actor, is_participant, is_stand_in
from specify_cli.status.review_roles import (
    implementer_identities,
    independent_of_implementers,
    latest_implementer_event,
    profileless_identity_warning,
)

pytestmark = pytest.mark.unit

_SEQ = iter(range(1, 10_000))
RECOVERY = build_system_actor("recovery")
JENNY = {"tool": "claude", "model": None, "profile": "java-jenny", "role": "implementer"}
RENATA = {"tool": "claude", "model": None, "profile": "reviewer-renata", "role": "reviewer"}
USER = {"tool": "user", "model": None, "profile": None, "role": "implementer"}
JENNY_ID = "claude::java-jenny"
RENATA_ID = "claude::reviewer-renata"


def _ev(from_lane: Lane, to_lane: Lane, actor: object, *, force: bool = False, review_ref: str | None = None) -> StatusEvent:
    n = next(_SEQ)
    return StatusEvent(
        event_id=f"01M8{n:022d}",
        mission_slug="recovery-actor-01M8AAAA",
        wp_id="WP01",
        from_lane=from_lane,
        to_lane=to_lane,
        at=f"2026-12-10T09:{n % 60:02d}:00+00:00",
        actor=cast(ActorField, actor),
        force=force,
        execution_mode="worktree",
        review_ref=review_ref,
    )


def _claimed_by(actor: object) -> list[StatusEvent]:
    return [_ev(Lane.PLANNED, Lane.CLAIMED, actor), _ev(Lane.CLAIMED, Lane.IN_PROGRESS, actor)]


@pytest.mark.parametrize(
    ("actor", "expected"),
    [
        (JENNY, ActorClass.PARTICIPANT),
        ("claude:opus:java-jenny", ActorClass.PARTICIPANT),
        (USER, ActorClass.PLACEHOLDER),
        ("implement-command", ActorClass.PLACEHOLDER),
        (RECOVERY, ActorClass.SYSTEM),
        ("migration:verdict_provenance_backfill", ActorClass.MIGRATION_SEED),
        (build_system_actor("migration:runtime_state_backfill"), ActorClass.MIGRATION_SEED),
        (None, ActorClass.UNKNOWN),
        ("  ", ActorClass.UNKNOWN),
        ("recovery", ActorClass.PARTICIPANT),  # a plain string records no role (logs before #6722)
    ],
)
def test_one_classifier_says_what_an_actor_stands_for(actor: object, expected: ActorClass) -> None:
    assert classify_actor(actor) is expected
    assert is_participant(actor) is (expected is ActorClass.PARTICIPANT)
    assert is_stand_in(actor) is (expected not in {ActorClass.PARTICIPANT, ActorClass.UNKNOWN})


def _rejected_by_reviewer() -> list[StatusEvent]:
    """Jenny's work, reviewed by Renata and sent back to ``planned``."""
    return [
        *_claimed_by(JENNY),
        _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, JENNY),
        _ev(Lane.FOR_REVIEW, Lane.IN_REVIEW, RENATA),
        _ev(Lane.IN_REVIEW, Lane.PLANNED, RENATA, review_ref="review-cycle://m/WP01/1"),
    ]


def test_a_recovery_claim_alone_names_no_implementer() -> None:
    events = _claimed_by(RECOVERY)

    assert implementer_identities(events, "WP01") == ()
    assert latest_implementer_event(events, "WP01") is None


def test_a_recovery_claim_after_a_rejection_leaves_the_record_unchanged() -> None:
    events = [*_rejected_by_reviewer(), *_claimed_by(RECOVERY)]

    assert implementer_identities(events, "WP01") == (JENNY_ID,)


def test_a_recovery_hop_of_a_claimed_work_package_adds_no_second_implementer() -> None:
    events = [_ev(Lane.PLANNED, Lane.CLAIMED, JENNY), _ev(Lane.CLAIMED, Lane.IN_PROGRESS, RECOVERY)]

    implementers = implementer_identities(events, "WP01")

    assert implementers == (JENNY_ID,)
    assert independent_of_implementers(implementers, RENATA_ID)


def test_the_implementer_cannot_approve_its_own_work_after_a_recovery() -> None:
    """The self-approval case: recovery re-claims the rejected work package, the implementer resubmits."""
    events = [*_rejected_by_reviewer(), *_claimed_by(RECOVERY), _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, JENNY)]

    implementers = implementer_identities(events, "WP01")

    assert not independent_of_implementers(implementers, JENNY_ID)
    assert independent_of_implementers(implementers, RENATA_ID)


@pytest.mark.parametrize("claimant", [RECOVERY, USER], ids=["recovery-8006", "user-7902"])
def test_the_submitter_is_the_implementer_when_no_claim_names_one(claimant: dict[str, str | None]) -> None:
    """A work package only a system or placeholder actor claimed stays approvable, by someone else."""
    events = [*_claimed_by(claimant), _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, JENNY)]

    implementers = implementer_identities(events, "WP01")

    assert implementers == (JENNY_ID,)
    assert independent_of_implementers(implementers, RENATA_ID)
    assert not independent_of_implementers(implementers, JENNY_ID)


def test_a_reviewer_handing_its_own_rework_in_never_becomes_the_implementer() -> None:
    """A placeholder claim, a review, a rework verdict, then the reviewer itself moves the work in.

    Naming the reviewer as implementer would make the real implementer look independent of it.
    """
    events = [
        *_claimed_by(USER),
        _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, USER),
        _ev(Lane.FOR_REVIEW, Lane.IN_REVIEW, RENATA),
        _ev(Lane.IN_REVIEW, Lane.IN_PROGRESS, RENATA, review_ref="review-cycle://m/WP01/1"),
        _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, RENATA),
    ]

    implementers = implementer_identities(events, "WP01")

    assert implementers == ()
    assert not independent_of_implementers(implementers, JENNY_ID)


def test_a_forced_submission_names_no_implementer() -> None:
    events = [*_claimed_by(USER), _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, JENNY, force=True)]

    assert implementer_identities(events, "WP01") == ()


def test_a_review_handback_names_no_implementer() -> None:
    """With no record, an ``in_review -> for_review`` hop could be the reviewer's own: it names nobody."""
    events = [
        *_claimed_by(USER),
        _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, USER),
        _ev(Lane.FOR_REVIEW, Lane.IN_REVIEW, RENATA),
        _ev(Lane.IN_REVIEW, Lane.FOR_REVIEW, JENNY),
    ]

    assert implementer_identities(events, "WP01") == ()


def test_a_real_claim_still_decides_over_a_later_submitter() -> None:
    """A submission creates the record only when there is none: it never replaces a claim."""
    events = [*_claimed_by(JENNY), _ev(Lane.IN_PROGRESS, Lane.FOR_REVIEW, {**RENATA, "role": "implementer"})]

    assert implementer_identities(events, "WP01")[0] == JENNY_ID


def test_a_system_actor_gets_no_profileless_identity_warning() -> None:
    assert profileless_identity_warning("WP01", RECOVERY) is None
