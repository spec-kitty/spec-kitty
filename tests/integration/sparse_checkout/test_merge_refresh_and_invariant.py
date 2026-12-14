"""WP05/T006/T007 — post-merge refresh and invariant assertion.

FR-013: After a successful mission→target merge, the primary checkout must be
refreshed against HEAD so any paths git left out (e.g. legacy sparse-checkout)
are restored before the housekeeping commit runs.

FR-014: After the refresh, ``git status --porcelain`` in the primary checkout
MUST report at most the status files that the immediately-following
``safe_commit`` is about to persist. Any other divergence is an invariant
violation and must raise a merge-specific error.

These tests drive ``_run_lane_based_consolidation_locked`` indirectly through
``_run_lane_based_consolidation`` with the heavy merge helpers patched out, so we can
verify the two git subprocess calls (``git reset --hard HEAD`` and
``git status --porcelain``) fire between ``integrate_mission_into_target`` and
``safe_commit``.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import typer

from kernel.git import GitPath, StatusEntry
from specify_cli.cli.commands.consolidate import _run_lane_based_consolidation
from specify_cli.consolidation.config import MergeStrategy
from specify_cli.lanes.compute import lane_created_branch
from tests._meta_write_support import ACCEPTED_META_FIELDS
from tests.lane_test_utils import commit_branch_implementation, create_lane_branches
from tests._support.git_cli import real_git_command
from tests.consolidation.executor_family import patch_executor_family
from tests.integration.test_merge_lane_planning_data_loss import _seed_wp_done_raw, _write_wp_file


pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=True,
        capture_output=True,
        text=True,
    )


def _seed_reviewed_wp01(repo: Path, feature_dir: Path, manifest: MagicMock) -> None:
    """Seed WP01 ``done`` on the real event log (#4764/T007), as an implemented, reviewed WP (#6715).

    ``_assert_mission_terminal_ready`` reads ``status.events.jsonl`` directly, so the log must hold
    WP01. The evidence axis also reads a recorded planning commit, WP01's declared ownership, a
    change to it on the lane branch and an independent approval stamped at that lane tip.
    """
    # #8176: a Mission no ref records is refused by the placement seam; record this one.
    meta = {"mission_slug": feature_dir.name, "mission_type": "software-dev", "target_branch": "main", **ACCEPTED_META_FIELDS}
    (feature_dir / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
    _write_wp_file(feature_dir, "WP01")
    _run(["git", "-C", str(repo), "add", "kitty-specs"])
    _run(["git", "-C", str(repo), "commit", "-m", "plan the mission"])
    # #5417: the approved lane needs its created branch (#5338 claim-time refusal).
    create_lane_branches(repo, manifest)
    lane_head = commit_branch_implementation(repo, manifest, lane_created_branch(manifest, "lane-a"), path="src/wp01.py")
    _seed_wp_done_raw(feature_dir, manifest.mission_slug, ["WP01"], lane_head=lane_head)


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _run(["git", "init", "-qb", "main", str(repo)])
    _run(["git", "-C", str(repo), "config", "user.email", "test@test.com"])
    _run(["git", "-C", str(repo), "config", "user.name", "Test"])
    _run(["git", "-C", str(repo), "config", "commit.gpgsign", "false"])
    (repo / "README.md").write_text("init\n")
    _run(["git", "-C", str(repo), "add", "."])
    _run(["git", "-C", str(repo), "commit", "-m", "init"])


class TestPostMergeRefreshAndInvariant:
    def _make_manifest(self, slug: str) -> MagicMock:
        manifest = MagicMock()
        # Lane naming is
        # keyed on lanes_manifest.mission_slug; keep it aligned with the real
        # slug.
        manifest.mission_slug = slug
        manifest.target_branch = "main"
        manifest.mission_branch = f"kitty/mission-{slug}"
        lane_a = MagicMock()
        lane_a.lane_id = "lane-a"
        lane_a.wp_ids = ["WP01"]
        lane_a.depends_on_lanes = ()
        manifest.lanes = [lane_a]
        return manifest

    def test_refresh_and_invariant_run_in_correct_order(self, tmp_path: Path) -> None:
        """FR-013/FR-014: refresh happens before done events, then status check, then safe_commit."""
        slug = "test-refresh-invariant"
        _init_git_repo(tmp_path)

        feature_dir = tmp_path / "kitty-specs" / slug
        feature_dir.mkdir(parents=True)

        manifest = self._make_manifest(slug)
        _seed_reviewed_wp01(tmp_path, feature_dir, manifest)

        lane_result = MagicMock()
        lane_result.success = True
        lane_result.errors = []

        mission_result = MagicMock()
        mission_result.success = True
        mission_result.commit = "abc1234"
        mission_result.errors = []

        call_log: list[str] = []
        ordered_calls: list[tuple[str, tuple[object, ...]]] = []

        def fake_run_command(cmd, *args, **kwargs):  # noqa: ANN001
            ordered_calls.append(("run_command", tuple(cmd)))
            if "reset" in cmd and "--hard" in cmd and "HEAD" in cmd:
                call_log.append("hard_refresh")
                return (0, "", "")
            if "merge-base" in cmd:
                return real_git_command(cmd, kwargs.get("cwd") or tmp_path)
            # #5668: the approval-bound claim resolves its base ref through the git probe
            # ({ref}^{{commit}}); an empty answer reads as "does not resolve" and refuses the claim,
            # and a made-up SHA reaches the real ``git rev-list --merges`` probe (#7886) and fails
            # closed. Ref lookups therefore run real git against the test repository (#7897, #7899).
            if "rev-parse" in cmd:
                return real_git_command(cmd, kwargs.get("cwd") or tmp_path)
            return (0, "", "")

        def fake_raw_porcelain(repo_root):  # noqa: ANN001
            call_log.append("status_check")
            # Clean working tree — no offending lines. The post-merge invariant
            # reads porcelain via _raw_porcelain_status.
            return (0, ())

        def fake_safe_commit(**kwargs):  # noqa: ANN001
            call_log.append("safe_commit")
            return True

        def fake_mark_wp_merged_done(*args, **kwargs):  # noqa: ANN001
            call_log.append("mark_done")

        def fake_guarded_reset_hard(*args, **kwargs):  # noqa: ANN001, ANN202
            # #5965/#5966: the post-merge `git reset --hard HEAD` now routes
            # through ``guarded_reset_hard`` (its own ``_git_ok``/``_run_git``
            # wrapper), not ``run_command``, so the ``fake_run_command`` reset
            # arm no longer fires. Record the refresh here, at the same ordering
            # point the production reset runs, so the FR-013 ordering assertion
            # still sees it.
            call_log.append("hard_refresh")
            return None

        stale_report = MagicMock()
        stale_report.findings = []
        gate_eval = MagicMock()
        gate_eval.overall_pass = True
        gate_eval.gates = []
        policy = MagicMock()
        policy.merge_gates = []

        patches = [
            patch("specify_cli.consolidation.entry_preflight.require_lanes_json", return_value=manifest),
            patch("specify_cli.consolidation.resolve.load_state", return_value=None),
            patch("specify_cli.consolidation.done_bookkeeping.save_state"),
            patch_executor_family("get_main_repo_root", return_value=tmp_path),
            patch("specify_cli.consolidation.executor.require_no_sparse_checkout"),
            patch("specify_cli.status.get_wp_lane", return_value="done"),
            patch("specify_cli.lanes.consolidation.consolidate_lane_into_mission", return_value=lane_result),
            patch("specify_cli.lanes.consolidation.integrate_mission_into_target", return_value=mission_result),
            patch("specify_cli.consolidation.done_bookkeeping._mark_wp_merged_done", side_effect=fake_mark_wp_merged_done),
            patch_executor_family("commit_merge_bookkeeping", side_effect=fake_safe_commit),
            patch("specify_cli.post_merge.stale_assertions.run_check", return_value=stale_report),
            patch("specify_cli.policy.merge_gates.evaluate_merge_gates", return_value=gate_eval),
            patch("specify_cli.policy.config.load_policy_config", return_value=policy),
            patch_executor_family("run_command", side_effect=fake_run_command),
            # WP10 (#2057): the post-merge hard refresh runs in the git_probes
            # seam; spy it into the same call log so the ordering assertion sees it.
            patch("specify_cli.consolidation.git_probes.run_command", side_effect=fake_run_command),
            # #5965/#5966: the reset itself now routes through ``guarded_reset_hard``;
            # spy it so the ordering assertion still observes the refresh.
            patch("specify_cli.consolidation.git_probes.guarded_reset_hard", side_effect=fake_guarded_reset_hard),
            patch("specify_cli.consolidation.phase_bookkeeping._raw_porcelain_status", side_effect=fake_raw_porcelain),
            patch_executor_family("_paths_have_status_changes", return_value=True),
            patch("specify_cli.consolidation.phase_finalize.has_remote", return_value=False),
            patch("specify_cli.consolidation.phase_finalize.cleanup_merge_workspace"),
            patch_executor_family("clear_state"),
            patch("specify_cli.consolidation.state.ConsolidationState"),
            patch(
                "specify_cli.consolidation.phase_advance._bake_mission_number_into_mission_branch",
                return_value=None,
            ),
            patch("specify_cli.consolidation.executor._check_mission_branch", return_value=(True, None)),
            patch("specify_cli.consolidation.phase_bookkeeping._assert_merged_wps_done_on_target"),
            patch("specify_cli.consolidation.phase_bookkeeping._assert_baseline_merge_commit_on_target"),
            patch("specify_cli.consolidation.executor._phase_reconcile_before_teardown"),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            _run_lane_based_consolidation(
                repo_root=tmp_path,
                mission_slug=slug,
                push=False,
                delete_branch=False,
                remove_worktree=False,
                strategy=MergeStrategy.SQUASH,
            )

        # Required ordering: hard_refresh → mark_done → status_check → safe_commit.
        assert "hard_refresh" in call_log, (
            f"FR-013: post-merge `git reset --hard HEAD` must fire; call_log={call_log}"
        )
        assert "mark_done" in call_log, "Merged WPs must be recorded as done after refresh"
        assert "status_check" in call_log, (
            f"FR-014: post-merge `git status --porcelain` must fire; call_log={call_log}"
        )
        assert "safe_commit" in call_log, "safe_commit must still fire after refresh/invariant"

        refresh_idx = call_log.index("hard_refresh")
        mark_done_idx = call_log.index("mark_done")
        status_idx = call_log.index("status_check")
        commit_idx = call_log.index("safe_commit")
        assert refresh_idx < mark_done_idx < status_idx < commit_idx, (
            f"Expected refresh → mark_done → status → safe_commit, got {call_log}"
        )

    def test_invariant_violation_aborts_before_safe_commit(self, tmp_path: Path) -> None:
        """FR-014: an unexpected diverging path aborts the merge before safe_commit."""
        slug = "test-invariant-violation"
        _init_git_repo(tmp_path)

        feature_dir = tmp_path / "kitty-specs" / slug
        feature_dir.mkdir(parents=True)

        manifest = self._make_manifest(slug)
        _seed_reviewed_wp01(tmp_path, feature_dir, manifest)

        lane_result = MagicMock()
        lane_result.success = True
        lane_result.errors = []

        mission_result = MagicMock()
        mission_result.success = True
        mission_result.commit = "abc1234"
        mission_result.errors = []

        call_log: list[str] = []

        def fake_run_command(cmd, *args, **kwargs):  # noqa: ANN001
            if "reset" in cmd and "--hard" in cmd and "HEAD" in cmd:
                call_log.append("hard_refresh")
                return (0, "", "")
            if "merge-base" in cmd:
                return real_git_command(cmd, kwargs.get("cwd") or tmp_path)
            # #5668: the approval-bound claim resolves its base ref through the git probe
            # ({ref}^{{commit}}); an empty answer reads as "does not resolve" and refuses the claim,
            # and a made-up SHA reaches the real ``git rev-list --merges`` probe (#7886) and fails
            # closed. Ref lookups therefore run real git against the test repository (#7897, #7899).
            if "rev-parse" in cmd:
                return real_git_command(cmd, kwargs.get("cwd") or tmp_path)
            return (0, "", "")

        def fake_raw_porcelain(repo_root):  # noqa: ANN001
            call_log.append("status_check")
            # Simulate an offending diverging path that is NOT one of the two
            # expected status files. This must trigger the invariant. The
            # post-merge invariant reads porcelain RAW via _raw_porcelain_status
            # so the leading status column is preserved.
            return (0, (StatusEntry(xy=" M", path=GitPath.parse("src/unexpected_file.py")),))

        def fake_safe_commit(**kwargs):  # noqa: ANN001
            call_log.append("safe_commit")
            return True

        stale_report = MagicMock()
        stale_report.findings = []
        gate_eval = MagicMock()
        gate_eval.overall_pass = True
        gate_eval.gates = []
        policy = MagicMock()
        policy.merge_gates = []

        patches = [
            patch("specify_cli.consolidation.entry_preflight.require_lanes_json", return_value=manifest),
            patch("specify_cli.consolidation.resolve.load_state", return_value=None),
            patch("specify_cli.consolidation.done_bookkeeping.save_state"),
            patch_executor_family("get_main_repo_root", return_value=tmp_path),
            patch("specify_cli.consolidation.executor.require_no_sparse_checkout"),
            patch("specify_cli.status.get_wp_lane", return_value="done"),
            patch("specify_cli.lanes.consolidation.consolidate_lane_into_mission", return_value=lane_result),
            patch("specify_cli.lanes.consolidation.integrate_mission_into_target", return_value=mission_result),
            patch("specify_cli.consolidation.done_bookkeeping._mark_wp_merged_done"),
            patch_executor_family("commit_merge_bookkeeping", side_effect=fake_safe_commit),
            patch("specify_cli.post_merge.stale_assertions.run_check", return_value=stale_report),
            patch("specify_cli.policy.merge_gates.evaluate_merge_gates", return_value=gate_eval),
            patch("specify_cli.policy.config.load_policy_config", return_value=policy),
            patch_executor_family("run_command", side_effect=fake_run_command),
            # WP10 (#2057): the post-merge hard refresh runs in the git_probes
            # seam; spy it into the same call log so the ordering assertion sees it.
            patch("specify_cli.consolidation.git_probes.run_command", side_effect=fake_run_command),
            patch("specify_cli.consolidation.phase_bookkeeping._raw_porcelain_status", side_effect=fake_raw_porcelain),
            patch("specify_cli.consolidation.phase_finalize.has_remote", return_value=False),
            patch("specify_cli.consolidation.phase_finalize.cleanup_merge_workspace"),
            patch_executor_family("clear_state"),
            patch("specify_cli.consolidation.state.ConsolidationState"),
            patch(
                "specify_cli.consolidation.phase_advance._bake_mission_number_into_mission_branch",
                return_value=None,
            ),
            patch("specify_cli.consolidation.executor._check_mission_branch", return_value=(True, None)),
            patch("specify_cli.consolidation.phase_bookkeeping._assert_merged_wps_done_on_target"),
            patch("specify_cli.consolidation.phase_bookkeeping._assert_baseline_merge_commit_on_target"),
            patch("specify_cli.consolidation.executor._phase_reconcile_before_teardown"),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            with pytest.raises(typer.Exit):
                _run_lane_based_consolidation(
                    repo_root=tmp_path,
                    mission_slug=slug,
                    push=False,
                    delete_branch=False,
                    remove_worktree=False,
                    strategy=MergeStrategy.SQUASH,
                )

        assert "status_check" in call_log, "status check must have run"
        assert "safe_commit" not in call_log, (
            "FR-014: safe_commit must NOT fire when invariant is violated; "
            f"call_log={call_log}"
        )
