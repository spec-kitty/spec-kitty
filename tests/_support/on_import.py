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
from typing import Any

Callback = Callable[[ModuleType], None]


class AfterExecLoader(importlib.abc.Loader):
    """Run the real loader, then ``after``. Everything else is the real loader's.

    Shared with the charter working-directory tripwire
    (``tests/_support/charter_cwd_tripwire.py``), which re-arms its watch the
    same way.
    """

    def __init__(self, inner: importlib.abc.Loader, after: Callable[[], None]) -> None:
        self._inner = inner
        self._after = after

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType | None:
        return self._inner.create_module(spec)

    def exec_module(self, module: ModuleType) -> None:
        try:
            self._inner.exec_module(module)
        finally:
            self._hand_back_real_loader(module)
        self._after()

    def _hand_back_real_loader(self, module: ModuleType) -> None:
        """Point the module and its spec at the real loader again, so this proxy does not outlive the import."""
        spec = getattr(module, "__spec__", None)
        if spec is not None and spec.loader is self:
            spec.loader = self._inner
        if getattr(module, "__loader__", None) is self:
            module.__loader__ = self._inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _AfterImport(importlib.abc.MetaPathFinder):
    """Meta-path finder that runs pending callbacks after a module's body ran.

    It finds nothing itself: for a watched name it asks the remaining finders
    for the spec and puts :class:`AfterExecLoader` around that spec's loader. The proxy runs the real loader, hands the module back to it
    and then calls here, so no loader object is modified.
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
            find_spec = None if finder is self else getattr(finder, "find_spec", None)
            if find_spec is None:
                continue
            spec: importlib.machinery.ModuleSpec | None = find_spec(fullname, path, target)
            if spec is not None and spec.loader is not None:
                spec.loader = AfterExecLoader(spec.loader, lambda: self._run(fullname))
                return spec
        return None

    def _run(self, fullname: str) -> None:
        module = sys.modules.get(fullname)
        callbacks = self.pending.pop(fullname, [])
        if module is None:
            return
        for callback in callbacks:
            callback(module)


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
