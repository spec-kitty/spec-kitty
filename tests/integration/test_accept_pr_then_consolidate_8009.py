"""#8009: ``accept --mode pr`` followed by ``consolidate`` on a Mission that lands through consolidate.

Operator ruling 2026-12-07: acceptance precedes consolidation for a Mission whose landing mechanism
is consolidation. pr-mode acceptance therefore defers lane cleanup to ``consolidate``
(``CLEANUP_DEFERRED_TO_CONSOLIDATE``) instead of removing the approved lanes the pushed head
carries, which made the later ``consolidate`` refuse (``approved lane ... does not exist in git``).

Both reported scenarios, through the real CLI in an isolated HOME with a bare ``origin``:

* :func:`test_approved_lane_without_unique_commits_survives_accept_and_lands` -- WP01 is approved
  with no commit of its own (``--attest-no-implementation``), so its lane tip is carried by any
  pushed head.
* :func:`test_approved_lane_carried_by_the_pr_head_survives_accept_and_lands` -- WP01's committed
  work is folded into the pushed PR head.

Controls in each: the unrelated lane-b (WP02, not carried by the head) is kept and lands too;
``consolidate`` lands every approved work package and its own guarded cleanup then retires the
lanes (legitimate cleanup still occurs, after the landing). No lane-tip reference is read back.

The PR head is constructed (see ``tests/integration/test_accept_consolidate_canceled_lane_7881.py``
``_accept_pr``): ``accept`` runs only on the Mission branch or the target, so the head that carries
a lane is the PR folding that lane into the target, pushed as ``origin/main``. ``tests/integration``
runs in the nightly lane; ``tests/acceptance/test_pr_mode_lane_cleanup.py`` and
``tests/specify_cli/workspace/test_landed_worktrees_mission_lane_prune.py`` guard the rule per PR.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import (
    _BANNER,
    _commit_specs,
    _git,
    _Mission,
    _sk,
    drive,
    lanes_of,
    on_target,
)
from tests.integration.test_accept_consolidate_canceled_lane_7881 import (
    _branch_of,
    _lane_branch,
    _push_pr_head,
    _ref_exists,
    _setup,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_DEFERRED = "CLEANUP_DEFERRED_TO_CONSOLIDATE"
_ATTEST = ("--attest-no-implementation", "WP01", "--attest-reason", "QA: WP01 needed no change")


def _accept_pr(mission: _Mission, absorbed_branch: str, *extra: str) -> subprocess.CompletedProcess[str]:
    """``accept --mode pr`` with a pushed head (``origin/main``) that folds in *absorbed_branch*."""
    _sk(mission, "agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass", "--actor", "operator", "--evidence", "qa")
    _commit_specs(mission.repo)
    tip = _git(mission.repo, "rev-parse", absorbed_branch)
    pr_head = _git(mission.repo, "commit-tree", "main^{tree}", "-p", "main", "-p", tip, "-m", "PR head folds in an approved lane")
    _git(mission.repo, "push", "-q", "--force", "origin", f"{pr_head}:refs/heads/main")
    _git(mission.repo, "fetch", "-q", "origin")
    assert subprocess.run(["git", "merge-base", "--is-ancestor", absorbed_branch, "origin/main"], cwd=mission.repo).returncode == 0
    accepted = _sk(mission, "accept", "--mission", mission.slug, "--mode", "pr", "--json", "--lenient", *extra)
    _commit_specs(mission.repo)
    return accepted


def _cleanup(accepted: subprocess.CompletedProcess[str]) -> str:
    try:
        payload = json.loads(accepted.stdout)
    except ValueError:
        pytest.fail(f"accept --json did not print JSON.\nstdout:\n{accepted.stdout[-3000:]}\nstderr:\n{accepted.stderr[-3000:]}")
    return "\n".join(str(line) for line in payload["cleanup_instructions"])


def _lane_branches(mission: _Mission) -> dict[str, str]:
    """``{lane_id: branch}`` for WP01's and WP02's lanes, read before accept can remove a branch."""
    return {lane: _branch_of(mission, lane) for lane in (_lane_branch(mission, "WP01")[0], _lane_branch(mission, "WP02")[0])}


def _assert_deferred_then_landed(mission: _Mission, branches: dict[str, str], accepted: subprocess.CompletedProcess[str], *consolidate_args: str) -> None:
    assert accepted.returncode == 0, accepted.stdout[-3000:] + accepted.stderr[-3000:]
    cleanup = _cleanup(accepted)

    # Preservation: both approved lanes stay, each reported as deferred to consolidate, with the reason.
    for lane, branch in branches.items():
        assert _ref_exists(mission.repo, f"refs/heads/{branch}"), f"{lane} must survive pr-mode accept.\n{cleanup}"
        assert any(lane in line and _DEFERRED in line for line in cleanup.splitlines()), cleanup
    assert "Lane cleanup is deferred to `spec-kitty consolidate" in cleanup, cleanup

    # Landing: the real consolidate completes and lands every approved work package.
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, *consolidate_args)
    output = consolidated.stdout + consolidated.stderr
    assert consolidated.returncode == 0, f"consolidate must land after pr-mode accept. output:\n{output[-3000:]}"
    assert _BANNER in output, output[-3000:]
    assert lanes_of(mission) == {"WP01": "done", "WP02": "done"}
    assert on_target(mission, "src/m2/real.py")

    # Legitimate cleanup: consolidate's own guarded cleanup retires the lanes after the landing.
    for lane, branch in branches.items():
        assert not _ref_exists(mission.repo, f"refs/heads/{branch}"), f"consolidate must retire {lane} after the landing.\n{output[-3000:]}"


def test_approved_lane_without_unique_commits_survives_accept_and_lands(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=False)
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path=None)
    drive(mission, "WP02", "T2", implementer="alice", reviewer="bob", owned_path="src/m2/real.py")
    assert lanes_of(mission) == {"WP01": "approved", "WP02": "approved"}
    branches = _lane_branches(mission)
    _push_pr_head(mission, tmp_path)

    accepted = _accept_pr(mission, branches[_lane_branch(mission, "WP01")[0]], *_ATTEST)

    _assert_deferred_then_landed(mission, branches, accepted, *_ATTEST)


def test_approved_lane_carried_by_the_pr_head_survives_accept_and_lands(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=False)
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    drive(mission, "WP02", "T2", implementer="alice", reviewer="bob", owned_path="src/m2/real.py")
    assert lanes_of(mission) == {"WP01": "approved", "WP02": "approved"}
    branches = _lane_branches(mission)
    _push_pr_head(mission, tmp_path)

    accepted = _accept_pr(mission, branches[_lane_branch(mission, "WP01")[0]])

    _assert_deferred_then_landed(mission, branches, accepted)
    assert on_target(mission, "src/m1/real.py")
