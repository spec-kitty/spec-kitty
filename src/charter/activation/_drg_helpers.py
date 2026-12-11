"""Shared DRG graph-load helpers for charter resolver and compiler.

Introduced in WP03 of the
``excise-doctrine-curation-and-inline-references-01KP54J6`` mission so that
``src/charter/activation/resolver.py`` and ``src/charter/activation/compiler.py`` no longer
duplicate the built-in+project merge/validate sequence.

``load_validated_graph()`` performs the three-layer (built-in → org → project)
merge. It reads no configuration: a caller that wants the org layer resolves the
configured org roots itself and passes them as *org_roots*.
"""

from __future__ import annotations

import logging
from pathlib import Path

from charter.offering.drg.loader import (
    has_graph_files,
    load_built_in_graph,
    load_graph_or_dir,
    merge_layers,
)
from charter.offering.drg.merge import merge_three_layers
from charter.offering.drg.models import DRGEdge, DRGGraph
from charter.offering.drg.org_pack_loader import OrgDRGFragment
from charter.offering.drg.validator import DRGValidationError, assert_valid, validate_graph
from kernel.charter_pack_paths import pack_drg_fragment, project_pack_root

_LOGGER = logging.getLogger(__name__)


class DRGProjectValidationError(DRGValidationError):
    """A merged-graph validation error introduced by the project overlay."""


