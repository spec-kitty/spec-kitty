"""Tests for ``scripts/ci/recapture_battery_timings.py`` (#6365).

The batteries' per-file timing tables are refreshed on a schedule from the junit of recent
nightly runs: ``architectural`` from the ``architectural-backstop`` job and ``integration_next``
from the four ``integration-next-shard-<N>`` jobs (#7913). Most tests pin the architectural
suite alone (the ``fake`` fixture narrows :data:`SOURCES` to it); the Integration + next tests
run both. The graded surface is :func:`main`, driven against a
temporary repository; every external call (``gh run list``, ``gh run download``, the canonical
producer) goes through ``subprocess.run`` and is answered by :class:`Fake`, which records the
argument lists and environments. No network, gh or real capture runs. The pure decisions
(:func:`needs_refresh`, :func:`is_junit_capture`, :func:`merge_suite`) are tested directly, and
the workflow wiring is pinned structurally.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from kernel.clock import parse_iso
from scripts.ci import battery_roster_budgets, capture_shard_timings
from scripts.ci import recapture_battery_timings as battery
from scripts.ci import recapture_shard_timings as recapture

pytestmark = pytest.mark.fast

#: The suites the script ships with, read before the ``fake`` fixture narrows them.
SHIPPED_SOURCES = battery.SOURCES

FAKE_GH_TOKEN = "fake-read-only-workflow-token-not-a-real-secret"  # noqa: S105 (obviously-fake test value)
FAKE_PAT = "fake-recapture-pat-not-a-real-secret"  # noqa: S105 (obviously-fake test value)
REPOSITORY = "spec-kitty/spec-kitty"
NOW = parse_iso("2026-10-18T12:00:00+00:00")
RECENT = "2026-10-15T00:00:00+00:00"
STALE = "2026-09-01T00:00:00+00:00"
RECAPTURE_WORKFLOW = recapture.REPO_ROOT / ".github" / "workflows" / "ci-shard-recapture.yml"
NIGHTLY_WORKFLOW = recapture.REPO_ROOT / ".github" / "workflows" / "ci-nightly.yml"


def _junit_provenance(files: int, *, captured_at: str = RECENT, run_ids: list[str] | None = None) -> dict[str, Any]:
    return {
        "producer": capture_shard_timings.BATTERY_PRODUCER,
        "source": "junit",
        "captured_at": captured_at,
        "selection": "not performance and not stress and not timing",
        "workers": 4,
        "files_measured": files,
        "run_ids": run_ids or ["nightly-1"],
        "unresolved_testcases": 0,
    }


def _payload(durations: dict[str, float], provenance: dict[str, Any], *, modules: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {"battery_file_durations": {"architectural": durations}, "battery_capture_provenance": {"architectural": provenance}}
    if modules:
        payload["module_test_durations"] = {"unit": [0.5, 0.5]}
        payload["module_test_count"] = {"unit": 2}
    return payload


SEED = {"producer": "census-seed", "source": "ci-job-logs", "captured_at": "2026-10-01T14:13:31+00:00", "files_measured": 2}
TWO_FILES = {"tests/architectural/test_a.py": 1.0, "tests/architectural/test_b.py": 2.0}
THREE_FILES = {**TWO_FILES, "tests/architectural/test_c.py": 3.0}
NEXT_FILES = {"tests/integration/test_x.py": 780.0, "tests/next/test_y.py": 12.0}


# --------------------------------------------------------------------------- #
# Pure decisions.                                                             #
# --------------------------------------------------------------------------- #


def test_the_census_seed_is_always_refreshed() -> None:
    committed = _payload(TWO_FILES, SEED)
    fresh = _payload(TWO_FILES, _junit_provenance(2))
    reason = battery.needs_refresh(committed, fresh, now=NOW)
    assert reason is not None and "not a junit capture" in reason


def test_a_changed_file_set_is_refreshed() -> None:
    committed = _payload(TWO_FILES, _junit_provenance(2))
    fresh = _payload(THREE_FILES, _junit_provenance(3))
    assert battery.needs_refresh(committed, fresh, now=NOW) == "file set changed (1 added, 0 removed)"


def test_an_old_junit_capture_is_refreshed() -> None:
    committed = _payload(TWO_FILES, _junit_provenance(2, captured_at=STALE))
    fresh = _payload({file: value * 2 for file, value in TWO_FILES.items()}, _junit_provenance(2))
    reason = battery.needs_refresh(committed, fresh, now=NOW)
    assert reason is not None and "47 days old" in reason


def test_paired_control_a_recent_capture_of_the_same_files_is_kept() -> None:
    """Only new medians, same file set, captured within the window: no daily churn."""
    committed = _payload(TWO_FILES, _junit_provenance(2))
    fresh = _payload({file: value * 2 for file, value in TWO_FILES.items()}, _junit_provenance(2))
    assert battery.needs_refresh(committed, fresh, now=NOW) is None


def test_an_unparseable_captured_at_is_refreshed() -> None:
    committed = _payload(TWO_FILES, _junit_provenance(2, captured_at="yesterday"))
    reason = battery.needs_refresh(committed, _payload(TWO_FILES, _junit_provenance(2)), now=NOW)
    assert reason is not None and "not an ISO timestamp" in reason


def test_a_missing_committed_table_is_refreshed() -> None:
    reason = battery.needs_refresh({}, _payload(TWO_FILES, _junit_provenance(2)), now=NOW)
    assert reason is not None and "not a junit capture" in reason


@pytest.mark.parametrize(
    ("provenance", "run_ids", "expected"),
    [
        (_junit_provenance(2, run_ids=["nightly-1", "nightly-2"]), None, True),
        (_junit_provenance(2, run_ids=["nightly-1", "nightly-2"]), ["nightly-1", "nightly-2"], True),
        (_junit_provenance(2, run_ids=["nightly-1"]), ["nightly-1", "nightly-2"], False),
        (SEED, None, False),
        ({**_junit_provenance(2), "source": "ci-job-logs"}, None, False),
    ],
    ids=["junit", "junit-expected-runs", "other-runs", "census-seed", "other-source"],
)
def test_is_junit_capture(provenance: dict[str, Any], run_ids: list[str] | None, expected: bool) -> None:
    assert battery.is_junit_capture(provenance, run_ids) is expected


def test_merge_suite_replaces_only_the_battery_tables() -> None:
    current = _payload(TWO_FILES, SEED)
    fresh = _payload(THREE_FILES, _junit_provenance(3), modules=False)
    merged = battery.merge_suite(current, fresh)
    assert merged["battery_file_durations"]["architectural"] == THREE_FILES
    assert merged["battery_capture_provenance"]["architectural"] == _junit_provenance(3)
    assert merged["module_test_durations"] == current["module_test_durations"]
    assert merged["module_test_count"] == current["module_test_count"]


def test_suite_tables_tolerates_a_malformed_payload() -> None:
    assert battery.suite_tables({"battery_file_durations": [], "battery_capture_provenance": {"architectural": "x"}}) == ({}, {})


# --------------------------------------------------------------------------- #
# The step, against a temporary repository and a fake subprocess.             #
# --------------------------------------------------------------------------- #


@dataclass
class Fake:
    """Answers ``gh run list`` / ``gh run download`` / the producer, and records every call."""

    timings_path: Path
    registry_path: Path
    run_ids: list[int] = field(default_factory=lambda: [30, 20, 10, 5])
    no_artifact: set[str] = field(default_factory=set)
    empty_artifact: set[str] = field(default_factory=set)
    #: ``(run id, artefact name)`` pairs that hold no junit (a timed-out shard).
    empty_artifacts: set[tuple[str, str]] = field(default_factory=set)
    #: ``(run id, artefact name)`` pairs whose partial junit sits beside the #7981 truncation marker.
    truncated_artifacts: set[tuple[str, str]] = field(default_factory=set)
    fresh: dict[str, float] = field(default_factory=lambda: dict(THREE_FILES))
    fresh_integration_next: dict[str, float] = field(default_factory=lambda: dict(NEXT_FILES))
    producer_outcome: str = "valid"
    failing_suite: str | None = None
    calls: list[list[str]] = field(default_factory=list)
    envs: list[dict[str, str] | None] = field(default_factory=list)

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(cmd))
        self.envs.append(kwargs.get("env"))
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([{"databaseId": run_id} for run_id in self.run_ids]), stderr="")
        if cmd[:3] == ["gh", "run", "download"]:
            return self._download(cmd)
        if "scripts.ci.capture_shard_timings" in cmd:
            return self._produce(cmd, kwargs)
        raise AssertionError(f"unexpected subprocess: {cmd}")

    def _download(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        run_id = cmd[3]
        if run_id in self.no_artifact:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no artifact matches any of the names or patterns provided")
        artifact = cmd[cmd.index("--name") + 1]
        directory = Path(cmd[cmd.index("--dir") + 1])
        directory.mkdir(parents=True, exist_ok=True)
        if run_id not in self.empty_artifact and (run_id, artifact) not in self.empty_artifacts:
            (directory / f"xunit-{artifact}.xml").write_text("<testsuites/>", encoding="utf-8")
        if (run_id, artifact) in self.truncated_artifacts:
            (directory / battery.TRUNCATED_MARKER).write_text("", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def _produce(self, cmd: list[str], kwargs: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        suite = cmd[cmd.index("--suite") + 1]
        outcome = "valid" if self.failing_suite not in (None, suite) else self.producer_outcome
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        if outcome == "crash":
            return subprocess.CompletedProcess(cmd, 1)
        run_ids = [cmd[index + 1] for index, part in enumerate(cmd) if part == "--run-id"]
        if outcome == "wrong-runs":
            run_ids = ["nightly-other"]
        output = Path(cmd[cmd.index("--output") + 1])
        current = json.loads(self.timings_path.read_text(encoding="utf-8"))
        fresh = self.fresh if suite == "architectural" else self.fresh_integration_next
        merged = capture_shard_timings.merge_battery_capture(current, suite, fresh, {**_junit_provenance(len(fresh)), "run_ids": run_ids})
        output.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)

    def producer_calls(self, suite: str = "architectural") -> list[list[str]]:
        return [cmd for cmd in self.calls if "scripts.ci.capture_shard_timings" in cmd and cmd[cmd.index("--suite") + 1] == suite]

    def downloads(self, artifact: str = battery.ARTIFACT_NAME) -> list[str]:
        return [cmd[3] for cmd in self.calls if cmd[:3] == ["gh", "run", "download"] and cmd[cmd.index("--name") + 1] == artifact]


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    root = tmp_path / "repo"
    (root / ".github").mkdir(parents=True)
    timings_path = root / ".github" / "ci-shard-timings.json"
    timings_path.write_text(json.dumps(_payload(TWO_FILES, SEED), indent=2) + "\n", encoding="utf-8")
    registry_path = root / ".github" / "ci-module-registry.yml"
    # Every roster file of THREE_FILES is on its rule (seconds <= 6.67 -> budget 10), so a
    # test only sees re-derived budgets when it sets one off the rule.
    registry_path.write_text(_ROSTER.format(a=10), encoding="utf-8")
    fake = Fake(timings_path=timings_path, registry_path=registry_path)
    monkeypatch.setattr(recapture, "TIMINGS_PATH", timings_path)
    monkeypatch.setattr(recapture, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(battery, "REPO_ROOT", root)
    monkeypatch.setattr(battery, "now_utc", lambda: NOW)
    monkeypatch.setattr(subprocess, "run", fake.run)
    monkeypatch.setattr(battery, "SOURCES", battery.SOURCES[:1])
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "github-output.txt"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPOSITORY)
    monkeypatch.setenv("GH_TOKEN", FAKE_GH_TOKEN)
    monkeypatch.setenv("GITHUB_TOKEN", "ambient-github-token")
    monkeypatch.delenv(recapture.SECRET_NAME, raising=False)
    monkeypatch.setenv(recapture.RESULT_ENV_VAR, recapture.RecaptureResult(drifted=("unit",), captured=("unit",)).to_json())
    return fake


def _main(tmp_path: Path) -> tuple[int, dict[str, str], recapture.RecaptureResult]:
    exit_code = battery.main(["--junit-root", str(tmp_path / "junit")])
    outputs = dict(line.partition("=")[::2] for line in Path(os.environ["GITHUB_OUTPUT"]).read_text(encoding="utf-8").splitlines())
    return exit_code, outputs, recapture.RecaptureResult.from_json(outputs["result"])


def _committed(fake: Fake) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(fake.timings_path.read_text(encoding="utf-8"))
    return loaded


def test_the_seed_table_is_replaced_from_the_three_newest_nightly_runs(fake: Fake, tmp_path: Path) -> None:
    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 0
    assert fake.downloads() == ["30", "20", "10"]
    (producer,) = fake.producer_calls()
    assert producer[producer.index("--suite") + 1] == "architectural"
    assert [producer[index + 1] for index, part in enumerate(producer) if part == "--run-id"] == ["nightly-30", "nightly-20", "nightly-10"]
    assert "--write" not in producer  # the producer writes a scratch file, never the committed one
    committed = _committed(fake)
    assert committed["battery_file_durations"]["architectural"] == THREE_FILES
    assert committed["battery_capture_provenance"]["architectural"]["run_ids"] == ["nightly-30", "nightly-20", "nightly-10"]
    assert committed["module_test_durations"] == {"unit": [0.5, 0.5]}  # the module captures of this run are kept
    assert outputs["drift"] == "true"
    assert result.captured == ("unit",)
    assert result.battery_captured == ("architectural",)


def test_runs_without_a_usable_artefact_are_skipped(fake: Fake, tmp_path: Path) -> None:
    fake.no_artifact = {"30"}
    fake.empty_artifact = {"20"}

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 0
    assert fake.downloads() == ["30", "20", "10", "5"]
    (producer,) = fake.producer_calls()
    assert [producer[index + 1] for index, part in enumerate(producer) if part == "--run-id"] == ["nightly-10", "nightly-5"]
    assert result.battery_captured == ("architectural",)


def test_no_usable_nightly_junit_fails_and_leaves_the_table_but_keeps_the_module_result(fake: Fake, tmp_path: Path) -> None:
    fake.no_artifact = {"30", "20", "10", "5"}
    before = fake.timings_path.read_bytes()

    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 1
    assert fake.producer_calls() == []
    assert fake.timings_path.read_bytes() == before
    assert outputs["drift"] == "true"  # the module capture is still published
    assert result.captured == ("unit",)
    assert result.battery_failed == ("architectural",)
    assert "no ci-nightly-architectural-backstop-reports junit" in result.reasons[recapture.battery_reason_key("architectural")]


@pytest.mark.parametrize(
    ("outcome", "reason_part"),
    [("crash", "producer exited 1"), ("timeout", "timed out"), ("wrong-runs", "no junit provenance for these runs")],
)
def test_an_invalid_capture_fails_and_leaves_the_table(fake: Fake, tmp_path: Path, outcome: str, reason_part: str) -> None:
    fake.producer_outcome = outcome
    before = fake.timings_path.read_bytes()

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 1
    assert fake.timings_path.read_bytes() == before
    assert reason_part in result.reasons[recapture.battery_reason_key("architectural")]


def test_a_current_table_is_left_alone(fake: Fake, tmp_path: Path) -> None:
    fake.timings_path.write_text(json.dumps(_payload(THREE_FILES, _junit_provenance(3)), indent=2) + "\n", encoding="utf-8")
    fake.fresh = {file: value + 1 for file, value in THREE_FILES.items()}
    before = fake.timings_path.read_bytes()

    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 0
    assert fake.timings_path.read_bytes() == before
    assert result.battery_captured == ()
    assert result.battery_failed == ()
    assert outputs["drift"] == "true"  # only because of the module capture


def test_paired_control_nothing_to_publish_when_neither_modules_nor_battery_changed(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(recapture.RESULT_ENV_VAR, recapture.RecaptureResult().to_json())
    fake.timings_path.write_text(json.dumps(_payload(THREE_FILES, _junit_provenance(3)), indent=2) + "\n", encoding="utf-8")

    exit_code, outputs, _ = _main(tmp_path)

    assert exit_code == 0
    assert outputs["drift"] == "false"


def test_an_empty_module_result_still_reports_the_battery_refresh(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(recapture.RESULT_ENV_VAR)

    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 0
    assert outputs["drift"] == "true"
    assert result.captured == ()
    assert result.battery_captured == ("architectural",)


def test_a_malformed_module_result_fails_loud(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(recapture.RESULT_ENV_VAR, "{not json")
    with pytest.raises(SystemExit) as exc_info:
        battery.main(["--junit-root", str(tmp_path / "junit")])
    assert exc_info.value.code == 1


def test_the_recapture_pat_is_refused(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(recapture.SECRET_NAME, FAKE_PAT)

    assert battery.main(["--junit-root", str(tmp_path / "junit")]) == 1

    assert fake.calls == []
    assert recapture.SECRET_NAME in capsys.readouterr().err


def test_without_the_read_token_nothing_is_called_and_the_refresh_fails(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GH_TOKEN")

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 1
    assert fake.calls == []
    assert "GH_TOKEN is not set" in result.reasons[recapture.battery_reason_key("architectural")]


def test_the_read_token_reaches_only_gh_and_no_call_gets_another_token(fake: Fake, tmp_path: Path) -> None:
    _main(tmp_path)

    for cmd, env in zip(fake.calls, fake.envs, strict=True):
        assert env is not None
        assert "GITHUB_TOKEN" not in env
        assert recapture.SECRET_NAME not in env
        if cmd[0] == "gh":
            assert env["GH_TOKEN"] == FAKE_GH_TOKEN
        else:
            assert "GH_TOKEN" not in env
        assert FAKE_GH_TOKEN not in cmd


def test_gh_run_list_targets_completed_nightly_runs_on_main(fake: Fake, tmp_path: Path) -> None:
    _main(tmp_path)

    (listing,) = [cmd for cmd in fake.calls if cmd[:3] == ["gh", "run", "list"]]
    assert listing[listing.index("--workflow") + 1] == battery.NIGHTLY_WORKFLOW
    assert listing[listing.index("--branch") + 1] == "main"
    assert listing[listing.index("--status") + 1] == "completed"
    assert listing[listing.index("--repo") + 1] == REPOSITORY
    for cmd in fake.calls:
        if cmd[:3] == ["gh", "run", "download"]:
            assert cmd[cmd.index("--name") + 1] == battery.ARTIFACT_NAME


def test_a_non_list_run_listing_fails_loud(fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = fake.run

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "run", "list"]:
            return subprocess.CompletedProcess(cmd, 0, stdout='{"databaseId": 1}', stderr="")
        return original(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(SystemExit) as exc_info:
        battery.main(["--junit-root", str(tmp_path / "junit")])
    assert exc_info.value.code == 1


def test_a_usage_error_exits_2() -> None:
    assert battery.main([]) == 2


# --------------------------------------------------------------------------- #
# The Integration + next lane (#7913).                                        #
# --------------------------------------------------------------------------- #

#: The committed table #7913 found: hand-derived from one run's job logs, never a junit capture.
HAND_DERIVED = {"producer": "hand-derived from the nightly job logs (no junit artefact reachable)", "source": "nightly-log", "captured_at": RECENT}


@pytest.fixture
def both(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> Fake:
    """The real :data:`SOURCES`, with a hand-derived ``integration_next`` table committed beside the seed."""
    monkeypatch.setattr(battery, "SOURCES", SHIPPED_SOURCES)
    payload = _committed(fake)
    payload["battery_file_durations"]["integration_next"] = {"tests/integration/test_x.py": 54.4}
    payload["battery_capture_provenance"]["integration_next"] = HAND_DERIVED
    fake.timings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return fake


def _run_ids_of(producer: list[str]) -> list[str]:
    return [producer[index + 1] for index, part in enumerate(producer) if part == "--run-id"]


def test_the_shipped_sources_refresh_both_nightly_batteries() -> None:
    assert [source.suite for source in SHIPPED_SOURCES] == ["architectural", "integration_next"]
    assert SHIPPED_SOURCES[0].artifacts == (battery.ARTIFACT_NAME,)
    assert SHIPPED_SOURCES[1].artifacts == battery.INTEGRATION_NEXT_ARTIFACTS


def test_the_hand_derived_integration_next_table_is_replaced_from_the_four_shard_artefacts(both: Fake, tmp_path: Path) -> None:
    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 0
    for artifact in battery.INTEGRATION_NEXT_ARTIFACTS:
        assert both.downloads(artifact) == ["30", "20", "10"]
    (producer,) = both.producer_calls("integration_next")
    assert _run_ids_of(producer) == ["nightly-30", "nightly-20", "nightly-10"]
    committed = _committed(both)
    assert committed["battery_file_durations"]["integration_next"] == NEXT_FILES
    assert committed["battery_capture_provenance"]["integration_next"]["source"] == "junit"
    assert committed["battery_file_durations"]["architectural"] == THREE_FILES  # the other suite is refreshed too
    assert result.battery_captured == ("architectural", "integration_next")
    assert outputs["drift"] == "true"
    listings = [cmd for cmd in both.calls if cmd[:3] == ["gh", "run", "list"]]
    assert len(listings) == 1  # one run listing feeds both suites


@pytest.mark.parametrize("stopped", ["killed_without_junit", "truncated_by_inner_budget"])
def test_a_run_with_a_timed_out_shard_still_counts_for_the_other_shards(both: Fake, tmp_path: Path, stopped: str) -> None:
    shard_2 = battery.INTEGRATION_NEXT_ARTIFACTS[1]
    if stopped == "killed_without_junit":
        both.empty_artifacts = {("30", shard_2)}
    else:  # #7981: a partial junit beside the marker is never a timing
        both.truncated_artifacts = {("30", shard_2)}

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 0
    (producer,) = both.producer_calls("integration_next")
    assert _run_ids_of(producer) == ["nightly-30", "nightly-20", "nightly-10"]
    newest = Path(producer[producer.index("--from-junit") + 1])
    assert sorted(path.parent.name for path in newest.rglob("*.xml")) == sorted(set(battery.INTEGRATION_NEXT_ARTIFACTS) - {shard_2})
    assert "integration_next" in result.battery_captured


def test_a_run_where_no_shard_left_junit_is_skipped(both: Fake, tmp_path: Path) -> None:
    both.empty_artifacts = {("30", artifact) for artifact in battery.INTEGRATION_NEXT_ARTIFACTS}

    exit_code, _, _ = _main(tmp_path)

    assert exit_code == 0
    (producer,) = both.producer_calls("integration_next")
    assert _run_ids_of(producer) == ["nightly-20", "nightly-10", "nightly-5"]
    (architectural,) = both.producer_calls("architectural")
    assert _run_ids_of(architectural) == ["nightly-30", "nightly-20", "nightly-10"]  # judged per suite


def test_one_suite_failing_does_not_stop_the_other(both: Fake, tmp_path: Path) -> None:
    both.producer_outcome, both.failing_suite = "crash", "integration_next"

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 1
    assert result.battery_captured == ("architectural",)
    assert result.battery_failed == ("integration_next",)
    assert "producer exited 1" in result.reasons[recapture.battery_reason_key("integration_next")]
    assert _committed(both)["battery_capture_provenance"]["integration_next"] == HAND_DERIVED


def test_a_rerule_failure_names_the_refreshed_suites(both: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(battery, "_rerule_budgets", lambda: ((), "roster budgets not re-derived: boom"))
    both.producer_outcome, both.failing_suite = "crash", "architectural"

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 1
    assert result.battery_captured == ("integration_next",)
    assert result.reasons[recapture.battery_reason_key("integration_next")] == "roster budgets not re-derived: boom"
    assert "::error::battery `integration_next` roster budgets not re-derived: boom" in capsys.readouterr().err
    # the architectural key keeps its own failure only: its timings did not feed the re-rule
    assert "boom" not in result.reasons[recapture.battery_reason_key("architectural")]


def test_without_the_read_token_every_suite_fails(both: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GH_TOKEN")

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 1
    assert both.calls == []
    assert result.battery_failed == ("architectural", "integration_next")


def test_carry_forward_keeps_an_unmeasured_live_file_and_drops_a_removed_one() -> None:
    committed = _payload({"tests/a.py": 5.0, "tests/gone.py": 7.0, "tests/b.py": 9.0}, HAND_DERIVED)
    fresh = _payload({"tests/b.py": 1.0}, _junit_provenance(1))

    carried = battery.carry_forward(committed, fresh, "architectural", exists=lambda file: file != "tests/gone.py")

    durations, provenance = battery.suite_tables(carried)
    assert durations == {"tests/b.py": 1.0, "tests/a.py": 5.0}  # measured value wins; the unmeasured live file keeps its weight
    assert provenance["files_measured"] == 2
    assert provenance["carried_forward_files"] == 1
    assert provenance["carried_forward"] == ["tests/a.py"]  # named, so an unmeasured weight is not read as this capture's
    assert battery.carry_forward(committed, committed, "architectural", exists=lambda _file: True) == committed  # paired control: nothing to carry


def test_carry_forward_warns_above_the_stated_fraction(capsys: pytest.CaptureFixture[str]) -> None:
    assert battery.CARRY_FORWARD_WARN_FRACTION == 0.25
    committed = _payload({"tests/a.py": 5.0, "tests/b.py": 9.0, "tests/c.py": 1.0}, HAND_DERIVED)

    over = battery.carry_forward(committed, _payload({"tests/c.py": 1.0}, _junit_provenance(1)), "architectural", exists=lambda _file: True)

    _, provenance = battery.suite_tables(over)
    assert provenance["carried_forward_warning"].startswith("2 of 3 files carried forward")
    assert "::warning::battery `architectural` 2 of 3 files" in capsys.readouterr().err
    # paired control: 1 of 4 is exactly 25%, not over it, so no warning
    four = _payload({"tests/a.py": 5.0, "tests/b.py": 9.0, "tests/c.py": 1.0, "tests/d.py": 2.0}, HAND_DERIVED)
    measured = _payload({"tests/b.py": 9.0, "tests/c.py": 1.0, "tests/d.py": 2.0}, _junit_provenance(3))
    under = battery.carry_forward(four, measured, "architectural", exists=lambda _file: True)
    _, provenance = battery.suite_tables(under)
    assert provenance["carried_forward_files"] == 1
    assert "carried_forward_warning" not in provenance
    assert "::warning::" not in capsys.readouterr().err


def test_a_shard_that_timed_out_in_every_run_keeps_its_files_committed_weights(both: Fake, tmp_path: Path) -> None:
    shard_2 = battery.INTEGRATION_NEXT_ARTIFACTS[1]
    both.empty_artifacts = {(run_id, shard_2) for run_id in ("30", "20", "10", "5")}
    live = "tests/integration/test_on_shard_2.py"
    (battery.REPO_ROOT / live).parent.mkdir(parents=True, exist_ok=True)
    (battery.REPO_ROOT / live).write_text("", encoding="utf-8")
    payload = _committed(both)
    payload["battery_file_durations"]["integration_next"] = {live: 640.0, "tests/integration/test_removed.py": 30.0}
    both.timings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 0
    committed = _committed(both)
    assert committed["battery_file_durations"]["integration_next"] == {**NEXT_FILES, live: 640.0}
    assert committed["battery_capture_provenance"]["integration_next"]["carried_forward_files"] == 1
    assert committed["battery_capture_provenance"]["integration_next"]["carried_forward"] == [live]
    assert "integration_next" in result.battery_captured


def test_an_architectural_file_missing_from_the_backstop_junit_is_still_dropped(both: Fake, tmp_path: Path) -> None:
    live = "tests/architectural/test_unmeasured.py"
    (battery.REPO_ROOT / live).parent.mkdir(parents=True, exist_ok=True)
    (battery.REPO_ROOT / live).write_text("", encoding="utf-8")
    payload = _committed(both)
    payload["battery_file_durations"]["architectural"] = {**TWO_FILES, live: 4.0}
    both.timings_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    exit_code, _, result = _main(tmp_path)

    assert exit_code == 0
    committed = _committed(both)
    assert committed["battery_file_durations"]["architectural"] == THREE_FILES  # not carried: the single-artefact suite is unchanged
    assert "carried_forward" not in committed["battery_capture_provenance"]["architectural"]
    assert "architectural" in result.battery_captured


def test_the_shard_artefacts_are_the_ones_the_nightly_shards_upload() -> None:
    import yaml

    from scripts.ci.integration_next_shard import SHARD_COUNT

    nightly = yaml.safe_load(NIGHTLY_WORKFLOW.read_text(encoding="utf-8"))
    names = []
    for index in range(1, SHARD_COUNT + 1):
        steps = nightly["jobs"][f"integration-next-shard-{index}"]["steps"]
        names += [step["with"]["name"] for step in steps if str(step.get("uses", "")).startswith("actions/upload-artifact@")]
    assert tuple(names) == battery.INTEGRATION_NEXT_ARTIFACTS
    assert SHARD_COUNT == battery.INTEGRATION_NEXT_SHARDS


# --------------------------------------------------------------------------- #
# Workflow shape.                                                             #
# --------------------------------------------------------------------------- #


def _recapture_job() -> dict[str, Any]:
    import yaml

    job: dict[str, Any] = yaml.safe_load(RECAPTURE_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["recapture-shard-timings"]
    return job


def _step_index(steps: list[dict[str, Any]], step_id: str) -> int:
    return next(index for index, step in enumerate(steps) if step.get("id") == step_id)


def test_the_battery_step_runs_between_the_module_capture_and_publish() -> None:
    steps = _recapture_job()["steps"]
    battery_index = _step_index(steps, "battery")
    assert _step_index(steps, "capture") < battery_index
    publish_index = next(index for index, step in enumerate(steps) if "Publish" in str(step.get("name", "")))
    assert battery_index < publish_index
    step = steps[battery_index]
    assert "!cancelled()" in step["if"]  # runs even when a module capture failed
    assert "python -m scripts.ci.recapture_battery_timings --junit-root" in step["run"]
    assert step["env"][recapture.RESULT_ENV_VAR] == "${{ steps.capture.outputs.result }}"


def test_the_battery_step_gets_only_the_read_only_workflow_token() -> None:
    job = _recapture_job()
    step = job["steps"][_step_index(job["steps"], "battery")]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert recapture.SECRET_NAME not in step["env"]
    assert job["permissions"] == {"contents": "read", "actions": "read"}


def test_publish_takes_the_combined_result_and_runs_on_either_drift() -> None:
    steps = _recapture_job()["steps"]
    publish = next(step for step in steps if "Publish" in str(step.get("name", "")))
    assert "steps.battery.outputs.drift == 'true'" in publish["if"]
    assert "steps.capture.outputs.drift == 'true'" in publish["if"]
    assert publish["env"][recapture.RESULT_ENV_VAR] == "${{ steps.battery.outputs.result || steps.capture.outputs.result }}"


def test_the_downloaded_artefact_is_the_one_the_nightly_backstop_uploads() -> None:
    import yaml

    nightly = yaml.safe_load(NIGHTLY_WORKFLOW.read_text(encoding="utf-8"))
    uploads = [step for step in nightly["jobs"]["architectural-backstop"]["steps"] if str(step.get("uses", "")).startswith("actions/upload-artifact@")]
    assert [step["with"]["name"] for step in uploads] == [battery.ARTIFACT_NAME]
    assert NIGHTLY_WORKFLOW.name == battery.NIGHTLY_WORKFLOW


def test_the_job_timeout_covers_the_merge_and_the_battery_step() -> None:

    # Since the parallel capture (2026-12-15) the module captures run in their own jobs; this
    # job merges their output (JSON only), so its limit covers setup, the battery step and publish.
    job = _recapture_job()
    merge_step = job["steps"][_step_index(job["steps"], "capture")]
    assert "--budget-seconds" not in merge_step["run"] and "recapture_shard_timings merge" in merge_step["run"]
    battery_step = job["steps"][_step_index(job["steps"], "battery")]
    setup_merge_and_publish = 10 * 60
    total = int(battery_step["timeout-minutes"]) * 60 + setup_merge_and_publish
    assert total <= int(job["timeout-minutes"]) * 60


def test_the_producer_timeout_leaves_the_step_time_to_report_it() -> None:
    """The step limit also covers the artefact downloads, so one producer bound per suite sits well inside it."""
    job = _recapture_job()
    battery_step = job["steps"][_step_index(job["steps"], "battery")]
    step_limit_seconds = int(battery_step["timeout-minutes"]) * 60
    assert step_limit_seconds // 2 >= battery.PRODUCER_TIMEOUT_SECONDS * len(battery.SOURCES)


def test_the_script_runs_bare_without_pythonpath() -> None:
    """A main-only scheduled script must import ``scripts.*`` on its own (no PYTHONPATH from the runner)."""
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    script = recapture.REPO_ROOT / "scripts" / "ci" / "recapture_battery_timings.py"
    proc = subprocess.run(["python3", str(script), "--help"], cwd=recapture.REPO_ROOT, env=env, capture_output=True, text=True, check=False, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "--junit-root" in proc.stdout


# --------------------------------------------------------------------------- #
# Roster budgets re-derived by the rule (#7115).                               #
# --------------------------------------------------------------------------- #

_ROSTER = (
    "special_tiers:\n  architectural:\n    workers: 4\n"
    "    base: {{paths: [tests/architectural], marker: not performance, deselect: []}}\n"
    "    fast_gate:\n      job: architectural-fast\n      max_file_budget_seconds: 90\n      max_total_measured_seconds: 300\n"
    "      # a comment the edit must keep\n"
    "      roster:\n"
    '      - {{path: tests/architectural/test_a.py, budget_seconds: {a}, reason: "red 8x, kept: verbatim"}}\n'
    '      - {{path: tests/architectural/test_z.py, budget_seconds: 44, reason: "untimed"}}\n'
    "    shards: {{job: architectural-heavy, shard_count: 2, granularity: file, timings_key: architectural}}\n"
)


def test_rerule_sets_each_timed_budget_by_the_rule_and_keeps_every_other_byte() -> None:
    rerule = battery_roster_budgets.rerule_registry(_ROSTER.format(a=88), {"tests/architectural/test_a.py": 32.153})
    assert rerule.changed == {"tests/architectural/test_a.py": (88, 49)}
    assert rerule.text == _ROSTER.format(a=49), "only the number moved; the untimed row, comments and reasons are kept"


def test_paired_control_a_roster_on_its_rule_is_left_alone() -> None:
    rerule = battery_roster_budgets.rerule_registry(_ROSTER.format(a=49), {"tests/architectural/test_a.py": 32.153})
    assert rerule.changed == {}
    assert rerule.text == _ROSTER.format(a=49)


def test_rerule_refuses_a_roster_row_it_cannot_edit_in_place() -> None:
    multi_line = _ROSTER.format(a=10).replace(
        '      - {path: tests/architectural/test_a.py, budget_seconds: 10, reason: "red 8x, kept: verbatim"}\n',
        "      - path: tests/architectural/test_a.py\n        budget_seconds: 10\n        reason: multi-line\n",
    )
    with pytest.raises(ValueError, match="one-line form"):
        battery_roster_budgets.rerule_registry(multi_line, {"tests/architectural/test_a.py": 40.0})


def test_the_committed_roster_is_on_its_rule() -> None:
    """Today's registry against today's table: nothing to re-derive (the roster test's rule check, from the producer's side)."""
    import yaml

    from scripts.ci.battery_partition_plugin import load_battery_spec, load_battery_timings

    registry = recapture.REGISTRY_PATH.read_text(encoding="utf-8")
    spec = load_battery_spec(yaml.safe_load(registry))
    table = load_battery_timings(json.loads(recapture.TIMINGS_PATH.read_text(encoding="utf-8")), spec.timings_key)
    assert battery_roster_budgets.rerule_registry(registry, table).changed == {}


def test_the_battery_step_re_derives_off_rule_budgets_and_publishes_them(fake: Fake, tmp_path: Path) -> None:
    fake.registry_path.write_text(_ROSTER.format(a=77), encoding="utf-8")
    fake.timings_path.write_text(json.dumps(_payload(TWO_FILES, _junit_provenance(2)), indent=2) + "\n", encoding="utf-8")
    fake.fresh = dict(TWO_FILES)  # the table itself is current: only the budgets are off

    exit_code, outputs, result = _main(tmp_path)

    assert exit_code == 0
    assert result.battery_captured == ()
    assert result.battery_budgets == ("tests/architectural/test_a.py",)
    assert outputs["drift"] == "true"
    assert fake.registry_path.read_text(encoding="utf-8") == _ROSTER.format(a=10)


def test_a_registry_the_step_cannot_edit_fails_the_battery_step_and_is_left_alone(fake: Fake, tmp_path: Path) -> None:
    broken = _ROSTER.format(a=77).replace(
        '      - {path: tests/architectural/test_a.py, budget_seconds: 77, reason: "red 8x, kept: verbatim"}\n',
        "      - path: tests/architectural/test_a.py\n        budget_seconds: 77\n        reason: multi-line\n",
    )
    fake.registry_path.write_text(broken, encoding="utf-8")

    exit_code, _outputs, result = _main(tmp_path)

    assert exit_code == 1
    assert result.battery_failed == ("architectural",)
    assert "roster budgets not re-derived" in result.reasons["battery:architectural"]
    assert fake.registry_path.read_text(encoding="utf-8") == broken


def test_rerule_files_leaves_a_registry_without_a_roster_alone(tmp_path: Path) -> None:
    registry, timings = tmp_path / "registry.yml", tmp_path / "timings.json"
    registry.write_text("modules:\n- module: a\n", encoding="utf-8")
    timings.write_text("{}\n", encoding="utf-8")
    assert battery_roster_budgets.rerule_files(registry, timings) == {}
    assert registry.read_text(encoding="utf-8") == "modules:\n- module: a\n"
