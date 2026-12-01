"""#7794: a claim release must not erase the claim slots of a LATER claim.

``move-task --to planned`` releases the runtime claim: it appends an
``InnerStateChanged`` annotation with ``release_runtime_claim=True`` that clears
``agent``, ``shell_pid`` and ``shell_pid_created_at``. Up to
``spec-kitty-events`` 11.3.0 the shared reducer folded every annotation after
every transition, so that release also cleared the slots a LATER
``planned -> claimed`` transition set. After the supported rework flow
(implement, send back to ``planned``, implement again by another agent) the
reduced snapshot showed no live holder, and the ``move-task`` ownership guard
and the stale-claim liveness read both saw the work package as unowned.

The fix lives in ``spec-kitty-events`` (#299, #315, released in 11.5.0); core
consumes it through its lock. This test drives the real CLI through that flow.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.status import wp_snapshot_state
from tests.integration.cli_mission_fixture_7545 import create_mission, init_repo

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.regression, pytest.mark.timeout(1200)]


def test_reclaim_after_rollback_to_planned_owns_the_claim_slots(tmp_path: Path) -> None:
    repo, env = init_repo(tmp_path)
    mission = create_mission(repo, env, "rho", topology="single_branch")

    mission.run("agent", "action", "implement", "WP01", "--agent", "claude", "--mission", mission.slug, check=True)
    first = wp_snapshot_state(mission.feature_dir, "WP01") or {}
    assert first.get("agent") == "claude", first
    assert isinstance(first.get("shell_pid"), int), first

    feedback = tmp_path / "fb.md"
    feedback.write_text("# Feedback\n\nRework the module.\n", encoding="utf-8")
    mission.run(
        *("agent", "tasks", "move-task", "WP01", "--to", "planned", "--mission", mission.slug),
        *("--review-feedback-file", str(feedback)),
        check=True,
    )
    released = wp_snapshot_state(mission.feature_dir, "WP01") or {}
    assert released.get("lane") == "planned", released
    assert released.get("agent") is None, released
    assert released.get("shell_pid") is None, released

    mission.run("agent", "action", "implement", "WP01", "--agent", "codex", "--mission", mission.slug, check=True)
    reclaimed = wp_snapshot_state(mission.feature_dir, "WP01") or {}
    assert reclaimed.get("lane") in {"claimed", "in_progress"}, reclaimed
    assert reclaimed.get("agent") == "codex", reclaimed
    assert isinstance(reclaimed.get("shell_pid"), int), reclaimed
    assert reclaimed.get("shell_pid_created_at") is not None, reclaimed
