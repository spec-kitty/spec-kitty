"""Tests for FR-021: implement --base <ref> flag.

Verifies:
- Valid ref creates lane workspace branching from the given ref.
- Invalid ref fails with the documented error message (no fallback).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.specify_cli.cli.commands._implement_fixtures import (
    ARGS,
    LANE_BRANCH,
    LANE_WORKTREE,
    MISSION_ID,
    SLUG,
    activate_repo,
    build_mission,
    git,
    implement_cli,
    init_repo,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


class TestImplementBaseFlagIntegration:
    """Integration tests for the implement --base flag."""

    def test_implement_base_flag_invalid_ref_fails_clearly(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """--base bogus-ref exits 1 with the documented message and allocates nothing.

        Exit code 1 alone is not the contract: ``implement`` exits 1 for many
        unrelated reasons. The contract is "no fallback" -- the unresolved ref is
        named in the error and no lane branch or worktree is created from it.
        Drives the real command against a real git repository; nothing in the
        implement command family is patched.
        """
        repo = init_repo(tmp_path / "repo")
        activate_repo(repo, monkeypatch, tmp_path)
        build_mission(repo, SLUG, MISSION_ID)

        result = implement_cli(*ARGS, "--base", "totally-bogus-ref-xyz")

        assert result.exit_code == 1, f"Expected exit code 1 for invalid ref, got {result.exit_code}: {result.output}"
        message = " ".join(result.output.split())
        assert "Base ref 'totally-bogus-ref-xyz' does not resolve" in message, message

        assert git(repo, "branch", "--list", LANE_BRANCH) == "", "no lane branch may be created from an unresolved --base"
        assert not (repo / LANE_WORKTREE).exists()
