"""A landing changes another Mission's files only inside its authorised scope (R-7, isolation option A).

Operator decision 2026-12-10 (isolation option A, pending Architect ratification): refuse unauthorised
modification of another Mission's work, using ``owned_files`` where appropriate as the current
implementation's representation of authorised modification scope -- not as the architectural
definition of ownership.

* **The one predicate** is :meth:`AuthorizedScope.authorizes`. Today a scope is the ``owned_files``
  globs of the approved work packages whose work a ref carries, matched by the one owned-file
  matcher (:func:`~specify_cli.ownership.matching.matches_owned`). A later ownership model replaces
  :func:`authorized_scope` and this class; no caller changes.
* **What is judged:** a file under ``kitty-specs/<dir>/`` where ``<dir>`` is not this Mission's own
  (:func:`~specify_cli.lanes.consolidation.is_other_mission_path`, the claim's own bookkeeping
  excepted). Another Mission's ``status.json`` / ``status.events.jsonl`` are left to
  ``OTHER_MISSION_STATUS_CHANGED`` (#7930): no declaration authorises a change to them.
* **Which refs:** the Mission branch, by its changes since it forked from the target, against the
  scope of every approved work package (it carries the planning lane and, on a resume, merged
  lanes); each code lane, by its changes since it forked from the Mission branch, against the scope
  of its own approved work packages and those of the lanes it depends on.
* **Inherited history** (#6771 ``--dependency-ref``, #7560 pre-Mission history) is not this
  Mission's change, as on the other squash axes; a claim-free caller passes none.

The claim builder refuses on it before the first mutation, so ``--dry-run`` forecasts it too;
``orchestrator-api consolidate-mission`` refuses on it before its first merge.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from specify_cli.core.commit_recipe import safe_commit_recipe
from specify_cli.core.git_remedies import restore_recipe
from specify_cli.consolidation.git_probes import GitProbeError, blob_id_at, changed_paths_between
from specify_cli.consolidation.reconciliation_kernel import _is_bookkeeping
from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.ownership.matching import matches_owned, owned_patterns

#: The refusal code, shared by ``spec-kitty consolidate`` (a claim refusal) and
#: ``orchestrator-api consolidate-mission`` (``data.preflight_error_code``).
OTHER_MISSION_CHANGE_UNAUTHORIZED = "OTHER_MISSION_CHANGE_UNAUTHORIZED"

#: Another Mission's status pair: judged by ``OTHER_MISSION_STATUS_CHANGED`` (#7930), never authorisable.
_STATUS_FILENAMES = frozenset({"status.json", "status.events.jsonl"})


@dataclass(frozen=True)
class AuthorizedScope:
    """Where a ref may change another Mission's files. Replace this, not its callers, for a new ownership model."""

    patterns: tuple[str, ...] = ()

    def authorizes(self, path: str) -> bool:
        """Whether a change to repo-relative *path* is inside the authorised scope."""
        inside: bool = matches_owned(path, self.patterns)
        return inside


def authorized_scope(ownership: Mapping[str, Sequence[str]], wp_ids: Iterable[str]) -> AuthorizedScope:
    """The scope the declared ``owned_files`` of *wp_ids* authorise; an unresolved work package authorises nothing."""
    patterns: list[str] = []
    for wp_id in sorted(set(wp_ids)):
        patterns.extend(owned_patterns(ownership.get(wp_id, ())))
    return AuthorizedScope(tuple(dict.fromkeys(patterns)))


@dataclass(frozen=True)
class Carrier:
    """One ref a landing brings in, judged by its own changes since it forked from *base* (``base...ref``)."""

    ref: str
    base: str
    label: str
    wp_ids: tuple[str, ...]
    scope: AuthorizedScope
    lane_id: str | None = None
    #: The branch the undo is committed to (the lane's, or the Mission branch).
    branch: str | None = None


