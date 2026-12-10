"""A landing never changes another Mission's status files (#7930, after #7887).

The reconciliation gate judges the landing window ``base..target``: a change to another
Mission's ``status.json`` or ``status.events.jsonl`` FAILs with
``OTHER_MISSION_STATUS_CHANGED`` (and the run rolls back), even when an approved lane
authored the bytes, which is how #7887's rewrite passed blob attribution. Another
Mission's other planning files are not judged here (operator ruling 2026-11-29: status
files only).
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from specify_cli.consolidation.reconciliation import (
    OTHER_MISSION_STATUS_CHANGED,
    ApprovedLaneContent,
    ApprovedWpCommitSet,
    Divergence,
    LaneContribution,
    MergeOutcomeVerifier,
    VerifyStatus,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

OWN = "own-mission-01AAAAAA"
OTHER = "other-landed-01BBBBBB"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str | None], message: str) -> str:
    for rel, text in files.items():
        if text is None:
            _git(repo, "rm", "-q", rel)
            continue
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "commit.gpgsign", "false")
    _commit(
        root,
        {
            "README.md": "x\n",
            f"kitty-specs/{OTHER}/status.json": '{"mission_number": ""}\n',
            f"kitty-specs/{OTHER}/status.events.jsonl": "{}\n",
            f"kitty-specs/{OTHER}/spec.md": "# other\n",
        },
        "base: another Mission has landed",
    )
    return root


def _paths(divergence: Divergence) -> tuple[str, ...]:
    return tuple(change.path for change in divergence.other_mission_status)


def _claim(repo: Path, base: str, target: str) -> ApprovedWpCommitSet:
    """A production-shaped squash claim whose approved lane authored every landed blob."""
    changed = _git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=AM", f"{base}..{target}").splitlines()
    blobs = frozenset((path, _git(repo, "rev-parse", f"{target}:{path}")) for path in changed)
    return ApprovedWpCommitSet(
        approved={"WP01": ("a" * 40,)},
        manifest_wp_ids=frozenset({"WP01"}),
        excluded_window_base=base,
        enforce_closed_world=True,
        verify_reachability=False,
        mission_slug=OWN,
        planning_prefix=f"kitty-specs/{OWN}",
        authored_blobs=blobs,
    )


@pytest.mark.parametrize("filename", ["status.json", "status.events.jsonl"])
def test_landing_that_changes_another_missions_status_file_fails(repo: Path, filename: str) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/{filename}"
    target = _commit(repo, {"feature.py": "v1\n", rel: '{"mission_number": "263"}\n'}, "landing rewrites another Mission")

    result = MergeOutcomeVerifier(repo).verify(target, _claim(repo, base, target))

    assert result.status is VerifyStatus.FAIL
    assert result.divergence is not None
    assert _paths(result.divergence) == (rel,)
    assert OTHER_MISSION_STATUS_CHANGED in result.divergence.describe()
    assert rel in result.divergence.describe()


def test_landing_that_deletes_another_missions_status_file_fails(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/status.json"
    target = _commit(repo, {"feature.py": "v1\n", rel: None}, "landing deletes another Mission's snapshot")
    claim = replace(_claim(repo, base, target), authored_deletions=frozenset({rel}))

    result = MergeOutcomeVerifier(repo).verify(target, claim)

    assert result.status is VerifyStatus.FAIL
    assert result.divergence is not None and _paths(result.divergence) == (rel,)


def test_own_status_and_another_missions_planning_files_still_land(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    target = _commit(
        repo,
        {
            "feature.py": "v1\n",
            f"kitty-specs/{OWN}/status.json": "{}\n",
            f"kitty-specs/{OWN}/status.events.jsonl": "{}\n",
            f"kitty-specs/{OTHER}/spec.md": "# other, renamed term\n",
        },
        "landing: own status plus a cross-Mission spec edit",
    )

    result = MergeOutcomeVerifier(repo).verify(target, _claim(repo, base, target))

    assert result.status is VerifyStatus.PASS, result.divergence


def test_hand_built_claim_is_not_judged(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    target = _commit(repo, {f"kitty-specs/{OTHER}/status.json": "{}\n"}, "rewrite")
    claim = replace(_claim(repo, base, target), enforce_closed_world=False)

    assert MergeOutcomeVerifier(repo).verify(target, claim).status is VerifyStatus.PASS


def test_unreadable_window_refuses(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    target = _commit(repo, {"feature.py": "v1\n"}, "land")
    claim = _claim(repo, base, target)

    paths, refuse = MergeOutcomeVerifier(repo)._other_mission_status_divergence("refs/heads/no-such-branch", claim)

    assert paths == [] and refuse is not None and "another Mission's status" in refuse


def test_inherited_history_of_another_mission_is_not_this_landings_change(repo: Path) -> None:
    """A stacked Mission carries its base Mission's own status bytes (#6771 / #7560): exempt."""
    base = _git(repo, "rev-parse", "HEAD")
    status_rel = f"kitty-specs/{OTHER}/status.json"
    events_rel = f"kitty-specs/{OTHER}/status.events.jsonl"
    target = _commit(repo, {"feature.py": "v1\n", status_rel: '{"event_count": 2}\n', events_rel: None}, "landing carries the base Mission's history")
    inherited = frozenset({(status_rel, _git(repo, "rev-parse", f"{target}:{status_rel}"))})
    claim = replace(_claim(repo, base, target), pre_mission_blobs=inherited, pre_mission_deletions=frozenset({events_rel}))

    result = MergeOutcomeVerifier(repo).verify(target, claim)

    assert result.status is VerifyStatus.PASS, result.divergence


