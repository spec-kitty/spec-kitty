"""The one public effective-set seam (FR-015, #4400, C-007).

Answers a single question: *what is effective for an activation key while that
key is absent?* Every absent-key reasoner asks it here — the interview
promotion, the org-charter ``required_*`` union, the
``4.0.0rc8_promote_interview_selections`` upgrade step (only for its
seeded-list hint: it never writes an absent key, #6629), the resynthesis
preflight and ``ActiveCharterManager.activate`` — instead of reading a shipped
id list, which is a strict subset of the offering and would narrow the set on
promotion.

The answer spans the whole offering:

* the built-in layer;
* **every** declared org pack (``layer_roots["org"]`` from
  :func:`charter.activation.layer_roots.resolve_layer_roots` is pack #1 only, a
  back-compat contract of that map; this module scans once per declared root);
* the project pack root;
* for every kind except ``directive``, the keys of the activation-aware
  service's own mapping, mapped to their activation stem through
  :class:`~charter.activation.identity_index.IdentityIndex` (a key the index
  does not know is kept, so a service-only artifact cannot vanish).

Every id is emitted as an **activation stem** (#6435, #6527): an artifact whose
declared ``id:`` differs from its file stem is listed once, by its stem, so a
writer that seeds an absent key from this set never stores both spellings. The
runtime gate maps every stored token through the identity index, so a stem
gates exactly as its declared id did (``resolver._gated``).

It **fails closed**: when the org-pack registry is malformed, a declared org
pack root is missing or cannot be scanned, or the service cannot be built, the
result is ``resolved=False`` with the reason, never a partial set. The same
holds for an empty set while built-in artifacts of the kind ship. Callers leave
such a key absent and report it. ``skill`` (absent key means "org-required
only") is never resolvable here, so a careless caller cannot seed the whole
skill catalogue; ``mission_type_activations`` is an activation ledger, not a
corpus (its absent key puts *nothing* in force), so it is never resolved either.

Every unresolved set (except the required-only ``skill``) also carries
:attr:`~charter.activation.activation_engine.EffectiveSet.fallback_ids`: the
best-effort union of what is available across every *readable* layer (the
built-in layer, each declared org pack root that is a directory, the project
layer, and the service keys when the service builds). Promotion never writes it;
only the tolerant single activation ``ActiveCharterManager.activate`` seeds an
absent key from it, so that activation never narrows below the readable chain
(#4400 review cycle 1). It is computed here, once, rather than re-scanned by a
second copy in ``pack_manager``.

Import direction: this module imports :mod:`charter.activation.pack_manager` at
module scope; ``pack_manager`` imports this module lazily inside
``ActiveCharterManager.activate`` (one direction only). The result type,
:class:`~charter.activation.activation_engine.EffectiveSet`, lives in the engine
that consumes it, so this module exposes exactly one public function.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from charter.activation.activation_engine import EffectiveSet
from charter.activation.identity_index import IdentityIndex
from charter.activation.invocation_context import ProjectContext
from charter.activation.kind_vocabulary import ResolutionPass
from charter.activation.layer_roots import resolve_layer_roots, resolve_pack_chain
from charter.activation.pack_manager import YAML_KEY_MAP, ActiveCharterManager
from charter.offering.artifact_kinds import MISSION_TYPE_TOKEN, ArtifactKind
from charter.offering.pack_paths import built_in_dir
from kernel.charter_pack_paths import project_pack_root

__all__ = ["resolve_effective_sets"]

logger = logging.getLogger(__name__)

_DIRECTIVE = ArtifactKind.DIRECTIVE.operator_token
_REQUIRED_ONLY = "kind is required-only: an absent key puts only org-required entries in force"
_LEDGER = "mission_type_activations is an activation ledger, not a corpus: an absent key puts no mission type in force"


class _UnresolvableError(Exception):
    """The offering for this repository cannot be determined (fail closed)."""


@dataclass(frozen=True)
class _Offering:
    """The layer roots and service one resolution pass reads, loaded once."""

    layer_roots: dict[str, Path]
    org_roots: tuple[Path, ...]
    service: Any


def _token_for(yaml_key: str) -> str:
    """Return the kind operator token for *yaml_key*; refuse unknown keys."""
    for token, key in YAML_KEY_MAP.items():
        if key == yaml_key:
            return token
    raise ValueError(f"Unknown activation key {yaml_key!r}. Valid keys: {sorted(YAML_KEY_MAP.values())}")


def _declared_org_roots(repo_root: Path) -> tuple[Path, ...]:
    """Every declared org pack root, in declaration order; a missing one is unresolvable."""
    try:
        return tuple(resolve_pack_chain(repo_root, strict=True))
    except ValueError as exc:
        raise _UnresolvableError(str(exc)) from exc


def _load_offering(repo_root: Path, *, with_service: bool) -> _Offering:
    """Load the roots (and, when needed, the service) once for every requested key."""
    org_roots = _declared_org_roots(repo_root)
    try:
        layer_roots = resolve_layer_roots(repo_root)
    except Exception as exc:
        raise _UnresolvableError(f"the layer roots cannot be resolved: {exc}") from exc
    service: Any = None
    if with_service:
        from charter.activation.active_charter_service_builder import build_active_charter_service

        try:
            service = build_active_charter_service(repo_root)
        except Exception as exc:
            raise _UnresolvableError(f"the doctrine service cannot be built: {exc}") from exc
    return _Offering(layer_roots=layer_roots, org_roots=org_roots, service=service)


def _scanned_ids(offering: _Offering, ctx: ProjectContext, token: str, resolution_pass: ResolutionPass | None = None) -> set[str]:
    """``list_available`` over the built-in and project layers and each declared org root."""
    manager = ActiveCharterManager()
    base = {layer: root for layer, root in offering.layer_roots.items() if layer != "org"}
    ids = set(manager.list_available(ctx, token, layer_roots=base, resolution_pass=resolution_pass))
    for org_root in offering.org_roots:
        ids.update(manager.list_available(ctx, token, layer_roots={**base, "org": org_root}, resolution_pass=resolution_pass))
    return ids


def _service_keys(service: object, yaml_key: str) -> set[str]:
    """The keys of the service mapping for *yaml_key* (declared ids)."""
    mapping = getattr(service, yaml_key.removeprefix("activated_"), None)
    if not isinstance(mapping, Mapping):
        return set()
    return {str(key) for key in mapping}


def _service_ids(offering: _Offering, yaml_key: str) -> set[str]:
    """The keys of the loaded offering's service mapping for *yaml_key* (declared ids)."""
    return _service_keys(offering.service, yaml_key)


