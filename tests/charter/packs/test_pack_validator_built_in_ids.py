"""The pack validator's view of the built-in artifact ids stays current.

``validate_pack`` needs the id of every built-in artifact to judge ``overrides`` and
``enhances`` targets. The ids are kept between calls while the built-in files are unchanged,
so these tests hold the two things a kept result must not break: a changed catalog is read
again, and one caller's result is never another caller's.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from charter.offering.packs.pack_validator import _load_built_in_ids_per_kind

pytestmark = [pytest.mark.fast]


def _directive(directory: Path, name: str, artifact_id: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.directive.yaml"
    path.write_text(f"schema_version: '1.0'\nid: {artifact_id}\ntitle: {artifact_id}\n", encoding="utf-8")
    return path


@pytest.fixture
def built_in_directives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    packs_root = tmp_path / "packs"
    directives = packs_root / "built-in" / "directives"
    _directive(directives, "001", "DIRECTIVE_001")
    monkeypatch.setenv("SPEC_KITTY_PACKS_ROOT", str(packs_root))
    return directives


def test_an_added_built_in_file_is_seen_by_the_next_call(built_in_directives: Path) -> None:
    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_001"}

    _directive(built_in_directives, "002", "DIRECTIVE_002")

    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_001", "DIRECTIVE_002"}


def test_a_removed_built_in_file_is_gone_from_the_next_call(built_in_directives: Path) -> None:
    second = _directive(built_in_directives, "002", "DIRECTIVE_002")
    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_001", "DIRECTIVE_002"}

    second.unlink()

    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_001"}


def test_a_rewritten_built_in_file_is_read_again(built_in_directives: Path) -> None:
    first = built_in_directives / "001.directive.yaml"
    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_001"}

    before = first.stat()
    first.write_text("schema_version: '1.0'\nid: DIRECTIVE_901\ntitle: renamed\n", encoding="utf-8")
    # Same byte length as the original; move the mtime so the change is visible on any filesystem.
    os.utime(first, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))

    assert _load_built_in_ids_per_kind()["directives"] == {"DIRECTIVE_901"}


def test_a_caller_cannot_change_what_the_next_caller_gets(built_in_directives: Path) -> None:
    first = _load_built_in_ids_per_kind()
    first["directives"].add("PLANTED")
    first["invented"] = {"X"}

    assert _load_built_in_ids_per_kind() == {"directives": {"DIRECTIVE_001"}}
