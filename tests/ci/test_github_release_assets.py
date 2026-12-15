"""Release asset upload safety (scripts/release/github_release_assets.py, ADR 2026-12-15-1).

A re-run for an existing tag must never overwrite an asset: an identical file is skipped, a
different one with the same name is refused, and a published release is never completed after
the fact. The uploaded assets are verified against the build's checksum files before publishing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.fast

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release" / "github_release_assets.py"
_TAG = "v4.0.0rc9"


@pytest.fixture(scope="module")
def assets() -> Iterator[ModuleType]:
    spec = importlib.util.spec_from_file_location("github_release_assets", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        yield module


def _file(tmp_path: Path, name: str, content: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def _release(*assets: tuple[str, str | None], draft: bool = True) -> dict[str, object]:
    return {
        "tag_name": _TAG,
        "draft": draft,
        "assets": [{"name": n, **({"digest": f"sha256:{d}"} if d else {})} for n, d in assets],
    }


# sha256 of the fixture contents, written out so the test does not reuse the hash it checks.
_DIGESTS = {
    b"wheel": "ba59926159d2aa256eb8739b8da7e2b574b960e1202c6d624cbe981cef996c91",
    b"sdist": "714772a9f82b2aeb4fa5f7092d00fe4ac4c9cdeb6800840b6ed39ea64c4d785a",
}


def _sha(content: bytes) -> str:
    return _DIGESTS[content]


def test_a_new_release_uploads_every_file(assets: ModuleType, tmp_path: Path) -> None:
    wheel = _file(tmp_path, "a.whl", b"wheel")
    sums = _file(tmp_path, "SHA256SUMS.txt", b"sums")
    assert assets.plan_upload(None, [wheel, sums]).upload == [wheel, sums]


def test_a_rerun_skips_identical_assets_and_uploads_only_the_missing(assets: ModuleType, tmp_path: Path) -> None:
    wheel = _file(tmp_path, "a.whl", b"wheel")
    sums = _file(tmp_path, "SHA256SUMS.txt", b"sums")
    plan = assets.plan_upload(_release(("a.whl", _sha(b"wheel"))), [wheel, sums])
    assert plan.upload == [sums]
    assert plan.identical == ["a.whl"]


def test_an_asset_with_the_same_name_and_a_different_sha256_is_refused(assets: ModuleType, tmp_path: Path) -> None:
    wheel = _file(tmp_path, "a.whl", b"rebuilt wheel")
    with pytest.raises(assets.AssetCollision, match="a.whl"):
        assets.plan_upload(_release(("a.whl", _sha(b"wheel"))), [wheel])


def test_an_existing_asset_without_a_reported_digest_is_refused(assets: ModuleType, tmp_path: Path) -> None:
    wheel = _file(tmp_path, "a.whl", b"wheel")
    with pytest.raises(assets.AssetCollision, match="no sha256"):
        assets.plan_upload(_release(("a.whl", None)), [wheel])


def test_a_published_release_is_never_completed_after_the_fact(assets: ModuleType, tmp_path: Path) -> None:
    wheel = _file(tmp_path, "a.whl", b"wheel")
    sums = _file(tmp_path, "SHA256SUMS.txt", b"sums")
    published = _release(("a.whl", _sha(b"wheel")), draft=False)
    with pytest.raises(assets.AssetCollision, match="already published"):
        assets.plan_upload(published, [wheel, sums])
    # A complete published release is a no-op re-run.
    assert assets.plan_upload(published, [wheel]).upload == []


def test_plan_cli_exits_nonzero_on_a_collision_and_finds_drafts_in_slurped_pages(assets: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    wheel = _file(tmp_path, "a.whl", b"rebuilt")
    listing = tmp_path / "releases.json"
    listing.write_text(json.dumps([[{"tag_name": "v1"}], [_release(("a.whl", _sha(b"wheel")))]]), encoding="utf-8")
    assert assets.main(["exists", "--releases", str(listing), "--tag", _TAG]) == 0
    assert assets.main(["exists", "--releases", str(listing), "--tag", "v9"]) == 1
    assert assets.main(["plan", "--releases", str(listing), "--tag", _TAG, str(wheel)]) == 1
    assert capsys.readouterr().out == ""


def test_verify_requires_every_named_file_with_its_checksum(assets: ModuleType, tmp_path: Path) -> None:
    uploaded = tmp_path / "uploaded"
    uploaded.mkdir()
    _file(uploaded, "a.whl", b"wheel")
    sums = f"{_sha(b'wheel')}  dist/a.whl\n{_sha(b'sdist')}  dist/a.tar.gz\n"
    assert assets.verify_downloaded(uploaded, [sums]) == ["a.tar.gz: not on the release"]
    _file(uploaded, "a.tar.gz", b"tampered")
    (problem,) = assets.verify_downloaded(uploaded, [sums])
    assert problem.startswith("a.tar.gz: sha256")
    _file(uploaded, "a.tar.gz", b"sdist")
    assert assets.verify_downloaded(uploaded, [sums]) == []
    assert assets.verify_downloaded(uploaded, [""]) == ["the checksum files name no file"]
