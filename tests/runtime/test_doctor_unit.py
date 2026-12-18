"""Tests for specify_cli.runtime.doctor -- global runtime health checks.

Covers:
- T029: Global runtime health check functions
- T031: Missing ~/.kittify/ detected (1A-11)
- T032: version.lock mismatch detected (1A-12)
- T033: Corrupted mission directory detected (1A-13)
- T034: Stale legacy assets counted (1A-10)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.runtime.doctor import (
    DoctorCheck,
    check_stale_legacy_assets,
)


# ---------------------------------------------------------------------------
# T029: DoctorCheck dataclass
# ---------------------------------------------------------------------------


pytestmark = [pytest.mark.unit, pytest.mark.git_repo]

class TestDoctorCheck:
    """DoctorCheck dataclass holds name, passed, message, severity."""

    def test_dataclass_fields(self) -> None:
        check = DoctorCheck(
            name="test_check",
            passed=True,
            message="All good",
            severity="info",
        )
        assert check.name == "test_check"
        assert check.passed is True
        assert check.message == "All good"
        assert check.severity == "info"

    def test_failed_check(self) -> None:
        check = DoctorCheck(
            name="failing", passed=False, message="Bad", severity="error"
        )
        assert check.passed is False
        assert check.severity == "error"


# ---------------------------------------------------------------------------
# T031: Missing ~/.kittify/ detected (1A-11)
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# T032: version.lock mismatch detected (1A-12)
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# T033: Corrupted mission directory detected (1A-13)
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# T034: Stale legacy assets counted (1A-10)
# ---------------------------------------------------------------------------


class TestCheckStaleLegacyAssets:
    """Count stale legacy shared assets in project .kittify/."""

    def test_counts_stale_legacy_assets(self, tmp_path: Path) -> None:
        """Stale legacy assets counted with migration recommendation (1A-10)."""
        project = tmp_path / "project"
        kittify = project / ".kittify"
        (kittify / "templates").mkdir(parents=True)
        (kittify / "templates" / "spec.md").write_text("stale")
        (kittify / "templates" / "plan.md").write_text("stale")

        check = check_stale_legacy_assets(project)
        assert not check.passed
        assert check.severity == "warning"
        assert "2 shared assets" in check.message
        assert "spec-kitty migrate" in check.message

    def test_no_kittify_directory(self, tmp_path: Path) -> None:
        """No .kittify/ directory passes the check."""
        project = tmp_path / "project"
        project.mkdir()
        check = check_stale_legacy_assets(project)
        assert check.passed
        assert check.severity == "info"
        assert "No .kittify/ directory" in check.message

    def test_no_stale_assets(self, tmp_path: Path) -> None:
        """Empty .kittify/ with no shared dirs/files passes."""
        project = tmp_path / "project"
        kittify = project / ".kittify"
        kittify.mkdir(parents=True)
        # config.yaml is not a shared asset
        (kittify / "config.yaml").write_text("agents:\n  available: []\n")

        check = check_stale_legacy_assets(project)
        assert check.passed
        assert check.severity == "info"
        assert "No stale shared assets" in check.message

    def test_counts_shared_files(self, tmp_path: Path) -> None:
        """AGENTS.md is counted as a shared file."""
        project = tmp_path / "project"
        kittify = project / ".kittify"
        kittify.mkdir(parents=True)
        (kittify / "AGENTS.md").write_text("# Agents")

        check = check_stale_legacy_assets(project)
        assert not check.passed
        assert "1 shared assets" in check.message

    def test_counts_multiple_shared_dirs(self, tmp_path: Path) -> None:
        """Multiple shared directories counted correctly."""
        project = tmp_path / "project"
        kittify = project / ".kittify"
        (kittify / "templates").mkdir(parents=True)
        (kittify / "templates" / "spec.md").write_text("stale")
        (kittify / "missions" / "software-dev").mkdir(parents=True)
        (kittify / "missions" / "software-dev" / "mission.yaml").write_text(
            "stale"
        )
        (kittify / "scripts").mkdir(parents=True)
        (kittify / "scripts" / "build.sh").write_text("stale")

        check = check_stale_legacy_assets(project)
        assert not check.passed
        assert "3 shared assets" in check.message

    def test_check_name(self, tmp_path: Path) -> None:
        """Check has the expected name."""
        project = tmp_path / "project"
        project.mkdir()
        check = check_stale_legacy_assets(project)
        assert check.name == "stale_legacy"


# ---------------------------------------------------------------------------
# T029: run_global_checks() aggregation
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# #4836: the template-fallback hint names the real charter.yaml key
# ---------------------------------------------------------------------------