def _as_stems(ids: Iterable[str], kind: ArtifactKind, identity: IdentityIndex) -> set[str]:
    """*ids* spelled as activation stems; an id the index cannot map is kept as given.

    An unknown id (a service-only artifact) is kept so it cannot vanish; a known
    one is listed once, by its stem, whichever spelling it arrived in.
    """
    return {identity.stem(kind, item) or item for item in ids}


def _union_ids(
    scanned: Iterable[str],
    service_keys: Iterable[str],
    kind: ArtifactKind,
    identity: IdentityIndex,
    *,
    with_service: bool = True,
) -> set[str]:
    """The one effective-set union, in activation-stem spelling (#6435).

    *scanned* is already spelled as stems (``list_available_detailed`` emits the
    config stem); *service_keys* are the service mapping's **declared ids**, so
    they are mapped through the identity index before they are unioned. Both the
    resolved half and the ``fallback_ids`` half call this, so the spelling rule
    cannot drift between them.

    *with_service* is ``False`` for the kinds whose service half nothing may add:
    ``directive`` (the scan already lists every directive file by its stem) and
    ``mission-type`` (an activation ledger, never a corpus here).
    """
    ids = set(scanned)
    if with_service:
        ids.update(_as_stems(service_keys, kind, identity))
    return ids


def _built_in_ships(kind: ArtifactKind) -> bool:
    """Whether the built-in pack ships any artifact file of *kind*."""
    if not kind.has_built_in_content_dir:
        return False
    directory = built_in_dir(kind)
    return directory.is_dir() and any(path.is_file() for path in directory.rglob("*.yaml"))


def _resolve_one(
    offering: _Offering,
    ctx: ProjectContext,
    token: str,
    yaml_key: str,
    identity: IdentityIndex,
    resolution_pass: ResolutionPass | None = None,
) -> EffectiveSet:
    """Resolve one key against an already loaded offering, in activation-stem spelling."""
    kind = ArtifactKind.from_operator_token(token)
    try:
        ids = _union_ids(
            _scanned_ids(offering, ctx, token, resolution_pass),
            _service_ids(offering, yaml_key),
            kind,
            identity,
            with_service=token != _DIRECTIVE,
        )
    except Exception as exc:
        logger.debug("effective set for %r unresolved: %s", yaml_key, exc)
        return EffectiveSet(kind=token, yaml_key=yaml_key, resolved=False, reason=f"an artifact layer cannot be scanned: {exc}")
    if not ids and _built_in_ships(kind):
        return EffectiveSet(kind=token, yaml_key=yaml_key, resolved=False, reason=f"empty effective set while built-in artifacts of {token} ship")
    return EffectiveSet(kind=token, yaml_key=yaml_key, ids=frozenset(ids))


def _readable_roots(repo_root: Path) -> list[dict[str, Path]]:
    """One root map per scan: the base layers, then base plus each readable declared org root.

    Best effort, unlike :func:`_declared_org_roots`: a missing or non-directory
    org root is skipped (that is why the set is unresolved), and a malformed
    registry contributes no org root rather than failing the fallback.
    """
    base: dict[str, Path] = {}
    project = project_pack_root(repo_root)
    if project.is_dir():
        base["project"] = project
    try:
        org_roots = [root for root in resolve_pack_chain(repo_root, strict=False, quiet=True) if root.is_dir()]
    except Exception as exc:  # noqa: BLE001 — a malformed registry must not empty the fallback
        logger.debug("org pack registry unreadable for the fallback scan: %s", exc)
        org_roots = []
    return [base, *({**base, "org": root} for root in org_roots)]


