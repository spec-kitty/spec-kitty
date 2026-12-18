"""Regression tests for ULID mission_id minting at creation time (T019 / FR-201..FR-206).

Concurrency regression tests (WP01, mission
concurrent-template-config-race-4589-01M35M6B, OBL-1/OBL-2/OBL-3) are
appended at the end of this module -- see
``kitty-specs/concurrent-template-config-race-4589-01M35M6B/plan.md``
Section 8 for the full obligation table and revert matrix these pin, and
``kitty-specs/concurrent-template-config-race-4589-01M35M6B/tasks/WP01-concurrent-yaml-cache-race-fix.md``
for the binding WP-level construction notes.
"""

from __future__ import annotations

from contextlib import chdir, contextmanager
import json
import subprocess
import threading
from pathlib import Path

import pytest
from ulid import ULID

from specify_cli.core.mission_creation import create_mission_core
from tests._factories import provision_test_charter

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_CORE_MODULE = "specify_cli.core.mission_creation"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _init_git_repo(repo: Path) -> None:
    """Initialise a minimal git repo with .kittify and kitty-specs."""
    (repo / ".kittify").mkdir(exist_ok=True)
    (repo / "kitty-specs").mkdir(exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init", "--allow-empty"], cwd=repo, capture_output=True, check=True)
    # WP04 fail-closed follow-up: create_mission_core() hard-requires an
    # activated mission type; a bare git-init fixture never ran
    # `spec-kitty init`, so provision the same default charter surface here.
    provision_test_charter(repo)


def _mission_summary(slug: str) -> dict[str, str]:
    title = slug.replace("-", " ").strip() or "test mission"
    return {
        "friendly_name": title.title(),
        "purpose_tldr": f"Deliver {title} cleanly for the team.",
        "purpose_context": (
            f"This mission delivers {title} so product and engineering can move "
            "forward with a clear outcome and shared understanding."
        ),
    }


@contextmanager
def _patched_mission_creation_context(tmp_path: Path):
    """Patch side-effecting mission creation dependencies for identity tests."""
    with (
        chdir(tmp_path),
    ):
        yield


def _run_create(tmp_path: Path, slug: str) -> object:
    """Helper: call create_mission_core with standard mocks."""
    with _patched_mission_creation_context(tmp_path):
        return create_mission_core(tmp_path, slug, **_mission_summary(slug))


# ---------------------------------------------------------------------------
# T3.1 — mission_id minted at creation, ULID-shaped
# ---------------------------------------------------------------------------


def test_mission_id_minted_at_creation(tmp_path: Path) -> None:
    """create_mission_core writes a 26-char ULID mission_id to meta.json."""
    _init_git_repo(tmp_path)
    _run_create(tmp_path, "test-identity")

    mission_dir = next((tmp_path / "kitty-specs").iterdir())
    meta_path = mission_dir / "meta.json"
    assert meta_path.exists()
    meta = json.loads(meta_path.read_text())

    assert "mission_id" in meta
    assert isinstance(meta["mission_id"], str)
    assert len(meta["mission_id"]) == 26, (
        f"Expected 26-char ULID, got {meta['mission_id']!r}"
    )
    # Parses without exception — proves it is a valid ULID
    ULID.from_str(meta["mission_id"])


def test_mission_id_present_in_result_meta(tmp_path: Path) -> None:
    """MissionCreationResult.meta contains mission_id."""
    _init_git_repo(tmp_path)
    result = _run_create(tmp_path, "test-meta-identity")

    assert "mission_id" in result.meta
    assert len(result.meta["mission_id"]) == 26
    ULID.from_str(result.meta["mission_id"])


# ---------------------------------------------------------------------------
# T3.2 — mission_id is NOT derived from prefix scan
# ---------------------------------------------------------------------------


def test_mission_id_is_not_derived_from_prefix_scan(tmp_path: Path) -> None:
    """Two missions with different numeric prefixes get different, independent ULIDs."""
    _init_git_repo(tmp_path)
    result_a = _run_create(tmp_path, "feature-alpha")
    result_b = _run_create(tmp_path, "feature-beta")

    id_a = result_a.meta["mission_id"]
    id_b = result_b.meta["mission_id"]

    assert id_a != id_b, "Two distinct missions must have different mission_ids"
    # Both must parse as valid ULIDs
    ULID.from_str(id_a)
    ULID.from_str(id_b)


# ---------------------------------------------------------------------------
# T3.3 — Concurrent creates do not collide
# ---------------------------------------------------------------------------


def test_concurrent_creates_no_collision(tmp_path: Path) -> None:
    """Spawning two threads each creating a different slug yields two distinct mission_ids."""
    _init_git_repo(tmp_path)
    results: list[dict] = []
    errors: list[Exception] = []

    def create_and_capture(slug: str) -> None:
        try:
            result = create_mission_core(tmp_path, slug, **_mission_summary(slug))
            results.append(result.meta)
        except Exception as exc:
            errors.append(exc)

    with _patched_mission_creation_context(tmp_path):
        t1 = threading.Thread(target=create_and_capture, args=("concurrent-alpha",))
        t2 = threading.Thread(target=create_and_capture, args=("concurrent-beta",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

    assert not errors, f"Thread errors: {errors}"
    assert len(results) == 2
    id_0 = results[0]["mission_id"]
    id_1 = results[1]["mission_id"]
    assert id_0 != id_1, f"Collision detected: both missions got mission_id={id_0!r}"
    # Both must be valid ULIDs
    ULID.from_str(id_0)
    ULID.from_str(id_1)


# ---------------------------------------------------------------------------
# WP01 (mission concurrent-template-config-race-4589-01M35M6B) -- OBL-1/2/3
#
# Two module-level ruamel.yaml.YAML(typ="safe") singletons -- _YAML
# (mission_step_repository.py, "PRIMARY_SITE") and _LAYERED_YAML
# (mission_type_repository.py, "SECOND_SITE") -- are shared across every
# thread and call for the process's lifetime, feeding functools.cache-wrapped
# functions whose cache-miss path is not serialized. See plan.md Sections
# 6/8 for the full fix design and test-obligation table; this section pins
# OBL-1 (forced-interleave content correctness, distinct keys -- the 6a
# proof), OBL-2 (redundant-population count, same key -- the 6b proof), and
# OBL-3 (amended-SC-006 raise-never-degrade regression guard, ALREADY GREEN
# AT BASE -- not red-first, committed alongside the red obligations for
# review-diff cohesion only, per CL-008/plan.md Section 8b). OBL-5
# (cache_clear() mid-population, no deadlock) is added in the production-fix
# commit (T004) once 6b's lock exists to interact with.
# ---------------------------------------------------------------------------








class _CallCounter:
    """Thread-safe invocation counter (OBL-2's population-count assertions)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.count = 0

    def hit(self) -> None:
        with self._lock:
            self.count += 1




# ---------------------------------------------------------------------------
# OBL-1 -- forced-interleave content-correctness, DISTINCT cache keys
# (the 6a proof). Fix half isolated: 6a. Revert-cell behavior (plan.md
# Section 8c): Base red both sites; 6a+6b green both sites; 6a
# reverted/6b kept red both sites; 6b reverted/6a kept green both sites.
#
# Both cases use TWO DISTINCT PROJECTS (never one project with two mission
# types) so SECOND_SITE's own same-pack_context lock (6b) can never gate
# entry to this race. Pairing a long monkeypatch-forced pause with a thread
# that could block on ANY lock the paused thread holds is exactly the
# deadlock/false-red shape ARB-002 forbids (plan.md Section 8d item 3) --
# two distinct projects means BOTH PRIMARY_SITE's and SECOND_SITE's cache
# keys differ between the two threads, so neither site's lock (once 6b
# lands) ever has the paused thread holding it against the racer.
# ---------------------------------------------------------------------------






# ---------------------------------------------------------------------------
# OBL-2 -- redundant-population COUNT, SAME cache key (the 6b proof). Fix
# half isolated: 6b. Revert-cell behavior (plan.md Section 8c): Base red
# both sites (trivial "seam absent" reason); 6a+6b green both sites,
# count==1; 6a reverted/6b kept green both sites (6b alone still serializes
# to one population); 6b reverted/6a kept red both sites, count==2.
#
# Same project, both threads racing the SAME mission type -- deliberately a
# SAME-key race at both sites (mirrors OBL-4's own natural shape). No long
# monkeypatch pause is used here (only a threading.Barrier for simultaneous
# entry), so there is no ARB-002 deadlock risk: neither thread is ever made
# to hold a lock across a barrier the other thread needs.
# ---------------------------------------------------------------------------






# ---------------------------------------------------------------------------
# OBL-3 -- amended-SC-006 raise-not-degrade regression guard (CL-008). Fix
# half isolated: NONE -- a construction-invariant property. ALREADY GREEN AT
# BASE, both sites -- this is NOT red-first. functools.cache never stores a
# result for a raising call, and neither 6a nor 6b adds a catch-and-degrade
# branch anywhere on either site's population path (a ``with
# _lock_for(key):`` block does not suppress an exception raised inside it).
# Committed alongside the red OBL-1/OBL-2 obligations for review-diff
# cohesion only (plan.md Section 14), as a falsifiable regression guard
# against a future implementation mistake -- never as evidence of the
# corruption race.
# ---------------------------------------------------------------------------






# ---------------------------------------------------------------------------
# OBL-5 -- cache_clear() mid-population, no deadlock (NFR-003, spec.md Edge
# Cases). Fix half isolated: 6b (the per-key lock existing) interacting
# correctly with plan.md Section 5's cache-clear contract. Not applicable
# pre-fix (no lock exists yet to interact with cache_clear()) -- added here,
# in the production-fix commit, per the WP prompt's own deferral note (T002
# step 6 lists OBL-5 in the fact table but defers its concrete
# implementation to T004, since it needs 6b's lock to interact with).
# ---------------------------------------------------------------------------




