"""Prompt generation for ``spec-kitty next``.

Independent from ``workflow.py``.  Generates prompt text for each action type,
writes it to a temp file, and returns ``(prompt_text, prompt_file_path)``.

WP11 addition: ``_workflow_for``
-----------------------------------------
Slice F WP11 adds a workflow lookup helper. This satisfies the NFR-001
byte-stability contract: missions without ``workflow_id`` in
``meta.json`` always get the ``software-dev-default`` workflow (permanent
default per NEW-2 resolution).
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mission_runtime import OwnedCheckout
    from runtime.next._internal_runtime.workflow_schema import WorkflowSequence
    from specify_cli.status.wp_metadata import WPMetadata
    from specify_cli.workspace.context import ResolvedWorkspace

from pydantic import ValidationError
from mission_runtime import ActionContextError, OwnedRefusalCode
from runtime.next._tmp_namespace import prompt_tmp_dir, write_prompt_file
from specify_cli.core.commit_recipe import implementation_commit_step
from specify_cli.core.subtask_recipe import mark_status_recipe
from specify_cli.review.antipattern_checklist import render_wp_review_antipattern_checklist
from specify_cli.review.context_block import describe_gap, render_review_context
from specify_cli.review.context_inputs import review_context_inputs
from specify_cli.review.wp_range import RangeStatus
from specify_cli.status import FrontmatterError, read_authored_wp_frontmatter
from specify_cli.workspace.context import MISSION_BRANCH_CHECKOUT_KIND, resolve_workspace_for_wp


_DEFAULT_MISSION_TYPE = "software-dev"


# ---------------------------------------------------------------------------
# Workflow lookup (Slice F WP11, FR-013 / NFR-001)
# ---------------------------------------------------------------------------


def _workflow_for(mission_dir_str: str) -> WorkflowSequence:
    """Return the ``WorkflowSequence`` for *mission_dir_str*.

    Routes through ``runtime_bridge_engine.resolve_workflow_for_mission`` (the
    FR-013 sole home of the ``_internal_runtime`` engine/planner private
    surface) so the resolver logic is co-located with the DAG-based runtime
    engine and not duplicated. Project-authored workflow files are mutable,
    so this helper intentionally performs a fresh load.
    """
    from runtime.next.runtime_bridge_engine import resolve_workflow_for_mission

    return resolve_workflow_for_mission(Path(mission_dir_str))


def build_prompt(
    action: str,
    feature_dir: Path,
    mission_slug: str,
    wp_id: str | None,
    agent: str,
    repo_root: Path,
    mission_type: str,
    *,
    owned: OwnedCheckout | None = None,
) -> tuple[str, Path]:
    """Build a prompt for the given action.

    Returns ``(prompt_text, prompt_file_path)``.

    For planning actions (specify, plan, tasks, research, accept) the prompt is
    the command template with a mission context header prepended.

    For implement/review actions the prompt includes workspace paths, isolation
    rules, WP content, and completion instructions.

    ``owned`` (owned-checkout-lifecycle-authority WP12, FR-008/FR-009/FR-010):
    when set, the WP file, workspace, governance, mission-type context and the
    prompt's own temp file all come from the owned checkout the fact validated,
    never from the repository root checkout ``repo_root`` names; on the lane-less
    owned arm, a review whose base cannot be proven raises ``ActionContextError``
    carrying ``OWNED_REVIEW_BASE_UNAVAILABLE``.
    """
    governance_root = owned.owned_root if owned is not None else repo_root
    if action in ("implement", "review") and wp_id:
        prompt_text = _build_wp_prompt(
            action,
            mission_slug,
            wp_id,
            agent,
            repo_root,
            mission_type,
            owned=owned,
        )
    else:
        prompt_text = _build_template_prompt(
            action,
            feature_dir,
            mission_slug,
            agent,
            governance_root,
            mission_type,
        )

    prompt_file = _write_to_temp(
        action,
        wp_id,
        prompt_text,
        agent=agent,
        mission_slug=mission_slug,
        repo_root=governance_root,
    )
    return prompt_text, prompt_file


def build_decision_prompt(
    question: str,
    options: list[str] | None,
    decision_id: str,
    mission_slug: str,
    agent: str,
    repo_root: Path,
) -> tuple[str, Path]:
    """Build a prompt for a decision_required response.

    Returns ``(prompt_text, prompt_file_path)``.
    """
    lines: list[str] = [
        "=" * 80,
        "DECISION REQUIRED",
        "=" * 80,
        "",
        f"Mission: {mission_slug}",
        f"Agent: {agent}",
        f"Decision ID: {decision_id}",
        "",
        f"Question: {question}",
        "",
    ]

    if options:
        lines.append("Options:")
        for i, opt in enumerate(options, 1):
            lines.append(f"  {i}. {opt}")
        lines.append("")

    lines.append("To answer:")
    lines.append(f'  spec-kitty next --agent {agent} --mission {mission_slug} --answer "<your answer>" --decision-id "{decision_id}"')

    prompt_text = "\n".join(lines)
    prompt_file = _write_to_temp(
        "decision",
        None,
        prompt_text,
        agent=agent,
        mission_slug=mission_slug,
        repo_root=repo_root,
    )
    return prompt_text, prompt_file


def _build_template_prompt(
    action: str,
    feature_dir: Path,
    mission_slug: str,
    agent: str,
    repo_root: Path,
    mission_type: str,
) -> str:
    """Build a step prompt from the Mission's recorded definition, and from nothing else (FR-003)."""
    from runtime.next.mission_definition import (  # noqa: PLC0415 -- lazy: only this path reads the recorded definition
        MissionDefinitionNotFoundError,
        frozen_definition,
        render_step_prompt,
    )

    definition = frozen_definition(feature_dir)
    step = definition.step(action) if definition is not None else None
    if definition is None or step is None:
        raise MissionDefinitionNotFoundError(
            f"Mission {mission_slug!r} ({mission_type}) has no recorded definition declaring step {action!r}; no prompt is resolved from anywhere else."
        )
    sections = [_mission_context_header(mission_slug, feature_dir, agent)]
    governance = _governance_context(repo_root, action=action)
    if governance is not None:
        sections.append(governance)
    sections.append(render_step_prompt(definition, step))
    return "\n\n".join(sections)


