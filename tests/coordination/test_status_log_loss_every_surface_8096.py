"""#8096: a status write on a Mission without a coordination topology never commits a log
that lost events its branch HEAD has committed.

The committed-events check (#5572 / #5613) guarded only coordination writes. On a
coordination-less Mission a working-tree ``status.events.jsonl`` that lost committed
events (a truncated tail, a deleted middle row) was committed by the next status write,
which printed success: the committed history was gone, recoverable only from git.

Every Mission here is built with the real ``agent mission create`` core and the real
``finalize-tasks``; every status write and every validation runs the real CLI entry points
(``agent tasks move-task``, ``agent status validate``) in a real git repository.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from tests.specify_cli.cli.commands.agent.test_finalize_topology_settlement import (
    DefaultMission,
    _quiet_status_fanout,
    git,
    make_default_mission,
    run_finalize,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.non_sandbox]
__all__ = ["_quiet_status_fanout"]

_IMPLEMENTER = "claude:opus:implementer-ivan:implementer"
_CODE = "STATUS_LOG_DROPS_COMMITTED_EVENTS"
_TWO_WPS = ("src/one.py", "src/two.py")


def _move(mission: DefaultMission, to: str) -> Result:
    from specify_cli.cli.commands.agent.tasks import app

    return CliRunner().invoke(app, ["move-task", "WP01", "--to", to, "--mission", mission.slug, "--agent", _IMPLEMENTER])


def _validate(mission: DefaultMission) -> Result:
    from specify_cli.cli.commands.agent.status import app

    return CliRunner().invoke(app, ["validate", "--mission", mission.slug, "--json"])


def _log(mission: DefaultMission) -> Path:
    return mission.root_mission_dir / "status.events.jsonl"


def _committed_ids(mission: DefaultMission) -> list[str]:
    rel = _log(mission).relative_to(mission.root).as_posix()
    return [json.loads(line)["event_id"] for line in git(mission.root, "show", f"HEAD:{rel}").splitlines() if line.strip()]


def _claimed_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit: str | None) -> DefaultMission:
    mission = make_default_mission(tmp_path, _TWO_WPS, standing_on="develop", explicit=explicit)
    code, payload = run_finalize(mission)
    assert code == 0, payload
    monkeypatch.chdir(mission.root)
    for lane in ("claimed", "in_progress"):
        moved = _move(mission, lane)
        assert moved.exit_code == 0, moved.output
    assert git(mission.root, "status", "--porcelain", "--", str(_log(mission))) == "", "the status writes were not committed"
    return mission


def _drop(mission: DefaultMission, damage: str) -> list[str]:
    """Remove committed rows from the working-tree log; return the dropped event ids."""
    lines = _log(mission).read_text(encoding="utf-8").splitlines()
    kept = lines[:-2] if damage == "tail" else [line for line in lines if json.loads(line).get("to_lane") != "claimed"]
    _log(mission).write_text("\n".join(kept) + "\n", encoding="utf-8")
    return [json.loads(line)["event_id"] for line in lines if line not in kept]


@pytest.mark.parametrize("explicit", [None, "lanes"], ids=["default-single-branch", "explicit-lanes"])
@pytest.mark.parametrize("damage", ["tail", "middle"])
def test_a_status_write_refuses_to_commit_a_log_that_lost_committed_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit: str | None, damage: str
) -> None:
    mission = _claimed_mission(tmp_path, monkeypatch, explicit)
    head = git(mission.root, "rev-parse", "HEAD")
    dropped = _drop(mission, damage)
    damaged = _log(mission).read_bytes()

    refused = _move(mission, "blocked")

    assert refused.exit_code != 0, refused.output
    assert _CODE in refused.output
    assert git(mission.root, "rev-parse", "HEAD") == head, "a commit landed"
    assert _log(mission).read_bytes() == damaged, "the refused write changed the working-tree log"
    assert set(dropped) <= set(_committed_ids(mission))


def test_validate_reports_the_committed_gap_as_an_error_and_the_remedy_restores_the_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _claimed_mission(tmp_path, monkeypatch, None)
    dropped = _drop(mission, "middle")

    report = json.loads(_validate(mission).output)

    assert report["passed"] is False
    assert any(dropped[0] in error and "HEAD has committed" in error for error in report["errors"]), report["errors"]

    remedy = next(error for error in report["errors"] if _CODE in error).split("`")[1]
    assert remedy.startswith("git -C ") and remedy.endswith("status.events.jsonl"), remedy
    subprocess.run(shlex.split(remedy), check=True, capture_output=True)  # the remedy, exactly as printed
    assert _move(mission, "blocked").exit_code == 0
    assert set(dropped) <= set(_committed_ids(mission)), "the restored events were lost by the next write"
    assert json.loads(_validate(mission).output)["passed"] is True


@pytest.mark.parametrize("damage", ["emptied", "deleted"])
def test_validate_fails_when_the_whole_log_is_gone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str) -> None:
    """No events left to validate is not a pass when HEAD has committed some."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    if damage == "emptied":
        _log(mission).write_text("", encoding="utf-8")
    else:
        _log(mission).unlink()

    outcome = _validate(mission)
    report = json.loads(outcome.output)

    assert outcome.exit_code != 0
    assert report["passed"] is False
    assert any(_CODE in error for error in report["errors"]), report["errors"]


