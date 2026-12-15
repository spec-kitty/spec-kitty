"""#8176: a write verb answers the absent-metadata refusals with its envelope, never a traceback.

With no ``meta.json`` for the Mission in the repository root checkout the placement seam
refuses instead of using the checked-out branch. ``transition``, ``start-implementation``,
``start-review`` and ``record-analysis`` reach that refusal; none of them caught it, so an
external orchestrator got a Python traceback on stderr and nothing on stdout.

Driven through the real CLI (the source tree, via ``run_cli``) in real repositories, in the two
states the refusal has: a Mission recorded on a branch the root checkout does not hold, and a
legacy folder no branch records.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(600)]

RunCli = Callable[..., subprocess.CompletedProcess[str]]

_SLUG = "fx-01M8BBBB"
_MISSION_BRANCH = f"kitty/mission-{_SLUG}"
_POLICY = json.dumps(
    {
        "orchestrator_id": "test-orch",
        "orchestrator_version": "0.0.1",
        "agent_family": "claude",
        "approval_mode": "full_auto",
        "sandbox_mode": "workspace_write",
        "network_mode": "none",
        "dangerous_flags": [],
    }
)
_WP = "---\nwork_package_id: WP01\ntitle: Example\ndependencies: []\n---\n\n## Activity Log\n\n- seed\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def _event(lane: str, from_lane: str, ordinal: int) -> str:
    return json.dumps(
        {
            "actor": "op",
            "at": f"2026-02-08T12:00:0{ordinal}+00:00",
            "event_id": f"01HXYZ00000000000000000{ordinal:03d}",
            "evidence": None,
            "execution_mode": "worktree",
            "mission_slug": _SLUG,
            "feature_slug": _SLUG,
            "force": True,
            "from_lane": from_lane,
            "reason": "seed",
            "review_ref": None,
            "to_lane": lane,
            "wp_id": "WP01",
        }
    )


def _write_folder(repo: Path, *, lane: str | None) -> None:
    """The Mission folder the root checkout holds: a WP file, and a status log putting WP01 in *lane*."""
    tasks = repo / "kitty-specs" / _SLUG / "tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / "WP01.md").write_text(_WP, encoding="utf-8")
    events = [_event("planned", "genesis", 1)]
    if lane == "for_review":
        events.append(_event("for_review", "planned", 2))
    if lane is not None:
        (tasks.parent / "status.events.jsonl").write_text("\n".join(events) + "\n", encoding="utf-8")


def _repo(tmp_path: Path, *, recorded: bool, lane: str | None) -> Path:
    """*recorded*: ``meta.json`` is committed on the Mission branch only. Otherwise no branch records the folder."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    if recorded:
        _git(repo, "switch", "-q", "-c", _MISSION_BRANCH)
        _write_folder(repo, lane=None)
        meta = {
            "mission_slug": _SLUG,
            "mission_id": "01M8BBBBBBBBBBBBBBBBBBBBBB",
            "mission_type": "software-dev",
            "target_branch": "main",
            "topology": "single_branch",
            "topology_source": "default",
            "topology_settled": True,
            "mission_branch": _MISSION_BRANCH,
        }
        (repo / "kitty-specs" / _SLUG / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "mission")
        _git(repo, "switch", "-q", "main")
    _write_folder(repo, lane=lane)  # the root checkout's own, untracked copy
    return repo


_VERBS: dict[str, tuple[str | None, str, tuple[str, ...]]] = {
    # verb: (the lane WP01 must be in to reach the write, the envelope code, the arguments)
    "transition": (None, "TRANSITION_REJECTED", ("--wp", "WP01", "--to", "planned", "--actor", "op", "--force", "--note", "r")),
    "start-implementation": ("planned", "TRANSITION_REJECTED", ("--wp", "WP01", "--actor", "op", "--policy", _POLICY)),
    "start-review": ("for_review", "TRANSITION_REJECTED", ("--wp", "WP01", "--actor", "op", "--policy", _POLICY)),
    "record-analysis": (None, "PLACEMENT_RESOLUTION_REQUIRED", ("--policy", _POLICY)),
}


@pytest.mark.parametrize("verb", sorted(_VERBS))
@pytest.mark.parametrize(("recorded", "refusal_code"), [(True, "PLANNING_CHECKOUT_MISSING"), (False, "MISSION_METADATA_UNRECORDED")])
def test_a_write_verb_envelopes_the_absent_metadata_refusal(tmp_path: Path, run_cli: RunCli, verb: str, recorded: bool, refusal_code: str) -> None:
    lane, envelope_code, arguments = _VERBS[verb]
    repo = _repo(tmp_path, recorded=recorded, lane=lane)
    refs_before = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    tree_before = _git(repo, "status", "--porcelain", "--untracked-files=all")

    result = run_cli(repo, "orchestrator-api", verb, "--mission", _SLUG, *arguments)

    assert result.returncode == 1, result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    envelope = json.loads(result.stdout)  # exactly one JSON document on stdout
    assert envelope["success"] is False
    assert envelope["error_code"] == envelope_code
    assert envelope["data"]["preflight_error_code"] == refusal_code
    assert envelope["data"]["message"].startswith(f"{refusal_code}: ")
    if verb == "record-analysis":
        assert envelope["data"]["mission_slug"] == _SLUG  # as on its other PLACEMENT_RESOLUTION_REQUIRED envelope
    if recorded:
        assert f"git switch {_MISSION_BRANCH}" in envelope["data"]["message"]  # the refusal's own remedy reaches the caller
    assert _git(repo, "for-each-ref", "--format=%(refname) %(objectname)") == refs_before  # nothing committed
    assert _git(repo, "status", "--porcelain", "--untracked-files=all") == tree_before  # nothing written