def _build_wp_prompt(
    action: str,
    mission_slug: str,
    wp_id: str,
    agent: str,
    repo_root: Path,
    mission_type: str,
    *,
    owned: OwnedCheckout | None = None,
) -> str:
    """Build prompt for implement or review actions with WP context."""
    governance_root = owned.owned_root if owned is not None else repo_root
    wp_file, wp_meta, wp_content = read_wp_task(_task_board_dir(repo_root, mission_slug, owned) / "tasks", wp_id, mission_slug)

    workspace = resolve_workspace_for_wp(repo_root, mission_slug, wp_id, owned=owned)
    workspace_path = workspace.worktree_path
    subtask_ids = [str(item) for item in wp_meta.subtasks if isinstance(item, str)]

    lines: list[str] = []
    lines.extend(_workspace_header_lines(action, wp_id, agent, mission_slug, mission_type, workspace, owned))
    governance = _governance_context(governance_root, action=action)
    if governance is not None:
        lines.append(governance)
    lines.append("Authority references: project glossary `docs/context/`; architecture ADRs `docs/adr/`.")
    lines.append("")
    lines.extend(_isolation_rule_lines(wp_id, action))

    # Working directory
    lines.append("WORKING DIRECTORY:")
    lines.append(f"  cd {workspace_path}")
    if owned is not None:
        lines.append("  # Work for this WP happens in the owned checkout")
    elif workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
        lines.append(f"  # Planning-artifact work for this WP is committed on {workspace.planning_branch_label}, in this checkout")
    elif not workspace.lane_id:
        lines.append("  # Planning-artifact work for this WP happens in the repository root")
    lines.append("")

    if action == "review":
        lines.extend(_review_command_lines(repo_root, mission_slug, wp_id, wp_meta, workspace, owned, mission_type=mission_type))

    # WP content
    lines.append("=" * 78)
    lines.append("  WORK PACKAGE PROMPT BEGINS")
    lines.append("=" * 78)
    lines.append("")
    lines.append(wp_content)
    lines.append("")
    lines.append("=" * 78)
    lines.append("  WORK PACKAGE PROMPT ENDS")
    lines.append("=" * 78)
    lines.append("")

    lines.extend(_completion_lines(action, wp_id, mission_slug, subtask_ids, owned, workspace))
    return "\n".join(lines)


