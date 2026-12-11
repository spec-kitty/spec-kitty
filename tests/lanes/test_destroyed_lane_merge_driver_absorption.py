"""A merge driver must never prove a destroyed lane's work absorbed (rc9, sibling of #5604).

``is_absorbed``'s squash leg runs ``git merge-tree --write-tree <target> <tip>`` and calls a
lane absorbed when the result is the target's own tree. A path whose merge resolves to the
target's bytes -- a committed ``merge=ours`` attribute plus the common clone-local
``git config merge.ours.driver true`` -- makes that merge a no-op whatever the lane wrote, so
the guard lets ``implement`` re-cut the lane and the lane-tip ref, the only ref still holding
the destroyed lane's work, is overwritten. The consolidation probes already pin git's built-in
merge and refuse unregistered merge behaviour (``consolidation/merge_attribute_guard.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.lanes._git import branch_exists
from tests.lanes.test_destroyed_lane_guard_lanes_topology import (
    _TARGET_BRANCH,
    _build_lanes_mission,
    _git,
)
from tests.lanes.test_issue_4889_destroyed_lane_guard import _ids
from tests.lanes.test_lane_allocation_integrity_e2e import _commit_real_work, _destroy_lane, _run_cli_implement, _wp_context

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.regression]


def test_a_merge_driver_that_keeps_the_target_does_not_prove_a_destroyed_lane_absorbed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    empty_config = tmp_path / "empty.gitconfig"
    empty_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))  # no ambient global git config
    ids = _ids(request.node.name)
    repo_root, mission_dirname = _build_lanes_mission(tmp_path, monkeypatch, mission_slug=ids.mission_slug)
    (repo_root / ".gitattributes").write_text("feature.py merge=ours\n", encoding="utf-8")
    _git(repo_root, "add", ".gitattributes")
    _git(repo_root, "commit", "-q", "-m", "attributes: keep our feature.py on merge")
    _git(repo_root, "config", "merge.ours.driver", "true")

    claim = _run_cli_implement(mission_dirname, "WP01")
    assert claim.exit_code == 0, claim.output
    context = _wp_context(repo_root, mission_dirname, "WP01")
    worktree_path = repo_root / context.worktree_path
    branch_name = context.branch_name
    work_sha = _commit_real_work(worktree_path, content="value = 'unique lane work'\n")

    # The target writes its own feature.py: the lane's work is NOT on it.
    (repo_root / "feature.py").write_text("value = 'target'\n", encoding="utf-8")
    _git(repo_root, "add", "feature.py")
    _git(repo_root, "commit", "-q", "-m", "target: its own feature.py")
    assert _git(repo_root, "show", f"{_TARGET_BRANCH}:feature.py").stdout == "value = 'target'\n"

    _destroy_lane(repo_root, worktree_path, branch_name)
    assert not branch_exists(repo_root, branch_name)

    retried = _run_cli_implement(mission_dirname, "WP01")

    assert retried.exit_code != 0, f"the lane's unique work is not on the target, so implement must refuse:\n{retried.output}"
    assert work_sha[:7] in retried.output or work_sha in retried.output, retried.output
    recorded = _git(repo_root, "rev-parse", f"refs/spec-kitty/lane-tip/{branch_name}").stdout.strip()
    assert recorded == work_sha, "the lane-tip ref must still hold the destroyed lane's work"


def _repo(tmp_path: Path, *, driver: str | None, attribute: str = "ours") -> tuple[Path, str]:
    """``main`` and an unreferenced lane commit both edit ``p.txt`` (``merge=ours``); returns ``(repo, lane commit)``."""
    repo = tmp_path / "probe"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    for key, value in (("user.email", "probe@example.invalid"), ("user.name", "probe"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    (repo / ".gitattributes").write_text(f"p.txt merge={attribute}\n", encoding="utf-8")
    (repo / "p.txt").write_text("a\nb\nc\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "lane")
    (repo / "p.txt").write_text("a\nLANE\nc\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "lane")
    lane = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "checkout", "-q", "main")
    _git(repo, "branch", "-q", "-D", "lane")  # only the probes' argument reaches it now
    (repo / "p.txt").write_text("a\nTARGET\nc\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "target")
    if driver is not None:
        _git(repo, "config", f"merge.{driver}.driver", "true")
    return repo, lane


def _probes(repo: Path, lane: str) -> dict[str, bool]:
    from specify_cli.consolidation.merge_attribute_guard import builtin_merge_env
    from specify_cli.git.destructive_guard import change_on_landing_ref
    from specify_cli.lanes.lane_tip import AbsorptionUnsupported, _product_absorbed, is_absorbed

    try:
        absorbed = is_absorbed(repo, lane, "main", None)
    except AbsorptionUnsupported:
        absorbed = False
    return {
        "is_absorbed": absorbed,
        "_product_absorbed": _product_absorbed(repo, lane, "main"),
        "change_on_landing_ref": change_on_landing_ref(repo, "main", lane, merge_env=builtin_merge_env),
    }


@pytest.mark.parametrize(
    ("driver", "attribute"),
    [("ours", "ours"), ("x", "x"), (None, "ours")],
    ids=["clone-local-ours-driver", "clone-local-custom-driver", "attribute-only"],
)
def test_no_absorption_proof_accepts_a_merge_a_driver_could_resolve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, driver: str | None, attribute: str) -> None:
    empty_config = tmp_path / "empty.gitconfig"
    empty_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))
    repo, lane = _repo(tmp_path, driver=driver, attribute=attribute)

    assert _probes(repo, lane) == {"is_absorbed": False, "_product_absorbed": False, "change_on_landing_ref": False}


def test_a_lane_squashed_onto_the_target_is_still_proven_absorbed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: the guard refuses drivers, not squash landings; with no merge attribute the proofs still hold."""
    empty_config = tmp_path / "empty.gitconfig"
    empty_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))
    repo, lane = _repo(tmp_path, driver=None)
    (repo / ".gitattributes").unlink()
    (repo / "p.txt").write_text("a\nLANE\nc\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "squash the lane onto the target")

    assert _probes(repo, lane) == {"is_absorbed": True, "_product_absorbed": True, "change_on_landing_ref": True}
