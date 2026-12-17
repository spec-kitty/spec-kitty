#!/usr/bin/env python3
"""Build and check the release index: a PEP 503 simple index of the GitHub Releases.

Spec Kitty is distributed through GitHub Releases (ADR docs/adr/4.x/2026-12-15-1). The releases
are the single authority; this index is a derived view that pip, uv and pipx can install from.
Every file link points at the release asset's download URL and carries a ``#sha256=`` fragment
taken from the release's own ``SHA256SUMS*.txt`` asset.

``build`` (run by the docs Pages build, docs-site-build.yml) reads the Releases API and writes
``<out>/index.html`` plus ``<out>/<project>/index.html``. A file is listed only when its
release's checksum file names it, and never when its GitHub asset digest disagrees with that
checksum: such a file is left out and reported as a warning (old releases hold a few), so the
index never lists a file whose digest differs from ``SHA256SUMS``. The release workflow's
``check`` makes a mismatch on the release being published a failure.

``check`` (run by release.yml after the release) polls a live index until every file a checksum
file names for a project is listed with that checksum, and fails at once on a mismatch.

The index also serves spec-kitty-events, the shared package the CLI depends on, from that
package's own GitHub Releases (``EXTERNAL_SOURCES``; ADR 2026-12-15-1, Amendment 2026-12-17):
an installer that resolves ``spec-kitty-cli`` from this index resolves its
``spec-kitty-events`` range from the same index, with the checksum the Events release recorded.
Each external repository contributes only the projects named for it, never a CLI file. It also
serves Charter's generated Python client, ``openkitty-charter-client``, from the
``contract-charter-v*`` releases of open-kitty/spec-kitty-charter, for the CLI's optional
``charter`` extra (ADR 2026-12-15-1, Amendment 2026-12-17 (b)). Those releases record each file's
checksum in a ``<file>.sha256`` beside it rather than in a ``SHA256SUMS`` file; such a per-file
checksum is read only for a wheel or sdist of a project its repository may supply.

Standard library only: the docs build runs it with the runner's ``python3``.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

OWN_PROJECTS: tuple[str, ...] = ("spec-kitty-cli", "spec-kitty-services")
"""The distributions this repository's own releases publish (PEP 503 normalized names)."""

EXTERNAL_SOURCES: Mapping[str, tuple[str, ...]] = {
    "open-kitty/spec-kitty-events": ("spec-kitty-events",),
    "open-kitty/spec-kitty-charter": ("openkitty-charter-client",),
}
"""Other repositories whose releases the index serves, each with the only projects it may supply."""

PROJECTS: tuple[str, ...] = OWN_PROJECTS + tuple(p for projects in EXTERNAL_SOURCES.values() for p in projects)
"""The distributions the index serves."""

# Core names its checksum files SHA256SUMS*.txt; spec-kitty-events names its file SHA256SUMS;
# spec-kitty-charter puts one <file>.sha256 beside each file.
_SUMS_ASSET_RE = re.compile(r"^SHA256SUMS(?:-[A-Za-z0-9_.-]+)?(?:\.txt)?$")
_PER_FILE_SUFFIX = ".sha256"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_NORMALIZE_RE = re.compile(r"[-_.]+")
_API = "https://api.github.com"
_USER_AGENT = "spec-kitty-release-index"


@dataclass(frozen=True, order=True)
class IndexFile:
    """One file the index lists."""

    project: str
    filename: str
    url: str
    sha256: str


def normalize(name: str) -> str:
    """PEP 503 name normalization."""
    return _NORMALIZE_RE.sub("-", name).lower()


def project_of(filename: str) -> str | None:
    """The normalized project a wheel or sdist filename belongs to, or None for other files."""
    if filename.endswith(".whl"):
        return normalize(filename.split("-", 1)[0])
    if filename.endswith(".tar.gz"):
        stem = filename[: -len(".tar.gz")]
        if "-" not in stem:
            return None
        return normalize(stem.rsplit("-", 1)[0])
    return None


