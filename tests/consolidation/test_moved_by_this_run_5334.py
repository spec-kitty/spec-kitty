"""#5334: ``rollback.moved_by_this_run`` -- the resume's proof that a target tip is this run's own landing.

It reads the rollback authority's own evidence (the recorded post tip, or an advance-intent chain
based on the expected tip), so a resume never adopts a tip the rollback would not also call ours.
"""

from __future__ import annotations

import pytest

from specify_cli.consolidation.rollback import moved_by_this_run
from specify_cli.consolidation.state import ConsolidationState

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_BASE, _LANDED, _FOREIGN = "a" * 40, "b" * 40, "c" * 40


def _state(**fields: object) -> ConsolidationState:
    return ConsolidationState.from_dict(
        {"mission_id": "01M5334X", "mission_slug": "m", "target_branch": "develop", "wp_order": [], "pre_mutation_refs": {"develop": _BASE}, **fields}
    )


@pytest.mark.parametrize(
    ("fields", "live", "expected"),
    [
        ({"advance_intents": {"develop": [_BASE, _LANDED]}}, _LANDED, True),
        ({"post_mutation_refs": {"develop": _LANDED}}, _LANDED, True),
        ({"advance_intents": {"develop": [_BASE, _LANDED]}}, _FOREIGN, False),
        ({"advance_intents": {"develop": [_FOREIGN, _LANDED]}}, _LANDED, False),
        ({}, _LANDED, False),
        ({"advance_intents": {"develop": [_BASE, _LANDED]}}, _BASE, False),
        ({"advance_intents": {"develop": [_BASE, _LANDED]}}, None, False),
    ],
    ids=["intent-proves-it", "recorded-post-tip", "a-foreign-tip", "a-chain-from-another-base", "no-evidence", "still-at-the-snapshot", "no-tip"],
)
def test_only_the_rollback_authoritys_own_evidence_proves_a_landing(fields: dict[str, object], live: str | None, expected: bool) -> None:
    assert moved_by_this_run(_state(**fields), "develop", live) is expected


def test_a_branch_the_record_does_not_snapshot_is_never_this_runs() -> None:
    assert moved_by_this_run(_state(advance_intents={"main": [_BASE, _LANDED]}), "main", _LANDED) is False
