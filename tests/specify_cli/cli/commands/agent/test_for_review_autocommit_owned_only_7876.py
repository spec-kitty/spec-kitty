"""#7876: ``move-task --to for_review`` commits a work package's owned files, and nothing else.

The ``for_review`` auto-commit recovers deliverables an implementer left uncommitted in the lane
checkout. It used to take every dirty path there: a scratch file, an edit to a tracked file no
work package owns. Those then passed a review whose printed commands are scoped to the owned
pathspec, and ``consolidate`` landed them on the target at exit 0.

The guarantee pinned here, through the real CLI in subprocesses on a default-topology Mission
(settled ``lanes_with_coord``, target ``main``, no ``--force``, no override):

* the auto-commit carries the owned files only, and only when no other dirty file is left: a move
  that will be refused commits nothing, so the lane branch does not move;
* every other dirty file stays on disk, byte for byte, and never enters the lane branch;
* the move is refused (exit 1) and the refusal names each such file, in human and ``--json`` output;
* the two ways out both work: remove the file, or commit it deliberately with ``safe-commit``,
  which still warns that the path is outside the work package's scope;
* the pre-review gate's own test run output (here a real ``__pycache__`` entry) is spec-kitty's,
  not the implementer's: it is set aside in the git common directory (never deleted, never committed), so it
  never refuses a retry or the later approval. A file of the same kind the implementer left before the gate ran is not the
  gate's, and is named like any other.

The consolidate leg (nothing unowned reaches ``main``) is
``tests/integration/test_for_review_autocommit_consolidate_7876.py``, which runs nightly.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from tests._support.default_mission_journey import Journey, git, start_default_mission

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.non_sandbox, pytest.mark.timeout(900)]

_SCRATCH = ".wp-scratch/notes.txt"
_SHARED = "src/shared.py"
_SHARED_COMMITTED = "A = 1\n"
_SHARED_EDITED = "A = 1\nSWEPT = True\n"
_AUTO_COMMIT_SUBJECT = "commit lane deliverables for review"
_GATE_TEST = "tests/test_probe.py"
_STALE_PYC = "tests/__pycache__/stale.pyc"


def _configure_gate_scope(journey: Journey) -> None:
    """Point the pre-review gate at one real test file; its run writes ``tests/__pycache__`` into the lane."""
    config_path = journey.repo / ".kittify" / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    config["review"] = {"pre_review_test_command": _GATE_TEST}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    git(journey.repo, "add", str(config_path))
    git(journey.repo, "commit", "-qm", "gate scope")


def _pycache(checkout: Path) -> set[str]:
    lines = git(checkout, "status", "--porcelain", "--untracked-files=all").splitlines()
    return {line[3:] for line in lines if "__pycache__" in line}


def _head_files(checkout: Path) -> tuple[str, set[str]]:
    """Subject and paths of the checkout's newest commit."""
    subject, *paths = git(checkout, "show", "--name-only", "--pretty=format:%s", "HEAD").splitlines()
    return subject, {path for path in paths if path.strip()}


def _claim_with_dirty_work(journey: Journey, wp: str, owned_file: str) -> Path:
    """Claim *wp*, leave its owned deliverable uncommitted in the lane, and tick its subtask."""
    lane = journey.implement(wp, agent="alice")
    target = lane / owned_file
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"# {wp}\n", encoding="utf-8")
    journey.sk("agent", "tasks", "mark-status", f"T{int(wp[2:])}", "--status", "done", "--mission", journey.slug, check=True)
    return lane


