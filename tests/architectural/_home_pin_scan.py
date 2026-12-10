"""Scanner for hand-rolled ``SPEC_KITTY_HOME`` pins in test code (#3121).

:func:`discover` returns every definition under a root that pins ``SPEC_KITTY_HOME`` to
``tmp_path / "home"`` and takes both ``tmp_path`` and ``monkeypatch`` (or the
``canonical_home`` fixture). ``tests/architectural/test_spec_kitty_home_pin_guard.py`` holds
that set to the one canonical fixture.

Two parts are shared with ``tests/architectural/_global_state_scan.py``:
:func:`parse_module`, which propagates ``SyntaxError`` so an unparsable file is never
silently dropped from a scan, and :func:`find_write_sites`, the receiver-agnostic finder of
environment writes for one key.

No ``subprocess`` and no git surface live here.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from tests.architectural._ratchet_keys import ContentDescriptor, composite_key

__all__ = [
    "MemberKey",
    "Kind",
    "HomePartition",
    "Member",
    "Attribution",
    "WriteSite",
    "WriteForm",
    "DuplicateMemberKeyError",
    "NEEDLE",
    "HOME_KEY",
    "TMP_PATH",
    "TMP_PATH_HOME",
    "TMP_PATH_USER_HOME",
    "OWNER_PARAM_NAMES",
    "SILHOUETTE",
    "enumerate_py_files",
    "byte_prefilter",
    "parse_module",
    "find_write_sites",
    "collect_bindings",
    "module_level_bindings",
    "resolve_value",
    "def_chain",
    "def_params",
    "def_kind",
    "normalise_params",
    "key_member",
    "member_key",
    "discover",
    "bindings_for_site",
]


#: Raw bytes the mandatory pre-filter looks for (FR-002) — and the module's canonical form of
#: the key.
#:
#: **The byte form is primary deliberately, and this is a recorded finding.** SC-002b asserts
#: that the population of **assignment-bound string constants valued** ``"SPEC_KITTY_HOME"``
#: across ``src/`` ∪ ``tests/`` is **0** (against 229 literal occurrences in 98 files). A module
#: constant written the obvious way — ``NEEDLE = "SPEC_KITTY_HOME"`` — would make this file the
#: **first** such binding in the repository and falsify that population in the very module that
#: ships its assertion: the FR-009 "the guard's own artefact lands inside the guard's own
#: population" shape, operating on SC-002b instead of on the walk. The pre-filter needs the bytes
#: and the literal-key matcher needs the text, so the bytes are held and the text derived.
NEEDLE_BYTES = b"SPEC_KITTY_HOME"


#: The environment variable whose pinning defines membership.
NEEDLE = NEEDLE_BYTES.decode("utf-8")


#: The path-qualified 3-tuple row identity: ``(rel_path, enclosing_qualname, token_line)``.
#: Formed **at the write site** from the already-parsed source (C-012(0)/(1)); the primitive
#: ``composite_key`` returns only the trailing 2-tuple, so the composition is spelled out
#: explicitly — comparing the two directly is a ``mypy --strict`` type error (C-012(0a)).
MemberKey = tuple[str, str, str]


#: The shape axis, read **at the keyed (outermost satisfying) def**, never at the innermost
#: (C-004). Retained only for the rename signature.
Kind = Literal["fixture", "test-body", "helper"]


#: The effect axis (FR-003), derived from ``HOME`` writes in the member's own scope chain.
HomePartition = Literal["A", "B1", "B2", "other"]


@dataclass(frozen=True)
class Member:
    """One discovered member of the ``SPEC_KITTY_HOME`` behaviour class.

    ``key`` is the identity and the only field every set operation in the Mission runs over.
    ``lineno`` is **explicitly non-authoritative** (``_sole_door_scan.py:87-89``) — carried
    because ``normalized_token_line`` takes only four distinct values across the class, so
    without it a maintainer cannot reach the site. It is never part of ``key``.
    """

    key: MemberKey
    lineno: int
    home_partition: HomePartition
    relpath: str
    kind: Kind
    params: frozenset[str]
    resolved_value: str | None


def enumerate_py_files(root: Path) -> list[Path]:
    """Every ``.py`` file under ``root``. **Never narrowed** — not by directory, not by filename.

    C-003 states that narrowing by directory or filename qualifies under neither carve-out form,
    and NFR-001 explicitly permits raising the budget but never narrowing the walk. SC-007 asserts
    this set against an ``rglob`` written inline in the test, with the count reported and not
    asserted.
    """
    return sorted(root.rglob("*.py"))


def byte_prefilter(paths: Iterable[Path]) -> list[Path]:
    """Files whose raw bytes contain ``b"SPEC_KITTY_HOME"``.

    **Mandatory, not an optimisation** (FR-002). Kept deliberately separate from the walk so the
    walk stays assertable while the parse set shrinks. Its over-selection premise — that the env
    key is a literal at the call site — is not assumed here: it ships as SC-002b's empty-set
    assertion with a positive control.
    """
    return [path for path in paths if NEEDLE_BYTES in path.read_bytes()]


def parse_module(path: Path) -> ast.Module:
    """Parse ``path``. **Propagates ``SyntaxError``** (SC-013).

    Every consumer of this module parses through it, so no scan silently drops a file it
    cannot read.
    """
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


#: The second environment variable the walk resolves. It decides ``home_partition`` (FR-003),
#: never membership.
HOME_KEY = "HOME"


#: Symbolic stand-in for the per-test temporary directory in a resolved value. Values are
#: compared as strings against these symbols, so a synthetic tree and the real tree are
#: comparable without either one running.
TMP_PATH = "<tmp_path>"


#: The value that makes a write site a member.
TMP_PATH_HOME = f"{TMP_PATH}/home"


#: Partition B2's value.
TMP_PATH_USER_HOME = f"{TMP_PATH}/user-home"


#: Parameter names counting as ``tmp_path`` for both the silhouette and value resolution, so a
#: definition that requests the canonical fixture and then repeats its pin is still seen.
OWNER_PARAM_NAMES: frozenset[str] = frozenset({"tmp_path", "canonical_home", "runtime_home"})


#: The silhouette the enclosing scope chain's parameter UNION must contain — a superset test,
#: never arity-exact and never order-sensitive (C-004).
SILHOUETTE: frozenset[str] = frozenset({"tmp_path", "monkeypatch"})


#: The three write forms. Receiver-agnostic: ``setenv`` covers the attribute-receiver call, the
#: bare-name call and the ``with … as mp`` receiver alike, because it is tested **on the call**.
WriteForm = Literal["setenv", "environ-assign", "setdefault"]


_SETENV_NAMES: frozenset[str] = frozenset({"setenv"})


_SETDEFAULT_NAMES: frozenset[str] = frozenset({"setdefault"})


_UNWRAP_CALLS: frozenset[str] = frozenset({"str", "fspath"})


@dataclass(frozen=True)
class WriteSite:
    """One environment-variable write, in the receiver-agnostic three-form sense of §0.8."""

    lineno: int
    form: WriteForm
    key: str
    value: ast.expr
    bare_receiver: bool


def find_write_sites(tree: ast.Module, *, key: str) -> list[WriteSite]:
    """Every write of ``key`` in ``tree``. **One implementation, two keys; never a second finder.**

    Called with ``key="SPEC_KITTY_HOME"`` for membership and ``key="HOME"`` for
    ``home_partition``. The three forms are matched **on the call**, never on the receiver:
    ``setenv`` as an attribute *or* a bare name, ``os.environ[…] = `` / ``environ[…] = ``, and
    ``.setdefault(…, …)``.

    **Receiver-agnosticism is the load-bearing property**, and the bare-name case is what catches
    its loss: a receiver-*qualified* matcher drops ``:1165`` and biases the gate's ``r`` toward
    *proceed*. (The earlier claim that ``withitem`` receiver *binding* is what admits ``:1165``
    was measured FALSE and struck — removing that binding entirely still finds all 40 members.)
    """
    sites: list[WriteSite] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            site = _call_write_site(node, key)
        elif isinstance(node, ast.Assign):
            site = _assign_write_site(node, key)
        else:
            continue
        if site is not None:
            sites.append(site)
    return sorted(sites, key=lambda site: (site.lineno, site.form))


def _callee_name(func: ast.expr) -> tuple[str, bool] | None:
    """``(called name, is_bare_name)`` for an attribute or bare-name callee, else ``None``."""
    if isinstance(func, ast.Attribute):
        return (func.attr, False)
    if isinstance(func, ast.Name):
        return (func.id, True)
    return None


def _literal_key_matches(node: ast.expr, key: str) -> bool:
    """``True`` when ``node`` is the string literal ``key``.

    A non-literal key is deliberately not matched: the pre-filter's soundness premise is that the
    env key is a literal at the call site, and SC-002b is the executable check that falsifies it
    the day it stops being true — never a widening improvised here.
    """
    return isinstance(node, ast.Constant) and node.value == key


def _call_write_site(node: ast.Call, key: str) -> WriteSite | None:
    """``setenv`` / ``setdefault`` calls, receiver-agnostic, with a literal ``key`` first arg."""
    callee = _callee_name(node.func)
    if callee is None or len(node.args) < 2:
        return None
    name, bare = callee
    if name in _SETENV_NAMES:
        form: WriteForm = "setenv"
    elif name in _SETDEFAULT_NAMES:
        form = "setdefault"
    else:
        return None
    if not _literal_key_matches(node.args[0], key):
        return None
    return WriteSite(node.lineno, form, key, node.args[1], bare)


def _assign_write_site(node: ast.Assign, key: str) -> WriteSite | None:
    """``os.environ[key] = …`` / ``environ[key] = …``, receiver-agnostic on the mapping name."""
    for target in node.targets:
        if not isinstance(target, ast.Subscript):
            continue
        base = target.value
        if isinstance(base, ast.Attribute):
            base_name, bare = base.attr, False
        elif isinstance(base, ast.Name):
            base_name, bare = base.id, True
        else:
            continue
        if base_name != "environ" or not _literal_key_matches(target.slice, key):
            continue
        return WriteSite(node.lineno, "environ-assign", key, node.value, bare)
    return None


def collect_bindings(scope: ast.AST) -> dict[str, ast.expr]:
    """**Single-assignment** bindings inside ``scope``: ``name -> value expression``.

    A name bound more than once *within the scope* is dropped rather than guessed at — an
    ambiguous binding is unresolvable, and ``None`` never matches anything. Receivers bound by a
    ``with … as`` item bind here too, not only ``ast.Assign``.

    **``scope`` is a parameter, and that is load-bearing.** Collected file-wide, the single-
    assignment rule is wrong in the direction that loses members: measured, ``home = tmp_path /
    "home"`` recurs once per test function across ``tests/upgrade/test_compat.py``,
    ``tests/upgrade/migrations/test_m_0_6_7_ensure_missions.py`` and three sibling modules, so a
    file-wide count sees it "multiply assigned", drops the binding, and silently discovers **33
    members instead of 40**. Single assignment is a *local* property; :func:`discover` collects
    it over the write site's own outermost enclosing ``def``.
    """
    counts: dict[str, int] = {}
    values: dict[str, ast.expr] = {}
    for node in ast.walk(scope):
        for name, value in _binding_pairs(node):
            counts[name] = counts.get(name, 0) + 1
            values[name] = value
    return {name: value for name, value in values.items() if counts[name] == 1}


def module_level_bindings(tree: ast.Module) -> dict[str, ast.expr]:
    """Single-assignment bindings at module top level — never those nested inside a ``def``."""
    counts: dict[str, int] = {}
    values: dict[str, ast.expr] = {}
    for statement in tree.body:
        for name, value in _binding_pairs(statement):
            counts[name] = counts.get(name, 0) + 1
            values[name] = value
    return {name: value for name, value in values.items() if counts[name] == 1}


def _binding_pairs(node: ast.AST) -> list[tuple[str, ast.expr]]:
    """``(name, value)`` pairs a single node binds, for the three binding statements modelled."""
    if isinstance(node, ast.Assign):
        return [
            (target.id, node.value) for target in node.targets if isinstance(target, ast.Name)
        ]
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [(node.target.id, node.value)] if isinstance(node.target, ast.Name) else []
    if isinstance(node, ast.withitem) and isinstance(node.optional_vars, ast.Name):
        return [(node.optional_vars.id, node.context_expr)]
    return []


def resolve_value(node: ast.AST, bindings: Mapping[str, ast.AST]) -> str | None:
    """Resolve a value expression to a symbolic path string, or ``None`` when unresolvable.

    Eight forms, not four: unwraps ``str`` / ``Path`` / ``os.fspath`` / ``joinpath``, joins
    f-strings, and — added by FR-001's widening — resolves ``os.path.join``, ``%``-format,
    ``.format()`` and ``+`` concatenation. **``None`` is unresolvable and never matches
    anything**, which is asserted rather than assumed.
    """
    return _resolve(node, bindings, frozenset())


def _resolve(node: ast.AST, bindings: Mapping[str, ast.AST], seen: frozenset[str]) -> str | None:
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name):
        return _resolve_name(node, bindings, seen)
    if isinstance(node, ast.JoinedStr):
        return _resolve_joined(node, bindings, seen)
    if isinstance(node, ast.Call):
        return _resolve_call(node, bindings, seen)
    if isinstance(node, ast.BinOp):
        return _resolve_binop(node, bindings, seen)
    return None


def _resolve_name(
    node: ast.Name, bindings: Mapping[str, ast.AST], seen: frozenset[str]
) -> str | None:
    if node.id in OWNER_PARAM_NAMES:
        return TMP_PATH
    bound = bindings.get(node.id)
    if bound is None or node.id in seen:
        return None
    return _resolve(bound, bindings, seen | {node.id})


def _resolve_joined(
    node: ast.JoinedStr, bindings: Mapping[str, ast.AST], seen: frozenset[str]
) -> str | None:
    parts: list[str] = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            parts.append(value.value)
            continue
        if not isinstance(value, ast.FormattedValue):
            return None
        resolved = _resolve(value.value, bindings, seen)
        if resolved is None:
            return None
        parts.append(resolved)
    return "".join(parts)


def _resolve_call(
    node: ast.Call, bindings: Mapping[str, ast.AST], seen: frozenset[str]
) -> str | None:
    callee = _callee_name(node.func)
    if callee is None:
        return None
    name = callee[0]
    if name in _UNWRAP_CALLS:
        return _resolve(node.args[0], bindings, seen) if node.args else None
    if name == "Path":
        return _join_path_parts(node.args, bindings, seen, base=None)
    if name == "joinpath" and isinstance(node.func, ast.Attribute):
        base = _resolve(node.func.value, bindings, seen)
        return None if base is None else _join_path_parts(node.args, bindings, seen, base=base)
    if name == "join" and isinstance(node.func, ast.Attribute) and _is_os_path(node.func.value):
        return _join_path_parts(node.args, bindings, seen, base=None)
    if name == "format" and isinstance(node.func, ast.Attribute):
        template = _resolve(node.func.value, bindings, seen)
        return _apply_braces(template, node.args, bindings, seen)
    return None


def _is_os_path(node: ast.expr) -> bool:
    """``True`` for the ``os.path`` (or bare ``path``) receiver of ``os.path.join``."""
    if isinstance(node, ast.Attribute):
        return node.attr == "path"
    return isinstance(node, ast.Name) and node.id == "path"


def _resolve_binop(
    node: ast.BinOp, bindings: Mapping[str, ast.AST], seen: frozenset[str]
) -> str | None:
    left = _resolve(node.left, bindings, seen)
    if left is None:
        return None
    if isinstance(node.op, ast.Div):
        right = _resolve(node.right, bindings, seen)
        return None if right is None else _path_join(left, right)
    if isinstance(node.op, ast.Add):
        right = _resolve(node.right, bindings, seen)
        return None if right is None else left + right
    if isinstance(node.op, ast.Mod):
        operands = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
        return _apply_percent(left, operands, bindings, seen)
    return None


def _path_join(base: str, part: str) -> str:
    if part.startswith("/") or not base:
        return part
    return f"{base.rstrip('/')}/{part}"


def _join_path_parts(
    args: Sequence[ast.expr],
    bindings: Mapping[str, ast.AST],
    seen: frozenset[str],
    *,
    base: str | None,
) -> str | None:
    joined = base
    for arg in args:
        resolved = _resolve(arg, bindings, seen)
        if resolved is None:
            return None
        joined = resolved if joined is None else _path_join(joined, resolved)
    return joined


def _apply_braces(
    template: str | None,
    args: Sequence[ast.expr],
    bindings: Mapping[str, ast.AST],
    seen: frozenset[str],
) -> str | None:
    if template is None:
        return None
    result = template
    for arg in args:
        resolved = _resolve(arg, bindings, seen)
        if resolved is None or "{}" not in result:
            return None
        result = result.replace("{}", resolved, 1)
    return result


def _apply_percent(
    template: str,
    operands: Sequence[ast.expr],
    bindings: Mapping[str, ast.AST],
    seen: frozenset[str],
) -> str | None:
    result = template
    for operand in operands:
        resolved = _resolve(operand, bindings, seen)
        if resolved is None or "%s" not in result:
            return None
        result = result.replace("%s", resolved, 1)
    return result


FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


class DuplicateMemberKeyError(RuntimeError):
    """Two members produced a byte-identical :data:`MemberKey`.

    **The 3-tuple is not injective over the 191 walked write sites** — 190 distinct, one live
    collision class of two at ``tests/paths/test_runtime_root_spec_kitty_home.py:91,93``: one
    definition carrying the full silhouette, two ``setenv`` sites, one key, because
    ``normalized_token_line`` strips the string literals that distinguish them.

    **At MEMBER level the population is 0, and the earlier wording here overstated it.**
    Measured: 40 members, 40 distinct keys, **0 collision classes**. The two sites above are
    non-members only because they resolve to ``tmp_path/"one"`` and ``tmp_path/"two"`` — one
    string literal away from being two members with one key, in a file named
    ``test_runtime_root_spec_kitty_home.py``. So this exception guards a population-0 case whose
    counterexample is one edit away, which is exactly why it must raise rather than deduplicate;
    the positive control that proves it bites is real and ships in the limb tests.
    """


@dataclass(frozen=True)
class Attribution:
    """The result of the silhouette pass. **It carries no key** — see the note below.

    **Recorded deviation from the contract's public-surface listing, raised rather than silently
    repaired.** The contract lists ``key_member(site, chain) -> Member | None``, but a ``Member``
    carries ``relpath`` and a source-derived ``MemberKey`` and neither ``WriteSite`` nor the
    ``chain`` can supply them — while C-012(5) independently requires the key to be formed *at
    the boundary*, "never inside the write-site finder or the silhouette keyer". The two cannot
    both hold. C-012 is spec-normative, so the positional signature is kept exactly and the
    return type is narrowed to this attribution record; :func:`discover` composes the ``Member``
    (and its key, through the single builder :func:`member_key`) at the boundary.
    """

    lineno: int
    keyed_index: int
    kind: Kind
    params: frozenset[str]


def def_chain(tree: ast.Module, lineno: int) -> tuple[FunctionNode, ...]:
    """The enclosing ``def``/``async def`` chain containing ``lineno``, **outermost first**."""
    enclosing = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.lineno <= lineno <= (node.end_lineno or node.lineno)
    ]
    return tuple(sorted(enclosing, key=lambda node: node.lineno))


def def_params(node: FunctionNode) -> frozenset[str]:
    """A def's parameter names, leading ``self``/``cls`` stripped."""
    args = node.args
    positional = [arg.arg for arg in (*args.posonlyargs, *args.args)]
    if positional and positional[0] in {"self", "cls"}:
        positional = positional[1:]
    return frozenset(positional) | {arg.arg for arg in args.kwonlyargs}


