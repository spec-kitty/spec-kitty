"""A retained coordination triple proves its late window before the landed ref moves (#7956).

``archive reclaim`` deletes a kept coordination branch only up to the landed-coordination ref
(#4041). #7300 records that ref at the landing tip and advances it only once teardown's late window
proves what came after; a retained triple never reaches teardown, so the merge's own post-landing
birth-cutover commit kept every retained Mission un-reclaimable. These cells pin the read-only proof
that runs instead: the ref moves only when the same proof teardown runs passes, and every other
outcome leaves it at the landing tip without failing the consolidation.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kernel.git import GitCommandError
from specify_cli.consolidation import phase_teardown
from specify_cli.consolidation.run_state import CoordinationTeardownError, _CoordCheckpoint

pytestmark = [pytest.mark.fast]

_BRANCH = "kitty/mission-demo-01M7956A"
_BASE = "b" * 40
_TIP = "c" * 40


def _run(*, checkpoint_ref: str | None = _BRANCH) -> Any:
    return SimpleNamespace(
        main_repo=Path("/repo"),
        coord_checkpoint=_CoordCheckpoint(ref=checkpoint_ref, sha=_BASE) if checkpoint_ref else None,
        lanes_manifest=SimpleNamespace(mission_branch=_BRANCH, target_branch="main"),
    )


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    *,
    base: str | None = _BASE,
    tip: str = _TIP,
    window: tuple[str, ...] | BaseException = ("w" * 40,),
    stranded: list[str] | None = None,
    proof: BaseException | None = None,
    containment: BaseException | None = None,
    cleared: list[object] | None = None,
) -> list[tuple[str, str]]:
    advanced: list[tuple[str, str]] = []

    def fake_window(*_args: Any) -> list[str]:
        if isinstance(window, BaseException):
            raise window
        return list(window)

    def fake_containment(_run: Any) -> None:
        if containment is not None:
            raise containment

    def fake_proof(*_args: Any, **_kwargs: Any) -> None:
        if proof is not None:
            raise proof

    def fail_projection(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a retained triple is never projected or committed")

    monkeypatch.setattr(phase_teardown, "_refuse_unlanded_pre_landing_commits", fake_containment)
    monkeypatch.setattr(phase_teardown, "_clear_landed_coordination_ref", (cleared if cleared is not None else []).append)
    monkeypatch.setattr(phase_teardown, "_late_window_base", lambda _run: base)
    monkeypatch.setattr(phase_teardown, "_resolve_ref_sha", lambda _repo, _ref: tip)
    monkeypatch.setattr(phase_teardown, "_post_checkpoint_commit_shas", fake_window)
    monkeypatch.setattr(phase_teardown, "_unlanded_paths_outside_mission_dir", lambda *_a: list(stranded or []))
    monkeypatch.setattr(phase_teardown, "_assert_window_landed_in_every_mission_dir", fake_proof)
    monkeypatch.setattr(phase_teardown, "_commit_projection_and_carry", fail_projection)
    monkeypatch.setattr(phase_teardown, "_advance_approved_tip", lambda _run, ref, proven: advanced.append((ref, proven)))
    return advanced


@pytest.mark.parametrize("ref", [_BRANCH, f"refs/heads/{_BRANCH}"], ids=["short-name", "full-ref"])
def test_a_proven_window_advances_the_landed_ref_to_the_tip_it_read(monkeypatch: pytest.MonkeyPatch, ref: str) -> None:
    cleared: list[object] = []
    advanced = _patch(monkeypatch, cleared=cleared)

    phase_teardown._prove_retained_coordination_window(_run(checkpoint_ref=ref))

    assert advanced == [(ref, _TIP)]
    assert cleared == []


def test_an_unlanded_pre_landing_change_clears_the_landed_ref_and_skips_the_window(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    cleared: list[object] = []
    run = _run()
    advanced = _patch(monkeypatch, containment=CoordinationTeardownError("tasks/WP01.md [not landed]"), cleared=cleared, window=AssertionError("window not read"))

    phase_teardown._prove_retained_coordination_window(run)

    assert advanced == []
    assert cleared == [run]
    printed = " ".join(capsys.readouterr().out.split())
    assert "before the landing" in printed and "tasks/WP01.md [not landed]" in printed
    assert "archive reclaim" in printed


def test_teardown_containment_clears_the_landed_ref_on_refusal_and_keeps_it_on_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    cleared: list[object] = []
    monkeypatch.setattr(phase_teardown, "_clear_landed_coordination_ref", cleared.append)
    run = _run()

    monkeypatch.setattr(phase_teardown, "_refuse_unlanded_pre_landing_commits", lambda _run: None)
    phase_teardown._refuse_unlanded_pre_landing_commits_clearing_landed_ref(run)
    assert cleared == []

    def refuse(_run: Any) -> None:
        raise CoordinationTeardownError("refused")

    monkeypatch.setattr(phase_teardown, "_refuse_unlanded_pre_landing_commits", refuse)
    with pytest.raises(CoordinationTeardownError, match="refused"):
        phase_teardown._refuse_unlanded_pre_landing_commits_clearing_landed_ref(run)
    assert cleared == [run]


@pytest.mark.parametrize(
    ("run_kwargs", "patch_kwargs"),
    [
        pytest.param({"checkpoint_ref": None}, {}, id="no-checkpoint"),
        pytest.param({"checkpoint_ref": "refs/heads/other"}, {}, id="checkpoint-on-another-ref"),
        pytest.param({}, {"base": None}, id="no-window-base"),
        pytest.param({}, {"tip": ""}, id="tip-unreadable-or-absent"),
        pytest.param({}, {"window": ()}, id="nothing-after-the-landing"),
    ],
)
def test_no_window_to_prove_leaves_the_ref_alone(monkeypatch: pytest.MonkeyPatch, run_kwargs: dict[str, Any], patch_kwargs: dict[str, Any]) -> None:
    advanced = _patch(monkeypatch, **patch_kwargs)

    phase_teardown._prove_retained_coordination_window(_run(**run_kwargs))

    assert advanced == []


@pytest.mark.parametrize(
    ("patch_kwargs", "reason"),
    [
        pytest.param({"stranded": ["docs/[outside].md"]}, "files outside the Mission directory: docs/[outside].md", id="outside-the-mission"),
        pytest.param({"proof": CoordinationTeardownError("event E1 not landed")}, "the late-window proof refused: event E1 not landed", id="proof-refused"),
        pytest.param({"window": GitCommandError(argv=("git", "rev-list"), cwd=Path("/repo"), returncode=128, stderr="boom")}, "rev-list", id="git-error"),
    ],
)
def test_an_unproven_window_keeps_the_landing_tip_and_says_reclaim_will_refuse(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], patch_kwargs: dict[str, Any], reason: str
) -> None:
    advanced = _patch(monkeypatch, **patch_kwargs)

    phase_teardown._prove_retained_coordination_window(_run())

    assert advanced == []
    printed = " ".join(capsys.readouterr().out.split())
    assert reason in printed
    assert "archive reclaim" in printed


def test_a_retained_coordination_mission_runs_the_proof_and_a_torn_down_one_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    proved: list[object] = []
    torn: list[object] = []
    monkeypatch.setattr(phase_teardown, "_is_coord_topology_mission", lambda _run: True)
    monkeypatch.setattr(phase_teardown, "_prove_retained_coordination_window", proved.append)
    monkeypatch.setattr(phase_teardown, "_teardown_coordination_triple", torn.append)

    retained, removed = SimpleNamespace(teardown_coordination=False), SimpleNamespace(teardown_coordination=True)
    # A SimpleNamespace stands in for _MergeRunState: the dispatch reads only ``teardown_coordination``.
    phase_teardown._cleanup_mission_branch_and_coordination(retained)  # type: ignore[arg-type]
    phase_teardown._cleanup_mission_branch_and_coordination(removed)  # type: ignore[arg-type]

    assert proved == [retained]
    assert torn == [removed]