def test_a_finalize_tasks_rerun_refuses_to_commit_a_log_that_lost_committed_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``finalize-tasks`` commits the status log through the commit router, outside the transaction (#8096 review)."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    head = git(mission.root, "rev-parse", "HEAD")
    dropped = _drop(mission, "tail")

    code, payload = run_finalize(mission)

    assert code != 0, payload
    assert _CODE in json.dumps(payload)
    assert git(mission.root, "rev-parse", "HEAD") == head, "a commit landed"
    assert set(dropped) <= set(_committed_ids(mission))


def test_a_projection_rebuild_does_not_hide_the_gap_from_validate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lab's scenario: ``materialize`` made ``status.json`` agree with the damaged log and ``validate`` then passed."""
    from specify_cli.cli.commands.agent.status import app

    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    dropped = _drop(mission, "middle")

    rebuilt = CliRunner().invoke(app, ["materialize", "--mission", mission.slug])
    assert rebuilt.exit_code == 0, rebuilt.output
    report = json.loads(_validate(mission).output)

    assert report["passed"] is False
    assert any(dropped[0] in error and _CODE in error for error in report["errors"]), report["errors"]


def _safe_commit_cli(mission: DefaultMission, *args: str) -> tuple[int, str]:
    from specify_cli import app as cli_app

    result = CliRunner().invoke(cli_app, ["safe-commit", *args, "--json"])
    return result.exit_code, result.output


@pytest.mark.parametrize("explicit", [None, "lanes"], ids=["default-single-branch", "explicit-lanes"])
def test_safe_commit_refuses_to_commit_a_log_that_lost_committed_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, explicit: str | None) -> None:
    """``spec-kitty safe-commit`` commits outside the status transaction; the commit door asks the same question."""
    mission = _claimed_mission(tmp_path, monkeypatch, explicit)
    branch = git(mission.root, "branch", "--show-current")
    head = git(mission.root, "rev-parse", "HEAD")
    dropped = _drop(mission, "tail")
    rel = _log(mission).relative_to(mission.root).as_posix()

    code, output = _safe_commit_cli(mission, rel, "-m", "status", "--to-branch", branch)

    assert code != 0, output
    assert _CODE in output
    assert git(mission.root, "rev-parse", "HEAD") == head, "a commit landed"
    assert git(mission.root, "diff", "--cached", "--name-only") == "", "the refused commit left the log staged"
    assert set(dropped) <= set(_committed_ids(mission))


