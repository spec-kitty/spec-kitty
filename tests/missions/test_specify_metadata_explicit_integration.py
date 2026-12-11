"""Tests that ``get_feature_target_branch`` reads an explicit ``target_branch`` from ``meta.json``
and falls back to the default for a legacy file without one.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox]  # non_sandbox: trampoline bug: subprocess
# Get repo root for Python module invocation
REPO_ROOT = Path(__file__).resolve().parents[2]

# ============================================================================
# Helper Functions
# ============================================================================

def init_test_repo(tmp_path: Path) -> Path:
    """Initialize test git repository (minimal setup for testing)."""
    repo = tmp_path / "repo"
    repo.mkdir()

    # Initialize git
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    # Create minimal .kittify structure (not using spec-kitty init to avoid interactive prompts)
    kittify = repo / ".kittify"
    kittify.mkdir()

    # Create minimal config
    import yaml
    config = {
        "vcs": {"type": "git"},
        "agents": {
            "available": ["claude"],
        }
    }
    (kittify / "config.yaml").write_text(yaml.dump(config))

    # Create minimal metadata
    metadata = {
        "spec_kitty": {
            "version": "0.13.8",
            "initialized_at": "2026-01-29T00:00:00Z"
        }
    }
    (kittify / "metadata.yaml").write_text(yaml.dump(metadata))

    # Create initial commit
    (repo / "README.md").write_text("# Test Repo\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    return repo

# ============================================================================
# Tests for Explicit Metadata Fields
# ============================================================================

def test_get_feature_target_branch_reads_explicit_value(tmp_path):
    """Test that get_feature_target_branch reads the explicit value.

    Validates:
    - Function reads from meta.json
    - Returns explicit value (not default)
    - Works for both "main" and "2.x"
    """
    from specify_cli.core.paths import get_feature_target_branch

    repo = init_test_repo(tmp_path)

    # Create feature with explicit target_branch
    mission_slug = "005-explicit-test"
    feature_dir = repo / "kitty-specs" / mission_slug
    feature_dir.mkdir(parents=True)

    meta = {
        "feature_number": "005",
        "slug": mission_slug,
        "created_at": "2026-01-29T00:00:00Z",
        "target_branch": "custom-branch",  # Non-standard value
        "vcs": "git",
    }
    meta_file = feature_dir / "meta.json"
    meta_file.write_text(json.dumps(meta, indent=2) + "\n")

    # Read value using function
    target = get_feature_target_branch(repo, mission_slug)

    # Should return explicit value, not default
    assert target == "custom-branch", "Should read explicit target_branch value"

def test_legacy_features_still_work_with_default(tmp_path):
    """Test backward compatibility for features created before this fix.

    Validates:
    - Features without target_branch still work
    - get_feature_target_branch returns "main" as safe default
    - No crashes or errors
    """
    from specify_cli.core.paths import get_feature_target_branch

    repo = init_test_repo(tmp_path)

    # Create legacy feature WITHOUT target_branch (pre-0.13.8 style)
    mission_slug = "006-legacy-feature"
    feature_dir = repo / "kitty-specs" / mission_slug
    feature_dir.mkdir(parents=True)

    meta = {
        "feature_number": "006",
        "slug": mission_slug,
        "created_at": "2026-01-29T00:00:00Z",
        # NO target_branch field (legacy)
        # NO vcs field (legacy)
    }
    meta_file = feature_dir / "meta.json"
    meta_file.write_text(json.dumps(meta, indent=2) + "\n")

    # Should return safe default
    target = get_feature_target_branch(repo, mission_slug)

    assert target == "main", "Legacy features should default to 'main'"

def test_explicit_fields_prevent_ambiguity(tmp_path):
    """Test that explicit fields make behavior predictable.

    Validates:
    - No guessing about target branch
    - No environment-dependent behavior
    - Configuration is self-documenting
    """
    repo = init_test_repo(tmp_path)

    # Create two features with different targets
    for feature_num, target in [("007", "main"), ("008", "2.x")]:
        mission_slug = f"{feature_num}-feature"  # 007-feature, 008-feature
        feature_dir = repo / "kitty-specs" / mission_slug
        feature_dir.mkdir(parents=True)

        meta = {
            "feature_number": feature_num,
            "slug": mission_slug,
            "created_at": "2026-01-29T00:00:00Z",
            "target_branch": target,  # EXPLICIT
            "vcs": "git",
        }
        meta_file = feature_dir / "meta.json"
        meta_file.write_text(json.dumps(meta, indent=2) + "\n")

    # Read both features
    from specify_cli.core.paths import get_feature_target_branch

    target_007 = get_feature_target_branch(repo, "007-feature")
    target_008 = get_feature_target_branch(repo, "008-feature")

    # Behavior should be deterministic and clear
    assert target_007 == "main", "Feature 007 explicitly targets main"
    assert target_008 == "2.x", "Feature 008 explicitly targets 2.x"

    # Can determine routing just by reading meta.json (no guessing)
    meta_007 = json.loads((repo / "kitty-specs/007-feature/meta.json").read_text())
    meta_008 = json.loads((repo / "kitty-specs/008-feature/meta.json").read_text())

    assert meta_007["target_branch"] == "main", "Visible in metadata"
    assert meta_008["target_branch"] == "2.x", "Visible in metadata"

def test_comparison_implicit_vs_explicit(tmp_path):
    """Test demonstrating the difference between implicit and explicit defaults.

    This test documents WHY the fix matters.

    Before (IMPLICIT - BAD):
    - target_branch: missing → defaults to "main" (invisible)
    - vcs: missing → defaults to "git" (invisible)
    - Debugging: Can't tell if unset or set to default
    - Dual-branch: Can't see which features target which branch

    After (EXPLICIT - GOOD):
    - target_branch: "main" → visible in meta.json
    - vcs: "git" → visible in meta.json
    - Debugging: Can see config by reading file
    - Dual-branch: Can grep for target_branch: "2.x"
    """
    from specify_cli.core.paths import get_feature_target_branch

    repo = init_test_repo(tmp_path)

    # Implicit style (legacy - BAD)
    legacy_dir = repo / "kitty-specs/011-implicit"
    legacy_dir.mkdir(parents=True)
    legacy_meta = {
        "feature_number": "011",
        "slug": "011-implicit",
        "created_at": "2026-01-29T00:00:00Z",
        # NO target_branch
        # NO vcs
    }
    (legacy_dir / "meta.json").write_text(json.dumps(legacy_meta, indent=2) + "\n")

    # Explicit style (new - GOOD)
    explicit_dir = repo / "kitty-specs/012-explicit"
    explicit_dir.mkdir(parents=True)
    explicit_meta = {
        "feature_number": "012",
        "slug": "012-explicit",
        "created_at": "2026-01-29T00:00:00Z",
        "target_branch": "main",  # EXPLICIT
        "vcs": "git",  # EXPLICIT
    }
    (explicit_dir / "meta.json").write_text(json.dumps(explicit_meta, indent=2) + "\n")

    # Both return same value (function defaults missing field to "main")
    target_implicit = get_feature_target_branch(repo, "011-implicit")
    target_explicit = get_feature_target_branch(repo, "012-explicit")

    assert target_implicit == "main"
    assert target_explicit == "main"

    # BUT: Only explicit one is visible in meta.json
    legacy_raw = json.loads((legacy_dir / "meta.json").read_text())
    explicit_raw = json.loads((explicit_dir / "meta.json").read_text())

    assert "target_branch" not in legacy_raw, "Implicit: field missing"
    assert "target_branch" in explicit_raw, "Explicit: field visible"

    # Explicit is better for debugging and clarity
    # You can grep: grep -r '"target_branch": "2.x"' kitty-specs/
    # With implicit, you can't tell which features target which branch
