"""The late-window proof judges every status event the window committed, not only the tip's (#7300).

A merge-owned write from a coordination worktree that never saw another checkout's append replaces
that line, so the window's tip no longer carries the event. The log is append-only: an event any
commit in the window held must be on the target, or the teardown refuses instead of deleting it.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from specify_cli.consolidation.bookkeeping_projection import (
    LateProjectionRefused,
    _window_versions_of,
    assert_late_window_landed,
)

pytestmark = [pytest.mark.git_repo, pytest.mark.fast]

_SLUG = "demo-01M7300C"
_COORD = "kitty/mission-demo-01M7300C"
_EVENTS = f"kitty-specs/{_SLUG}/status.events.jsonl"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _event(event_id: str) -> str:
    event = {
        "actor": "implementer-ivan",
        "at": "2026-11-29T00:00:00+00:00",
        "event_id": event_id,
        "evidence": None,
        "execution_mode": "worktree",
        "feature_slug": _SLUG,
        "force": False,
        "from_lane": "planned",
        "reason": None,
        "review_ref": None,
        "to_lane": "claimed",
        "wp_id": "WP01",
    }
    return json.dumps(event, sort_keys=True) + "\n"


def _commit_log(repo: Path, content: str, message: str) -> str:
    path = repo / _EVENTS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _git(repo, "add", _EVENTS)
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "commit.gpgsign", "false")
    _commit_log(root, _event("01HXYZ7300000000000000000A"), "base log")
    _git(root, "checkout", "-qb", _COORD)
    return root


def _assert_landed(repo: Path, base: str) -> None:
    assert_late_window_landed(
        main_repo=repo,
        mission_slug=_SLUG,
        coord_ref=_COORD,
        checkpoint_sha=base,
        target_feature_dir=repo / "kitty-specs" / _SLUG,
        target_ref="main",
    )


def test_an_event_a_later_window_commit_dropped_is_refused(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    _commit_log(repo, _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000B"), "another checkout appends B")
    _commit_log(repo, _event("01HXYZ7300000000000000000A"), "stale worktree write drops B")

    with pytest.raises(LateProjectionRefused) as refused:
        _assert_landed(repo, base)

    assert "01HXYZ7300000000000000000B" in str(refused.value)


def test_a_dropped_event_the_target_holds_is_landed(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    both = _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000B")
    _commit_log(repo, both, "another checkout appends B")
    _commit_log(repo, _event("01HXYZ7300000000000000000A"), "stale worktree write drops B")
    _git(repo, "checkout", "-q", "main")
    _commit_log(repo, both, "target landed B")
    _git(repo, "checkout", "-q", _COORD)

    _assert_landed(repo, base)  # no refusal


def test_an_event_dropped_by_a_merge_resolution_is_refused(repo: Path) -> None:
    """History simplification must not hide a side line whose event the merge resolution dropped."""
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-qb", "side")
    _commit_log(repo, _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000B"), "side appends B")
    _git(repo, "checkout", "-q", _COORD)
    _git(repo, "merge", "-q", "--no-edit", "-s", "ours", "side")

    with pytest.raises(LateProjectionRefused) as refused:
        _assert_landed(repo, base)

    assert "01HXYZ7300000000000000000B" in str(refused.value)


def test_a_repaired_line_does_not_refuse_again(repo: Path) -> None:
    """A malformed line repaired on the branch, as the refusal asks, must not refuse on every later run."""
    base = _git(repo, "rev-parse", "HEAD")
    _commit_log(repo, _event("01HXYZ7300000000000000000A") + "{not json\n", "a malformed line")
    _commit_log(repo, _event("01HXYZ7300000000000000000A"), "repair the line")

    _assert_landed(repo, base)  # no refusal


def test_a_rewritten_payload_is_judged_at_the_tip_only(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rewritten = json.loads(_event("01HXYZ7300000000000000000A"))
    rewritten["reason"] = "rewritten by an upgrade"
    _commit_log(repo, json.dumps(rewritten, sort_keys=True) + "\n", "rewrite the event payload")
    _git(repo, "checkout", "-q", "main")
    _commit_log(repo, json.dumps(rewritten, sort_keys=True) + "\n", "the target holds the rewritten event")
    _git(repo, "checkout", "-q", _COORD)

    _assert_landed(repo, base)  # no refusal


def test_an_event_removed_before_this_process_checkpoint_is_not_held_against_the_target(repo: Path) -> None:
    """A resume heals a failed attempt's strand before its own checkpoint: that removal is not the run's to answer for."""
    base = _git(repo, "rev-parse", "HEAD")
    _commit_log(repo, _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000S"), "attempt 1 commits a done strand")
    checkpoint = _commit_log(repo, _event("01HXYZ7300000000000000000A"), "the resume-start heal reverts the strand")

    with pytest.raises(LateProjectionRefused):
        _assert_landed(repo, base)  # unbounded: the strand's event reads as dropped
    assert_late_window_landed(
        main_repo=repo,
        mission_slug=_SLUG,
        coord_ref=_COORD,
        checkpoint_sha=base,
        target_feature_dir=repo / "kitty-specs" / _SLUG,
        target_ref="main",
        versions_since=checkpoint,
    )  # bounded at this process's checkpoint: no refusal

    _commit_log(repo, _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000L"), "appended after the checkpoint")
    _commit_log(repo, _event("01HXYZ7300000000000000000A"), "dropped again")
    with pytest.raises(LateProjectionRefused) as refused:
        assert_late_window_landed(
            main_repo=repo,
            mission_slug=_SLUG,
            coord_ref=_COORD,
            checkpoint_sha=base,
            target_feature_dir=repo / "kitty-specs" / _SLUG,
            target_ref="main",
            versions_since=checkpoint,
        )
    assert "01HXYZ7300000000000000000L" in str(refused.value), "a removal after the checkpoint is still judged"


def test_window_versions_skip_a_commit_that_deleted_the_file(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    added = _commit_log(repo, _event("01HXYZ7300000000000000000A") + _event("01HXYZ7300000000000000000B"), "append B")
    _git(repo, "rm", "-q", _EVENTS)
    _git(repo, "commit", "-qm", "delete the log")

    versions = _window_versions_of(repo, base, _COORD, _EVENTS)

    assert versions == [_git(repo, "show", f"{added}:{_EVENTS}").encode("utf-8") + b"\n"]


def test_an_untouched_log_has_no_window_versions(repo: Path) -> None:
    assert _window_versions_of(repo, _git(repo, "rev-parse", "HEAD"), _COORD, _EVENTS) == []