def _workspace_header_lines(
    action: str,
    wp_id: str,
    agent: str,
    mission_slug: str,
    mission_type: str,
    workspace: ResolvedWorkspace,
    owned: OwnedCheckout | None,
) -> list[str]:
    """The banner plus the agent / mission / workspace identification block."""
    lines = [
        "=" * 80,
        f"{action.upper()}: {wp_id}",
        "=" * 80,
        "",
        f"Agent: {agent}",
        f"Mission: {mission_slug}",
        f"Mission Type: {mission_type}",
        f"Workspace: {workspace.worktree_path}",
    ]
    if workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
        lines.append(f"Workspace branch: {workspace.planning_branch_label}")
    if workspace.lane_id:
        shared = ", ".join(workspace.lane_wp_ids or [wp_id])
        lines.append(f"Workspace contract: lane {workspace.lane_id} shared by {shared}")
    elif owned is not None:
        lines.append("Workspace contract: owned checkout")
    else:
        lines.append("Workspace contract: repository root planning workspace")
    lines.append("")
    return lines


def _isolation_rule_lines(wp_id: str, action: str) -> list[str]:
    """The WORK PACKAGE ISOLATION RULES box."""
    return [
        "=" * 78,
        "  CRITICAL: WORK PACKAGE ISOLATION RULES",
        "=" * 78,
        f"  YOU ARE {'IMPLEMENTING' if action == 'implement' else 'REVIEWING'}: {wp_id}",
        "",
        "  DO:",
        f"    - Only modify status of {wp_id}",
        "    - Ignore git commits and status changes from other agents",
        "",
        "  DO NOT:",
        f"    - Change status of any WP other than {wp_id}",
        "    - React to or investigate other WPs' status changes",
        "=" * 78,
        "",
    ]


def _review_base_unavailable(wp_id: str, why: str) -> ActionContextError:
    """The typed refusal for an owned review whose scoped range cannot be determined (US3-AS5)."""
    return ActionContextError(
        OwnedRefusalCode.OWNED_REVIEW_BASE_UNAVAILABLE.value,
        f"cannot build a scoped review diff for {wp_id} in the owned checkout: {why}",
    )


def _review_command_lines(
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    wp_meta: WPMetadata,
    workspace: ResolvedWorkspace,
    owned: OwnedCheckout | None,
    *,
    mission_type: str = _DEFAULT_MISSION_TYPE,
) -> list[str]:
    """The review-context block plus the anti-pattern checklist (review action only).

    One range authority on every topology: :func:`resolve_wp_review_range` gives the work
    package's range from its window open to its ``for_review`` submission, scoped to its
    ``owned_files``, and :func:`render_review_context` prints it with the cited requirements. A
    range that cannot be determined is printed as a notice and the review proceeds (FR-013). The
    lane-less owned arm (an owned checkout with no lane id, i.e. owned ``single_branch``) alone
    refuses with ``OWNED_REVIEW_BASE_UNAVAILABLE`` when its scoped range is unavailable or the
    work package declares no ``owned_files`` (operator rulings Q7 and Q9, the arm origin/main
    refused on): it never prints an unscoped whole-checkout diff (FR-010). An owned lane arm
    renders the block, its unavailable notice or unscoped line included, and proceeds.
    """
    owned_files = list(wp_meta.owned_files or [])
    refuses = owned is not None and not workspace.lane_id
    if refuses and not owned_files:
        raise _review_base_unavailable(wp_id, "the work package declares no owned_files")
    review_range, cited = review_context_inputs(
        repo_root,
        mission_slug,
        wp_id,
        owned_files=owned_files,
        requirement_refs=list(wp_meta.requirement_refs or []),
        mission_type=mission_type,
        owned=owned,
    )
    if refuses and review_range.status is RangeStatus.UNAVAILABLE:
        raise _review_base_unavailable(wp_id, f"the review range is unavailable: {describe_gap(review_range.gap)}")
    branch = owned.write_branch if owned is not None else workspace.branch_name
    lines: list[str] = render_review_context(review_range, cited, branch=branch)
    lines.append("")
    lines.append(render_wp_review_antipattern_checklist())
    lines.append("")
    return lines


