"""Mission-creation errors, the result type and the bootstrap commit-skip set.

Moved verbatim from ``mission_creation.py`` (#5634). ``mission_creation`` re-exports
every name defined here. A call to a name tests patch on ``mission_creation``, or to a
function another ``mission_creation*`` module owns, goes through a lazy in-function
``from specify_cli.core import mission_creation as _mc`` import (never at module scope).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from specify_cli.core.owned_mission import OwnedCreateRoot
from specify_cli.git.commit_helpers import (
    ProtectedBranchRefused,
    SafeCommitDestinationNotFound,
    SafeCommitHeadMismatch,
)


_BOOTSTRAP_META_COMMIT_SKIPS = (
    ProtectedBranchRefused,
    SafeCommitDestinationNotFound,
    SafeCommitHeadMismatch,
)


class MissionCreationError(RuntimeError):
    """Raised when mission creation fails.

    Carries an optional structured ``error_code`` (``None`` on the base class:
    a generic, unclassified creation failure) so JSON/scripted callers can
    consume a typed failure reason instead of pattern-matching the message
    prose (#3861).
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"

    error_code: str | None = None


class MissionAlreadyExistsError(MissionCreationError):
    """A live same-key prior mission already exists (#4033 / #3861).

    The typed already-exists-vs-failed signal on the mission-creation
    surface: raised by the idempotency guard (a live prior mission shares
    the base slug and mission type) and by the scaffold commit's genuine
    empty-changeset refusal (byte-identical scaffold already committed --
    the same duplicate-mission signature). ``error_code`` is the stable
    identifier consumed by the orchestrator-api ``specify`` verb.
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"

    error_code = "MISSION_ALREADY_EXISTS"


@dataclass(frozen=True, slots=True)
class TargetReplacement:
    """The IC-13 guard replaced an implicit target that was another Mission's branch (S7 #7282)."""

    #: The checked-out branch the create would otherwise have targeted.
    replaced_branch: str
    #: The directory name of the Mission that records *replaced_branch*.
    owning_mission: str
    #: The target the create chose instead.
    target_branch: str
    remedy: str = "Pass --target-branch <branch> to choose the target."

    def notice(self) -> str:
        """The one-line operator notice."""
        return (
            f"The checked-out branch {self.replaced_branch} is Mission {self.owning_mission}'s branch, "
            f"so this Mission targets {self.target_branch} instead. {self.remedy}"
        )

    def to_json(self) -> dict[str, str]:
        """The ``target_replacement`` object of the ``--json`` payload."""
        return {
            "replaced_branch": self.replaced_branch,
            "owning_mission": self.owning_mission,
            "target_branch": self.target_branch,
            "remedy": self.remedy,
        }


@dataclass(slots=True)
class MissionCreationResult:
    """Structured result from ``create_mission_core()``."""

    feature_dir: Path
    mission_slug: str
    mission_number: int | None  # None for pre-merge missions (FR-044)
    meta: dict[str, Any]
    target_branch: str
    current_branch: str
    created_files: list[Path] = field(default_factory=list)
    uncommitted_files: list[Path] = field(default_factory=list)
    origin_binding_attempted: bool = False
    origin_binding_succeeded: bool = False
    origin_binding_error: str | None = None
    # Coordination-branch outcome (WP03 / issue #1348).  ``coordination_branch``
    # is the canonical per-mission ref ``kitty/mission-<slug>-<mid8>`` parented
    # off ``target_branch``; ``coordination_branch_created`` distinguishes a
    # freshly-minted branch from an idempotent reuse on re-run.
    coordination_branch: str | None = None
    coordination_branch_created: bool = False
    # Public result field keeps origin/main's name (``owned_checkout``) so every
    # consumer of the result shape reads one attribute; it now carries the
    # validated owned-create fact rather than a bare path (G5).
    owned_checkout: OwnedCreateRoot | None = None
    canonical_repo_root: Path | None = None
    #: S7 #7282 IC-13: set when the create replaced an implicit target that was
    #: another Mission's branch (``None`` otherwise).
    target_replacement: TargetReplacement | None = None


# Report the façade as home, as before #5634 (tracebacks, repr, pickling). Set
# after the class body: ``@dataclass`` resolves string annotations through
# ``sys.modules[cls.__module__]``, and the façade is not registered yet when
# this module is imported on its own.
MissionCreationResult.__module__ = "specify_cli.core.mission_creation"
TargetReplacement.__module__ = "specify_cli.core.mission_creation"


class ProtectedMintRefusedError(MissionCreationError):
    """The protected-target mint refused before any git write (#5704).

    Raised for every :func:`decide_protected_mint` refusal (target with no
    commit, dirty write checkout, mission branch already exists). Nothing this
    create wrote is committed yet, so the failure-atomic rollback treats it as
    disposable and removes the untracked scaffold: the retry after the operator
    fixes the cause must not meet an orphan scaffold. ``error_code`` stays
    ``None`` (``MISSION_CREATE_FAILED``) unless a subclass names one.
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"


class CoordCreateEventsCommitError(MissionCreationError):
    """The creation-events commit onto the coordination branch did not land (#7494).

    Typically a repository pre-commit hook that aborts the commit, or a git
    lock. Nothing of this create is committed on the coordination branch, so
    the remedy is to fix the cause and run the create again; the failure-atomic
    rollback removes the scaffold once it has deleted the branch the scaffold's
    ``meta.json`` names.
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"


class ScaffoldCommitFailedError(RuntimeError):
    """The create's scaffold commit onto the target did not land (#7494).

    A plain ``RuntimeError`` to every handler (the CLI renders it exactly as
    before); the type only lets the failure-atomic rollback recognise a commit
    that never landed, e.g. one an aborting pre-commit hook refused.
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"


class MissionBranchExistsError(ProtectedMintRefusedError):
    """Raised when the deterministically-composed mission branch already exists.

    #5100 FR-007 (WP08): a protected-target ``single_branch`` mission mints
    ``kitty/mission-<slug>-<mid8>`` and refuses outright rather than reusing
    or recreating a same-named branch -- an existing branch under that exact
    name could hold unrelated content (a stale branch from a prior, deleted
    mission whose mid8 happened to collide, or an operator's own local
    branch), and silently checking it out would corrupt the mission's history.
    """

    # Report the façade as home, as before #5634 (tracebacks, repr, pickling).
    __module__ = "specify_cli.core.mission_creation"

    error_code: str = "MISSION_BRANCH_EXISTS"


class WriteCheckoutSwitchOccupiedError(ProtectedMintRefusedError):
    """A switch of the write checkout refused: another WP is ``in_progress`` there (#5676).

    The same rule ``implement`` refuses with (``WRITE_CHECKOUT_OCCUPIED``). Raised before
    any git write; the failure-atomic create treats it as disposable.
    """

    # Report the façade as home, as the sibling creation errors do (#5634).
    __module__ = "specify_cli.core.mission_creation"

    error_code: str = "WRITE_CHECKOUT_OCCUPIED"


class WriteCheckoutSwitchDirtyError(ProtectedMintRefusedError):
    """A switch of the write checkout refused: it has uncommitted operator work (#5676)."""

    # Report the façade as home, as the sibling creation errors do (#5634).
    __module__ = "specify_cli.core.mission_creation"

    error_code: str = "WRITE_CHECKOUT_DIRTY"


class LanesProtectedTargetError(MissionCreationError):
    """A ``lanes`` create on a protected target, refused before any write (#7632).

    A ``lanes`` Mission mints neither a Mission branch nor a coordination branch, so
    every bookkeeping write would land on the target, which the protected-branch guard
    refuses. Create refuses the shape up front instead (operator ruling 2026-11-13, ADR
    ``2026-11-06-3`` Amendment 2026-11-13); it never mints a branch for it.
    """

    # Report the façade as home, as the sibling creation errors do (#5634).
    __module__ = "specify_cli.core.mission_creation"

    error_code: str = "LANES_PROTECTED_TARGET_REFUSED"

    def __init__(self, target_branch: str) -> None:
        super().__init__(
            f"Cannot create a lanes Mission on protected target branch {target_branch!r}: a lanes "
            "Mission has no Mission or coordination branch, so every status write would land on "
            f"{target_branch!r}, which this project protects. Pass --target-branch naming an "
            "unprotected branch, or pass --topology lanes_with_coord to record status on a "
            "coordination branch."
        )
        self.target_branch = target_branch


class TargetBranchMissingError(MissionCreationError):
    """An explicit-topology create whose target branch does not exist locally (#7979).

    Refused before any write (ADR 2026-11-06-3 Amendment 2026-12-03): the implied switch to the
    target never creates a branch, so a mistyped ``--target-branch`` cannot mint one silently.
    When a remote-tracking copy exists, the message names the ``git branch`` that creates it.
    """

    error_code: str = "TARGET_BRANCH_MISSING"

    def __init__(self, target_branch: str, *, remote_copy: str | None = None) -> None:
        self.target_branch = target_branch
        self.remote_copy = remote_copy
        remedy = (
            f"Create it from the remote copy with `git branch {target_branch} {remote_copy}`, then retry."
            if remote_copy
            else "Check the name, or create the branch first, then retry."
        )
        super().__init__(f"{self.error_code}: the target branch {target_branch!r} does not exist in this repository; nothing was written. {remedy}")


class TargetCheckedOutElsewhereError(MissionCreationError):
    """An explicit-topology create whose target is checked out in another worktree (#7979).

    git allows a branch in one worktree at a time, so the write checkout cannot switch to it.
    Refused before any write (ADR 2026-11-06-3 Amendment 2026-12-03).
    """

    error_code: str = "TARGET_CHECKED_OUT_ELSEWHERE"

    def __init__(self, target_branch: str, holder: Path) -> None:
        self.target_branch = target_branch
        self.holder = holder
        super().__init__(
            f"{self.error_code}: the target branch {target_branch!r} is checked out in another worktree ({holder}); "
            "nothing was written. Run the create from that worktree, or switch it to another branch, then retry."
        )
