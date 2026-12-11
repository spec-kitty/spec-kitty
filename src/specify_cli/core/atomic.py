"""Atomic file write (specify_cli import path).

The one implementation is :func:`kernel.atomic.atomic_write`: write to a temp
file in the destination's directory, then ``os.replace``, so a reader never
sees a partial file and an interrupted write leaves the old content. This
module re-exports it for the ``specify_cli`` callers that import it from here.

The no-op-stable comparison core (:func:`kernel.atomic.substantively_equal`)
and the write observer are imported from ``kernel.atomic`` at their call sites;
they are deliberately not re-exported here.
"""

from __future__ import annotations

from kernel.atomic import atomic_write

__all__ = ["atomic_write"]