def parse_sums(text: str) -> dict[str, str]:
    """Map basename -> sha256 from ``sha256sum`` output (``<hex>  [*]path``)."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2:
            continue
        digest, path = parts[0].lower(), parts[1].lstrip("*")
        if _SHA256_RE.match(digest):
            sums[path.rsplit("/", 1)[-1]] = digest
    return sums


@dataclass(frozen=True)
class Collected:
    """The files the index lists, and the ones it left out (with the reason)."""

    files: list[IndexFile]
    rejected: list[str]


def _assets(release: Mapping[str, object]) -> list[Mapping[str, object]]:
    raw = release.get("assets")
    return [a for a in raw if isinstance(a, Mapping)] if isinstance(raw, list) else []


def sums_urls(release: Mapping[str, object], projects: Iterable[str] = OWN_PROJECTS) -> list[str]:
    """The checksum assets of a published release that ships one of *projects*."""
    if release.get("draft"):
        return []
    wanted = set(projects)
    assets = _assets(release)
    if not any(project_of(str(a.get("name", ""))) in wanted for a in assets):
        return []
    return [str(a["browser_download_url"]) for a in assets if _is_sums_asset(str(a.get("name", "")), wanted)]


def _is_sums_asset(name: str, projects: set[str]) -> bool:
    """A checksum file: a ``SHA256SUMS*`` file, or the ``.sha256`` of a wheel or sdist of *projects*.

    The per-file form is limited to the projects so a release's other checksums (a jar's, a
    bundle's) are never fetched.
    """
    if _SUMS_ASSET_RE.match(name):
        return True
    return name.endswith(_PER_FILE_SUFFIX) and project_of(name[: -len(_PER_FILE_SUFFIX)]) in projects


def collect_files(
    releases: Iterable[Mapping[str, object]],
    load_sums: Callable[[str], str],
    projects: Iterable[str] = OWN_PROJECTS,
) -> Collected:
    """Every installable file of *projects* in the published releases, with its checksum.

    *load_sums* returns a checksum asset's text by its download URL. Drafts are skipped. A file
    of any other project is ignored, so a repository supplies only the projects named for it. A
    file no checksum file of its release names is left out; one whose GitHub ``digest``
    disagrees with its checksum is left out and named in ``rejected``.
    """
    wanted = tuple(projects)
    files: set[IndexFile] = set()
    rejected: list[str] = []
    for release in releases:
        sums: dict[str, str] = {}
        for url in sums_urls(release, wanted):
            sums.update(parse_sums(load_sums(url)))
        for asset in _assets(release) if sums else []:
            name = str(asset.get("name", ""))
            project = project_of(name)
            if project not in wanted or name not in sums:
                continue
            expected = sums[name]
            api_digest = asset.get("digest")
            if isinstance(api_digest, str) and api_digest.startswith("sha256:") and api_digest[7:].lower() != expected:
                rejected.append(f"{release.get('tag_name')}: {name} has digest {api_digest[7:]} on GitHub but {expected} in its checksum file")
                continue
            files.add(IndexFile(str(project), name, str(asset["browser_download_url"]), expected))
    return Collected(sorted(files), rejected)


def render(files: Iterable[IndexFile]) -> dict[str, str]:
    """The index pages, keyed by path relative to the index root."""
    by_project: dict[str, list[IndexFile]] = {project: [] for project in PROJECTS}
    for item in files:
        by_project[item.project].append(item)

    def page(title: str, anchors: list[str]) -> str:
        body = "\n".join(anchors)
        return (
            '<!DOCTYPE html>\n<html>\n<head><meta name="pypi:repository-version" content="1.0">'
            f"<title>{html.escape(title)}</title></head>\n<body>\n{body}\n</body>\n</html>\n"
        )

    pages = {"index.html": page("Simple index", [f'<a href="{p}/">{p}</a><br>' for p in PROJECTS])}
    for project, items in by_project.items():
        anchors = [
            f'<a href="{html.escape(item.url, quote=True)}#sha256={item.sha256}">{html.escape(item.filename)}</a><br>'
            for item in sorted(items, key=lambda i: i.filename)
        ]
        pages[f"{project}/index.html"] = page(f"Links for {project}", anchors)
    return pages


def write_index(pages: Mapping[str, str], out: Path) -> None:
    for relative, content in pages.items():
        target = out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


# --- network ---------------------------------------------------------------------------------


def _get(url: str, token: str | None = None, *, accept: str | None = None) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    if accept:
        request.add_header("Accept", accept)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 -- fixed https hosts
        return bytes(response.read())


def fetch_releases(repository: str, token: str | None) -> list[dict[str, object]]:
    releases: list[dict[str, object]] = []
    page = 1
    while True:
        url = f"{_API}/repos/{repository}/releases?per_page=100&page={page}"
        batch = json.loads(_get(url, token, accept="application/vnd.github+json"))
        if not batch:
            return releases
        releases.extend(batch)
        page += 1


def _load_sums(url: str) -> str:
    # The public download URL redirects to a signed storage URL; no token is sent there.
    return _get(url).decode("utf-8", errors="replace")


class _Anchors(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.hrefs.extend(v for k, v in attrs if k == "href" and v)


def listed_digests(page_html: str, base_url: str) -> dict[str, str | None]:
    """Map filename -> sha256 fragment (or None) for every file a project page links."""
    parser = _Anchors()
    parser.feed(page_html)
    listed: dict[str, str | None] = {}
    for href in parser.hrefs:
        url, _, fragment = urljoin(base_url, href).partition("#")
        filename = unquote(urlparse(url).path).rsplit("/", 1)[-1]
        digest = fragment[len("sha256=") :].lower() if fragment.startswith("sha256=") else None
        listed[filename] = digest
    return listed


def missing_or_mismatched(expected: Mapping[str, str], listed: Mapping[str, str | None]) -> tuple[list[str], list[str]]:
    """Files not listed yet, and files listed with a different (or no) digest."""
    missing = sorted(name for name in expected if name not in listed)
    mismatched = sorted(name for name, digest in expected.items() if name in listed and listed[name] != digest)
    return missing, mismatched


def _check(index_url: str, pairs: list[tuple[str, Path]], timeout: float, interval: float) -> int:
    deadline = time.monotonic() + timeout
    while True:
        pending: list[str] = []
        for project, sums_path in pairs:
            expected = {n: d for n, d in parse_sums(sums_path.read_text(encoding="utf-8")).items() if project_of(n) == project}
            if not expected:
                print(f"::error::{sums_path} names no {project} file", file=sys.stderr)
                return 1
            page_url = urljoin(index_url.rstrip("/") + "/", f"{project}/")
            try:
                listed = listed_digests(_get(page_url).decode("utf-8", errors="replace"), page_url)
            except OSError as exc:
                pending.append(f"{project}: {exc}")
                continue
            missing, mismatched = missing_or_mismatched(expected, listed)
            if mismatched:
                print(f"::error::{page_url} lists {', '.join(mismatched)} with a digest other than {sums_path}", file=sys.stderr)
                return 1
            pending.extend(f"{project}: {name} not listed yet" for name in missing)
        if not pending:
            print("The release index lists every file with its checksum.")
            return 0
        if time.monotonic() >= deadline:
            print("::error::the release index did not list: " + "; ".join(pending), file=sys.stderr)
            return 1
        print("waiting: " + "; ".join(pending))
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Write the index from the GitHub Releases API.")
    build.add_argument("--repository", required=True, help="owner/name")
    build.add_argument("--out", required=True, type=Path)
    check = commands.add_parser("check", help="Wait until a live index lists checksum-file entries.")
    check.add_argument("--index-url", required=True)
    check.add_argument("--project", action="append", required=True)
    check.add_argument("--sums", action="append", required=True, type=Path)
    check.add_argument("--timeout", type=float, default=1800.0)
    check.add_argument("--interval", type=float, default=30.0)
    args = parser.parse_args(argv)

    if args.command == "build":
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        sources = {args.repository: OWN_PROJECTS, **EXTERNAL_SOURCES}
        releases = {repository: fetch_releases(repository, token) for repository in sources}
        # Fetch every checksum file up front, in parallel: one request per release in turn would
        # dominate the docs deploy.
        urls = sorted({url for repository, projects in sources.items() for release in releases[repository] for url in sums_urls(release, projects)})
        with ThreadPoolExecutor(max_workers=16) as pool:
            texts = dict(zip(urls, pool.map(_load_sums, urls), strict=True))
        parts = [collect_files(releases[repository], texts.__getitem__, projects) for repository, projects in sources.items()]
        collected = Collected(sorted({f for part in parts for f in part.files}), [r for part in parts for r in part.rejected])
        for reason in collected.rejected:
            print(f"::warning title=Release index::left out {reason}", file=sys.stderr)
        if not any(item.project == "spec-kitty-cli" for item in collected.files):
            # An empty index would deploy cleanly and turn every installed CLI's upgrade check
            # to UNKNOWN, and send pip back to the frozen PyPI copies: refuse instead.
            print("::error title=Release index::no spec-kitty-cli file to list; refusing to write an index without one", file=sys.stderr)
            return 1
        missing = [p for projects in EXTERNAL_SOURCES.values() for p in projects if not any(f.project == p for f in collected.files)]
        if missing:
            # The CLI's dependency would then resolve from PyPI (or not at all): refuse instead.
            print(f"::error title=Release index::no {', '.join(missing)} file to list; refusing to write the index", file=sys.stderr)
            return 1
        write_index(render(collected.files), args.out)
        print(f"Wrote the release index ({len(collected.files)} files) to {args.out}")
        return 0

    if len(args.project) != len(args.sums):
        parser.error("give one --sums per --project")
    return _check(args.index_url, list(zip(args.project, args.sums, strict=True)), args.timeout, args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