def load_validated_graph(
    repo_root: Path,
    *,
    org_roots: list[Path] | None = None,
    org_fragments: list[OrgDRGFragment] | None = None,
    project_degrade: bool = False,
    include_project: bool = True,
) -> DRGGraph:
    """Load the built-in + org-chain + project DRG overlay and validate the result.

    Performs a chain-aware merge (#3525 Fold B — the multi-org-pack DRG fix):

    1. **built-in** — bundled graph bundled with the ``doctrine`` package.
    2. **org chain** — zero or more organisation-level snapshots, folded in
       DECLARATION ORDER with later-declared-wins precedence on URN
       collision (``merge_layers`` overrides ``label`` only; ``kind`` is
       retained from the earlier layer — the existing single-org semantics,
       unchanged). This mirrors the repository overlay's established
       precedence (``charter.offering.base._apply_overlay_layer``,
       ``charter.activation.org_expected_artifacts``) rather than the pre-fix
       first-match-wins behaviour that only ever folded pack #1. A root that
       does not exist on disk is silently skipped here; callers that need a
       WARNING per dropped root should pre-filter via
       :func:`charter.offering.drg.org_pack_config.resolve_existing_org_roots` —
       every production caller now does.
    3. **project** — optional per-project overlay at the project pack root
       ``<repo_root>/.kittify/charter-packs``.

    Args:
        repo_root: Project root; used to locate the project overlay at
            ``<repo_root>/.kittify/charter-packs``.
        org_roots: The full, declaration-ordered chain of configured org
            doctrine roots (#3525): pass
            :func:`charter.offering.drg.org_pack_config.resolve_existing_org_roots`'s
            result. Omitted or empty means "no org layer": charter build and
            validation callers stay org-inert on purpose.
        org_fragments: The org ``drg/fragment.yaml`` layer, resolved by the
            runtime caller. When supplied, fragment edges are folded through
            :func:`charter.offering.drg.merge.merge_three_layers`; when omitted,
            the legacy two-layer merge is byte-behaviourally unchanged.
        project_degrade: When ``True``, validation errors introduced only by
            the project overlay raise ``DRGProjectValidationError`` so degrading
            callers can distinguish them from built-in/org errors.
        include_project: When ``False``, the project overlay at
            ``<repo_root>/.kittify/charter-packs`` is NOT loaded and the returned
            graph is the validated built-in + org chain only (#4121). This is
            the reference-resolution base the registration/re-emission lanes
            share — callers that need "everything below the project overlay"
            without the committed overlay's own nodes (which those lanes
            re-derive themselves). The default ``True`` is byte-behaviourally
            unchanged for every existing caller.

    Returns:
        A validated :class:`DRGGraph`.

    Raises:
        DRGValidationError: If :func:`assert_valid` rejects the merged graph
            (dangling edges, duplicate edges, or ``requires`` cycles). It is
            NOT a ``ValueError``, so an ``except ValueError`` does not catch
            it. With *project_degrade*, errors introduced only by the project
            overlay raise the subclass :class:`DRGProjectValidationError`.
    """
    roots = org_roots or []

    root_merged = load_built_in_graph()
    for root in roots:
        # An org root that ships a root-level DRG graph (`graph.yaml` or
        # `*.graph.yaml`) contributes its charter-DRG layer; one that is
        # present-but-malformed still fails loud inside `load_graph_or_dir`.
        if root and root.exists() and has_graph_files(root):
            root_merged = merge_layers(root_merged, load_graph_or_dir(root))
            continue
        # A configured, on-disk org root with NO root-level DRG graph
        # contributes no charter-DRG layer via this loop. Degrade it to "no
        # root-graph layer" instead of crashing the whole load with
        # `DRGLoadError: No DRG graph files found`, so activation from a pack
        # that carries only doctrine artifacts still works and one graphless
        # pack no longer takes its healthy sibling roots down. This is the
        # durable per-root-degrade sliver of the superseded #3401, retargeted
        # to the #3387 org model.
        #
        # SCOPE (post DRG read-path bridge). Charter runtime callers can read
        # two org shapes: root-level `*.graph.yaml` here, and
        # `drg/fragment.yaml` edges through `org_fragments` below. A pack
        # shipping only a fragment is not graphless for a caller that supplies
        # that fragment layer; for a caller that omits it, the fragment remains
        # invisible and must still be disclosed.
        #
        # D-005 ("degrade, but never silent"), matching the per-root warning
        # `mission_step_contracts.executor._load_graph_degrading_malformed_org_pack`
        # emits for the same shape. Executor / action-bundle callers pre-filter
        # or never reach this branch, so this does not double-warn them; the
        # `activate` / `deactivate` / `gate_bindings` callers — which do not
        # pre-probe — get their only signal here.
        fragment_exists = bool(root) and root.exists() and pack_drg_fragment(root).exists()
        if root and root.exists() and (not fragment_exists or org_fragments is None):
            missing_shape = (
                "and no drg/fragment.yaml"
                if not fragment_exists
                else "but this call supplied no org_fragments layer"
            )
            _LOGGER.warning(
                "Org pack at %s ships no root-level DRG graph "
                "(graph.yaml / *.graph.yaml) %s; it contributes no dependency "
                "graph to cascade and was skipped. Author a root-level "
                "*.graph.yaml, or supply its drg/fragment.yaml through "
                "org_fragments, to contribute requires/suggests edges.",
                root,
                missing_shape,
            )

    project = None
    if include_project:
        project_dir = project_pack_root(repo_root)
        project = (
            load_graph_or_dir(project_dir)
            if has_graph_files(project_dir)
            else None
        )

    merged = _fold_final_layers(root_merged, org_fragments, project)
    try:
        assert_valid(merged)
    except DRGValidationError as exc:
        if project_degrade and project is not None:
            base_errors = validate_graph(
                _fold_final_layers(root_merged, org_fragments, None)
            )
            if not any(error in base_errors for error in exc.errors):
                raise DRGProjectValidationError(exc.errors) from exc
        raise
    return merged


def org_chain_graph(repo_root: Path) -> DRGGraph | None:
    """Return the validated built-in + org-chain graph (no project layer), or ``None``.

    The one shared org-aware base for the project-registration/re-emission
    lanes (#4121, MAJOR 2): ``plan_project_registration`` has always resolved
    profile references against this universe, while ``emit_project_layer``,
    ``reconcile._classify_conflicts`` and ``validation_gate.validate`` used a
    built-in-only one — so a project profile referencing an org-pack artifact
    activated cleanly, then the next synthesis re-emission silently dropped
    the edge (or hard-failed validation) as an unresolvable/dangling
    reference. Every one of those seams now reads its base from here, so the
    re-emission path sees exactly the universe activation validated against.

    Returns ``None`` when the project has no configured org packs (no roots,
    no fragments): the built-in-only base the callers already hold is the
    whole universe then, and no extra ~300ms graph load is spent (#4121
    measured ``load_built_in_graph`` + ``assert_valid`` at that order).
    """
    from charter.activation.drg_activation import load_org_drg  # noqa: PLC0415 -- function-local: keeps drg_activation (a sibling that imports other activation modules) out of this module's import-time graph
    from charter.activation.layer_roots import resolve_pack_chain

    roots = resolve_pack_chain(repo_root, strict=False)
    fragments = load_org_drg(repo_root, strict=False)
    if not roots and not fragments:
        return None
    return load_validated_graph(
        repo_root,
        org_roots=roots,
        org_fragments=fragments,
        include_project=False,
    )