def _fallback_service(repo_root: Path) -> Any:  # noqa: ANN401 — the doctrine service has no public protocol
    """The activation-aware service, or ``None`` when it cannot be built (best effort)."""
    from charter.activation.active_charter_service_builder import build_active_charter_service

    try:
        return build_active_charter_service(repo_root)
    except Exception as exc:  # noqa: BLE001 — the fallback degrades to the scanned ids
        logger.debug("doctrine service unavailable for the fallback: %s", exc)
        return None


def _fallback_ids(roots: list[dict[str, Path]], ctx: ProjectContext, token: str, service: Any, identity: IdentityIndex) -> frozenset[str]:  # noqa: ANN401
    """The union of ids available across every readable layer (``EffectiveSet.fallback_ids``), as activation stems."""
    manager = ActiveCharterManager()
    scanned: set[str] = set()
    for layer_roots in roots:
        try:
            scanned.update(manager.list_available(ctx, token, layer_roots=layer_roots))
        except Exception as exc:  # noqa: BLE001 — one unreadable pack must not drop the rest
            logger.debug("layer roots %s unreadable for %r: %s", layer_roots, token, exc)
    if service is None or token in (_DIRECTIVE, MISSION_TYPE_TOKEN):
        return frozenset(scanned)
    return frozenset(_union_ids(scanned, _service_keys(service, YAML_KEY_MAP[token]), ArtifactKind.from_operator_token(token), identity))


def _with_fallbacks(repo_root: Path, results: dict[str, EffectiveSet], service: Any) -> dict[str, EffectiveSet]:  # noqa: ANN401
    """Attach ``fallback_ids`` to every unresolved set except a required-only kind's."""
    needing = [key for key, entry in results.items() if not entry.resolved and entry.reason != _REQUIRED_ONLY]
    if not needing:
        return results
    roots = _readable_roots(repo_root)
    if service is None and any(results[key].kind not in (_DIRECTIVE, MISSION_TYPE_TOKEN) for key in needing):
        service = _fallback_service(repo_root)
    ctx = ProjectContext(repo_root=repo_root)
    identity = IdentityIndex.build(repo_root, org_roots=[root["org"] for root in roots if "org" in root])
    for key in needing:
        entry = results[key]
        results[key] = replace(entry, fallback_ids=_fallback_ids(roots, ctx, entry.kind, service, identity))
    return results


def resolve_effective_sets(
    repo_root: Path,
    yaml_keys: Iterable[str],
    *,
    resolution_pass: ResolutionPass | None = None,
) -> dict[str, EffectiveSet]:
    """Return what is effective for each of *yaml_keys* while that key is absent.

    Parameters
    ----------
    repo_root:
        The repository root (contains ``.kittify/``).
    yaml_keys:
        Activation keys such as ``"activated_procedures"``. Duplicates are
        resolved once. The roots and the doctrine service are loaded once for
        all keys.
    resolution_pass:
        Optional read cache shared by a caller that resolves several times
        without writing an artifact file in between (a cascade walk, #6854):
        each artifact file is then parsed at most once for the whole pass.

    Returns
    -------
    dict[str, EffectiveSet]
        One entry per key. ``resolved=False`` (with ``reason``) means the caller
        must leave the key absent and report it; never write a bare list. Such
        an entry carries ``fallback_ids`` (see the module docstring) for the
        tolerant single activation only. ``mission_type_activations`` is always
        unresolved (an activation ledger, not a corpus).

    Raises
    ------
    ValueError
        For an unknown key.
    """
    tokens = {key: _token_for(key) for key in dict.fromkeys(yaml_keys)}
    results: dict[str, EffectiveSet] = {}
    pending: dict[str, str] = {}
    for key, token in tokens.items():
        if token == MISSION_TYPE_TOKEN:
            results[key] = EffectiveSet(kind=token, yaml_key=key, resolved=False, reason=_LEDGER)
        elif ArtifactKind.from_operator_token(token).effective_when_absent == "required":
            results[key] = EffectiveSet(kind=token, yaml_key=key, resolved=False, reason=_REQUIRED_ONLY)
        else:
            pending[key] = token
    service: Any = None
    if pending:
        try:
            offering = _load_offering(repo_root, with_service=any(token != _DIRECTIVE for token in pending.values()))
        except _UnresolvableError as exc:
            logger.debug("effective sets for %s unresolved: %s", sorted(pending), exc)
            results.update({key: EffectiveSet(kind=token, yaml_key=key, resolved=False, reason=str(exc)) for key, token in pending.items()})
        else:
            service = offering.service
            ctx = ProjectContext(repo_root=repo_root)
            identity = IdentityIndex.build(repo_root, org_roots=list(offering.org_roots))
            results.update({key: _resolve_one(offering, ctx, token, key, identity, resolution_pass) for key, token in pending.items()})
    ordered = {key: results[key] for key in tokens}
    return _with_fallbacks(repo_root, ordered, service)
