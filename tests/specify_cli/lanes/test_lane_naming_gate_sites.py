"""Regression tests for two gate-pinned sites (FR-008 remainder).

Each site hand-rolled a worktree/lane name match instead of routing through
the naming seam's parsers (``parse_lane_worktree_dir`` / ``lane_id_for_worktree_dir``).
This file guards each fix:

* ``cli/commands/_coordination_doctor.py::_check_lane_sparse_checkout_drift`` —
  a bare ``startswith(f"{mission_slug}-lane-")`` over-matched a same-prefix
  impostor mission (the ``057-foo`` vs ``057-foobar`` trap).
* ``lanes/lifecycle_sync.py::sync_lane_after_coordination_commit`` — the
  ``CorruptLanesError`` diagnostic no longer fabricates a lane-shaped
  ``<slug>-unknown`` worktree path.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from specify_cli.cli.commands import _coordination_doctor as cd

pytestmark = pytest.mark.fast


# ---------------------------------------------------------------------------
# cli/commands/_coordination_doctor.py::_check_lane_sparse_checkout_drift
# ---------------------------------------------------------------------------


def test_drift_check_skips_same_prefix_impostor_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A dir carrying an embedded impostor ``-lane-`` boundary is not scanned.

    Guards against ``startswith(f"{mission_slug}-lane-")`` over-matching
    ``057-foo-lane-bar-lane-a`` for Mission ``057-foo`` -- the literal prefix
    ``057-foo-lane-`` is present, but the dir is really
    ``057-foo-lane-bar``'s ``lane-a`` worktree, not ``057-foo``'s. Recognition
    by recomposition (:func:`lane_id_for_worktree_dir`) rejects it because
    re-composing ``057-foo`` + the recovered lane id does not reproduce the
    dir name byte-for-byte.
    """
    from specify_cli import coordination as coord_mod
    from specify_cli.lanes import branch_naming

    impostor = tmp_path / ".worktrees" / "057-foo-lane-bar-lane-a"
    impostor.mkdir(parents=True)
    monkeypatch.setattr(branch_naming, "resolve_mid8", lambda *a, **k: "01ABCDEF")
    monkeypatch.setattr(coord_mod, "lane_sparse_checkout_patterns", lambda *a: ["p"])

    scanned: list[Path] = []

    def _record(lane_dir: Path, _expected: object) -> None:
        scanned.append(lane_dir)

    monkeypatch.setattr(cd, "_scan_lane_sparse_drift", _record)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: str(impostor.resolve()) + "\n")

    meta: dict[str, object] = {
        "coordination_branch": "kitty/x",
        "mission_slug": "057-foo",
        "mission_id": "01ABCDEF",
    }
    out = cd._check_lane_sparse_checkout_drift(tmp_path, meta)

    assert scanned == []
    assert out[0].severity == "ok"


def test_drift_check_scans_real_lane_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A genuine ``<mission_slug>-lane-a`` dir is still scanned (no regression)."""
    from specify_cli import coordination as coord_mod
    from specify_cli.lanes import branch_naming

    real = tmp_path / ".worktrees" / "057-foo-lane-a"
    real.mkdir(parents=True)
    monkeypatch.setattr(branch_naming, "resolve_mid8", lambda *a, **k: "01ABCDEF")
    monkeypatch.setattr(coord_mod, "lane_sparse_checkout_patterns", lambda *a: ["p"])

    scanned: list[Path] = []

    def _record(lane_dir: Path, _expected: object) -> None:
        scanned.append(lane_dir)

    monkeypatch.setattr(cd, "_scan_lane_sparse_drift", _record)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: str(real.resolve()) + "\n")

    meta: dict[str, object] = {
        "coordination_branch": "kitty/x",
        "mission_slug": "057-foo",
        "mission_id": "01ABCDEF",
    }
    cd._check_lane_sparse_checkout_drift(tmp_path, meta)

    assert scanned == [real]


# ---------------------------------------------------------------------------
# lanes/lifecycle_sync.py::sync_lane_after_coordination_commit
# ---------------------------------------------------------------------------


def test_corrupt_lanes_error_reports_no_lane_shaped_unknown_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The ``CorruptLanesError`` diagnostic no longer fabricates a worktree name.

    Guards against ``lane_worktree_path`` being
    ``repo_root / ".worktrees" / f"{mission_slug}-unknown"`` -- a hand-rolled,
    lane-shaped (albeit never-opened) worktree-dir compose outside the naming
    seam. The sentinel path must carry no lane token.
    """
    from specify_cli.lanes import lifecycle_sync
    from specify_cli.lanes.persistence import CorruptLanesError

    def _boom(_read_dir: Any) -> Any:
        raise CorruptLanesError("lanes.json: invalid JSON")

    monkeypatch.setattr(lifecycle_sync, "read_lanes_json", _boom)
    monkeypatch.setattr(
        lifecycle_sync,
        "placement_seam",
        lambda *_a, **_k: type("_Seam", (), {"read_dir": lambda self, _kind: tmp_path})(),
    )
    monkeypatch.setattr(lifecycle_sync, "_git_stdout", lambda *_a, **_k: "deadbeef")

    with pytest.raises(lifecycle_sync.LaneAutoRebaseSyncError) as excinfo:
        lifecycle_sync.sync_lane_after_coordination_commit(
            repo_root=tmp_path,
            mission_slug="057-foo",
            wp_id="WP01",
            coordination_branch="kitty/mission-057-foo",
        )

    path_str = str(excinfo.value.lane_worktree_path)
    assert "-unknown" not in path_str
    assert "-lane-" not in path_str