def normalise_params(params: frozenset[str]) -> frozenset[str]:
    """FR-010: a parameter naming the canonical owner counts as ``tmp_path``."""
    return frozenset("tmp_path" if name in OWNER_PARAM_NAMES else name for name in params)


def def_kind(node: FunctionNode) -> Kind:
    """The SHAPE label, read at whichever def the caller attributes to."""
    if any(_decorator_name(item) == "fixture" for item in node.decorator_list):
        return "fixture"
    return "test-body" if node.name.startswith("test") else "helper"


def _decorator_name(node: ast.expr) -> str | None:
    target = node.func if isinstance(node, ast.Call) else node
    if isinstance(target, ast.Attribute):
        return target.attr
    return target.id if isinstance(target, ast.Name) else None


def key_member(site: WriteSite, chain: Sequence[ast.AST]) -> Attribution | None:
    """Attribute a write site to the **OUTERMOST** def whose accumulated silhouette is satisfied.

    **Identity and attribution are separate and they disagree** (C-012). This function does
    *attribution* only: the silhouette is evaluated over the **union of the enclosing chain's
    parameter sets** (leading ``self``/``cls`` stripped, superset test), and membership, ``kind``
    and the rename signature's parameter set are all read at the outermost def at which that
    union first satisfies the silhouette. **That def is NOT in the key** — the key's qualname
    component is the *innermost* write-site qualname, which is what the C-011 anchor matches
    (symmetric difference 0; keying at the attributed def gives 2, both at ``:1165``).

    C-004 is therefore mechanised by the ``kind`` **distribution** rather than by the key set:
    see :func:`kind_distribution`.
    """
    defs = tuple(node for node in chain if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
    if not defs:
        return None
    accumulated: frozenset[str] = frozenset()
    for index, node in enumerate(defs):
        accumulated |= normalise_params(def_params(node))
        if accumulated >= SILHOUETTE:
            union = frozenset().union(*(normalise_params(def_params(d)) for d in defs))
            return Attribution(site.lineno, index, def_kind(node), union)
    return None


def member_key(relpath: str, source: str, lineno: int) -> MemberKey:
    """**The single key builder**, called at the boundary and nowhere else.

    ``MemberKey = (relpath_posix, *composite_key(source, lineno))``. The composition is spelled
    out because the types differ: the repository primitive returns ``tuple[str, str]``, so
    comparing it to a ``MemberKey`` is a ``mypy --strict`` type error, not merely a wrong
    assertion (C-012(0a)).

    ``source`` is the text :func:`discover` **already holds**, never a re-read: ``anchoring.py``
    ``:192-195`` swallows ``SyntaxError`` and returns ``"<module>"``, so re-reading would
    silently degrade a broken file and leave SC-013's guarantee holding only on the
    :func:`parse_module` path. ``composite_key_from_file`` is for the independent live
    recomputation only, where the file is known-parseable. Not re-reading also saves a measured
    0.19 s per pass.
    """
    return (relpath, *composite_key(source, lineno))


@dataclass(frozen=True)
class _SiteRecord:
    """One member site with everything both consumers of the pass need. Internal."""

    relpath: str
    source: str
    site: WriteSite
    chain: tuple[FunctionNode, ...]
    attribution: Attribution
    resolved_value: str
    home_partition: HomePartition


def _scan_records(root: Path, prefilter: bool) -> Iterator[_SiteRecord]:
    """The single pass both :func:`discover` and :func:`kind_distribution` consume."""
    paths = enumerate_py_files(root)
    for path in byte_prefilter(paths) if prefilter else paths:
        source = path.read_text(encoding="utf-8")
        tree = parse_module(path)
        module_bindings = module_level_bindings(tree)
        home_sites = find_write_sites(tree, key=HOME_KEY)
        relpath = path.relative_to(root).as_posix()
        for site in find_write_sites(tree, key=NEEDLE):
            record = _record_for(site, tree, module_bindings, home_sites, relpath, source)
            if record is not None:
                yield record


def _record_for(
    site: WriteSite,
    tree: ast.Module,
    module_bindings: Mapping[str, ast.expr],
    home_sites: Sequence[WriteSite],
    relpath: str,
    source: str,
) -> _SiteRecord | None:
    chain = def_chain(tree, site.lineno)
    attribution = key_member(site, chain)
    if attribution is None:
        return None
    bindings = bindings_for_site(tree, site, module_bindings)
    resolved = resolve_value(site.value, bindings)
    if resolved != TMP_PATH_HOME:
        return None
    partition = _home_partition(chain, home_sites, bindings)
    return _SiteRecord(relpath, source, site, chain, attribution, resolved, partition)


def _home_partition(
    chain: Sequence[FunctionNode],
    home_sites: Sequence[WriteSite],
    bindings: Mapping[str, ast.expr],
) -> HomePartition:
    """The EFFECT axis, over the member's **own scope chain** (FR-003).

    A member's scope chain lies entirely within one file, so every ``HOME`` write that can change
    its partition sits in the same file as its ``SPEC_KITTY_HOME`` write — a byte-hit file by
    construction. That is the pre-filter's soundness argument for the second variable, stated
    rather than assumed; widening the pre-filter is not permitted as a substitute for it.
    """
    outer = chain[0]
    start, end = outer.lineno, outer.end_lineno or outer.lineno
    inside = [site for site in home_sites if start <= site.lineno <= end]
    if not inside:
        return "A"
    last = max(inside, key=lambda site: site.lineno)
    value = resolve_value(last.value, bindings)
    if value == TMP_PATH_HOME:
        return "B1"
    return "B2" if value == TMP_PATH_USER_HOME else "other"


def discover(root: Path, *, prefilter: bool = True) -> set[Member]:
    """The whole pass: **both** variables resolved, ``home_partition`` attached, keys at the boundary.

    Root-parameterised (FR-009) so every guard behaviour is exercisable against a synthetic tree
    without editing a real test module, and prefilter-parameterised so OD-002 form (a) is one
    classifier called twice rather than two implementations agreeing with each other.

    **Asserts exactly-one over its own output** using the repository's D-1 rule
    (``assert_descriptor_unique_within_qualname`` / ``ContentDescriptor.occurrence``): if two
    members ever produce the same key the pass RAISES :class:`DuplicateMemberKeyError` rather
    than silently deduplicating.
    """
    keyed: list[tuple[MemberKey, _SiteRecord]] = [
        (member_key(record.relpath, record.source, record.site.lineno), record)
        for record in _scan_records(root, prefilter)
    ]
    _assert_exactly_one(keyed)
    return {
        Member(
            key=key,
            lineno=record.site.lineno,
            home_partition=record.home_partition,
            relpath=record.relpath,
            kind=record.attribution.kind,
            params=record.attribution.params,
            resolved_value=record.resolved_value,
        )
        for key, record in keyed
    }


def _assert_exactly_one(keyed: Sequence[tuple[MemberKey, _SiteRecord]]) -> None:
    """The D-1 "exactly-one, never ≥1" rule, applied **over discover's own output**.

    **Recorded deviation, raised rather than silently repaired.** C-012(5) names
    ``assert_descriptor_unique_within_qualname`` as the mechanism; applied literally — resolving
    each member's ``(qualname, token_substring)`` against its *file* — that primitive asserts a
    **different and measurably false** predicate. Measured on the real tree it raises at
    ``tests/cli/commands/test_sync_commands.py`` inside ``_isolated_home``, where three
    consecutive ``monkeypatch.setenv`` calls (``SPEC_KITTY_HOME``, ``HOME``, ``LOCALAPPDATA``)
    share one normalized token line because ``code_tokens_by_line`` strips string literals — and
    **only one of the three is a member**. Source-scoped uniqueness is therefore not the property
    C-012(5) asks for; the property is *"if two **members** ever produce the same key the guard
    reds rather than silently deduplicating"*, which is this check. ``ContentDescriptor`` is kept
    as the diagnostic vehicle so the failure is reported in the repository's own idiom.
    """
    counts: dict[MemberKey, list[int]] = {}
    for key, record in keyed:
        counts.setdefault(key, []).append(record.site.lineno)
    collisions = sorted((key, lines) for key, lines in counts.items() if len(lines) > 1)
    if not collisions:
        return
    detail = "; ".join(
        repr(
            ContentDescriptor(
                rel_path=key[0],
                qualname=key[1],
                token_substring=key[2],
                occurrence=len(lines),
                rationale=f"R1a home-pin member identity collision at lines {sorted(lines)}",
            )
        )
        for key, lines in collisions
    )
    raise DuplicateMemberKeyError(
        f"{len(collisions)} MemberKey collision class(es) among discovered members — a future "
        f"collision must red here rather than silently deduplicate (C-012(5)): {detail}"
    )


def bindings_for_site(
    tree: ast.Module, site: WriteSite, module_bindings: Mapping[str, ast.expr]
) -> dict[str, ast.expr]:
    """Module-level bindings overlaid with the site's own outermost enclosing ``def`` scope.

    **One assembler, used by both consumers.** ``discover`` and the inert-registry matchers need
    identical binding scope; two copies of this two-line merge is exactly the drift shape
    ``_sole_door_scan.py:13-27`` records as a live incident, at the smallest possible scale.
    """
    chain = def_chain(tree, site.lineno)
    scope: ast.AST = chain[0] if chain else tree
    return {**module_bindings, **collect_bindings(scope)}
