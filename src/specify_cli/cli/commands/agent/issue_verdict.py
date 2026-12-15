"""``issue-verdict`` command (WP07, FR-003 / FR-012 / NFR-001).

Sets a single row's per-item ``verdict``/``evidence_ref`` on the structured
``issue-matrix.json`` and routes the commit through ``write_target
(ISSUE_MATRIX)`` via WP05's canonical writer
(:func:`specify_cli.tasks.issue_matrix.write_issue_matrix`), which in turn
routes through the WP03 write-seam helper
(:func:`specify_cli.coordination.write_seam.write_artifact`) -- this module
carries NO independent compute-and-commit path (C-001/C-006): it only reads
the current document, mutates one row in memory, and hands the full row map
back to the one canonical writer.

**Vocabulary** (reviewer-confirmed WP05 as-built, see
``docs/development/read-side-seam-classification.md`` history and
``kitty-specs/write-side-seam-matrix-tracer-01KYP3MH/data-model.md``): rows
are keyed by ``issue_ref`` and carry ``verdict``/``evidence_ref`` over the
closed-set :class:`~specify_cli.cli.commands.review._issue_matrix
.IssueMatrixVerdict` (``fixed`` | ``verified-already-fixed`` |
``deferred-with-followup`` | ``in-mission`` | ``not-applicable``) -- NOT the
earlier ``status: open|addressed|not_applicable|verified`` sketch still shown
in the now-stale ``contracts/commands.md`` example. ``--verdict`` accepts
only a genuine :class:`IssueMatrixVerdict` member so the approve gate's
``is`` identity check (``tasks_parsing_validation.py:116``) actually matches.

**Migrate-on-write** (FR-013): when neither ``issue-matrix.json`` nor
``issue-matrix.md`` resolves on the coord-aware read surface, the row is
simply created fresh. When only the legacy ``.md`` is present, this command
migrates it via WP05's :func:`~specify_cli.tasks.issue_matrix_migration
.migrate_issue_matrix_to_json` (a second, black-box call -- reusing the
existing migration writer rather than re-deriving its legacy-row-to-entry
mapping here) before applying the verdict mutation, so a legacy mission is
upgraded to structured JSON on its first ``issue-verdict`` write.

**Idempotence** (FR-012): re-invoking with identical inputs re-serializes a
byte-identical document, so :func:`write_issue_matrix`'s underlying
``commit_for_mission`` call returns ``"unchanged"`` -- this module does not
hand-roll its own idempotence check.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer
from kernel.git import GitCommandError, status_entries

from mission_runtime import MissionArtifactKind, coord_read_dir_for
from specify_cli.cli.commands._owned_checkout import (
    OwnedCheckoutOption,
    resolve_owned_or_refuse,
)
from specify_cli.cli.console import console, err_console
from specify_cli.cli.selector_resolution import resolve_mission_handle
from specify_cli.core.owned_mission import LIFECYCLE_OWNED_TOPOLOGIES
from specify_cli.core.paths import locate_project_root
from specify_cli.coordination.write_seam import WRITE_SUCCESS_STATUSES, open_consolidation_record_warning, restore_uncommitted_write
from specify_cli.git.protection_policy import ProtectionPolicy
from specify_cli.status import (
    BOUNDED_STATUS_LOCK_TIMEOUT_SECONDS,
    FeatureStatusLockTimeoutError,
    mission_write_lock,
)
from specify_cli.tasks.issue_matrix import (
    ISSUE_MATRIX_JSON_FILENAME,
    IssueMatrixEntry,
    parse_issue_matrix_document,
    write_issue_matrix,
)
from specify_cli.tasks.issue_matrix_migration import (
    IssueMatrixMigrationError,
    migrate_issue_matrix_to_json,
)

if TYPE_CHECKING:
    from mission_runtime import OwnedCheckout
    from specify_cli.coordination.write_seam import ProtectionPolicyLike, WriteSeamResult

#: FR-011 deferred-surface disclosure referenced by every write-routing result
#: shape (data-model.md "Entity: Write-routing result").
_ZERO_WRITE_REFUSAL_DEFERRED_TO = "#3033"


#: #7990: the payload status of a write that committed to a branch the consolidated Mission never lands again.
_STATUS_STRANDED = "stranded"


@dataclass(frozen=True)
class _MatrixWrite:
    """What the locked write did: the seam's result, and whether an uncommitted working copy was put back (#7971)."""

    result: WriteSeamResult
    restored: bool


