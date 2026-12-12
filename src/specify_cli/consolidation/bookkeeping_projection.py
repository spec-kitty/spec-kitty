"""Status-surface trust + coord→target status projection for the merge seam.

Mission #2057 (decompose ``cli/commands/merge.py``) — IC-09 / WP09.

The security-sensitive path-trust assertions and the coord→target status
projection moved out of the command shim verbatim. The final-bookkeeping
snapshot/restore compensator that once lived here has been RETIRED by the
lifecycle-gate-execution-context mission (T048 / TAO-3): the merge executor now
enrols its bytes with the single owner compensator in
``coordination.atomic_write`` instead of a second implementation in this package.
One-way import: this module never imports the command shim.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from kernel.git import blob_at
from kernel.git import changed_paths as git_changed_paths
from kernel.git import run_git, tracked_paths
from mission_runtime import MissionArtifactKind, is_primary_artifact_kind, kind_for_mission_file, placement_seam

from specify_cli.coordination.coherence import is_coordination_kind_file
from specify_cli.coordination.surface_resolver import is_under_worktrees_segment
from specify_cli.core.constants import KITTY_SPECS_DIR, WORKTREES_DIR
from specify_cli.core.git_ops import run_command
from specify_cli.core.vcs.git import capture_branch_tip
from specify_cli.core.paths import assert_safe_path_segment, get_main_repo_root
from specify_cli.core.utils import ensure_within_any, ensure_within_directory
from specify_cli.meta_keys import COORDINATION_KEYS, MISSION_NUMBER_KEY
from specify_cli.consolidation._constants import (
    _STATUS_EVENTS_FILENAME,
    _STATUS_FILENAME,
    ALIAS_FILE_NOT_PRESERVED,
    ALIAS_FILE_NOT_PRESERVED_SUFFIX,
    ALIAS_STATUS_EVENTS_NOT_PRESERVED,
    ALIAS_STATUS_EVENTS_NOT_PRESERVED_SUFFIX,
)
from specify_cli.consolidation.git_probes import (
    GitProbeError,
    MergeDriverFailedError,
    MergeDriverNotRegisteredError,
    _read_git_blob_bytes,
    driver_replay_expected_bytes,
)

if TYPE_CHECKING:
    from specify_cli.mission_metadata import MissionIdentity

# The kind used to derive the PRIMARY (target-checkout) surface this projection
# stages onto (coord-write-placement-closure-01KYCF83 WP03 / FR-003). The
# projection ALWAYS lands on the target checkout's ``kitty-specs/<slug>/`` dir
# by contract (module docstring) — never the coordination worktree — so any
# PRIMARY-partition kind resolves the identical dir via ``placement_seam(...)
# .read_dir(...)``; ``PRIMARY_METADATA`` is used as the selector because this
# is mission bookkeeping metadata, not a re-classification of the projected
# ``status.events.jsonl`` / ``status.json`` files themselves (those stay
# STATUS_STATE — see ``_classify_status_bookkeeping_filename`` below).
_TARGET_SURFACE_KIND = MissionArtifactKind.PRIMARY_METADATA


def _classify_status_bookkeeping_filename(filename: str) -> MissionArtifactKind | None:
    """Classify ``filename`` via the SSOT classifier (FR-003), basename-only.

    :func:`~mission_runtime.kind_for_mission_file` requires a path shaped like
    ``kitty-specs/<slug>/<basename>`` to locate its classification anchor; the
    mission slug is irrelevant to a basename-only classification, so a
    placeholder segment satisfies the classifier's expected shape without
    hand-rolling the basename -> kind mapping inline here.
    """
    return kind_for_mission_file(f"{KITTY_SPECS_DIR}/_/{filename}")


def _validate_mission_slug_path_segment(mission_slug: str) -> str:
    """Reject mission slugs unsafe for direct path composition.

    Delegates to the canonical ``assert_safe_path_segment`` validator (FR-002 / WP04).
    Raises ``ValueError`` on any traversal-unsafe value, preserving the existing contract.
    """
    return str(assert_safe_path_segment(mission_slug))


def _target_bookkeeping_status_paths(
    *,
    main_repo: Path,
    mission_slug: str,
    status_feature_dir: Path,
) -> tuple[Path, Path]:
    """Return status paths that may be staged from the target checkout.

    ``status_feature_dir`` is topology-aware and can point at the coordination
    worktree. The final merge bookkeeping commit runs from ``main_repo`` onto
    the target branch, so it must stage primary-checkout paths only.

    The target directory is derived through the placement port
    (:func:`mission_runtime.placement_seam`) rather than composing
    ``primary_feature_dir_for_mission`` directly (coord-write-placement-closure-
    01KYCF83 WP03 / FR-003) — byte-identical to the prior derivation, now
    routed through the SAME authority every other primary-partition read uses.
    """
    safe_mission_slug = _validate_mission_slug_path_segment(mission_slug)
    target_feature_dir = (
        placement_seam(main_repo, safe_mission_slug).read_dir(_TARGET_SURFACE_KIND) if is_under_worktrees_segment(status_feature_dir) else status_feature_dir
    )
    safe_target_feature_dir = ensure_within_directory(target_feature_dir, main_repo)
    return (
        safe_target_feature_dir / _STATUS_EVENTS_FILENAME,
        safe_target_feature_dir / _STATUS_FILENAME,
    )


class AliasFoldRefusal(RuntimeError):
    """Base of the refusals of the one-directory fold of a bare-slug coordination Mission (#5651, #5750).

    Raised before anything under the composed directory is deleted, so a refusal always means "nothing
    was removed". ``spec-kitty consolidate`` renders it through :meth:`refusal_text` (the subclass's own
    ``error_code``, exit 1) after the rollback door ran.
    """

    error_code: str

    def refusal_text(self, mission_slug: str) -> str:
        """The operator-facing refusal: the Mission, the composed directory, what is wrong, the code."""
        raise NotImplementedError


class AliasStatusEventsNotPreserved(AliasFoldRefusal):
    """A coordination-directory status log holds an event the primary Mission directory's event log lacks.

    Raised by :func:`assert_alias_events_preserved` before the alias files
    are removed from the target tree, so nothing is deleted when the proof fails.
    Code ``ALIAS_STATUS_EVENTS_NOT_PRESERVED``.
    """

    error_code = ALIAS_STATUS_EVENTS_NOT_PRESERVED

    def __init__(self, detail: str, *, composed_dir: Path, missing_event_ids: tuple[str, ...] = ()) -> None:
        super().__init__(detail)
        self.detail = detail
        self.composed_dir = composed_dir
        self.missing_event_ids = missing_event_ids

    def refusal_text(self, mission_slug: str) -> str:
        """The operator-facing refusal: the Mission, the composed directory, what is missing, the code."""
        reason = (
            f"its status log holds event(s) the primary Mission directory's event log lacks: {', '.join(self.missing_event_ids)}."
            if self.missing_event_ids
            else f"its events cannot be proven present in the primary Mission directory's event log ({self.detail})."
        )
        return (
            f"Mission {mission_slug}: the composed coordination directory {KITTY_SPECS_DIR}/{self.composed_dir.name} was not removed, "
            f"because {reason} Nothing was deleted and the run was rolled back. "
            "Reconcile the two status event logs so every event of the composed log is also in the primary log, "
            f"then re-run spec-kitty consolidate.{ALIAS_STATUS_EVENTS_NOT_PRESERVED_SUFFIX}"
        )


class AliasFileNotPreserved(AliasFoldRefusal):
    """A coordination-kind file of the composed directory is not proven redundant with the primary Mission directory (#5651).

    Raised by :func:`assert_alias_files_preserved` before any file is removed. ``relpaths`` are the
    unproven files, relative to the composed directory, sorted. Code ``ALIAS_FILE_NOT_PRESERVED``.
    """

    error_code = ALIAS_FILE_NOT_PRESERVED

    def __init__(self, *, composed_dir: Path, primary_dir: Path, relpaths: tuple[str, ...]) -> None:
        super().__init__(f"{composed_dir}: not proven redundant with {primary_dir}: {', '.join(relpaths)}")
        self.composed_dir = composed_dir
        self.primary_dir = primary_dir
        self.relpaths = relpaths

    def refusal_text(self, mission_slug: str) -> str:
        """The operator-facing refusal: the Mission, the composed directory, every unproven file, the code."""
        return (
            f"Mission {mission_slug}: the composed coordination directory {KITTY_SPECS_DIR}/{self.composed_dir.name} was not removed, "
            f"because {len(self.relpaths)} coordination file(s) in it are not also held, with the same content, by the primary Mission directory "
            f"{KITTY_SPECS_DIR}/{self.primary_dir.name}: {', '.join(self.relpaths)}. Nothing was deleted and the run was rolled back. "
            "A coordination file written under the composed name during the Mission is not carried into the primary Mission directory, "
            f"so this Mission cannot be consolidated as it stands.{ALIAS_FILE_NOT_PRESERVED_SUFFIX}"
        )


@dataclass(frozen=True)
class AliasFiles:
    """The coordination-kind files the one-directory fold may remove from the composed directory (#5651).

    ``directory`` is the composed ``kitty-specs/<slug>-<mid8>`` directory on the target checkout,
    ``primary_directory`` the Mission's primary one, and ``files`` the tracked files under
    ``directory`` that exist on disk and are coordination kinds, sorted.
    """

    directory: Path
    primary_directory: Path
    files: tuple[Path, ...]


def coordination_alias_files(
    *,
    main_repo: Path,
    mission_slug: str,
    status_feature_dir: Path,
) -> AliasFiles | None:
    """Return the composed coordination directory's coordination-kind files on the target checkout.

    A bare-slug Mission keeps its primary directory at ``kitty-specs/<slug>`` while
    the coordination seed writes every coordination-kind file of that directory
    (:func:`~specify_cli.coordination.coherence.is_coordination_kind_file`: the status
    pair, traces, matrices, the decision log, review cycles) under the composed
    ``kitty-specs/<slug>-<mid8>`` name. Those files ride the mission branch onto the
    target, beside the primary directory. This returns the tracked ones that exist on
    ``main_repo`` so the final bookkeeping commit can remove them; it returns ``None`` when
    ``status_feature_dir`` is not a coordination worktree path, when its directory name already
    is the primary directory name (a canonical Mission has no second home), or when no such file
    is tracked. A file that is not a coordination kind (a planning file, source, an unclassified
    file) and an untracked file are never returned: they stay where they are.
    """
    if not is_under_worktrees_segment(status_feature_dir):
        return None
    primary_directory = placement_seam(main_repo, _validate_mission_slug_path_segment(mission_slug)).read_dir(_TARGET_SURFACE_KIND)
    alias_name = status_feature_dir.name
    if alias_name == primary_directory.name:
        return None
    alias_dir = ensure_within_directory(main_repo / KITTY_SPECS_DIR / assert_safe_path_segment(alias_name), main_repo)
    prefix = f"{KITTY_SPECS_DIR}/{alias_dir.name}/"
    files = sorted(
        path
        for tracked in tracked_paths(main_repo, pathspecs=(prefix,))
        if str(tracked).startswith(prefix) and is_coordination_kind_file(str(tracked)[len(prefix) :])
        for path in (main_repo / str(tracked),)
        if path.is_file() or path.is_symlink()
    )
    return AliasFiles(directory=alias_dir, primary_directory=primary_directory, files=tuple(files)) if files else None


def _event_ids_in_log(events_path: Path, *, composed_dir: Path) -> set[str]:
    """Return every ``event_id`` in a status event log; fail closed on any line it cannot read."""
    event_ids: set[str] = set()
    for line_number, line in enumerate(events_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event_id = json.loads(line)["event_id"]
        except (ValueError, KeyError, TypeError) as exc:
            raise AliasStatusEventsNotPreserved(
                f"{events_path}:{line_number} is not an event with an event_id; its events cannot be proven present.", composed_dir=composed_dir
            ) from exc
        if not isinstance(event_id, str):
            raise AliasStatusEventsNotPreserved(
                f"{events_path}:{line_number} has a non-string event_id; its events cannot be proven present.", composed_dir=composed_dir
            )
        event_ids.add(event_id)
    return event_ids


def assert_alias_events_preserved(*, alias_events_path: Path, primary_events_path: Path) -> None:
    """Prove every event of the composed log is present in the unioned primary log.

    Raises :class:`AliasStatusEventsNotPreserved` naming the missing event ids
    (or the unreadable line) so the caller deletes nothing.
    """
    composed_dir = alias_events_path.parent
    missing = _event_ids_in_log(alias_events_path, composed_dir=composed_dir) - _event_ids_in_log(primary_events_path, composed_dir=composed_dir)
    if missing:
        raise AliasStatusEventsNotPreserved(
            f"{alias_events_path} holds event(s) absent from {primary_events_path}: {sorted(missing)}. Refusing to remove the composed directory's status files.",
            composed_dir=composed_dir,
            missing_event_ids=tuple(sorted(missing)),
        )


def _alias_file_unproven(alias: AliasFiles, path: Path, *, main_repo: Path, pre_mutation_sha: str | None) -> bool:
    """True when the bytes of *path* (a non-log coordination file of the composed directory) are not proven redundant.

    Redundant means the primary Mission directory already holds the same bytes at the same
    relative path: in the target checkout now, or in the primary directory at the run's
    pre-mutation target tip (*pre_mutation_sha*). The second leg is what makes the product's own
    seed provable: the seed COPIES a root-checkout file into the composed directory when the
    coordination branch lacks it, so an untouched seed copy equals the primary directory's file
    as the run found it, even if the primary copy has since been rewritten. A coordination write
    made under the composed name after the seed (a new trace, an appended matrix) equals neither,
    and is left for the operator: the fold never decides which copy wins. A symbolic link, whose
    bytes are those of another file, is never proven.
    """
    if path.is_symlink():
        return True
    relpath = path.relative_to(alias.directory).as_posix()
    content = path.read_bytes()
    primary_file = alias.primary_directory / relpath
    if primary_file.is_file() and not primary_file.is_symlink() and primary_file.read_bytes() == content:
        return False
    if pre_mutation_sha:
        # Typed local: the probe's return is ``Any`` under ``follow_imports = skip``.
        primary_blob: bytes | None = _read_git_blob_bytes(main_repo, pre_mutation_sha, f"{KITTY_SPECS_DIR}/{alias.primary_directory.name}/{relpath}")
        return primary_blob != content
    return True


def assert_alias_files_preserved(
    alias: AliasFiles,
    *,
    main_repo: Path,
    pre_mutation_sha: str | None,
) -> None:
    """Prove every non-log file of *alias* redundant with the primary Mission directory, or raise before anything is deleted.

    Per file, failing closed:

    * ``status.events.jsonl``: skipped here; the caller proves it by event id with
      :func:`assert_alias_events_preserved` (against the unioned primary log) first, unless it is a
      symbolic link, which is never proven;
    * ``status.json``: a snapshot derived from that log and rematerialised into the primary
      directory, no proof;
    * any other coordination-kind file: its bytes equal the primary directory's file at the same
      relative path, now or at *pre_mutation_sha* (see :func:`_alias_file_unproven`).

    The unproven files are collected and raised together as one :class:`AliasFileNotPreserved`,
    so the operator sees every file at once and the fold deletes none.
    """
    unproven: list[str] = []
    for path in alias.files:
        relpath = path.relative_to(alias.directory).as_posix()
        if relpath == _STATUS_FILENAME or (relpath == _STATUS_EVENTS_FILENAME and not path.is_symlink()):
            continue
        if _alias_file_unproven(alias, path, main_repo=main_repo, pre_mutation_sha=pre_mutation_sha):
            unproven.append(relpath)
    if unproven:
        raise AliasFileNotPreserved(composed_dir=alias.directory, primary_dir=alias.primary_directory, relpaths=tuple(sorted(unproven)))


def remove_alias_files(alias: AliasFiles) -> None:
    """Unlink every file of *alias*, then the directories that unlinking left empty, up to the composed directory itself.

    Only files the caller proved redundant are passed in, and only a directory that is empty is
    removed (``rmdir``, never a recursive delete), so an untracked file, or a file that is not a
    coordination kind, keeps its directory. Git does not track an empty directory; removing them
    keeps the root checkout free of a stray one.
    """
    for path in alias.files:
        path.unlink()
        for directory in path.parents:
            if directory == alias.directory.parent:
                break
            try:
                directory.rmdir()
            except OSError:
                break


def _read_optional_bytes(path: Path) -> bytes | None:
    if not path.exists():
        return None
    return path.read_bytes()


def _assert_status_path_within_target_surface(
    *,
    repo_root: Path,
    mission_slug: str,
    candidate: Path,
) -> Path:
    """Reject bookkeeping paths that escape the canonical mission status surface.

    Validates ``mission_slug`` via ``assert_safe_path_segment`` (FR-003) before
    composing the surface root, then delegates containment to ``ensure_within_any``
    (FR-006 / T016). The surface root is derived through the placement port
    (:func:`mission_runtime.placement_seam`), not a direct
    ``primary_feature_dir_for_mission`` composition (coord-write-placement-
    closure-01KYCF83 WP03 / FR-003) — byte-identical to the prior derivation.
    """
    assert_safe_path_segment(mission_slug)
    repo_resolved = get_main_repo_root(repo_root).resolve(strict=False)
    surface_root = placement_seam(repo_resolved, mission_slug).read_dir(_TARGET_SURFACE_KIND).resolve(strict=False)
    contained: Path = ensure_within_any(candidate, roots=[surface_root])
    return contained


def _assert_status_surface_path_is_trusted(
    *,
    repo_root: Path,
    status_feature_dir: Path,
) -> Path:
    """Reject status surfaces that resolve outside the repo's trusted roots.

    Selects the single correct root via ``is_under_worktrees_segment`` (worktrees
    vs kitty-specs), then delegates containment to ``ensure_within_any``
    (FR-006 / T018).  The selection is intentionally preserved — widening to a
    union of both roots would be a behavior change (research.md §(d)).

    The *claimed* topology (the path segment) must match the *resolved* topology:
    if the segment says worktrees but the resolved path is not under the worktrees
    root (or vice versa), the surface is rejected.  This closes a symlink/taint
    gap where a kitty-specs-shaped path could resolve into the worktrees tree (or
    the reverse) and slip past the single-root containment check.
    """
    repo_resolved = get_main_repo_root(repo_root).resolve(strict=False)
    worktrees_root = (repo_resolved / WORKTREES_DIR).resolve(strict=False)
    # Root specs dir (no per-mission slug appended) used purely for symlink/taint
    # containment checking, not raw per-mission-spec path composition. Bound to a
    # neutrally named local (``specs_root``) to avoid a false positive on the raw
    # mission-spec path ratchet (test_no_raw_mission_spec_paths) while keeping that
    # ratchet active over the rest of this module.
    specs_root = (repo_resolved / KITTY_SPECS_DIR).resolve(strict=False)
    # Absolutize the candidate (anchor a relative surface to the repo root) before
    # any containment check, then reject — pre-resolution — a path that escapes the
    # root its segment claims. Hardens the write path against a traversal/symlink
    # surface that would otherwise only be caught after ``.resolve()`` (#2043 Sonar).
    status_candidate = (status_feature_dir if status_feature_dir.is_absolute() else repo_resolved / status_feature_dir).absolute()
    segment_claims_worktrees = is_under_worktrees_segment(status_candidate)
    claimed_root = worktrees_root if segment_claims_worktrees else specs_root
    try:
        status_candidate.relative_to(claimed_root)
    except ValueError as exc:
        raise ValueError(f"Untrusted status surface path: {status_feature_dir}") from exc
    status_resolved = status_candidate.resolve(strict=False)
    resolves_under_worktrees = status_resolved.is_relative_to(worktrees_root)
    resolves_under_specs = status_resolved.is_relative_to(specs_root)

    if segment_claims_worktrees != resolves_under_worktrees:
        raise ValueError(f"Untrusted status surface path: {status_feature_dir}")
    if not resolves_under_worktrees and not resolves_under_specs:
        raise ValueError(f"Untrusted status surface path: {status_feature_dir}")

    trusted_root = worktrees_root if resolves_under_worktrees else specs_root
    trusted_surface: Path = ensure_within_directory(status_resolved, trusted_root)
    return trusted_surface


def _assert_status_surface_file_path_is_trusted(
    *,
    repo_root: Path,
    status_feature_dir: Path,
    filename: str,
) -> Path:
    """Reject status-surface child paths outside the exact bookkeeping files.

    The trust decision is classifier-derived (FR-003): a basename is only a
    bookkeeping status file when :func:`kind_for_mission_file` classifies it to
    ``STATUS_STATE`` — this replaces a hand-maintained ``{filename1, filename2}``
    literal (a form of inline classification) with the SSOT classifier, per
    basename, one at a time (never a single combined membership test).
    """
    if _classify_status_bookkeeping_filename(filename) is not MissionArtifactKind.STATUS_STATE:
        raise ValueError(f"Refusing untrusted status filename: {filename}")
    trusted_surface = _assert_status_surface_path_is_trusted(
        repo_root=repo_root,
        status_feature_dir=status_feature_dir,
    )
    candidate = trusted_surface / filename
    if candidate.is_symlink():
        raise ValueError(f"Refusing symlinked status surface path: {candidate}")
    trusted_file: Path = ensure_within_any(
        candidate,
        roots=[],
        files=[trusted_surface / _STATUS_EVENTS_FILENAME, trusted_surface / _STATUS_FILENAME],
    )
    return trusted_file


def _restore_optional_bytes(path: Path, original: bytes | None) -> None:
    if original is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(original)


# WP09 (T048 / C4b / TAO-3): the merge-side snapshot-trust helper and the
# final-bookkeeping snapshot/restore compensator that used to live here are
# RETIRED. The compensator is no longer a second implementation in the ``merge/``
# package: the merge executor now enrols its primary-checkout (non-coord)
# bookkeeping bytes with the SINGLE owner compensator in
# ``coordination.atomic_write`` (capture + restore), which also owns the
# trusted-root containment these helpers used to carry. The projection helpers
# below (``_project_status_bookkeeping_to_target`` and its trust/reconcile
# support) survive — they are the coord→target projection, not a compensator.


def _target_branch_still_at_baseline(
    main_repo: Path,
    target_branch: str,
    baseline_sha: str,
) -> bool:
    """Return True when target still points at the pre-target-merge baseline.

    #5058: the tip read routes through ``capture_branch_tip`` — the canonical
    ``refs/heads/``-qualified authority — so a tag sharing the target branch's
    name can never make this comparison read the tag SHA (the #4857
    tag-collision class, closed for classifiers by #5039).
    """
    if not baseline_sha or baseline_sha == "HEAD~1":
        return False
    tip = capture_branch_tip(main_repo, target_branch)
    return tip == baseline_sha


def _union_event_logs(
    source_bytes: bytes | None,
    original_bytes: bytes | None,
) -> bytes | None:
    """Union two ``status.events.jsonl`` byte-sets via the canonical reconciler.

    FR-005: the coord→target projection must union ``source ∪ original`` through
    ``merge_event_log_texts`` (``merge_event_payloads`` — id-keyed dedupe/sort)
    rather than blind-overwriting the target log, so a target-newer event the
    coord worktree lacks survives. Returns ``None`` only when both sides are empty.
    """
    if source_bytes is None and original_bytes is None:
        return None
    from specify_cli.status import merge_event_log_texts

    source_text = source_bytes.decode("utf-8") if source_bytes is not None else ""
    original_text = original_bytes.decode("utf-8") if original_bytes is not None else ""
    merged_text: str = merge_event_log_texts(source_text, original_text)
    return merged_text.encode("utf-8")


def _rematerialize_status_snapshot(
    events_bytes: bytes,
    read_context_dir: Path,
    *,
    existing_snapshot: bytes | None,
    identity: MissionIdentity | None = None,
) -> bytes:
    """Rematerialize ``status.json`` from the unioned event log with the one materializer (FR-005, #8025).

    ``status.json`` is a derived snapshot, so after the event log is unioned it must be
    rematerialized from the unioned events: a blind copy would leave it contradicting the log.
    The bytes are those ``agent status materialize`` would write and ``agent status validate``
    compares against (annotations folded, Mission identity stamped, the generation of
    *existing_snapshot* kept), not a transitions-only reduction. ``read_context_dir`` supplies
    slug/meta context for legacy (mission_id-less) events and, unless *identity* is given, the
    Mission identity.
    """
    from specify_cli.status import materialize_snapshot_from_text, materialize_to_json

    snapshot = materialize_snapshot_from_text(
        read_context_dir,
        events_bytes.decode("utf-8"),
        # A snapshot that is not valid UTF-8 is replaced like any other unreadable one (legacy generation).
        existing_snapshot_text=existing_snapshot.decode("utf-8", errors="replace") if existing_snapshot is not None else None,
        identity=identity,
    )
    return materialize_to_json(snapshot).encode("utf-8")


def _transitions_only_snapshot(events_bytes: bytes, read_context_dir: Path) -> bytes:
    """The transitions-only reduction consolidation wrote before #8025.

    Kept for one reader only: :func:`_status_snapshot_is_derived` must still recognise a target
    snapshot an earlier version committed, which is just as much a function of the log alone.
    """
    from specify_cli.status import materialize_to_json, read_events_from_text, reduce

    return materialize_to_json(reduce(read_events_from_text(read_context_dir, events_bytes.decode("utf-8")))).encode("utf-8")


def _project_status_bookkeeping_to_target(
    *,
    main_repo: Path,
    mission_slug: str,
    status_feature_dir: Path,
    checkpoint_sha: str | None = None,
    coord_ref: str | None = None,
) -> tuple[Path, Path]:
    """Copy authoritative status bookkeeping to target-checkout paths.

    Coord-backed missions write done transitions through the coordination
    surface, but the final target-branch housekeeping commit can only stage
    paths tracked under ``main_repo``. Project the status artifacts into
    ``kitty-specs/<slug>/`` before the commit; keep the authoritative write
    topology unchanged.

    S-B / FR-004 (#4981/#4970/#4973): when BOTH ``checkpoint_sha`` and
    ``coord_ref`` are supplied (the WP09 integration hook threads them from
    ``run.coord_checkpoint``), this ALSO projects every NON-status file changed on
    the coord ref after the checkpoint via
    :func:`project_post_checkpoint_commits_to_target`, so a concurrent
    status-emit / acceptance-verdict committed during the merge is not lost when
    the coord branch is torn down. The status byte-sets keep their union /
    rematerialize path below (FR-005); the general projection deliberately skips
    them. Both kwargs default to ``None`` so the existing call site
    (``phase_bookkeeping._phase_record_done_and_project``) is byte-unchanged until wired.
    """
    target_events_path, target_status_path = _target_bookkeeping_status_paths(
        main_repo=main_repo,
        mission_slug=mission_slug,
        status_feature_dir=status_feature_dir,
    )
    trusted_status_feature_dir = _assert_status_surface_path_is_trusted(
        repo_root=main_repo,
        status_feature_dir=status_feature_dir,
    )
    trusted_target_events_path = _assert_status_path_within_target_surface(
        repo_root=main_repo,
        mission_slug=mission_slug,
        candidate=target_events_path,
    )
    trusted_target_status_path = _assert_status_path_within_target_surface(
        repo_root=main_repo,
        mission_slug=mission_slug,
        candidate=target_status_path,
    )
    if not is_under_worktrees_segment(trusted_status_feature_dir):
        return trusted_target_events_path, trusted_target_status_path

    trusted_target_events_path.parent.mkdir(parents=True, exist_ok=True)
    source_events_path = _assert_status_surface_file_path_is_trusted(
        repo_root=main_repo,
        status_feature_dir=trusted_status_feature_dir,
        filename=_STATUS_EVENTS_FILENAME,
    )
    source_status_path = _assert_status_surface_file_path_is_trusted(
        repo_root=main_repo,
        status_feature_dir=trusted_status_feature_dir,
        filename=_STATUS_FILENAME,
    )
    source_events_bytes = _read_optional_bytes(source_events_path)
    source_status_bytes = _read_optional_bytes(source_status_path)
    # FR-008 (#5883): the target status-log read-modify-write (read the current
    # target log, union the coord source into it, rewrite it) runs under the
    # Mission write lock, so a concurrent locked writer of this Mission is never
    # erased by a stale rewrite. The lock is re-entrant per thread, so a caller
    # that already holds it (the bookkeeping transaction) does not deadlock.
    from specify_cli.status import mission_write_lock

    with mission_write_lock(trusted_target_events_path.parent, repo_root=main_repo):
        original_events_bytes = _read_optional_bytes(trusted_target_events_path)
        original_status_bytes = _read_optional_bytes(trusted_target_status_path)
        # FR-005: union the event log (source ∪ original) instead of blind-overwriting,
        # and rematerialize status.json from the unioned events (a derived
        # snapshot) rather than blind-copying the coord copy.
        union_events_bytes = _union_event_logs(source_events_bytes, original_events_bytes)
        # Computed before the first write: a log that cannot be materialized (or an unreadable
        # snapshot or meta.json) refuses here, with both files still as they were.
        union_status_bytes = (
            _rematerialize_status_snapshot(union_events_bytes, trusted_target_events_path.parent, existing_snapshot=original_status_bytes)
            if union_events_bytes is not None
            else None
        )
        try:
            if union_events_bytes is not None and union_status_bytes is not None:
                trusted_target_events_path.write_bytes(union_events_bytes)
                trusted_target_status_path.write_bytes(union_status_bytes)
            elif source_status_bytes is not None:
                trusted_target_status_path.write_bytes(source_status_bytes)
        except OSError:
            _restore_optional_bytes(trusted_target_events_path, original_events_bytes)
            _restore_optional_bytes(trusted_target_status_path, original_status_bytes)
            raise

    if checkpoint_sha is not None and coord_ref is not None:
        # S-B/FR-004: bring EVERY post-checkpoint coord commit's non-status files
        # forward too — the status union above covers only the two status files.
        project_post_checkpoint_commits_to_target(
            main_repo=main_repo,
            mission_slug=mission_slug,
            coord_ref=coord_ref,
            checkpoint_sha=checkpoint_sha,
        )
    return trusted_target_events_path, trusted_target_status_path


@dataclass(frozen=True)
class ProjectionResult:
    """Outcome of :func:`project_post_checkpoint_commits_to_target` (S-B/FR-004).

    ``projected_paths`` — the repo-relative mission paths whose coord-ref content
    was staged onto the target checkout. ``projected_commits`` — the SHAs in
    ``checkpoint_sha..coord_ref`` (the bounded window, NFR-003). ``coord_tip_sha``
    — the coord tip observed while projecting; the compare-and-swap anchor the
    teardown gate re-checks (unchanged since projection ⇒ safe to tear down).
    """

    projected_paths: tuple[str, ...] = ()
    projected_commits: tuple[str, ...] = ()
    coord_tip_sha: str = ""


def _resolve_ref_sha(main_repo: Path, ref: str) -> str:
    """Resolve ``ref`` to a commit SHA (``""`` when it does not resolve)."""
    ret, out, _err = run_command(["git", "rev-parse", ref], capture=True, check_return=False, cwd=main_repo)
    return out.strip() if ret == 0 and out.strip() else ""


#: A full SHA-1 or SHA-256 object id (#7954): only an id, never a ref name, names one fixed commit.
_FULL_OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _post_checkpoint_commit_shas(main_repo: Path, checkpoint_sha: str, coord_ref: str) -> list[str]:
    """SHAs reachable from ``coord_ref`` but not ``checkpoint_sha`` (bounded window).

    Guard (FR-013): an empty list means "no post-checkpoint coord commits", which
    skips the projection entirely, so a failed ``rev-list`` must not read as
    empty — :class:`~kernel.git.GitCommandError` propagates, the same failure
    class as :func:`_post_checkpoint_mission_paths`.

    #7954: ``X..X`` is empty for any commit, so an identical full object id on both sides answers
    without a git process -- the common clean first run, whose late window starts at the very tip
    it reads (#7300). Both ids were read from git by the caller, so no unreadable window hides here.
    """
    if checkpoint_sha == coord_ref and _FULL_OID.fullmatch(checkpoint_sha):
        return []
    out = run_git(main_repo, "rev-list", f"{checkpoint_sha}..{coord_ref}").stdout.decode("ascii", "replace")
    return [line for line in out.splitlines() if line.strip()]


def _post_checkpoint_mission_paths(
    main_repo: Path,
    mission_slug: str,
    checkpoint_sha: str,
    coord_ref: str,
    *,
    include_gate_matrices: bool = False,
) -> list[str]:
    """Non-status COORD-partition mission paths changed in ``checkpoint_sha..coord_ref``.

    Scoped to ``kitty-specs/<slug>/`` and with the two status byte-sets removed —
    those stay owned by the union / rematerialize path (FR-005). Everything else a
    concurrent coord commit touched (verdict, notes, trace, issue-matrix) is fair
    game for projection.

    WP10 integration fix: a PRIMARY-partition artifact
    (:func:`~mission_runtime.is_primary_artifact_kind` — ``meta.json``, spec/plan/
    tasks, ``lanes.json``, the retrospective) is EXCLUDED. Those live with the
    mission on the PRIMARY surface and are authored by the merge itself on the
    target (the ``mission_number`` bake / ``baseline_merge_commit`` stamp land AFTER
    the transaction-start checkpoint), so the coord ref carries only their STALE
    pre-merge copies. Projecting them forward would clobber the target's freshly
    committed values — the concrete regression this guard closes (the clean-merge
    baseline-validation failure).

    #5697 -- an unclassified path (kind ``None``) means "not a coordination record":
    a path is projected IFF :func:`~specify_cli.coordination.coherence.is_coordination_kind_file`
    says it is one (the single authority), so unclassified working files such as
    ``research/**`` or ``notes/**`` are never carried (they have no preservation path
    and made the squash proof REFUSE on byte-identical content).
    """
    mission_prefix = f"{KITTY_SPECS_DIR}/{mission_slug}/"
    # Guard (FR-013): this list decides which coord commits' files are carried onto
    # the target before the coord branch is torn down, so an unreadable diff must
    # not read as "nothing to project" — ``GitCommandError`` propagates. renames=True
    # keeps the old argv's default rename detection.
    post_checkpoint_changes = git_changed_paths(main_repo, checkpoint_sha, coord_ref, renames=True, pathspecs=(mission_prefix,))

    # Project IFF the path is a coordination record (#5697, the single authority
    # ``is_coordination_kind_file``); EXCLUDE anything the target authors or preserves
    # for itself:
    #   * the two status byte-sets (owned by the union / rematerialize path, FR-005);
    #   * ``meta.json`` — a PRIMARY-partition artifact that
    #     :func:`~mission_runtime.kind_for_mission_file` returns ``None`` for, yet the
    #     merge stamps its ``mission_number`` bake / ``baseline_merge_commit`` on the
    #     TARGET after the checkpoint, so the coord ref holds only a stale copy;
    #     projecting it forward clobbers the target's freshly committed value (the
    #     clean-merge baseline-validation regression);
    #   * every OTHER recognised PRIMARY-partition kind (spec / plan / tasks / lanes /
    #     research / quickstart / contracts / analysis-report / retrospective —
    #     :func:`is_primary_artifact_kind`; quickstart + contracts since #5552);
    #   * the accept-time gate matrices ``issue-matrix.json`` / ``acceptance-matrix.json``
    #     (``ISSUE_MATRIX`` / ``ACCEPTANCE_MATRIX``): although coord-partition, these are
    #     authored on the PRIMARY checkout by ``accept`` (#2404) and have their OWN
    #     squash-merge preservation path (``phase_advance._restore_regressed_gate_artifacts``,
    #     #2804). The general projection must NOT overwrite an already-accepted target
    #     fill with the coord branch's stale finalize-time placeholder.
    # An unclassified kind (``None``) is not a coordination record and is not projected (#5697).
    #
    # #6791 -- the gate-matrix exclusion is WINDOW-SCOPED, not a property of the kind:
    # in the MID-MERGE window above the coord ref can only hold the stale placeholder,
    # but a resumed teardown's late window without a verified landing
    # (``pre_mutation_coord_sha..coord-tip``; a verified resume starts at the persisted
    # post-projection tip, #7491) starts at the PRE-mutation snapshot the merge persisted
    # before it touched anything, so it reaches back to the start of the merge -- it also holds every coordination
    # commit made while the merge ran, not only those made after the landing was
    # verified. A gate matrix in it is therefore newer than the checkpoint but NOT
    # necessarily newer than the target's accept-time fill, so this window lands one
    # only through the evidence guard (:func:`_assert_projection_preserves_evidence`),
    # never blindly. That window passes ``include_gate_matrices=True`` and lands it
    # through :func:`project_late_gate_matrix_commits`; the default keeps this selector's
    # path set byte-identical because its output feeds the reconciliation squash proof.
    excluded_kinds = {MissionArtifactKind.ISSUE_MATRIX, MissionArtifactKind.ACCEPTANCE_MATRIX}
    if include_gate_matrices:
        excluded_kinds = set()
    # ``meta.json`` stays excluded on purpose (load-bearing, #5460): the driver replay runs the
    # registry body base-aware, while the real squash runs the meta driver two-way
    # (``SPEC_KITTY_META_MERGE_TWO_WAY``), so a replayed meta.json would not match the squash bytes.
    status_and_primary_basenames = {_STATUS_EVENTS_FILENAME, _STATUS_FILENAME, "meta.json"}
    paths: list[str] = []
    for changed in post_checkpoint_changes:
        candidate = str(changed)
        if not candidate.startswith(mission_prefix):
            continue
        if Path(candidate).name in status_and_primary_basenames:
            continue
        # ``is_coordination_kind_file`` takes the MISSION-RELATIVE tail; the full
        # ``candidate`` stays the returned form.
        relpath = candidate[len(mission_prefix) :]
        if not is_coordination_kind_file(relpath):
            continue
        if kind_for_mission_file(candidate, mission_slug=mission_slug) in excluded_kinds:
            continue
        paths.append(candidate)
    return paths


_META_JSON_FILENAME = "meta.json"
#: ``meta.json`` keys the consolidation run authors on the TARGET: a topic-branch change to one
#: of them is stale by construction and never counts as an unlanded PRIMARY change (G2).
_TARGET_AUTHORED_META_KEYS: frozenset[str] = frozenset({MISSION_NUMBER_KEY, "baseline_merge_commit", "status_phase", "mission_branch", *COORDINATION_KEYS})


def _topic_changed_meta_keys(before: Mapping[str, object], topic: Mapping[str, object]) -> set[str]:
    """Keys the topic branch changed since the checkpoint, less the target-authored ones."""
    changed = {key for key in before.keys() | topic.keys() if before.get(key) != topic.get(key)}
    return {key for key in changed if key not in _TARGET_AUTHORED_META_KEYS and not key.startswith("merged_")}


def _is_primary_mission_path(candidate: str, mission_slug: str) -> bool:
    """True for a PRIMARY-partition Mission file (``meta.json`` or a primary artifact kind)."""
    if Path(candidate).name == _META_JSON_FILENAME:
        return True
    kind = kind_for_mission_file(candidate, mission_slug=mission_slug)
    return kind is not None and is_primary_artifact_kind(kind)


def _json_mapping_at(main_repo: Path, ref: str, repo_rel_path: str) -> dict[str, object]:
    """The JSON object at ``ref:repo_rel_path``; ``{}`` when absent or not a JSON object."""
    raw = _read_git_blob_bytes(main_repo, ref, repo_rel_path)
    if raw is None:
        return {}
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _meta_change_landed(main_repo: Path, path: str, *, base: str, topic_ref: str, target_ref: str) -> bool:
    """True when every ``meta.json`` key the topic branch changed since *base* holds the topic's value on the target.

    Only keys the topic branch itself changed are compared, so a value the target authored for
    itself (the ``mission_number`` bake, the ``baseline_merge_commit`` stamp, ``merged_*``) is
    never read as an unlanded change, and never overwritten.
    """
    before = _json_mapping_at(main_repo, base, path)
    topic = _json_mapping_at(main_repo, topic_ref, path)
    target = _json_mapping_at(main_repo, target_ref, path)
    return all(topic.get(key) == target.get(key) for key in _topic_changed_meta_keys(before, topic))


def unlanded_topic_primary_paths(
    main_repo: Path,
    mission_slug: str,
    *,
    base: str,
    topic_ref: str,
    target_ref: str,
) -> list[str]:
    """PRIMARY Mission paths the topic branch changed since *base* that the target does not carry (FR-062).

    Pure read (no write, no projection): the coordination teardown of a default Mission (whose
    topic branch is its coordination branch and holds its PRIMARY partition) asks it before
    deleting the branch. A path counts as landed when its bytes on *target_ref* equal those on
    *topic_ref*; ``meta.json`` is compared key by key over the keys the topic changed
    (:func:`_meta_change_landed`). It does NOT widen
    :func:`project_post_checkpoint_commits_to_target`: PRIMARY content reaches the target only
    through the one landing seam, and an unlanded change makes the teardown refuse.
    ``GitCommandError`` propagates (an unreadable diff never reads as "nothing unlanded").
    """
    mission_prefix = f"{KITTY_SPECS_DIR}/{mission_slug}/"
    unlanded: list[str] = []
    for changed in git_changed_paths(main_repo, base, topic_ref, pathspecs=(mission_prefix,)):
        candidate = str(changed)
        if not candidate.startswith(mission_prefix) or not _is_primary_mission_path(candidate, mission_slug):
            continue
        if Path(candidate).name == _META_JSON_FILENAME:
            landed = _meta_change_landed(main_repo, candidate, base=base, topic_ref=topic_ref, target_ref=target_ref)
        else:
            topic_blob: bytes | None = _read_git_blob_bytes(main_repo, topic_ref, candidate)
            target_blob: bytes | None = _read_git_blob_bytes(main_repo, target_ref, candidate)
            landed = topic_blob == target_blob
        if not landed:
            unlanded.append(candidate)
    return unlanded


def project_post_checkpoint_commits_to_target(
    *,
    main_repo: Path,
    mission_slug: str,
    coord_ref: str,
    checkpoint_sha: str,
) -> ProjectionResult:
    """Project every non-status post-checkpoint coord commit onto the target (S-B).

    Closes #4981/#4970/#4973: today only ``status.events.jsonl`` / ``status.json``
    are projected, so a concurrent status-emit / acceptance-verdict commit landing
    on the coord ref during the merge writes files that are dropped when the coord
    branch is torn down. This stages the coord-ref content of every path changed
    in ``checkpoint_sha..coord_ref`` (scoped to ``kitty-specs/<slug>/``, status
    byte-sets excluded) into the target checkout's mission dir.

    Append-only preserved (NFR): content is brought FORWARD only — a path deleted
    at the coord tip is never deleted on the target here (WP08 owns the SHA-scoped
    heal, and range-reverting the log would collide with it). Bounded
    O(#post-checkpoint commits) (NFR-003).
    """
    safe_slug = _validate_mission_slug_path_segment(mission_slug)
    coord_tip = _resolve_ref_sha(main_repo, coord_ref)
    if not coord_tip or not checkpoint_sha:
        return ProjectionResult(coord_tip_sha=coord_tip)

    commits = _post_checkpoint_commit_shas(main_repo, checkpoint_sha, coord_ref)
    if not commits:
        return ProjectionResult(coord_tip_sha=coord_tip)

    changed_paths = _post_checkpoint_mission_paths(main_repo, safe_slug, checkpoint_sha, coord_ref)
    target_feature_dir = placement_seam(main_repo, safe_slug).read_dir(_TARGET_SURFACE_KIND)
    mission_prefix = Path(KITTY_SPECS_DIR) / safe_slug
    projected: list[str] = []
    for repo_rel in changed_paths:
        content = _read_git_blob_bytes(main_repo, coord_ref, repo_rel)
        if content is None:
            continue
        rel_within = Path(repo_rel).relative_to(mission_prefix)
        trusted = _assert_status_path_within_target_surface(
            repo_root=main_repo,
            mission_slug=safe_slug,
            candidate=target_feature_dir / rel_within,
        )
        # WP10 integration fix (never clobber independently-filled target content,
        # #2804): only bring the coord change forward when the target has NOT
        # diverged from the shared checkpoint baseline for this path. If the target
        # working-tree content differs from the checkpoint content, the target was
        # updated on its own (e.g. an ``acceptance-matrix.json`` filled/accepted on
        # the primary surface pre-merge) — overwriting it with the coord ref's stale
        # copy would revert that accepted evidence. A concurrent coord commit the
        # target never touched (the #4981/#4970/#4973 case: target == checkpoint for
        # the path, usually both absent) is still projected.
        checkpoint_content = _read_git_blob_bytes(main_repo, checkpoint_sha, repo_rel)
        target_current = trusted.read_bytes() if trusted.exists() else None
        if target_current != checkpoint_content and target_current is not None:
            continue
        trusted.parent.mkdir(parents=True, exist_ok=True)
        trusted.write_bytes(content)
        projected.append(repo_rel)

    return ProjectionResult(
        projected_paths=tuple(projected),
        projected_commits=tuple(commits),
        coord_tip_sha=coord_tip,
    )


#: The two accept-time evidence documents whose rows carry judgements (#6791).
_GATE_MATRIX_KINDS: frozenset[MissionArtifactKind] = frozenset({MissionArtifactKind.ISSUE_MATRIX, MissionArtifactKind.ACCEPTANCE_MATRIX})


class LateProjectionRefusalKind(StrEnum):
    """Why a late coordination commit cannot be landed (#6791) -- one kind per REMEDY.

    A refusal has to tell the operator what to DO, and the actions differ: restoring a record the
    coordination branch deleted, correcting a coordination copy that would overturn an established
    judgement, landing a record the projection could not carry, moving the events into the copy the
    union stage actually reads (#7198), reconciling a log the canonical union refuses (#7198), and
    writing a target-owned document on the target yourself (#7198) are six different repairs. The single "land the file on the target yourself" instruction
    the refusal used to give cleared none of them (and, for an overturn, would have written the stale
    copy over the verdict).
    """

    COORD_GATE_DOCUMENT_UNREADABLE = "coord-gate-document-unreadable"
    TARGET_GATE_DOCUMENT_UNREADABLE = "target-gate-document-unreadable"
    EVIDENCE_WOULD_BE_LOST = "evidence-would-be-lost"
    DELETION_CANNOT_BE_EXPRESSED = "deletion-cannot-be-expressed"
    RECORD_NOT_LANDED = "record-not-landed"
    # #7198: the status log is proved by EVENT containment, not by a file copy -- the union stage
    # reads the coordination worktree's working tree, so the repair is about THAT copy.
    STATUS_EVENTS_NOT_LANDED = "status-events-not-landed"
    # #7198: a log that does not parse, or two payloads for one event id that differ (the canonical
    # union refuses that pair), is repaired ON THE COORDINATION BRANCH -- not by adding the missing id.
    STATUS_LOG_NOT_RECONCILABLE = "status-log-not-reconcilable"
    # #7198: a non-coordination (primary) artifact is never projected (#5460), so "copy the file"
    # is not the repair either; the target has to author the change.
    NON_COORDINATION_RECORD_NOT_LANDED = "non-coordination-record-not-landed"


class LateProjectionRefused(Exception):
    """A late coordination commit cannot be landed without losing evidence (#6791).

    Raised by :func:`project_late_gate_matrix_commits` and
    :func:`assert_late_window_landed` when the late window cannot be projected
    faithfully. The teardown phase turns it into a ``CoordinationTeardownError`` so the
    coordination branch, worktree and marker are kept for the operator, and picks the
    operator-facing remedy from :attr:`kind`.
    """

    def __init__(self, message: str, *, kind: LateProjectionRefusalKind, paths: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.kind = kind
        #: The repo-relative paths the refusal names, when it names a set of unlanded files (#7300 containment),
        #: so the teardown can name the late commits behind them and print a recovery that runs as printed.
        self.paths = paths


def _terminal_issue_verdicts() -> frozenset[str]:
    """The TERMINAL ``issue-matrix.json`` verdicts, from their ONE domain home.

    Read through :func:`specify_cli.tasks.issue_matrix_approval.terminal_issue_verdicts` rather
    than importing the verdict enum from the CLI command layer, which
    ``specify_cli/consolidation/**`` may not do. That module is the one the
    ``issue_matrix_verdict_terminality`` gate asks (through
    :func:`~specify_cli.tasks.issue_matrix_approval._issue_matrix_approval_blocker`), so this is
    the terminality rule itself, not a copy of it.
    """
    from specify_cli.tasks.issue_matrix_approval import terminal_issue_verdicts

    # Typed local: the cross-module return resolves as ``Any`` under the
    # ``follow_imports = skip`` override this file's ``mypy --strict`` check uses.
    verdicts: frozenset[str] = terminal_issue_verdicts()
    return verdicts


def _terminal_invariant_results() -> frozenset[str]:
    """The terminal negative-invariant results (an actually established judgement)."""
    from specify_cli.acceptance.matrix import TERMINAL_INVARIANT_RESULTS

    return frozenset(TERMINAL_INVARIANT_RESULTS)


#: The section each gate-matrix document keeps its judgements in (#6791).
_JUDGEMENT_SECTIONS: dict[MissionArtifactKind, tuple[str, ...]] = {
    MissionArtifactKind.ISSUE_MATRIX: ("rows",),
    MissionArtifactKind.ACCEPTANCE_MATRIX: ("criteria", "negative_invariants"),
}


class _UnreadableGateDocument(Exception):
    """The bytes are not a gate-matrix document whose judgements can be compared (#6791)."""


def _established_judgements(kind: MissionArtifactKind, content: bytes) -> dict[str, bool]:
    """Map each judgement a gate matrix records to whether it is ESTABLISHED (``True``).

    ``{}`` means a readable document that holds no judgements (an empty matrix). Every shape a
    comparison cannot see through raises :class:`_UnreadableGateDocument` instead -- undecodable or
    invalid JSON, a non-object document, or a document MISSING (or mistyping) the section its
    judgements live in. The caller then REFUSES (fail closed, NFR-002) rather than reading an
    absent section as "no judgements held" and waving the projection through. Both canonical
    writers (``tasks.issue_matrix`` / ``acceptance.matrix``) always emit every section checked
    here, so a document without them was not produced by one and cannot be compared.

    Keys are prefixed with the judgement kind so two documents can never collide.
    """
    try:
        document = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _UnreadableGateDocument("its bytes are not valid JSON") from None
    if not isinstance(document, Mapping):
        raise _UnreadableGateDocument("it is not a JSON object")
    missing = [section for section in _JUDGEMENT_SECTIONS[kind] if section not in document]
    if missing:
        raise _UnreadableGateDocument(f"it has no {' or '.join(missing)} section")
    if kind is MissionArtifactKind.ISSUE_MATRIX:
        rows = document["rows"]
        if not isinstance(rows, Mapping):
            raise _UnreadableGateDocument("its rows section is not an object")
        terminal = _terminal_issue_verdicts()
        return {f"row {issue_ref}": isinstance(entry, Mapping) and entry.get("verdict") in terminal for issue_ref, entry in rows.items()}
    criteria = document["criteria"]
    invariants = document["negative_invariants"]
    if not isinstance(criteria, list):
        raise _UnreadableGateDocument("its criteria section is not a list")
    if not isinstance(invariants, list):
        raise _UnreadableGateDocument("its negative_invariants section is not a list")
    terminal_invariants = _terminal_invariant_results()
    judgements: dict[str, bool] = {}
    for criterion in criteria:
        if not isinstance(criterion, Mapping):
            raise _UnreadableGateDocument("one of its criteria is not an object")
        criterion_id = criterion.get("criterion_id")
        if not isinstance(criterion_id, str) or not criterion_id:
            raise _UnreadableGateDocument("one of its criteria has no criterion_id")
        judgements[f"criterion {criterion_id}"] = criterion.get("pass_fail") == "pass"
    for invariant in invariants:
        if not isinstance(invariant, Mapping):
            raise _UnreadableGateDocument("one of its negative_invariants is not an object")
        invariant_id = invariant.get("invariant_id")
        if not isinstance(invariant_id, str) or not invariant_id:
            raise _UnreadableGateDocument("one of its negative_invariants has no invariant_id")
        judgements[f"invariant {invariant_id}"] = invariant.get("result") in terminal_invariants
    return judgements


def _assert_projection_preserves_evidence(
    kind: MissionArtifactKind,
    repo_rel: str,
    target_content: bytes | None,
    coord_content: bytes,
) -> None:
    """Refuse a gate-matrix projection that would lose or overturn a target judgement.

    The gate-matrix exclusion this window lifts exists to protect accepted evidence, so
    lifting it must not trade one data-loss mode for another: a coordination copy may bring
    a row FORWARD (a new verdict, a newer evidence ref), never drop a row the target holds
    and never turn an established judgement (terminal issue verdict, ``pass`` criterion,
    terminal negative-invariant result) into a non-established one.

    Both sides of that comparison fail CLOSED: a coordination or target document that cannot be
    read as one (see :func:`_established_judgements`) REFUSES, naming the unreadable side, instead
    of being read as "no judgements held" and letting the projection proceed (#6791 review: an
    unreadable TARGET used to PROCEED while an unreadable coord copy refused). The one legitimate
    "no judgements held" is a target that does not have the document at all -- there is nothing
    there to lose.
    """
    try:
        candidate = _established_judgements(kind, coord_content)
    except _UnreadableGateDocument as exc:
        raise LateProjectionRefused(
            f"the coordination branch's {repo_rel} could not be read as a {kind.value} document ({exc}), "
            "so the resume cannot prove that projecting it preserves the judgements the target holds",
            kind=LateProjectionRefusalKind.COORD_GATE_DOCUMENT_UNREADABLE,
        ) from exc
    if target_content is None:
        held: dict[str, bool] = {}
    else:
        try:
            held = _established_judgements(kind, target_content)
        except _UnreadableGateDocument as exc:
            raise LateProjectionRefused(
                f"the target's {repo_rel} could not be read as a {kind.value} document ({exc}), so the resume "
                "cannot prove that projecting the coordination branch's copy preserves the judgements it holds; "
                "nothing was projected",
                kind=LateProjectionRefusalKind.TARGET_GATE_DOCUMENT_UNREADABLE,
            ) from exc
    dropped = sorted(key for key in held if key not in candidate)
    # An OVERTURN is a judgement the copy still records and de-establishes; a key the copy dropped
    # entirely is reported once, as dropped, not twice (#6791 review: the two branches are distinct).
    overturned = sorted(key for key, established in held.items() if key in candidate and established and not candidate[key])
    if not dropped and not overturned:
        return
    detail = "; ".join(
        part
        for part in (
            f"drops {', '.join(dropped[:5])}{f' (and {len(dropped) - 5} more)' if len(dropped) > 5 else ''}" if dropped else "",
            f"overturns {', '.join(overturned[:5])}{f' (and {len(overturned) - 5} more)' if len(overturned) > 5 else ''}" if overturned else "",
        )
        if part
    )
    raise LateProjectionRefused(
        f"projecting the coordination branch's {repo_rel} would lose evidence the target already holds: it {detail}",
        kind=LateProjectionRefusalKind.EVIDENCE_WOULD_BE_LOST,
    )


def project_late_gate_matrix_commits(
    *,
    main_repo: Path,
    mission_slug: str,
    coord_ref: str,
    checkpoint_sha: str,
) -> tuple[Path, ...]:
    """Project the gate-matrix commits that landed in the late window (#6791).

    The late window ``checkpoint_sha..coord_ref`` starts at the coordination tip the merge
    captured. On a ``--resume`` without a verified landing that is the PRE-mutation coordination
    snapshot, so the window reaches back to the START of the merge and holds every coordination
    commit made since then, including the ones the merge itself carried to the target; on a first
    run, and on a resume after a verified landing (#7491), it is the post-projection tip
    (``coord_tip_after_projection``, #6871). A gate matrix there is newer
    than the checkpoint but not necessarily newer
    than the target's accept-time fill -- unlike the mid-merge window the general selector
    excludes them for, where the coord ref can only hold a stale placeholder. That is why
    every matrix in it is proved evidence-preserving here (:func:`_assert_projection_preserves_evidence`)
    rather than trusted by window. Content is brought FORWARD only: a path deleted on the
    coordination branch cannot be expressed by a projection and REFUSES rather than
    resurrecting or silently dropping it.

    Returns the target-checkout paths whose content was brought forward. Raises
    :class:`LateProjectionRefused` when the projection cannot be proven evidence-preserving.
    """
    safe_slug = _validate_mission_slug_path_segment(mission_slug)
    if not checkpoint_sha:
        return ()
    changed_paths = _post_checkpoint_mission_paths(
        main_repo,
        safe_slug,
        checkpoint_sha,
        coord_ref,
        include_gate_matrices=True,
    )
    mission_prefix = Path(KITTY_SPECS_DIR) / safe_slug
    target_feature_dir = placement_seam(main_repo, safe_slug).read_dir(_TARGET_SURFACE_KIND)
    written: list[Path] = []
    for repo_rel in changed_paths:
        kind = kind_for_mission_file(repo_rel, mission_slug=safe_slug)
        if kind not in _GATE_MATRIX_KINDS:
            continue
        coord_content = _read_git_blob_bytes(main_repo, coord_ref, repo_rel)
        trusted = _assert_status_path_within_target_surface(
            repo_root=main_repo,
            mission_slug=safe_slug,
            candidate=target_feature_dir / Path(repo_rel).relative_to(mission_prefix),
        )
        target_content = trusted.read_bytes() if trusted.is_file() else None
        if coord_content is None:
            if target_content is None:
                continue
            raise LateProjectionRefused(
                f"the coordination branch deletes {repo_rel}, and a projection can only bring content forward; the target still holds it",
                kind=LateProjectionRefusalKind.DELETION_CANNOT_BE_EXPRESSED,
            )
        if coord_content == target_content:
            continue
        _assert_projection_preserves_evidence(kind, repo_rel, target_content, coord_content)
        trusted.parent.mkdir(parents=True, exist_ok=True)
        trusted.write_bytes(coord_content)
        written.append(trusted)
    return tuple(written)


def _strict_blob_at(main_repo: Path, ref: str, repo_rel: str) -> bytes | None:
    """Bytes of ``ref:repo_rel``, distinguishing ABSENCE from a failed read (#7198 review).

    :func:`~specify_cli.consolidation.git_probes._read_git_blob_bytes` collapses EVERY nonzero
    ``git show`` into ``None``, so two failed reads compare equal and would read as "landed" -- the
    one thing this assertion must never do. ``kernel.git.blob_at`` answers ``None`` only when the ref
    is readable and does not track the path, and raises
    :class:`~kernel.git.GitCommandError` otherwise; the caller turns that into the "could not be
    read" teardown error instead of a proof.
    """
    return blob_at(main_repo, ref, repo_rel)


def _status_event_ids_missing_from_target(
    *,
    repo_rel: str,
    coord_content: bytes,
    target_content: bytes | None,
    window_versions: Sequence[bytes] = (),
) -> list[str]:
    """Coordination event ids the target's committed ``status.events.jsonl`` does not hold (#7198).

    The union / rematerialize stage is the reason ``status.events.jsonl`` used to be exempt from the
    late-window proof -- but it unions the coordination WORKTREE'S WORKING TREE
    (:func:`_project_status_bookkeeping_to_target` reads ``status_feature_dir``), never the branch's
    commits. A branch-only append is therefore unioned from nothing, and byte equality with the
    target's log is the wrong test for an append-only, id-keyed log: the union's output is a
    SUPERSET, so id containment is the proof and byte equality is its special case.

    Both sides are parsed through the canonical event-log reader, and the pair is put through the
    canonical UNION (:func:`~specify_cli.status.merge_event_log_texts`, the ``specify_cli.status``
    facade's entry to ``merge_event_payloads``) before the ids are compared: the union is what refuses
    one id carrying two different payloads, and asking it here keeps ONE identity rule instead of
    trusting whichever side sorts last. An unparseable or self-conflicting pair REFUSES rather than
    reading as "nothing missing" (fail-closed).

    #7300: *window_versions* are the log as every commit in the window left it. The log is append-only,
    so an event any of them committed must be on the target even when a later commit dropped it -- a
    merge-owned write from a coordination worktree that never saw another checkout's append replaces
    that line, and judging the tip alone would read the dropped event as "nothing to land". Earlier
    versions contribute only their event ids (:func:`_event_ids_in_versions`); the tip alone goes
    through the strict union, so a line repaired or rewritten on the branch as the refusal asks does
    not refuse again on every resume because its old version stays in the window.
    """
    from specify_cli.status import EventLogMergeError, merge_event_log_texts

    stage = "the coordination branch"
    try:
        coord_text = coord_content.decode("utf-8")
        coord_ids = _event_ids_of(merge_event_log_texts(coord_text)) | _event_ids_in_versions(window_versions)
        stage = "the target"
        target_text = (target_content or b"").decode("utf-8")
        landed_ids = _event_ids_of(merge_event_log_texts(target_text))
        stage = "the union of both"
        merge_event_log_texts(coord_text, target_text)
    except (EventLogMergeError, UnicodeDecodeError) as exc:
        raise LateProjectionRefused(
            f"{repo_rel} cannot be reconciled with the target's committed log ({stage}: {exc}); an unreadable or "
            "self-conflicting status log is never proof that a status event landed",
            kind=LateProjectionRefusalKind.STATUS_LOG_NOT_RECONCILABLE,
        ) from exc
    return sorted(coord_ids - landed_ids)


def _window_versions_of(main_repo: Path, base: str, tip: str, repo_rel: str, *, since: str | None = None) -> list[bytes]:
    """``repo_rel`` as each commit in ``base..tip`` that changed it left it (#7300); absent versions are skipped.

    *since*, when given, also excludes everything reachable from it: the versions a commit made before
    this process captured its own claim checkpoint. A ``--resume`` heals a failed attempt's committed
    status strand at its start (``repair_coord_strand``), before that checkpoint, so the strand's
    events are removed legitimately and must not be held against the target; they stay judged at the
    window tip like any other line. Residual (#7935 review, m1): a commit between ``pre_mutation_coord_sha``
    and a resume's own checkpoint is judged at the window tip only, so an event appended and dropped inside
    that span is not seen; that is the price of not refusing the #5572 healed strand.

    A failed ``rev-list`` or blob read raises :class:`~kernel.git.GitCommandError`, never an empty
    list: the caller turns it into the "could not be read" refusal instead of a proof.
    """
    excluded = [f"^{since}"] if since else []
    # ``--full-history``: default history simplification follows only the parent a merge matches, so a
    # side line that appended an event and was merged back with the line dropped would never be listed.
    out = run_git(main_repo, "rev-list", "--full-history", f"{base}..{tip}", *excluded, "--", repo_rel).stdout.decode("ascii", "replace")
    versions = (_strict_blob_at(main_repo, sha.strip(), repo_rel) for sha in out.splitlines() if sha.strip())
    return [version for version in versions if version is not None]


def _event_ids_in_versions(versions: Sequence[bytes]) -> set[str]:
    """The event ids earlier versions of a status log carried, read line by line (#7300).

    Lenient on purpose: an id is what proves an event existed, so a line that does not parse, or one
    whose payload a later commit rewrote, adds no id and never refuses on its own -- the tip's strict
    union judges the log as it stands. Only an id that vanished from the branch is held against the target.

    Earlier versions prove id PRESENCE only, never payload: an event dropped from the branch whose id
    the target holds with a different payload counts as landed here. The tip's strict union, which
    refuses one id carrying two payloads, is what guards the log as it stands.
    """
    ids: set[str] = set()
    for version in versions:
        for line in version.decode("utf-8", "replace").splitlines():
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            if isinstance(payload, dict) and isinstance(payload.get("event_id"), str):
                ids.add(payload["event_id"])
    return ids


def _event_ids_of(canonical_jsonl: str) -> set[str]:
    """The event ids of a log the canonical union already parsed and validated (one object per line)."""
    return {str(json.loads(line)["event_id"]) for line in canonical_jsonl.splitlines() if line.strip()}


#: Sentinel for "this key path is absent from a JSON document".
_MISSING_JSON: object = object()


def _json_value_equals(left: object, right: object) -> bool:
    """Type-strict JSON equality: ``true`` is not ``1``, arrays compare element by element."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_json_value_equals(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_json_value_equals(one, other) for one, other in zip(left, right, strict=True))
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right  # JSON has one number type: 1 and 1.0 are the same value
    return type(left) is type(right) and left == right


def _json_changes(checkpoint_doc: Mapping[str, object], coord_doc: Mapping[str, object], prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], object]]:
    """``(key path, new value | _MISSING_JSON)`` for every key the window CHANGED or REMOVED."""
    changes: list[tuple[tuple[str, ...], object]] = []
    for key, coord_value in coord_doc.items():
        path = (*prefix, key)
        if key not in checkpoint_doc:
            changes.append((path, coord_value))
            continue
        checkpoint_value = checkpoint_doc[key]
        if isinstance(checkpoint_value, dict) and isinstance(coord_value, dict):
            changes.extend(_json_changes(checkpoint_value, coord_value, path))
        elif not _json_value_equals(checkpoint_value, coord_value):
            changes.append((path, coord_value))
    changes.extend(((*prefix, key), _MISSING_JSON) for key in checkpoint_doc if key not in coord_doc)
    return changes


def _json_value_at(document: Mapping[str, object], path: tuple[str, ...]) -> object:
    """The value at *path* in *document*, or :data:`_MISSING_JSON` when any segment is absent."""
    node: object = document
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return _MISSING_JSON
        node = node[key]
    return node


def _json_delta_carried_by(*, checkpoint_content: bytes | None, coord_content: bytes, target_content: bytes | None) -> bool:
    """True when every change the window made to a JSON document is already on the target (#7198).

    The comparison is the CHECKPOINT -> COORDINATION **delta**, not the whole document. A document also
    carries fields nobody changed in the window, and the target legitimately rewrites some of them (the
    mission-number bake, the baseline stamp), so comparing whole documents would refuse runs whose late
    change DID land. Conversely, containment of the coordination document alone would approve every
    REMOVAL -- the target still holding a key the window deleted -- so a removal is checked as absence:

    * an added or changed key must be present on the target with an equal, type-strict value;
    * a key the window removed must be ABSENT from the target;
    * a key nobody touched is not compared at all (it is not a change in this window).

    ``checkpoint_content`` is the window base's blob: ``None`` (the file did not exist at the base) means
    the whole document is the change, so every key must be carried. An unparseable or non-object side is
    never "carried".
    """
    if target_content is None:
        return False
    try:
        coord_document = json.loads(coord_content.decode("utf-8"))
        target_document = json.loads(target_content.decode("utf-8"))
        checkpoint_document = json.loads(checkpoint_content.decode("utf-8")) if checkpoint_content is not None else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(coord_document, dict) or not isinstance(target_document, dict) or not isinstance(checkpoint_document, dict):
        return False
    for path, expected in _json_changes(checkpoint_document, coord_document):
        actual = _json_value_at(target_document, path)
        if expected is _MISSING_JSON:
            if actual is not _MISSING_JSON:
                return False  # the window removed the key; the target still holds it
        elif actual is _MISSING_JSON or not _json_value_equals(expected, actual):
            return False
    return True


def _status_snapshot_is_derived(*, main_repo: Path, target_feature_dir: Path, mission_root: str, target_ref: str, target_content: bytes | None) -> bool:
    """True when the target's committed ``status.json`` IS a materialization of its committed event log (#7198).

    ``status.json`` may be excluded from the late-window proof only while it is DERIVED: the projection
    rematerializes it from the unioned event log, so its own bytes carry no record the log does not. That
    is checkable on the target -- equality with :func:`_rematerialize_status_snapshot` of the target's
    committed log, at the snapshot's own generation and with the Mission identity of the target's
    committed ``meta.json`` -- and it fails closed in the two cases where the snapshot is NOT derived: a
    legacy Mission with no event log (where a ``status.json`` fallback copy IS the record) and a log that
    cannot be read or reduced. A snapshot an earlier version committed (#8025: the transitions-only
    reduction) is derived too.
    """
    if target_content is None:
        return False
    target_log = _strict_blob_at(main_repo, target_ref, f"{mission_root}{_STATUS_EVENTS_FILENAME}")
    if target_log is None:
        return False
    try:
        identity = _committed_mission_identity(main_repo, target_ref, mission_root, target_feature_dir.name)
        if _rematerialize_status_snapshot(target_log, target_feature_dir, existing_snapshot=target_content, identity=identity) == target_content:
            return True
        return _transitions_only_snapshot(target_log, target_feature_dir) == target_content
    except Exception:  # noqa: BLE001 — an unreadable log cannot prove the snapshot redundant (fail-closed)
        return False


def _committed_mission_identity(main_repo: Path, ref: str, mission_root: str, directory_name: str) -> MissionIdentity:
    """The Mission identity ``ref``'s committed ``meta.json`` records (an absent one is the empty identity)."""
    from specify_cli.mission_metadata import mission_identity_from_meta

    blob = _strict_blob_at(main_repo, ref, f"{mission_root}meta.json")
    meta = json.loads(blob.decode("utf-8")) if blob is not None else {}
    if not isinstance(meta, dict):
        raise ValueError("meta.json is not a JSON object")
    return mission_identity_from_meta(meta, directory_name)


def assert_late_window_landed(
    *,
    main_repo: Path,
    mission_slug: str,
    coord_ref: str,
    checkpoint_sha: str,
    target_feature_dir: Path,
    target_ref: str,
    window_dir: str | None = None,
    versions_since: str | None = None,
) -> None:
    """Assert EVERY change of the late window is landed on the target or excluded by a stated rule.

    *versions_since* bounds the per-version status-event rule to commits after this process's own claim
    checkpoint (:func:`_window_versions_of`); the window itself still starts at *checkpoint_sha*.

    *window_dir* names the directory of this Mission to judge on the coordination branch, default
    ``mission_slug``. A bare-slug Mission keeps coordination records under its composed
    ``<slug>-<mid8>`` directory (#5651), so the caller judges that one as well, against the same
    target directory (#7271).

    "Reached the target" means COMMITTED on ``target_ref``: every comparison reads the ref's blob,
    never the target working tree, which can hold uncommitted bytes that die with a reset.

    #6791 proved coordination records; #7198 closes the two exemptions that let everything else be
    approved unproven -- the status byte-sets (the union stage reads the coordination worktree's
    WORKING TREE, not the branch's commits) and every non-coordination path (``meta.json`` and the
    other PRIMARY artifacts). Each changed path in the window now gets exactly one disposition:

    * **landed** -- the coordination bytes equal the target's committed blob (the original proof);
    * **landed by the union** -- ``status.events.jsonl``: every event id committed on the coordination
      branch is present in the target's committed log (:func:`_status_event_ids_missing_from_target`);
    * **excluded as derived** -- ``status.json``: a derived snapshot that the projection rematerializes
      from the unioned event log, so its own bytes carry no record the log does not -- and only while
      the target's committed snapshot really is that materialization
      (:func:`_status_snapshot_is_derived`);
    * **carried by the target's copy** -- a non-coordination JSON document whose CHECKPOINT -> branch
      delta is on the target: an added or changed key present with an equal value, a removed key
      absent (:func:`_json_delta_carried_by`);
    * **refused** -- everything else, plus any deletion the target still holds.

    No disposition is a property of a filename alone: each is a rule with a reason, and a new file kind
    lands in the refusing bucket until a rule names it. That is what makes the guarantee independent of
    the run kind -- a first run and a ``--resume`` reach the same verdict for the same window.

    The window starts at the coordination tip the merge captured: on a ``--resume`` without a
    verified landing the PRE-mutation coordination snapshot, so "the late window" is everything the
    coordination branch changed SINCE THE MERGE BEGAN; on a first run, and on a resume after a
    verified landing (#7491), the post-projection tip (``coord_tip_after_projection``, #6871). A record the window deletes therefore counts here
    too, and an ordinary resume that contains such a deletion refuses where it used to exit 0
    and drop the deletion with the branch.

    Raises:
        LateProjectionRefused: at least one change in the window is neither landed nor excluded.
    """
    safe_slug = _validate_mission_slug_path_segment(window_dir or mission_slug)
    if not checkpoint_sha:
        return
    mission_prefix = f"{KITTY_SPECS_DIR}/{safe_slug}/"
    target_root = f"{target_feature_dir.relative_to(main_repo).as_posix()}/"
    unlanded_events: list[str] = []
    unlanded_records: list[str] = []
    unlanded_primary: list[str] = []
    # renames=False ON PURPOSE (#7198 review): with rename detection the window reports only the
    # DESTINATION of a rename, so the source deletion never reaches the deletion guard below and the
    # target keeps both paths -- a change nobody landed. Rename detection off reports the pair as
    # delete + add, which is what a content projection can actually express.
    changed_paths = [str(changed) for changed in git_changed_paths(main_repo, checkpoint_sha, coord_ref, renames=False, pathspecs=(mission_prefix,))]
    events_rel = f"{mission_prefix}{_STATUS_EVENTS_FILENAME}"
    events_versions = _window_versions_of(main_repo, checkpoint_sha, coord_ref, events_rel, since=versions_since)
    if events_versions and events_rel not in changed_paths:
        # #7300: a commit in the window changed the log and a later one put it back; judge it anyway.
        changed_paths.append(events_rel)
    for repo_rel in changed_paths:
        relpath = repo_rel[len(mission_prefix) :]
        target_rel = (target_feature_dir / relpath).relative_to(main_repo).as_posix()
        coord_content = _strict_blob_at(main_repo, coord_ref, repo_rel)
        target_content = _strict_blob_at(main_repo, target_ref, target_rel)
        is_event_log = repo_rel == events_rel
        if coord_content == target_content and not is_event_log:
            continue
        if coord_content is None:
            # A deletion on the coordination branch that the target still holds: no projection
            # expresses it, and `git checkout <branch> -- <path>` has nothing to check out.
            raise LateProjectionRefused(
                f"the coordination branch deletes {repo_rel}, and a projection can only bring content forward; the target still holds it",
                kind=LateProjectionRefusalKind.DELETION_CANNOT_BE_EXPRESSED,
            )
        # The kind authority answers for the WHOLE mission-relative path, not its basename: a nested
        # ``research/status.json`` is a research artifact, not the Mission's derived status snapshot
        # (#7198 review). R-014: one owner still decides what kind a mission file is.
        kind = kind_for_mission_file(repo_rel, mission_slug=safe_slug)
        is_status_state = kind is MissionArtifactKind.STATUS_STATE
        if is_status_state and relpath == _STATUS_EVENTS_FILENAME:
            missing = _status_event_ids_missing_from_target(
                repo_rel=repo_rel, coord_content=coord_content, target_content=target_content, window_versions=events_versions
            )
            if missing:
                unlanded_events.append(f"{repo_rel} (event {', '.join(missing[:20])})")
            continue
        if is_status_state and relpath == _STATUS_FILENAME:
            if _status_snapshot_is_derived(
                main_repo=main_repo,
                target_feature_dir=target_feature_dir,
                mission_root=target_root,
                target_ref=target_ref,
                target_content=target_content,
            ):
                # Derived: the target's committed snapshot IS a materialization of its committed event log,
                # so the coordination copy's bytes carry no record the proved log does not.
                continue
            # Otherwise the snapshot is NOT derived (no event log, or an unreadable one) and its own
            # bytes are a record -- judged by the document rule below, never exempted on filename alone.
        elif is_coordination_kind_file(relpath):
            unlanded_records.append(repo_rel)
            continue
        checkpoint_content = _strict_blob_at(main_repo, checkpoint_sha, repo_rel)
        if _json_delta_carried_by(checkpoint_content=checkpoint_content, coord_content=coord_content, target_content=target_content):
            continue
        unlanded_primary.append(repo_rel)
    _raise_unlanded_late_window(
        status_events=unlanded_events,
        records=unlanded_records,
        primary=unlanded_primary,
    )


def _raise_unlanded_late_window(*, status_events: list[str], records: list[str], primary: list[str]) -> None:
    """Refuse on the first non-empty disposition bucket, naming every path of that class (#7198).

    One bucket per REFUSAL KIND, because each kind carries its own remedy (#6791): the status events
    are repairable where the union stage reads them, a coordination record by landing it on the target,
    a primary artifact only by writing it on the target yourself. Aggregating per bucket means one
    refusal names everything of that class instead of stopping at the first path.
    """
    if status_events:
        shown = ", ".join(status_events[:20]) + (f" (and {len(status_events) - 20} more)" if len(status_events) > 20 else "")
        raise LateProjectionRefused(
            f"{len(status_events)} status event log(s) the coordination branch changed after the merge captured the coordination tip "
            f"still hold event(s) the target's committed log does not: {shown}",
            kind=LateProjectionRefusalKind.STATUS_EVENTS_NOT_LANDED,
            paths=tuple(status_events),
        )
    if records:
        shown = ", ".join(records[:20]) + (f" (and {len(records) - 20} more)" if len(records) > 20 else "")
        raise LateProjectionRefused(
            f"{len(records)} coordination record(s) the coordination branch changed after the merge captured the coordination tip "
            f"are not landed on the target: {shown}",
            kind=LateProjectionRefusalKind.RECORD_NOT_LANDED,
            paths=tuple(records),
        )
    if primary:
        shown = ", ".join(primary[:20]) + (f" (and {len(primary) - 20} more)" if len(primary) > 20 else "")
        raise LateProjectionRefused(
            f"{len(primary)} record(s) the coordination branch changed after the merge captured the coordination tip are not landed "
            f"on the target, and a projection cannot carry them because the target authors its own copy: {shown}",
            kind=LateProjectionRefusalKind.NON_COORDINATION_RECORD_NOT_LANDED,
            paths=tuple(primary),
        )


class ProjectedPathReason(StrEnum):
    """Why one projected bookkeeping path did not land on the target (#5867).

    Only :attr:`PROBE_FAILED` can clear on a re-run (when its cause was transient); every other
    reason repeats until the operator changes the target or the coordination branch.
    """

    COORDINATION_BLOB_MISSING = "coordination_blob_missing"
    """The coordination branch has no blob at the path (deleted or renamed there)."""
    CONTENT_DIFFERS = "content_differs"
    """The target left the path alone since the checkpoint, yet its bytes differ from the coordination copy."""
    NO_MERGE_DRIVER = "no_merge_driver"
    """Both sides changed the path and it has no registered merge driver to reconcile them."""
    MERGE_DRIVER_MISMATCH = "merge_driver_mismatch"
    """Both sides changed the path and the landed blob is not what its merge driver produces."""
    MERGE_DRIVER_FAILED = "merge_driver_failed"
    """Both sides changed the path and its merge driver refused to reconcile them (or could not be resolved)."""
    PROBE_FAILED = "probe_failed"
    """A git probe failed (or a blob of the replay could not be read), so the proof could not be evaluated."""


def _projected_path_content_matches(
    *,
    main_repo: Path,
    coord_ref: str,
    target_ref: str,
    checkpoint_sha: str,
    pre_squash_target_ref: str,
    repo_rel: str,
) -> ProjectedPathReason | None:
    """Single-path proof body for :func:`unlanded_projected_paths` (#5038, #5867).

    Returns ``None`` when the path landed, else the :class:`ProjectedPathReason` it did not.
    Two verdicts, chosen by whether the TARGET diverged from the shared
    checkpoint baseline for this path (``ours != base``):

    * **Not diverged** (``ours == base``): the target never touched this path
      after the checkpoint, so the original byte-equality proof still applies
      verbatim -- PASS iff ``target_bytes == coord_bytes`` (FR-004 / INV-NO-
      REGRESSION; never weakened by this rewrite).
    * **Diverged**: both sides independently edited the path from the shared
      baseline, and a legitimate squash reconciles that overlap through the
      path's registered ``.gitattributes`` merge driver (the SAME driver git
      invoked during the real squash) -- PASS iff the landed target blob
      byte-equals the driver's own replayed output (FR-001), REFUSE otherwise
      (FR-002) or when the probe cannot be evaluated at all -- no registered
      driver, a missing blob, or a driver error (FR-003 / INV-FLOOR-2, never
      silently PASS).
    """
    # Explicit annotations pin the concrete `bytes | None` return of
    # `_read_git_blob_bytes` for this narrow-file `mypy --strict` check: the
    # `specify_cli.*` follow_imports=skip override (pyproject.toml) otherwise
    # resolves a cross-module import's return type as `Any`.
    coord_bytes: bytes | None = _read_git_blob_bytes(main_repo, coord_ref, repo_rel)
    if coord_bytes is None:
        return ProjectedPathReason.COORDINATION_BLOB_MISSING
    target_bytes: bytes | None = _read_git_blob_bytes(main_repo, target_ref, repo_rel)
    base_bytes: bytes | None = _read_git_blob_bytes(main_repo, checkpoint_sha, repo_rel)
    pre_squash_target_bytes: bytes | None = _read_git_blob_bytes(main_repo, pre_squash_target_ref, repo_rel)
    if pre_squash_target_bytes == base_bytes:
        return None if target_bytes == coord_bytes else ProjectedPathReason.CONTENT_DIFFERS
    try:
        expected_bytes = driver_replay_expected_bytes(
            main_repo,
            repo_rel,
            base_ref=checkpoint_sha,
            ours_ref=pre_squash_target_ref,
            theirs_ref=coord_ref,
        )
    except MergeDriverNotRegisteredError:
        return ProjectedPathReason.NO_MERGE_DRIVER
    except MergeDriverFailedError:
        return ProjectedPathReason.MERGE_DRIVER_FAILED
    except GitProbeError:
        return ProjectedPathReason.PROBE_FAILED
    # Typed local: the probe's return is ``Any`` under ``follow_imports = skip``.
    matches: bool = target_bytes == expected_bytes
    return None if matches else ProjectedPathReason.MERGE_DRIVER_MISMATCH


def unlanded_projected_paths(
    *,
    main_repo: Path,
    coord_ref: str,
    target_ref: str,
    projected_paths: tuple[str, ...],
    checkpoint_sha: str,
    pre_squash_target_ref: str,
) -> list[tuple[str, ProjectedPathReason]]:
    """Squash content proof (WP06 handoff, driver-replay attribution — #5038), per path (#5867).

    WP06's reconciliation gate drops content reachability for squash
    (``verify_reachability=False``) because a squash merge preserves neither
    lane-tip SHAs nor per-lane patch-ids, and an aggregate mission→target tree
    comparison additionally diverges on legitimate post-merge bookkeeping. This
    proves — SCOPED to the projected paths — that each one legitimately landed
    on ``target_ref``: verbatim byte-equality with ``coord_ref`` when the target
    never diverged from the shared ``checkpoint_sha`` baseline for that path
    (the original, unweakened proof — FR-004), or driver-replay attribution
    against ``pre_squash_target_ref`` (the target's tip BEFORE the squash
    landed) when it did (see :func:`_projected_path_content_matches`). A
    diverged path with no registered driver, a missing blob, or a driver error
    REFUSEs fail-closed rather than passing vacuously (FR-003).

    Returns every path that did not land, in *projected_paths* order, with its reason;
    empty when all landed (vacuously for an empty set).
    """
    unlanded: list[tuple[str, ProjectedPathReason]] = []
    for repo_rel in projected_paths:
        reason = _projected_path_content_matches(
            main_repo=main_repo,
            coord_ref=coord_ref,
            target_ref=target_ref,
            checkpoint_sha=checkpoint_sha,
            pre_squash_target_ref=pre_squash_target_ref,
            repo_rel=repo_rel,
        )
        if reason is not None:
            unlanded.append((repo_rel, reason))
    return unlanded


__all__ = [
    "AliasFiles",
    "AliasFileNotPreserved",
    "AliasFoldRefusal",
    "AliasStatusEventsNotPreserved",
    "assert_alias_events_preserved",
    "assert_alias_files_preserved",
    "coordination_alias_files",
    "remove_alias_files",
    "_validate_mission_slug_path_segment",
    "_target_bookkeeping_status_paths",
    "_read_optional_bytes",
    "_restore_optional_bytes",
    "_assert_status_path_within_target_surface",
    "_assert_status_surface_path_is_trusted",
    "_assert_status_surface_file_path_is_trusted",
    "_target_branch_still_at_baseline",
    "_project_status_bookkeeping_to_target",
    "ProjectionResult",
    "LateProjectionRefused",
    "LateProjectionRefusalKind",
    "assert_late_window_landed",
    "project_late_gate_matrix_commits",
    "project_post_checkpoint_commits_to_target",
    "ProjectedPathReason",
    "unlanded_projected_paths",
]
