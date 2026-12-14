"""Architectural surface test for the ``mission_runtime`` umbrella (FR-005).

``mission_runtime`` is the canonical execution-state surface. Consumers import
**only** from the package root (``from mission_runtime import ...``); the
internal submodules ``mission_runtime.context`` and ``mission_runtime.resolution``
are import-forbidden from outside the package. This keeps the public surface lean
and prevents the internal-leakage that let the old ``core/execution_context``
resolver sprawl.

Rules enforced:
* **MR-1** (pytestarch): No module outside ``mission_runtime`` imports any
  ``mission_runtime.*`` submodule directly.
* **MR-2** (AST scan): Same rule for lazy / function-scoped imports that
  pytestarch's import-graph analysis may miss, scanned across the whole source
  tree (the umbrella's surface must be enforced repo-wide, not scoped).
* **MR-3** (injection proof): The AST scanner is not a no-op — it actively
  catches an injected violation.

See also:
  - ``tests/architectural/test_status_module_boundary.py`` — template / pattern
  - ADR ``docs/adr/3.x/2026-06-07-1-execution-state-canonical-surface.md``
  - Contract ``kitty-specs/execution-state-canonical-surface-01KTG6P9/contracts/mission_runtime_api.md``
"""

from __future__ import annotations

import ast
import contextlib
import pathlib
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pytestarch import EvaluableArchitecture, Rule
from pytestarch.eval_structure.exceptions import ImpossibleMatch

from tests.architectural._ast_scan import parse_file