def test_safe_commit_refuses_a_deleted_mission_directory_that_held_committed_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git expands a path that is gone from disk to the deletion of everything under it, the log included."""
    import shutil

    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    branch = git(mission.root, "branch", "--show-current")
    head = git(mission.root, "rev-parse", "HEAD")
    rel = mission.root_mission_dir.relative_to(mission.root).as_posix()
    shutil.rmtree(mission.root_mission_dir)

    code, output = _safe_commit_cli(mission, rel, "-m", "remove", "--to-branch", branch)

    assert code != 0, output
    assert _CODE in output
    assert git(mission.root, "rev-parse", "HEAD") == head, "a commit landed"


def test_the_commit_router_names_the_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A caller that renders only the router's per-path reason still sees the code, not a bare ``error``."""
    from mission_runtime import MissionArtifactKind
    from specify_cli.coordination.commit_router import commit_for_mission
    from specify_cli.git.protection_policy import ProtectionPolicy

    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    head = git(mission.root, "rev-parse", "HEAD")
    _drop(mission, "tail")

    result = commit_for_mission(
        mission.root,
        mission.slug,
        (_log(mission),),
        "chore(status): commit the status log",
        ProtectionPolicy.resolve(mission.root),
        kind=MissionArtifactKind.STATUS_STATE,
        target_branch=git(mission.root, "branch", "--show-current"),
    )

    assert result.status == "error"
    assert [fate.reason for surface in result.surfaces for fate in surface.refused] == [_CODE]
    assert "checkout HEAD --" in (result.diagnostic or ""), "the remedy did not reach the caller"
    assert git(mission.root, "rev-parse", "HEAD") == head


def test_safe_commit_still_commits_a_log_that_only_gained_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Extra uncommitted rows are the normal mid-command state and must stay committable."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    branch = git(mission.root, "branch", "--show-current")
    before = _committed_ids(mission)
    extra = {**json.loads(_log(mission).read_text(encoding="utf-8").splitlines()[-1]), "event_id": "01KXTM73000000000000000000"}
    with _log(mission).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(extra, sort_keys=True) + "\n")
    rel = _log(mission).relative_to(mission.root).as_posix()

    code, output = _safe_commit_cli(mission, rel, "-m", "status", "--to-branch", branch)

    assert code == 0, output
    assert _committed_ids(mission) == [*before, extra["event_id"]]


def _commit_log_rows(mission: DefaultMission, rows: list[str]) -> None:
    """Commit *rows* as the Mission's log with plain git: the state a hand edit or a foreign merge leaves."""
    _log(mission).write_text("\n".join(rows) + "\n", encoding="utf-8")
    git(mission.root, "add", str(_log(mission)))
    git(mission.root, "commit", "-qm", "hand-edited log")


def test_a_committed_log_that_repeats_one_event_does_not_block_status_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An identical repeat of a row is one event (the merge collapses it, the reducer keeps one): nothing can be lost."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    rows = _log(mission).read_text(encoding="utf-8").splitlines()
    _commit_log_rows(mission, [*rows, rows[-1]])
    before = set(_committed_ids(mission))

    moved = _move(mission, "blocked")

    assert moved.exit_code == 0, moved.output
    assert before < set(_committed_ids(mission)), "the write did not land, or it dropped a committed event"


def test_a_repeated_event_is_still_protected_from_loss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    rows = _log(mission).read_text(encoding="utf-8").splitlines()
    _commit_log_rows(mission, [*rows, rows[-1]])
    head = git(mission.root, "rev-parse", "HEAD")
    _log(mission).write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")  # both copies of the repeated event gone

    refused = _move(mission, "blocked")

    assert refused.exit_code != 0, refused.output
    assert _CODE in refused.output and json.loads(rows[-1])["event_id"] in refused.output
    assert git(mission.root, "rev-parse", "HEAD") == head


