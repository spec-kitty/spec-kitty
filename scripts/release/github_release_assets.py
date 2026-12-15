#!/usr/bin/env python3
"""Upload a release's files to its GitHub Release safely, and prove they arrived intact.

The release workflow (release.yml, ``publish-github-release``) creates the GitHub Release as a
draft, uploads every file, verifies the uploaded assets against the ``SHA256SUMS*.txt`` the build
recorded, and only then publishes it. This script holds the two decisions that make that safe
and re-runnable for an existing tag:

``plan`` reads the release as the GitHub API returns it and the local files to upload, and prints
the files that still need uploading, one per line. A file the release already holds with the same
sha256 is skipped. It refuses (exit 1) when the release holds an asset of the same name with a
different sha256, or one whose digest GitHub does not report: an asset is never overwritten. It
also refuses to add files to a release that is already published, so no public release is ever
completed after the fact.

``verify`` compares a directory of downloaded release assets with the checksum files and exits 1
unless every file a checksum file names is present with that checksum.

Standard library only: the workflow runs it with the runner's ``python3``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class AssetCollision(Exception):
    """The release cannot take these files without overwriting or completing a public release."""


@dataclass(frozen=True)
class Plan:
    upload: list[Path]
    identical: list[str]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_sums(text: str) -> dict[str, str]:
    """Map basename -> sha256 from ``sha256sum`` output (``<hex>  [*]path``)."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and _SHA256_RE.match(parts[0].lower()):
            sums[parts[1].lstrip("*").rsplit("/", 1)[-1]] = parts[0].lower()
    return sums


def _existing_digests(release: Mapping[str, object]) -> dict[str, str | None]:
    raw = release.get("assets")
    existing: dict[str, str | None] = {}
    for asset in raw if isinstance(raw, list) else []:
        if not isinstance(asset, Mapping):
            continue
        digest = asset.get("digest")
        value = digest[len("sha256:") :].lower() if isinstance(digest, str) and digest.startswith("sha256:") else None
        existing[str(asset.get("name", ""))] = value
    return existing


def plan_upload(release: Mapping[str, object] | None, files: Sequence[Path]) -> Plan:
    """The files still to upload to *release* (``None``: no release yet), or AssetCollision."""
    names = [f.name for f in files]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise AssetCollision(f"two local files share an asset name: {', '.join(duplicates)}")
    existing = _existing_digests(release) if release is not None else {}
    upload: list[Path] = []
    identical: list[str] = []
    problems: list[str] = []
    for path in files:
        if path.name not in existing:
            upload.append(path)
            continue
        remote = existing[path.name]
        local = sha256_of(path)
        if remote is None:
            problems.append(f"{path.name}: the release already has this asset and GitHub reports no sha256 for it")
        elif remote != local:
            problems.append(f"{path.name}: the release already has this asset with sha256 {remote}, the build made {local}")
        else:
            identical.append(path.name)
    if problems:
        raise AssetCollision("refusing to overwrite release assets:\n  " + "\n  ".join(problems))
    if upload and release is not None and not release.get("draft"):
        missing = ", ".join(p.name for p in upload)
        raise AssetCollision(f"the release is already published but lacks {missing}; refusing to complete a public release")
    return Plan(upload, identical)


def verify_downloaded(directory: Path, sums_texts: Iterable[str]) -> list[str]:
    """Problems found comparing the downloaded assets in *directory* with the checksum files."""
    expected: dict[str, str] = {}
    for text in sums_texts:
        expected.update(parse_sums(text))
    if not expected:
        return ["the checksum files name no file"]
    problems: list[str] = []
    for name, digest in sorted(expected.items()):
        path = directory / name
        if not path.is_file():
            problems.append(f"{name}: not on the release")
        elif (actual := sha256_of(path)) != digest:
            problems.append(f"{name}: sha256 {actual} on the release, {digest} in the checksum file")
    return problems


def find_release(releases: object, tag: str) -> dict[str, object] | None:
    """The release with *tag* from a Releases API listing (``gh api --paginate --slurp`` pages too)."""
    stack = [releases]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict) and item.get("tag_name") == tag:
            return item
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Print the files still to upload; refuse on a collision.")
    plan.add_argument("--releases", required=True, type=Path, help="JSON listing of the repository's releases")
    plan.add_argument("--tag", required=True)
    plan.add_argument("files", nargs="+", type=Path)
    exists = commands.add_parser("exists", help="Exit 0 when the listing holds a release for the tag, else 1.")
    exists.add_argument("--releases", required=True, type=Path)
    exists.add_argument("--tag", required=True)
    verify = commands.add_parser("verify", help="Check downloaded release assets against checksum files.")
    verify.add_argument("--dir", required=True, type=Path)
    verify.add_argument("--sums", action="append", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "exists":
        return 0 if find_release(json.loads(args.releases.read_text(encoding="utf-8")), args.tag) else 1

    if args.command == "plan":
        release = find_release(json.loads(args.releases.read_text(encoding="utf-8")), args.tag)
        try:
            result = plan_upload(release, args.files)
        except AssetCollision as exc:
            print(f"::error title=Release assets::{exc}", file=sys.stderr)
            return 1
        for name in result.identical:
            print(f"already on the release with the same sha256, skipped: {name}", file=sys.stderr)
        for path in result.upload:
            print(path)
        return 0

    problems = verify_downloaded(args.dir, (p.read_text(encoding="utf-8") for p in args.sums))
    for problem in problems:
        print(f"::error title=Release assets::{problem}", file=sys.stderr)
    if problems:
        return 1
    print("Every file the checksum files name is on the release with that checksum.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
