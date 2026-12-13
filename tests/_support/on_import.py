"""Run a callback when a named module is imported, now or later in the test.

The root conftest holds seams that patch application modules for every test
(plain consoles, neutral worktree detection, the provenance sink). Applying one
used to mean importing its module, so every suite imported the application for
setup, including the suites of the layers below it. ``run_when_imported`` lets
such a seam say "patch this module if and when it is loaded": the callback runs
at once when the module is already imported, otherwise right after its first
import completes, wherever in the test that happens. A test that never loads
the module never pays for it, and a test that loads it late still gets the seam
before any of the module's code can be called.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import sys
from collections.abc import Callable, Sequence
from types import ModuleType

Callback = Callable[[ModuleType], None]


class _AfterImport(importlib.abc.MetaPathFinder):
    """Meta-path finder that runs pending callbacks after a module's body ran.

    It finds nothing itself: for a watched name it asks the remaining finders
    for the spec and wraps that spec's loader's ``exec_module``.
    """

    def __init__(self) -> None:
        self.pending: dict[str, list[Callback]] = {}

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None = None,
        target: ModuleType | None = None,
    ) -> importlib.machinery.ModuleSpec | None:
        if fullname not in self.pending:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                break
        else:
            return None
        loader = spec.loader
        if loader is None or not hasattr(loader, "exec_module"):
            return None
        run_body = loader.exec_module

        def exec_module(module: ModuleType) -> None:
            run_body(module)
            for callback in self.pending.pop(fullname, []):
                callback(module)

        # The path finders build a loader per spec, so this shadows the method
        # on this one import's loader only.
        loader.exec_module = exec_module  # type: ignore[method-assign]
        return spec


_finder = _AfterImport()


def run_when_imported(module_name: str, callback: Callback) -> Callable[[], None]:
    """Call ``callback(module)`` now if ``module_name`` is imported, else after its import.

    Returns a function that withdraws a callback that has not run yet; calling
    it after the callback ran, or twice, does nothing.
    """
    module = sys.modules.get(module_name)
    if module is not None:
        callback(module)
        return lambda: None
    if _finder not in sys.meta_path:
        sys.meta_path.insert(0, _finder)
    _finder.pending.setdefault(module_name, []).append(callback)

    def cancel() -> None:
        waiting = _finder.pending.get(module_name)
        if waiting is None:
            return
        if callback in waiting:
            waiting.remove(callback)
        if not waiting:
            del _finder.pending[module_name]

    return cancel