@dataclass(frozen=True)
class InheritedHistory:
    """Final content and deletions a landing carries that are not this Mission's change (#6771, #7560)."""

    blobs: frozenset[tuple[str, str]] = frozenset()
    deletions: frozenset[str] = frozenset()


@dataclass(frozen=True)
class UnauthorizedChange:
    """One change to another Mission's file outside the scope of the ref that carries it."""

    carrier: Carrier
    path: str
    #: Where *carrier* forked from its base: the content the change is undone to.
    fork_point: str


@dataclass(frozen=True)
class _Judge:
    repo_root: Path
    mission_slug: str
    planning_prefix: str | None
    own_dir_names: frozenset[str] | None
    inherited: InheritedHistory = field(default_factory=InheritedHistory)

    def is_judged(self, path: str) -> bool:
        from specify_cli.lanes.consolidation import is_other_mission_path

        if PurePosixPath(path).name in _STATUS_FILENAMES and len(PurePosixPath(path).parts) == 3:
            return False
        return is_other_mission_path(path, self.own_dir_names) and not _is_bookkeeping(path, self.mission_slug, self.planning_prefix)

    def inherited_change(self, status: str, path: str, ref: str) -> bool:
        if status.startswith("D"):
            return path in self.inherited.deletions
        if not self.inherited.blobs:
            return False
        return (path, blob_id_at(self.repo_root, ref, path)) in self.inherited.blobs


def unauthorized_changes(
    repo_root: Path,
    mission_slug: str,
    planning_prefix: str | None,
    carriers: Sequence[Carrier],
    inherited: InheritedHistory | None = None,
) -> list[UnauthorizedChange]:
    """Every change a carrier makes to another Mission's files outside its scope. Raises :class:`GitProbeError`."""
    from specify_cli.consolidation.wp_evidence import _merge_base
    from specify_cli.lanes.consolidation import own_mission_dir_names

    judge = _Judge(repo_root, mission_slug, planning_prefix, own_mission_dir_names(repo_root, mission_slug), inherited or InheritedHistory())
    found: list[UnauthorizedChange] = []
    for carrier in carriers:
        paths = [
            path
            for status, path in changed_paths_between(repo_root, f"{carrier.base}...{carrier.ref}")
            if judge.is_judged(path)
            and not carrier.scope.authorizes(path)
            and not judge.inherited_change(status, path, carrier.ref)
            and not _carried_from_authorising_lane(repo_root, carrier, carriers, status, path)
        ]
        if paths:
            fork_point = _merge_base(repo_root, carrier.base, carrier.ref)
            found.extend(UnauthorizedChange(carrier, path, fork_point) for path in sorted(paths))
    return found


def _carried_from_authorising_lane(repo_root: Path, carrier: Carrier, carriers: Sequence[Carrier], status: str, path: str) -> bool:
    """Whether a lane's change to *path* is the content of another lane whose approved work declares it.

    ``implement --incorporate <lane>`` (#7755) merges a sibling lane without a ``depends_on_lanes``
    entry, so the sibling's declared change sits in this lane's ``base...ref`` range. Attribution is
    by content identity, as on the squash blob axis: the path's final blob (or absence) must equal
    the sibling's. An edit of this lane's own differs in content and stays refused. The Mission
    branch is never attributed this way: it is judged against the union of every approved scope.
    """
    if carrier.lane_id is None:
        return False
    for other in carriers:
        if other is carrier or other.lane_id is None or not other.scope.authorizes(path):
            continue
        # Only a sibling that itself changed the path carries it (a probe error propagates: fail closed).
        other_status = {p: st for st, p in changed_paths_between(repo_root, f"{other.base}...{other.ref}")}.get(path)
        if other_status is None:
            continue
        if status.startswith("D"):
            if other_status.startswith("D"):
                return True
        elif not other_status.startswith("D") and blob_id_at(repo_root, other.ref, path) == blob_id_at(repo_root, carrier.ref, path):
            return True
    return False


