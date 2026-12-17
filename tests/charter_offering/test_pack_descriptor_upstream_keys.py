"""``pack.yaml`` keys the open-packs format declares that core reads but does not interpret.

open-packs added ``depends_on`` to its pack descriptors (open-packs #217), and the
built-in descriptor also carries ``schema_version`` and ``fallback_profile``. Core
refused all three as extra fields, so ``spec-kitty charter pack vendor`` could not
read any current pack (CS-3). These tests load the two descriptors exactly as
open-packs 8bbbf2a8 ships them. Core accepts the keys so the pack can be read and
vendored; it does not resolve or enforce dependencies (the pack format and its
tooling own that), and every other unknown key is still refused.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from charter.offering.packs.pack_descriptor import PackDependency, load_pack_descriptor

pytestmark = [pytest.mark.unit, pytest.mark.fast, pytest.mark.doctrine]

#: packs/internal/pack.yaml at open-packs 8bbbf2a8de5ff8c9801f45e4278240f61fccdabe.
INTERNAL_PACK_YAML = """\
pack_id: 01M4P01D5TWB5FKZGNNQG3943R
pack_version: 5.0.0
name: spec-kitty-internal
pack_level: org
pack_drg: drg/fragment.yaml
depends_on:
- pack_id: 01M75HSYR9S9KPA372PHGT0EX3
  range: '>=3.13,<4'
- pack_id: 01M75PCTEKGDXQW59TGSFQQ9QT
  range: '>=3.8,<4'
"""

#: packs/built-in/pack.yaml at the same commit (dependency list shortened).
BUILT_IN_PACK_YAML = """\
schema_version: '1.0'
pack_id: 01ARWG13C000000000000000FG
pack_version: 5.13.0
name: built-in
pack_level: built-in
fallback_profile: generic-agent
depends_on:
- pack_id: 01M75HSYR9S9KPA372PHGT0EX3
  range: ==3.13.0
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "pack.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_upstream_internal_descriptor_loads(tmp_path: Path) -> None:
    descriptor = load_pack_descriptor(_write(tmp_path, INTERNAL_PACK_YAML))

    assert descriptor.name == "spec-kitty-internal"
    assert descriptor.depends_on == (
        PackDependency(pack_id="01M75HSYR9S9KPA372PHGT0EX3", range=">=3.13,<4"),
        PackDependency(pack_id="01M75PCTEKGDXQW59TGSFQQ9QT", range=">=3.8,<4"),
    )


def test_the_upstream_built_in_descriptor_loads(tmp_path: Path) -> None:
    descriptor = load_pack_descriptor(_write(tmp_path, BUILT_IN_PACK_YAML))

    assert descriptor.schema_version == "1.0"
    assert descriptor.fallback_profile == "generic-agent"
    assert descriptor.depends_on == (PackDependency(pack_id="01M75HSYR9S9KPA372PHGT0EX3", range="==3.13.0"),)


def test_a_descriptor_without_the_keys_still_loads_with_empty_defaults(tmp_path: Path) -> None:
    text = "pack_id: 01M4P01D5TWB5FKZGNNQG3943R\nname: acme\npack_level: org\n"
    descriptor = load_pack_descriptor(_write(tmp_path, text))

    assert descriptor.depends_on == ()
    assert descriptor.schema_version is None
    assert descriptor.fallback_profile is None


def test_a_dependency_entry_may_carry_keys_core_does_not_read(tmp_path: Path) -> None:
    text = INTERNAL_PACK_YAML.replace("  range: '>=3.8,<4'\n", "  range: '>=3.8,<4'\n  optional: true\n")
    descriptor = load_pack_descriptor(_write(tmp_path, text))

    assert descriptor.depends_on[1] == PackDependency(pack_id="01M75PCTEKGDXQW59TGSFQQ9QT", range=">=3.8,<4")


def test_any_other_unknown_descriptor_key_is_still_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="not_a_pack_key"):
        load_pack_descriptor(_write(tmp_path, INTERNAL_PACK_YAML + "not_a_pack_key: 1\n"))
