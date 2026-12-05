"""The planning-branch predicates and refusal wording (#7980, ADR 2026-11-06-3 Amendment 2026-12-03)."""

from __future__ import annotations

from pathlib import Path

import pytest

import mission_runtime
from mission_runtime import (
    PlanningCheckoutMissing,
    PlanningWriteRefUnavailable,
    explicit_planning_rule_applies,
    planning_branch_of,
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


def test_planning_branch_of_an_explicit_mission_is_its_target() -> None:
    assert planning_branch_of({**_EXPLICIT, "target_branch": " mission/example "}, landed=False) == "mission/example"


def test_planning_branch_of_a_default_mission_is_its_mission_branch() -> None:
    meta = {"topology_source": "default", "mission_branch": "kitty/mission-x-01ABCDEF", "target_branch": "main"}
    assert planning_branch_of(meta, landed=False) == "kitty/mission-x-01ABCDEF"


@pytest.mark.parametrize(
    "meta",
    [
        {**_EXPLICIT, "topology": "coord"},
        {"topology": "lanes_with_coord", "target_branch": "x"},
        {"topology_source": "default", "target_branch": "main"},
    ],
    ids=["explicit-coord", "legacy", "default-without-branch"],
)
def test_planning_branch_of_uncovered_missions_is_none(meta: dict[str, object]) -> None:
    assert planning_branch_of(meta, landed=False) is None


def test_planning_branch_of_a_landed_mission_is_none() -> None:
    assert planning_branch_of(_EXPLICIT, landed=True) is None


def test_message_orders_the_remedy() -> None:
    message = planning_checkout_missing_message("example-01ABCDEF", "mission/example", explicit_target=True, remote="origin", stale_copy=Path("/r/kitty-specs/x"))
    assert message.startswith("PLANNING_CHECKOUT_MISSING: the planning branch mission/example (the target branch) of Mission 'example-01ABCDEF'")
    assert "exists only as origin/mission/example;" in message
    stale = message.index("move the stale, untracked copy /r/kitty-specs/x")
    branch = message.index("git branch mission/example origin/mission/example")
    switch = message.index("git switch mission/example")
    assert stale < branch < switch


def test_message_states_a_failed_confirmation() -> None:
    message = planning_checkout_missing_message(
        "m", "mission/example", explicit_target=True, reason="the planning branch carries no meta.json that confirms this Mission"
    )
    assert "carries no meta.json that confirms this Mission" in message
    assert "is not checked out anywhere" not in message


def test_planning_checkout_missing_explicit_wording() -> None:
    exc = PlanningCheckoutMissing("example-01ABCDEF", "mission/example", explicit_target=True)
    assert exc.error_code == "PLANNING_CHECKOUT_MISSING"
    assert exc.explicit_target is True
    assert "git switch mission/example" in str(exc)
    assert "coordination worktree" not in str(exc)


def test_planning_checkout_missing_default_wording_is_unchanged() -> None:
    exc = PlanningCheckoutMissing("m-01ABCDEF", "kitty/mission-m-01ABCDEF", coordinated=False)
    assert str(exc) == (
        "PLANNING_CHECKOUT_MISSING: the Mission branch kitty/mission-m-01ABCDEF of Mission 'm-01ABCDEF' is not checked out anywhere; "
        "its planning work is written there until it lands. Its planning work is done in the repository root checkout: "
        "run `git switch kitty/mission-m-01ABCDEF` there, then retry."
    )
    assert exc.explicit_target is False


class _CodeTaggedMetaError(MissionMetaReadError):
    error_code = "PLANNING_CHECKOUT_MISSING"

    def __init__(self) -> None:
        super().__init__(Path("meta.json"), RuntimeError("unheld"))
        self.verdict = type("V", (), {"branch": "mission/example", "remote": "origin"})()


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
    assert caught.value.explicit_target is True
    assert caught.value.mission_branch == "mission/example"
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
