"""I/O-port seam tests for ``runtime_bridge_io`` (#2531 WP05, FR-006; #2561 WP05).

Four independent concerns:

1. **Non-vacuousness checks** -- the seam actually defines every symbol the
   io cluster owns. That the bridge keeps no forwarder for them, and that the
   two public names are the very same objects on the bridge, is pinned by the
   acceptance gate ``tests/runtime/test_bridge_no_compat_delegates.py``.

2. **Focused unit tests (FR-006)** against the ports in isolation -- stubbing
   the underlying I/O (tmp_path fixtures, patches on this module's own
   names) rather than driving the real runtime. These pin the feature-runs
   index, template/pack discovery, run lifecycle, the OC builder, and
   ``gather_artifact_presence`` (T018).

3. **Seam patch-point tests** (``test_*_observes_a_patch_on_the_seam``): the
   io seam owns its helpers, so a patch on THIS module is the one patch
   point, and the seam's own callers observe it. Each test proves its fake ran.

4. The ``runtime_bridge`` re-exports and the absence of bridge forwarders are
   pinned by ``tests/runtime/test_bridge_no_compat_delegates.py``; the
   ``run_ref_cls`` call-site wiring by ``tests/next/test_runtime_bridge_unit.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from tests._support.mission_definition import record_mission_type
from runtime.next._internal_runtime import MissionRunRef
from runtime.next import runtime_bridge_io as io_seam
from runtime.next import runtime_bridge_guards as bridge_guards

# Module name the WP06 (FR-010/FR-011) diagnostics log under -- matches
# ``_logger = logging.getLogger(__name__)`` in ``runtime_bridge_io.py``.
_IO_SEAM_LOGGER_NAME = "runtime.next.runtime_bridge_io"

pytestmark = [pytest.mark.unit, pytest.mark.fast]

# ---------------------------------------------------------------------------
# 1. Non-vacuousness checks
# ---------------------------------------------------------------------------

# Every name the io cluster owns (the gate pins that the bridge defines none of
# them; this pins that the seam really does, so the gate cannot pass vacuously).
_SEAM_OWNED_NAMES = frozenset(
    {
        "_build_run_ref",
        "_mission_key_for_run_ref",
        "_existing_run_ref",
        "_start_ephemeral_query_run",
        "_resolve_run_dir_for_mission",
        "_build_operational_context_for_decision",
        "get_or_start_run",
        "build_operational_context_for_claim",
        "gather_artifact_presence",
        "load_feature_runs",
        "save_feature_runs",
        "_feature_runs_path",
    }
)


def test_seam_defines_every_owned_symbol() -> None:
    """Non-vacuousness check: the seam must actually define every name it owns."""
    for name in sorted(_SEAM_OWNED_NAMES):
        assert hasattr(io_seam, name), f"seam is missing owned symbol {name!r}"


def test_runtime_bridge_no_longer_owns_feature_runs_file_constants() -> None:
    """The move actually happened: the residual no longer defines the
    feature-runs-index leaf constants (``_feature_runs_path``,
    ``MISSION_RUNTIME_YAML``, ``MISSION_YAML``) -- they live solely on the
    seam now (mirrors the WP04 "only seam owns this import surface" check,
    scoped to this WP's leaf constants instead of a third-party package)."""
    from runtime.next import runtime_bridge as rb

    assert not hasattr(rb, "_feature_runs_path")
    assert not hasattr(rb, "MISSION_RUNTIME_YAML")
    assert not hasattr(rb, "MISSION_YAML")
    assert not hasattr(rb, "_FEATURE_RUNS_FILE")
    # KITTIFY_DIR lives on the I/O seam; the residual no longer defines it.
    assert not hasattr(rb, "KITTIFY_DIR")
    assert hasattr(io_seam, "KITTIFY_DIR")


# ---------------------------------------------------------------------------
# 2a. Feature-runs index port
# ---------------------------------------------------------------------------


def test_load_feature_runs_missing_file_returns_empty_dict(tmp_path: Path) -> None:
    assert io_seam.load_feature_runs(tmp_path / "does-not-exist.json") == {}


def test_load_feature_runs_malformed_json_returns_empty_dict(tmp_path: Path) -> None:
    path = tmp_path / "feature-runs.json"
    path.write_text("{not-json", encoding="utf-8")
    assert io_seam.load_feature_runs(path) == {}


def test_save_then_load_feature_runs_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "runtime" / "feature-runs.json"
    index: dict[str, io_seam._FeatureRunEntry] = {
        "042-test-feature": {
            "run_id": "01HRUNID000000000000000000",
            "run_dir": str(tmp_path / "runs" / "01HRUNID000000000000000000"),
            "mission_type": "software-dev",
            "mission_key": "software-dev",
            "mission_id": None,
            "mission_slug": "042-test-feature",
        }
    }
    io_seam.save_feature_runs(path, index)
    assert path.exists()
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk == index
    assert io_seam.load_feature_runs(path) == index


def test_feature_runs_path_composes_kittify_runtime_location(tmp_path: Path) -> None:
    assert io_seam._feature_runs_path(tmp_path) == tmp_path / ".kittify" / "runtime" / "feature-runs.json"


def test_build_run_ref_uses_mission_key() -> None:
    # Non-shared-temp-dir absolute sentinel (category B, test_no_tmp_paths_in_tests):
    # no real I/O happens against this path -- it is only echoed back as a string.
    ref = io_seam._build_run_ref(run_id="r1", run_dir="/fake-run-store/r1", mission_type="software-dev")
    assert ref.run_id == "r1"
    assert ref.run_dir == "/fake-run-store/r1"
    assert ref.mission_key == "software-dev"


def test_build_run_ref_honours_an_explicit_run_ref_cls() -> None:
    """The ``run_ref_cls=`` seam: the constructor passed in is the one called."""
    calls: list[dict[str, Any]] = []

    def factory(**kwargs: Any) -> MissionRunRef:
        calls.append(kwargs)
        return MissionRunRef(**kwargs)

    ref = io_seam._build_run_ref(run_id="r2", run_dir="runs/r2", mission_type="software-dev", run_ref_cls=factory)
    assert calls == [{"run_id": "r2", "run_dir": "runs/r2", "mission_key": "software-dev"}]
    assert ref.run_id == "r2"


def test_build_run_ref_falls_back_to_the_legacy_mission_type_keyword() -> None:
    seen: list[dict[str, Any]] = []

    class LegacyRunRef:
        def __init__(self, *, run_id: str, run_dir: str, mission_type: str) -> None:
            seen.append({"run_id": run_id, "run_dir": run_dir, "mission_type": mission_type})

    io_seam._build_run_ref(run_id="r3", run_dir="runs/r3", mission_type="software-dev", run_ref_cls=cast("Any", LegacyRunRef))
    assert seen == [{"run_id": "r3", "run_dir": "runs/r3", "mission_type": "software-dev"}]


def test_mission_key_for_run_ref_prefers_mission_key_then_default() -> None:
    ref_present = cast(MissionRunRef, SimpleNamespace(mission_key="software-dev"))
    assert io_seam._mission_key_for_run_ref(ref_present, default="fallback") == "software-dev"

    # Blank/whitespace-only mission_key falls through to the default -- the
    # sole remaining field (the retired cross-version `mission_type` fallback
    # was confirmed dead: the real MissionRunRef model only ever has
    # `mission_key`) -- see runtime_bridge_io.py.
    ref_blank = cast(MissionRunRef, SimpleNamespace(mission_key="  "))
    assert io_seam._mission_key_for_run_ref(ref_blank, default="fallback") == "fallback"

    ref_empty = cast(MissionRunRef, SimpleNamespace(mission_key=""))
    assert io_seam._mission_key_for_run_ref(ref_empty, default="fallback") == "fallback"


# ---------------------------------------------------------------------------
# 2b. Discovery cluster
# ---------------------------------------------------------------------------






















# ---------------------------------------------------------------------------
# 2b-org. Org tier -- Walk A wiring site 1 + Walk B (WP04, FR-008/FR-009,
# mission up-org-template-fsm-01M06F9K). Fixture layout mirrors WP03's
# ``tests/runtime/test_resolver_unit.py::_write_org_pack_config`` helper
# (kept as a local copy, not a cross-test-module import, so this file's
# fixtures stay self-contained).
# ---------------------------------------------------------------------------


def _write_org_pack_config(repo_root: Path, *, pack_name: str, local_path: Path) -> None:
    """Write a canonical ``charter_packs.org.packs[].local_path`` config.yaml entry."""
    config_dir = repo_root / ".kittify"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.yaml").write_text(
        "charter_packs:\n"
        "  org:\n"
        "    packs:\n"
        f"      - name: {pack_name}\n"
        f"        local_path: {local_path}\n",
        encoding="utf-8",
    )