pytestmark = pytest.mark.architectural

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
_PACKAGE_DIR = _SRC / "mission_runtime"
# WP03 (execution-context-unification-01KTPKST) grows the surface with the
# doc-09 fragment / op-composite value objects that the conversion WPs
# (WP04/05/06/07) consume via the package root. ``__all__`` is sorted, so the
# expected surface is sorted too.
_PUBLIC_SURFACE = sorted(
    [
        # dead-port-disposition-01M1TZVN WP03 (FR-014): this list is now asserted
        # against ``mission_runtime.__all__`` (it never was before, so it had
        # drifted by the five live names below). The eleven facade names with no
        # src/ importer outside the package were demoted off the root surface in
        # the same change; they stay importable from their defining submodule
        # (tests/mission_runtime/test_facade_demotions.py).
        "CheckoutIdentityError",
        "ReadDegradeStrategy",
        "ReadDirDecision",
        "enforce_checkout_identity",
        "resolve_read_dir_or_degrade",
        "ActionContextError",
        "CommitTarget",
        # coord-artifact-single-home-01M3V4BE WP03 (FR-003a/FR-004): the
        # write-location accessor's value objects (``write_location.py``) --
        # ``specify_cli.coordination.coord_seed`` (and WP04's
        # ``PlacementSeam.write_dir``) import them from the package root only.
        "Establishment",
        "SeedReport",
        "WriteLocation",
        "MissionArtifactKind",
        "MissionContext",
        "MissionExecutionContext",
        # mission-resolver-port-01KX1C05 WP02 (FR-001): the handle -> mission
        # identity Protocol, defined here (not in specify_cli.context) so the
        # shell references a local type with no new mission_runtime ->
        # specify_cli.context ledger edge (D-Q2). See
        # mission_runtime/mission_resolver_port.py for the full rationale.
        "MissionResolver",
        # The resolution refusals (``mission_runtime/refusals.py``): the seam's callers in
        # ``runtime`` and ``specify_cli`` catch them, so they import them from the root.
        "MissionSelectorAmbiguous",
        "StatusReadPathNotFound",
        "ClosedPhaseWriteRefused",
        "MissionTopology",
        # owned-checkout-lifecycle-authority-01M3M2ZB WP01 (FR-001/C-003): the
        # validated ownership fact for an owned checkout, plus its error-code
        # registry — the runtime and specify_cli layers consume both from the
        # package root only.
        "OwnedCheckout",
        "OwnedRefusalCode",
        # owned-checkout-lifecycle-authority WP12 (FR-025): the topology-agnostic
        # claim-commit authority every review path shares, plus its typed error.
        # MR-1/MR-2 forbid submodule imports, so both live on the package root.
        "ClaimCommitUnresolved",
        "claim_commit_for_wp",
        # review-context-wp-diff-01M774QF (#7578, IC-03): the general event-commit lookup and its ref surface.
        "StatusRef",
        "commit_introducing_status_event",
        # #5100 WP04 (T020b): the SINGLE_BRANCH-manifest fail-closed writer
        # guard, promoted off module-private status onto the root once the
        # review path (``agent/workflow.py``) became its first real src/
        # caller (tests/architectural/test_no_dead_symbols.py).
        "assert_topology_matches_manifest",
        # issue-matrix-partition-integrity followups (#5222/F2): the ONE typed
        # refusal ``read_issue_matrix_ref_content`` raises, promoted onto the
        # root so review/doctor consumers of
        # ``resolve_issue_matrix_partition`` can catch it by type instead of a
        # bare ``Exception``.
        "IssueMatrixRefReadError",
        # coord-primary-partition-lock WP01 (T001): the kind-aware placement seam
        # — the public face of resolve_action_context's derivation root (C-001) —
        # exposed as one authority object + its constructor, out-of-map edit
        # (this surface list is not a WP01 owned file, but every new
        # mission_runtime public symbol must be pinned here).
        "PlacementSeam",
        # #7860: the planning lane's write branch, its facts value and its typed refusals.
        "PlanningCheckoutMissing",
        "PlanningWriteRef",
        "PlanningWriteRefUnavailable",
        # lifecycle-gate-execution-context-01KY72GQ WP02 (IC-11): the stamped
        # output + input bundle of the surface→filesystem translation seam — the
        # true schema root. Package-root public symbols, so pinned here.
        # WP02: the surface-vocabulary enum (``surface`` Sense 2), now a package-
        # root public symbol because ``ResolvedSurface.surface_kind`` stamps it and
        # consumers read the stamp.
        "TopologySurface",
        # single-branch-topology-honesty-01M3M22V WP03 (#5100 IC-02): the
        # StructuredError-style typed refusal the two lane-manifest writer
        # chokepoints raise (wired in a later work package of this mission) --
        # promoted onto the root so a caller catches it by type instead of a
        # bare ``RuntimeError``, same precedent as ``IssueMatrixRefReadError``
        # above.
        "TopologyManifestMismatch",
        # coord-read-fail-closed landing (#5001): the kind -> basenames inversion
        # of the basename->kind classifier, so ``surface_resolver`` and finalize's
        # COORD dirt probe derive file lists from the classifier without reaching
        # into the ``mission_runtime.artifacts`` submodule (MR-1/MR-2) or keeping
        # a second private copy of the inversion.
        "mission_file_basenames_for_kind",
        "classify_topology",
        # #5287: the one remote-only branch remedy (MR-1/MR-2: consumed from the root).
        "coordination_doctor_command",
        # single-branch-topology-honesty (#5100 FR-013 / #2602, squad N7): the
        # runtime reading of a mission with NO stored topology -- never a
        # derived ``single_branch``. ``specify_cli.migration.backfill_topology``
        # consumes it via the package root.
        "unstamped_runtime_topology",
        # coord-commit-integrity SURFACE A (#5): the ONE topology-guarded coord-read
        # helper both gates_core._acceptance_matrix_read_dir and accept._coord_
        # worktree_root consume — a package-root public symbol, so it is pinned here.
        "coord_read_dir_for",
        # landing/coord-read-fail-closed (#5001): the ONE fail-closed WRITE
        # decision ``specify_cli.coordination.write_seam`` consults (RN-F1) --
        # promoted onto the package root so external callers stop reaching
        # into the ``write_target_degrade`` submodule directly.
        "assert_coord_write_materialized",
        # coord-write-placement-closure-01KYCF83 WP07 (T034 fold): the shared
        # materialization-BLIND partition+topology predicate both
        # ``_classify_artifact_surface`` (this package) and
        # ``specify_cli.acceptance.execution_context.declared_home_surface``
        # (the #2906 accept-time guard) now consume, instead of each
        # independently reimplementing it inline — a package-root public
        # symbol, so it is pinned here.
        "declared_read_surface",
        # #7578 (H1): the pure PRIMARY write-ref rule of a default Mission (FR-061);
        # the review range compares it with the coordination branch.
        "default_mission_primary_ref",
        # #7860 (C-004): the one FR-061 predicate (the topic-holder locator reads it).
        "default_mission_rule_applies",
        # #7980 (ADR 2026-11-06-3 Amendment 2026-12-03): the explicit-Mission planning-branch
        # predicate beside it and the refusal's one wording.
        "explicit_planning_rule_applies",
        "planning_checkout_missing_message",
        # owned-checkout-lifecycle-authority WP04 (review cycle 2, F4): the ONE
        # canonical handle-canonicalisation authority (slug / mid8 / full
        # mission-id forms) resolution.py and specify_cli.task_utils.support
        # both consume, instead of each keeping a private copy -- a
        # package-root public symbol, so it is pinned here.
        "handle_names_mission",
        "is_primary_artifact_kind",
        # owned-ssot-3862 item A: the SINGLE enum-based single_branch predicate
        # the owned-placement arms (resolution.py) and the owned checkout
        # preflight (specify_cli.core.owned_mission) dispose against, instead
        # of each restating a raw ``"single_branch"`` meta string or a second
        # enum comparison — a package-root public symbol, so it is pinned here.
        "is_single_branch",
        # single_branch write-ref single authority (#5100 fold): the pure rule
        # (stored single_branch + meta.mission_branch, else target_branch) and
        # its repository-reading shell. Every write-branch site (implement's
        # planning commit, the owned-checkout preflight, workspace resolution,
        # the context resolver, the orchestrator API) routes through them
        # instead of re-deriving from meta.json / lanes.json.
        "single_branch_write_ref",
        "resolve_single_branch_write_ref",
        # lifecycle-gate-execution-context-01KY72GQ WP11 (IC-07a): the
        # self-bookkeeping allowlist predicate ``is_self_bookkeeping_path`` (gate-
        # read-surface-completion WP05 / FR-003) was retired onto the canonical
        # churn owner (``specify_cli.coordination.coherence.is_self_bookkeeping_churn``
        # / ``is_toolchain_generated_churn``, C5/C9) — it no longer lives on this
        # package-root surface.
        "kind_for_mission_file",
        # lifecycle-gate-execution-context-01KY72GQ WP12 (IC-07b): the residue
        # predicate ``is_coordination_artifact_residue_path`` was retired onto the
        # canonical churn owner's residue leg
        # (``specify_cli.coordination.coherence.is_coord_residue_churn`` /
        # ``is_toolchain_generated_churn``, C5/C9) — it no longer lives on this
        # package-root surface. ``kind_is_coordination_residue`` (the lower-level
        # kind+topology authority the retired predicate composed) is now exported
        # instead, since the owner leg is built from it via the package root
        # (MR-1/MR-2 forbid ``coherence.py`` reaching into the
        # ``mission_runtime.artifacts`` submodule directly).
        "kind_is_coordination_residue",
        # coord-trust-2841 layer-boundary follow-up: the pure mid8 identity
        # helpers relocated from ``specify_cli.lanes.branch_naming`` so
        # mission_runtime (the lower layer) owns them outright, closing the
        # ``lanes`` allow-row in ``_MISSION_RUNTIME_ALLOWED_SPECIFY_CLI``
        # (tests/architectural/test_layer_rules.py). ``branch_naming``
        # re-exports both names verbatim.
        "mid8_from_slug",
        "mission_context_for",
        "mission_has_landed",
        # #8149: consolidate's runtime-record layout, read by the lifecycle-phase probe.
        "CONSOLIDATION_RECORD_FILENAME",
        "consolidation_runtime_dir",
        "consolidation_run",
        "consolidation_run_in_progress",
        # #8149: the closed-phase write gate the write seam calls before staging.
        "assert_consolidated_write_checkout",
        "CONSOLIDATED_CHECKOUT_MISMATCH",
        # #8231: implement refuses to claim on a coordination Mission whose consolidation has closed.
        "CLAIM_ON_CONSOLIDATED_MISSION",
        "consolidation_closed",
        # #8149: lets the verdict commands warn about a consolidation record left open after the landing.
        "open_consolidation_record_after_landing",
        "placement_seam",
        "planning_write_ref",
        # settled-placement-surface (#7595): core/paths.py and core/git_ops.py read a
        # Mission's target branch through it from the package root.
        "read_dir_for",
        "remote_only_branch",
        "remote_only_steps",
        "resolve_action_context",
        # WP02: the affirmative, stamped surface→filesystem seam (the true schema
        # root) + its total member→path translation.
        "resolve_artifact_surface",
        # worktree-owned-root-3328 WP02: explicit target carrier for mission
        # creation's pre-readable-identity window. Kept on the package root so
        # mission_creation never imports the internal resolution submodule.
        "resolve_create_time_write_target",
        "resolve_issue_matrix_partition",
        "resolve_mid8",
        "resolve_placement_only",
        "resolve_topology",
        # placement-port-residuals-closure-01KYDEF0 WP04 (FR-005): unified
        # write-target degrade helper routing three distinct call sites
        # (decision_log, bookkeeping_commit, status_transition) through a
        # single kind-parameterized helper with caller-supplied degrade policy.
        "resolve_write_target_or_degrade",
        "routes_through_coordination",
    ]
)