def test_conflicting_rows_for_one_event_id_refuse_the_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two different payloads under one ``event_id``: which row is the event cannot be decided, so nothing is written."""
    mission = _claimed_mission(tmp_path, monkeypatch, "lanes")
    rows = _log(mission).read_text(encoding="utf-8").splitlines()
    forged = json.dumps({**json.loads(rows[-1]), "to_lane": "approved"}, sort_keys=True)
    _commit_log_rows(mission, [*rows, forged])
    head = git(mission.root, "rev-parse", "HEAD")
    committed = _log(mission).read_bytes()

    refused = _move(mission, "blocked")

    assert refused.exit_code != 0, refused.output
    assert "COORD_STATUS_SURFACE_UNREADABLE" in refused.output and "different payload" in refused.output
    assert git(mission.root, "rev-parse", "HEAD") == head
    assert _log(mission).read_bytes() == committed


def _primary_target_transaction(mission: DefaultMission, holder: Path):  # type: ignore[no-untyped-def]
    from specify_cli.coordination.transaction import BookkeepingTransaction

    meta = json.loads((holder / "kitty-specs" / mission.slug / "meta.json").read_text(encoding="utf-8"))
    return BookkeepingTransaction.acquire(
        repo_root=mission.root,
        mission_id=meta["mission_id"],
        mission_slug=mission.slug,
        mid8=meta["mission_id"][:8],
        destination_ref=mission.topic,
        operation="planning artifacts",
        commit_to_primary_target=True,
    )


def _damaged_planning_checkout(tmp_path: Path) -> tuple[DefaultMission, Path, Path, list[str]]:
    """A default Mission whose planning commits land in the checkout that also holds its status log, two rows cut."""
    from tests.specify_cli.cli.commands.agent.test_finalize_topology_settlement import THREE_LANES

    mission = make_default_mission(tmp_path, THREE_LANES, standing_on="work")
    code, payload = run_finalize(mission)
    assert code == 0, payload
    holder = mission.root / ".worktrees" / f"{mission.slug}-coord"
    log = holder / "kitty-specs" / mission.slug / "status.events.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    log.write_text("\n".join(lines[:-2]) + "\n", encoding="utf-8")
    return mission, holder, log, [json.loads(line)["event_id"] for line in lines[-2:]]


def test_an_unrelated_planning_commit_proceeds_with_a_warning_on_a_damaged_log(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A planning commit that neither carries nor changes the log is not held hostage by it; the damage is reported."""
    mission, holder, log, dropped = _damaged_planning_checkout(tmp_path)
    damaged = log.read_bytes()
    note = holder / "kitty-specs" / mission.slug / "research.md"

    with caplog.at_level("WARNING"), _primary_target_transaction(mission, holder) as txn:
        txn.write_artifact(note, b"# research\n")
        txn.commit("docs: research note")

    assert git(holder, "show", "--name-only", "--format=", "HEAD").split() == [f"kitty-specs/{mission.slug}/research.md"]
    assert log.read_bytes() == damaged, "the planning commit touched the log"
    assert any(_CODE in record.getMessage() and dropped[0] in record.getMessage() for record in caplog.records), caplog.text
    committed = git(holder, "show", f"HEAD:kitty-specs/{mission.slug}/status.events.jsonl")
    assert all(event_id in committed for event_id in dropped), "the committed log lost events"


def test_a_planning_commit_that_carries_the_damaged_log_is_refused(tmp_path: Path) -> None:
    """The same arm, but the commit includes the log: the commit door refuses it and nothing lands."""
    from specify_cli.coordination.transaction import BookkeepingCommitFailed

    mission, holder, log, dropped = _damaged_planning_checkout(tmp_path)
    head = git(holder, "rev-parse", "HEAD")

    def _commit_note_and_log() -> None:
        with _primary_target_transaction(mission, holder) as txn:
            txn.write_artifact(holder / "kitty-specs" / mission.slug / "research.md", b"# research\n")
            txn.stage_path(log)

    with pytest.raises(BookkeepingCommitFailed) as refused:
        _commit_note_and_log()

    assert _CODE in str(refused.value) and dropped[0] in str(refused.value)
    assert git(holder, "rev-parse", "HEAD") == head, "a commit landed"