_RUN_AS_WRITTEN_LINE = (
    "  Run these commands as written (fill in only the <placeholders>) with the `spec-kitty` CLI that produced this prompt; no --help lookup is needed."
)


def _self_commit_branch(workspace: ResolvedWorkspace | None, owned: OwnedCheckout | None) -> str | None:
    """The write branch when ``move-task --to for_review`` will not commit this WP's work itself, else ``None``.

    Mirrors the no-auto-commit arm of ``_mt_commit_lane_deliverables``
    (``tasks_move_task.py``): a WP whose workspace is a shared checkout (the
    repository root checkout, or a default Mission's Mission-branch checkout,
    #7860: :attr:`ResolvedWorkspace.is_shared_checkout`) and that has a write
    branch. There the for_review gate refuses a WP with no implementation
    commit since claim. A lane worktree and an owned checkout are
    auto-committed; a WP with no write branch has no such gate.
    """
    if owned is not None or workspace is None or not workspace.is_shared_checkout:
        return None
    branch: str | None = workspace.branch_name
    return branch


def _completion_lines(
    action: str,
    wp_id: str,
    mission_slug: str,
    subtask_ids: list[str],
    owned: OwnedCheckout | None = None,
    workspace: ResolvedWorkspace | None = None,
) -> list[str]:
    """The WHEN DONE completion-command block.

    An owned mission's completion commands carry ``--owned-checkout <P>``: that
    is the supported owned lifecycle path, and a bare command would resolve the
    repository root checkout instead.

    An agent driven by ``spec-kitty next`` reads this block, not the claim
    output, so it carries the whole hand-off runbook (#7510): the commit step
    where ``move-task`` will not commit for the agent, and one line saying the
    commands need no ``--help`` lookup.
    """
    # Project the validated fact only where it becomes command text; no bare
    # owned root crosses into the shared renderer (owned-authority gate G5).
    suffix = f" --owned-checkout {shlex.quote(str(owned.owned_root))}" if owned is not None else ""
    lines = ["WHEN DONE:", _RUN_AS_WRITTEN_LINE]
    if action == "implement":
        commit_branch = _self_commit_branch(workspace, owned)
        if commit_branch is not None:
            # Same step, same wording, as the claim output's "After implementation, run".
            lines.append("  " + implementation_commit_step(wp_id, commit_branch))
        if subtask_ids:
            # Subtask ids are mission-scoped, so the recipe must name the work
            # package or `mark-status` refuses it when WPs reuse `T001..` (#7108).
            lines.append("  " + mark_status_recipe(subtask_ids, wp_id=wp_id, mission_slug=mission_slug) + suffix)
        else:
            lines.append("  No subtask completion command is needed; this work package declares no subtasks.")
        lines.append(f'  spec-kitty agent tasks move-task {wp_id} --to for_review --mission {mission_slug}{suffix} --note "Ready for review"')
    else:
        lines.append(f'  APPROVE: spec-kitty agent tasks move-task {wp_id} --to approved --mission {mission_slug}{suffix} --note "Review passed"')
        lines.append("           approved means review-passed; merge will later record done")
        lines.append(f"  REJECT:  spec-kitty agent tasks move-task {wp_id} --to planned --review-feedback-file <feedback-file> --mission {mission_slug}{suffix}")
    return lines


def _task_board_dir(repo_root: Path, mission_slug: str, owned: OwnedCheckout | None) -> Path:
    """Where the WP task files live: the fact's mission directory when owned.

    The WP task board is a PRIMARY-partition artifact, which for an owned
    mission is the owned checkout itself, so the owned arm reads the fact
    directly and consults no resolver.
    """
    if owned is not None:
        return owned.mission_dir
    from mission_runtime import MissionArtifactKind, mission_context_for

    return mission_context_for(repo_root, mission_slug).artifact(MissionArtifactKind.WORK_PACKAGE_TASK).read_dir


