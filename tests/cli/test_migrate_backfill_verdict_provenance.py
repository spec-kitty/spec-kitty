"""``spec-kitty migrate backfill-verdict-provenance``: the direct repair for a stranded verdict (#8098).

``spec-kitty upgrade`` no longer runs the verdict-provenance backfill on a project recorded at
3.2.7 or later (its migration was removed below the upgrade floor and the ledger settles it), so
the ``accept`` advisory now names this command. These tests drive the real typer app over a git
repository holding one Mission with a stranded verdict: the repair clears what ``accept`` reports,
``--dry-run`` writes nothing, and a re-run is a no-op.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from specify_cli.cli.commands.accept import _stranded_verdict_provenance_note
from specify_cli.cli.commands.migrate_cmd import app as migrate_app
from specify_cli.review.artifacts import ReviewCycleArtifact

pytestmark = [pytest.mark.unit, pytest.mark.git_repo]

_CMD = "backfill-verdict-provenance"
_SLUG = "stranded-verdict-01JRDACC"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def mission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project with one Mission whose WP01 carries a legacy ``rejected`` verdict and no event."""
    repo = tmp_path / "repo"
    (repo / ".kittify").mkdir(parents=True)
    feature_dir = repo / "kitty-specs" / _SLUG
    feature_dir.mkdir(parents=True)
    (feature_dir / "meta.json").write_text(json.dumps({"mission_slug": _SLUG, "mission_id": "01JRDACCEPTPROV0000000000"}), encoding="utf-8")
    review = feature_dir / "tasks" / "WP01-demo" / "review-cycle-1.md"
    ReviewCycleArtifact(
        cycle_number=1, wp_id="WP01", mission_slug=_SLUG, reviewer_agent="reviewer-renata", reviewed_at="2026-01-01T00:00:00+00:00", body="# Review\n"
    ).write(review)
    review.write_text(f"---\nverdict: rejected\n{review.read_text(encoding='utf-8')[4:]}", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false", "add", "-A")
    _git(repo, "-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    monkeypatch.chdir(repo)
    return feature_dir


def _run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(migrate_app, [_CMD, *args])
    return result.exit_code, result.output


def test_the_repair_clears_the_accept_advisory_and_is_idempotent(mission: Path) -> None:
    assert _stranded_verdict_provenance_note(mission) is not None

    code, output = _run("--mission", _SLUG, "--json")

    assert code == 0, output
    payload = json.loads(output)
    assert payload["success"] is True
    assert payload["missions"] == [{"mission": _SLUG, "status": "backfilled", "wp_ids": ["WP01"], "warnings": [], "error": None}]
    assert _stranded_verdict_provenance_note(mission) is None
    events = (mission / "status.events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(events) == 1 and json.loads(events[0])["review_result"]["verdict"]

    code, output = _run("--mission", _SLUG, "--json")
    assert code == 0 and json.loads(output)["missions"][0]["status"] == "converged"
    assert (mission / "status.events.jsonl").read_text(encoding="utf-8").splitlines() == events


def test_dry_run_reports_and_writes_nothing(mission: Path) -> None:
    code, output = _run("--dry-run")

    assert code == 0, output
    assert f"would backfill {_SLUG}: WP01" in output
    assert not (mission / "status.events.jsonl").exists()
    assert _stranded_verdict_provenance_note(mission) is not None


def test_a_live_coordination_surface_is_refused_without_writing(mission: Path) -> None:
    meta = json.loads((mission / "meta.json").read_text(encoding="utf-8"))
    meta["coordination_branch"] = f"kitty/mission-{_SLUG}"
    (mission / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    _git(mission.parents[1], "branch", f"kitty/mission-{_SLUG}")

    code, output = _run("--mission", _SLUG, "--json")

    assert code == 0, output
    assert json.loads(output)["missions"][0]["status"] == "COORD_SURFACE_LIVE"
    assert not (mission / "status.events.jsonl").exists()


def test_the_corpus_walk_names_the_residue_it_skips(mission: Path) -> None:
    stray = mission.parent / "notes-only"
    stray.mkdir()
    (stray / "scratch.txt").write_text("not a Mission\n", encoding="utf-8")

    code, output = _run("--dry-run", "--json")

    assert code == 0, output
    payload = json.loads(output)
    assert payload["residue_skipped"] == ["notes-only"]
    assert [row["mission"] for row in payload["missions"]] == [_SLUG]
