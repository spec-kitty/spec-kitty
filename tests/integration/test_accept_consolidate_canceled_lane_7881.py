"""#7881 / #7931: a real ``accept --mode pr`` followed by a real ``consolidate`` on a Mission with a fully canceled lane.

The guarantee (operator ruling 2026-11-29): an ``accept`` followed by ``consolidate`` on a Mission
with a fully canceled lane whose branch ``accept`` deleted completes, and no cleanup step destroys
a lane that a live lane depends on, nor its lane-tip ref.

* :func:`test_canceled_lane_with_no_dependent_is_removed_and_consolidate_lands` -- the #7881 shape:
  WP02 (lane-b) is claimed and then canceled by the operator with no commit, and no live lane
  depends on it. ``accept``'s pr-mode cleanup removes lane-b (the pushed PR head carries its
  tip), and ``consolidate`` still lands WP01. This one is green on ``main`` before this change
  (#7921 made the real run skip the lane); it is the end-to-end proof the mocked test lacked.
* :func:`test_canceled_lane_a_live_lane_depends_on_is_kept_and_consolidate_lands` -- the #7931
  shape: WP01 (lane-a) is claimed and canceled with no commit, and WP02 (lane-b) depends on it
  and is approved. ``accept``'s cleanup keeps lane-a (branch and lane-tip ref) because a live
  lane depends on it, and ``consolidate`` lands WP02. Red on ``main`` before this change.

The lane-tip ref is normally already cleared when the canceled lane became fully terminal, so the
end-to-end test can only show accept leaves it as it was; the unit test in
``tests/acceptance/test_pr_mode_lane_cleanup.py`` records one and shows it survives.

Drives the REAL CLI end to end in an isolated HOME, with a bare ``origin`` carrying the PR head
``accept --mode pr`` reads (see :func:`_accept_pr` for its shape). ``tests/integration`` runs in
the nightly lane, not per pull request; the unit tests in ``tests/acceptance/test_pr_mode_lane_cleanup.py`` guard the containment per PR.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import (
    _BANNER,
    _commit_specs,
    _env,
    _git,
    _Mission,
    _sk,
    drive,
    lanes_of,
    on_target,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_LANE_TIP_PREFIX = "refs/spec-kitty/lane-tip/"


def _wp_file(wp: str, subtask: str, owned: str, dependencies: list[str]) -> str:
    deps = "[" + ", ".join(dependencies) + "]"
    return (
        f"---\nwork_package_id: {wp}\ntitle: {wp}\ndependencies: {deps}\nrequirement_refs: [FR-001]\n"
        f"authoritative_surface: {owned.split('*')[0]}\nowned_files:\n  - {owned}\nsubtasks:\n  - {subtask}\n---\n# {wp}\n\n- [ ] {subtask} do\n"
    )


def _setup(tmp_path: Path, *, wp02_depends_on_wp01: bool) -> _Mission:
    """A coord Mission with two lanes: WP01 owns ``src/m1/**``, WP02 owns ``src/m2/**`` (and optionally depends on WP01)."""
    env = _env(tmp_path)
    # The consolidate leg reads a real origin: an inherited opt-out must not weaken it (#7881 review).
    env.pop("SPEC_KITTY_ORIGIN_CHECK", None)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _sk((repo, env), "init", "--ai", "claude", "--non-interactive", check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "shared.py").write_text("A = 1\n", encoding="utf-8")
    # The software-dev path conventions strict ``accept`` checks (tests/, docs/, the Mission's contracts/).
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "test_shared.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "README.md").write_text("# Docs\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", "--topology", "coord"),
        *("--branch-strategy", "already-confirmed", "--target-branch", "main", "--friendly-name", "fx"),
        *("--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    slug = json.loads(created.stdout)["mission_slug"]
    fd = repo / "kitty-specs" / slug
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (fd / "contracts").mkdir(exist_ok=True)
    (fd / "contracts" / "README.md").write_text("# Contracts\n\nNone.\n", encoding="utf-8")
    (fd / "tasks").mkdir(exist_ok=True)
    (fd / "tasks.md").write_text(
        "# Tasks\n\n"
        "## Work Package WP01: WP01\n\n**Dependencies**: None\n\nRequirement refs: FR-001\n\n- [ ] T1 do\n\n"
        f"## Work Package WP02: WP02\n\n**Dependencies**: {'WP01' if wp02_depends_on_wp01 else 'None'}\n\nRequirement refs: FR-001\n\n- [ ] T2 do\n\n",
        encoding="utf-8",
    )
    (fd / "tasks" / "WP01-m1.md").write_text(_wp_file("WP01", "T1", "src/m1/**", []), encoding="utf-8")
    (fd / "tasks" / "WP02-m2.md").write_text(_wp_file("WP02", "T2", "src/m2/**", ["WP01"] if wp02_depends_on_wp01 else []), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "planning")
    mission = _Mission(repo, env, slug, fd)
    _sk(mission, "agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    (tmp_path / "analysis.md").write_text("# Analysis\n\nNo blocking findings.\n", encoding="utf-8")
    _sk(mission, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(tmp_path / "analysis.md"))
    _commit_specs(repo)
    return mission


def _lane_branch(mission: _Mission, wp: str) -> tuple[str, list[str]]:
    """The lane id holding *wp* and the lanes it depends on, from ``lanes.json``."""
    manifest = json.loads((mission.feature_dir / "lanes.json").read_text(encoding="utf-8"))
    lane = next(lane for lane in manifest["lanes"] if wp in lane["wp_ids"])
    return lane["lane_id"], list(lane.get("depends_on_lanes", []))


def _branch_of(mission: _Mission, lane_id: str) -> str:
    names = _git(mission.repo, "for-each-ref", "--format=%(refname:short)", "refs/heads/").splitlines()
    return next(name for name in names if name.endswith(f"-{lane_id}"))


def _ref_exists(repo: Path, ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=repo, capture_output=True).returncode == 0


def _ref_value(repo: Path, ref: str) -> str | None:
    probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=repo, capture_output=True, text=True)
    return probe.stdout.strip() if probe.returncode == 0 else None


def _claim_then_cancel(mission: _Mission, wp: str) -> None:
    """Claim *wp* (its lane branch is created) and cancel it by operator ruling with no commit."""
    _sk(mission, "agent", "action", "implement", wp, "--agent", "alice", "--mission", mission.slug, check=True)
    _sk(
        mission,
        *("agent", "tasks", "move-task", wp, "--to", "canceled", "--force", "--agent", "operator"),
        *("--note", "operator ruling: split out", "--mission", mission.slug),
        check=True,
    )
    _commit_specs(mission.repo)


def _push_pr_head(mission: _Mission, tmp_path: Path) -> None:
    """A bare ``origin`` carrying the target branch, as a hosted repository would."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    _git(mission.repo, "remote", "add", "origin", str(origin))
    _git(mission.repo, "push", "-q", "-u", "origin", "main")


def _accept_pr(mission: _Mission, absorbed_branch: str) -> subprocess.CompletedProcess[str]:
    """Run ``accept --mode pr`` on the target, with a pushed head that folds in *absorbed_branch*.

    ``accept`` runs only on the Mission branch or the target. A coord lane's tip carries lane-only
    bookkeeping merges (the planning-artifact merge, the Mission-branch merges), so no branch the
    CLI writes carries a canceled lane's tip; the pushed head carries it only once the PR folds
    the lane in, as a PR author folding lanes would. The head is that fold: a merge of the target
    and the lane tip, pushed as ``origin/main`` (the landing proof accept reads,
    ``refs/remotes/origin/main``). The local target is not moved, so ``consolidate`` lands on the
    target the CLI wrote.
    """
    _sk(mission, "agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass", "--actor", "operator", "--evidence", "qa")
    _commit_specs(mission.repo)
    tip = _git(mission.repo, "rev-parse", absorbed_branch)
    pr_head = _git(mission.repo, "commit-tree", "main^{tree}", "-p", "main", "-p", tip, "-m", "PR head folds in the canceled lane")
    _git(mission.repo, "push", "-q", "--force", "origin", f"{pr_head}:refs/heads/main")
    _git(mission.repo, "fetch", "-q", "origin")
    # Strict: no --lenient (#7881). A canceled lane must not need a metadata or lane waiver.
    accepted = _sk(mission, "accept", "--mission", mission.slug, "--mode", "pr", "--json")
    _commit_specs(mission.repo)
    return accepted


def _cleanup_lines(accepted: subprocess.CompletedProcess[str]) -> str:
    """The ``cleanup_instructions`` of ``accept --json`` (the lane-cleanup report)."""
    try:
        payload = json.loads(accepted.stdout)
    except ValueError:
        pytest.fail(f"accept --json did not print JSON.\nstdout:\n{accepted.stdout[-3000:]}\nstderr:\n{accepted.stderr[-3000:]}")
    return "\n".join(str(line) for line in payload["cleanup_instructions"])


def test_canceled_lane_with_no_dependent_is_removed_and_consolidate_lands(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=False)
    canceled_lane, canceled_deps = _lane_branch(mission, "WP02")
    live_lane, live_deps = _lane_branch(mission, "WP01")
    assert canceled_lane != live_lane and not canceled_deps and not live_deps, "fixture: two independent lanes"
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    _claim_then_cancel(mission, "WP02")
    canceled_branch = _branch_of(mission, canceled_lane)
    assert lanes_of(mission) == {"WP01": "approved", "WP02": "canceled"}
    _push_pr_head(mission, tmp_path)

    accepted = _accept_pr(mission, canceled_branch)
    assert accepted.returncode == 0, accepted.stdout[-3000:] + accepted.stderr[-3000:]
    assert not _ref_exists(mission.repo, f"refs/heads/{canceled_branch}"), (
        f"fixture: the #7881 shape needs accept to delete the canceled lane's branch.\n{_cleanup_lines(accepted)}"
    )

    consolidated = _sk(mission, "consolidate", "--mission", mission.slug)
    output = consolidated.stdout + consolidated.stderr
    assert consolidated.returncode == 0, f"consolidate must land after accept removed a fully canceled lane. output:\n{output[-3000:]}"
    assert _BANNER in output, output[-3000:]
    assert lanes_of(mission) == {"WP01": "done", "WP02": "canceled"}
    assert on_target(mission, "src/m1/real.py")


def test_canceled_lane_a_live_lane_depends_on_is_kept_and_consolidate_lands(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=True)
    canceled_lane, _ = _lane_branch(mission, "WP01")
    live_lane, live_deps = _lane_branch(mission, "WP02")
    assert canceled_lane != live_lane and canceled_lane in live_deps, "fixture: WP02's lane must depend on WP01's lane"
    _claim_then_cancel(mission, "WP01")
    canceled_branch = _branch_of(mission, canceled_lane)
    drive(mission, "WP02", "T2", implementer="alice", reviewer="bob", owned_path="src/m2/real.py")
    assert lanes_of(mission) == {"WP01": "canceled", "WP02": "approved"}
    _push_pr_head(mission, tmp_path)
    tip_ref = f"{_LANE_TIP_PREFIX}{canceled_branch}"
    branch_before = _git(mission.repo, "rev-parse", canceled_branch)
    tip_before = _ref_value(mission.repo, tip_ref)

    accepted = _accept_pr(mission, canceled_branch)
    assert accepted.returncode == 0, accepted.stdout[-3000:] + accepted.stderr[-3000:]
    assert "CANCELED_DEPENDENCY_LANE_KEPT" in _cleanup_lines(accepted), _cleanup_lines(accepted)
    assert _ref_value(mission.repo, tip_ref) == tip_before, "accept's cleanup must leave the kept lane's lane-tip ref as it was"
    assert _ref_value(mission.repo, f"refs/heads/{canceled_branch}") == branch_before, (
        f"accept's cleanup must keep a fully canceled lane a live lane depends on.\n{_cleanup_lines(accepted)}"
    )

    consolidated = _sk(mission, "consolidate", "--mission", mission.slug)
    output = consolidated.stdout + consolidated.stderr
    assert consolidated.returncode == 0, f"consolidate must land WP02 after accept. output:\n{output[-3000:]}"
    assert _BANNER in output, output[-3000:]
    assert lanes_of(mission) == {"WP01": "canceled", "WP02": "done"}
    assert on_target(mission, "src/m2/real.py")