def _write_runtime_mission_yaml(path: Path, *, key: str) -> None:
    """Write a minimal, schema-valid runtime mission.yaml at ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "mission:\n"
        f"  key: {key}\n"
        f"  name: {key.title()}\n"
        '  version: "1.0.0"\n'
        "steps:\n"
        "  - id: discover\n"
        "    title: Discover\n"
        "    prompt: Run discovery.\n",
        encoding="utf-8",
    )




















# ---------------------------------------------------------------------------
# 2b-org-parity. NFR-004/SC-008 cross-site org-tier position parity (T025).
# One pair of tests asserting the org tier sits at the identical relative
# position -- immediately below project/legacy, immediately above
# machine-global -- across all four sites this mission's org tier touches:
# doctrine/resolver.py + specify_cli/runtime/resolver.py (WP03), and FSM
# Walk A + Walk B (this WP). Position parity is verified functionally
# (which tier wins for identical fixtures across all four), not by
# asserting internal tier-list index equality -- Walk B's project_tiers
# list also has a `_project_config_pack_paths` slot between org and
# machine-global that the other three sites do not share (a pre-existing,
# out-of-scope divergence noted in FR-009's own docstring update above).
# ---------------------------------------------------------------------------






# ---------------------------------------------------------------------------
# 2d. Walk B de-silencing (WP06, FR-010/FR-011, IC-06, mission
# up-org-template-fsm-01M06F9K). Named diagnostics for a load failure
# (T031/T032) and a non-built-in tier shipping both sidecar files
# (T033/T034/T035), replacing what was previously total silence.
# ---------------------------------------------------------------------------










# ---------------------------------------------------------------------------
# 2c. Run lifecycle
# ---------------------------------------------------------------------------


def test_existing_run_ref_returns_none_when_slug_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io_seam, "load_feature_runs", lambda path: {})
    assert io_seam._existing_run_ref("missing-mission", tmp_path, "software-dev") is None


def test_existing_run_ref_raises_when_state_file_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """WP05 / FR-016: a live index entry whose ``state.json`` is gone is a loud
    ``RunStateMissing``, never ``None`` (which used to let the caller start a
    fresh run over the orphaned history)."""
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    monkeypatch.setattr(
        io_seam,
        "load_feature_runs",
        lambda path: {"042-mission": {"run_id": "r1", "run_dir": str(run_dir)}},
    )
    with pytest.raises(io_seam.RunStateMissing) as excinfo:
        io_seam._existing_run_ref("042-mission", tmp_path, "software-dev")
    assert excinfo.value.run_id == "r1"
    assert excinfo.value.error_code == "RUN_STATE_MISSING"


def test_existing_run_ref_builds_ref_when_state_file_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        io_seam,
        "load_feature_runs",
        lambda path: {
            "042-mission": {"run_id": "r1", "run_dir": str(run_dir), "mission_key": "software-dev"}
        },
    )
    ref = io_seam._existing_run_ref("042-mission", tmp_path, "software-dev")
    assert ref is not None
    assert ref.run_id == "r1"
    assert ref.mission_key == "software-dev"


def test_get_or_start_run_returns_existing_ref_without_starting_new_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """get_or_start_run must not call start_mission_run when a valid existing
    run is on record (mirrors the pre-extraction inline behavior)."""
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        io_seam,
        "load_feature_runs",
        lambda path: {
            "042-mission": {"run_id": "r1", "run_dir": str(run_dir), "mission_key": "software-dev"}
        },
    )

    def _should_not_start(**_kwargs: Any) -> Any:
        raise AssertionError("start_mission_run must not be called for an existing run")

    monkeypatch.setattr(io_seam, "start_mission_run", _should_not_start)

    ref = io_seam.get_or_start_run("042-mission", tmp_path, "software-dev")
    assert ref.run_id == "r1"


# ---------------------------------------------------------------------------
# 2d. OperationalContext (OC) builder
# ---------------------------------------------------------------------------


def test_resolve_run_dir_for_mission_none_when_no_run_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io_seam, "load_feature_runs", lambda path: {})
    assert io_seam._resolve_run_dir_for_mission(tmp_path, "042-mission") is None


def test_resolve_run_dir_for_mission_returns_recorded_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        io_seam,
        "load_feature_runs",
        lambda path: {"042-mission": {"run_dir": str(tmp_path / "runs" / "r1")}},
    )
    assert io_seam._resolve_run_dir_for_mission(tmp_path, "042-mission") == tmp_path / "runs" / "r1"












# ---------------------------------------------------------------------------
# 3. T018 — gather_artifact_presence
# ---------------------------------------------------------------------------


def _stub_guard_helpers(
    monkeypatch: pytest.MonkeyPatch,
    *,
    requirement_mapping_failures: list[str] | None = None,
    occurrence_gate_failures: list[str] | None = None,
    source_documented_count: int = 0,
    publication_approved: bool = False,
    has_raw_dependencies_field: bool = True,
) -> None:
    """Stub the compat-tracked guard helpers ``gather_artifact_presence``
    reaches via live lookup.

    ``_has_generated_docs`` is deliberately NOT stubbed here: it is not part
    of the WP02 compat guard's tracked inventory (nothing patches it in
    production code). A dedicated frozen guard
    (``test_reach_map_covers_the_full_grep_derived_inventory``) once grep-scanned
    the whole tests tree for any ``monkeypatch.setattr`` binding on
    ``runtime_bridge`` and failed if the bound name was not already a tracked
    symbol; that guard was retired in #3285. Tests
    that need ``has_generated_docs=True`` drive it with a real ``docs/*.md``
    file instead (see ``test_gather_artifact_presence_carries_generated_docs_flag``).
    """
    from runtime.next import runtime_bridge_composition as composition_seam

    monkeypatch.setattr(bridge_guards, "_check_requirement_mapping_ready", lambda feature_dir: requirement_mapping_failures or [])
    monkeypatch.setattr(bridge_guards, "_occurrence_gate_failures", lambda feature_dir: occurrence_gate_failures or [])
    monkeypatch.setattr(composition_seam, "_count_source_documented_events", lambda feature_dir: source_documented_count)
    monkeypatch.setattr(composition_seam, "_publication_approved", lambda feature_dir: publication_approved)
    monkeypatch.setattr(bridge_guards, "_has_raw_dependencies_field", lambda wp_file: has_raw_dependencies_field)


def test_gather_artifact_presence_reads_file_presence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_guard_helpers(monkeypatch)
    record_mission_type(tmp_path)  # the presence vocabulary is the recorded definition's
    (tmp_path / "spec.md").write_text("# Spec\n", encoding="utf-8")
    (tmp_path / "plan.md").write_text("# Plan\n", encoding="utf-8")
    (tmp_path / "wps.yaml").write_text("work_packages: []\n", encoding="utf-8")

    snapshot = io_seam.gather_artifact_presence(
        tmp_path, mission_family="software-dev", step_id="tasks-outline"

    )
    assert snapshot.present_artifacts == {"spec.md", "plan.md", "wps.yaml"}
    assert snapshot.blocking_artifact_names == {"wps.yaml"}
    assert snapshot.mission_family == "software-dev"
    assert snapshot.step_id == "tasks-outline"
    assert snapshot.legacy_step_id is None
    assert snapshot.status_facts["tasks_dir_is_dir"] is False
    assert snapshot.status_facts["wp_ids"] == ()

    # An org/project whole-file manifest override that predates wps.yaml never
    # lists it, yet the guard still requires it: presence must be gathered
    # anyway, or the guard reports a file that is on disk as missing (#2642).
    monkeypatch.setattr(io_seam, "_presence_filenames_for", lambda *_a, **_k: frozenset({"spec.md", "plan.md"}))
    overridden = io_seam.gather_artifact_presence(
        tmp_path, mission_family="software-dev", step_id="tasks-outline"

    )
    assert "wps.yaml" in overridden.present_artifacts
    # ...and the same holds for the finalize side's generated tasks.md.
    (tmp_path / "tasks.md").write_text("# Tasks\n", encoding="utf-8")
    finalize = io_seam.gather_artifact_presence(tmp_path, mission_family="software-dev", step_id="tasks-finalize")
    assert {"wps.yaml", "tasks.md"} <= finalize.present_artifacts


def test_gather_artifact_presence_reads_research_md_presence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Disk-backed revert-discipline pin (T001 step 4 / T004): exercises the
    real ``gather_artifact_presence`` function (not a hand-constructed
    ``ArtifactPresenceSnapshot``), so a revert of "research.md" from
    ``_PRESENCE_FILE_TAGS`` is actually detectable. RED today -- the file
    exists on disk, but ``_PRESENCE_FILE_TAGS`` does not include
    "research.md" yet, so ``present_artifacts`` comes back empty."""
    _stub_guard_helpers(monkeypatch)
    record_mission_type(tmp_path, "plan")  # the presence vocabulary is the recorded definition's
    (tmp_path / "research.md").write_text("# Research\n", encoding="utf-8")

    snapshot = io_seam.gather_artifact_presence(tmp_path, mission_family="plan", step_id="research")
    assert "research.md" in snapshot.present_artifacts


def test_gather_artifact_presence_reads_wp_lane_and_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_guard_helpers(monkeypatch, has_raw_dependencies_field=False)
    monkeypatch.setattr(io_seam, "get_wp_lane", lambda feature_dir, wp_id: "for_review")

    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    (tasks_dir / "WP01-writeside.md").write_text("# WP01\n", encoding="utf-8")

    snapshot = io_seam.gather_artifact_presence(
        tmp_path, mission_family="software-dev", step_id="implement", legacy_step_id="tasks_finalize"

    )
    assert "tasks_wp_files" in snapshot.present_artifacts
    assert snapshot.status_facts["tasks_dir_is_dir"] is True
    assert snapshot.status_facts["wp_ids"] == ("WP01",)
    assert snapshot.status_facts["wp_lane_raw"] == {"WP01": "for_review"}
    assert snapshot.status_facts["wp_dependencies_present"] == {"WP01": False}
    assert snapshot.legacy_step_id == "tasks_finalize"


def test_gather_artifact_presence_carries_research_facts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_guard_helpers(
        monkeypatch,
        source_documented_count=3,
        publication_approved=True,
    )
    snapshot = io_seam.gather_artifact_presence(tmp_path, mission_family="research", step_id="output")
    assert snapshot.status_facts["source_documented_count"] == 3
    assert snapshot.status_facts["publication_approved"] is True


def test_gather_artifact_presence_carries_generated_docs_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_guard_helpers(monkeypatch)
    docs_dir = tmp_path / "docs" / "guides"
    docs_dir.mkdir(parents=True)
    (docs_dir / "getting-started.md").write_text("# Getting started\n", encoding="utf-8")

    snapshot = io_seam.gather_artifact_presence(tmp_path, mission_family="documentation", step_id="generate")
    assert "generated_docs" in snapshot.present_artifacts
    assert snapshot.status_facts["has_generated_docs"] is True


def test_gather_artifact_presence_never_decides_only_gathers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sanity check on the FR-009 contract: the returned snapshot carries raw
    facts, not a pass/fail verdict -- there is no boolean "guards_passed" or
    similar decision field on the value object."""
    _stub_guard_helpers(monkeypatch, requirement_mapping_failures=["missing refs for WPs: WP01"])
    snapshot = io_seam.gather_artifact_presence(tmp_path, mission_family="software-dev", step_id="tasks_packages")
    assert snapshot.status_facts["requirement_mapping_failures"] == ("missing refs for WPs: WP01",)
    assert not hasattr(snapshot, "guards_passed")
    assert not hasattr(snapshot, "guard_failures")


# ---------------------------------------------------------------------------
# 3. Seam patch points: a patch on this module is observed by its own callers
# ---------------------------------------------------------------------------






def test_existing_run_ref_observes_a_patch_on_load_feature_runs_and_build_run_ref(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text("{}", encoding="utf-8")

    load_calls: list[Path] = []
    build_calls: list[dict[str, Any]] = []
    real_build_run_ref = io_seam._build_run_ref

    def _spy_load(path: Path) -> dict[str, Any]:
        load_calls.append(path)
        return {"042-mission": {"run_id": "r1", "run_dir": str(run_dir)}}

    def _spy_build(*, run_id: str, run_dir: str, mission_type: str) -> Any:
        build_calls.append({"run_id": run_id, "run_dir": run_dir, "mission_type": mission_type})
        # The real implementation was captured before the patch: calling the
        # patched name here would spy on itself and recurse forever.
        return real_build_run_ref(run_id=run_id, run_dir=run_dir, mission_type=mission_type)

    monkeypatch.setattr(io_seam, "load_feature_runs", _spy_load)
    monkeypatch.setattr(io_seam, "_build_run_ref", _spy_build)

    ref = io_seam._existing_run_ref("042-mission", tmp_path, "software-dev")

    assert load_calls == [io_seam._feature_runs_path(tmp_path)]
    assert build_calls == [{"run_id": "r1", "run_dir": str(run_dir), "mission_type": "software-dev"}]
    assert ref is not None






# ---------------------------------------------------------------------------
# WP06 (FR-018, B8): the built-in tier is the pack's missions directory
# ---------------------------------------------------------------------------




