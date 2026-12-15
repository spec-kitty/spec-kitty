"""#5572 — the status write door refuses a coordination worktree whose log lost committed events."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import specify_cli.status  # noqa: F401  # import-order guard (coordination -> transaction -> status)
from kernel.git import GitCommandError, listing
from specify_cli.coordination.status_surface_guard import committed_events_missing_from_worktree
from specify_cli.coordination.transaction_errors import (
    BookkeepingError,
    BookkeepingStatusSurfaceDiverged,
    BookkeepingStatusSurfaceUnreadable,
)

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox]

_REL = "kitty-specs/m-01KXTM73/status.events.jsonl"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _line(event_id: str) -> str:
    return json.dumps({"event_id": event_id, "wp_id": "WP01", "to_lane": "done"}) + "\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    root.mkdir()
    subprocess.run(["git", "init", "-qb", "main", str(root)], check=True, capture_output=True)
    for key, value in (("user.email", "t@t.com"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    return root


def _commit_log(repo: Path, *ids: str) -> Path:
    path = repo / _REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(_line(i) for i in ids), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "seed")
    return path


def test_clean_tree_has_nothing_missing(repo: Path) -> None:
    path = _commit_log(repo, "A", "B")

    assert committed_events_missing_from_worktree(repo, path) == []


def test_extra_uncommitted_lines_are_not_a_divergence(repo: Path) -> None:
    path = _commit_log(repo, "A")
    path.write_text(path.read_text(encoding="utf-8") + _line("NEW"), encoding="utf-8")

    assert committed_events_missing_from_worktree(repo, path) == []


def test_events_dropped_from_the_working_tree_are_reported_in_order(repo: Path) -> None:
    path = _commit_log(repo, "A", "B", "C")
    path.write_text(_line("A"), encoding="utf-8")

    assert committed_events_missing_from_worktree(repo, path) == ["B", "C"]


def test_a_raw_line_separator_inside_a_row_does_not_split_it(repo: Path) -> None:
    """The store frames rows at CR/LF only, so a raw U+2028 in a string is one row to the guard too."""
    row = json.dumps({"event_id": "A", "wp_id": "WP01", "reason": "a\u2028b"}, ensure_ascii=False) + "\n"
    assert "\u2028" in row
    path = repo / _REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(row + _line("B"), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "seed")

    assert committed_events_missing_from_worktree(repo, path) == []


def test_a_deleted_log_drops_every_committed_event(repo: Path) -> None:
    path = _commit_log(repo, "A", "B")
    path.unlink()

    assert committed_events_missing_from_worktree(repo, path) == ["A", "B"]


def test_a_log_absent_at_head_has_nothing_to_lose(repo: Path) -> None:
    _git(repo, "commit", "-q", "--allow-empty", "-m", "empty")

    assert committed_events_missing_from_worktree(repo, repo / _REL) == []


def test_a_path_outside_the_worktree_is_ignored(repo: Path, tmp_path: Path) -> None:
    _commit_log(repo, "A")

    assert committed_events_missing_from_worktree(repo, tmp_path / "elsewhere.jsonl") == []


def test_a_torn_trailing_line_in_the_working_tree_is_tolerated(repo: Path) -> None:
    """An interrupted append leaves a partial last line; the truncate rollback owns it, not this guard."""
    path = _commit_log(repo, "A", "B")
    path.write_text(path.read_text(encoding="utf-8") + '{"event_id": "C", "wp_', encoding="utf-8")

    assert committed_events_missing_from_worktree(repo, path) == []


def test_noise_in_the_working_tree_never_hides_a_dropped_event(repo: Path) -> None:
    path = _commit_log(repo, "A", "B")
    path.write_text("not json\n[1]\n" + _line("A"), encoding="utf-8")

    assert committed_events_missing_from_worktree(repo, path) == ["B"]


_CONFLICTING_A = json.dumps({"event_id": "A", "wp_id": "WP01", "to_lane": "approved"}) + "\n"


@pytest.mark.parametrize(
    "committed, reason",
    [
        pytest.param(_line("A") + '{"event_id": "B", "wp_\n', "malformed event-log line 2", id="torn-line"),
        pytest.param(_line("A") + "[1]\n", "malformed event-log line 2", id="non-event-line"),
        pytest.param(_line("A") + _CONFLICTING_A, "repeats event_id 'A' with a different payload", id="conflicting-rows-for-one-id"),
    ],
)
def test_a_malformed_committed_log_is_refused_not_read_as_nothing_missing(repo: Path, committed: str, reason: str) -> None:
    path = repo / _REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(committed, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "garbled")
    path.write_text(_line("A"), encoding="utf-8")

    with pytest.raises(BookkeepingStatusSurfaceUnreadable) as refused:
        committed_events_missing_from_worktree(repo, path)

    assert isinstance(refused.value, BookkeepingError) and refused.value.error_code == "COORD_STATUS_SURFACE_UNREADABLE"
    assert reason in str(refused.value)


def test_an_identical_repeat_of_a_committed_row_is_one_event(repo: Path) -> None:
    """The merge contract (``merge_event_payloads``): equal payloads under one id are one event, counted once."""
    path = repo / _REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_line("A") + _line("B") + _line("A"), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "repeat")

    path.write_text(_line("A") + _line("B"), encoding="utf-8")
    assert committed_events_missing_from_worktree(repo, path) == []

    path.write_text(_line("B"), encoding="utf-8")
    assert committed_events_missing_from_worktree(repo, path) == ["A"]


def test_an_unreadable_head_is_refused_not_read_as_an_absent_log(repo: Path) -> None:
    path = _commit_log(repo, "A", "B")
    (repo / ".git" / "refs" / "heads" / "main").write_text("0123456789abcdef0123456789abcdef01234567\n", encoding="utf-8")
    path.write_text(_line("A"), encoding="utf-8")

    with pytest.raises(BookkeepingStatusSurfaceUnreadable) as refused:
        committed_events_missing_from_worktree(repo, path)

    assert "HEAD" in str(refused.value)


def test_an_unborn_head_has_nothing_to_lose(tmp_path: Path) -> None:
    """A repository with no commit yet committed nothing, so nothing is missing (#8096: every surface asks now)."""
    _git(tmp_path, "init", "-q", "-b", "main")
    path = tmp_path / "kitty-specs" / "m" / "status.events.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(_line("A"), encoding="utf-8")

    assert committed_events_missing_from_worktree(tmp_path, path) == []


def test_a_git_failure_surfaces_as_a_bookkeeping_error(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _commit_log(repo, "A")

    def _timed_out(cwd: Path, *args: str, **_kwargs: object) -> None:
        raise GitCommandError(argv=args, cwd=cwd, returncode=-1, stderr="timed out after 30 seconds", timed_out=True)

    monkeypatch.setattr(listing, "run_git", _timed_out)

    with pytest.raises(BookkeepingStatusSurfaceUnreadable) as refused:
        committed_events_missing_from_worktree(repo, path)

    assert "timed out after 30 seconds" in str(refused.value)
    assert isinstance(refused.value.__cause__, GitCommandError)


def test_the_refusal_names_the_code_the_events_and_the_remedy(repo: Path) -> None:
    path = repo / _REL
    error = BookkeepingStatusSurfaceDiverged(worktree_root=repo, events_path=path, missing_event_ids=["EV-A", "EV-B", "EV-C", "EV-D", "EV-E"])

    text = str(error)
    assert isinstance(error, BookkeepingError) and error.error_code == "COORD_STATUS_SURFACE_DIVERGED"
    assert text.startswith("COORD_STATUS_SURFACE_DIVERGED")
    assert all(event_id in text for event_id in ("EV-A", "EV-B", "EV-C"))
    # The unscoped form flattens every other mission, so both heals must be scoped to this one.
    assert "`spec-kitty doctor coordination --fix --mission m-01KXTM73`" in text
    assert "`spec-kitty consolidate --resume --mission m-01KXTM73`" in text
    assert "checkout HEAD -- kitty-specs/m-01KXTM73/status.events.jsonl kitty-specs/m-01KXTM73/status.json" in text


def _door(repo: Path, *paths: Path) -> list[str]:
    """Event ids the commit door refuses a commit of *paths* for (empty: the commit may proceed)."""
    from specify_cli.coordination.status_surface_guard import refuse_status_log_loss
    from specify_cli.coordination.transaction_errors import StatusLogDropsCommittedEvents

    try:
        refuse_status_log_loss(repo, list(paths))
    except StatusLogDropsCommittedEvents as refused:
        return refused.missing_event_ids
    return []


def _write_log(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_commit_door_reads_a_log_folded_into_its_canonical_directory_as_kept(repo: Path) -> None:
    """Consolidation folds ``<slug>-<mid8>/`` into ``<slug>/`` in a single commit: a move, not a loss."""
    old = _commit_log(repo, "A", "B")
    new = _write_log(repo / "kitty-specs" / "m" / "status.events.jsonl", _line("B") + _line("A") + _line("C"))
    old.unlink()

    assert _door(repo, old, new) == []

    new.write_text(_line("A"), encoding="utf-8")
    assert _door(repo, old, new) == ["B"], "the canonical log holds only part of the folded one"


@pytest.mark.parametrize(
    "other",
    [
        pytest.param("kitty-specs/zeta", id="another-mission"),
        pytest.param("scratch", id="outside-kitty-specs"),
        pytest.param("kitty-specs/m-01KXTM73-other", id="sibling-sharing-the-prefix"),
        pytest.param("kitty-specs/m-01KXTM7", id="sibling-that-is-a-prefix"),
        pytest.param("archive/m", id="canonical-name-under-another-root"),
    ],
)
def test_the_commit_door_does_not_read_another_missions_log_as_the_move(repo: Path, other: str) -> None:
    old = _commit_log(repo, "A", "B")
    old.unlink()
    elsewhere = _write_log(repo / other / "status.events.jsonl", _line("A") + _line("B"))

    assert _door(repo, old, elsewhere) == ["A", "B"]


@pytest.mark.parametrize(
    ("removed", "other"),
    [
        pytest.param("data-pipeline", "data", id="eight-lowercase-letters"),
        pytest.param("data-Pipeline", "data", id="mixed-case"),
        pytest.param("data", "data-pipeline", id="the-shorter-name-removed"),
    ],
)
def test_a_mission_whose_name_ends_in_eight_characters_is_not_the_composed_directory(repo: Path, removed: str, other: str) -> None:
    """``data`` and ``data-pipeline`` are two Missions: a mid8 is uppercase, a slug segment is not."""
    old = _write_log(repo / "kitty-specs" / removed / "status.events.jsonl", _line("A") + _line("B"))
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "seed")
    old.unlink()
    elsewhere = _write_log(repo / "kitty-specs" / other / "status.events.jsonl", _line("A") + _line("B"))

    assert _door(repo, old, elsewhere) == ["A", "B"]


def test_the_commit_door_wants_the_moved_event_itself_not_only_its_id(repo: Path) -> None:
    old = _commit_log(repo, "A", "B")
    old.unlink()
    forged = json.dumps({"event_id": "B", "wp_id": "WP99", "to_lane": "canceled"}) + "\n"
    new = _write_log(repo / "kitty-specs" / "m" / "status.events.jsonl", _line("A") + forged)

    assert _door(repo, old, new) == ["B"]


def test_a_symlink_in_place_of_the_log_holds_no_events(repo: Path, tmp_path: Path) -> None:
    """Git would commit the link, not the file it points at."""
    path = _commit_log(repo, "A", "B")
    outside = _write_log(tmp_path / "copy.jsonl", path.read_text(encoding="utf-8"))
    path.unlink()
    path.symlink_to(outside)

    assert _door(repo, path) == ["A", "B"]
    assert committed_events_missing_from_worktree(repo, path) == ["A", "B"]


@pytest.mark.parametrize("replacement", ["gone", "file", "dangling-link"])
def test_the_commit_door_sees_the_log_under_a_mission_directory_that_is_no_longer_one(repo: Path, replacement: str) -> None:
    import shutil

    mission_dir = _commit_log(repo, "A", "B").parent
    shutil.rmtree(mission_dir)
    if replacement == "file":
        mission_dir.write_text("not a directory\n", encoding="utf-8")
    elif replacement == "dangling-link":
        mission_dir.symlink_to(repo / "nowhere")

    assert _door(repo, mission_dir) == ["A", "B"]


def test_a_row_whose_event_id_is_not_a_string_is_not_an_event(repo: Path) -> None:
    path = _commit_log(repo, "7")
    path.write_text(json.dumps({"event_id": 7, "wp_id": "WP01", "to_lane": "done"}) + "\n", encoding="utf-8")

    assert committed_events_missing_from_worktree(repo, path) == ["7"]