def test_a_finalize_rerun_on_two_surfaces_refuses_before_either_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The log lives in the coordination worktree and the planning files on the target: neither surface may move."""
    from tests.specify_cli.cli.commands.agent.test_finalize_topology_settlement import THREE_LANES

    mission = make_default_mission(tmp_path, THREE_LANES, standing_on="work", explicit="lanes_with_coord")
    code, payload = run_finalize(mission)
    assert code == 0, payload
    monkeypatch.chdir(mission.root)
    claimed = _move(mission, "claimed")
    assert claimed.exit_code == 0, claimed.output
    holder = mission.root / ".worktrees" / f"{mission.slug}-coord"
    log = holder / "kitty-specs" / mission.slug / "status.events.jsonl"
    tips = (git(mission.root, "rev-parse", "HEAD"), git(holder, "rev-parse", "HEAD"))
    lines = log.read_text(encoding="utf-8").splitlines()
    log.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    tasks = mission.root_mission_dir / "tasks.md"
    tasks.write_text(tasks.read_text(encoding="utf-8") + "\nA revision that gives the PRIMARY group something to commit.\n", encoding="utf-8")

    code, payload = run_finalize(mission)

    assert code != 0, payload
    assert _CODE in json.dumps(payload)
    assert (git(mission.root, "rev-parse", "HEAD"), git(holder, "rev-parse", "HEAD")) == tips, "a surface moved"


# --- A Mission whose directory is the bare ``<slug>`` (no ``<slug>-<mid8>``) ----------------------
# Its status writes take the flat shell, outside ``BookkeepingTransaction``: the same question is
# asked there, before anything is written.

_BARE_SLUG = "042-demo"
_BARE_MISSION_ID = "01JMISSIONULID0000000000AA"
_UNREADABLE = "COORD_STATUS_SURFACE_UNREADABLE"
_BARE_WP = '---\nwork_package_id: WP01\ntitle: Demo WP\nexecution_mode: code_change\nagent: "claude:opus:pedro"\n---\n\n# WP01 body\n'


def _bare_row(event_id: str, at: str, from_lane: str, to_lane: str) -> dict[str, object]:
    return {
        "actor": "tester",
        "at": at,
        "event_id": event_id,
        "execution_mode": "worktree",
        "force": False,
        "from_lane": from_lane,
        "mission_id": _BARE_MISSION_ID,
        "mission_slug": _BARE_SLUG,
        "to_lane": to_lane,
        "wp_id": "WP01",
    }


def _seed_row(shell_pid: int) -> dict[str, object]:
    """A reconstruction seed row as the runtime-state backfill writes it; two clones mint it with one id."""
    return {
        "actor": {"model": None, "profile": None, "role": "system", "tool": "migration:backfill_runtime_state"},
        "at": "2026-01-02T03:04:04.999999+00:00",
        "event_id": "7SZJ4PZBVXFXQ9BPFN6QJH0HBJ",
        "evidence": None,
        "execution_mode": "worktree",
        "force": False,
        "from_lane": "planned",
        "mission_id": _BARE_MISSION_ID,
        "mission_slug": _BARE_SLUG,
        "policy_metadata": {"agent": "claude:opus:pedro", "shell_pid": shell_pid, "shell_pid_created_at": "1784458183.44"},
        "reason": None,
        "review_ref": None,
        "to_lane": "claimed",
        "wp_id": "WP01",
    }


_BARE_ROWS = (
    _bare_row("01AAAAAAAAAAAAAAAAAAAAAAA1", "2026-01-02T03:04:05+00:00", "planned", "claimed"),
    _bare_row("01AAAAAAAAAAAAAAAAAAAAAAA2", "2026-01-02T04:00:00+00:00", "claimed", "in_progress"),
)


def _bare_mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: tuple[dict[str, object], ...] = _BARE_ROWS) -> tuple[Path, Path]:
    """A legacy Mission in ``kitty-specs/<slug>/`` with *rows* committed as its log; returns the root and the log."""
    root = tmp_path / "bare"
    mission_dir = root / "kitty-specs" / _BARE_SLUG
    (mission_dir / "tasks").mkdir(parents=True)
    (root / ".kittify").mkdir()
    (root / ".kittify" / "config.yaml").write_text("{}\n", encoding="utf-8")
    meta = {"mission_id": _BARE_MISSION_ID, "mission_slug": _BARE_SLUG, "mission_type": "software-dev", "status_phase": "1"}
    (mission_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    (mission_dir / "tasks.md").write_text("# Tasks\n\n## WP01 Demo\n- [x] T001 first subtask\n", encoding="utf-8")
    (mission_dir / "tasks" / "WP01-demo.md").write_text(_BARE_WP, encoding="utf-8")
    log = mission_dir / "status.events.jsonl"
    log.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "work", str(root)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
        git(root, "config", key, value)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "legacy mission")
    monkeypatch.chdir(root)
    return root, log


def _bare_write(command: str) -> Result:
    """One status write on the bare-slug Mission through the real CLI: ``move-task`` or ``agent status emit``."""
    if command == "move-task":
        from specify_cli.cli.commands.agent.tasks import app as tasks_app

        argv = ["move-task", "WP01", "--to", "blocked", "--mission", _BARE_SLUG, "--agent", "claude:opus:pedro", "--note", "x"]
        return CliRunner().invoke(tasks_app, argv)
    from specify_cli.cli.commands.agent.status import app as status_app

    return CliRunner().invoke(status_app, ["emit", "WP01", "--to", "blocked", "--actor", "operator", "--mission", _BARE_SLUG, "--reason", "x", "--json"])


def _assert_nothing_written(root: Path, log: Path, head: str, before: bytes) -> None:
    assert git(root, "rev-parse", "HEAD") == head, "a commit landed"
    assert log.read_bytes() == before, "the refused write changed the working-tree log"


@pytest.mark.parametrize("command", ["move-task", "status-emit"])
def test_a_bare_slug_mission_refuses_a_status_write_on_a_log_that_lost_a_committed_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    root, log = _bare_mission(tmp_path, monkeypatch)
    head = git(root, "rev-parse", "HEAD")
    log.write_text(json.dumps(_BARE_ROWS[0], sort_keys=True) + "\n", encoding="utf-8")  # the second committed row is gone
    damaged = log.read_bytes()

    refused = _bare_write(command)

    assert refused.exit_code != 0, refused.output
    assert _CODE in refused.output and str(_BARE_ROWS[1]["event_id"]) in refused.output
    _assert_nothing_written(root, log, head, damaged)


@pytest.mark.parametrize("command", ["move-task", "status-emit"])
@pytest.mark.parametrize("rows", ["hand-edited", "seed"])
def test_a_bare_slug_mission_refuses_a_status_write_over_conflicting_rows_for_one_event_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, rows: str
) -> None:
    """Same id, different content: refused, reconstruction seed rows included (operator ruling 2026-12-13)."""
    conflicting = {"seed": (_seed_row(44821), _seed_row(55555), _BARE_ROWS[1]), "hand-edited": (*_BARE_ROWS, {**_BARE_ROWS[1], "to_lane": "approved"})}
    committed = conflicting[rows]
    root, log = _bare_mission(tmp_path, monkeypatch, committed)
    head = git(root, "rev-parse", "HEAD")
    before = log.read_bytes()

    refused = _bare_write(command)

    assert refused.exit_code != 0, refused.output
    assert _UNREADABLE in refused.output and "different payload" in refused.output
    _assert_nothing_written(root, log, head, before)


@pytest.mark.parametrize("command", ["move-task", "status-emit"])
@pytest.mark.parametrize("rows", ["hand-edited", "seed"])
def test_a_bare_slug_mission_takes_a_status_write_over_identical_repeated_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, rows: str) -> None:
    """Same id, same content: one event, so nothing blocks."""
    committed = (_seed_row(44821), _seed_row(44821), _BARE_ROWS[1]) if rows == "seed" else (*_BARE_ROWS, _BARE_ROWS[1])
    _root, log = _bare_mission(tmp_path, monkeypatch, committed)
    before = log.read_text(encoding="utf-8")

    written = _bare_write(command)

    assert written.exit_code == 0, written.output
    after = log.read_text(encoding="utf-8")
    assert after.startswith(before) and '"to_lane": "blocked"' in after[len(before) :]


def test_a_bare_slug_mission_tolerates_extra_uncommitted_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rows appended but not yet committed are the normal state of this arm, which does not commit."""
    _root, log = _bare_mission(tmp_path, monkeypatch)

    first = _bare_write("move-task")
    assert first.exit_code == 0, first.output
    with_uncommitted = log.read_text(encoding="utf-8")
    from specify_cli.cli.commands.agent.status import app as status_app

    second = CliRunner().invoke(status_app, ["emit", "WP01", "--to", "in_progress", "--actor", "operator", "--mission", _BARE_SLUG, "--force", "--reason", "y"])

    assert second.exit_code == 0, second.output
    assert log.read_text(encoding="utf-8").startswith(with_uncommitted) and len(log.read_text(encoding="utf-8")) > len(with_uncommitted)


