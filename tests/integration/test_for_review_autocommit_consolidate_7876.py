"""#7876: content no work package owns no longer reaches the target through ``consolidate``.

Before the fix, the ``for_review`` auto-commit swept a lane's scratch file and an edit to a
tracked file no work package owns into the lane branch; review and ``consolidate`` then passed
(exit 0, "no un-attributable content") and both landed on ``main``. The auto-commit now takes
owned files only, so the journey refuses at ``for_review`` until each such file is settled.

This drives the whole default-topology journey through the real CLI (no ``--force``, no
override): the operator deletes the scratch file, reverts the shared edit, reviews and approves
every work package, and consolidates. The scratch file never reaches ``main``, and
``src/shared.py`` keeps its committed content. The pre-review gate runs a real configured test
file, so each ``for_review`` move's test run writes a ``__pycache__`` entry into the lane: the
gate's own output, which the move removes instead of committing, so it never reaches ``main``. The per-PR half (the refusal itself) is
``tests/specify_cli/cli/commands/agent/test_for_review_autocommit_owned_only_7876.py``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from tests._support.default_mission_journey import git, start_default_mission

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1500)]

_SCRATCH = ".wp-scratch/notes.txt"
_SHARED = "src/shared.py"
_OWNED = {"WP01": "src/m1/**", "WP02": "src/m2/**", "WP03": "src/m3/**"}
_GATE_TEST = "tests/test_probe.py"


def _configure_gate_scope(repo: Path) -> None:
    """Point the pre-review gate at one real test file (it runs in each lane at ``for_review``)."""
    config_path = repo / ".kittify" / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    config["review"] = {"pre_review_test_command": _GATE_TEST}
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    git(repo, "add", str(config_path))
    git(repo, "commit", "-qm", "gate scope")


def test_unowned_lane_content_never_reaches_the_target(tmp_path: Path) -> None:
    journey = start_default_mission(tmp_path, _OWNED, base_files={_GATE_TEST: "def test_ok():\n    assert True\n"})
    _configure_gate_scope(journey.repo)
    for wp in _OWNED:
        lane = journey.implement(wp, agent="alice")
        deliverable = lane / _OWNED[wp].removesuffix("/**") / "real.py"
        deliverable.parent.mkdir(parents=True, exist_ok=True)
        deliverable.write_text(f"# {wp}\n", encoding="utf-8")
        journey.sk("agent", "tasks", "mark-status", f"T{int(wp[2:])}", "--status", "done", "--mission", journey.slug, check=True)
    lane1, lane2 = journey.lane_checkout("WP01"), journey.lane_checkout("WP02")
    (lane1 / ".wp-scratch").mkdir()
    (lane1 / _SCRATCH).write_text("scratch\n", encoding="utf-8")
    (lane2 / _SHARED).write_text("A = 1\nSWEPT = True\n", encoding="utf-8")

    assert journey.move("WP01", "for_review", agent="alice").returncode == 1
    assert journey.move("WP02", "for_review", agent="alice", cwd=lane2).returncode == 1
    # The operator settles both files: neither is part of the work.
    shutil.rmtree(lane1 / ".wp-scratch")
    git(lane2, "checkout", "--", _SHARED)
    for wp in _OWNED:
        moved = journey.move(wp, "for_review", agent="alice")
        output = moved.stdout + moved.stderr
        assert moved.returncode == 0, output
        assert "pre-review test run created" in output and "__pycache__" in output, f"fixture: the gate must have run and written output:\n{output}"
        lane = journey.lane_checkout(wp)
        dirty = [line[3:] for line in git(lane, "status", "--porcelain", "--untracked-files=all").splitlines()]
        assert not any("__pycache__" in path for path in dirty), "the gate's own output is set aside"
        assert not any("__pycache__" in path for path in journey.tree(journey.lane_branch(wp))), "and never committed"
    for wp in _OWNED:
        journey.sk("agent", "action", "review", wp, "--agent", "bob", "--mission", journey.slug, check=True)
        approved = journey.move(wp, "approved", agent="bob")
        assert approved.returncode == 0, approved.stdout + approved.stderr
    journey.sk("agent", "acceptance-verdict", "--mission", journey.slug, "--criterion", "FR-001", "--result", "pass", "--actor", "operator", "--evidence", "qa")
    journey.sk("accept", "--mission", journey.slug, "--json", "--lenient")

    consolidated = journey.sk("consolidate", "--mission", journey.slug)
    output = consolidated.stdout + consolidated.stderr

    assert consolidated.returncode == 0, output[-3000:]
    landed = journey.tree("main")
    assert {f"src/m{n}/real.py" for n in (1, 2, 3)} <= landed, "the owned work lands"
    assert _SCRATCH not in landed, "a lane scratch file must never reach the target"
    assert not any("__pycache__" in path for path in landed), "the gate's test-run output must never reach the target"
    shared = subprocess.run(["git", "show", f"main:{_SHARED}"], cwd=journey.repo, capture_output=True, text=True, check=True).stdout
    assert shared == "A = 1\n", f"an unowned tracked file keeps its committed content on the target; got {shared!r}"
