"""The other-Mission status check of the reconciliation gate (#7930, after #7887).

A landing writes only its own Mission's status. Another Mission's ``status.json`` and
``status.events.jsonl`` are that Mission's archive, so a landing window that changes one FAILs
with ``OTHER_MISSION_STATUS_CHANGED`` (rendered by
:func:`~specify_cli.consolidation.reconciliation_rendering._describe_other_mission_status`),
even when an approved lane authored the bytes, which is how #7887's rewrite passed blob
attribution. Another Mission's other files are not judged here: since the operator decision
of 2026-12-10 (R-7) the claim refuses a change to them outside the authorised scope, before any
mutation (:mod:`~specify_cli.consolidation.cross_mission_scope`). Inherited history (#6771 ``--dependency-ref``, #7560 pre-Mission history) is not
this Mission's change.

:class:`~specify_cli.consolidation.reconciliation_verifier.MergeOutcomeVerifier` runs it in
``verify`` and in the ``--dry-run`` forecast (#7244 parity).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from specify_cli.consolidation.git_probes import GitProbeError, blob_id_at, changed_paths_between, path_state_at
from specify_cli.consolidation.reconciliation_claim_types import ApprovedWpCommitSet
from specify_cli.consolidation.reconciliation_kernel import _is_bookkeeping

#: The two status files a Mission directory holds; another Mission's copy is never a landing's to change.
_STATUS_FILENAMES = frozenset({"status.json", "status.events.jsonl"})


@dataclass(frozen=True)
class OtherMissionStatusChange:
    """One ``OTHER_MISSION_STATUS_CHANGED`` finding with what its recovery needs (#7887 G4).

    ``path`` is the other Mission's status file. ``target_has_path`` says whether the target
    held it before this landing (its pre-run tip), so the recovery restores it from the target
    (``git checkout``) or removes it (``git rm``). ``carriers`` are the approved code lanes whose
    own final state changes the path, as ``(lane id, work package ids)``: such a change comes back
    with the lane on every re-run, so it is undone on the lane and the work package is reviewed
    again. With no carrier the change sits on the Mission branch itself. ``mission_slug`` and
    ``target`` (the target branch, ``None`` when the caller does not know it) make the printed
    commands run as printed.
    """

    path: str
    target_has_path: bool
    carriers: tuple[tuple[str, tuple[str, ...]], ...] = ()
    mission_slug: str | None = None
    target: str | None = None
    #: The Mission branch, when the caller read it (``lanes.json``); ``None`` lets the recovery name it from the slug.
    mission_branch: str | None = None


def _path_at(repo_root: Path, rev: str, path: str) -> bool:
    """Whether *path* exists at commit *rev* (raises :class:`GitProbeError` on a git error other than absence)."""
    return path_state_at(repo_root, rev, path) is not None


def _claim_carriers(path: str, claim: ApprovedWpCommitSet) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The approved code lanes whose own final state changes *path*: its authored blob (``path_contributions``) or a deletion."""
    blob_lanes = {contribution.lane_id for contribution in claim.path_contributions.get(path, ())}
    return tuple(
        (content.lane_id, content.wp_ids)
        for content in claim.approved_lane_content
        if content.lane_id in blob_lanes or (path in content.final_state and content.final_state[path] is None)
    )


def _changes(repo_root: Path, paths: Sequence[str], claim: ApprovedWpCommitSet, target: str | None) -> list[OtherMissionStatusChange]:
    """One :class:`OtherMissionStatusChange` per path, judged against the claim's window base (the target's pre-run tip)."""
    base = str(claim.excluded_window_base)
    return [OtherMissionStatusChange(path, _path_at(repo_root, base, path), _claim_carriers(path, claim), claim.mission_slug, target) for path in paths]


def _is_status_file(path: str) -> bool:
    """Whether repo-relative *path* is ``kitty-specs/<dir>/status.json`` or ``.../status.events.jsonl``."""
    parts = PurePosixPath(path).parts
    return len(parts) == 3 and parts[2] in _STATUS_FILENAMES


def _inherited_deletion(path: str, claim: ApprovedWpCommitSet) -> bool:
    """True when *path*'s final deletion is inherited history: a declared dependency's (#6771) or pre-Mission (#7560)."""
    return path in claim.external_dependency_deletions or path in claim.pre_mission_deletions


def _inherited_blob(path: str, blob: str, claim: ApprovedWpCommitSet) -> bool:
    """True when ``(path, blob)`` is inherited history's final content: a declared dependency's (#6771) or pre-Mission (#7560)."""
    return (path, blob) in claim.external_dependency_blobs or (path, blob) in claim.pre_mission_blobs


def _judged(claim: ApprovedWpCommitSet) -> bool:
    """Only a production claim with a Mission and a window base is judged (the other axes refuse a missing base)."""
    return claim.enforce_closed_world and claim.mission_slug is not None and claim.excluded_window_base is not None


def _is_other_mission_status_change(
    repo_root: Path,
    status: str,
    path: str,
    content_ref: str,
    claim: ApprovedWpCommitSet,
    own_dir_names: frozenset[str] | None,
) -> bool:
    """Whether one changed *path* is another Mission's status file this Mission must not change.

    * Only ``kitty-specs/<dir>/status.json`` and ``.../status.events.jsonl`` are judged.
    * ``<dir>`` is this Mission's own when it is one of its directory names
      (:func:`~specify_cli.lanes.consolidation.own_mission_dir_names`) or when the claim's
      bookkeeping predicate owns the path: that predicate reads the coordination
      ``<slug>-<mid8>`` alias from the claim's ``planning_prefix``, so the answer never depends
      on a ``meta.json`` on disk.
    * An inherited final blob or deletion is exempt, as on the squash axis.
    """
    from specify_cli.lanes.consolidation import is_other_mission_path

    if not _is_status_file(path) or not is_other_mission_path(path, own_dir_names) or _is_bookkeeping(path, claim.mission_slug, claim.planning_prefix):
        return False
    if status.startswith("D"):
        return not _inherited_deletion(path, claim)
    if not (claim.pre_mission_blobs or claim.external_dependency_blobs):
        return True
    return not _inherited_blob(path, blob_id_at(repo_root, content_ref, path), claim)


_PROBE_REFUSAL = "a git probe failed while checking the landing for another Mission's status files: "


def _other_mission_status_in(repo_root: Path, claim: ApprovedWpCommitSet, diff_revs: tuple[str, ...], content_ref: str) -> tuple[list[str], str | None]:
    """``(paths, refusal)`` over the diff *diff_revs*, whose landed content is at *content_ref*; a probe error refuses."""
    from specify_cli.lanes.consolidation import own_mission_dir_names

    own_dir_names = own_mission_dir_names(repo_root, claim.mission_slug)
    try:
        changed = changed_paths_between(repo_root, *diff_revs)
        paths = {path for status, path in changed if _is_other_mission_status_change(repo_root, status, path, content_ref, claim, own_dir_names)}
    except GitProbeError as exc:
        return [], f"{_PROBE_REFUSAL}{exc}"
    return sorted(paths), None


def _with_recovery(
    repo_root: Path, found: tuple[list[str], str | None], claim: ApprovedWpCommitSet, target: str | None
) -> tuple[list[OtherMissionStatusChange], str | None]:
    """Turn ``(paths, refusal)`` into ``(changes, refusal)``: each path with what its recovery needs; a probe error refuses."""
    paths, refusal = found
    if refusal is not None or not paths:
        return [], refusal
    try:
        return _changes(repo_root, paths, claim, target), None
    except GitProbeError as exc:
        return [], f"{_PROBE_REFUSAL}{exc}"


def other_mission_status_divergence(repo_root: Path, target_ref: str, claim: ApprovedWpCommitSet) -> tuple[list[OtherMissionStatusChange], str | None]:
    """``(changes, refusal)``: ANOTHER Mission's status files the landing window ``excluded_window_base..target`` changed."""
    if not _judged(claim):
        return [], None
    found = _other_mission_status_in(repo_root, claim, (f"{claim.excluded_window_base}..{target_ref}",), target_ref)
    return _with_recovery(repo_root, found, claim, target_ref)


def forecast_other_mission_status(
    repo_root: Path,
    landing_refs: Sequence[str],
    claim: ApprovedWpCommitSet,
    squashed_tree: str | None,
    *,
    target: str | None = None,
) -> tuple[list[OtherMissionStatusChange], str | None]:
    """The check as the ``--dry-run`` forecast sees the landing (#7244 parity).

    A squash judges the staged squash tree against the window base; otherwise each landing ref's
    own changes since it forked (``base...ref``), so target-side commits it lacks never read as
    its changes.

    Under ``merge`` / ``rebase`` this is conservative: it judges each landing ref on its own, so
    a ref that changes another Mission's status file which a later ref restores is forecast as a
    refusal, although the net landing ``excluded_window_base..target`` (what the gate judges)
    would pass. A forecast refusal can therefore be stricter than the real run.
    """
    if not _judged(claim):
        return [], None
    window_base = str(claim.excluded_window_base)
    if squashed_tree is not None:
        return _with_recovery(repo_root, _other_mission_status_in(repo_root, claim, (window_base, squashed_tree), squashed_tree), claim, target)
    paths: set[str] = set()
    for ref in landing_refs:
        found, refuse = _other_mission_status_in(repo_root, claim, (f"{window_base}...{ref}",), ref)
        if refuse is not None:
            return [], refuse
        paths.update(found)
    return _with_recovery(repo_root, (sorted(paths), None), claim, target)


def other_mission_status_changes_by_carrier(
    repo_root: Path,
    mission_slug: str,
    planning_prefix: str | None,
    target_tip: str,
    *,
    mission_tip: str | None,
    lane_tips: Mapping[str, str],
    lane_wp_ids: Mapping[str, tuple[str, ...]],
    target: str | None = None,
    mission_branch: str | None = None,
) -> list[OtherMissionStatusChange]:
    """:func:`_other_mission_status_changes_on_refs` with each path's carriers, for the claim-free refusal (#7887 G4).

    A path a lane tip changes is carried by that lane (``lane_wp_ids`` names its work packages);
    a path only the Mission branch changes has no carrier. Raises
    :class:`~specify_cli.consolidation.git_probes.GitProbeError` on any git error.
    """
    refs = [*([mission_tip] if mission_tip else []), *lane_tips.values()]
    paths = _other_mission_status_changes_on_refs(repo_root, mission_slug, planning_prefix, target_tip, refs)
    changes: list[OtherMissionStatusChange] = []
    for path in paths:
        carriers = tuple(
            (lane_id, lane_wp_ids.get(lane_id, ()))
            for lane_id, tip in lane_tips.items()
            if path in _other_mission_status_changes_on_refs(repo_root, mission_slug, planning_prefix, target_tip, [tip])
        )
        changes.append(OtherMissionStatusChange(path, _path_at(repo_root, target_tip, path), carriers, mission_slug, target, mission_branch))
    return changes


def _other_mission_status_changes_on_refs(
    repo_root: Path,
    mission_slug: str,
    planning_prefix: str | None,
    target_tip: str,
    refs: Sequence[str],
) -> list[str]:
    """Another Mission's status files that *refs* change since each forked from *target_tip*.

    The claim-free form of the check, for a path with no reconciliation gate behind it
    (``orchestrator-api consolidate-mission``, which refuses on it before its first mutation).
    Each ref is judged by its own changes since it forked (``target...ref``), so another Mission
    advancing on the target never counts. With no claim there are no inherited-history
    exemptions: a stacked Mission refuses here and lands with ``spec-kitty consolidate``.
    Raises :class:`~specify_cli.consolidation.git_probes.GitProbeError` on any git error.
    """
    from specify_cli.lanes.consolidation import is_other_mission_path, own_mission_dir_names

    own_dir_names = own_mission_dir_names(repo_root, mission_slug)
    paths: set[str] = set()
    for ref in refs:
        for _status, path in changed_paths_between(repo_root, f"{target_tip}...{ref}"):
            if _is_status_file(path) and is_other_mission_path(path, own_dir_names) and not _is_bookkeeping(path, mission_slug, planning_prefix):
                paths.add(path)
    return sorted(paths)


__all__ = [
    "OtherMissionStatusChange",
    "forecast_other_mission_status",
    "other_mission_status_changes_by_carrier",
    "other_mission_status_divergence",
]