def test_validate_names_the_code_when_committed_history_cannot_be_compared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.cli.commands.agent.status import app as status_app

    _bare_mission(tmp_path, monkeypatch, (_seed_row(44821), _seed_row(55555), _BARE_ROWS[1]))

    outcome = CliRunner().invoke(status_app, ["validate", "--mission", _BARE_SLUG, "--json"])
    report = json.loads(outcome.output)

    assert report["passed"] is False
    assert any(error.startswith(f"{_UNREADABLE}: ") and "different payload" in error for error in report["errors"]), report["errors"]


def _lose_the_second_committed_row(log: Path) -> bytes:
    log.write_text(json.dumps(_BARE_ROWS[0], sort_keys=True) + "\n", encoding="utf-8")
    return log.read_bytes()


def _start_implementation(root: Path, log: Path) -> object:
    """The status half of ``agent action implement``: one batch of lane hops into ``in_progress``."""
    from specify_cli.status import start_implementation_status

    return start_implementation_status(
        feature_dir=log.parent, mission_slug=_BARE_SLUG, wp_id="WP01", actor="tester", workspace_context="x", execution_mode="worktree", repo_root=root
    )


def test_a_bare_slug_mission_refuses_an_implementation_start_on_a_log_that_lost_a_committed_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The batch write: the damaged log reads WP01 as ``claimed``, so the start would re-append the lost hop."""
    from specify_cli.coordination.transaction import StatusLogDropsCommittedEvents

    root, log = _bare_mission(tmp_path, monkeypatch)
    head = git(root, "rev-parse", "HEAD")
    damaged = _lose_the_second_committed_row(log)

    with pytest.raises(StatusLogDropsCommittedEvents) as refused:
        _start_implementation(root, log)

    assert _CODE in str(refused.value) and str(_BARE_ROWS[1]["event_id"]) in str(refused.value)
    _assert_nothing_written(root, log, head, damaged)


def test_a_bare_slug_mission_takes_an_implementation_start_on_an_intact_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, log = _bare_mission(tmp_path, monkeypatch, _BARE_ROWS[:1])
    before = log.read_text(encoding="utf-8")

    _start_implementation(root, log)

    after = log.read_text(encoding="utf-8")
    assert after.startswith(before) and '"to_lane": "in_progress"' in after[len(before) :]


def _mark_subtask() -> Result:
    """``agent tasks mark-status``: a subtask annotation row, and no lane hop."""
    from specify_cli.cli.commands.agent.tasks import app as tasks_app

    argv = ["mark-status", "T001", "--status", "pending", "--mission", _BARE_SLUG, "--wp", "WP01", "--agent", "claude:opus:pedro"]
    return CliRunner().invoke(tasks_app, argv)


def test_a_bare_slug_mission_refuses_a_subtask_annotation_on_a_log_that_lost_a_committed_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, log = _bare_mission(tmp_path, monkeypatch)
    head = git(root, "rev-parse", "HEAD")
    damaged = _lose_the_second_committed_row(log)

    refused = _mark_subtask()

    assert refused.exit_code != 0, refused.output
    assert _CODE in refused.output and str(_BARE_ROWS[1]["event_id"]) in refused.output
    _assert_nothing_written(root, log, head, damaged)


def test_a_bare_slug_mission_takes_a_subtask_annotation_on_an_intact_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _root, log = _bare_mission(tmp_path, monkeypatch)
    before = log.read_text(encoding="utf-8")

    written = _mark_subtask()

    assert written.exit_code == 0, written.output
    after = log.read_text(encoding="utf-8")
    assert after.startswith(before) and '"kind": "annotation"' in after[len(before) :]