def _git_text(cwd: Path, *args: str) -> str | None:
    """``git <args>`` in *cwd*, stripped stdout, or ``None`` when git fails (a probe for a message, never a verdict)."""
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def _uncommitted(path: Path) -> bool:
    """Whether git reports *path* changed (or untracked) in its checkout, asked through ``kernel.git``; ``False`` when git fails."""
    try:
        return bool(status_entries(path.parent, pathspecs=(path.name,)))
    except GitCommandError:
        return False


class IssueVerdictError(Exception):
    """Structured CLI-input error for ``issue-verdict`` (never a raw traceback)."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


def _normalize_issue_ref(raw: str) -> str:
    """Return *raw* canonicalized to the ``#NNNN`` row-key form.

    Accepts either ``"#1726"`` or the bare ``"1726"`` -- both forms appear in
    operator usage; the row map is keyed on the ``#``-prefixed form
    (:func:`~specify_cli.tasks.issue_matrix.scaffold_issue_matrix` uses the
    same convention).
    """
    stripped = raw.strip()
    return stripped if stripped.startswith("#") else f"#{stripped}"


def _validate_verdict(verdict: str) -> str:
    """Return *verdict* unchanged if it is a genuine ``IssueMatrixVerdict`` member.

    Raises:
        IssueVerdictError: when *verdict* is not in the closed set -- a
            free-form string would silently never match the approve gate's
            ``is IssueMatrixVerdict.X`` identity check.
    """
    from specify_cli.cli.commands.review._issue_matrix import IssueMatrixVerdict

    try:
        IssueMatrixVerdict(verdict)
    except ValueError:
        allowed = ", ".join(member.value for member in IssueMatrixVerdict)
        raise IssueVerdictError(
            f"--verdict {verdict!r} is not in the allowed set: {allowed}",
            code="invalid_verdict",
        ) from None
    return verdict


def _resolve_read_dir(repo_root: Path, mission_slug: str, feature_dir: Path, *, owned: OwnedCheckout | None = None) -> Path:
    """Return the coord-aware read surface for ``issue-matrix.json``.

    Falls back to the primary ``feature_dir`` for coord-less topologies or a
    not-yet-materialized coordination worktree (the same fallback
    :func:`~specify_cli.tasks.issue_matrix.scaffold_issue_matrix` and
    ``status.doctor`` already use for this kind). Used ONLY for the slow,
    one-shot, pre-lock legacy-migration check (:func:`_migrate_if_needed`) --
    never as the locked critical section's re-read/write surface, which is
    :func:`_resolve_write_dir` (binding correction, lost-update fix).
    """
    return coord_read_dir_for(repo_root, mission_slug, MissionArtifactKind.ISSUE_MATRIX, owned=owned) or feature_dir


def _resolve_write_dir(repo_root: Path, mission_slug: str, *, owned: OwnedCheckout | None = None) -> Path:
    """Return the ONE write-location authority's dir for ``issue-matrix.json``.

    Binding correction (lost-update fix, mirrors ``acceptance/matrix.py``'s
    ``locked_reread_splice_and_write`` contract): resolved ONCE, before the
    lock, and reused unchanged as both the re-read base and the write target
    -- never split into a separate read dir and write dir, and never
    re-resolved lazily inside the locked splice. A coordination-routed
    Mission's EMPTY/UNMATERIALIZED surface is materialized/seeded here, by
    this single call, not a second time inside ``write_issue_matrix``'s own
    ``stage=`` thunk (that second resolution, when it runs, sees the
    now-MATERIALIZED state and is a no-op).
    """
    from mission_runtime import placement_seam

    location = placement_seam(repo_root, mission_slug, owned=owned).write_dir(MissionArtifactKind.ISSUE_MATRIX)
    return location.path


def _load_raw_rows(json_path: Path) -> dict[str, IssueMatrixEntry]:
    """Parse ``json_path`` preserving EVERY row, including a placeholder verdict.

    Deliberately NOT :func:`~specify_cli.tasks.issue_matrix_migration
    .load_issue_matrix` -- that reader filters out rows whose verdict is not
    (yet) a genuine :class:`IssueMatrixVerdict` member (e.g. a freshly
    scaffolded ``"unknown"`` placeholder). Re-serializing only the filtered
    subset would silently drop those placeholder rows for OTHER issues on
    every mutation. :func:`~specify_cli.tasks.issue_matrix.parse_issue_matrix_document`
    is the round-trip-preserving counterpart this write path needs.
    """
    if not json_path.exists():
        return {}
    data: dict[str, Any] = json.loads(json_path.read_text(encoding="utf-8"))
    parsed: dict[str, IssueMatrixEntry] = parse_issue_matrix_document(data)
    return parsed


def _migrate_if_needed(
    *,
    repo_root: Path,
    mission_slug: str,
    feature_dir: Path,
    actor: str,
    owned: OwnedCheckout | None = None,
) -> tuple[Path, bool]:
    """Migrate a legacy ``.md``-only mission on this first structured write (FR-013).

    Only invoked when neither ``issue-matrix.json`` nor ``issue-matrix.md``
    resolves as ALREADY migrated on the coord-aware read surface -- checking
    the read surface (not the primary ``feature_dir`` alone) avoids a false
    re-migrate that would clobber a coord-resident JSON already updated by a
    prior ``issue-verdict`` call with data re-derived from the untouched
    legacy ``.md`` residue (:func:`migrate_issue_matrix_to_json` intentionally
    leaves that residue in place).

    Returns:
        ``(read_dir, migrated)`` -- ``read_dir`` re-resolved AFTER a migration
        attempt (a first write may materialize the coordination worktree),
        and ``migrated`` is ``True`` only when a genuine legacy-to-JSON
        conversion was committed by this call.
    """
    read_dir = _resolve_read_dir(repo_root, mission_slug, feature_dir, owned=owned)
    if (read_dir / ISSUE_MATRIX_JSON_FILENAME).exists():
        return read_dir, False

    policy = ProtectionPolicy.resolve(repo_root)
    try:
        migrate_result = migrate_issue_matrix_to_json(
            feature_dir,
            repo_root=repo_root,
            mission_slug=mission_slug,
            policy=policy,
            read_dir=read_dir,
            actor=actor,
            owned=owned,
        )
    except IssueMatrixMigrationError as exc:
        # #4868: a malformed authoritative .md surfaces as a structured CLI
        # error (caught by ``issue_verdict_command``), never a raw traceback.
        raise IssueVerdictError(str(exc), code="malformed_legacy_matrix") from exc
    migrated = migrate_result is not None and migrate_result.status == "committed"
    # Re-resolve: a first coord-routed write may have materialized the
    # coordination worktree that did not exist a moment ago.
    return _resolve_read_dir(repo_root, mission_slug, feature_dir, owned=owned), migrated


def _resolve_issue_row_update(
    existing: IssueMatrixEntry | None,
    *,
    verdict: str,
    evidence_ref: str | None,
    wp: str | None,
    title: str | None = None,
) -> IssueMatrixEntry:
    """Compute the updated row for *issue_ref* (verdict/evidence_ref/wp/title).

    Preserves every OTHER field on an existing row (scope/fr/nfr/sc/repo) --
    this command sets stored per-item status plus, when ``--title`` is given, the
    operator-authored issue title (#7348). Derived/computed fields are never
    touched here because this schema has none (``overall_verdict``-style
    computed fields live on the sibling acceptance-matrix entity, not this one).

    #4884 (mirrors #4858's ``_resolve_criterion_update``): the row's VALUE
    never depends on locking -- it is computed once, from the pre-lock
    snapshot -- only the SPLICE of this row into the freshly re-read row map
    (:func:`_splice_issue_row`, run inside the lock) needs to be serialized
    against a concurrent sibling writing a DIFFERENT row.
    """
    if existing is None:
        return IssueMatrixEntry(
            verdict=verdict,
            evidence_ref=evidence_ref or "",
            wp=wp,
            title=title,
        )
    return replace(
        existing,
        verdict=verdict,
        evidence_ref=evidence_ref if evidence_ref is not None else existing.evidence_ref,
        wp=wp if wp is not None else existing.wp,
        title=title if title is not None else existing.title,
    )


def _splice_issue_row(rows: dict[str, IssueMatrixEntry], issue_ref: str, updated: IssueMatrixEntry) -> None:
    """Set *issue_ref* to *updated* in *rows* (insert-if-absent).

    #4884 (mirrors #4858's ``_splice_criterion_update``): *rows* is the
    FRESHLY re-read row map (never the pre-lock snapshot) each time this
    runs inside :func:`_locked_reread_splice_and_write`'s critical section,
    so a concurrently-added/removed sibling row is never clobbered by this
    invocation's write (FR-001-equivalent: a verdict write changes only the
    row it owns).
    """
    rows[issue_ref] = updated


def _locked_reread_splice_and_write(
    *,
    repo_root: Path,
    mission_slug: str,
    matrix_dir: Path,
    issue_ref: str,
    updated_entry: IssueMatrixEntry,
    policy: ProtectionPolicyLike,
    actor: str,
    owned: OwnedCheckout | None = None,
) -> _MatrixWrite:
    """#4884 -- the locked re-read + single-row splice + write+commit critical section.

    Mirrors ``acceptance_verdict._locked_reread_splice_and_write`` (#4858):
    ``matrix_dir`` is resolved ONCE by the caller via :func:`_resolve_write_dir`
    (the ONE write-location authority, ``write_dir(ISSUE_MATRIX)``) -- AFTER
    ``_migrate_if_needed`` (a slow, one-shot legacy-migration check that is
    #4868's concern, not this lock's) and BEFORE this lock is acquired -- and
    reused here, UNCHANGED, as both the re-read surface and the write target
    (binding correction, lost-update fix: never split read/write dirs, and
    never re-resolve ``write_dir`` a second time inside this locked splice).
    The lock is :func:`~specify_cli.status.mission_write_lock` for ``matrix_dir``,
    keyed on the Mission's canonical lock key: the same key for the primary and
    the coordination directory of one Mission (mission-writer-followups FR-005),
    where ``matrix_dir.name`` named two lock files.

    The re-read (:func:`_load_raw_rows`) AND the write+commit both happen
    while the lock is held -- a re-read placed outside the lock would still
    pass a single-threaded serialized harness while reopening the exact
    lost-update race this closes (two concurrent ``issue-verdict`` calls for
    DIFFERENT issues each read the full row map, mutate their own row in
    memory, and serialize the WHOLE map back -- the loser's write silently
    drops the winner's row).

    Fails CLOSED (mirrors #4858's C-012/FR-015): on a lock-acquisition
    timeout this lets :class:`~specify_cli.status.FeatureStatusLockTimeoutError`
    propagate WITHOUT performing the re-read or any write -- the caller
    (:func:`do_issue_verdict`) translates it into a structured
    :class:`IssueVerdictError` rather than falling back to an unlocked write.
    """
    with mission_write_lock(matrix_dir, repo_root=repo_root, timeout=BOUNDED_STATUS_LOCK_TIMEOUT_SECONDS):
        fresh_rows = _load_raw_rows(matrix_dir / ISSUE_MATRIX_JSON_FILENAME)
        _splice_issue_row(fresh_rows, issue_ref, updated_entry)
        # WP10 cycle 2 fold (N1): pass the ALREADY-RESOLVED ``matrix_dir``
        # through so ``write_issue_matrix`` never re-resolves ``write_dir`` a
        # second time inside this lock -- the literal reading of the binding
        # correction ("never resolve write_dir lazily inside _stage, within
        # the locked splice").
        matrix_path = matrix_dir / ISSUE_MATRIX_JSON_FILENAME
        prior = matrix_path.read_bytes() if matrix_path.exists() else None
        result = write_issue_matrix(
            repo_root=repo_root,
            mission_slug=mission_slug,
            rows=fresh_rows,
            policy=policy,
            actor=actor,
            matrix_dir=matrix_dir,
            owned=owned,
        )
        restored = result.status not in WRITE_SUCCESS_STATUSES and restore_uncommitted_write(matrix_path, prior)
        return _MatrixWrite(result=result, restored=restored)


def do_issue_verdict(
    *,
    mission: str,
    issue: str,
    verdict: str,
    actor: str,
    wp: str | None = None,
    evidence_ref: str | None = None,
    title: str | None = None,
    repo_root: Path | None = None,
    json_mode: bool = False,
    owned_checkout: OwnedCheckoutOption = None,
) -> dict[str, object]:
    """Pure orchestration core for ``issue-verdict`` -- no typer dependency.

    Args:
        mission: Mission handle (slug, mission_id, or mid8).
        issue: Issue reference (``"#1726"`` or bare ``"1726"``).
        verdict: Must be a genuine ``IssueMatrixVerdict`` member value.
        actor: Non-empty identity of the acting agent.
        wp: Optional owning work-package id to stamp on the row.
        evidence_ref: Optional evidence text/link.
        title: Optional issue title to stamp on the row (#7348), replacing a
            scaffold placeholder; omitted keeps the existing title.
        repo_root: Repository root; defaults to :func:`locate_project_root`.
        json_mode: Formats an unresolvable ``--mission`` handle's error as
            JSON (mirrors ``--json``); that error path calls ``sys.exit(2)``
            inside :func:`resolve_mission_handle` itself.

    Returns:
        A structured result dict: ``{ok, kind, destination_surface,
        row_or_entry_ref, migrated, status, refusal?}``.

    Raises:
        IssueVerdictError: invalid ``--verdict``, empty ``--actor``, or a
            status-lock acquisition timeout (code ``"lock_timeout"`` -- fails
            CLOSED, never falls back to an unlocked write).
    """
    if not actor.strip():
        raise IssueVerdictError("--actor must be a non-empty string", code="empty_actor")
    if title is not None:
        title = title.strip()
        if not title:
            raise IssueVerdictError("--title must be a non-empty string when given", code="empty_title")
    verdict = _validate_verdict(verdict)
    issue_ref = _normalize_issue_ref(issue)

    root = repo_root if repo_root is not None else (locate_project_root() or Path.cwd())
    # owned-checkout-lifecycle-authority (#6320, mirrors #6023): validate
    # ownership exactly once (explicit ``--owned-checkout`` or flagless adoption
    # of an owned caller checkout) and carry the fact through the write-target
    # gate, read/write dirs and the writer. A non-owned run resolves ``None``
    # and keeps the repository-root path byte-identical.
    owned = resolve_owned_or_refuse(
        root,
        owned_checkout,
        mission,
        cwd=Path.cwd(),
        allowed_topologies=LIFECYCLE_OWNED_TOPOLOGIES,
        json_output=json_mode,
    )
    if owned is not None:
        mission_slug = owned.mission_slug
        feature_dir = owned.mission_dir
    else:
        resolved = resolve_mission_handle(mission, root, json_mode=json_mode)
        mission_slug = resolved.mission_slug
        feature_dir = resolved.feature_dir

    # FR-007 / #4970: resolve the WRITE surface through the FAIL-CLOSED resolver
    # up-front, BEFORE the degrading read-dir resolution / migration below. On a
    # coord-routed write whose coordination surface is unmaterialized-yet-committed
    # (a stale local head, the #4970 shape) this REFUSEs here instead of silently
    # degrading the read to the primary surface and clobbering committed rows. A
    # flat / no-coord mission no-ops the gate (no ``coordination_branch``), so this
    # never false-refuses one. ``ActionContextError`` → the command's structured
    # error type (mapped to a clean ``Exit(1)`` by ``issue_verdict_command``).
    from mission_runtime import ActionContextError
    from specify_cli.coordination.surface_resolver import resolve_for_write

    try:
        resolve_for_write(root, mission_slug, MissionArtifactKind.ISSUE_MATRIX, owned=owned)
    except ActionContextError as exc:
        raise IssueVerdictError(str(exc), code="coord_surface_unmaterialized") from exc

    # #4868's concern: migration is a slow, one-shot legacy-.md conversion --
    # it stays OUTSIDE the lock, exactly like #4858 keeps the pre-lock
    # existence check outside its own critical section.
    _read_dir, migrated = _migrate_if_needed(repo_root=root, mission_slug=mission_slug, feature_dir=feature_dir, actor=actor, owned=owned)

    # Binding correction (lost-update fix): resolve the ONE write-location
    # authority ONCE here, AFTER migration and BEFORE the lock, and reuse it
    # unchanged as both the pre-lock snapshot's base and (threaded through
    # ``_locked_reread_splice_and_write``) the locked re-read base / write
    # target / lock key -- never ``_migrate_if_needed``'s READ-side
    # ``read_dir`` for these (that resolver's EMPTY/UNMATERIALIZED fallback to
    # the primary ``feature_dir`` can diverge from where the write actually
    # lands).
    matrix_dir = _resolve_write_dir(root, mission_slug, owned=owned)

    # The candidate row's VALUE never depends on locking (see
    # ``_resolve_issue_row_update``'s docstring) -- computed once, here,
    # from the pre-lock snapshot.
    pre_lock_rows = _load_raw_rows(matrix_dir / ISSUE_MATRIX_JSON_FILENAME)
    updated_entry = _resolve_issue_row_update(pre_lock_rows.get(issue_ref), verdict=verdict, evidence_ref=evidence_ref, wp=wp, title=title)

    policy = ProtectionPolicy.resolve(root)
    try:
        written = _locked_reread_splice_and_write(
            repo_root=root,
            mission_slug=mission_slug,
            matrix_dir=matrix_dir,
            issue_ref=issue_ref,
            updated_entry=updated_entry,
            policy=policy,
            actor=actor,
            owned=owned,
        )
    except FeatureStatusLockTimeoutError as exc:
        # #4884 (mirrors #4858's C-012/FR-015): fail CLOSED on a lock-
        # acquisition timeout -- raised by ``feature_status_lock`` BEFORE the
        # re-read or any write happens, so no unlocked fallback write ever
        # occurs.
        raise IssueVerdictError(
            f"Could not acquire the issue-matrix lock for mission {mission_slug!r} within {exc.timeout}s: {exc}",
            code="lock_timeout",
        ) from exc

    result = written.result
    payload: dict[str, object] = {
        "ok": result.status in WRITE_SUCCESS_STATUSES,
        "kind": "ISSUE_MATRIX",
        "destination_surface": result.destination_surface,
        "row_or_entry_ref": issue_ref,
        "migrated": migrated,
        "status": result.status,
    }
    if result.status == "refused":
        payload["refusal"] = {
            "reason": result.diagnostic,
            "deferred_to": _ZERO_WRITE_REFUSAL_DEFERRED_TO,
        }
    if not payload["ok"]:
        payload["working_copy"] = _working_copy_note(matrix_dir, restored=written.restored)
        payload["recovery"] = _not_committed_recovery(root, result.destination_surface)
    stranded = _stranded_on_retained_branch(root, mission_slug, feature_dir, matrix_dir, result)
    if stranded is not None:
        payload["ok"] = False
        payload["status"] = _STATUS_STRANDED
        payload["stranded"] = stranded
    warning = open_consolidation_record_warning(root, mission_slug, result)
    if warning is not None:
        err_console.print(warning, markup=False, soft_wrap=True)
    return payload


def _working_copy_note(matrix_dir: Path, *, restored: bool) -> str:
    """#7971: what the failed write left in the working tree, said plainly."""
    path = matrix_dir / ISSUE_MATRIX_JSON_FILENAME
    if restored:
        return f"{path} was put back to its previous content: nothing was changed."
    if _uncommitted(path):
        return f"{path} is modified and not committed."
    return f"{path} is unchanged."


def _not_committed_recovery(root: Path, destination: str | None) -> str:
    """#7971: the route for a write the seam resolved to *destination* but did not commit.

    The observed cause is a destination branch that is not the branch checked out here (the
    commit refuses on the HEAD mismatch), so that case names the branch to check out first.
    """
    current = _git_text(root, "branch", "--show-current")
    if destination and current and destination != current:
        return (
            f"This write commits to {destination!r}, but this checkout is on {current!r}. "
            f"Run the same issue-verdict command from the checkout that holds {destination!r} "
            f"(`git worktree list` shows it), or switch this checkout first: `git checkout {shlex.quote(destination)}`."
        )
    return "Fix the cause named above, then run the same issue-verdict command again."


def _resume_pending(root: Path, feature_dir: Path) -> bool:
    """Whether this Mission still has a consolidation record, so ``consolidate --resume`` lands the branch's late commits.

    A teardown refusal (#6791) keeps the coordination branch and the record: the resume then projects
    a verdict committed there onto the target, so such a write is not stranded. An unreadable record
    still names an unfinished consolidation, so it counts as pending.
    """
    from specify_cli.consolidation.state import ConsolidationStateReadError, load_state
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed

    try:
        meta = load_meta_fail_closed(feature_dir) or {}
    except MissionMetaReadError:
        # Unknown, so not pending: the write is then reported as not landed, with a recovery that works either way.
        return False
    mission_id = meta.get("mission_id")
    if not isinstance(mission_id, str) or not mission_id:
        return False
    try:
        return load_state(root, mission_id) is not None
    except ConsolidationStateReadError:
        return True


def _committed_on_unintegrated_branch(feature_dir: Path, destination: str) -> bool:
    """Whether *destination* is a branch of this Mission that nothing integrates once it has landed.

    Those are the Mission's declared ``coordination_branch`` and its code lane branches (read from
    ``lanes.json``), both retained by ``consolidate --keep-branch``. Any other branch (the target,
    the branch a published Mission landed on, an operator topic branch) is not stranded (#8230).
    Unknown counts as stranded, so the write is reported as not landed with a recovery that works
    either way (as :func:`_resume_pending`): an unreadable ``meta.json``, or an unreadable
    ``lanes.json`` on a Mission with a coordination or lanes topology.
    """
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed
    from specify_cli.lanes.branch_naming import PLANNING_LANE_ID, code_lane_branch_name
    from specify_cli.lanes.persistence import CorruptLanesError, read_lanes_json

    try:
        meta = load_meta_fail_closed(feature_dir) or {}
    except MissionMetaReadError:
        return True
    if meta.get("coordination_branch") == destination:
        return True
    try:
        manifest = read_lanes_json(feature_dir)
    except CorruptLanesError:
        return bool(meta.get("coordination_branch")) or meta.get("topology") in {"lanes", "lanes_with_coord", "coord"}
    if manifest is None:
        return False
    return any(lane.lane_id != PLANNING_LANE_ID and code_lane_branch_name(manifest.mission_slug, lane.lane_id) == destination for lane in manifest.lanes)


def _stranded_on_retained_branch(root: Path, mission_slug: str, feature_dir: Path, matrix_dir: Path, result: WriteSeamResult) -> dict[str, str] | None:
    """#7990: a commit on a branch that a landed Mission never brings to its target again, with how to land it.

    Such branches are the Mission's retained coordination and code lane branches (``consolidate
    --keep-branch --keep-worktree``): no later run lands them, so a commit there sits while the target keeps the
    old row. Since #8149 a closed Mission's verdict commits on the invoking checkout's branch, which
    carries the landing (the target, the Primary Branch it was published to, or a topic branch the
    operator integrates by pull request), so that write is not stranded. ``None`` when the write did
    not land on the coordination branch, or did not commit, or the Mission has not landed.
    """
    from mission_runtime import mission_has_landed

    from specify_cli.core.paths import get_feature_target_branch

    if result.status != "committed" or not result.commit_hash or not result.destination_surface:
        return None
    if not mission_has_landed(feature_dir) or _resume_pending(root, feature_dir):
        return None
    target = get_feature_target_branch(root, mission_slug)
    if not target or result.destination_surface == target:
        return None
    if not _committed_on_unintegrated_branch(feature_dir, result.destination_surface):
        return None
    prefix = _git_text(matrix_dir, "rev-parse", "--show-prefix") or ""
    rel = f"{prefix}{ISSUE_MATRIX_JSON_FILENAME}"
    sha = result.commit_hash[:12]
    return {
        "branch": result.destination_surface,
        "commit": result.commit_hash,
        "target": target,
        "path": rel,
        "land": f"git diff {sha}^ {sha} -- {shlex.quote(rel)} | git apply --3way",
        "commit_on_target": 'git commit -qm "Land the issue-matrix verdict on the target"',
    }


# ---------------------------------------------------------------------------
# Typer wrapper
# ---------------------------------------------------------------------------


def issue_verdict_command(
    mission: Annotated[str, typer.Option("--mission", help="Mission handle (slug, mission_id, or mid8).")],
    issue: Annotated[str, typer.Option("--issue", help='Issue reference, e.g. "#1726".')],
    verdict: Annotated[
        str,
        typer.Option(
            "--verdict",
            help=(
                "fixed | verified-already-fixed | deferred-with-followup | in-mission | "
                "not-applicable (non-gating: cited for context or a PR/commit reference, "
                "no work owed; unlike in-mission it is terminal -- it also passes the "
                "done/merge completeness gate unchanged)"
            ),
        ),
    ],
    actor: Annotated[str, typer.Option("--actor", help="Identity of the acting agent.")],
    wp: Annotated[str | None, typer.Option("--wp", help="Owning work-package id (e.g. WP01).")] = None,
    evidence_ref: Annotated[
        str | None,
        typer.Option(
            "--evidence-ref",
            help=(
                "Evidence text or link for the verdict. Required when --verdict is "
                "deferred-with-followup: the value must contain a follow-up handle "
                "('#NNN' or a 'Follow-up:' substring), or the row fails validation."
            ),
        ),
    ] = None,
    title: Annotated[
        str | None,
        typer.Option("--title", help="Issue title to stamp on the matrix row (replaces a scaffold placeholder)."),
    ] = None,
    owned_checkout: OwnedCheckoutOption = None,
    json_output: Annotated[bool, typer.Option("--json", help="Output JSON format.")] = False,
) -> None:
    """Set an issue-matrix row's verdict, routed via ``write_target(ISSUE_MATRIX)``."""
    try:
        payload = do_issue_verdict(
            mission=mission,
            issue=issue,
            verdict=verdict,
            actor=actor,
            wp=wp,
            evidence_ref=evidence_ref,
            title=title,
            json_mode=json_output,
            owned_checkout=owned_checkout,
        )
    except IssueVerdictError as exc:
        error_payload = {"error": str(exc), "code": exc.code}
        if json_output:
            console.emit_json(error_payload, indent=None)
        else:
            console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from None

    if json_output:
        console.emit_json(payload, indent=None, sort_keys=True)
    elif payload["ok"]:
        console.print(f"[green]OK[/green] {payload['row_or_entry_ref']} -> {verdict} ({payload['status']}, surface={payload['destination_surface']})")
    else:
        _print_not_recorded(payload, verdict)

    if not payload["ok"]:
        raise typer.Exit(1)


def _print_not_recorded(payload: dict[str, object], verdict: str) -> None:
    """#7971 / #7990: a write that did not reach its destination never prints ``OK``; it says where the change is."""
    ref = payload["row_or_entry_ref"]
    stranded = payload.get("stranded")
    if isinstance(stranded, dict):
        console.print(
            f"[red]Not landed:[/red] {ref} -> {verdict} was committed to {stranded['branch']!r} "
            f"(commit {str(stranded['commit'])[:12]}) only. The Mission is already consolidated into {stranded['target']!r}, "
            f"and no later run lands {stranded['branch']!r}, so {stranded['target']!r} still holds the previous row."
        )
        console.print(f"To land it, in the checkout that holds {stranded['target']!r} (`git worktree list` shows it), run:", markup=False, soft_wrap=True)
        console.print(f"  {stranded['land']}", markup=False, soft_wrap=True)
        console.print(f"  {stranded['commit_on_target']}", markup=False, soft_wrap=True)
        console.print(
            f"The commit lands on {stranded['target']!r} directly: run it only where repository policy and branch protection "
            "allow that (printing it does not authorise bypassing branch protection).",
            markup=False,
            soft_wrap=True,
        )
        return
    reason = ""
    refusal = payload.get("refusal")
    if isinstance(refusal, dict) and refusal.get("reason"):
        reason = f" ({refusal['reason']})"
    console.print(
        f"[red]Not recorded:[/red] {ref} -> {verdict} was not committed{reason} (status={payload['status']}, surface={payload['destination_surface']}).",
    )
    console.print(str(payload.get("working_copy", "")), markup=False, soft_wrap=True)
    console.print(str(payload.get("recovery", "")), markup=False, soft_wrap=True)


__all__ = ["issue_verdict_command"]
