"""``scripts/release/pypi_publication.py``: staging and post-publish verification (R-4).

Driven through ``main`` with a fake PyPI (no network). The rc8 companion case is the
reproduction: the build produced one sha256, PyPI already held another under the same
filename, and ``skip-existing: true`` reported success.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.fast

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release" / "pypi_publication.py"
_PKG, _VER, _REPO = "spec-kitty-services", "4.0.0rc8", "spec-kitty/spec-kitty"
_WHEEL = "spec_kitty_services-4.0.0rc8-py3-none-any.whl"
_SDIST = "spec_kitty_services-4.0.0rc8.tar.gz"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pypi_publication", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


mod = _load()


def _sha(data: bytes) -> str:
    # The contract under test is PyPI's own sha256 file digest, not a charter content hash.
    return hashlib.sha256(data).hexdigest()  # noqa: TID251 - file-integrity digest, the value PyPI reports


def _build(tmp_path: Path, contents: dict[str, bytes]) -> tuple[Path, dict[str, str]]:
    dist = tmp_path / "dist"
    dist.mkdir()
    digests = {}
    for name, data in contents.items():
        (dist / name).write_bytes(data)
        digests[name] = _sha(data)
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_text("".join(f"{sha}  dist/{name}\n" for name, sha in digests.items()), encoding="utf-8")
    return sums, digests


def _bundle(workflow: str = "release.yml", repository: str = _REPO) -> dict[str, Any]:
    return {"publisher": {"kind": "GitHub", "repository": repository, "workflow": workflow, "environment": None}, "attestations": [{}]}


class FakePyPI:
    def __init__(self, files: dict[str, str] | None = None, provenance: dict[str, dict[str, Any] | None] | None = None) -> None:
        self.files = files  # None: the version does not exist
        self.provenance = provenance if provenance is not None else {}
        self.calls: list[str] = []

    def __call__(self, url: str) -> Any:
        self.calls.append(url)
        if url.endswith(f"/pypi/{_PKG}/{_VER}/json"):
            if self.files is None:
                return None
            return {"urls": [{"filename": name, "digests": {"sha256": sha}} for name, sha in self.files.items()]}
        name = url.rsplit("/", 2)[-2]
        return self.provenance.get(name)


def _stage(tmp_path: Path, sums: Path, fake: FakePyPI) -> tuple[int, Path]:
    out = tmp_path / "upload"
    rc = mod.main(["stage", "--package", _PKG, "--version", _VER, "--sums", str(sums), "--out", str(out)], fetch=fake)
    return rc, out


def _verify(sums: Path, fake: FakePyPI, *extra: str) -> int:
    return int(mod.main(["verify", "--package", _PKG, "--version", _VER, "--sums", str(sums), "--repository", _REPO, "--attempts", "1", *extra], fetch=fake))


# --- stage ------------------------------------------------------------------


def test_stage_uploads_everything_for_an_unpublished_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sums, _ = _build(tmp_path, {_WHEEL: b"wheel", _SDIST: b"sdist"})
    output = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    rc, out = _stage(tmp_path, sums, FakePyPI(files=None))
    assert rc == 0
    assert sorted(p.name for p in out.iterdir()) == sorted([_WHEEL, _SDIST])
    assert output.read_text() == "remaining=2\n"


def test_stage_leaves_out_only_files_pypi_holds_with_the_same_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A re-run after a partial upload uploads only what is missing."""
    sums, digests = _build(tmp_path, {_WHEEL: b"wheel", _SDIST: b"sdist"})
    output = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    rc, out = _stage(tmp_path, sums, FakePyPI(files={_WHEEL: digests[_WHEEL]}))
    assert rc == 0
    assert [p.name for p in out.iterdir()] == [_SDIST]
    assert output.read_text() == "remaining=1\n"


def test_stage_refuses_a_file_pypi_holds_with_different_bytes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The rc8 companion: skip-existing kept PyPI's 00b5ed... while the build was a3ffdb..."""
    sums, digests = _build(tmp_path, {_WHEEL: b"this build"})
    published = _sha(b"an earlier build")
    rc, out = _stage(tmp_path, sums, FakePyPI(files={_WHEEL: published}))
    assert rc == 1
    assert not out.exists() or not any(out.iterdir())
    err = capsys.readouterr().err
    assert published in err and digests[_WHEEL] in err


def test_stage_refuses_a_local_file_that_differs_from_its_checksum(tmp_path: Path) -> None:
    sums, _ = _build(tmp_path, {_WHEEL: b"wheel"})
    (tmp_path / "dist" / _WHEEL).write_bytes(b"tampered")
    rc, _ = _stage(tmp_path, sums, FakePyPI(files=None))
    assert rc == 1


# --- verify -----------------------------------------------------------------


