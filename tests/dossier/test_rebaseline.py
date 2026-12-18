"""Acceptance + unit tests for the one-time snapshot-hash re-baseline (WP05).

Covers FR-009 (recompute recorded snapshot hashes under the canonical
definition so unchanged content is not flagged divergent after the WP02
cutover) and NFR-003 (zero false-divergence across the local backlog).

Key invariants exercised:

- After re-baseline, a reconcile of *unchanged* content reads as PARITY
  (the recorded hash equals a freshly recomputed canonical snapshot hash).
- Content that *genuinely* changed after re-baseline still DIVERGES.
- The re-baseline is idempotent (safe to re-run) and read-only over source
  artifacts (respects the no-dirty-tree invariant #2263).

See: kitty-specs/dossier-parity-reconciler-01KXYXVP/spec.md (FR-009, NFR-003,
A-003) and tasks/WP05-rebaseline-migration.md (T019-T021).

``TestRebaselineOrgAwareness`` below covers a SEPARATE, later mission
(``cascade-org-inert-01M07E9P``, FR-003, WP01): making rebaseline consult a
configured org pack's ``expected-artifacts.yaml`` override by deriving
``repo_root`` per-snapshot inside ``rebaseline_snapshot_file``, instead of the
permanent ``Indexer(ManifestRegistry())`` (``repo_root=None``) that predates
it. See ``kitty-specs/cascade-org-inert-01M07E9P/spec.md`` (FR-003) and
``tasks/WP01-rebaseline-org-awareness.md``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from specify_cli.dossier.indexer import Indexer
from specify_cli.dossier.manifest import ManifestRegistry
from specify_cli.dossier.snapshot import compute_snapshot

pytestmark = [pytest.mark.unit, pytest.mark.fast]


# ── helpers ─────────────────────────────────────────────────────────────────


def _reconcile_parity_hash(feature_dir: Path, mission_type: str = "software-dev") -> str:
    """Freshly index + snapshot a feature dir; return its canonical parity hash.

    This is the exact pipeline the live drift/reconcile path uses
    (``Indexer.index_feature`` → ``compute_snapshot``), so equality with a
    recorded hash means a reconcile would read PARITY.
    """
    dossier = Indexer(ManifestRegistry()).index_feature(feature_dir, mission_type)
    return compute_snapshot(dossier).parity_hash_sha256


def _write_source_mission(feature_dir: Path) -> None:
    """Create a representative mission source tree (spec/plan/WP artifacts)."""
    feature_dir.mkdir(parents=True, exist_ok=True)
    (feature_dir / "spec.md").write_text("# Spec\n\nRequirements here.\n", encoding="utf-8")
    (feature_dir / "plan.md").write_text("# Plan\n\nImplementation plan.\n", encoding="utf-8")
    tasks = feature_dir / "tasks"
    tasks.mkdir(exist_ok=True)
    # A WP file with runtime-mutable frontmatter — WP01 hashes its static
    # projection, so raw-byte churn in lane/agent/history must not move the hash.
    (tasks / "WP01-first.md").write_text(
        "---\n"
        "work_package_id: WP01\n"
        "title: First work package\n"
        "dependencies: []\n"
        "subtasks:\n"
        "- T001\n"
        "lane: in_progress\n"
        "agent: claude\n"
        "shell_pid: '12345'\n"
        "---\n\n# WP01\n\nDo the first thing.\n",
        encoding="utf-8",
    )


def _record_old_form_snapshot(feature_dir: Path, mission_slug: str) -> Path:
    """Write a recorded snapshot in the retired bare-hex (pre-WP02) form.

    Models a snapshot persisted under the OLD concat-of-hashes formula: the
    per-artifact content hashes are joined and SHA256'd, yielding a *bare*
    64-hex digest (no ``sha256:`` prefix).
    """
    dossier = Indexer(ManifestRegistry()).index_feature(feature_dir, "software-dev")
    snapshot = compute_snapshot(dossier)
    data = snapshot.model_dump(mode="json")

    # Old formula: sha256 over the concatenation of the sorted component hashes.
    components = sorted(data.get("parity_hash_components", []))
    # noqa: TID251 — deliberately reproduces the RETIRED pre-WP02 concat/bare-hex
    # formula to model a legacy recorded snapshot; not the canonical hash.
    old_digest = hashlib.sha256("".join(components).encode("utf-8")).hexdigest()  # noqa: TID251
    assert not old_digest.startswith("sha256:")
    data["parity_hash_sha256"] = old_digest

    dossier_dir = feature_dir / ".kittify" / "dossiers" / mission_slug
    dossier_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = dossier_dir / "snapshot-latest.json"
    snapshot_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return snapshot_path


def _recorded_hash(snapshot_path: Path) -> str:
    return json.loads(snapshot_path.read_text(encoding="utf-8"))["parity_hash_sha256"]


# ── T019: acceptance — parity after re-baseline, divergence on real change ────


class TestRebaselineParity:
    def test_recompute_yields_canonical_prefixed_hash(self, tmp_path: Path) -> None:
        """Re-baseline rewrites a bare-hex recorded hash to the canonical form."""
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        old_hash = _recorded_hash(snapshot_path)
        assert not old_hash.startswith("sha256:")  # precondition: OLD form

        outcome = rebaseline_snapshot_file(snapshot_path)

        assert outcome.changed is True
        assert outcome.old_hash == old_hash
        assert outcome.new_hash.startswith("sha256:")
        # Persisted to disk.
        assert _recorded_hash(snapshot_path) == outcome.new_hash

    def test_unchanged_content_reconciles_as_parity(self, tmp_path: Path) -> None:
        """NFR-003: after re-baseline, unchanged content shows zero divergence."""
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        rebaseline_snapshot_file(snapshot_path)

        # A reconcile of the UNCHANGED source must equal the recorded hash.
        recorded = _recorded_hash(snapshot_path)
        reconciled = _reconcile_parity_hash(feature_dir)
        assert reconciled == recorded, "unchanged content must read as PARITY"

    def test_genuine_change_still_diverges(self, tmp_path: Path) -> None:
        """Content that genuinely changed after re-baseline must still diverge."""
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        rebaseline_snapshot_file(snapshot_path)
        recorded = _recorded_hash(snapshot_path)

        # Mutate a source artifact — a real content change.
        (feature_dir / "spec.md").write_text("# Spec\n\nDIFFERENT requirements.\n", encoding="utf-8")

        reconciled = _reconcile_parity_hash(feature_dir)
        assert reconciled != recorded, "genuine content change must DIVERGE"

    def test_wp_runtime_churn_does_not_diverge(self, tmp_path: Path) -> None:
        """Runtime-mutable WP frontmatter churn must NOT read as divergence.

        This is why the re-baseline recomputes from source under the canonical
        (WP01 projection) definition rather than transforming recorded raw-byte
        component hashes.
        """
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        rebaseline_snapshot_file(snapshot_path)
        recorded = _recorded_hash(snapshot_path)

        # Churn only runtime-mutable frontmatter (lane/agent/shell_pid/history).
        wp = feature_dir / "tasks" / "WP01-first.md"
        wp.write_text(
            "---\n"
            "work_package_id: WP01\n"
            "title: First work package\n"
            "dependencies: []\n"
            "subtasks:\n"
            "- T001\n"
            "lane: done\n"
            "agent: codex\n"
            "shell_pid: '99999'\n"
            "history:\n"
            "- at: '2026-07-20T00:00:00Z'\n"
            "  actor: system\n"
            "  action: churn\n"
            "---\n\n# WP01\n\nDo the first thing.\n",
            encoding="utf-8",
        )

        reconciled = _reconcile_parity_hash(feature_dir)
        assert reconciled == recorded, "runtime-state churn must not read as divergence"


# ── T020: idempotency + read-only-over-source ─────────────────────────────────


class TestRebaselineIdempotentAndReadOnly:
    def test_idempotent_second_run_is_noop(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        first = rebaseline_snapshot_file(snapshot_path)
        assert first.changed is True

        second = rebaseline_snapshot_file(snapshot_path)
        assert second.changed is False, "already-canonical snapshot must be a no-op"
        assert second.old_hash == second.new_hash == first.new_hash
        assert _recorded_hash(snapshot_path) == first.new_hash

    def test_already_canonical_is_left_untouched(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")
        rebaseline_snapshot_file(snapshot_path)

        before = snapshot_path.read_text(encoding="utf-8")
        outcome = rebaseline_snapshot_file(snapshot_path)
        after = snapshot_path.read_text(encoding="utf-8")

        assert outcome.changed is False
        assert before == after, "canonical snapshot must not be rewritten"

    def test_source_artifacts_are_not_mutated(self, tmp_path: Path) -> None:
        """#2263: the re-baseline must be read-only over source artifacts."""
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")

        source_files = sorted(p for p in feature_dir.rglob("*") if p.is_file() and ".kittify" not in p.parts)
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}  # noqa: TID251 — file-integrity check, not the dossier hash

        rebaseline_snapshot_file(snapshot_path)

        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}  # noqa: TID251 — file-integrity check, not the dossier hash
        assert before == after, "source artifacts must be untouched"

    def test_dry_run_does_not_write(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")
        before = snapshot_path.read_text(encoding="utf-8")

        outcome = rebaseline_snapshot_file(snapshot_path, dry_run=True)

        assert outcome.changed is True  # it WOULD change
        assert outcome.new_hash.startswith("sha256:")
        assert snapshot_path.read_text(encoding="utf-8") == before, "dry-run must not write"


# ── T021: verify across a representative backlog slice (NFR-003) ──────────────


class TestRebaselineBacklog:
    def test_discovers_recorded_snapshots(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import iter_recorded_snapshot_files

        slugs = ["062-alpha", "063-beta", "064-gamma"]
        for slug in slugs:
            feature_dir = tmp_path / slug
            _write_source_mission(feature_dir)
            _record_old_form_snapshot(feature_dir, slug)

        found = list(iter_recorded_snapshot_files(tmp_path))
        assert len(found) == len(slugs)
        assert all(p.name == "snapshot-latest.json" for p in found)

    def test_backlog_zero_false_divergence(self, tmp_path: Path) -> None:
        """NFR-003: across a representative backlog, unchanged content is PARITY."""
        from specify_cli.dossier.rebaseline import rebaseline_recorded_snapshots

        slugs = ["062-alpha", "063-beta", "064-gamma", "065-delta"]
        feature_dirs = {}
        for slug in slugs:
            feature_dir = tmp_path / slug
            _write_source_mission(feature_dir)
            _record_old_form_snapshot(feature_dir, slug)
            feature_dirs[slug] = feature_dir

        outcomes = rebaseline_recorded_snapshots(tmp_path)

        assert len(outcomes) == len(slugs)
        assert all(o.changed for o in outcomes)
        assert all(o.error is None for o in outcomes)

        # Zero false-divergence: every mission reconciles as PARITY unchanged.
        divergent = []
        for o in outcomes:
            reconciled = _reconcile_parity_hash(feature_dirs[o.mission_slug])
            if reconciled != o.new_hash:
                divergent.append(o.mission_slug)
        assert divergent == [], f"false-divergence on: {divergent}"

    def test_backlog_dry_run_reports_without_writing(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import rebaseline_recorded_snapshots

        slug = "062-alpha"
        feature_dir = tmp_path / slug
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, slug)
        before = snapshot_path.read_text(encoding="utf-8")

        outcomes = rebaseline_recorded_snapshots(tmp_path, dry_run=True)

        assert len(outcomes) == 1
        assert outcomes[0].changed is True
        assert snapshot_path.read_text(encoding="utf-8") == before


# ── Fail-closed error branches (each returns error + changed=False, no write) ─


class TestRebaselineErrorBranches:
    """Every rebaseline failure is captured (error set, changed=False) and never
    rewrites the recorded snapshot — the sweep must not abort or silently pass.
    """

    def test_unreadable_snapshot_is_error_and_left_untouched(self, tmp_path: Path) -> None:
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        dossier_dir = tmp_path / "042-broken" / ".kittify" / "dossiers" / "042-broken"
        dossier_dir.mkdir(parents=True)
        snapshot_path = dossier_dir / "snapshot-latest.json"
        snapshot_path.write_text("{ this is not valid json", encoding="utf-8")
        before = snapshot_path.read_text(encoding="utf-8")

        outcome = rebaseline_snapshot_file(snapshot_path)

        assert outcome.error == "unreadable_snapshot"
        assert outcome.changed is False
        assert snapshot_path.read_text(encoding="utf-8") == before  # not rewritten

    def test_source_missing_is_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        import specify_cli.dossier.rebaseline as rb
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")
        before = snapshot_path.read_text(encoding="utf-8")

        # Simulate the source tree having vanished between discovery and re-index.
        monkeypatch.setattr(rb, "_resolve_feature_dir", lambda _p: tmp_path / "gone")

        outcome = rebaseline_snapshot_file(snapshot_path)

        assert outcome.error == "source_missing"
        assert outcome.changed is False
        assert snapshot_path.read_text(encoding="utf-8") == before  # not rewritten

    def test_reindex_failure_is_error_and_does_not_write(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import specify_cli.dossier.rebaseline as rb
        from specify_cli.dossier.rebaseline import rebaseline_snapshot_file

        feature_dir = tmp_path / "042-example-mission"
        _write_source_mission(feature_dir)
        snapshot_path = _record_old_form_snapshot(feature_dir, "042-example-mission")
        before = snapshot_path.read_text(encoding="utf-8")

        def _boom(_dossier):
            raise RuntimeError("indexer exploded")

        monkeypatch.setattr(rb, "compute_snapshot", _boom)

        outcome = rebaseline_snapshot_file(snapshot_path)

        assert outcome.error is not None
        assert outcome.error.startswith("reindex_failed")
        assert outcome.changed is False
        assert snapshot_path.read_text(encoding="utf-8") == before  # not rewritten

    def test_rebaseline_skips_one_mission_on_malformed_manifest(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """WP01 (FR-016, AS5): one bad mission must not abort the backlog sweep.

        Exercises rebaseline.py's own ``except Exception`` ("one bad mission must
        not abort the backlog sweep"). One of two missions records a malformed
        definition (``mission-type/`` whose definition file does not parse): the
        re-index raises for that mission only, captured as a per-mission
        ``error="reindex_failed: ..."``, and the other mission's outcome is
        unaffected (the sweep continues).
        """
        from specify_cli.dossier.rebaseline import rebaseline_recorded_snapshots

        good_slug = "062-alpha-good"
        bad_slug = "062-beta-bad"
        good_dir = tmp_path / good_slug
        bad_dir = tmp_path / bad_slug
        _write_source_mission(good_dir)
        _write_source_mission(bad_dir)
        _record_old_form_snapshot(good_dir, good_slug)
        _record_old_form_snapshot(bad_dir, bad_slug)
        malformed = bad_dir / "mission-type"
        malformed.mkdir()
        (malformed / "typo-fixture.mission-type.yaml").write_text("schema_version: [unclosed\n", encoding="utf-8")

        outcomes = rebaseline_recorded_snapshots(tmp_path)

        assert len(outcomes) == 2
        by_slug = {o.mission_slug: o for o in outcomes}

        bad_outcome = by_slug[bad_slug]
        assert bad_outcome.error is not None
        assert bad_outcome.error.startswith("reindex_failed")
        assert bad_outcome.changed is False

        good_outcome = by_slug[good_slug]
        assert good_outcome.error is None  # sweep continued past the bad mission


# ── FR-003 (cascade-org-inert-01M07E9P, WP01): org-awareness ──────────────────
#
# T001 investigation finding (see rebaseline.py's ``_derive_repo_root``
# docstring for the full evidence trail): every production writer of a
# recorded dossier snapshot resolves ``feature_dir``/``repo_root`` through
# ``locate_project_root()`` (or the placement seam's PRIMARY-partition
# ``TASKS_INDEX`` kind) -- both fold worktree paths back to the MAIN/primary
# checkout. ``.kittify/dossiers/`` is also gitignored, so a worktree checkout
# never inherits one via git either. Outcome (a): worktrees never carry their
# own dossier snapshots, so derivation (B) -- ``repo_root =
# feature_dir.parent.parent``, per-snapshot -- is correct as specced, with a
# fail-safe fallback (``repo_root=None``) when the fixed
# ``<repo_root>/kitty-specs/<slug>/...`` layout is not recognized.


def _write_org_pack_config(repo_root: Path, *, packs: list[tuple[str, Path]]) -> None:
    """Write ``<repo_root>/.kittify/config.yaml`` with a ``doctrine.org.packs``
    registry -- mirrors ``tests/dossier/test_manifest.py``'s helper of the
    same name/shape (duplicated locally to keep this owned test file
    self-contained rather than cross-importing another test module's
    private helper).
    """
    config_dir = repo_root / ".kittify"
    config_dir.mkdir(parents=True, exist_ok=True)
    lines: list[str] = ["charter_packs:", "  org:", "    packs:"]
    for name, local_path in packs:
        lines.append(f"      - name: {name}")
        lines.append(f"        local_path: {local_path}")
    (config_dir / "config.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_org_manifest(org_root: Path, mission_type: str, data: dict) -> None:
    """Write ``<org_root>/missions/<mission_type>/expected-artifacts.yaml`` (raw-root shape)."""
    target_dir = org_root / "missions" / mission_type
    target_dir.mkdir(parents=True, exist_ok=True)
    yaml = YAML()
    yaml.default_flow_style = False
    with (target_dir / "expected-artifacts.yaml").open("w") as fh:
        yaml.dump(data, fh)


_ORG_REQUIRED_KEY = "policy.org-required"


def _org_manifest_data(manifest_version: str) -> dict:
    """An org-tier manifest declaring one extra required artifact absent from
    every fixture mission tree built by ``_write_source_mission`` -- so its
    presence as a "ghost" (``is_present=False``) entry in the rebaselined
    snapshot's ``artifact_summaries`` is a direct, non-inert proof that
    ``load_manifest`` actually consulted the org pack (not merely that a
    ``repo_root`` parameter is now threaded through unused).
    """
    return {
        "schema_version": "1.0",
        "mission_type": "software-dev",
        "manifest_version": manifest_version,
        "required_always": [
            {
                "artifact_key": _ORG_REQUIRED_KEY,
                "artifact_class": "policy",
                "path_pattern": "org-policy.md",
                "blocking": True,
            }
        ],
    }


def _snapshot_artifact_keys(snapshot_path: Path) -> set[str]:
    data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    return {a["artifact_key"] for a in data["artifact_summaries"]}