def _lane_closure(lanes_manifest: LanesManifest, lane: ExecutionLane) -> list[ExecutionLane]:
    """*lane* and every lane it depends on, transitively (a lane is cut from its dependency lanes' work)."""
    by_id = {candidate.lane_id: candidate for candidate in lanes_manifest.lanes}
    seen: dict[str, ExecutionLane] = {}
    pending = [lane]
    while pending:
        current = pending.pop()
        if current.lane_id in seen:
            continue
        seen[current.lane_id] = current
        pending.extend(by_id[dep] for dep in current.depends_on_lanes if dep in by_id)
    return list(seen.values())


def landing_carriers(
    lanes_manifest: LanesManifest,
    approved_wp_ids: Iterable[str],
    ownership: Mapping[str, Sequence[str]],
    *,
    target_tip: str,
    mission_tip: str | None,
    lane_tips: Mapping[str, str],
) -> list[Carrier]:
    """The refs a landing brings in: the Mission branch (from *target_tip*) and each lane in *lane_tips* (from the Mission branch).

    *lane_tips* maps a lane's created branch to its validated tip; a lane not in it is not judged
    (a fully-canceled lane does not land). Without a *mission_tip*, lanes fork from *target_tip*.
    """
    from specify_cli.lanes.compute import is_planning_lane, lane_created_branch

    approved = frozenset(approved_wp_ids)
    carriers: list[Carrier] = []
    if mission_tip:
        carriers.append(
            Carrier(
                ref=mission_tip,
                base=target_tip,
                label=f"the Mission branch {lanes_manifest.mission_branch}",
                wp_ids=tuple(sorted(approved)),
                scope=authorized_scope(ownership, approved),
                branch=lanes_manifest.mission_branch,
            )
        )
    lane_base = mission_tip or target_tip
    for lane in lanes_manifest.lanes:
        if is_planning_lane(lane):
            continue
        branch = lane_created_branch(lanes_manifest, lane.lane_id)
        tip = lane_tips.get(branch)
        if not tip:
            continue
        in_scope = [wp for member in _lane_closure(lanes_manifest, lane) for wp in member.wp_ids if wp in approved]
        own = tuple(wp for wp in lane.wp_ids if wp in approved)
        carriers.append(
            Carrier(
                ref=tip,
                base=lane_base,
                label=f"lane {lane.lane_id} (branch {branch})",
                wp_ids=own,
                scope=authorized_scope(ownership, in_scope),
                lane_id=lane.lane_id,
                branch=branch,
            )
        )
    return carriers


def _wp_list(wp_ids: Sequence[str]) -> str:
    return ", ".join(wp_ids) if wp_ids else "no approved work package"


def refusal_text(changes: Sequence[UnauthorizedChange], mission_slug: str, *, rerun: str | None = None) -> str:
    """The refusal: one line per change, then one recovery block per carrier, then the re-run (*rerun*, default ``consolidate``)."""
    lines = [
        f"{OTHER_MISSION_CHANGE_UNAUTHORIZED}: {change.carrier.label} changes '{change.path}', a file of another Mission, "
        f"outside the owned_files of {_wp_list(change.carrier.wp_ids)}; a landing changes another Mission's files only where "
        "its work packages declare them."
        for change in changes
    ]
    by_carrier: dict[Carrier, list[UnauthorizedChange]] = {}
    for change in changes:
        by_carrier.setdefault(change.carrier, []).append(change)
    for carrier, entries in by_carrier.items():
        lines.extend(_recovery(carrier, entries, mission_slug))
    lines.extend(
        (
            "Then re-run:",
            rerun or f"spec-kitty consolidate --mission {mission_slug}",
            "Either route needs the new approval: a declaration added or a change undone after the approval is not reviewed until then",
        )
    )
    return "\n".join(lines)


