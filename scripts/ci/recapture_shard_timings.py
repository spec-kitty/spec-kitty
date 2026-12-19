"""Scheduled recapture of drifted shard-timings entries, for every registry module
(mission shared-collection-and-shard-recapture-01M42V58, WP04; originally the
charter-only recapture of mission per-pr-shard-timings-recapture-friction-01M3H7V8,
spec-kitty#5189).

``.github/ci-shard-timings.json`` records, per registry module, how many tests the
shard collects and how long each took. A module's recorded count drifts away from
live collection whenever tests are added or removed, and the per-PR gate only warns
about it. This script is the automatic remediation: a scheduled workflow invokes
:func:`main` in up to four phases (``detect`` / ``capture`` / ``merge`` / ``publish``) and
the result is a pull request that refreshes the stale entries. The workflow runs
``capture`` twice: once without ``--write`` to list the drifted modules, then once per
drifted module (``--write --module <name>``) in parallel jobs, so the run's time is the
slowest module's instead of the sum of all of them; ``merge`` folds those jobs' output into
one timings file and one result for the battery refresh and ``publish``.

What a ``capture`` run does
---------------------------
1. **Collection-only pass.** Each candidate module's collected **node ids** are listed
   without running a test (``pytest --collect-only``, over the directories and marker
   expression the canonical producer uses, so "collected" means the same thing here and
   there). Each pass is capped at :data:`COUNT_PASS_TIMEOUT_SECONDS`, and none starts once
   the time budget is spent: the modules not collected are reported as ``deferred``, never
   as clean.
2. A module is **drifted** when its provenance record is missing or not valid
   (:func:`is_valid_capture`), when the collected **identity set** differs from the
   committed ``module_test_node_durations`` (a rename/replacement at an unchanged count
   included -- a count-only check saw nothing), when the entry is still the retired
   positional shape (no node ids: a recapture is what migrates it), or when its committed
   tables disagree with each other (:func:`drift_reasons`).
3. Each drifted module is captured by the canonical producer, oldest provenance first,
   **one resolved test directory per subprocess** (#7656): ``--part <dir>`` writes each
   directory's capture to a scratch file under :data:`DEFAULT_CAPTURE_TIMEOUT_SECONDS`
   of its own, and ``--from-parts ... --write`` merges the parts into the module's one
   record. No part starts once the time budget is spent: a module cut off between two
   parts is restored and reported as ``deferred`` with the modules that never started.
   The next run recomputes drift, so no state is kept.
4. A capture is **valid** when its provenance record carries the run id this script passed
   in, exit status 0 or 1, at least one measured test, and its committed slice is
   structurally complete (:func:`capture_shard_timings.validate_module_tables`: exact
   node ids, usable durations, and every derived projection agreeing). An invalid capture
   (a crash, a collection error, a timeout, a payload whose ids and durations do not line
   up) restores the committed file byte for byte and the module is reported as ``failed``;
   the remaining modules are still processed. A capture whose pytest exit status was 1 is
   kept -- the durations are complete -- but it is reported as **captured with failing
   tests**, never as a clean capture.
5. The machine-readable result (``drifted`` / ``captured`` / ``failed`` / ``deferred``)
   and a job-summary table are written. Exit status is 1 when any module failed.

Shard counts are not touched here: the existing skew check reports a count that no
longer fits (``tests/architectural/test_module_shard_registry.py``).

Open proposal
-------------
The proposal branch (:data:`RECAPTURE_BRANCH`) has at most one open pull request. When
one is open, the ``capture`` phase starts from that branch's timings file for the modules
the proposal already refreshed (:func:`overlay_proposal`), so a nightly run continues the
work instead of repeating it, and the ``publish`` phase adds an ordinary follow-up commit
with a plain (never forced) push. The force push survives only on the path where no pull
request is open on the branch.

Credential split (F1 / #5271)
-----------------------------
The write-scoped ``CHARTER_SHARD_RECAPTURE_TOKEN`` is wired into the ``detect`` and
``publish`` steps only. The ``capture`` phase runs test code for a long time, refuses to
run when the token is in its environment (:func:`_refuse_if_token_present`) and starts
every subprocess from :func:`_scrubbed_env`. ``git push`` receives the credential through a
one-shot ``GIT_CONFIG_*`` ``http.extraheader`` entry (:func:`_push_env`), ``gh`` through
``GH_TOKEN`` (:func:`_gh_env`); never argv, never a persisted git config.

A rejected push (HTTP 403, ``Permission ... denied``) is reported in words the operator
can act on (:func:`push_failure_message`): the token cannot write to the repository.
Code cannot fix that; the message says which secret to fix.

Invoked as ``python -m scripts.ci.recapture_shard_timings <detect|capture|publish>
[--module NAME]... [--budget-seconds N] [--write]``. See :func:`main`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Actions runs this trusted-checkout script before installing the package, and
# ``scripts.ci`` resolves as a namespace package only with the repo root on the
# path. Resolve from the script, never the caller's cwd.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.ci import battery_roster_budgets, bot_pr_publish, capture_shard_timings  # noqa: E402  (import after the path guard above)
from kernel.clock import datetime, now_utc, parse_iso, timedelta  # noqa: E402  (src/ is on the path once the producer is imported)

#: The fixed recapture head branch. GitHub permits only one open PR per head branch into
#: a given base, so a duplicate recapture PR from this workflow is structurally impossible.
RECAPTURE_BRANCH = "ci/recapture-shard-timings"

#: The dedicated PAT/App-token secret NAME (never a value). Never ``GITHUB_TOKEN``.
SECRET_NAME = "CHARTER_SHARD_RECAPTURE_TOKEN"  # noqa: S105  # env-var name, not a secret value

#: The phases the workflow invokes this script with, as its one positional argument.
PHASE_DETECT = "detect"
PHASE_CAPTURE = "capture"
PHASE_PUBLISH = "publish"
PHASE_PROPOSAL_CHECK = "proposal-check"
PHASE_MERGE = "merge"
PHASES = (PHASE_DETECT, PHASE_CAPTURE, PHASE_MERGE, PHASE_PUBLISH, PHASE_PROPOSAL_CHECK)

#: In a ``merge`` part directory: the timings file a per-module capture job left behind, and its result.
PART_TIMINGS_NAME = "ci-shard-timings.json"
PART_RESULT_NAME = "result.json"

#: An open recapture proposal older than this fails the strict job (#7114): the strict check
#: grades the recapture output, so main's committed tables are only as fresh as the proposal's merge.
PROPOSAL_MAX_AGE_DAYS = 3
_REGISTRY_GIT_PATH = ".github/ci-module-registry.yml"

#: ``detect`` -> ``capture``: whether a recapture proposal is open (``true`` / ``false``).
PROPOSAL_OPEN_ENV_VAR = "RECAPTURE_PROPOSAL_OPEN"
#: ``capture`` -> ``publish``: the machine-readable :class:`RecaptureResult` as one JSON line.
RESULT_ENV_VAR = "RECAPTURE_RESULT"

#: A single producer subprocess may run this long. The longest module (``charter``) took
#: roughly 25 minutes on a runner in the runs that hit the old 30-minute job cap, so 35
#: minutes leaves 40% headroom while still bounding a hung capture.
DEFAULT_CAPTURE_TIMEOUT_SECONDS = 35 * 60

#: The count-only pass of one module may run this long. It collects without running a test
#: (seconds in practice); the bound only stops a hung collection from consuming the job
#: limit (NFR-007). A pass that exceeds it is a failed module, never a clean one.
COUNT_PASS_TIMEOUT_SECONDS = 5 * 60

#: Every ambient token variable stripped from each subprocess environment by
#: :func:`_scrubbed_env` before the one credential that subprocess needs is added back.
_TOKEN_ENV_VARS = (SECRET_NAME, "GH_TOKEN", "GITHUB_TOKEN")

#: The git config key the push credential is scoped to (``scripts/ci/bot_pr_publish.py``).
_PUSH_EXTRAHEADER_KEY = bot_pr_publish.PUSH_EXTRAHEADER_KEY

#: Reuse the canonical paths -- single source of truth, never a second literal.
TIMINGS_PATH = capture_shard_timings.TIMINGS_PATH
REGISTRY_PATH = capture_shard_timings.REGISTRY_PATH
_TIMINGS_GIT_PATH = ".github/ci-shard-timings.json"

#: The producer's per-module tables: durations, count, summed seconds, provenance.
_DURATIONS_KEY = "module_test_durations"
_COUNT_KEY = "module_test_count"
_SECONDS_KEY = "module_duration_seconds"
_PROVENANCE_KEY = "module_capture_provenance"
#: The identity-keyed authority (``capture_shard_timings`` / ``shard_select`` own the name).
_NODE_DURATIONS_KEY = capture_shard_timings.MODULE_NODE_DURATIONS_KEY
_MODULE_TABLE_KEYS = (_NODE_DURATIONS_KEY, _DURATIONS_KEY, _COUNT_KEY, _SECONDS_KEY, _PROVENANCE_KEY)

#: The producer's per-suite battery tables (``scripts/ci/recapture_battery_timings.py``
#: refreshes them from nightly junit, #6365): durations and provenance, written as a pair.
_BATTERY_DURATIONS_KEY = "battery_file_durations"
_BATTERY_PROVENANCE_KEY = "battery_capture_provenance"

#: Pytest exit statuses that mean "the suite ran" (0 clean, 1 some tests failed).
_VALID_EXIT_CODES = (0, 1)
_NODE_ID_SEPARATOR = "::"

#: Fixed, non-human bot identity for the recapture commit -- never the PAT owner's own.
COMMIT_AUTHOR_NAME = bot_pr_publish.COMMIT_AUTHOR_NAME
COMMIT_AUTHOR_EMAIL = bot_pr_publish.COMMIT_AUTHOR_EMAIL

#: Fixed commit subject / PR title.
COMMIT_MESSAGE = "chore(ci): automated shard-timings recapture"

#: PR-body template; the ``{captured}``/``{failed}``/``{deferred}`` fields are module lists,
#: the ``{battery_*}`` fields battery suite lists.
PR_BODY_TEMPLATE = (
    "Automated recapture opened by the scheduled `ci-shard-recapture.yml` workflow "
    "(`scripts/ci/recapture_shard_timings.py`, `scripts/ci/recapture_battery_timings.py`). "
    "Refreshes the drifted entries in `.github/ci-shard-timings.json`.\n\n"
    "- Captured: {captured}\n"
    "- Captured with failing tests (durations complete): {captured_with_failures}\n"
    "- Failed (committed data left unchanged): {failed}\n"
    "- Deferred (time budget spent, retried next run): {deferred}\n"
    "- Battery tables refreshed from nightly junit: {battery_captured}\n"
    "- Battery tables that could not be refreshed: {battery_failed}\n"
    "- Roster budgets re-derived by the rule in `.github/ci-module-registry.yml`: {battery_budgets}\n\n"
    "Workflow run: `{run_url}`. See spec-kitty#5189, spec-kitty#6365 and spec-kitty#7115."
)

_NONE_LABEL = "none"


# --------------------------------------------------------------------------- #
# Pure decisions -- no filesystem, no subprocess.                             #
# --------------------------------------------------------------------------- #


def is_valid_capture(provenance: Mapping[str, object] | None) -> bool:
    """The single authority for "this provenance record is a trustworthy capture".

    Valid when the capture run's ``exit_code`` is 0 (clean) or 1 (some measured tests
    failed -- the durations are still complete) AND at least one test was measured
    (``unique_tests_measured`` above zero). Any other pytest exit status (2 interrupted /
    collection error, 3 internal error, 4 usage error, 5 nothing collected) means the
    suite never ran, so the recorded entry is empty or garbage; committing it would
    silently replace a real timings table. A part-wise record (#7656) is valid only when
    its ``parts`` cover every captured directory from the record's own run
    (:func:`capture_shard_timings.provenance_parts_problem`). The recapture script and the
    provenance completeness check share this predicate (research D-11).
    """
    if not isinstance(provenance, Mapping) or capture_shard_timings.provenance_parts_problem(provenance) is not None:
        return False
    exit_code = provenance.get("exit_code")
    measured = provenance.get("unique_tests_measured")
    if isinstance(exit_code, bool) or isinstance(measured, bool):
        return False
    return isinstance(exit_code, int) and isinstance(measured, int) and exit_code in _VALID_EXIT_CODES and measured > 0


def capture_is_trustworthy(pytest_exit_code: int | None, after_length: int) -> bool:
    """Gate a capture on the pytest exit code AND a non-empty captured module.

    A thin view over :func:`is_valid_capture` for callers holding the two raw values.
    """
    return is_valid_capture({"exit_code": pytest_exit_code, "unique_tests_measured": after_length})


def _provenance_of(timings: Mapping[str, Any], module: str) -> Mapping[str, object] | None:
    records = timings.get(_PROVENANCE_KEY)
    record = records.get(module) if isinstance(records, Mapping) else None
    return record if isinstance(record, Mapping) else None


def _committed_count(timings: Mapping[str, Any], module: str) -> int | None:
    counts = timings.get(_COUNT_KEY)
    count = counts.get(module) if isinstance(counts, Mapping) else None
    if isinstance(count, int) and not isinstance(count, bool):
        return count
    durations = timings.get(_DURATIONS_KEY)
    listed = durations.get(module) if isinstance(durations, Mapping) else None
    return len(listed) if isinstance(listed, list) else None


def has_valid_provenance(timings: Mapping[str, Any], module: str) -> bool:
    """True when *module*'s committed provenance record is a valid capture."""
    return is_valid_capture(_provenance_of(timings, module))


def _committed_node_durations(timings: Mapping[str, Any], module: str) -> Mapping[str, Any] | None:
    table = timings.get(_NODE_DURATIONS_KEY)
    row = table.get(module) if isinstance(table, Mapping) else None
    return row if isinstance(row, Mapping) else None


def _identity_drift(collected_ids: Sequence[str], committed: Mapping[str, Any]) -> str | None:
    """Why the collected *collected_ids* no longer match *committed*, or ``None`` when they do.

    Identity, not count: a renamed or replaced test keeps the count identical, and a
    reordered-but-identical set is NOT drift (the weights are keyed by id).
    """
    added = sorted(set(collected_ids) - set(committed))
    removed = sorted(set(committed) - set(collected_ids))
    if not added and not removed:
        return None
    return f"{len(added)} collected node id(s) not in the committed timings, {len(removed)} committed node id(s) no longer collected"


def drift_reasons(modules: Sequence[str], timings: Mapping[str, Any], collected: Mapping[str, Sequence[str]]) -> dict[str, str]:
    """``{module: why}`` for every module whose committed entry no longer matches reality.

    A module drifts when its provenance is missing or not valid, when its committed tables
    disagree with each other or still use the retired positional shape, when the collected
    count differs, or when the collected **node ids** differ from the committed identity
    table. A module with a valid provenance and no entry in *collected* cannot be judged
    and is left out; the caller reports the failed collection pass separately instead of
    treating the module as clean.
    """
    reasons: dict[str, str] = {}
    for module in modules:
        if not has_valid_provenance(timings, module):
            reasons[module] = "no valid capture provenance"
            continue
        collected_ids = collected.get(module)
        if collected_ids is None:
            continue
        parts: list[str] = []
        committed_count = _committed_count(timings, module)
        if committed_count != len(collected_ids):
            parts.append(f"count {committed_count if committed_count is not None else 'unrecorded'} -> {len(collected_ids)}")
        problem = capture_shard_timings.validate_module_tables(timings, module)
        if problem is not None:
            parts.append(problem)
        elif (identity := _identity_drift(collected_ids, _committed_node_durations(timings, module) or {})) is not None:
            parts.append(identity)
        if parts:
            reasons[module] = "; ".join(parts)
    return reasons


def drifted_modules(modules: Sequence[str], timings: Mapping[str, Any], collected: Mapping[str, Sequence[str]]) -> list[str]:
    """The modules whose committed entry no longer matches reality (see :func:`drift_reasons`)."""
    return list(drift_reasons(modules, timings, collected))


def order_oldest_first(modules: Sequence[str], timings: Mapping[str, Any]) -> list[str]:
    """Longest-untouched first: missing provenance first of all, then oldest ``captured_at``.

    ``captured_at`` is an ISO-8601 UTC timestamp, which sorts correctly as text. Ties break
    by module name so the order is deterministic.
    """

    def key(module: str) -> tuple[str, str]:
        record = _provenance_of(timings, module)
        captured_at = record.get("captured_at") if record else None
        return (captured_at if isinstance(captured_at, str) else "", module)

    return sorted(modules, key=key)


def overlay_proposal(baseline: Mapping[str, Any], proposal: Mapping[str, Any]) -> dict[str, Any]:
    """*baseline* with the modules the open proposal already refreshed taken from *proposal*.

    A module counts as refreshed by the proposal when its provenance record differs from the
    baseline's. Only those modules' four tables move; every other key (including modules the
    primary branch changed after the proposal was cut) stays as the baseline has it, so the
    follow-up commit never reverts unrelated changes. A battery suite moves the same way: its
    two tables are taken from the proposal when its provenance record differs (#6365).
    """
    merged: dict[str, Any] = dict(baseline)
    _overlay_battery_suites(merged, baseline, proposal)
    proposal_records = proposal.get(_PROVENANCE_KEY)
    if not isinstance(proposal_records, Mapping):
        return merged
    for module, record in proposal_records.items():
        if _provenance_of(baseline, module) == record:
            continue
        for key in _MODULE_TABLE_KEYS:
            source = proposal.get(key)
            if isinstance(source, Mapping) and module in source:
                merged[key] = {**(merged.get(key) or {}), module: source[module]}
    return merged


def _overlay_battery_suites(merged: dict[str, Any], baseline: Mapping[str, Any], proposal: Mapping[str, Any]) -> None:
    """Move into *merged* every battery suite whose provenance the proposal changed."""
    proposal_records = proposal.get(_BATTERY_PROVENANCE_KEY)
    proposal_durations = proposal.get(_BATTERY_DURATIONS_KEY)
    if not isinstance(proposal_records, Mapping) or not isinstance(proposal_durations, Mapping):
        return
    baseline_records = baseline.get(_BATTERY_PROVENANCE_KEY)
    baseline_records = baseline_records if isinstance(baseline_records, Mapping) else {}
    for suite, record in proposal_records.items():
        if baseline_records.get(suite) == record or suite not in proposal_durations:
            continue
        merged[_BATTERY_DURATIONS_KEY] = {**(merged.get(_BATTERY_DURATIONS_KEY) or {}), suite: proposal_durations[suite]}
        merged[_BATTERY_PROVENANCE_KEY] = {**(merged.get(_BATTERY_PROVENANCE_KEY) or {}), suite: record}


def _format_modules(modules: Sequence[str]) -> str:
    return ", ".join(f"`{module}`" for module in modules) if modules else _NONE_LABEL


@dataclass(frozen=True)
class RecaptureResult:
    """The outcome of one ``capture`` run, threaded to ``publish`` as one JSON line.

    ``battery_captured`` / ``battery_failed`` name battery suites (not modules) refreshed, or
    not, from nightly junit by ``scripts/ci/recapture_battery_timings.py``; a battery failure's
    reason is keyed ``battery:<suite>`` in *reasons*.

    ``drift_reasons`` says WHY each drifted module was picked (count change, identity
    change, legacy shape, self-inconsistent tables), so a reader can tell a rename from a
    growth. ``captured_with_failures`` names modules whose capture ran with pytest exit
    status 1: their durations are complete and publishable, but the measured run had
    failing tests and this result must never present that as a clean capture.
    """

    drifted: tuple[str, ...] = ()
    captured: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    deferred: tuple[str, ...] = ()
    reasons: Mapping[str, str] = field(default_factory=dict)
    battery_captured: tuple[str, ...] = ()
    battery_failed: tuple[str, ...] = ()
    captured_with_failures: tuple[str, ...] = ()
    drift_reasons: Mapping[str, str] = field(default_factory=dict)
    #: Roster files whose ``budget_seconds`` the battery step re-derived by the rule (#7115).
    battery_budgets: tuple[str, ...] = ()

    def to_json(self) -> str:
        return json.dumps(
            {
                "drifted": list(self.drifted),
                "captured": list(self.captured),
                "failed": list(self.failed),
                "deferred": list(self.deferred),
                "reasons": dict(self.reasons),
                "battery_captured": list(self.battery_captured),
                "battery_failed": list(self.battery_failed),
                "captured_with_failures": list(self.captured_with_failures),
                "drift_reasons": dict(self.drift_reasons),
                "battery_budgets": list(self.battery_budgets),
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, raw: str) -> RecaptureResult:
        payload = json.loads(raw)
        return cls(
            drifted=tuple(payload["drifted"]),
            captured=tuple(payload["captured"]),
            failed=tuple(payload["failed"]),
            deferred=tuple(payload["deferred"]),
            reasons=dict(payload.get("reasons", {})),
            battery_captured=tuple(payload.get("battery_captured", ())),
            battery_failed=tuple(payload.get("battery_failed", ())),
            captured_with_failures=tuple(payload.get("captured_with_failures", ())),
            drift_reasons=dict(payload.get("drift_reasons", {})),
            battery_budgets=tuple(payload.get("battery_budgets", ())),
        )

    @property
    def publishable(self) -> bool:
        """True when a module or battery suite holds a fresh, valid capture, or roster budgets were re-derived."""
        return bool(self.captured or self.battery_captured or self.battery_budgets)

    def _outcome_cell(self, module: str, outcome: str) -> str:
        drift = self.drift_reasons.get(module)
        return f"{outcome} \N{EM DASH} drifted: {drift}" if drift else outcome

    def summary_table(self) -> str:
        """A markdown job-summary table: one row per drifted module, then the failures' reasons."""
        lines = ["| module | outcome |", "| --- | --- |"]
        for module in self.captured:
            outcome = "captured (some measured tests failed; durations complete)" if module in self.captured_with_failures else "captured"
            lines.append(f"| `{module}` | {self._outcome_cell(module, outcome)} |")
        for module in self.failed:
            lines.append(f"| `{module}` | {self._outcome_cell(module, 'failed: ' + self.reasons.get(module, 'invalid capture'))} |")
        lines += [f"| `{module}` | {self._outcome_cell(module, 'deferred (' + self.reasons.get(module, 'time budget spent') + ')')} |" for module in self.deferred]
        lines += [f"| battery `{suite}` | refreshed from nightly junit |" for suite in self.battery_captured]
        lines += [f"| battery `{suite}` | failed: {self.reasons.get(battery_reason_key(suite), 'invalid capture')} |" for suite in self.battery_failed]
        if self.battery_budgets:
            lines.append(f"| battery roster | {len(self.battery_budgets)} budget(s) re-derived by the rule: {_format_modules(self.battery_budgets)} |")
        if len(lines) == 2:
            lines.append("| _none_ | nothing drifted |")
        return "\n".join(lines)

    def proposal_body(self, run_url: str) -> str:
        return PR_BODY_TEMPLATE.format(
            captured=_format_modules(self.captured),
            captured_with_failures=_format_modules(self.captured_with_failures),
            failed=_format_modules(self.failed),
            deferred=_format_modules(self.deferred),
            battery_captured=_format_modules(self.battery_captured),
            battery_failed=_format_modules(self.battery_failed),
            battery_budgets=_format_modules(self.battery_budgets),
            run_url=run_url,
        )

    def commit_message(self) -> str:
        message = (
            f"{COMMIT_MESSAGE}\n\nCaptured: {_format_modules(self.captured)}\nFailed: {_format_modules(self.failed)}\nDeferred: {_format_modules(self.deferred)}"
        )
        if self.captured_with_failures:
            message += f"\nCaptured with failing tests (durations complete): {_format_modules(self.captured_with_failures)}"
        if self.battery_captured or self.battery_failed:
            message += f"\nBattery refreshed: {_format_modules(self.battery_captured)}\nBattery failed: {_format_modules(self.battery_failed)}"
        if self.battery_budgets:
            message += f"\nRoster budgets re-derived: {_format_modules(self.battery_budgets)}"
        return message


def battery_reason_key(suite: str) -> str:
    """The *reasons* key of a battery suite's failure (kept apart from module names)."""
    return f"battery:{suite}"


def find_open_recapture_pr(open_prs: Sequence[Mapping[str, object]]) -> int | None:
    """Match ONLY on head branch == RECAPTURE_BRANCH. An unrelated PR that also touches
    .github/ci-shard-timings.json on a different head (e.g. #5175/#5177) is never matched.

    A malformed ``number`` field on the matching PR fails loudly -- never silently coerced to
    ``None``, which is indistinguishable from a genuine "no open PR" answer.
    """
    return bot_pr_publish.find_open_pr(open_prs, RECAPTURE_BRANCH)


def require_recapture_token() -> str:
    """Truthy check ONLY. Never falls back to GH_TOKEN/GITHUB_TOKEN -- that fallback would
    silently reintroduce the anti-recursion / CI-gate-bypass risk. Fails loud
    (::error:: + non-zero exit) BEFORE any gh/git call."""
    return bot_pr_publish.require_token(SECRET_NAME)


_PERMISSION_DENIED = re.compile(r"\b403\b|Permission to .+ denied|Permission denied", re.IGNORECASE)
_NOT_FAST_FORWARD = re.compile(r"non-fast-forward|fetch first|\[rejected\]", re.IGNORECASE)


def push_failure_message(stderr: str, *, forced: bool) -> str:
    """The operator-facing text for a rejected ``git push``, from git's own stderr.

    HTTP 403 / ``Permission ... denied`` means the token in :data:`SECRET_NAME` cannot write
    to the repository (#5536); a refused fast-forward means the proposal branch moved while
    this run was working (a follow-up is never forced). Anything else keeps git's stderr.
    """
    if _PERMISSION_DENIED.search(stderr):
        return (
            f"git push was rejected with a permission error: the token in the repository secret {SECRET_NAME} "
            "lacks write access to repository contents. The capture succeeded; nothing was published. "
            f"Fix the secret (a token with `contents: write` on this repository), then re-run this workflow. git said: {stderr.strip()}"
        )
    if not forced and _NOT_FAST_FORWARD.search(stderr):
        return (
            f"git push was refused because {RECAPTURE_BRANCH} moved while this run was working; the follow-up commit "
            f"was NOT forced. The next scheduled run starts from the new base. git said: {stderr.strip()}"
        )
    return f"git push failed: {stderr.strip()}"


# --------------------------------------------------------------------------- #
# Edge -- gh/git/pytest/filesystem at the boundary. Tests replace these by    #
# monkeypatching ``subprocess.run`` and the module's own path constants.      #
# --------------------------------------------------------------------------- #


def _now_seconds() -> float:
    """Seconds since the epoch through the repository's one clock door (``kernel.clock``)."""
    from kernel.clock import now_utc  # path set by the producer import above

    return now_utc().timestamp()


def _scrubbed_env() -> dict[str, str]:
    """A copy of ``os.environ`` with every token variable (:data:`_TOKEN_ENV_VARS`) removed --
    the base environment for every subprocess, so none inherits the PAT implicitly."""
    return bot_pr_publish.scrubbed_env(_TOKEN_ENV_VARS)


def _push_auth_header(token: str) -> str:
    """The ``http.extraheader`` value for a credential-free checkout (``bot_pr_publish``)."""
    return bot_pr_publish.push_auth_header(token)


def _push_env(token: str) -> dict[str, str]:
    """The environment for a git subprocess that talks to the remote: :func:`_scrubbed_env`
    plus a one-shot, env-scoped ``http.extraheader`` entry carrying the credential."""
    return bot_pr_publish.push_env(token, _TOKEN_ENV_VARS)


def _gh_env(token: str) -> dict[str, str]:
    """The ``gh`` subprocess environment -- :func:`_scrubbed_env` plus ``GH_TOKEN``."""
    return bot_pr_publish.gh_env(token, _TOKEN_ENV_VARS)


def _redact(text: str, token: str) -> str:
    """*text* with the token (raw and header-encoded) masked, for anything printed to the log."""
    return bot_pr_publish.redact(text, token)


_run_subprocess_or_die = bot_pr_publish.run_or_die


def _list_open_recapture_prs(repository: str, token: str) -> list[dict[str, object]]:
    """``gh pr list`` edge -- authenticated with *token* (never ``GITHUB_TOKEN``).

    Returns the parsed JSON array verbatim; :func:`find_open_recapture_pr` does the actual
    head-branch matching.
    """
    return bot_pr_publish.list_open_prs(repository, RECAPTURE_BRANCH, token, _TOKEN_ENV_VARS)


_write_job_summary = bot_pr_publish.write_job_summary
_run_url = bot_pr_publish.run_url
_write_github_output = bot_pr_publish.write_github_output


def _refuse_if_token_present() -> bool:
    """True (after an ``::error::``) when the PAT is in this process's environment.
    The capture phase must never run test code with the write credential reachable; a
    workflow that wires the secret into the capture step is a defect to fail loud on."""
    if SECRET_NAME in os.environ:
        print(
            f"::error::{SECRET_NAME} is present in the capture phase's environment -- refusing to "
            "run the capture with the write credential exposed (wire it into the detect and publish steps only)",
            file=sys.stderr,
        )
        return True
    return False


def _read_timings(path: Path | None = None) -> dict[str, Any]:
    payload = json.loads((path or TIMINGS_PATH).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        print(f"::error::{(path or TIMINGS_PATH).name} did not parse to a mapping", file=sys.stderr)
        raise SystemExit(1)
    return payload


def _write_timings(payload: Mapping[str, Any], path: Path | None = None) -> None:
    """Write *payload* exactly the way the producer does (indent 2, trailing newline)."""
    (path or TIMINGS_PATH).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _load_registry() -> dict[str, Any]:
    import yaml  # local import: the pure decisions need no YAML

    payload = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        print(f"::error::{REGISTRY_PATH.name} did not parse to a mapping", file=sys.stderr)
        raise SystemExit(1)
    return payload


def _registry_modules(registry: Mapping[str, Any]) -> list[str]:
    return [str(row["module"]) for row in registry.get("modules", []) if row.get("module")]


def _collect_node_ids(module: str, registry: dict[str, Any]) -> tuple[str, ...]:
    """The node ids *module*'s shard collects, without running any of them.

    Same test directories (the producer's resolver), marker expression and ``"::"`` node-id
    filter the shard and the producer use. The exact ids -- not just their count -- are what
    identity drift is judged on. Raises ``RuntimeError`` (naming why) when the pass fails,
    times out (:data:`COUNT_PASS_TIMEOUT_SECONDS`) or collects nothing -- the caller reports
    the module as failed rather than treating an unknown collection as clean.
    """
    try:
        test_dirs = capture_shard_timings.resolve_test_dirs(registry, module)
    except (KeyError, FileNotFoundError) as exc:
        raise RuntimeError(f"cannot resolve test directories: {exc}") from exc
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", *test_dirs, "-m", capture_shard_timings.SELECTION_MARKER_EXPR, "--collect-only", "-q"],
            cwd=REPO_ROOT,
            env=_scrubbed_env(),
            capture_output=True,
            text=True,
            check=False,
            timeout=COUNT_PASS_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"count-only collection timed out after {COUNT_PASS_TIMEOUT_SECONDS}s") from exc
    node_ids = tuple(line for line in proc.stdout.splitlines() if _NODE_ID_SEPARATOR in line)
    if proc.returncode not in _VALID_EXIT_CODES or not node_ids:
        raise RuntimeError(f"count-only collection failed (exit {proc.returncode}, {len(node_ids)} node ids)")
    return node_ids


def _collect_collections(
    modules: Sequence[str],
    registry: dict[str, Any],
    timings: Mapping[str, Any],
    *,
    budget_left: Callable[[], bool] = lambda: True,
) -> tuple[dict[str, tuple[str, ...]], dict[str, str], list[str]]:
    """Collect node ids for every module with a valid provenance; return ``(collected, failures, uncounted)``.

    A module without a valid provenance is drifted whatever it collects, so it is not
    collected (that saves a pass for exactly the modules that need a capture). *budget_left*
    is asked before each pass; a module whose pass would start after the budget is spent is
    returned in *uncounted* (reported as deferred, never as clean).
    """
    collected: dict[str, tuple[str, ...]] = {}
    failures: dict[str, str] = {}
    uncounted: list[str] = []
    for module in modules:
        if not has_valid_provenance(timings, module):
            continue
        if not budget_left():
            uncounted.append(module)
            continue
        try:
            collected[module] = _collect_node_ids(module, registry)
        except RuntimeError as exc:
            failures[module] = str(exc)
    return collected, failures, uncounted


def _read_timings_after_capture() -> tuple[dict[str, Any] | None, str | None]:
    """The timings file as the producer left it, or ``(None, why)`` when it cannot be read.

    Never raises: a producer that exits cleanly but leaves a damaged file is one failed
    module (its data restored by the caller, the other modules still processed), not a
    crash of the whole run.
    """
    try:
        payload = json.loads(TIMINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # ValueError covers JSON and UTF-8 decoding errors
        return None, f"timings file unreadable after capture ({type(exc).__name__})"
    if not isinstance(payload, dict):
        return None, f"timings file unreadable after capture (parsed to {type(payload).__name__}, not a mapping)"
    return payload, None


@dataclass(frozen=True)
class CaptureAttempt:
    """One module capture's verdict: the reason it failed, or the pytest status it measured with.

    ``deferred`` marks a capture the time budget cut off between two parts: its data is
    restored like a failure's, but it is reported as deferred, not failed.
    """

    module: str
    reason: str | None = None
    exit_code: int | None = None
    deferred: bool = False

    @property
    def kept(self) -> bool:
        return self.reason is None

    @property
    def measured_with_failures(self) -> bool:
        return self.exit_code == 1


#: The merge of the part files only reads JSON and writes the timings file, so a short bound suffices.
MERGE_PARTS_TIMEOUT_SECONDS = 5 * 60

_PRODUCER = ("-m", "scripts.ci.capture_shard_timings")


def _capture_parts(
    module: str, run_id: str, test_dirs: Sequence[str], scratch: Path, timeout_seconds: float, budget_left: Callable[[], bool]
) -> list[Path] | CaptureAttempt:
    """Capture each of *test_dirs* in its own producer subprocess; the part files, or why not.

    No part after the first starts once *budget_left* says the budget is spent (the caller
    checked it before the first): the module is then reported as deferred.
    """
    part_files: list[Path] = []
    for index, test_dir in enumerate(test_dirs):
        if index and not budget_left():
            return CaptureAttempt(module, f"time budget spent after {index} of {len(test_dirs)} parts", deferred=True)
        part_file = scratch / f"part-{index}.json"
        cmd = [sys.executable, *_PRODUCER, "--module", module, "--run-id", run_id, "--part", test_dir, "--part-output", str(part_file)]
        try:
            proc = subprocess.run(cmd, cwd=REPO_ROOT, env=_scrubbed_env(), check=False, timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            return CaptureAttempt(module, f"part {test_dir} timed out after {int(timeout_seconds)}s")
        if proc.returncode not in _VALID_EXIT_CODES:
            return CaptureAttempt(module, f"producer exited {proc.returncode} on part {test_dir}")
        if not part_file.is_file():
            return CaptureAttempt(module, f"producer wrote no capture for part {test_dir}")
        part_files.append(part_file)
    return part_files


def _capture_failure(module: str, run_id: str, timeout_seconds: float, test_dirs: Sequence[str], budget_left: Callable[[], bool] = lambda: True) -> CaptureAttempt:
    """Run the producer for *module*, part by part, then merge the parts; ``reason is None``
    when it left a valid, fresh, complete capture behind. The caller restores the file on a reason."""
    with tempfile.TemporaryDirectory(prefix=f"recapture-{module}-") as scratch:
        parts = _capture_parts(module, run_id, test_dirs, Path(scratch), timeout_seconds, budget_left)
        if isinstance(parts, CaptureAttempt):
            return parts
        cmd = [sys.executable, *_PRODUCER, "--module", module, "--from-parts", *map(str, parts), "--write"]
        try:
            proc = subprocess.run(cmd, cwd=REPO_ROOT, env=_scrubbed_env(), check=False, timeout=MERGE_PARTS_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return CaptureAttempt(module, f"merging the parts timed out after {MERGE_PARTS_TIMEOUT_SECONDS}s")
    if proc.returncode not in _VALID_EXIT_CODES:
        return CaptureAttempt(module, f"producer exited {proc.returncode} merging the parts")
    payload, unreadable = _read_timings_after_capture()
    if payload is None:
        return CaptureAttempt(module, unreadable)
    record = _provenance_of(payload, module)
    if record is None or record.get("run_id") != run_id:
        return CaptureAttempt(module, "producer wrote no provenance for this run (it crashed before writing)")
    if not is_valid_capture(record):
        return CaptureAttempt(module, f"invalid capture (exit_code={record.get('exit_code')!r}, unique_tests_measured={record.get('unique_tests_measured')!r})")
    problem = capture_shard_timings.validate_module_tables(payload, module)
    if problem is not None:
        return CaptureAttempt(module, f"structurally incomplete capture: {problem}")
    exit_code = record.get("exit_code")
    return CaptureAttempt(module, None, exit_code if isinstance(exit_code, int) else None)


def _capture_one(module: str, timeout_seconds: float, registry: dict[str, Any], budget_left: Callable[[], bool] = lambda: True) -> CaptureAttempt:
    """Capture *module* one test directory per subprocess; on any failure (or a deferral) put the
    committed file back byte for byte and return the reason. A reason of ``None`` means the
    capture is valid and kept.

    An ``OSError`` from a subprocess call (it could not start, a pipe broke) is a failure of
    this module, not of the run; any other exception propagates, after the file is put back.
    """
    before = TIMINGS_PATH.read_bytes()
    run_id = capture_shard_timings.generate_run_id(f"recapture-{module}")
    kept = False
    try:
        try:
            test_dirs = capture_shard_timings.resolve_test_dirs(registry, module)
        except (KeyError, FileNotFoundError) as exc:
            return CaptureAttempt(module, f"cannot resolve test directories: {exc}")
        try:
            attempt = _capture_failure(module, run_id, timeout_seconds, test_dirs, budget_left)
        except OSError as exc:
            attempt = CaptureAttempt(module, f"capture could not run ({type(exc).__name__}: {exc})")
        kept = attempt.kept
    finally:
        if not kept:
            TIMINGS_PATH.write_bytes(before)
    return attempt


def _fetch_proposal_timings() -> dict[str, Any]:
    """The timings file as it stands on the open proposal branch (no credential needed)."""
    no_credential_env = _scrubbed_env()
    _run_subprocess_or_die(bot_pr_publish.git_no_hooks_cmd("fetch", "origin", RECAPTURE_BRANCH), step="git fetch", cwd=REPO_ROOT, env=no_credential_env)
    shown = _run_subprocess_or_die(
        ["git", "show", f"FETCH_HEAD:{_TIMINGS_GIT_PATH}"],
        step="git show",
        cwd=REPO_ROOT,
        env=no_credential_env,
        capture_output=True,
        text=True,
    )
    payload = json.loads(shown.stdout)
    if not isinstance(payload, dict):
        print(f"::error::{_TIMINGS_GIT_PATH} on {RECAPTURE_BRANCH} did not parse to a mapping", file=sys.stderr)
        raise SystemExit(1)
    return payload


# --------------------------------------------------------------------------- #
# Options and phases.                                                         #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Options:
    phase: str
    modules: tuple[str, ...] = ()
    budget_seconds: float | None = None
    write: bool = False
    capture_timeout_seconds: float = DEFAULT_CAPTURE_TIMEOUT_SECONDS
    parts_dir: str | None = None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recapture_shard_timings", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "phase",
        choices=PHASES,
        help="detect: is a proposal open; capture: refresh drifted modules; merge: fold per-module captures into one; publish: propose the refresh",
    )
    parser.add_argument("--module", action="append", dest="modules", default=[], help="restrict to this registry module (repeatable); default every module")
    parser.add_argument("--budget-seconds", type=float, default=None, help="stop starting captures once this many seconds have elapsed")
    parser.add_argument("--write", action="store_true", help="capture and write refreshed data (without it, report drift only)")
    parser.add_argument(
        "--capture-timeout-seconds",
        type=float,
        default=DEFAULT_CAPTURE_TIMEOUT_SECONDS,
        help="kill a single module capture after this many seconds",
    )
    parser.add_argument(
        "--parts-dir",
        default=None,
        help="merge: the directory holding one sub-directory per module capture job (its timings file and result.json)",
    )
    return parser


def _parse_options(argv: Sequence[str]) -> Options | int:
    """The parsed :class:`Options`, or the exit status argparse chose (2 for a usage error,
    0 for ``--help``) when it stopped the run."""
    try:
        args = _build_parser().parse_args(list(argv))
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    return Options(
        phase=args.phase,
        modules=tuple(args.modules),
        budget_seconds=args.budget_seconds,
        write=args.write,
        capture_timeout_seconds=args.capture_timeout_seconds,
        parts_dir=args.parts_dir,
    )


def _select_modules(registry: Mapping[str, Any], requested: Sequence[str]) -> list[str]:
    """Every registry module, or only *requested* (an unknown name exits 2)."""
    known = _registry_modules(registry)
    unknown = [module for module in requested if module not in known]
    if unknown:
        print(f"::error::not registry modules: {unknown} (known: {known})", file=sys.stderr)
        raise SystemExit(2)
    return [module for module in known if not requested or module in requested]


def _baseline_timings() -> dict[str, Any]:
    """The committed timings, with an open proposal's refreshed modules laid over them
    (and written to the working tree, where the producer reads its starting data from)."""
    timings = _read_timings()
    if os.environ.get(PROPOSAL_OPEN_ENV_VAR, "").strip().lower() != "true":
        return timings
    return overlay_proposal(timings, _fetch_proposal_timings())


def _capture_drifted(
    drifted: Sequence[str],
    timings: Mapping[str, Any],
    options: Options,
    started: float,
    drift_reasons: Mapping[str, str] | None = None,
    registry: dict[str, Any] | None = None,
) -> RecaptureResult:
    """Capture *drifted* modules, oldest first, until the budget is spent (checked before every part)."""

    def budget_left() -> bool:
        return options.budget_seconds is None or _now_seconds() - started < options.budget_seconds

    captured: list[str] = []
    captured_with_failures: list[str] = []
    failed: list[str] = []
    deferred: list[str] = []
    reasons: dict[str, str] = {}
    for module in order_oldest_first(drifted, timings):
        if options.budget_seconds is not None and _now_seconds() - started >= options.budget_seconds:
            deferred.append(module)
            continue
        attempt = _capture_one(module, options.capture_timeout_seconds, registry if registry is not None else _load_registry(), budget_left)
        if attempt.deferred:
            deferred.append(module)
            reasons[module] = str(attempt.reason)
        elif attempt.kept:
            captured.append(module)
            if attempt.measured_with_failures:
                captured_with_failures.append(module)
        else:
            failed.append(module)
            reasons[module] = str(attempt.reason)
    return RecaptureResult(
        drifted=tuple(drifted),
        captured=tuple(captured),
        failed=tuple(failed),
        deferred=tuple(deferred),
        reasons=reasons,
        captured_with_failures=tuple(captured_with_failures),
        drift_reasons=dict(drift_reasons or {}),
    )


def _emit_result(result: RecaptureResult) -> None:
    _write_github_output(drift=str(result.publishable).lower(), result=result.to_json())
    _write_job_summary(result.summary_table())


def run_capture_phase(options: Options) -> int:
    """The ``capture`` phase: no recapture token, no push, no ``gh`` call.

    The time budget starts here, so the collection pass is inside it: no pass starts once the
    budget is spent, and a module left uncollected is reported as ``deferred``. Returns 1 when
    any module failed (a failed collection pass or an invalid/incomplete capture); modules it
    could not judge are reported, never treated as clean.
    """
    if _refuse_if_token_present():
        return 1
    started = _now_seconds()
    registry = _load_registry()
    modules = _select_modules(registry, options.modules)
    timings = _baseline_timings()
    if options.write and timings != _read_timings():
        _write_timings(timings)

    def budget_left() -> bool:
        return options.budget_seconds is None or _now_seconds() - started < options.budget_seconds

    collected, count_failures, uncounted = _collect_collections(modules, registry, timings, budget_left=budget_left)
    reasons_by_module = drift_reasons([m for m in modules if m not in count_failures], timings, collected)
    drifted = list(reasons_by_module)
    result = (
        _capture_drifted(drifted, timings, options, started, reasons_by_module, registry)
        if options.write
        else RecaptureResult(drifted=tuple(drifted), drift_reasons=reasons_by_module)
    )
    if count_failures or uncounted:
        result = RecaptureResult(
            drifted=result.drifted,
            captured=result.captured,
            failed=(*count_failures, *result.failed),
            deferred=(*uncounted, *result.deferred),
            reasons={**count_failures, **result.reasons},
            captured_with_failures=result.captured_with_failures,
            drift_reasons=result.drift_reasons,
        )
    _emit_result(result)
    return 1 if result.failed else 0


def combine_results(results: Sequence[RecaptureResult], expected: Sequence[str] = ()) -> RecaptureResult:
    """One result for a run whose modules were captured by separate jobs.

    Each part's lists and reasons are unioned in part order. A module in *expected* (the
    plan's drifted list) that no part reported is ``failed``: its capture job left no result,
    so the module's committed data stays and the run must not read as complete.
    """

    def union(attr: str) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for result in results:
            for name in getattr(result, attr):
                seen.setdefault(name, None)
        return tuple(seen)

    reasons: dict[str, str] = {}
    drift: dict[str, str] = {}
    for result in results:
        reasons.update(result.reasons)
        drift.update(result.drift_reasons)
    reported = {module for result in results for module in (*result.drifted, *result.captured, *result.failed, *result.deferred)}
    missing = tuple(module for module in expected if module not in reported)
    for module in missing:
        reasons[module] = "its capture job left no result"
    return RecaptureResult(
        drifted=tuple(dict.fromkeys((*union("drifted"), *missing))),
        captured=union("captured"),
        failed=(*union("failed"), *missing),
        deferred=union("deferred"),
        reasons=reasons,
        captured_with_failures=union("captured_with_failures"),
        drift_reasons=drift,
    )


def merge_parts(baseline: Mapping[str, Any], parts: Sequence[tuple[Mapping[str, Any], RecaptureResult]]) -> dict[str, Any]:
    """*baseline* with each part's captured modules laid over it.

    Every part started from the same baseline and refreshed only its own modules, so a
    module's four tables move exactly when its provenance record changed
    (:func:`overlay_proposal`'s rule). A part whose capture failed left its module's committed
    data in place and moves nothing.
    """
    merged: dict[str, Any] = dict(baseline)
    for timings, result in parts:
        if result.captured:
            merged = overlay_proposal(merged, timings)
    return merged


def _read_parts(parts_dir: Path) -> list[tuple[dict[str, Any], RecaptureResult]]:
    parts: list[tuple[dict[str, Any], RecaptureResult]] = []
    if not parts_dir.is_dir():
        return parts
    for part in sorted(path for path in parts_dir.iterdir() if path.is_dir()):
        timings_path, result_path = part / PART_TIMINGS_NAME, part / PART_RESULT_NAME
        if not (timings_path.is_file() and result_path.is_file()):
            print(f"::warning::{part.name}: no {PART_TIMINGS_NAME} and {PART_RESULT_NAME}; skipped", file=sys.stderr)
            continue
        parts.append((_read_timings(timings_path), RecaptureResult.from_json(result_path.read_text(encoding="utf-8"))))
    return parts


def run_merge_phase(options: Options) -> int:
    """The ``merge`` phase: fold the per-module capture jobs' output into one timings file.

    Token-free, like ``capture``. Starts from the same baseline the capture jobs started from
    (the committed data with an open proposal's refreshed modules), lays each part's captured
    modules over it, writes the result to the working tree and emits the combined ``drift`` /
    ``result`` outputs, so the battery refresh and ``publish`` take it exactly as they took a
    single capture's. ``--module`` names the modules the plan expected; one with no part is
    reported failed. Returns 1 when any module failed.
    """
    if _refuse_if_token_present():
        return 1
    if options.parts_dir is None:
        print("::error::merge needs --parts-dir", file=sys.stderr)
        return 2
    parts = _read_parts(Path(options.parts_dir))
    baseline = _baseline_timings()
    merged = merge_parts(baseline, parts)
    if merged != _read_timings():
        _write_timings(merged)
    result = combine_results([result for _, result in parts], options.modules)
    _emit_result(result)
    return 1 if result.failed else 0


def stale_on_main(committed: Mapping[str, Any], output: Mapping[str, Any], *, registry_changed: bool = False) -> list[str]:
    """What main's committed tables still lack that the recapture output has, as report lines.

    One line per module whose tables differ, per battery suite whose table differs, and one for
    the roster budgets when the registry differs. Empty when main already matches the output.
    """
    modules = sorted({module for key in _MODULE_TABLE_KEYS for table in (committed.get(key) or {}, output.get(key) or {}) for module in table})
    stale = [
        f"module `{module}`"
        for module in modules
        if any((committed.get(key) or {}).get(module) != (output.get(key) or {}).get(module) for key in _MODULE_TABLE_KEYS)
    ]
    suites = sorted(
        {suite for key in (_BATTERY_DURATIONS_KEY, _BATTERY_PROVENANCE_KEY) for table in (committed.get(key) or {}, output.get(key) or {}) for suite in table}
    )
    stale += [
        f"battery `{suite}`"
        for suite in suites
        if any((committed.get(key) or {}).get(suite) != (output.get(key) or {}).get(suite) for key in (_BATTERY_DURATIONS_KEY, _BATTERY_PROVENANCE_KEY))
    ]
    if registry_changed:
        stale.append("battery roster budgets")
    return stale


def proposal_age_problem(open_prs: Sequence[Mapping[str, object]], now: datetime, max_age_days: int = PROPOSAL_MAX_AGE_DAYS) -> str | None:
    """Why the open recapture proposal is too old, or ``None`` (no proposal, or a recent one)."""
    for pr in open_prs:
        if pr.get("headRefName") != RECAPTURE_BRANCH:
            continue
        created = pr.get("createdAt")
        try:
            age = now - parse_iso(str(created))
        except (TypeError, ValueError):
            return f"recapture proposal #{pr.get('number')} has no usable createdAt ({created!r})"
        if age > timedelta(days=max_age_days):
            opened = f"recapture proposal #{pr.get('number')} has been open {age.days} days (> {max_age_days})"
            return f"{opened}; main's committed shard timings stay stale until it merges"
    return None


def _git_show(path: str) -> str:
    shown = _run_subprocess_or_die(["git", "show", f"HEAD:{path}"], step="git show", cwd=REPO_ROOT, env=_scrubbed_env(), capture_output=True, text=True)
    return str(shown.stdout)


def run_proposal_check_phase() -> int:
    """The ``proposal-check`` phase of the strict job (#7114), run after the gates.

    The gates grade this run's recapture output; this phase says what main still lacks. It
    warns (never fails) for every module, battery suite or roster budget the committed tables
    are stale on, and fails when an open recapture proposal is older than
    :data:`PROPOSAL_MAX_AGE_DAYS` -- so a proposal nobody merges cannot keep the alarm green.
    Uses the read-only workflow token (``GH_TOKEN``); the recapture PAT is refused.
    """
    if os.environ.get(SECRET_NAME):
        print(f"::error::{SECRET_NAME} must not reach the proposal check", file=sys.stderr)
        return 1
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        print("::error::GH_TOKEN (the read-only workflow token) is not set -- cannot read the open recapture proposal", file=sys.stderr)
        return 1
    committed = json.loads(_git_show(_TIMINGS_GIT_PATH))
    registry_changed = _git_show(_REGISTRY_GIT_PATH) != REGISTRY_PATH.read_text(encoding="utf-8")
    stale = stale_on_main(committed, _read_timings(), registry_changed=registry_changed)
    for line in stale:
        print(f"::warning::main's committed shard timings are stale on {line}; the recapture output carries the fix")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    listed = _run_subprocess_or_die(
        ["gh", "pr", "list", "--repo", repository, "--head", RECAPTURE_BRANCH, "--base", "main", "--state", "open", "--json", "number,headRefName,createdAt"],
        step="gh pr list",
        env=_gh_env(token),
        capture_output=True,
        text=True,
    )
    try:
        open_prs = json.loads(listed.stdout)
    except ValueError as exc:
        print(f"::error::gh pr list returned non-JSON output: {exc}", file=sys.stderr)
        return 1
    problem = proposal_age_problem(open_prs if isinstance(open_prs, list) else [], now_utc())
    summary = ["Stale on main (fixed only in the recapture output): " + (", ".join(stale) if stale else "nothing")]
    if problem is not None:
        print(f"::error::{problem}", file=sys.stderr)
        summary.append(f"FAILED: {problem}")
    _write_job_summary("\n\n".join(summary))
    return 1 if problem is not None else 0


def run_detect_phase() -> int:
    """The ``detect`` phase: is a recapture proposal open? Needs the token (``gh pr list``)
    but runs no test code, so the capture step that follows never sees the credential."""
    token = require_recapture_token()
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    pr_number = find_open_recapture_pr(_list_open_recapture_prs(repository, token))
    _write_github_output(proposal_open=str(pr_number is not None).lower())
    return 0


def _read_result_env() -> RecaptureResult:
    """The capture phase's result, as the workflow threaded it in. Fails loud -- an absent
    result must never read as "nothing to publish"."""
    raw = os.environ.get(RESULT_ENV_VAR, "").strip()
    if not raw:
        print(f"::error::{RESULT_ENV_VAR} is not set (or is empty) -- the publish phase cannot run without it", file=sys.stderr)
        raise SystemExit(1)
    try:
        return RecaptureResult.from_json(raw)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"::error::{RESULT_ENV_VAR} is not a recapture result: {exc!r}", file=sys.stderr)
        raise SystemExit(1) from exc


_git_commit_cmd = bot_pr_publish.git_commit_cmd


def _push(token: str, *, force: bool) -> None:
    """Push HEAD to the recapture branch; a refusal is reported through
    :func:`push_failure_message`. *force* is only ever True on the no-open-PR path."""
    cmd = bot_pr_publish.git_push_cmd(RECAPTURE_BRANCH, force=force)
    try:
        subprocess.run(cmd, cwd=REPO_ROOT, env=_push_env(token), capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        stderr = _redact(str(exc.stderr or ""), token)
        print(f"::error::git push failed: {push_failure_message(stderr, forced=force)}", file=sys.stderr)
        raise SystemExit(1) from exc


def _stage_proposal(env: dict[str, str]) -> bool:
    """Stage the timings file and the registry; True when that staged a change.

    An unchanged file stages nothing, so the registry only enters a commit when its roster
    budgets were re-derived. Nothing staged (an open proposal that already carries this run's
    data) means there is nothing to commit, not a failure.
    """
    _run_subprocess_or_die(["git", "add", str(TIMINGS_PATH), str(REGISTRY_PATH)], step="git add", cwd=REPO_ROOT, env=env)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO_ROOT, env=env, check=False)
    if staged.returncode not in (0, 1):
        print(f"::error::git diff --cached exited {staged.returncode}", file=sys.stderr)
        raise SystemExit(1)
    return staged.returncode == 1


def _rerule_proposal_tip() -> None:
    """Re-derive the roster budgets on the checked-out proposal tip's own registry (#7115)."""
    try:
        battery_roster_budgets.rerule_files(REGISTRY_PATH, TIMINGS_PATH)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"::error::roster budgets not re-derived on the proposal tip: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _open_new_proposal(repository: str, token: str, result: RecaptureResult, run_url: str) -> None:
    """Commit, force-push to the fixed branch, and open the recapture PR.

    Only reachable from the no-open-PR path -- a plain ``git push --force`` is acceptable
    ONLY because :func:`run_publish_phase` already confirmed no PR from RECAPTURE_BRANCH is
    open immediately before calling this. The token never reaches argv, a log, or any
    subprocess that does not need it.
    """
    no_credential_env = _scrubbed_env()
    if not _stage_proposal(no_credential_env):
        print("::warning::nothing to propose: the working tree matches main")
        return
    _run_subprocess_or_die(_git_commit_cmd(result.commit_message()), step="git commit", cwd=REPO_ROOT, env=no_credential_env)
    _push(token, force=True)
    _run_subprocess_or_die(
        [
            "gh",
            "pr",
            "create",
            "--repo",
            repository,
            "--head",
            RECAPTURE_BRANCH,
            "--base",
            "main",
            "--title",
            COMMIT_MESSAGE,
            "--body",
            result.proposal_body(run_url),
        ],
        step="gh pr create",
        env=_gh_env(token),
    )


def _refresh_open_proposal(token: str, result: RecaptureResult) -> None:
    """Add an ordinary follow-up commit on top of the open proposal branch; never forced.

    The refreshed timings file is held in memory while the working tree moves to the
    proposal tip, then written back, so the commit carries exactly the merged data.
    """
    refreshed = TIMINGS_PATH.read_bytes()
    no_credential_env = _scrubbed_env()
    _run_subprocess_or_die(bot_pr_publish.git_no_hooks_cmd("fetch", "origin", RECAPTURE_BRANCH), step="git fetch", cwd=REPO_ROOT, env=_push_env(token))
    _run_subprocess_or_die(
        bot_pr_publish.git_no_hooks_cmd("checkout", "--force", "--detach", "FETCH_HEAD"), step="git checkout", cwd=REPO_ROOT, env=no_credential_env
    )
    TIMINGS_PATH.write_bytes(refreshed)
    # Re-derive on the proposal tip's own registry rather than carrying main's whole file over,
    # so the follow-up commit changes budgets and nothing else (#7115). Always: main's registry
    # (what the battery step compared) can differ from the tip's.
    _rerule_proposal_tip()
    if not _stage_proposal(no_credential_env):
        # While a proposal is open main's registry stays off the rule, so the battery step
        # reports budgets every night; a tip that already carries them is current, not an error.
        print(f"recapture proposal on {RECAPTURE_BRANCH} already carries this run's data -- no follow-up commit")
        _write_job_summary(f"The open recapture proposal on `{RECAPTURE_BRANCH}` already carries this run's data; nothing new to commit.")
        return
    _run_subprocess_or_die(_git_commit_cmd(result.commit_message()), step="git commit", cwd=REPO_ROOT, env=no_credential_env)
    _push(token, force=False)


def run_publish_phase() -> int:
    """The ``publish`` phase: the ONLY phase (with ``detect``) that reads the recapture token.

    Does its own open-PR check immediately before publishing, which decides between a new
    proposal (force push allowed, no PR is open on the branch) and a follow-up commit
    (plain push). A result with nothing captured is a no-op (defense in depth behind the
    workflow's ``if:``).
    """
    token = require_recapture_token()  # First action, no exceptions before this.
    result = _read_result_env()
    if not result.publishable:
        return 0
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    pr_number = find_open_recapture_pr(_list_open_recapture_prs(repository, token))  # The single, pre-push check.
    if pr_number is None:
        _open_new_proposal(repository, token, result, _run_url())
    else:
        _refresh_open_proposal(token, result)
        _write_job_summary(f"Refreshed the open recapture proposal #{pr_number} with a follow-up commit.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch to :func:`run_detect_phase`, :func:`run_capture_phase`, :func:`run_merge_phase` or :func:`run_publish_phase`.

    A usage error (missing or unknown phase, bad option) exits 2 before any phase's own
    work -- including :func:`require_recapture_token` -- runs.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    options = _parse_options(args)
    if isinstance(options, int):
        return options
    if options.phase == PHASE_DETECT:
        return run_detect_phase()
    if options.phase == PHASE_CAPTURE:
        return run_capture_phase(options)
    if options.phase == PHASE_MERGE:
        return run_merge_phase(options)
    if options.phase == PHASE_PROPOSAL_CHECK:
        return run_proposal_check_phase()
    return run_publish_phase()


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main(sys.argv[1:]))
