"""``consolidate`` refuses a Mission whose acceptance was never recorded (#8241).

Witnessed on main before the fix: a Mission with every work package approved and no ``accept``
(``meta.json`` without ``accepted_at``) landed on ``main``, exit 0, "Reconciliation verified", no
warning. The run is now refused up front, pre-lock and before any snapshot, with
``ACCEPTANCE_NOT_RECORDED``; ``--dry-run`` and ``orchestrator-api consolidate-mission`` (contract
1.40.0) report the same code. The control: the same Mission, accepted, still lands.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.terminus.conftest import CoordMission, blob_present_at, run_terminus
from tests.terminus.conftest import _git as git
from tests.terminus.retarget_support import CODE_FILE, PREFLIGHT_LINE, dry_run
from tests.terminus.rollback_harness import flat, reflog_shas
from tests.terminus.test_target_override_recorded_target_unwritable import _branches, _consolidate, _lanes, _merge_records

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.usefixtures("orchestrator_experimental_opt_in")]

_CODE = "ACCEPTANCE_NOT_RECORDED"
_TARGET = "main"
_ACCEPTANCE_KEYS = ("accepted_at", "accepted_by", "acceptance_mode")


def _rewrite_meta(mission: CoordMission, *, accepted: bool) -> None:
    """Commit the root checkout's ``meta.json`` with or without the acceptance record ``accept`` writes."""
    path = mission.feature_dir / "meta.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    if accepted:
        meta.update({"accepted_at": "2026-12-14T00:00:00+00:00", "accepted_by": "operator", "acceptance_mode": "local"})
    else:
        for key in _ACCEPTANCE_KEYS:
            meta.pop(key, None)
    path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    git(mission.repo, "add", str(path))
    git(mission.repo, "commit", "-qm", "test: set the acceptance record")


def _snapshot(mission: CoordMission) -> tuple[dict[str, str], list[str]]:
    return _branches(mission), reflog_shas(mission, _TARGET)


def _unaccepted(tmp_path: Path, mid8: str) -> CoordMission:
    mission = _lanes(tmp_path, mid8)
    _rewrite_meta(mission, accepted=False)
    return mission


def _cli_in_process(mission: CoordMission, *args: str) -> tuple[int, str]:
    """Run ``spec-kitty <args>`` in this process (CliRunner), in the mission repo with the harness's CLI environment.

    In-process, unlike :func:`run_terminus`, so the refusal code paths are measured by coverage.
    """
    from typer.testing import CliRunner

    from specify_cli import app as cli_app
    from tests.terminus.conftest import _cli_env

    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(mission.repo)
        for key in ("SPEC_KITTY_ORIGIN_CHECK", "VIRTUAL_ENV"):
            patch.delenv(key, raising=False)
        for key in ("HOME", "SPEC_KITTY_NO_UPGRADE_CHECK"):
            patch.setenv(key, _cli_env(mission.home)[key])
        result = CliRunner().invoke(cli_app, list(args))
    output = result.output + (result.stderr if result.stderr_bytes is not None else "")
    assert result.exception is None or isinstance(result.exception, SystemExit), repr(result.exception)
    return result.exit_code, output


def test_an_unaccepted_mission_is_refused_before_any_branch_moves_and_lands_once_accepted(tmp_path: Path) -> None:
    mission = _unaccepted(tmp_path, "01M8241A")
    before = _snapshot(mission)

    forecast_code, forecast_output = _cli_in_process(mission, "consolidate", "--dry-run", "--json", "--mission", mission.slug)
    assert forecast_code == 1, forecast_output
    payload = json.loads(forecast_output.strip().splitlines()[-1])
    assert payload.get("error_code") == _CODE, payload

    exit_code, raw = _cli_in_process(mission, "consolidate", "--mission", mission.slug, "--yes")

    output = " ".join(raw.split())
    assert exit_code == 1, output
    assert _CODE in output and PREFLIGHT_LINE in output, output
    assert f"spec-kitty accept --mission {mission.slug}" in output, output
    assert "Reconciliation verified" not in output, output
    assert _snapshot(mission) == before, f"no branch may move. output={output}"
    assert _merge_records(mission) == [], output
    assert not blob_present_at(mission.repo, _TARGET, CODE_FILE), output

    # Control: the same Mission, once its acceptance is recorded, consolidates.
    _rewrite_meta(mission, accepted=True)
    landed = _consolidate(mission)
    assert landed.returncode == 0, flat(landed)
    assert blob_present_at(mission.repo, _TARGET, CODE_FILE)


def test_an_accepted_mission_dry_run_is_not_refused(tmp_path: Path) -> None:
    mission = _lanes(tmp_path, "01M8241B")
    forecast, payload = dry_run(mission)
    assert forecast.returncode == 0, flat(forecast)
    assert payload.get("error_code") != _CODE, payload


def test_consolidate_mission_refuses_with_the_same_code(tmp_path: Path) -> None:
    """``orchestrator-api consolidate-mission`` refuses too (contract 1.40.0), before any branch moves."""
    mission = _unaccepted(tmp_path, "01M8241C")
    before = _snapshot(mission)

    result = run_terminus(mission, ["orchestrator-api", "consolidate-mission", "--mission", mission.slug])

    envelope = json.loads(result.stdout.strip().splitlines()[-1])
    assert envelope["success"] is False, envelope
    assert envelope["error_code"] == "PREFLIGHT_FAILED", envelope
    assert envelope["data"]["preflight_error_code"] == _CODE, envelope
    assert _snapshot(mission) == before
    assert not blob_present_at(mission.repo, _TARGET, CODE_FILE)
    assert subprocess.run(["git", "-C", str(mission.repo), "diff", "--quiet"], check=False).returncode == 0


