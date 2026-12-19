from __future__ import annotations

import ast
import functools
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


_BANNED_CALLS = {
    ("datetime", "now"): "datetime.now()",
    ("datetime", "utcnow"): "datetime.utcnow()",
    ("datetime", "today"): "datetime.today()",
    ("datetime", "datetime", "now"): "datetime.datetime.now()",
    ("datetime", "datetime", "utcnow"): "datetime.datetime.utcnow()",
    ("datetime", "datetime", "today"): "datetime.datetime.today()",
    ("date", "today"): "date.today()",
    ("datetime", "date", "today"): "datetime.date.today()",
    ("time", "time"): "time.time()",
}

_ALIASABLE_CLOCK_PATHS = set(_BANNED_CALLS) | {
    ("datetime",),
    ("datetime", "datetime"),
    ("date",),
    ("datetime", "date"),
    ("time",),
}

_AliasMap = dict[tuple[str, ...], tuple[str, ...] | None]
_SHADOWED_PATH = ("<shadowed>",)


def _add_star_import_aliases(
    aliases: _AliasMap,
    module: str | None,
) -> None:
    if module == "time":
        aliases[("time",)] = ("time", "time")
    elif module == "datetime":
        aliases[("datetime",)] = ("datetime", "datetime")
        aliases[("date",)] = ("datetime", "date")


def _add_assignment_aliases(
    scopes: list[_AliasMap],
    scope_for_target: Callable[[tuple[str, ...]], _AliasMap],
    targets: list[ast.expr],
    value: ast.expr,
) -> None:
    if len(targets) == 1 and isinstance(targets[0], ast.Tuple | ast.List) and isinstance(value, ast.Tuple | ast.List):
        for target, element in zip(targets[0].elts, value.elts, strict=False):
            _add_assignment_aliases(scopes, scope_for_target, [target], element)
        return

    source = _alias_source(value, scopes)
    if source not in _ALIASABLE_CLOCK_PATHS:
        for target in targets:
            for target_path in _assignment_target_paths(target):
                target_scope = scope_for_target(target_path)
                _set_shadow(target_scope, target_path)
                _add_inline_field_aliases(target_scope, target_path, value, scopes)
                _add_call_result_field_aliases(target_scope, target_path, value, scopes)
        return
    for target in targets:
        target_path = _attribute_path(target)
        if target_path:
            _set_alias(scope_for_target(target_path), target_path, source)


def _add_inline_field_aliases(
    aliases: _AliasMap,
    target_path: tuple[str, ...],
    value: ast.expr,
    scopes: list[_AliasMap],
) -> None:
    for field_path, source in _call_field_aliases(value, scopes).items():
        if source is not None:
            _set_alias(aliases, (*target_path, *field_path), source)


def _add_call_result_field_aliases(
    aliases: _AliasMap,
    target_path: tuple[str, ...],
    value: ast.expr,
    scopes: list[_AliasMap],
) -> None:
    for field_path, source in _call_result_field_aliases(value, scopes).items():
        if source is not None:
            _set_alias(aliases, (*target_path, *field_path), source)


def _set_alias(scope: _AliasMap, target_path: tuple[str, ...], source: tuple[str, ...]) -> None:
    scope[target_path] = source


def _set_shadow(scope: _AliasMap, target_path: tuple[str, ...]) -> None:
    for alias_path in list(scope):
        if len(alias_path) > len(target_path) and alias_path[: len(target_path)] == target_path:
            del scope[alias_path]
    scope[target_path] = None


def _normalize_alias(
    path: tuple[str, ...],
    scopes: list[_AliasMap],
) -> tuple[str, ...]:
    for scope in reversed(scopes):
        for index in range(len(path), 0, -1):
            prefix = path[:index]
            if prefix not in scope:
                continue
            replacement = scope[prefix]
            if replacement is None:
                return _SHADOWED_PATH
            return replacement + path[index:]
    return path