def _recovery(carrier: Carrier, entries: Sequence[UnauthorizedChange], mission_slug: str) -> list[str]:
    """Both routes for one carrier: undo and re-review (commands that run as printed), or declare and re-review."""
    restore = restore_recipe([entry.path for entry in entries], source=entries[0].fork_point)
    commit = safe_commit_recipe([entry.path for entry in entries], "Undo the change to another Mission's files", carrier.branch)
    lines = [f"Recovery for {carrier.label}, either:"]
    if carrier.lane_id and len(carrier.wp_ids) == 1:
        wp = carrier.wp_ids[0]
        lines += [
            f"(a) Undo the change on the lane and have {wp} reviewed again:",
            f"spec-kitty agent tasks move-task {wp} --to planned --review-feedback-file <file> --mission {mission_slug}",
            f"spec-kitty agent action implement {wp} --mission {mission_slug} --agent <agent>",
            "In the lane checkout that command names, run:",
            restore,
            commit,
            f"spec-kitty agent tasks move-task {wp} --to for_review --mission {mission_slug}",
            f"An independent reviewer reviews {wp} and approves it again.",
        ]
    else:
        where = f"the checkout of lane {carrier.lane_id}" if carrier.lane_id else f"the checkout that holds {carrier.label.removeprefix('the Mission branch ')}"
        lines += [
            f"(a) Undo the change in {where}:",
            restore,
            commit,
            f"then have the work package that made it ({_wp_list(carrier.wp_ids)}) reviewed again.",
        ]
    paths = " ".join(f"'{entry.path}'" for entry in entries)
    who = carrier.wp_ids[0] if carrier.lane_id and len(carrier.wp_ids) == 1 else "the work package that makes it"
    lines.append(
        f"(b) If the change is intended, keep it but run the same review route as (a) without the undo: send {who} back with "
        f"the move-task --to planned line, declare {paths} in its owned_files while it is open, hand it back and have it "
        "approved again by an independent reviewer, so the review range shows the change. Declaring the path without a new "
        "approval is not a review, although this check does not yet detect it (#8056)."
    )
    return lines


def approved_wp_ids(work_packages: Mapping[str, Any], excluded_canceled_wp_ids: Iterable[str]) -> list[str]:
    """The approved (or done), non-canceled work packages of the reduced snapshot: the ones whose scope counts."""
    from specify_cli.consolidation.wp_evidence import _approved_wp_ids

    found: list[str] = _approved_wp_ids(work_packages, frozenset(excluded_canceled_wp_ids))
    return found


def landing_refusal(
    repo_root: Path,
    feature_dir: Path,
    lanes_manifest: LanesManifest,
    work_packages: Mapping[str, Any],
    excluded_canceled_wp_ids: Iterable[str],
    *,
    planning_prefix: str | None,
    target_tip: str,
    mission_tip: str | None,
    lane_tips: Mapping[str, str],
    inherited: InheritedHistory | None = None,
    rerun: str | None = None,
) -> str | None:
    """The one entry: the refusal text when the landing changes another Mission's files outside scope, else ``None``.

    A git probe that fails refuses too (fail closed).
    """
    from specify_cli.consolidation.wp_evidence import read_wp_ownership

    approved = approved_wp_ids(work_packages, excluded_canceled_wp_ids)
    ownership, _unresolved, _tasks_dir = read_wp_ownership(repo_root, lanes_manifest.mission_slug, feature_dir, approved)
    carriers = landing_carriers(lanes_manifest, approved, ownership, target_tip=target_tip, mission_tip=mission_tip, lane_tips=lane_tips)
    try:
        changes = unauthorized_changes(repo_root, lanes_manifest.mission_slug, planning_prefix, carriers, inherited)
    except GitProbeError as exc:
        return f"{OTHER_MISSION_CHANGE_UNAUTHORIZED}: the landing could not be checked for changes to another Mission's files ({exc}); nothing was merged."
    return refusal_text(changes, lanes_manifest.mission_slug, rerun=rerun) if changes else None


__all__ = [
    "OTHER_MISSION_CHANGE_UNAUTHORIZED",
    "InheritedHistory",
    "landing_refusal",
]
