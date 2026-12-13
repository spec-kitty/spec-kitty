"""Outcome value objects for ``spec-kitty upgrade`` (FR-007, D-3, D-9).

``UpgradeOutcome`` is the single object the finalizer produces and everything
the command reports about a run derives from (D-5): the exit code, the outcome
kind, the reasons a run is not a success, the ordered error and warning
messages, the JSON ``status`` and the closing line of the text output. No
presentation code assembles any of these on its own, so the closing line, the
machine-readable status and the exit code can never describe different results.

It *composes* the existing ``UpgradeResult`` (``runner.py``) as a field rather
than replacing it, so JSON and human renderers keep the fields they already
consume (``from_version``, ``to_version``, ``migrations_applied`` and friends).

``SurfaceRepairReport`` is the return contract for the finalizer's surface-repair
step: it separates the three conditions a single boolean used to carry
(unresolved drift, a repair that was not applied, an incomplete dry-run
preview) so each is reported for what it is.

``MissionStateReportOutcome`` is the return contract for the report-only mission-state
gate (``_teamspace_mission_state_gate.report_teamspace_mission_state_blockers``,
D-9; ADR 2026-10-07-1). ``upgrade`` never repairs mission state: ``reported``
is set only when drain is on and blockers were printed; ``pending`` means
nothing was evaluated or nothing needed reporting.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Literal

from .runner import UpgradeResult

_PRESERVED_FILE_LINE = "Not updated, your local edit was kept: {path}"
_PRESERVED_FILE_LINE_WITH_REASON = "Not updated, your local edit was kept: {path} ({reason})"
_PRESERVED_FILE_LIMIT = 20
_PRESERVED_FILES_MORE = "... and {count} more"
_PRESERVED_FILES_GUIDANCE = (
    "To take the current version of a file, delete it and run 'spec-kitty upgrade' again. "
    "To keep your edit, leave the file as it is. 'spec-kitty doctor tool-surfaces' shows each file's state."
)

_CLOSING_NO_OP = "Project is already up to date!"
_CLOSING_APPLIED = "Upgrade complete! {from_version} -> {to_version}"
_CLOSING_APPLIED_DRY_RUN = "Dry run complete — no changes applied. ({from_version} -> {to_version} previewed)"
_CLOSING_DRIFT_UNRESOLVED = "Upgrade finished, but {count} managed file(s) with local edits were not updated."
_CLOSING_FAILED = "Upgrade failed."

MergeDriverConfigState = Literal["installed", "present", "customized", "skipped", "failed"]
"""What the finalizer's clone-local merge-driver config step did (#5759).

