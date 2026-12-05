"""The planning-branch predicates and refusal wording (#7980, ADR 2026-11-06-3 Amendment 2026-12-03)."""

from __future__ import annotations

from pathlib import Path

import pytest

import mission_runtime
from mission_runtime import (
    PlanningCheckoutMissing,
    PlanningWriteRefUnavailable,
    explicit_planning_rule_applies,
    planning_checkout_missing_message,
)
from mission_runtime import resolution
from specify_cli.core.paths import MissionMetaReadError

pytestmark = [pytest.mark.fast]

_EXPLICIT = {"topology_source": "explicit", "topology": "lanes_with_coord", "target_branch": "mission/example"}


@pytest.mark.parametrize(
    ("source", "topology", "target", "landed", "expected"),
    [
        ("explicit", "lanes_with_coord", "mission/example", False, True),
        ("explicit", "lanes_with_coord", "mission/example", True, False),
        ("explicit", "coord", "mission/example", False, False),
        ("explicit", "lanes", "mission/example", False, False),
        ("explicit", "single_branch", "mission/example", False, False),
        (None, "lanes_with_coord", "mission/example", False, False),
        ("default", "lanes_with_coord", "mission/example", False, False),
        ("explicit", "lanes_with_coord", "", False, False),
        ("explicit", "lanes_with_coord", "   ", False, False),
        ("explicit", "lanes_with_coord", None, False, False),
    ],
    ids=["covered", "landed", "coord", "lanes", "single-branch", "legacy", "default", "empty", "blank", "no-target"],
)
def test_explicit_planning_rule(source: object, topology: object, target: object, landed: bool, expected: bool) -> None:
    assert explicit_planning_rule_applies(source, topology, target, landed) is expected


def test_message_orders_the_remedy() -> None:
    message = planning_checkout_missing_message("example-01ABCDEF", "mission/example", remote="origin", stale_copy=Path("/r/kitty-specs/x"))
    assert message.startswith("PLANNING_CHECKOUT_MISSING: the planning branch mission/example (the target branch) of Mission 'example-01ABCDEF'")
    assert "exists only as origin/mission/example;" in message
    stale = message.index("move the stale, untracked copy /r/kitty-specs/x")
    branch = message.index("git branch mission/example origin/mission/example")
    switch = message.index("git switch mission/example")
    assert stale < branch < switch
    # The refusal the planning lane raises for a covered Mission carries the same wording.
    exc = PlanningCheckoutMissing.for_explicit_target("example-01ABCDEF", "mission/example")
    assert exc.error_code == "PLANNING_CHECKOUT_MISSING"
    assert "git switch mission/example" in str(exc) and "coordination worktree" not in str(exc)


def test_message_states_a_failed_confirmation() -> None:
    message = planning_checkout_missing_message("m", "mission/example", reason="the planning branch carries no meta.json that confirms this Mission")
    assert "carries no meta.json that confirms this Mission" in message
    assert "is not checked out anywhere" not in message


def test_planning_checkout_missing_default_wording_is_unchanged() -> None:
    exc = PlanningCheckoutMissing("m-01ABCDEF", "kitty/mission-m-01ABCDEF", coordinated=False)
    assert str(exc) == (
        "PLANNING_CHECKOUT_MISSING: the Mission branch kitty/mission-m-01ABCDEF of Mission 'm-01ABCDEF' is not checked out anywhere; "
        "its planning work is written there until it lands. Its planning work is done in the repository root checkout: "
        "run `git switch kitty/mission-m-01ABCDEF` there, then retry."
    )


class _CodeTaggedMetaError(MissionMetaReadError):
    error_code = "PLANNING_CHECKOUT_MISSING"

    def __init__(self) -> None:
        super().__init__(Path("meta.json"), RuntimeError("unheld"))
        self.branch = "mission/held-elsewhere"
        self.remote = "origin"


def _patch_meta(monkeypatch: pytest.MonkeyPatch, result: object) -> None:
    def _read(*_args: object, **_kwargs: object) -> object:
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(resolution, "_primary_meta_strict", _read)
    monkeypatch.setattr(resolution, "resolve_single_branch_write_ref", lambda *_a, **_k: "mission/example")


def test_planning_write_ref_translates_the_explicit_refusal(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_meta(monkeypatch, _CodeTaggedMetaError())
    with pytest.raises(PlanningCheckoutMissing) as caught:
        mission_runtime.planning_write_ref(tmp_path, "example-01ABCDEF", "mission/example")
    assert str(caught.value).startswith("PLANNING_CHECKOUT_MISSING: the planning branch mission/held-elsewhere (the target branch)")
    assert caught.value.mission_branch == "mission/held-elsewhere"
    assert caught.value.remote == "origin"


def test_planning_write_ref_keeps_a_plain_unreadable_meta_unavailable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_meta(monkeypatch, MissionMetaReadError(Path("meta.json"), ValueError("bad json")))
    with pytest.raises(PlanningWriteRefUnavailable):
        mission_runtime.planning_write_ref(tmp_path, "example-01ABCDEF", "mission/example")


def test_planning_write_ref_marks_a_covered_explicit_mission_as_following_its_holder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_meta(monkeypatch, (dict(_EXPLICIT), False))
    ref = mission_runtime.planning_write_ref(tmp_path, "example-01ABCDEF", "mission/example")
    assert ref.follows_holder is True
    assert ref.on_mission_branch is False
    assert ref.branch == "mission/example"


def test_planning_write_ref_of_a_landed_explicit_mission_does_not_follow_a_holder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_meta(monkeypatch, (dict(_EXPLICIT), True))
    assert mission_runtime.planning_write_ref(tmp_path, "example-01ABCDEF", "mission/example").follows_holder is False
