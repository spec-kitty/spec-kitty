"""Unit cells for the #7300 containment (#7935): which pre-landing commits are foreign, and what they lost."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from specify_cli.consolidation import phase_gate
from specify_cli.consolidation.pre_landing_window import (
    _own_commits_of,
    foreign_pre_landing_commits,
    unlanded_pre_landing_changes,
)
from specify_cli.consolidation.run_state import _CoordCheckpoint
from specify_cli.consolidation.state import ConsolidationState

pytestmark = [pytest.mark.git_repo, pytest.mark.fast]

_SLUG = "demo-01M7935U"
_DIR = f"kitty-specs/{_SLUG}/"
_COORD = "kitty/mission-demo-01M7935U"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str | None], message: str) -> str:
    for rel, content in files.items():
        path = repo / rel
        if content is None:
            _git(repo, "rm", "-q", rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


def _event(event_id: str) -> str:
    return json.dumps({"event_id": event_id, "wp_id": "WP01", "to_lane": "claimed"}, sort_keys=True) + "\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "commit.gpgsign", "false")
    _commit(
        root,
        {
            f"{_DIR}tasks/WP01.md": "base\n",
            f"{_DIR}meta.json": json.dumps({"mission_slug": _SLUG, "status": None}) + "\n",
            f"{_DIR}status.events.jsonl": _event("E-BASE"),
            f"{_DIR}status.json": "{}\n",
            f"{_DIR}notes/gone.md": "kept on the target\n",
        },
        "base",
    )
    _git(root, "checkout", "-qb", _COORD)
    return root


def _judge(repo: Path, commits: list[str]) -> list[str]:
    changes = unlanded_pre_landing_changes(repo, commits=commits, mission_dirs=[_DIR], target_dir=_DIR, coord_tip=_COORD, target_ref="main")
    return [change.path for change in changes]


def test_own_advances_are_not_foreign(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    foreign = _commit(repo, {f"{_DIR}notes/a.md": "foreign\n"}, "foreign")
    own_old = foreign
    own = _commit(repo, {f"{_DIR}notes/b.md": "own\n"}, "own")

    assert _own_commits_of(repo, [(own_old, own)], base=base) == {own}
    assert foreign_pre_landing_commits(repo, base=base, landing_tip=own, own_advances=[(own_old, own)]) == [foreign]


def test_an_unborn_old_side_counts_from_the_base(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, {f"{_DIR}notes/b.md": "own\n"}, "own")

    assert foreign_pre_landing_commits(repo, base=base, landing_tip=own, own_advances=[("0" * 40, own)]) == []


def test_an_empty_window_has_no_foreign_commits(repo: Path) -> None:
    tip = _git(repo, "rev-parse", "HEAD")

    assert foreign_pre_landing_commits(repo, base=tip, landing_tip=tip, own_advances=[]) == []
    assert foreign_pre_landing_commits(repo, base="", landing_tip=tip, own_advances=[]) == []


def test_a_planning_change_not_on_the_target_is_unlanded(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}tasks/WP01.md": "base\nforeign\n"}, "foreign")

    assert _judge(repo, [commit]) == [f"{_DIR}tasks/WP01.md"]


def test_a_change_the_target_carries_is_landed(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}tasks/WP01.md": "base\nforeign\n"}, "foreign")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, {f"{_DIR}tasks/WP01.md": "base\nforeign\n"}, "target carries it")
    _git(repo, "checkout", "-q", _COORD)

    assert _judge(repo, [commit]) == []


def test_a_change_undone_on_the_coordination_branch_is_not_lost(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}notes/added.md": "foreign\n"}, "foreign")
    _commit(repo, {f"{_DIR}notes/added.md": None}, "undo it")

    assert _judge(repo, [commit]) == []


def test_a_deletion_the_target_still_holds_is_unlanded(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}notes/gone.md": None}, "foreign deletion")

    changes = unlanded_pre_landing_changes(repo, commits=[commit], mission_dirs=[_DIR], target_dir=_DIR, coord_tip=_COORD, target_ref="main")

    assert [change.detail for change in changes] == ["deleted on the coordination branch, still on the target"]


def test_the_status_snapshot_is_derived_and_never_judged(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}status.json": '{"x": 1}\n'}, "snapshot")

    assert _judge(repo, [commit]) == []


def test_a_status_event_not_on_the_target_is_unlanded_and_one_on_it_is_not(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}status.events.jsonl": _event("E-BASE") + _event("E-NEW") + "{not json\n"}, "append")

    assert _judge(repo, [commit]) == [f"{_DIR}status.events.jsonl"]
    _git(repo, "checkout", "-q", "main")
    _commit(repo, {f"{_DIR}status.events.jsonl": _event("E-BASE") + _event("E-NEW")}, "target holds it")
    _git(repo, "checkout", "-q", _COORD)
    assert _judge(repo, [commit]) == []


@pytest.mark.parametrize(
    ("target_status", "unlanded"),
    [("set-by-another-checkout", False), (None, True)],
    ids=["carried", "dropped"],
)
def test_meta_json_is_judged_per_changed_key(repo: Path, target_status: str | None, unlanded: bool) -> None:
    commit = _commit(repo, {f"{_DIR}meta.json": json.dumps({"mission_slug": _SLUG, "status": "set-by-another-checkout"}) + "\n"}, "foreign meta")
    _git(repo, "checkout", "-q", "main")
    # The target also authored a key of its own: only the key the foreign commit changed is judged.
    _commit(repo, {f"{_DIR}meta.json": json.dumps({"mission_slug": _SLUG, "status": target_status, "mission_number": 3}) + "\n"}, "target meta")
    _git(repo, "checkout", "-q", _COORD)

    assert (_judge(repo, [commit]) == [f"{_DIR}meta.json"]) is unlanded


def test_a_meta_json_key_undone_on_the_coordination_branch_is_not_lost(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}meta.json": json.dumps({"mission_slug": _SLUG, "status": "x"}) + "\n"}, "foreign meta")
    _commit(repo, {f"{_DIR}meta.json": json.dumps({"mission_slug": _SLUG, "status": None}) + "\n"}, "undo it")

    assert _judge(repo, [commit]) == []


def test_an_unreadable_meta_json_is_judged_by_bytes(repo: Path) -> None:
    commit = _commit(repo, {f"{_DIR}meta.json": "{not json\n"}, "broken meta")

    assert _judge(repo, [commit]) == [f"{_DIR}meta.json"]


def test_paths_outside_the_mission_directory_are_left_to_the_gate(repo: Path) -> None:
    commit = _commit(repo, {"docs/elsewhere.md": "foreign\n"}, "outside")

    assert _judge(repo, [commit]) == []


def test_a_composed_alias_directory_maps_onto_the_target_directory(repo: Path) -> None:
    alias = f"kitty-specs/{_SLUG}-01M7935U/"
    commit = _commit(repo, {f"{alias}tasks/WP01.md": "base\n"}, "alias copy equal to the target's")

    changes = unlanded_pre_landing_changes(repo, commits=[commit], mission_dirs=[_DIR, alias], target_dir=_DIR, coord_tip=_COORD, target_ref="main")

    assert changes == []


# -- the gate's first-run computation ---------------------------------------------------------------------


def _gate_run(repo: Path, **overrides: Any) -> Any:
    state = ConsolidationState(mission_id="01M7935U00000000000000000", mission_slug=_SLUG, target_branch="main", wp_order=["WP01"])
    state.pre_mutation_coord_sha = overrides.pop("base", None)
    run = SimpleNamespace(
        main_repo=repo,
        state=state,
        lanes_manifest=SimpleNamespace(mission_branch=_COORD, target_branch="main"),
        coord_checkpoint=_CoordCheckpoint(ref=_COORD, sha=state.pre_mutation_coord_sha or ""),
        coord_landing_tip=None,
        rebaselined_record=False,
        own_ref_advances=[],
    )
    for key, value in overrides.items():
        setattr(run, key, value)
    return run


def test_a_resume_of_a_rebaselined_record_lists_from_its_own_checkpoint(repo: Path) -> None:
    """#8051: the rework committed between the attempts is before this run's checkpoint, as before a first run's.

    The record keeps the failed attempt's coordination tip for the claim; listing from there would call the
    rework another writer's pre-landing commit.
    """
    failed_attempt_tip = _git(repo, "rev-parse", "HEAD")
    rework = _commit(repo, {f"{_DIR}notes/rework.md": "rework\n"}, "rework between the attempts")
    foreign = _commit(repo, {f"{_DIR}notes/a.md": "foreign\n"}, "foreign, during this run")
    run = _gate_run(repo, base=failed_attempt_tip, coord_landing_tip=foreign, rebaselined_record=True, is_resume=True)
    run.coord_checkpoint = _CoordCheckpoint(ref=_COORD, sha=rework)
    run.state.coord_window_sha = rework  # as the claim phase records it

    assert phase_gate._foreign_pre_landing_commits(run) == [foreign]


def test_the_gate_lists_the_foreign_pre_landing_commits(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    foreign = _commit(repo, {f"{_DIR}notes/a.md": "foreign\n"}, "foreign")
    own = _commit(repo, {f"{_DIR}notes/b.md": "own\n"}, "own")
    run = _gate_run(repo, base=base, coord_landing_tip=own, own_ref_advances=[(_COORD, foreign, own), ("main", "a" * 40, "b" * 40)])

    assert phase_gate._foreign_pre_landing_commits(run) == [foreign]


@pytest.mark.parametrize("shape", ["no-landing-tip", "no-base", "coord-ref-is-another-branch", "no-checkpoint"])
def test_the_gate_lists_nothing_outside_the_covered_shape(repo: Path, shape: str) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    tip = _commit(repo, {f"{_DIR}notes/a.md": "foreign\n"}, "foreign")
    run = _gate_run(repo, base=None if shape == "no-base" else base, coord_landing_tip=None if shape == "no-landing-tip" else tip)
    if shape == "coord-ref-is-another-branch":
        run.coord_checkpoint = _CoordCheckpoint(ref="main", sha=base)
    if shape == "no-checkpoint":
        run.coord_checkpoint = None

    assert phase_gate._foreign_pre_landing_commits(run) == []


def test_a_malformed_persisted_list_loads_empty() -> None:
    record = ConsolidationState(mission_id="m", mission_slug=_SLUG, target_branch="main", wp_order=[]).to_dict()
    record["pre_landing_foreign_commits"] = "not-a-list"

    assert ConsolidationState.from_dict(record).pre_landing_foreign_commits == []


# -- the teardown refusal ---------------------------------------------------------------------------------


def _teardown_run(tmp_path: Path, commits: list[str]) -> Any:
    state = ConsolidationState(mission_id="m", mission_slug=_SLUG, target_branch="main", wp_order=[])
    state.pre_landing_foreign_commits = commits
    return SimpleNamespace(
        main_repo=tmp_path,
        mission_slug=_SLUG,
        state=state,
        lanes_manifest=SimpleNamespace(mission_branch=_COORD, target_branch="main"),
        target_feature_dir=tmp_path / "kitty-specs" / _SLUG,
    )


def _patch_teardown(monkeypatch: pytest.MonkeyPatch, *, tip: str | None, result: Any) -> list[dict[str, Any]]:
    from specify_cli.consolidation import phase_teardown

    calls: list[dict[str, Any]] = []

    def fake_unlanded(_repo: Path, **kwargs: Any) -> Any:
        calls.append(kwargs)
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(phase_teardown, "_mission_branch_tip", lambda _run: tip)
    monkeypatch.setattr(phase_teardown, "_mission_dir_names", lambda _run: [_SLUG])
    monkeypatch.setattr(phase_teardown, "unlanded_pre_landing_changes", fake_unlanded)
    return calls


def test_teardown_judges_nothing_without_a_listed_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.consolidation import phase_teardown

    calls = _patch_teardown(monkeypatch, tip="t" * 40, result=[])
    phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, []))
    _patch_teardown(monkeypatch, tip=None, result=[])
    phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, ["c" * 40]))  # branch gone: nothing to protect

    assert calls == []


def test_teardown_passes_when_every_change_landed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.consolidation import phase_teardown

    calls = _patch_teardown(monkeypatch, tip="t" * 40, result=[])

    phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, ["c" * 40]))

    assert calls and calls[0]["mission_dirs"] == [_DIR] and calls[0]["target_dir"] == _DIR and calls[0]["coord_tip"] == "t" * 40


def test_teardown_refuses_naming_each_unlanded_change_and_caps_the_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.consolidation import phase_teardown
    from specify_cli.consolidation.pre_landing_window import UnlandedPreLandingChange
    from specify_cli.consolidation.run_state import CoordinationTeardownError

    changes = [UnlandedPreLandingChange(commit=f"{i:040d}", path=f"{_DIR}tasks/WP{i:02d}.md", detail="content not on the target") for i in range(22)]
    _patch_teardown(monkeypatch, tip="t" * 40, result=changes)

    with pytest.raises(CoordinationTeardownError) as refused:
        phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, ["c" * 40]))

    message = " ".join(str(refused.value).split())
    assert "22 change(s)" in message and "before the landing" in message
    assert f"{_DIR}tasks/WP00.md" in message and "(and 2 more)" in message
    assert "NOT deleted" in message and "spec-kitty consolidate --resume" in message


def test_teardown_refuses_when_the_window_cannot_be_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kernel.git import GitCommandError

    from specify_cli.consolidation import phase_teardown
    from specify_cli.consolidation.run_state import CoordinationTeardownError

    _patch_teardown(monkeypatch, tip="t" * 40, result=GitCommandError(argv=("git", "rev-list"), cwd=tmp_path, returncode=128, stderr="boom"))

    with pytest.raises(CoordinationTeardownError) as refused:
        phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, ["c" * 40]))

    assert "could not be read" in str(refused.value) and "NOT deleted" in str(refused.value)


def test_the_pre_mutation_base_reuses_the_claims_checkpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#7935 review: the base is the claim's one checkpoint read, never a second read a commit could slip under."""
    from specify_cli.consolidation import phase_claim

    def second_read(_run: Any) -> Any:
        raise AssertionError("the coordination tip was read a second time")

    monkeypatch.setattr(phase_claim, "_capture_coord_checkpoint", second_read)
    monkeypatch.setattr(phase_claim, "_capture_pre_interrupt_lane_tips", lambda _run: {})
    monkeypatch.setattr(phase_claim, "save_state", lambda _state, _repo: None)
    state = ConsolidationState(mission_id="m", mission_slug=_SLUG, target_branch="main", wp_order=[])
    run = SimpleNamespace(main_repo=tmp_path, coord_checkpoint=_CoordCheckpoint(ref=_COORD, sha="d" * 40))

    assert phase_claim._resolve_pre_mutation_coord_sha(state, run) == "d" * 40
    assert (state.pre_mutation_coord_sha, state.pre_mutation_coord_ref) == ("d" * 40, _COORD)