def _alias_source(node: ast.expr, scopes: list[_AliasMap]) -> tuple[str, ...]:
    if isinstance(node, ast.Call) and _attribute_path(node.func) in {("staticmethod",), ("classmethod",)} and len(node.args) == 1:
        return _normalize_alias(_attribute_path(node.args[0]), scopes)
    if isinstance(node, ast.Lambda):
        source = _lambda_call_source(node, scopes)
        return source or _SHADOWED_PATH
    if isinstance(node, ast.Call):
        source = _normalize_alias(_attribute_path(node.func), scopes)
        if source in _ALIASABLE_CLOCK_PATHS or source in _BANNED_CALLS:
            return source
    return _normalize_alias(_attribute_path(node), scopes)


def _lambda_call_source(node: ast.Lambda, scopes: list[_AliasMap]) -> tuple[str, ...] | None:
    local_scope: _AliasMap = {(name,): None for name in _argument_names(node.args)}
    local_scope.update(_arguments_default_aliases(node.args, scopes))
    lambda_scopes = [*scopes, local_scope]
    if isinstance(node.body, ast.Call):
        source = _normalize_alias(_attribute_path(node.body.func), lambda_scopes)
        if source in _BANNED_CALLS:
            return source
    return None


def _call_field_aliases(node: ast.expr, scopes: list[_AliasMap]) -> _AliasMap:
    if not isinstance(node, ast.Call):
        return {}
    aliases: _AliasMap = {}
    for keyword in node.keywords:
        if keyword.arg is None:
            continue
        source = _alias_source(keyword.value, scopes)
        if source in _ALIASABLE_CLOCK_PATHS or source in _BANNED_CALLS:
            aliases[(keyword.arg,)] = source
    return aliases


def _call_result_field_aliases(node: ast.expr, scopes: list[_AliasMap]) -> _AliasMap:
    if not isinstance(node, ast.Call):
        return {}
    raw_path = _attribute_path(node.func)
    path = _normalize_alias(raw_path, scopes)
    if not raw_path:
        return {}
    aliases: _AliasMap = {}
    prefixes = [raw_path]
    if path and path != _SHADOWED_PATH and path != raw_path:
        prefixes.append(path)
    for scope in scopes:
        for alias_path, source in scope.items():
            if source is None:
                continue
            if source not in _ALIASABLE_CLOCK_PATHS and source not in _BANNED_CALLS:
                continue
            for prefix in prefixes:
                if len(alias_path) > len(prefix) and alias_path[: len(prefix)] == prefix:
                    aliases[alias_path[len(prefix) :]] = source
    return aliases


@lru_cache(maxsize=32_768)
def _function_bound_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names = _argument_names(node.args)
    visitor = _FunctionBindingVisitor()
    for statement in node.body:
        visitor.visit(statement)
    names.update(visitor.names - visitor.global_names - visitor.nonlocal_names)
    return names


def _function_default_aliases(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    scopes: list[_AliasMap],
) -> _AliasMap:
    return _arguments_default_aliases(node.args, scopes)


def _arguments_default_aliases(
    arguments: ast.arguments,
    scopes: list[_AliasMap],
) -> _AliasMap:
    aliases: _AliasMap = {}
    positional_args = (*arguments.posonlyargs, *arguments.args)
    default_offset = len(positional_args) - len(arguments.defaults)
    for arg, default in zip(positional_args[default_offset:], arguments.defaults, strict=False):
        source = _alias_source(default, scopes)
        if source in _ALIASABLE_CLOCK_PATHS:
            aliases[(arg.arg,)] = source

    for arg, kw_default in zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True):
        if kw_default is None:
            continue
        source = _alias_source(kw_default, scopes)
        if source in _ALIASABLE_CLOCK_PATHS:
            aliases[(arg.arg,)] = source
    return aliases