``installed``: it wrote at least one ``merge.<key>.*`` entry; ``present``: every
entry was already set; ``customized``: at least one entry holds the operator's own
value, which was kept (a warning names it); ``skipped``: the step did not run (dry run, or no step
injected); ``failed``: git was unusable, which is a warning, never a failure reason.
"""

_MERGE_DRIVER_CONFIG_INSTALLED_NOTICE = "Installed clone-local merge-driver settings"


class UpgradeOutcomeKind(StrEnum):
    """What one completed upgrade run amounts to."""

    APPLIED = "applied"
    NO_OP = "no_op"
    DRIFT_UNRESOLVED = "drift_unresolved"
    FAILED = "failed"


SUCCESS_KINDS: frozenset[UpgradeOutcomeKind] = frozenset({UpgradeOutcomeKind.APPLIED, UpgradeOutcomeKind.NO_OP})
"""The kinds that exit 0; every other kind is a failure that must say why."""


class UpgradeFailureReason(StrEnum):
    """Why a run is not a success. Declaration order is the order of ``reasons``."""

    MIGRATION_FAILED = "migration_failed"
    ACTIVATION_ERROR = "activation_error"
    WORKTREE_FAILURE = "worktree_failure"
    COMMIT_RECOVERY_FAILED = "commit_recovery_failed"
    REPAIR_PREPARATION_FAILED = "repair_preparation_failed"
    SURFACE_REPAIR_FAILED = "surface_repair_failed"
    PREVIEW_INCOMPLETE = "preview_incomplete"
    SURFACE_DRIFT = "surface_drift"


_STATUS_BY_KIND: dict[UpgradeOutcomeKind, str] = {
    UpgradeOutcomeKind.APPLIED: "success",
    UpgradeOutcomeKind.NO_OP: "up_to_date",
    UpgradeOutcomeKind.DRIFT_UNRESOLVED: "failed",
    UpgradeOutcomeKind.FAILED: "failed",
}
"""The JSON ``status`` word of every kind. Indexed directly: a kind without a row raises instead of reading as ``failed``."""

_CLOSING_BY_KIND: dict[UpgradeOutcomeKind, str] = {
    UpgradeOutcomeKind.NO_OP: _CLOSING_NO_OP,
    UpgradeOutcomeKind.APPLIED: _CLOSING_APPLIED,
    UpgradeOutcomeKind.DRIFT_UNRESOLVED: _CLOSING_DRIFT_UNRESOLVED,
    UpgradeOutcomeKind.FAILED: _CLOSING_FAILED,
}
"""The closing-line template of every kind. Indexed directly: a kind without a row raises instead of reading as a success."""

_UNEXPLAINED_FAILURE_MESSAGES: dict[UpgradeFailureReason, str] = {
    UpgradeFailureReason.MIGRATION_FAILED: "The migrations did not complete.",
    UpgradeFailureReason.COMMIT_RECOVERY_FAILED: "The upgrade changes could not be committed cleanly.",
    UpgradeFailureReason.SURFACE_REPAIR_FAILED: "Tool-surface repair did not complete; re-run 'spec-kitty upgrade'.",
    UpgradeFailureReason.PREVIEW_INCOMPLETE: "The upgrade preview could not be completed.",
}
"""Fallback wording for a reason that left no message of its own (invariant 3)."""


def _display_path(path: Path, project_root: Path | None) -> str:
    """*path* relative to the project root when it lies inside it, otherwise as given (never raises)."""
    if project_root is not None:
        for root in (project_root, project_root.resolve()):
            try:
                return path.relative_to(root).as_posix()
            except ValueError:
                continue
    return str(path)


@dataclass(frozen=True)
class SurfaceRepairReport:
    """What the surface-repair step found, split by condition.

    ``drifted_paths`` are managed files preserved pending the operator's consent
    (they carry local edits Spec Kitty did not overwrite); ``drifted_reasons`` says,
    per path, why each was preserved. ``failed`` means a repair was not applied. ``preview_incomplete`` means a
    dry-run preview could not be completed. ``failure_messages`` carries one
    reason per non-applied repair that gave no error diagnostic of its own, and
    the notice of an incomplete preview.
    """

    drifted_paths: tuple[Path, ...] = ()
    drifted_reasons: Mapping[Path, str] = field(default_factory=dict)
    failed: bool = False
    preview_incomplete: bool = False
    failure_messages: tuple[str, ...] = ()


@dataclass(frozen=True)
class MissionStateReportOutcome:
    """Return contract for the report-only mission-state gate (D-9).

    ``surface_message`` marks an outcome whose ``message`` was NOT already shown
    to the operator by the gate itself (the finalizer's isolation boundary sets
    it), so the upgrade outcome must list it among its warnings.
    """

    pending: bool = False
    reported: bool = False
    failed: bool = False
    message: str = ""
    surface_message: bool = False


@dataclass
class UpgradeOutcome:
    """The single object every renderer + the exit code derive from (D-3/D-5).

    Composes ``UpgradeResult`` rather than replacing it (see module docstring).
    A mission-state ``repair`` outcome never contributes a reason (FR-014): it
    is a report-only step (upgrade never repairs) that must not sink an
    otherwise completed upgrade.
    """

    result: UpgradeResult
    manual_review_paths: list[Path] = field(default_factory=list)
    worktree_failures: list[str] = field(default_factory=list)
    activation_errors: list[str] = field(default_factory=list)
    repair_preparation_errors: list[str] = field(default_factory=list)
    repair: MissionStateReportOutcome = field(default_factory=MissionStateReportOutcome)
    committed: bool = False
    had_migrations: bool = False
    drifted_paths: list[Path] = field(default_factory=list)
    drifted_reasons: dict[Path, str] = field(default_factory=dict)
    project_root: Path | None = None
    surface_repair_failed: bool = False
    preview_incomplete: bool = False
    surface_repair_messages: list[str] = field(default_factory=list)
    commit_recovery_failed: bool = False
    merge_driver_config: MergeDriverConfigState = "skipped"
    """Informational: never enters ``reasons`` (a failure is a warning, see ``warnings()``)."""
    schema_stamp_notice: str | None = None
    """The line for a ``schema_version`` this run established where none was recorded (#8152). Informational."""

    def record_surface_repair(self, report: SurfaceRepairReport) -> None:
        """Fold the surface-repair step's report into the outcome."""
        self.drifted_paths = list(report.drifted_paths)
        self.drifted_reasons = dict(report.drifted_reasons)
        self.surface_repair_failed = report.failed
        self.preview_incomplete = report.preview_incomplete
        self.surface_repair_messages = list(report.failure_messages)

    @property
    def reasons(self) -> tuple[UpgradeFailureReason, ...]:
        """Every reason this run is not a success, in declaration order."""
        others = (
            (UpgradeFailureReason.ACTIVATION_ERROR, bool(self.activation_errors)),
            (UpgradeFailureReason.WORKTREE_FAILURE, bool(self.worktree_failures)),
            (UpgradeFailureReason.COMMIT_RECOVERY_FAILED, self.commit_recovery_failed),
            (UpgradeFailureReason.REPAIR_PREPARATION_FAILED, bool(self.repair_preparation_errors)),
            (UpgradeFailureReason.SURFACE_REPAIR_FAILED, self.surface_repair_failed),
            (UpgradeFailureReason.PREVIEW_INCOMPLETE, self.preview_incomplete),
            (UpgradeFailureReason.SURFACE_DRIFT, bool(self.drifted_paths)),
        )
        other_reasons = tuple(reason for reason, holds in others if holds)
        migration_failed = not self.result.success or self._has_unexplained_result_error(other_reasons)
        return (UpgradeFailureReason.MIGRATION_FAILED, *other_reasons) if migration_failed else other_reasons

    def _has_unexplained_result_error(self, other_reasons: tuple[UpgradeFailureReason, ...]) -> bool:
        """True when ``result.errors`` is non-empty and no other reason explains it (#5746).

        An error shown above a success closing line is the defect this closes, so such a
        message makes the run a failure. When another reason holds, the run already fails
        and that reason owns the message: ``result.errors`` also carries worktree failures,
        a commit-recovery failure and surface-repair error diagnostics, none of which can
        be told apart by their text. Counting them here would mislabel them as a failed
        migration and, for a worktree failure, fail the main checkout's commit too.
        """
        return bool(self.result.errors) and not other_reasons

    @property
    def kind(self) -> UpgradeOutcomeKind:
        """Failed beats drift-unresolved; otherwise applied or no-op by whether migrations ran."""
        reasons = self.reasons
        if not reasons:
            return UpgradeOutcomeKind.APPLIED if self.had_migrations else UpgradeOutcomeKind.NO_OP
        if reasons == (UpgradeFailureReason.SURFACE_DRIFT,):
            return UpgradeOutcomeKind.DRIFT_UNRESOLVED
        return UpgradeOutcomeKind.FAILED

    @property
    def effective_success(self) -> bool:
        """True iff no reason holds: the migration result AND every finalizer-owned signal succeeded."""
        return not self.reasons

    @property
    def exit_code(self) -> int:
        """The process exit code: 0 for a success kind, 1 for every other kind (derived live, never stored)."""
        return 0 if self.kind in SUCCESS_KINDS else 1

    @property
    def status(self) -> str:
        """The JSON ``status`` word: ``success``, ``up_to_date`` or ``failed``."""
        return _STATUS_BY_KIND[self.kind]

    def errors(self) -> list[str]:
        """Every message that explains a non-success, ordered and de-duplicated.

        Order: migration errors, activation errors, worktree failures, repair-preparation
        errors, surface-repair failure messages, then the drift message when any file is drifted (its count
        is ``len(drifted_paths)``). A surface-repair or preview reason that left no
        message of its own gets its generic line even when other messages exist;
        any other reason gets one only when the list would otherwise be empty, so a
        non-zero exit never has an empty list (invariant 3).
        """
        collected = [
            *self.result.errors,
            *self.activation_errors,
            *self.worktree_failures,
            *self.repair_preparation_errors,
            *self.surface_repair_messages,
        ]
        if not self.surface_repair_messages:
            collected.extend(self._unexplained_surface_messages())
        collected.extend(self._preserved_file_messages())
        errors = list(dict.fromkeys(collected))
        if not errors:
            errors = [_UNEXPLAINED_FAILURE_MESSAGES[reason] for reason in self.reasons[:1] if reason in _UNEXPLAINED_FAILURE_MESSAGES]
        return errors

    def _preserved_file_messages(self) -> list[str]:
        """One line per managed file whose local edit was kept, capped, then what the operator can do."""
        if not self.drifted_paths:
            return []
        shown = self.drifted_paths[:_PRESERVED_FILE_LIMIT]
        lines = [self._preserved_file_line(path) for path in shown]
        if len(self.drifted_paths) > len(shown):
            lines.append(_PRESERVED_FILES_MORE.format(count=len(self.drifted_paths) - len(shown)))
        return [*lines, _PRESERVED_FILES_GUIDANCE]

    def _preserved_file_line(self, path: Path) -> str:
        shown = _display_path(path, self.project_root)
        reason = self.drifted_reasons.get(path)
        if reason is None:
            return _PRESERVED_FILE_LINE.format(path=shown)
        return _PRESERVED_FILE_LINE_WITH_REASON.format(path=shown, reason=reason)

    def _unexplained_surface_messages(self) -> list[str]:
        """Generic lines for a surface-repair or preview reason that recorded no message."""
        held = (
            (UpgradeFailureReason.SURFACE_REPAIR_FAILED, self.surface_repair_failed),
            (UpgradeFailureReason.PREVIEW_INCOMPLETE, self.preview_incomplete),
        )
        return [_UNEXPLAINED_FAILURE_MESSAGES[reason] for reason, holds in held if holds]

    def warnings(self) -> list[str]:
        """Non-fatal messages: the run's warnings plus a mission-state repair failure the gate did not show."""
        from specify_cli.skills.command_installer import dedupe_kept_path_warnings

        warnings = list(self.result.warnings)
        if self.repair.failed and self.repair.surface_message and self.repair.message:
            warnings.append(self.repair.message)
        # Each step reports a kept dotted skill; the report names each path once (#6475).
        return dedupe_kept_path_warnings(warnings)

    def notices(self) -> list[str]:
        """Informational one-liners (not warnings): only what this run changed, so a re-run prints none."""
        notices = [_MERGE_DRIVER_CONFIG_INSTALLED_NOTICE] if self.merge_driver_config == "installed" else []
        return notices + ([self.schema_stamp_notice] if self.schema_stamp_notice else [])

    def closing_line(self) -> str:
        """The headline a text-mode run ends on (plain text, no markup)."""
        kind = self.kind
        template = _CLOSING_APPLIED_DRY_RUN if kind is UpgradeOutcomeKind.APPLIED and self.result.dry_run else _CLOSING_BY_KIND[kind]
        return template.format(from_version=self.result.from_version, to_version=self.result.to_version, count=len(self.drifted_paths))
