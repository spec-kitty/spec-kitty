#!/usr/bin/env python3
"""Stage and verify a PyPI publication against the release's own SHA256SUMS file.

Two subcommands, both read the checksum file the build job wrote (``sha256sum`` format,
paths relative to that file's directory) and PyPI's JSON API for the exact version:

``stage``
    Before an upload. Copies every built file that is not yet on PyPI into ``--out``.
    A file already on PyPI with the SAME sha256 is left out (a re-run after a partial
    upload). A file already on PyPI with a DIFFERENT sha256 refuses: PyPI never lets a
    filename be replaced, so publishing on would ship bytes that are not this build's.
    This replaces ``skip-existing: true``, which skipped such a file silently (rc8).

``verify``
    After an upload. Requires PyPI's file set for the version to equal the checksum
    file's set, every PyPI ``digests.sha256`` to equal the built file's, and every file
    to carry a provenance object with an attestation bundle published by
    ``--repository``/``--workflow``. Absences are retried (PyPI's API is cached);
    a digest or publisher mismatch fails at once.

Exit 0 on success, 1 on a refusal. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PYPI_ROOT = "https://pypi.org"
_SUMS_LINE = re.compile(r"^([0-9a-f]{64}) [ *](.+)$")

Fetch = Callable[[str], Any]
"""GET a URL and return parsed JSON, or ``None`` on HTTP 404."""


class PublicationError(Exception):
    """A definitive refusal: retrying will not change the answer."""


class NotYetVisible(Exception):
    """PyPI does not (yet) show something the check needs; worth retrying."""


@dataclass(frozen=True)
class BuiltFile:
    path: Path
    sha256: str

    @property
    def name(self) -> str:
        return self.path.name


def read_sums(sums_file: Path) -> list[BuiltFile]:
    """Parse a ``sha256sum`` output file; paths resolve against its directory."""
    files: list[BuiltFile] = []
    for number, line in enumerate(sums_file.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        match = _SUMS_LINE.match(line)
        if not match:
            raise PublicationError(f"{sums_file}:{number}: not a sha256sum line: {line!r}")
        files.append(BuiltFile(path=sums_file.parent / match.group(2), sha256=match.group(1)))
    if not files:
        raise PublicationError(f"{sums_file} lists no files")
    names = [built.name for built in files]
    if len(set(names)) != len(names):
        raise PublicationError(f"{sums_file} lists a filename twice")
    return files


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "release-publication-check"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise NotYetVisible(f"HTTP {error.code} for {url}") from None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
        raise NotYetVisible(f"request failed for {url}: {error}") from None


def pypi_digests(fetch: Fetch, package: str, version: str) -> dict[str, str]:
    """Return ``{filename: sha256}`` for the version on PyPI; empty when the version is absent."""
    url = f"{PYPI_ROOT}/pypi/{urllib.parse.quote(package)}/{urllib.parse.quote(version)}/json"
    payload = fetch(url)
    if payload is None:
        return {}
    digests: dict[str, str] = {}
    for entry in payload.get("urls", []):
        digests[str(entry["filename"])] = str(entry["digests"]["sha256"])
    return digests


def _mismatch(name: str, built: str, published: str) -> str:
    return f"{name}: PyPI holds sha256 {published}, this build is {built} (PyPI never replaces a filename; do not publish over it)"


def stage(built: Sequence[BuiltFile], published: dict[str, str], out: Path) -> list[BuiltFile]:
    """Copy the files PyPI does not have yet into ``out``; refuse on any mismatch."""
    for item in built:
        actual = _sha256(item.path)
        if actual != item.sha256:
            raise PublicationError(f"{item.path}: sha256 {actual} differs from the checksum file ({item.sha256})")
    mismatches = [_mismatch(item.name, item.sha256, published[item.name]) for item in built if item.name in published and published[item.name] != item.sha256]
    if mismatches:
        raise PublicationError("; ".join(mismatches))
    out.mkdir(parents=True, exist_ok=True)
    staged = [item for item in built if item.name not in published]
    for item in staged:
        shutil.copy2(item.path, out / item.name)
    return staged


def _provenance_problem(fetch: Fetch, package: str, version: str, name: str, repository: str, workflow: str) -> str | None:
    url = f"{PYPI_ROOT}/integrity/{urllib.parse.quote(package)}/{urllib.parse.quote(version)}/{urllib.parse.quote(name)}/provenance"
    payload = fetch(url)
    if payload is None:
        raise NotYetVisible(f"{name}: no provenance on PyPI")
    bundles = payload.get("attestation_bundles") or []
    if not bundles:
        raise NotYetVisible(f"{name}: provenance has no attestation bundle")
    for bundle in bundles:
        publisher = bundle.get("publisher") or {}
        if publisher.get("kind") == "GitHub" and publisher.get("repository") == repository and publisher.get("workflow") == workflow and bundle.get("attestations"):
            return None
    return f"{name}: no attestation bundle published by GitHub {repository} {workflow} (found {[b.get('publisher') for b in bundles]})"


def verify_once(fetch: Fetch, package: str, version: str, built: Sequence[BuiltFile], repository: str, workflow: str) -> None:
    published = pypi_digests(fetch, package, version)
    expected = {item.name: item.sha256 for item in built}
    mismatches = [_mismatch(name, sha, published[name]) for name, sha in expected.items() if name in published and published[name] != sha]
    unexpected = sorted(set(published) - set(expected))
    if mismatches or unexpected:
        details = mismatches + [f"{name}: on PyPI but not built by this release" for name in unexpected]
        raise PublicationError("; ".join(details))
    missing = sorted(set(expected) - set(published))
    if missing:
        raise NotYetVisible(f"not on PyPI yet: {', '.join(missing)}")
    problems = [problem for name in expected if (problem := _provenance_problem(fetch, package, version, name, repository, workflow))]
    if problems:
        raise PublicationError("; ".join(problems))


def verify(
    fetch: Fetch,
    package: str,
    version: str,
    built: Sequence[BuiltFile],
    repository: str,
    workflow: str,
    *,
    attempts: int,
    delay: float,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    for attempt in range(1, attempts + 1):
        try:
            verify_once(fetch, package, version, built, repository, workflow)
            return
        except NotYetVisible as pending:
            if attempt == attempts:
                raise PublicationError(f"{pending} (after {attempts} attempts)") from None
            print(f"attempt {attempt}/{attempts}: {pending}; retrying in {delay:g}s", file=sys.stderr)
            sleep(delay)


def _write_output(key: str, value: str) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(f"{key}={value}\n")


def main(argv: Sequence[str] | None = None, fetch: Fetch = fetch_json) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("stage", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--package", required=True)
        command.add_argument("--version", required=True)
        command.add_argument("--sums", required=True, type=Path, help="sha256sum file written by the build job")
    sub.choices["stage"].add_argument("--out", required=True, type=Path, help="directory that receives the files to upload")
    sub.choices["verify"].add_argument("--repository", required=True, help="expected attestation publisher repository (owner/repo)")
    sub.choices["verify"].add_argument("--workflow", default="release.yml", help="expected attestation publisher workflow file")
    sub.choices["verify"].add_argument("--attempts", type=int, default=10)
    sub.choices["verify"].add_argument("--delay", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        built = read_sums(args.sums)
        if args.command == "stage":
            staged = stage(built, pypi_digests(fetch, args.package, args.version), args.out)
            for item in built:
                print(f"{'upload' if item in staged else 'already on PyPI, identical'}: {item.name}")
            _write_output("remaining", str(len(staged)))
        else:
            verify(fetch, args.package, args.version, built, args.repository, args.workflow, attempts=args.attempts, delay=args.delay)
            print(f"{args.package} {args.version}: {len(built)} file(s) on PyPI match this build and carry provenance from {args.repository} {args.workflow}")
    except NotYetVisible as error:
        print(f"error: PyPI could not be read: {error}", file=sys.stderr)
        return 1
    except PublicationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
