#!/usr/bin/env python3
"""Derive ``sonar.projectVersion``: the release tag on HEAD, else ``pyproject.toml``.

The ``sonar-pr`` job in ``.github/workflows/ci-aggregate.yml`` calls this module
to stamp each SonarCloud analysis with a real project version read from the
canonical source (``pyproject.toml``'s ``[project].version``), so the new-code
quality-gate baseline resets per dev cycle instead of freezing at the "not
provided" anchor (#2421). (Until mission ``sonar-per-pr-coverage-reuse``, #4334,
the caller was ``ci-quality.yml``'s ``sonarcloud`` job; that job was retired for
re-measuring coverage the ``ci-modules`` shards had already produced, and the
per-change report moved to ``ci-aggregate.yml``.) The version is single-sourced here — never hardcoded
or duplicated into ``sonar-project.properties`` — so a version bump needs zero
further edits (FR-002).

Tag first (operator ruling, 2026-12-16): when the checked-out commit carries a
release tag (``v*``) -- a tag-triggered run, or ``main`` sitting on a released
commit -- the analysis is stamped with that tag, without its leading ``v``
(``v4.0.0rc9`` -> ``4.0.0rc9``), so it shares one version string with the branch
analyses of the same version. Without such a tag the version is
``pyproject.toml``'s. Tag discovery needs the tags in the checkout
(``fetch-depth: 0``); a checkout without them, or without git, falls back to
``pyproject.toml``.

Contract:

- ``read_project_version(path)`` returns EXACTLY ``[project].version`` as a
  non-empty ``str``.
- It **raises loudly** (``ProjectVersionError``) — and never returns an empty
  string — when the file is missing / unreadable, the TOML is malformed, the
  ``[project]`` table or ``version`` key is absent, or the version is not a
  non-empty string. A silent empty emit would let the workflow stamp an empty
  ``sonar.projectVersion`` and re-freeze the baseline: the exact failure this
  module closes.
- ``main`` prints the version to stdout (and nothing else) on success, exit
  ``0``; on any failure it prints a diagnostic to stderr, emits NOTHING to
  stdout, and exits non-zero — so a shell ``version="$(...)"`` capture is empty
  and the step fails rather than silently stamping ``sonar.projectVersion=``.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

DEFAULT_PYPROJECT = "pyproject.toml"
DEFAULT_TAG_PATTERN = "v*"

EXIT_OK = 0
EXIT_ERROR = 1


class ProjectVersionError(RuntimeError):
    """The project version could not be derived from ``pyproject.toml``."""


def read_project_version(pyproject_path: Path | str) -> str:
    """Return ``[project].version`` from ``pyproject_path`` as a non-empty string.

    Raises ``ProjectVersionError`` (never returns empty) when the file is
    missing / unreadable, the TOML is malformed, the ``[project]`` table or
    ``version`` key is absent, or the version is not a non-empty string.

    SSOT note: this intentionally duplicates the pyproject-version read in
    ``specify_cli.release.payload._read_current_version`` (and the regex variant
    in ``specify_cli.version_utils.read_version_from_pyproject``). It is NOT
    consolidated because this script runs in a CI job that never installs the
    ``spec-kitty-cli`` package — so it must stay stdlib-only
    and cannot ``import specify_cli.*``. See ``release/payload.py`` for the
    in-process equivalent.
    """
    path = Path(pyproject_path)
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except OSError as exc:
        raise ProjectVersionError(f"cannot read {path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ProjectVersionError(f"cannot parse {path}: {exc}") from exc

    project = data.get("project")
    if not isinstance(project, dict) or "version" not in project:
        raise ProjectVersionError(
            f"{path} has no [project].version (dynamic or missing); "
            "sonar.projectVersion cannot be derived"
        )

    version = project["version"]
    if not isinstance(version, str) or not version.strip():
        raise ProjectVersionError(
            f"{path} [project].version must be a non-empty string, got {version!r}"
        )
    return version


def tag_version(repo: Path | str = ".", pattern: str = DEFAULT_TAG_PATTERN) -> str | None:
    """Return the highest tag matching ``pattern`` on ``HEAD``, without a leading ``v``.

    ``None`` when ``HEAD`` carries no such tag, or git cannot answer (no git, not a
    repository): the caller then falls back to ``pyproject.toml``.
    """
    try:
        result = subprocess.run(
            ["git", "tag", "--points-at", "HEAD", "--list", pattern, "--sort=-version:refname"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    tags = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not tags:
        return None
    tag = tags[0]
    return tag[1:] if tag[:1] == "v" and tag[1:2].isdigit() else tag


def resolve_project_version(pyproject_path: Path | str, repo: Path | str = ".") -> tuple[str, str]:
    """Return ``(version, source)``: the ``v*`` tag on ``HEAD`` if any, else the pyproject version."""
    tagged = tag_version(repo)
    if tagged:
        return tagged, "tag"
    return read_project_version(pyproject_path), "pyproject.toml"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: print the derived project version to stdout; loud non-zero on error."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--pyproject",
        default=DEFAULT_PYPROJECT,
        help=f"path to pyproject.toml (default: {DEFAULT_PYPROJECT})",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="git checkout whose HEAD tag wins over pyproject.toml (default: .)",
    )
    args = parser.parse_args(argv)
    try:
        version, source = resolve_project_version(args.pyproject, args.repo)
    except ProjectVersionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(f"sonar.projectVersion={version} (from {source})", file=sys.stderr)
    print(version)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
