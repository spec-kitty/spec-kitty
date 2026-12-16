"""The one ref-name rule and the two readers that apply it (#8296)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from kernel.git.ref_name import invalid_ref_field
from kernel.meta_decode import MetaDecodeError, decode_meta
from specify_cli.lanes.persistence import CorruptLanesError, read_lanes_json, resolve_lanes_dir
from specify_cli.mission_metadata import load_meta, load_meta_or_empty

pytestmark = pytest.mark.fast

_VALID = [
    "main",
    "kitty/mission-foo-01ABCDEF",
    "kitty/mission-foo-01ABCDEF-lane-a",
    "release/4.x",
    "origin/main",
    "refs/heads/topic",
    "issue-8296-ref-names",
    "a" * 40,
    "a@b",
    "ünïcode",
]

_INVALID = [
    "-x",
    "--upload-pack=touch pwned",
    "-",
    "a..b",
    "main..HEAD",
    "a b",
    "a\tb",
    "a\nb",
    "a\x7fb",
    "a\x00b",
    "a~1",
    "a^",
    "a:b",
    "a?",
    "a*",
    "a[0]",
    "a\\b",
    "a@{1}",
    "@",
    "a.lock",
    "a.lock/b",
    ".hidden",
    "a/.b",
    "a//b",
    "/a",
    "a/",
    "a.",
]


def _refusal(name: str) -> str | None:
    return invalid_ref_field({"ref": name}, ("ref",))


@pytest.mark.parametrize("name", _VALID)
def test_an_ordinary_ref_name_is_accepted(name: str) -> None:
    assert _refusal(name) is None


@pytest.mark.parametrize("name", _INVALID)
def test_a_name_git_would_misread_is_refused_with_a_reason(name: str) -> None:
    refusal = _refusal(name)
    assert refusal is not None and refusal.startswith("REF_NAME_INVALID: field 'ref'")


@pytest.mark.parametrize("name", [n for n in _VALID + _INVALID if "\x00" not in n and not n.startswith("-")])
def test_the_rule_agrees_with_git_check_ref_format(name: str) -> None:
    """The pure rule is git's own, except the leading ``-`` it adds (a NUL cannot be passed in an argv)."""
    git = subprocess.run(["git", "check-ref-format", "--allow-onelevel", name], capture_output=True, check=False)
    assert (_refusal(name) is None) == (git.returncode == 0)


def test_only_a_non_empty_string_in_a_named_field_is_judged() -> None:
    data = {"target_branch": None, "mission_branch": "", "coordination_branch": 7, "friendly_name": "-x"}
    assert invalid_ref_field(data, ("target_branch", "mission_branch", "coordination_branch", "absent")) is None


@pytest.mark.parametrize(
    "field",
    ["target_branch", "mission_branch", "coordination_branch", "merge_target_branch", "create_return_branch", "coordination_branch_creation_base"],
)
def test_meta_with_an_option_like_ref_is_malformed_and_names_the_field(field: str) -> None:
    with pytest.raises(MetaDecodeError, match=f"REF_NAME_INVALID: field '{field}'"):
        decode_meta(json.dumps({"mission_slug": "demo", field: "--upload-pack=x"}))


def test_meta_with_valid_refs_decodes_unchanged() -> None:
    meta = {"mission_slug": "demo", "target_branch": "main", "coordination_branch": "kitty/mission-demo-01ABCDEF", "mission_base_sha": "a" * 40}
    assert decode_meta(json.dumps(meta)) == meta


def test_load_meta_refuses_the_file_and_the_absorbing_readers_hand_out_no_ref(tmp_path: Path) -> None:
    (tmp_path / "meta.json").write_text(json.dumps({"mission_slug": "demo", "target_branch": "a..b"}), encoding="utf-8")

    with pytest.raises(ValueError, match="REF_NAME_INVALID: field 'target_branch'") as refusal:
        load_meta(tmp_path)

    assert str(tmp_path / "meta.json") in str(refusal.value)
    assert load_meta(tmp_path, on_malformed="none") is None
    assert load_meta_or_empty(tmp_path) == {}


def _lanes_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "version": 1,
        "mission_slug": "demo",
        "mission_id": None,
        "mission_branch": "kitty/mission-demo",
        "target_branch": "main",
        "lanes": [],
        "computed_at": "2026-12-16T00:00:00+00:00",
        "computed_from": "test",
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    ("field", "value"),
    [("mission_branch", "-x"), ("target_branch", "main\nother"), ("planning_commit_sha", "HEAD@{1}")],
)
def test_lanes_json_with_an_invalid_ref_is_corrupt_and_names_the_field(tmp_path: Path, field: str, value: str) -> None:
    resolve_lanes_dir(tmp_path).write_text(json.dumps(_lanes_payload(**{field: value})), encoding="utf-8")

    with pytest.raises(CorruptLanesError, match=f"REF_NAME_INVALID: field '{field}'"):
        read_lanes_json(tmp_path)


def test_lanes_json_with_valid_refs_reads(tmp_path: Path) -> None:
    resolve_lanes_dir(tmp_path).write_text(json.dumps(_lanes_payload(planning_commit_sha="b" * 40)), encoding="utf-8")

    manifest = read_lanes_json(tmp_path)

    assert manifest is not None
    assert (manifest.mission_branch, manifest.target_branch, manifest.planning_commit_sha) == ("kitty/mission-demo", "main", "b" * 40)