def test_own_coordination_alias_is_own_without_meta_on_disk(repo: Path) -> None:
    """A bare-slug coordination Mission's ``<slug>-<mid8>`` status pair is its own, read from the claim."""
    slug = "057-bare-coord"
    alias = f"{slug}-01ABCDEF"
    base = _git(repo, "rev-parse", "HEAD")
    target = _commit(repo, {f"kitty-specs/{alias}/status.json": "{}\n", f"kitty-specs/{alias}/status.events.jsonl": "{}\n"}, "own coordination status")
    assert not (repo / "kitty-specs" / slug / "meta.json").exists()
    claim = replace(_claim(repo, base, target), mission_slug=slug, planning_prefix=f".worktrees/{slug}-coord/kitty-specs/{alias}")

    result = MergeOutcomeVerifier(repo).verify(target, claim)

    assert result.status is VerifyStatus.PASS, result.divergence


def test_dry_run_forecast_reports_the_same_verdict(repo: Path) -> None:
    """#7244 parity: the forecast runs the check on the staged squash tree and on each landing ref."""
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/status.json"
    _git(repo, "checkout", "-q", "-b", "mission")
    landing = _commit(repo, {"feature.py": "v1\n", rel: '{"mission_number": "263"}\n'}, "mission rewrites another Mission")
    tree = _git(repo, "rev-parse", f"{landing}^{{tree}}")
    claim = _claim(repo, base, landing)
    verifier = MergeOutcomeVerifier(repo)

    squash = verifier.forecast_content_verdict(["mission"], claim, squashed_tree=tree)
    assert squash.status is VerifyStatus.FAIL
    assert squash.divergence is not None and _paths(squash.divergence) == (rel,)
    changes, refuse = verifier._forecast_other_mission_status(["mission"], claim, None)
    assert refuse is None and [change.path for change in changes] == [rel]


def test_forecast_of_a_ref_ignores_target_side_changes_it_lacks(repo: Path) -> None:
    """Another Mission that lands on the target after the Mission forked is not the Mission's change."""
    fork = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "mission")
    _commit(repo, {"feature.py": "v1\n"}, "mission work")
    _git(repo, "checkout", "-q", "main")
    target = _commit(repo, {f"kitty-specs/{OTHER}/status.json": '{"event_count": 9}\n'}, "the other Mission advances on the target")
    claim = replace(_claim(repo, fork, target), excluded_window_base=target)

    assert MergeOutcomeVerifier(repo)._forecast_other_mission_status(["mission"], claim, None) == ([], None)