def test_verify_passes_when_pypi_equals_the_build_and_each_file_has_provenance(tmp_path: Path) -> None:
    sums, digests = _build(tmp_path, {_WHEEL: b"wheel", _SDIST: b"sdist"})
    fake = FakePyPI(files=digests, provenance={_WHEEL: {"attestation_bundles": [_bundle()]}, _SDIST: {"attestation_bundles": [_bundle()]}})
    assert _verify(sums, fake) == 0


def test_verify_fails_on_a_digest_mismatch_without_retrying(tmp_path: Path) -> None:
    sums, _ = _build(tmp_path, {_WHEEL: b"this build"})
    fake = FakePyPI(files={_WHEEL: _sha(b"other")})
    assert _verify(sums, fake, "--attempts", "5", "--delay", "0") == 1
    assert len(fake.calls) == 1


def test_verify_fails_on_a_file_pypi_has_but_this_release_did_not_build(tmp_path: Path) -> None:
    sums, digests = _build(tmp_path, {_WHEEL: b"wheel"})
    fake = FakePyPI(files={**digests, "spec_kitty_services-4.0.0rc8-py3-none-manylinux_2_39_x86_64.whl": "0" * 64})
    assert _verify(sums, fake) == 1


@pytest.mark.parametrize(
    "provenance",
    [
        pytest.param(None, id="no-provenance"),
        pytest.param({"attestation_bundles": []}, id="no-bundle"),
        pytest.param({"attestation_bundles": [_bundle(workflow="other.yml")]}, id="other-workflow"),
        pytest.param({"attestation_bundles": [_bundle(repository="someone/fork")]}, id="other-repository"),
    ],
)
def test_verify_requires_a_provenance_bundle_from_this_workflow(tmp_path: Path, provenance: dict[str, Any] | None) -> None:
    sums, digests = _build(tmp_path, {_WHEEL: b"wheel"})
    assert _verify(sums, FakePyPI(files=digests, provenance={_WHEEL: provenance})) == 1


def test_verify_retries_while_pypi_does_not_show_the_upload_yet(tmp_path: Path) -> None:
    sums, digests = _build(tmp_path, {_WHEEL: b"wheel"})
    fake = FakePyPI(files=None, provenance={_WHEEL: {"attestation_bundles": [_bundle()]}})
    slept: list[float] = []

    def _sleep(seconds: float) -> None:
        slept.append(seconds)
        fake.files = digests  # visible on the next attempt

    built = mod.read_sums(sums)
    mod.verify(fake, _PKG, _VER, built, _REPO, "release.yml", attempts=3, delay=7, sleep=_sleep)
    assert slept == [7]


def test_verify_gives_up_after_the_attempts_when_the_upload_never_shows(tmp_path: Path) -> None:
    sums, _ = _build(tmp_path, {_WHEEL: b"wheel"})
    built = mod.read_sums(sums)
    with pytest.raises(mod.PublicationError, match="after 2 attempts"):
        mod.verify(FakePyPI(files=None), _PKG, _VER, built, _REPO, "release.yml", attempts=2, delay=0, sleep=lambda _: None)


# --- release.yml wiring -----------------------------------------------------

_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "release.yml"
_PUBLISH_ACTION = "pypa/gh-action-pypi-publish@"


def _publish_jobs() -> dict[str, list[dict[str, Any]]]:
    jobs = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    return {name: job["steps"] for name, job in jobs.items() if any(str(s.get("uses", "")).startswith(_PUBLISH_ACTION) for s in job.get("steps", []))}


def test_every_pypi_upload_is_staged_then_verified_and_never_skips_existing_files() -> None:
    publishers = _publish_jobs()
    assert set(publishers) == {"publish-companion-pypi", "publish-pypi"}
    for name, steps in publishers.items():
        runs = [str(s.get("run", "")) for s in steps]
        upload = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith(_PUBLISH_ACTION))
        assert "skip-existing" not in steps[upload].get("with", {}), name
        stage = next(i for i, r in enumerate(runs) if "pypi_publication.py stage" in r)
        verify = next(i for i, r in enumerate(runs) if "pypi_publication.py verify" in r)
        assert stage < upload < verify, name
        assert steps[stage]["id"] in str(steps[upload]["if"]), name  # the upload reads the staging result
        assert f"--out {steps[upload]['with']['packages-dir'].rstrip('/')}" in runs[stage], name


def test_the_github_release_is_created_only_after_the_cli_upload_is_verified() -> None:
    steps = _publish_jobs()["publish-pypi"]
    runs = [str(s.get("run", "")) for s in steps]
    release = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("softprops/action-gh-release@"))
    verify = next(i for i, r in enumerate(runs) if "pypi_publication.py verify" in r)
    assert verify < release