def _mission_context_header(mission_slug: str, feature_dir: Path, agent: str) -> str:
    """Build a mission context header for template prompts."""
    lines = [
        "=" * 80,
        f"Mission: {mission_slug}",
        f"Agent: {agent}",
        f"Mission directory: {feature_dir}",
        "=" * 80,
    ]
    return "\n".join(lines)


def _governance_context(repo_root: Path, action: str | None = None) -> str | None:
    """The governance section of a prompt: the established provider's answer, or none.

    An established provider's answer, or its stated unavailability, is the
    governance; nothing local is consulted in its place, and with no provider
    established the prompt carries no governance section (ADR-0007).
    """
    from specify_cli.core.agent_config import load_agent_config  # noqa: PLC0415
    from specify_cli.core.governance_provider import consult, render  # noqa: PLC0415

    # The project's own configuration must be readable before work is handed on,
    # whoever provides governance: a corrupt config.yaml blocks the step loudly.
    load_agent_config(repo_root)
    section: str | None = render(consult(repo_root, mission_type=None, action=action))
    return section


def read_wp_task(tasks_dir: Path, wp_id: str, mission_slug: str) -> tuple[Path, WPMetadata, str]:
    """Load the exact WP file, authored metadata, and body from its task surface."""
    expected_file = tasks_dir / f"{wp_id}.md"
    recovery = (
        f"Restore or regenerate the primary task for {wp_id} at {expected_file} "
        f"(or a titled {wp_id} file under {tasks_dir}), then rerun `spec-kitty next --mission {mission_slug}`. "
        f"If {wp_id} was removed on purpose, move it to canceled instead: "
        f"`spec-kitty agent tasks move-task {wp_id} --to canceled --mission {mission_slug}`."
    )
    if not tasks_dir.is_dir():
        raise FileNotFoundError(f"Canonical WORK_PACKAGE_TASK directory for {wp_id} is missing at {tasks_dir}; expected {expected_file}. {recovery}")

    wp_file = next(
        (path for path in sorted(tasks_dir.glob("WP*.md")) if path.stem == wp_id or path.stem.startswith(f"{wp_id}-")),
        None,
    )
    if wp_file is None:
        raise FileNotFoundError(f"Canonical WORK_PACKAGE_TASK file for {wp_id} is missing at {expected_file}. {recovery}")

    try:
        wp_meta, _ = read_authored_wp_frontmatter(wp_file)
        if wp_meta.work_package_id != wp_id:
            raise ValueError(
                f"Canonical WORK_PACKAGE_TASK file {wp_file} declares work_package_id "
                f"{wp_meta.work_package_id}; expected {wp_id}, found {wp_meta.work_package_id}. {recovery}"
            )
        wp_content = wp_file.read_text(encoding="utf-8")
    except (FrontmatterError, OSError, UnicodeError, ValidationError) as exc:
        raise ValueError(f"Could not read canonical WORK_PACKAGE_TASK file {wp_file}: {exc}. {recovery}") from exc
    return wp_file, wp_meta, wp_content


def _write_to_temp(
    action: str,
    wp_id: str | None,
    content: str,
    *,
    agent: str = "unknown",
    mission_slug: str = "unknown",
    repo_root: Path,
) -> Path:
    """Write prompt content to a temp file.

    Filenames include agent and feature to avoid collisions when multiple
    agents or features run concurrently. The file is rooted under the
    shared, per-repo, sweepable namespace (WP02 / FR-003) rather than the
    flat ``tempfile.gettempdir()`` root, so WP01's session reaper can find
    and remove it.
    """
    wp_suffix = f"-{wp_id}" if wp_id else ""
    filename = f"spec-kitty-next-{agent}-{mission_slug}-{action}{wp_suffix}.md"
    prompt_path = prompt_tmp_dir(repo_root) / filename
    write_prompt_file(prompt_path, content)
    return prompt_path