# --- #7887 G4: the printed recovery depends on where the change sits and whether the target has the path.
# The executed proof is tests/integration/test_other_mission_status_recovery_7887.py; these pin the text.


def _recovery(divergence: Divergence) -> str:
    return divergence.describe().split("; ", 1)[1]


def test_recovery_for_an_added_file_removes_it_instead_of_restoring_it(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rel = "kitty-specs/third-mission/status.json"
    target = _commit(repo, {"feature.py": "v1\n", rel: "{}\n"}, "landing adds a third Mission's snapshot")

    result = MergeOutcomeVerifier(repo).verify("main", _claim(repo, base, target))

    assert result.divergence is not None
    recovery = _recovery(result.divergence)
    assert f"`git rm -q -- {rel}`" in recovery
    assert "git checkout" not in recovery, "the target has no such path to restore"
    assert f"`spec-kitty consolidate --mission {OWN}`" in recovery


def test_recovery_for_a_mission_branch_change_restores_from_the_named_target(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/status.json"
    target = _commit(repo, {"feature.py": "v1\n", rel: '{"mission_number": "263"}\n'}, "landing rewrites another Mission")

    result = MergeOutcomeVerifier(repo).verify("main", _claim(repo, base, target))

    assert result.divergence is not None
    recovery = _recovery(result.divergence)
    assert recovery.startswith("the Mission branch carries this change")
    assert f"`git checkout main -- {rel}`" in recovery and "<target>" not in recovery
    assert f"--to-branch kitty/mission-{OWN}`" in recovery, "the commit asserts it lands on the Mission branch"


def test_recovery_for_a_lane_carried_change_undoes_it_on_the_lane_and_reviews_again(repo: Path) -> None:
    """Restoring on the Mission branch cannot clear a change an approved lane carries: the lane brings it back."""
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/status.events.jsonl"
    target = _commit(repo, {"feature.py": "v1\n", rel: '{"rewritten": true}\n'}, "lane-a rewrites another Mission's log")
    blob = _git(repo, "rev-parse", f"{target}:{rel}")
    claim = replace(
        _claim(repo, base, target),
        path_contributions={rel: (LaneContribution(lane_id="lane-a", lane_commit=target, authored_blob=blob),)},
        approved_lane_content=(ApprovedLaneContent(lane_id="lane-a", wp_ids=("WP01",), ancestors=frozenset(), final_state={rel: blob}),),
    )

    result = MergeOutcomeVerifier(repo).verify("main", claim)

    assert result.divergence is not None
    recovery = _recovery(result.divergence)
    assert recovery.startswith("approved lane lane-a (WP01) carries this change")
    steps = re.findall(r"`([^`]+)`", recovery)
    assert steps == [
        f"spec-kitty agent tasks move-task WP01 --to in_progress --mission {OWN}",
        f"spec-kitty agent action implement WP01 --mission {OWN} --agent <agent>",
        f"git checkout main -- {rel}",
        f'spec-kitty safe-commit {rel} -m "Undo the change to another Mission\'s status file" --to-branch kitty/mission-{OWN}-lane-a',
        f"spec-kitty agent tasks move-task WP01 --to for_review --mission {OWN} --agent <agent>",
        f"spec-kitty consolidate --abort --mission {OWN}",
        f"spec-kitty consolidate --mission {OWN}",
    ]


def test_a_lane_deletion_counts_as_carried(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD")
    rel = f"kitty-specs/{OTHER}/status.json"
    target = _commit(repo, {"feature.py": "v1\n", rel: None}, "lane-a deletes another Mission's snapshot")
    claim = replace(
        _claim(repo, base, target),
        authored_deletions=frozenset({rel}),
        approved_lane_content=(ApprovedLaneContent(lane_id="lane-a", wp_ids=("WP01",), ancestors=frozenset(), final_state={rel: None}),),
    )

    result = MergeOutcomeVerifier(repo).verify("main", claim)

    assert result.divergence is not None
    recovery = _recovery(result.divergence)
    assert "approved lane lane-a (WP01)" in recovery and f"`git checkout main -- {rel}`" in recovery