class _FunctionBindingVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: set[str] = set()
        self.global_names: set[str] = set()
        self.nonlocal_names: set[str] = set()

    def visit_Global(self, node: ast.Global) -> None:
        self.global_names.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.nonlocal_names.update(node.names)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.add(alias.asname or alias.name.split(".", 1)[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name != "*":
                self.names.add(alias.asname or alias.name)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.add(node.name)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        del node

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            _add_bound_target_names(target, self.names)
        self.visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        _add_bound_target_names(node.target, self.names)
        if node.value is not None:
            self.visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        _add_bound_target_names(node.target, self.names)
        self.visit(node.value)

    def visit_For(self, node: ast.For) -> None:
        self._visit_for(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_for(node)

    def visit_With(self, node: ast.With) -> None:
        self._visit_with(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self._visit_with(node)

    def _visit_for(self, node: ast.For | ast.AsyncFor) -> None:
        _add_bound_target_names(node.target, self.names)
        self.visit(node.iter)
        for statement in node.body:
            self.visit(statement)
        for statement in node.orelse:
            self.visit(statement)

    def _visit_with(self, node: ast.With | ast.AsyncWith) -> None:
        for item in node.items:
            self.visit(item.context_expr)
            if item.optional_vars is not None:
                _add_bound_target_names(item.optional_vars, self.names)
        for statement in node.body:
            self.visit(statement)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        _add_bound_target_names(node.target, self.names)
        self.visit(node.value)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name is not None:
            self.names.add(node.name)
        for statement in node.body:
            self.visit(statement)


def _argument_names(arguments: ast.arguments) -> set[str]:
    names = {
        arg.arg
        for arg in (
            *arguments.posonlyargs,
            *arguments.args,
            *arguments.kwonlyargs,
        )
    }
    if arguments.vararg is not None:
        names.add(arguments.vararg.arg)
    if arguments.kwarg is not None:
        names.add(arguments.kwarg.arg)
    return names


def _add_bound_target_names(target: ast.expr, names: set[str]) -> None:
    if isinstance(target, ast.Name):
        names.add(target.id)
    elif isinstance(target, ast.Tuple | ast.List):
        for element in target.elts:
            _add_bound_target_names(element, names)


def _assignment_target_paths(target: ast.expr) -> list[tuple[str, ...]]:
    if isinstance(target, ast.Tuple | ast.List):
        paths: list[tuple[str, ...]] = []
        for element in target.elts:
            paths.extend(_assignment_target_paths(element))
        return paths
    target_path = _attribute_path(target)
    if target_path:
        return [target_path]
    return []


def _attribute_path(node: ast.AST) -> tuple[str, ...]:
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.NamedExpr):
        target_path = _attribute_path(current.target)
        if target_path:
            return target_path + tuple(reversed(parts))
    if isinstance(current, ast.Name):
        parts.append(current.id)
    return tuple(reversed(parts))


# ---------------------------------------------------------------------------
# Whole-module call-ban entry point (mission kernel-clock-single-door, WP01b,
# FR-012(b) / SC-001 / C-008).
#
# It flags every banned call anywhere in a module. The assert-scoped scan
# that once lived above it (and ran at collection time) is retired: with no
# exemptions left, a raw clock read inside an ``assert`` is a banned call
# like any other.
#
# The visitor uses only the shared, stateless primitives (``_BANNED_CALLS``,
# ``_ALIASABLE_CLOCK_PATHS``, ``_set_alias``/``_set_shadow``,
# ``_normalize_alias``, ``_attribute_path``, ``_add_assignment_aliases``,
# ``_function_bound_names``/``_function_default_aliases``,
# ``_add_star_import_aliases``) with a plain lexical-scope stack (module +
# one nested scope per function/class body).
#
# HONEST LIMITS (disclosed, not silently patched over):
#   * Cross-statement receiver binding is resolved only within a function's
#     (or the module's) own local alias map -- an alias assigned in one
#     function is invisible in another, and comprehension/lambda-local
#     targets are not separately scoped (they fall through to the enclosing
#     scope). This mirrors ordinary Python scoping closely enough for real
#     call-site shapes; it does not attempt full closure/global resolution.
#   * ``getattr(kernel.clock, "datetime").now()`` yields no attribute chain
#     for ``_attribute_path`` to walk (the receiver is a ``Call`` node, not
#     an ``Attribute``/``Name`` chain) and is an accepted, disclosed
#     residual -- contrived, and it carries no ``datetime`` import for the
#     import-ban to catch either.
#
# THE CRITICAL FIX (plan Sec 1.3): resolving the door re-export
# (``from kernel.clock import datetime; datetime.now()``) requires knowing
# the door module's own dotted name as it would appear in an importer's
# ``from <name> import ...`` statement. Deriving that name via a single
# ``os.path.commonpath`` over a scan spanning ``src/`` + ``tests/`` +
# ``scripts/`` (as ``_collect_import_aliases`` above does for the
# assert-gate, which only ever scans one test tree) collapses the door's
# path to ``src.kernel.clock`` -- a string no real ``from kernel.clock
# import ...`` statement's module name ever equals, silently defeating the
# re-export resolution. ``anchored_module_name`` instead anchors ``src/**``
# at ``src/`` (so ``src/kernel/clock.py`` resolves to ``kernel.clock``)
# before falling back to the repository root for anything else
# (``tests/**``, ``scripts/**``).
REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
DOOR_FILE = SRC_ROOT / "kernel" / "clock.py"


def anchored_module_name(path: Path) -> str | None:
    """Resolve ``path``'s dotted module name, anchored at its own source root.

    Tries the ``src/`` anchor first (so anything under ``src/`` resolves
    relative to ``src/``, never to a wider root that would also cover
    ``tests/``/``scripts/``), then falls back to the repository root. Returns
    ``None`` for a path outside both anchors (e.g. package ``__init__``
    resolving to an empty name).
    """
    resolved = path.resolve()
    for anchor in (SRC_ROOT, REPO_ROOT):
        try:
            relative = resolved.with_suffix("").relative_to(anchor)
        except ValueError:
            continue
        parts = relative.parts
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts) if parts else None
    return None


def door_module_name() -> str:
    """The single door's own dotted module name (``kernel.clock``)."""
    name = anchored_module_name(DOOR_FILE)
    if name is None:
        raise RuntimeError(f"the kernel.clock door file is not resolvable under {SRC_ROOT} or {REPO_ROOT}")
    return name


@functools.lru_cache(maxsize=1)
def _door_exports() -> _AliasMap:
    """The clock-aliasable names ``kernel.clock`` re-exports (e.g. ``datetime``, ``date``).

    Parses the REAL, already-landed ``src/kernel/clock.py`` (WP01a), reading
    ONLY its top-level ``Import``/``ImportFrom`` statements -- deliberately
    NOT ``_WallClockAssertionVisitor`` (tried first; reverted): that visitor's
    function-return-alias propagation (designed so an assert on a *helper
    function* wrapping a wall-clock read is still flagged) walks
    ``now_utc_iso``'s body, sees its ``datetime.now(UTC).isoformat()``
    return expression, and records ``now_utc_iso`` ITSELF as an alias for
    the banned ``datetime.now()`` call -- exactly backwards for a producer
    that is supposed to be safe to call anywhere. A door export, for this
    engine's purposes, is exactly its own module-level import statements;
    the door's helper FUNCTIONS (``now_utc_iso``, and later producers) are
    never aliased here, only its re-exported stdlib names.

    Keeps only the exports whose source is itself a clock-callable path
    (``_ALIASABLE_CLOCK_PATHS``/``_BANNED_CALLS``) -- a door re-export of a
    non-clock-callable name (e.g. ``UTC``, ``timedelta``) is correctly
    dropped: re-exporting a type never creates a sanctioned ``.now()`` path.
    """
    tree = ast.parse(DOOR_FILE.read_text(encoding="utf-8"), filename=str(DOOR_FILE))
    exports: _AliasMap = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module in {"datetime", "time"}:
            for alias in node.names:
                if alias.name == "*":
                    continue
                source = (node.module, alias.name)
                if source in _ALIASABLE_CLOCK_PATHS or source in _BANNED_CALLS:
                    exports[(alias.asname or alias.name,)] = source
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = tuple(alias.name.split("."))
                if parts in _ALIASABLE_CLOCK_PATHS or parts in _BANNED_CALLS:
                    exports[(alias.asname or parts[0],)] = parts
    return exports


@dataclass(frozen=True, order=True)
class WallClockCallViolation:
    """One banned wall-clock call site found by :func:`find_wall_clock_call_violations`.

    Carries no ``path`` -- the caller already knows which file it parsed
    ``tree`` from (mirrors the ``(tree, module_name)`` signature: this
    function is a pure AST-in, violations-out engine; filesystem walking and
    path bookkeeping are the caller's concern, same division of labour as
    ``test_kernel_no_charter_offering_import.py``'s own ``_scan_file``).

    ``suggestion`` is the SC-001 message-mapping guidance (WP15): the
    ``kernel.clock`` producer this call site should migrate to. Computed by
    :func:`_suggested_producer` from the banned call's canonical family
    (``.now``/``.utcnow`` vs ``date.today`` vs ``time.time()``) plus, for the
    ``.now``/``.utcnow`` family, the immediately-chained
    ``.isoformat()``/``.strftime(<literal>)`` call the flagged call feeds
    into, when one is present at the call site.
    """

    line: int
    call: str
    suggestion: str


def find_wall_clock_call_violations(tree: ast.AST, module_name: str) -> list[WallClockCallViolation]:
    """Find every banned wall-clock call (``.now``/``.utcnow``/``.today``/``time.time()``) in ``tree``.

    This walks the WHOLE module -- not just ``assert`` expressions -- and resolves the
    door's re-exported ``datetime``/``date`` names as aliases of the real
    stdlib types (the re-export-bypass form FR-012(b)/SC-001 requires this
    gate to catch).

    ``module_name`` must be the caller's own :func:`anchored_module_name`
    result for the file ``tree`` was parsed from. When it equals
    :func:`door_module_name`, this returns ``[]`` unconditionally: the door
    itself is the one sanctioned holder of these calls (see
    ``src/kernel/clock.py``'s ``now_utc_iso``), and it is scanned by the
    caller like any other file -- the self-exemption lives here, in the
    shared engine, rather than being left to every caller to remember.
    """
    if module_name == door_module_name():
        return []
    visitor = _WholeModuleClockVisitor()
    visitor.visit(tree)
    return sorted(visitor.violations)


#: SC-001 message-mapping (WP15): canonical banned-call family -> suggested
#: kernel.clock producer. Keyed on the CANONICAL (alias-resolved) path, not
#: the as-written receiver text, so ``dt.time()``/``time.time()`` and
#: ``d.now()``/``datetime.now()`` map identically regardless of aliasing.
_EPOCH_CALL: tuple[str, ...] = ("time", "time")
_DATE_TODAY_CALLS: frozenset[tuple[str, ...]] = frozenset({("date", "today"), ("datetime", "date", "today")})
_NOW_FAMILY_CALLS: frozenset[tuple[str, ...]] = frozenset(
    {
        ("datetime", "now"),
        ("datetime", "datetime", "now"),
        ("datetime", "utcnow"),
        ("datetime", "datetime", "utcnow"),
    }
)
_EPOCH_SUGGESTION = "kernel.clock.now_utc().timestamp()"
_DATE_TODAY_SUGGESTION = "kernel.clock.now_utc().date() (or an adjudicated naive-local fix per FR-011)"
_GENERIC_NOW_SUGGESTION = (
    "kernel.clock.now_utc() (or now_utc_iso()/now_utc_stamp()/now_utc_compact_stamp()/now_utc_seconds() for a specific serialization contract)"
)
_UNKNOWN_CALL_SUGGESTION = "the matching kernel.clock producer"

#: The two on-disk stamp contracts the door's producers own (C-003); a
#: ``.strftime(<literal>)`` chained directly onto the flagged call is only
#: mapped when the literal matches one of these EXACTLY -- any other format
#: string falls back to :data:`_GENERIC_NOW_SUGGESTION` rather than guessing.
_STRFTIME_PRODUCER_SUGGESTIONS: dict[str, str] = {
    "%Y-%m-%dT%H:%M:%SZ": "kernel.clock.now_utc_stamp()",
    "%Y%m%dT%H%M%SZ": "kernel.clock.now_utc_compact_stamp()",
}


def _isoformat_producer_suggestion(outer_call: ast.Call) -> str:
    """``.now(...).isoformat(timespec="seconds")`` -> ``now_utc_seconds()``; else ``now_utc_iso()``."""
    for keyword in outer_call.keywords:
        if keyword.arg == "timespec" and isinstance(keyword.value, ast.Constant) and keyword.value.value == "seconds":
            return "kernel.clock.now_utc_seconds()"
    return "kernel.clock.now_utc_iso()"


def _strftime_producer_suggestion(outer_call: ast.Call) -> str | None:
    """``.now(...).strftime(<literal format>)`` -> the matching stamp producer, if the format is recognized."""
    if not outer_call.args:
        return None
    fmt_arg = outer_call.args[0]
    if isinstance(fmt_arg, ast.Constant) and isinstance(fmt_arg.value, str):
        return _STRFTIME_PRODUCER_SUGGESTIONS.get(fmt_arg.value)
    return None


class _WholeModuleClockVisitor(ast.NodeVisitor):
    """Whole-module banned-call scanner. See the module-level engine docstring above."""

    def __init__(self) -> None:
        self.scopes: list[_AliasMap] = [{}]
        self.violations: list[WallClockCallViolation] = []
        #: Ancestor stack (root-to-current), maintained by the overridden
        #: :meth:`visit` below -- exists ONLY so :meth:`_chained_attribute_call`
        #: can look one/two levels up from a flagged call to detect an
        #: immediately-chained ``.isoformat()``/``.strftime(...)`` for the
        #: SC-001 message-mapping suggestion. Nothing else in this visitor
        #: reads it.
        self._parent_stack: list[ast.AST] = []

    @property
    def scope(self) -> _AliasMap:
        return self.scopes[-1]

    def visit(self, node: ast.AST) -> None:
        self._parent_stack.append(node)
        try:
            super().visit(node)
        finally:
            self._parent_stack.pop()

    def _chained_attribute_call(self, call_node: ast.Call) -> tuple[str, ast.Call] | None:
        """If ``call_node`` is immediately followed by ``.<attr>(...)``, return ``(attr, outer_call)``."""
        stack = self._parent_stack
        if len(stack) < 3 or stack[-1] is not call_node:
            return None
        parent, grandparent = stack[-2], stack[-3]
        if isinstance(parent, ast.Attribute) and parent.value is call_node and isinstance(grandparent, ast.Call) and grandparent.func is parent:
            return parent.attr, grandparent
        return None

    def _suggested_producer(self, call_node: ast.Call, canonical: tuple[str, ...]) -> str:
        """SC-001 message mapping: the kernel.clock producer this violation should migrate to."""
        if canonical == _EPOCH_CALL:
            return _EPOCH_SUGGESTION
        if canonical in _DATE_TODAY_CALLS:
            return _DATE_TODAY_SUGGESTION
        if canonical in _NOW_FAMILY_CALLS:
            chained = self._chained_attribute_call(call_node)
            if chained is not None:
                attr_name, outer_call = chained
                if attr_name == "isoformat":
                    return _isoformat_producer_suggestion(outer_call)
                if attr_name == "strftime":
                    stamp_suggestion = _strftime_producer_suggestion(outer_call)
                    if stamp_suggestion is not None:
                        return stamp_suggestion
            return _GENERIC_NOW_SUGGESTION
        return _UNKNOWN_CALL_SUGGESTION

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            parts = tuple(alias.name.split("."))
            dotted = ".".join(parts)
            target_path = (alias.asname,) if alias.asname else parts
            if dotted == door_module_name():
                self._bind_door_export(target_path)
            elif parts and parts[0] in {"datetime", "time"}:
                _set_alias(self.scope, (alias.asname or parts[0],), parts)
            else:
                _set_shadow(self.scope, (alias.asname or parts[0],))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == door_module_name():
            self._bind_from_door_import(node.names)
            return
        if node.module not in {"datetime", "time"}:
            for alias in node.names:
                if alias.name == "*":
                    _set_shadow(self.scope, ("datetime",))
                    _set_shadow(self.scope, ("time",))
                else:
                    _set_shadow(self.scope, (alias.asname or alias.name,))
            return
        for alias in node.names:
            if alias.name == "*":
                _add_star_import_aliases(self.scope, node.module)
                continue
            _set_alias(self.scope, (alias.asname or alias.name,), (node.module, alias.name))

    def _bind_door_export(self, target_path: tuple[str, ...]) -> None:
        _set_shadow(self.scope, target_path)
        for export_path, export_source in _door_exports().items():
            if export_source is not None:
                _set_alias(self.scope, (*target_path, *export_path), export_source)

    def _bind_from_door_import(self, aliases: list[ast.alias]) -> None:
        exports = _door_exports()
        for alias in aliases:
            if alias.name == "*":
                for export_path, source in exports.items():
                    if source is not None:
                        _set_alias(self.scope, export_path, source)
                continue
            target_name = alias.asname or alias.name
            source = exports.get((alias.name,))
            if source is not None:
                _set_alias(self.scope, (target_name,), source)
            else:
                _set_shadow(self.scope, (target_name,))

    def visit_Assign(self, node: ast.Assign) -> None:
        _add_assignment_aliases(self.scopes, lambda _target: self.scope, node.targets, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            _add_assignment_aliases(self.scopes, lambda _target: self.scope, [node.target], node.value)
        self.generic_visit(node)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        _add_assignment_aliases(self.scopes, lambda _target: self.scope, [node.target], node.value)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        raw_path = _attribute_path(node.func)
        canonical = _normalize_alias(raw_path, self.scopes) if raw_path else ()
        if raw_path and canonical in _BANNED_CALLS:
            # Mirrors `_AssertCallVisitor.visit_Call` above: `_BANNED_CALLS`
            # membership (via the normalized/alias-resolved path) is the
            # ban CHECK, but the reported `call` text is the literal,
            # as-written receiver -- e.g. `d.now()` for the variable-split
            # form, not the canonical `datetime.now()` it resolves to. This
            # is what makes the violation message greppable against the
            # actual source line. `suggestion` (SC-001) is keyed on the
            # CANONICAL path instead, so an aliased/variable-split call still
            # gets the correct producer recommendation.
            self.violations.append(
                WallClockCallViolation(
                    line=node.lineno,
                    call=f"{'.'.join(raw_path)}()",
                    suggestion=self._suggested_producer(node, canonical),
                )
            )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function_like(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function_like(node)

    def _visit_function_like(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)):
            self.visit(default)
        local_scope: _AliasMap = {(name,): None for name in _function_bound_names(node)}
        local_scope.update(_function_default_aliases(node, self.scopes))
        self.scopes.append(local_scope)
        try:
            for statement in node.body:
                self.visit(statement)
        finally:
            self.scopes.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            self.visit(base)
        self.scopes.append({})
        try:
            for statement in node.body:
                self.visit(statement)
        finally:
            self.scopes.pop()