# ---------------------------------------------------------------------------
# MR-1 -- pytestarch rule
# ---------------------------------------------------------------------------


class TestMissionRuntimeSurface:
    """MR-1: external modules must not import mission_runtime.* submodules."""

    def test_package_root_cold_imports(self) -> None:
        """Package-root import must not require prior status/core initialization."""
        result = subprocess.run(
            [sys.executable, "-c", "import mission_runtime; print(mission_runtime.__all__)"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_public_surface_is_exactly_all(self) -> None:
        """``_PUBLIC_SURFACE`` IS ``mission_runtime.__all__`` -- nothing more, nothing less.

        Until dead-port-disposition-01M1TZVN WP03 this list was declared but
        never compared, so it could not catch a widened or shrunk root surface.
        """
        import mission_runtime

        assert list(mission_runtime.__all__) == _PUBLIC_SURFACE

    def test_no_external_submodule_imports(self, evaluable: EvaluableArchitecture) -> None:
        """pytestarch rule: nothing imports mission_runtime internals directly.

        Modules *inside* ``mission_runtime`` may import their siblings (the
        ``__init__`` re-exports from ``context``/``resolution``); everything
        else must go through the package root.

        pytestarch raises ``ImpossibleMatch`` when no module imports a
        ``mission_runtime`` submodule at all — that is the rule passing
        vacuously while the umbrella is empty-but-registered (WP02).

        The ``evaluable`` fixture roots the graph at ``src/`` so module names
        carry the ``src.`` prefix; both the bare and prefixed package names are
        listed as the self-import exception.
        """
        rule = (
            Rule()
            .modules_that()
            .are_sub_modules_of(["mission_runtime", "src.mission_runtime"])
            .should_not()
            .be_imported_by_modules_except_modules_that()
            .are_sub_modules_of(["mission_runtime", "src.mission_runtime"])
        )
        with contextlib.suppress(ImpossibleMatch):
            rule.assert_applies(evaluable)


# ---------------------------------------------------------------------------
# MR-2 -- AST scan (catches lazy / function-scoped imports)
# ---------------------------------------------------------------------------


def _is_internal_submodule_import(module_name: str) -> bool:
    """Return True if ``module_name`` reaches into a mission_runtime submodule.

    ``mission_runtime`` (the package root) is allowed; ``mission_runtime.context``
    and ``mission_runtime.resolution`` (and any future internal submodule) are
    bypass imports when referenced from outside the package.
    """
    return module_name.startswith("mission_runtime.") and module_name != "mission_runtime"


def _collect_type_checking_linenos(tree: ast.AST) -> set[int]:
    """Collect line numbers of all nodes inside ``if TYPE_CHECKING:`` blocks."""
    linenos: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        is_type_checking = (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")
        if is_type_checking:
            for child in ast.walk(node):
                if hasattr(child, "lineno"):
                    linenos.add(child.lineno)
    return linenos


def scan_for_internal_imports(files: list[pathlib.Path]) -> list[str]:
    """Scan ``files`` for direct imports of ``mission_runtime.*`` submodules.

    Returns violation strings in the form ``"<path>:<lineno>: <module>"``.

    Walks the full AST so both module-level and function-scoped (lazy) imports
    are caught. ``TYPE_CHECKING``-guarded imports are excluded since they create
    no runtime coupling.
    """
    violations: list[str] = []
    for py_file in files:
        tree = parse_file(py_file)
        type_checking_linenos = _collect_type_checking_linenos(tree)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            node_lineno = getattr(node, "lineno", None)
            if node_lineno in type_checking_linenos:
                continue
            if isinstance(node, ast.ImportFrom) and node.module:
                if _is_internal_submodule_import(node.module):
                    violations.append(f"{py_file}:{node_lineno}: {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if _is_internal_submodule_import(alias.name):
                        violations.append(f"{py_file}:{node_lineno}: {alias.name}")
    return violations


def _collect_external_source_files() -> list[pathlib.Path]:
    """All ``src/`` .py files *outside* the mission_runtime package."""
    files: list[pathlib.Path] = []
    for py_file in _SRC.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        if _PACKAGE_DIR in py_file.parents or py_file == _PACKAGE_DIR / "__init__.py":
            continue
        files.append(py_file)
    return files


def test_ast_scan_no_external_internal_imports() -> None:
    """AST scan: no module outside mission_runtime imports its submodules.

    Doubles up on the pytestarch rule (MR-1) to catch lazy imports (e.g. inside
    functions) that import-graph analysis may miss. Scoped to all of ``src/``
    except the package itself, so the umbrella's surface is enforced repo-wide.
    """
    files = _collect_external_source_files()
    violations = scan_for_internal_imports(files)
    assert not violations, (
        f"Direct mission_runtime submodule imports found outside the package "
        f"({len(violations)} violations):\n"
        + "\n".join(f"  {v}" for v in violations[:30])
        + (f"\n  ... and {len(violations) - 30} more" if len(violations) > 30 else "")
        + "\n\nImport from the package root instead: `from mission_runtime import X`."
    )


# ---------------------------------------------------------------------------
# MR-3 -- Injection proof (scanner is not a no-op)
# ---------------------------------------------------------------------------


def test_ast_scan_catches_injected_violation(tmp_path: pathlib.Path) -> None:
    """Injection proof: the scanner detects a synthetic bypass import.

    Proves the enforcement is not vacuous. If the scanner failed to catch this,
    the whole MR-2 rule would have no teeth.
    """
    bad_file = tmp_path / "bad_module.py"
    bad_file.write_text(
        textwrap.dedent(
            """
            # Synthetic MR-2 violator -- proves the scanner has teeth.
            from mission_runtime.resolution import resolve_action_context  # noqa: F401
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )
    violations = scan_for_internal_imports([bad_file])
    assert len(violations) == 1, f"Expected exactly 1 violation, got {len(violations)}: {violations}"
    assert "mission_runtime.resolution" in violations[0], f"Expected 'mission_runtime.resolution' in violation, got: {violations[0]}"


def test_ast_scan_allows_package_root_import(tmp_path: pathlib.Path) -> None:
    """The package root import is the sanctioned surface and must not flag."""
    good_file = tmp_path / "good_module.py"
    good_file.write_text(
        textwrap.dedent(
            """
            from mission_runtime import resolve_action_context  # noqa: F401
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )
    violations = scan_for_internal_imports([good_file])
    assert not violations, f"Package-root import should not be flagged, got: {violations}"


def test_ast_scan_ignores_type_checking_imports(tmp_path: pathlib.Path) -> None:
    """``TYPE_CHECKING``-guarded internal imports create no runtime coupling."""
    safe_file = tmp_path / "type_safe_module.py"
    safe_file.write_text(
        textwrap.dedent(
            """
            from __future__ import annotations
            from typing import TYPE_CHECKING

            if TYPE_CHECKING:
                from mission_runtime.context import ExecutionContext  # type-only

            def f(x: ExecutionContext) -> None:
                pass
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )
    violations = scan_for_internal_imports([safe_file])
    assert not violations, f"TYPE_CHECKING imports should not be flagged, got: {violations}"
