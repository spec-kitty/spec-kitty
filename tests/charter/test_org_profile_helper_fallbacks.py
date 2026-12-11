"""Tolerant fallbacks of the charter-gated org-profile helpers.

A broken or missing org-root resolver yields no org roots instead of an error,
and the org layer of a pack is the flat ``<pack>/<plural>/`` directory: the
retired nested layout is not read (FR-011, FR-013).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from charter.activation import context
from charter.activation.pack_manager import _resolve_kind, _resolve_org_layer_dir

pytestmark = pytest.mark.fast


def test_existing_org_roots_swallows_resolver_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """A raising ``resolve_org_roots`` yields ``[]`` (best-effort fast path)."""
    import charter.offering.drg.org_pack_config as cfg

    def _boom(_repo_root: Path) -> list[Path]:
        raise RuntimeError("config corrupt")

    monkeypatch.setattr(cfg, "resolve_org_roots", _boom)
    assert context._existing_org_roots(Path("/nonexistent-repo")) == []


def test_existing_org_roots_swallows_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing ``resolve_org_roots`` symbol (ImportError) yields ``[]``."""
    import charter.offering.drg.org_pack_config as cfg

    monkeypatch.delattr(cfg, "resolve_org_roots", raising=True)
    assert context._existing_org_roots(Path("/nonexistent-repo")) == []


def test_resolve_org_layer_dir_is_the_flat_plural_dir(tmp_path: Path) -> None:
    """The org layer is the flat ``<pack>/<plural>/`` dir, whether or not it exists (FR-013)."""
    kind = _resolve_kind("agent-profile")
    assert kind is not None
    assert _resolve_org_layer_dir(tmp_path, kind) == tmp_path / kind.plural


def test_resolve_org_layer_dir_ignores_the_retired_nested_layout(tmp_path: Path) -> None:
    """A nested ``<pack>/doctrine/<plural>/org/`` dir is not read (FR-011)."""
    kind = _resolve_kind("agent-profile")
    assert kind is not None
    (tmp_path / "doctrine" / kind.plural / "org").mkdir(parents=True)
    assert _resolve_org_layer_dir(tmp_path, kind) == tmp_path / kind.plural
