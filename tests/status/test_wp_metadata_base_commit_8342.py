"""Regression tests for #8342: ``base_commit`` must accept SHA-256 object IDs."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from specify_cli.status.wp_metadata import WPMetadata

pytestmark = [pytest.mark.unit, pytest.mark.fast, pytest.mark.regression]

_SHA1 = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_SHA256 = "aedf548dd28f2034058cf6a730f75855bafe68613c8068b334b98dcec380c721"


@pytest.mark.parametrize("commit", ["abc1234", _SHA1, _SHA256])
def test_base_commit_accepts_sha1_and_sha256_ids(commit: str) -> None:
    assert WPMetadata(work_package_id="WP01", base_commit=commit).base_commit == commit


@pytest.mark.parametrize(
    "commit",
    [
        "abc12",  # too short
        _SHA1 + "a",  # 41 chars: neither format
        _SHA256[:63],  # 63 chars: neither format
        _SHA256 + "a",  # 65 chars
        "zzzzzzz",  # not hex
    ],
)
def test_base_commit_rejects_other_lengths(commit: str) -> None:
    with pytest.raises(ValidationError, match="Invalid base_commit"):
        WPMetadata(work_package_id="WP01", base_commit=commit)