@pytest.mark.parametrize("exemption", [None, "merged_at", "merge_record", "slug_keyed_merge_record"])
def test_the_verdict_exempts_a_recorded_landing_and_a_run_in_flight(tmp_path: Path, exemption: str | None) -> None:
    """A Mission already consolidated (``merged_at``) or with a merge record is not refused; nothing else is exempt."""
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal
    from specify_cli.consolidation.preflight_retarget import merge_record_key
    from specify_cli.consolidation.state import ConsolidationState, get_state_path, save_state

    mission = _unaccepted(tmp_path, "01M8241D")
    if exemption == "merged_at":
        path = mission.feature_dir / "meta.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["merged_at"] = "2026-12-14T00:00:00+00:00"
        path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    elif exemption in ("merge_record", "slug_keyed_merge_record"):
        # A legacy run's record keyed by the slug, not the mission_id: the executor still finds it on --resume.
        key = mission.slug if exemption == "slug_keyed_merge_record" else merge_record_key(mission.repo, mission.slug)
        save_state(ConsolidationState(mission_id=key, mission_slug=mission.slug, target_branch=_TARGET, wp_order=["WP01"]), mission.repo)
        assert get_state_path(mission.repo, key).exists()

    verdict = acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET)

    if exemption is None:
        assert verdict is not None and verdict.error_code == _CODE
    else:
        assert verdict is None


def test_acceptance_is_refused_before_the_origin_gate_contacts_an_unreachable_remote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The check is local, so an unaccepted Mission whose remote is unreachable is told it is unaccepted, not ORIGIN_UNREACHABLE."""
    from tests._support.two_clone import attach_and_push, isolated_git_env, make_bare_remote, unreachable_remote

    isolated_git_env(monkeypatch, tmp_path)
    mission = _unaccepted(tmp_path, "01M8241E")
    attach_and_push(mission.repo, make_bare_remote(tmp_path), [mission.target_branch, *mission.lane_branches.values()])
    unreachable_remote(mission.repo)
    before = _snapshot(mission)

    result = _consolidate(mission, "--origin-check", "enforce")

    output = flat(result)
    assert result.returncode == 1, output
    assert _CODE in output and "ORIGIN_UNREACHABLE" not in output, output
    assert _snapshot(mission) == before, output

    # Control: once accepted, the same run reaches the origin gate, which refuses the unreachable remote.
    _rewrite_meta(mission, accepted=True)
    gated = _consolidate(mission, "--origin-check", "enforce")
    assert gated.returncode == 1 and "ORIGIN_UNREACHABLE" in flat(gated), flat(gated)


def test_a_corrupt_meta_json_fails_closed(tmp_path: Path) -> None:
    """No acceptance can be read from an undecodable ``meta.json``: refused, the reason named."""
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal

    mission = _unaccepted(tmp_path, "01M8241F")
    (mission.feature_dir / "meta.json").write_text("{not json", encoding="utf-8")

    verdict = acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET)

    assert verdict is not None and verdict.error_code == _CODE
    assert "cannot be read" in verdict.message


def test_an_absent_meta_json_defers_to_the_placement_refusal(tmp_path: Path) -> None:
    """An absent ``meta.json`` is not a missing acceptance (the checkout may not hold the Mission's metadata).

    The placement seam's own refusal owns that case and names the branch to check out; the CLI-level
    proof is ``tests/specify_cli/consolidation/test_single_branch_consolidate_e2e.py::
    test_consolidate_from_target_names_the_mission_branch_when_lanes_json_is_absent``.
    """
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal

    mission = _unaccepted(tmp_path, "01M8241G")
    (mission.feature_dir / "meta.json").unlink()

    assert acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET) is None


@pytest.mark.parametrize("unresolvable", ["action_context", "status_read_path"])
def test_an_unresolvable_placement_defers_to_the_callers_own_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unresolvable: str) -> None:
    """When the Mission's placement cannot be resolved there is no directory to read: no acceptance verdict, no refusal."""
    import specify_cli.acceptance as acceptance
    from mission_runtime import ActionContextError, StatusReadPathNotFound
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal

    mission = _unaccepted(tmp_path, "01M8241H")
    error: Exception = (
        ActionContextError("MISSION_NOT_FOUND", "no such Mission")
        if unresolvable == "action_context"
        else StatusReadPathNotFound(
            repo_root=mission.repo, mission_slug=mission.slug, mid8=mission.mid8, coord_candidate=tmp_path / "coord", primary_candidate=tmp_path / "primary"
        )
    )

    def _raise(*_args: object, **_kwargs: object) -> Path:
        raise error

    monkeypatch.setattr(acceptance, "accept_record_dir", _raise)

    assert acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET) is None


def test_an_unreadable_merge_record_counts_as_a_run_in_flight(tmp_path: Path) -> None:
    """A merge record that cannot be decoded still marks a run in flight: the unaccepted Mission is not refused (its recovery owns it)."""
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal
    from specify_cli.consolidation.preflight_retarget import merge_record_key
    from specify_cli.consolidation.state import get_state_path

    mission = _unaccepted(tmp_path, "01M8241J")
    assert acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET) is not None, "control: refused with no record"
    record = get_state_path(mission.repo, merge_record_key(mission.repo, mission.slug))
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{not json", encoding="utf-8")

    assert acceptance_not_recorded_refusal(mission.repo, mission.slug, target_branch=_TARGET) is None
