"""Which landing record ``accept`` treats as its own PR landing (#8219).

``accept`` refuses a Mission whose consolidation is already closed, but a Mission whose
landing was recorded by the PR-merge route (``accept --mode pr --merge-commit`` or
``migrate backfill-merge-commit``) is its own landing and must not be refused. The
``pr_merge_commit`` stamp tells the two apart; a missing or blank stamp is not one.
"""

from __future__ import annotations

from typing import Any

import pytest

from specify_cli.consolidation.baseline import landing_recorded_by_pr_merge

pytestmark = pytest.mark.fast


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"baseline_merge_commit": "a" * 40, "pr_merge_commit": "a" * 40}, True),
        ({"baseline_merge_commit": "a" * 40}, False),
        ({"baseline_merge_commit": "a" * 40, "pr_merge_commit": ""}, False),
        ({"baseline_merge_commit": "a" * 40, "pr_merge_commit": "   "}, False),
        ({"baseline_merge_commit": "a" * 40, "pr_merge_commit": None}, False),
    ],
    ids=["stamped", "no-stamp", "empty-stamp", "blank-stamp", "null-stamp"],
)
def test_only_a_non_blank_pr_merge_stamp_marks_a_pr_landing(meta: dict[str, Any], expected: bool) -> None:
    assert landing_recorded_by_pr_merge(meta) is expected