def _forbid_git(monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.consolidation import pre_landing_window

    def no_git(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("no git process may run for a chained window (#7954)")

    monkeypatch.setattr(pre_landing_window, "run_git", no_git)


def test_a_chain_of_own_advances_from_the_base_to_the_landing_needs_no_git(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    first = _commit(repo, {f"{_DIR}notes/a.md": "one\n"}, "one")
    second = _commit(repo, {f"{_DIR}notes/b.md": "two\n"}, "two")
    third = _commit(repo, {f"{_DIR}notes/c.md": "three\n"}, "three")
    _forbid_git(monkeypatch)

    assert foreign_pre_landing_commits(repo, base=base, landing_tip=third, own_advances=[(base, first), (first, second), (second, third)]) == []
    # An unborn first link counts from the base; an unrelated advance in between does not break the chain.
    assert foreign_pre_landing_commits(repo, base=base, landing_tip=third, own_advances=[("0" * 40, second), ("f" * 40, "e" * 40), (second, third)]) == []


def test_a_gap_in_the_chain_still_reads_git_and_finds_the_foreign_commit(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, {f"{_DIR}notes/a.md": "own\n"}, "own")
    foreign = _commit(repo, {f"{_DIR}notes/b.md": "foreign\n"}, "foreign")
    tip = _commit(repo, {f"{_DIR}notes/c.md": "own again\n"}, "own again")

    # (base, own) then (foreign, tip): the link from own to foreign is missing, so the chain does not reach the tip.
    assert foreign_pre_landing_commits(repo, base=base, landing_tip=tip, own_advances=[(base, own), (foreign, tip)]) == [foreign]


def test_teardown_reads_no_tip_without_a_listed_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.consolidation import phase_teardown

    def no_tip(_run: Any) -> str:
        raise AssertionError("the tip is read only when a commit is listed (#7954)")

    monkeypatch.setattr(phase_teardown, "_mission_branch_tip", no_tip)
    phase_teardown._refuse_unlanded_pre_landing_commits(_teardown_run(tmp_path, []))