def test_for_review_commits_owned_files_only_and_refuses_on_the_rest(tmp_path: Path) -> None:
    journey = start_default_mission(
        tmp_path, {"WP01": "src/m1/**", "WP02": "src/m2/**", "WP03": "src/m3/**"}, base_files={_GATE_TEST: "def test_ok():\n    assert True\n"}
    )
    _configure_gate_scope(journey)
    meta = json.loads((journey.mission_dir / "meta.json").read_text(encoding="utf-8"))
    assert (meta["topology"], meta["topology_source"]) == ("lanes_with_coord", "default"), "fixture: the default topology must settle to lanes"

    lane1 = _claim_with_dirty_work(journey, "WP01", "src/m1/real.py")
    (lane1 / ".wp-scratch").mkdir()
    (lane1 / _SCRATCH).write_text("scratch\n", encoding="utf-8")
    # The implementer's own earlier test run left this; the gate did not make it.
    (lane1 / _STALE_PYC).parent.mkdir(parents=True)
    (lane1 / _STALE_PYC).write_bytes(b"stale")
    lane2 = _claim_with_dirty_work(journey, "WP02", "src/m2/real.py")
    (lane2 / _SHARED).write_text(_SHARED_EDITED, encoding="utf-8")
    lane1_head, lane2_head = git(lane1, "rev-parse", "HEAD"), git(lane2, "rev-parse", "HEAD")

    # An untracked scratch file, moved from the repository root checkout.
    refused = journey.move("WP01", "for_review", agent="alice")
    output = refused.stdout + refused.stderr
    assert refused.returncode == 1, f"a dirty file outside owned_files must refuse the move:\n{output}"
    assert _SCRATCH in output and "owned_files" in output, f"the refusal names the file and why it was left:\n{output}"
    assert "pre-review test run created" in output, f"fixture: the gate must have run and written output:\n{output}"
    assert _pycache(lane1) == {_STALE_PYC}, "the gate's own output is set aside; the implementer's stale file is not"
    assert _STALE_PYC in output, "the implementer's stale file is named like any other left-out file"
    assert git(lane1, "rev-parse", "HEAD") == lane1_head, "a refused move commits nothing"
    assert (lane1 / "src/m1/real.py").exists(), "the owned deliverable stays in the working tree"
    assert (lane1 / _SCRATCH).read_text(encoding="utf-8") == "scratch\n", "the unowned file stays on disk, untouched"
    assert _SCRATCH not in journey.tree(journey.lane_branch("WP01"))

    # An edit to a tracked file no work package owns, moved from inside the lane checkout, as JSON.
    refused = journey.move("WP02", "for_review", agent="alice", cwd=lane2, json_output=True)
    assert refused.returncode == 1, refused.stdout + refused.stderr
    error = str(json.loads(refused.stdout)["error"])
    assert _SHARED in error and "owned_files" in error, f"the --json refusal carries the file and why it was left:\n{error}"
    assert git(lane2, "rev-parse", "HEAD") == lane2_head, "a refused move commits nothing"
    assert (lane2 / _SHARED).read_text(encoding="utf-8") == _SHARED_EDITED, "the edit stays in the working tree"
    assert git(journey.repo, "show", f"{journey.lane_branch('WP02')}:{_SHARED}") + "\n" == _SHARED_COMMITTED, "and is not on the lane branch"
    assert journey.lanes() == {"WP01": "in_progress", "WP02": "in_progress", "WP03": "planned"}, "a refused move changes no status"

    # Way out 1: the files are not part of the work, so they are removed. The retry runs the gate
    # again; its fresh output is not mistaken for the implementer's.
    shutil.rmtree(lane1 / ".wp-scratch")
    (lane1 / _STALE_PYC).unlink()
    moved = journey.move("WP01", "for_review", agent="alice")
    assert moved.returncode == 0, moved.stdout + moved.stderr
    assert _pycache(lane1) == set(), "the retry's gate output is set aside too"
    assert _head_files(lane1) == (f"chore(WP01): {_AUTO_COMMIT_SUBJECT}", {"src/m1/real.py"}), "the owned deliverable is recovered, alone"

    # Way out 2: the file is part of the work, so it is committed deliberately. Still allowed, still warned about.
    deliberate = journey.sk("safe-commit", _SHARED, "-m", "feat(WP02): shared constant", "--to-branch", journey.lane_branch("WP02"), cwd=lane2)
    assert deliberate.returncode == 0, deliberate.stdout + deliberate.stderr
    assert "ACTIVE_WP_SCOPE_VIOLATION" in deliberate.stdout + deliberate.stderr, "an explicit out-of-scope commit keeps its warning"
    moved = journey.move("WP02", "for_review", agent="alice", cwd=lane2)
    assert moved.returncode == 0, moved.stdout + moved.stderr
    assert journey.lanes() == {"WP01": "for_review", "WP02": "for_review", "WP03": "planned"}
    assert not any("__pycache__" in path for wp in ("WP01", "WP02") for path in journey.tree(journey.lane_branch(wp))), "no test-run output lands"

    # The review that follows is not refused by anything the gate left in the lane.
    journey.sk("agent", "action", "review", "WP01", "--agent", "bob", "--mission", journey.slug, check=True)
    approved = journey.move("WP01", "approved", agent="bob")
    assert approved.returncode == 0, approved.stdout + approved.stderr