def _fold_final_layers(
    root_merged: DRGGraph,
    org_fragments: list[OrgDRGFragment] | None,
    project: DRGGraph | None,
) -> DRGGraph:
    """Fold the project overlay onto *root_merged*, routing the org fragment
    layer through the existing three-layer merge when fragments are supplied.

    When *org_fragments* is non-empty, the org ``requires``/``suggests`` edges
    are folded via :func:`charter.offering.drg.merge.merge_three_layers`, reusing its
    endpoint-resolution + cross-fragment edge dedup verbatim (C-002 — no forked
    canonicalisation). The built-in+root-graph merge is the ``built_in`` base
    and the project overlay is passed through, so ``merge_three_layers`` applies
    it with project > org > built-in precedence exactly as the diagnostic path
    does.

    When *org_fragments* is omitted / ``None`` / ``[]``, this is
    byte-behaviourally identical to the pre-bridge path
    (``merge_layers(root_merged, project)``) so build-time and no-fragment
    callers are unaffected (FR-003).
    """
    if org_fragments:
        merged = merge_three_layers(
            built_in=root_merged, org_fragments=org_fragments, project=project
        )
        return _collapse_duplicate_edge_triples(merged)
    return merge_layers(root_merged, project)


def _collapse_duplicate_edge_triples(graph: DRGGraph) -> DRGGraph:
    """Collapse exact-duplicate ``(source, target, relation)`` edge triples,
    keeping the first occurrence.

    The bridge composes two folding mechanisms — ``merge_layers`` for an org
    pack's root-level ``*.graph.yaml`` (folded into the ``built_in`` base) and
    ``merge_three_layers`` for its ``drg/fragment.yaml`` edges. A pack that
    declares the SAME edge in BOTH shapes (spec Edge Case 1), or a fragment that
    restates an edge already present in the built-in DRG, therefore presents one
    canonical triple from two mechanisms. ``_OrgEdgeCollector`` only dedups
    org-vs-org, so the restatement reaches the merged graph a second time and
    ``assert_valid`` — which treats a repeated triple as an error — rejects the
    load.

    This guard collapses such triples using the graph's OWN identity notion: the
    ``(source, target, relation)`` triple that ``_OrgEdgeCollector`` and
    ``charter.offering.drg.validator`` already treat as one edge. It introduces no new
    edge-identity or canonicalisation notion (C-002 — endpoint resolution and
    org-edge identity stay owned by ``merge_three_layers``; this only removes an
    exact restatement the *layered composition* produced). Keeping the first
    occurrence preserves built-in/root-graph provenance: the restated triple is
    already in the base layer, so the base edge stands (the collector's
    later-declared-pack-wins rule orders org fragments against each other, not
    against the base). It runs ONLY on the fragment
    (``merge_three_layers``) path, so the diagnostic ``merge_three_layers``
    callers and the no-fragment ``merge_layers`` path are untouched (NFR-001 /
    FR-003).
    """
    seen: set[tuple[str, str, str]] = set()
    deduped: list[DRGEdge] = []
    for edge in graph.edges:
        key = (edge.source, edge.target, edge.relation.value)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(edge)
    if len(deduped) == len(graph.edges):
        return graph
    return graph.model_copy(update={"edges": deduped})


__all__ = [
    "DRGProjectValidationError",
    "load_validated_graph",
    "org_chain_graph",
]
