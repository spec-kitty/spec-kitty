"""#8219: ``accept`` after a closed consolidation refuses early, by name, and writes nothing.

The supported order is ``accept`` first, then ``consolidate``. Once ``consolidate`` has closed
(its landing recorded in the PRIMARY ``meta.json`` as ``baseline_merge_commit`` plus the
``merged_at`` marker, and its lane branches removed), every ``accept`` route used to fail
late with a misleading evidence refusal (``IMPLEMENTATION_UNREADABLE``: restore the pruned lane
branches), after an ``--attest-no-implementation`` request had already been appended to the
status log. ``accept`` now refuses before any read that can write, with
``CONSOLIDATION_ALREADY_CLOSED`` and a remedy that names the supported order.

The fixture is the post-consolidation state of a modern Mission as ``consolidate`` leaves it:
the landing record, both work packages ``done``, and a ``lanes.json`` whose lane branches no
longer exist. The end-to-end run through a real ``consolidate`` is
``tests/integration/test_accept_after_closed_consolidation_8219.py`` (nightly).

Controls: the same Mission before its landing is not refused with that code, and neither is a
Mission whose landing ``accept --mode pr --merge-commit`` recorded (#8161), so a re-run of that
route keeps working.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from specify_cli import app as cli_app
from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.status import Lane
from specify_cli.status.models import StatusEvent
from tests._support.status_seed import seed_status_events

pytestmark = [pytest.mark.git_repo]

_CODE = "CONSOLIDATION_ALREADY_CLOSED"
_MISSION_ID = "01KZ8219CLOSED000000000000"
_SLUG = "closed-fx-01KZ8219"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _events(wp: str, seq: int) -> list[StatusEvent]:
    path = (Lane.PLANNED, Lane.CLAIMED, Lane.IN_PROGRESS, Lane.FOR_REVIEW, Lane.IN_REVIEW, Lane.APPROVED, Lane.DONE)
    hops = tuple(zip(path, path[1:], strict=False))
    return [
        StatusEvent(
            event_id=f"01KZ8219EVT{seq:02d}{index:02d}00000000000"[:26],
            mission_slug=_SLUG,
            wp_id=wp,
            from_lane=src,
            to_lane=dst,
            at=f"2026-12-14T10:{seq:02d}:{index:02d}+00:00",
            actor="bob" if dst in (Lane.IN_REVIEW, Lane.APPROVED) else "alice",
            force=False,
            execution_mode="worktree",
            mission_id=_MISSION_ID,
        )
        for index, (src, dst) in enumerate(hops)
    ]


def _landed_mission(tmp_path: Path, *, landed: bool = True, pr_merge_route: bool = False) -> tuple[Path, Path]:
    """A modern coordination Mission in the state ``consolidate`` leaves it after closing."""
    repo = tmp_path / "repo"
    fd = repo / "kitty-specs" / _SLUG
    (fd / "tasks").mkdir(parents=True)
    (repo / ".kittify").mkdir()
    (repo / ".kittify" / "config.yaml").write_text("mission_type_activations:\n  - software-dev\n", encoding="utf-8")
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (fd / "tasks.md").write_text("# Tasks\n\n## Work Package WP01: WP01\n\n- [x] T1 do\n\n## Work Package WP02: WP02\n\n- [x] T2 do\n", encoding="utf-8")
    for wp, module in (("WP01", "m1"), ("WP02", "m2")):
        (fd / "tasks" / f"{wp}-{module}.md").write_text(
            f"---\nwork_package_id: {wp}\ntitle: {wp}\ndependencies: []\nrequirement_refs: [FR-001]\nagent: alice\nassignee: alice\nshell_pid: '1'\n"
            f"authoritative_surface: src/{module}/\nowned_files:\n  - src/{module}/**\nsubtasks:\n  - T{wp[-1]}\n---\n# {wp}\n\n## Activity Log\n",
            encoding="utf-8",
        )
        (repo / "src" / module).mkdir(parents=True)
        (repo / "src" / module / "real.py").write_text(f"VALUE = {wp!r}\n", encoding="utf-8")
    # The lanes consolidate read; their branches were removed by its cleanup, so none exists here.
    manifest = LanesManifest(
        version=1,
        mission_slug=_SLUG,
        mission_id=_MISSION_ID,
        mission_branch=f"kitty/mission-{_SLUG}",
        target_branch="main",
        lanes=[
            ExecutionLane(lane_id="lane-a", wp_ids=("WP01",), write_scope=("src/m1/**",), predicted_surfaces=(), depends_on_lanes=(), parallel_group=0),
            ExecutionLane(lane_id="lane-b", wp_ids=("WP02",), write_scope=("src/m2/**",), predicted_surfaces=(), depends_on_lanes=(), parallel_group=0),
        ],
        computed_at="2026-12-14T09:30:00+00:00",
        computed_from="dependency_graph+ownership",
    )
    # The software-dev layout strict accept checks, so a pre-fix run reaches its evidence gate.
    layout = {"tests/test_m.py": "def test_m():\n    assert True\n", "docs/README.md": "# Docs\n", f"kitty-specs/{_SLUG}/contracts/README.md": "# Contracts\n"}
    for relpath, body in layout.items():
        (repo / relpath).parent.mkdir(parents=True, exist_ok=True)
        (repo / relpath).write_text(body, encoding="utf-8")
    seed_status_events(fd, [*_events("WP01", 1), *_events("WP02", 2)])
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "commit.gpgsign", "false")
    meta: dict[str, object] = {
        "created_at": "2026-12-14T09:00:00+00:00",
        "friendly_name": "closed fx",
        "mid8": _MISSION_ID[:8],
        "mission_id": _MISSION_ID,
        "mission_slug": _SLUG,
        "mission_type": "software-dev",
        "slug": _SLUG,
        "status_phase": "1",
        "target_branch": "main",
        "topology_source": "explicit",
        "vcs": "git",
    }
    (fd / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "the Mission's work and planning")
    manifest.planning_commit_sha = _git(repo, "rev-parse", "HEAD")
    (fd / "lanes.json").write_text(json.dumps(manifest.to_dict(), indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "finalize-tasks: lanes.json")
    if landed:
        base = _git(repo, "rev-parse", "HEAD")
        # The record consolidate writes when it closes (consolidation.baseline._stamp_baseline_fields).
        # Field for field what a real `consolidate` of a two-lane coordination Mission leaves (the
        # coordination metadata flattened after the branch deletion).
        meta.update(baseline_merge_commit=base, merged_at="2026-12-14T11:00:00+00:00", merged_commit=base, mission_number=1, flattened=True)
        if pr_merge_route:
            # What `accept --mode pr --merge-commit` adds beside it (consolidation.baseline, #8161).
            meta.update(pr_merge_commit=base, pr_merge_evidence={"attested_first_landing": True})
        (fd / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "chore: record the landing")
    return repo, fd


def _snapshot(repo: Path, fd: Path) -> tuple[str, str, bytes, bytes]:
    return (
        _git(repo, "rev-parse", "HEAD"),
        _git(repo, "status", "--porcelain", "--untracked-files=all"),
        (fd / "status.events.jsonl").read_bytes(),
        (fd / "meta.json").read_bytes(),
    )


def _accept(repo: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> tuple[int, str]:
    monkeypatch.chdir(repo)
    monkeypatch.setenv("SPEC_KITTY_ORIGIN_CHECK", "off")
    result = CliRunner().invoke(cli_app, ["accept", "--mission", _SLUG, *args])
    return result.exit_code, result.output


def _json_payload(output: str) -> dict[str, object]:
    """The one JSON envelope ``--json`` prints (a stderr warning may share the captured output)."""
    start = output.find("{")
    assert start >= 0, output
    payload, _end = json.JSONDecoder().raw_decode(output[start:])
    assert isinstance(payload, dict), output
    return payload


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(("--mode", "local", "--json"), id="local"),
        pytest.param(("--mode", "pr", "--json"), id="pr"),
        pytest.param(("--json", "--attest-no-implementation", "WP01", "--attest-reason", "already shipped"), id="attestation"),
        pytest.param(("--json", "--diagnose"), id="diagnose"),
    ],
)
def test_accept_after_closed_consolidation_refuses_by_name_and_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...]) -> None:
    repo, fd = _landed_mission(tmp_path)
    before = _snapshot(repo, fd)

    code, output = _accept(repo, monkeypatch, *args)

    assert code == 1, output
    payload = _json_payload(output)
    assert payload["error_code"] == _CODE, output
    assert payload["error_codes"] == [_CODE], output
    # The remedy names the supported order, not a lane restore.
    message = str(payload["error"])
    assert "before `spec-kitty consolidate`" in message, message
    # A Mission that landed through a pull request merge commit has a working route; the message names it.
    assert f"spec-kitty accept --mission {_SLUG} --mode pr --merge-commit <sha>" in message, message
    assert "IMPLEMENTATION_UNREADABLE" not in output, output
    # Nothing was written: no commit, no working-tree change, no status event, no meta.json stamp.
    assert _snapshot(repo, fd) == before


def test_human_output_names_the_code_and_the_supported_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, fd = _landed_mission(tmp_path)
    before = _snapshot(repo, fd)

    code, output = _accept(repo, monkeypatch, "--mode", "local")

    flat = " ".join(output.split())
    assert code == 1, output
    assert _CODE in flat, output
    assert "before `spec-kitty consolidate`" in flat, output
    assert _snapshot(repo, fd) == before


@pytest.mark.parametrize(
    ("landed", "pr_merge_route"),
    [pytest.param(False, False, id="before-the-landing"), pytest.param(True, True, id="landing-recorded-by-accept-merge-commit")],
)
def test_a_mission_consolidate_did_not_close_is_not_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, landed: bool, pr_merge_route: bool) -> None:
    repo, _fd = _landed_mission(tmp_path, landed=landed, pr_merge_route=pr_merge_route)

    _code, output = _accept(repo, monkeypatch, "--mode", "local", "--no-commit", "--json")

    assert _CODE not in output, output


def test_a_merge_commit_run_is_left_to_its_own_evidence_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``merged_at`` without PR provenance can come from the rc8 backfill migration; ``--merge-commit`` verifies its own landing."""
    repo, _fd = _landed_mission(tmp_path)
    landing = _git(repo, "rev-parse", "HEAD")

    _code, output = _accept(repo, monkeypatch, "--mode", "pr", "--merge-commit", landing, "--attest-first-landing-commit", "--json")

    assert _CODE not in output, output
