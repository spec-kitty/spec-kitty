"""Display tests for the ``in_review`` lane.

``in_review`` is a logical lane that displays in the "In Progress" column;
the board has no separate "In Review" column. These tests check the state
object's display category and that the set of display lanes is the nine
this module expects.
"""

from __future__ import annotations

import pytest

from specify_cli.status.models import NON_DISPLAY_LANES, Lane
from specify_cli.status.wp_state import (
    InProgressState,
    InReviewState,
    wp_state_for,
)
from specify_cli.status.transition_context import TransitionContext


pytestmark = [pytest.mark.unit, pytest.mark.fast]

class TestInReviewDisplayCategory:
    """Layer 1: State-pattern display_category returns 'In Progress'."""

    def test_in_review_state_display_category_is_in_progress(self):
        state = InReviewState()
        assert state.display_category() == "In Progress"

    def test_in_review_state_display_matches_in_progress_state(self):
        """InReviewState and InProgressState share the same display category."""
        assert InReviewState().display_category() == InProgressState().display_category()

    def test_factory_produces_correct_display_category(self):
        state = wp_state_for("in_review")
        assert state.display_category() == "In Progress"

    def test_in_review_is_not_terminal(self):
        """in_review is a transient review state, never terminal."""
        state = InReviewState()
        assert state.is_terminal is False

    def test_in_review_is_not_blocked(self):
        state = InReviewState()
        assert state.is_blocked is False

    def test_in_review_progress_bucket_is_review(self):
        """Even though display folds into In Progress, the progress bucket
        is 'review' for analytics/reporting purposes."""
        state = InReviewState()
        assert state.progress_bucket() == "review"


class TestDisplayLanes:
    """The display lanes are the nine board lanes."""

    def test_all_nine_lanes_accounted_for(self):
        """Every display Lane enum value has a slot in the by_lane grouping dict.

        'genesis' and 'uninitialized' are non-display lanes; neither is ever
        a board column, so both are excluded from the grouping dict by design
        (NON_DISPLAY_LANES).
        """
        expected_lanes = {lane.value for lane in Lane if lane not in NON_DISPLAY_LANES}
        grouping_lanes = {
            "planned",
            "claimed",
            "in_progress",
            "in_review",
            "for_review",
            "approved",
            "done",
            "blocked",
            "canceled",
        }
        assert expected_lanes == grouping_lanes
