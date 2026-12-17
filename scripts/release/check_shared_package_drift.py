#!/usr/bin/env python3
"""Validate contract-bearing shared package constraints across release metadata.

A shared package is consumed one of two ways, and the compatibility manifest is the one
authority for which:

* a bounded PyPI range (manifest ``cli_range``): ``pyproject.toml`` must declare exactly
  that range and ``uv.lock`` must resolve ``locked_version`` inside it;
* a release artifact by direct reference (manifest ``cli_reference`` plus
  ``artifact_sha256``; spec-kitty-events since 12.0.0, which is published as a GitHub
  release only): ``pyproject.toml`` must declare exactly that URL, and ``uv.lock`` must
  resolve ``locked_version`` from that URL with that wheel hash. Any other direct
  reference is refused.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from collections.abc import Callable, Iterable
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

PACKAGES = (
    "spec-kitty-events",
    "spec-kitty-tracker",
)
RETIRED_PACKAGES = ("spec-kitty-runtime",)
INSTALLED_DRIFT_REMEDIATION = "Run `uv sync --extra test --extra lint` before collecting release evidence."
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pyproject", default="pyproject.toml")
    parser.add_argument("--lockfile", default="uv.lock")
    parser.add_argument(
        "--compatibility-manifest",
        default=".kittify/release/shared-package-compatibility.json",
        help="Machine-readable release authority for shared package ranges and locks.",
    )
    parser.add_argument("--runtime-pyproject")
    parser.add_argument(
        "--check-installed",
        action="store_true",
        help="Compare installed shared-package versions in the active environment with uv.lock.",
    )
    return parser.parse_args()


def load_toml(path: str | None) -> dict[str, object] | None:
    if path is None:
        return None
    source = Path(path)
    if not source.exists():
        raise SystemExit(f"TOML file not found: {source}")
    return tomllib.loads(source.read_text(encoding="utf-8"))


def load_json(path: str) -> dict[str, object]:
    source = Path(path)
    if not source.exists():
        raise SystemExit(f"Compatibility manifest not found: {source}")
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit("Compatibility manifest must be a JSON object")
    return data


def parse_requirement(raw: str) -> Requirement:
    try:
        return Requirement(raw)
    except Exception as exc:  # pragma: no cover - error path exercised via CLI
        raise SystemExit(f"Unable to parse dependency requirement: {raw}") from exc


def exact_pin(raw: str) -> str | None:
    req = parse_requirement(raw)
    if req.url:
        return None
    specs = list(req.specifier)
    if len(specs) != 1:
        return None
    spec = specs[0]
    if spec.operator != "==" or spec.version.endswith(".*"):
        return None
    return spec.version


def requirement_contains_version(raw: str, version: str) -> bool:
    req = parse_requirement(raw)
    if req.url:
        return False
    if not req.specifier:
        return True
    return req.specifier.contains(Version(version), prereleases=True)


def requirement_specifier(raw: str) -> SpecifierSet:
    return parse_requirement(raw).specifier


def has_compatible_range(raw: str) -> bool:
    req = parse_requirement(raw)
    specs = list(req.specifier)
    has_lower_bound = any(spec.operator == ">=" for spec in specs)
    has_upper_bound = any(spec.operator == "<" for spec in specs)
    has_exact_pin = any(spec.operator == "==" for spec in specs)
    return has_lower_bound and has_upper_bound and not has_exact_pin


def extract_dependencies(pyproject: dict[str, object]) -> list[str]:
    project = pyproject.get("project")
    if not isinstance(project, dict):
        raise SystemExit("Invalid pyproject.toml: missing [project] table")
    deps = project.get("dependencies")
    if not isinstance(deps, list):
        raise SystemExit("Invalid pyproject.toml: [project].dependencies must be a list")
    return [str(dep) for dep in deps]


def extract_constraints(
    dependencies: Iterable[str],
    *,
    packages: Iterable[str],
    exact_required: bool = False,
    sanctioned_references: dict[str, str] | None = None,
) -> dict[str, str]:
    """The CLI's declared constraint per shared package.

    ``sanctioned_references`` maps a package to the one direct reference the
    compatibility manifest allows for it; such a package must be declared as exactly
    that reference, and every other package must not use a direct reference.
    """
    references = sanctioned_references or {}
    constraints: dict[str, str] = {}
    issues: list[str] = []
    canonical = {package.lower(): package for package in packages}

    for raw in dependencies:
        req = parse_requirement(raw)
        name = req.name.lower()
        if name not in canonical:
            continue
        package = canonical[name]
        if package in references:
            if req.url != references[package]:
                issues.append(
                    f"{req.name}: dependency must be the sanctioned release artifact "
                    f"{package} @ {references[package]} ({raw})"
                )
                continue
            if package in constraints:
                issues.append(f"{req.name}: duplicate dependency entries found")
                continue
            constraints[package] = raw
            continue
        if req.url:
            issues.append(f"{req.name}: direct references are forbidden ({raw})")
            continue
        pinned = exact_pin(raw)
        if exact_required and pinned is None:
            issues.append(f"{req.name}: dependency must be exact-pinned with == ({raw})")
            continue
        if not exact_required and pinned is not None:
            issues.append(
                f"{req.name}: dependency must use a compatible range, not an exact pin ({raw})"
            )
            continue
        if not exact_required and not has_compatible_range(raw):
            issues.append(
                f"{req.name}: dependency must use a bounded compatible range ({raw})"
            )
            continue
        if package in constraints:
            issues.append(f"{req.name}: duplicate dependency entries found")
            continue
        constraints[package] = raw

    expected = set(packages)
    missing = sorted(expected - set(constraints))
    for package in missing:
        requirement = "exact dependency pin" if exact_required else "dependency constraint"
        issues.append(f"{package}: missing {requirement}")

    if issues:
        raise SystemExit("\n".join(issues))

    return constraints


def extract_absent_packages(dependencies: Iterable[str], *, packages: Iterable[str]) -> list[str]:
    found: list[str] = []
    canonical = {package.lower(): package for package in packages}
    for raw in dependencies:
        req = parse_requirement(raw)
        package = canonical.get(req.name.lower())
        if package:
            found.append(raw)
    return found


def extract_manifest_package_authority(
    manifest: dict[str, object],
    *,
    packages: Iterable[str],
) -> dict[str, dict[str, str]]:
    entries = manifest.get("packages")
    if not isinstance(entries, list):
        raise SystemExit("Compatibility manifest missing packages list")

    expected = set(packages)
    authority: dict[str, dict[str, str]] = {}
    issues: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise SystemExit("Compatibility manifest package entries must be objects")
        package = entry.get("package")
        cli_range = entry.get("cli_range")
        cli_reference = entry.get("cli_reference")
        artifact_sha256 = entry.get("artifact_sha256")
        locked_version = entry.get("locked_version")
        if not isinstance(package, str) or not isinstance(locked_version, str):
            raise SystemExit("Manifest package entries must include package and locked_version")
        if isinstance(cli_reference, str):
            if cli_range is not None or not isinstance(artifact_sha256, str):
                raise SystemExit(
                    f"{package}: a cli_reference entry needs artifact_sha256 and no cli_range"
                )
        elif not isinstance(cli_range, str):
            raise SystemExit(
                "Manifest package entries must include cli_range, or cli_reference with artifact_sha256"
            )
        if package not in expected:
            issues.append(f"{package}: manifest package is not part of the CLI release authority set")
            continue
        if package in authority:
            issues.append(f"{package}: duplicate manifest package entry")
            continue
        try:
            if isinstance(cli_range, str):
                SpecifierSet(cli_range)
            Version(locked_version)
        except Exception as exc:
            raise SystemExit(f"{package}: invalid manifest version authority") from exc
        if isinstance(cli_reference, str):
            authority[package] = {
                "cli_reference": cli_reference,
                "artifact_sha256": str(artifact_sha256),
                "locked_version": locked_version,
            }
        else:
            authority[package] = {
                "cli_range": str(cli_range),
                "locked_version": locked_version,
            }

    missing = sorted(expected - set(authority))
    if missing:
        issues.append("manifest missing shared packages: " + ", ".join(missing))
    if issues:
        raise SystemExit("\n".join(issues))
    return authority


def extract_manifest_retired_packages(manifest: dict[str, object]) -> set[str]:
    entries = manifest.get("retired_packages", [])
    if not isinstance(entries, list):
        raise SystemExit("Compatibility manifest retired_packages must be a list")
    retired: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise SystemExit("Compatibility manifest retired package entries must be objects")
        package = entry.get("package")
        status = entry.get("status")
        if not isinstance(package, str) or not isinstance(status, str):
            raise SystemExit("Retired package entries must include package and status")
        if status != "retired-for-cli-release":
            raise SystemExit(f"{package}: unsupported retired package status {status!r}")
        retired.add(package)
    return retired


def collect_manifest_alignment_issues(
    cli_constraints: dict[str, str],
    lock_versions: dict[str, str],
    manifest_authority: dict[str, dict[str, str]],
) -> list[str]:
    issues: list[str] = []
    for package, authority in manifest_authority.items():
        if "cli_reference" in authority:
            expected_lock = authority["locked_version"]
            if lock_versions[package] != expected_lock:
                issues.append(
                    f"{package} uv.lock version {lock_versions[package]} does not match release authority {expected_lock}"
                )
            continue
        expected_range = SpecifierSet(authority["cli_range"])
        actual_range = requirement_specifier(cli_constraints[package])
        if actual_range != expected_range:
            issues.append(
                f"{package} CLI range {actual_range} does not match release authority {expected_range}"
            )

        expected_lock = authority["locked_version"]
        actual_lock = lock_versions[package]
        if actual_lock != expected_lock:
            issues.append(
                f"{package} uv.lock version {actual_lock} does not match release authority {expected_lock}"
            )
        if Version(expected_lock) not in expected_range:
            issues.append(
                f"{package} release authority lock {expected_lock} is outside manifest CLI range {expected_range}"
            )
    return issues


def extract_lock_versions(lockfile: dict[str, object], *, packages: Iterable[str]) -> dict[str, str]:
    package_tables = lockfile.get("package")
    if not isinstance(package_tables, list):
        raise SystemExit("Invalid uv.lock: missing [[package]] entries")

    canonical = {package.lower(): package for package in packages}
    versions: dict[str, str] = {}
    for entry in package_tables:
        if not isinstance(entry, dict):
            continue
        raw_name = entry.get("name")
        raw_version = entry.get("version")
        if not isinstance(raw_name, str) or not isinstance(raw_version, str):
            continue
        package = canonical.get(raw_name.lower())
        if package:
            versions[package] = raw_version

    missing = sorted(set(packages) - set(versions))
    if missing:
        raise SystemExit(
            "uv.lock is missing resolved package versions: " + ", ".join(missing)
        )
    return versions


def collect_reference_lock_issues(
    lockfile: dict[str, object], manifest_authority: dict[str, dict[str, str]]
) -> list[str]:
    """A direct-reference package must be locked from its URL with the recorded wheel hash."""
    issues: list[str] = []
    tables = lockfile.get("package")
    entries = [entry for entry in tables if isinstance(entry, dict)] if isinstance(tables, list) else []
    for package, authority in manifest_authority.items():
        url = authority.get("cli_reference")
        if url is None:
            continue
        expected_hash = f"sha256:{authority['artifact_sha256']}"
        entry = next((item for item in entries if str(item.get("name", "")).lower() == package.lower()), None)
        if entry is None:
            continue  # extract_lock_versions already reports a missing package
        source = entry.get("source")
        if not isinstance(source, dict) or source.get("url") != url:
            issues.append(f"{package} uv.lock source {source!r} is not the sanctioned release artifact {url}")
        wheels = entry.get("wheels")
        hashes = {wheel.get("hash") for wheel in wheels if isinstance(wheel, dict) and wheel.get("url") == url} if isinstance(wheels, list) else set()
        if hashes != {expected_hash}:
            issues.append(
                f"{package} uv.lock wheel hash {sorted(str(h) for h in hashes)} does not match the release authority {expected_hash}"
            )
    return issues


def collect_installed_version_issues(
    lock_versions: dict[str, str],
    *,
    packages: Iterable[str],
    version_reader: Callable[[str], str] = importlib.metadata.version,
) -> tuple[dict[str, str], list[str]]:
    installed_versions: dict[str, str] = {}
    issues: list[str] = []
    for package in packages:
        lock_version = lock_versions[package]
        try:
            installed_version = version_reader(package)
        except importlib.metadata.PackageNotFoundError:
            issues.append(
                f"{package} is not installed in the active environment; "
                f"uv.lock version is {lock_version}. "
                f"Remediation: {INSTALLED_DRIFT_REMEDIATION}"
            )
            continue
        installed_versions[package] = installed_version
        if installed_version != lock_version:
            issues.append(
                f"{package} installed version {installed_version} does not match "
                f"uv.lock version {lock_version}. "
                f"Remediation: {INSTALLED_DRIFT_REMEDIATION}"
            )
    return installed_versions, issues


def extract_overrides(pyproject: dict[str, object]) -> list[str]:
    tool = pyproject.get("tool")
    if not isinstance(tool, dict):
        return []
    uv = tool.get("uv")
    if not isinstance(uv, dict):
        return []
    overrides = uv.get("override-dependencies", [])
    if not isinstance(overrides, list):
        raise SystemExit("Invalid pyproject.toml: [tool.uv].override-dependencies must be a list")
    return [str(entry) for entry in overrides]


def collect_override_issues(overrides: Iterable[str]) -> list[str]:
    issues: list[str] = []
    for entry in overrides:
        req = parse_requirement(entry)
        if req.name.startswith("spec-kitty-"):
            issues.append(
                f"Emergency override still present for {req.name}: {entry}. "
                "Release pins must align without tool.uv override-dependencies."
            )
    return issues


def main() -> int:
    args = parse_args()
    manifest = load_json(args.compatibility_manifest)
    manifest_authority = extract_manifest_package_authority(manifest, packages=PACKAGES)
    manifest_retired = extract_manifest_retired_packages(manifest)
    missing_retired = sorted(set(RETIRED_PACKAGES) - manifest_retired)
    if missing_retired:
        raise SystemExit(
            "Compatibility manifest missing retired package authority: "
            + ", ".join(missing_retired)
        )

    cli_pyproject = load_toml(args.pyproject)
    assert cli_pyproject is not None
    cli_dependencies = extract_dependencies(cli_pyproject)
    sanctioned = {
        package: authority["cli_reference"]
        for package, authority in manifest_authority.items()
        if "cli_reference" in authority
    }
    cli_constraints = extract_constraints(
        cli_dependencies, packages=PACKAGES, sanctioned_references=sanctioned
    )
    retired = extract_absent_packages(cli_dependencies, packages=RETIRED_PACKAGES)

    issues = collect_override_issues(extract_overrides(cli_pyproject))
    if retired:
        issues.append(
            "Retired runtime package must not be a CLI dependency: "
            + ", ".join(retired)
        )

    lockfile = load_toml(args.lockfile)
    assert lockfile is not None
    lock_versions = extract_lock_versions(lockfile, packages=PACKAGES)
    issues.extend(
        collect_manifest_alignment_issues(cli_constraints, lock_versions, manifest_authority)
    )
    issues.extend(collect_reference_lock_issues(lockfile, manifest_authority))

    summary: list[str] = [
        f"release train: {manifest.get('release_train', 'unknown')}",
        f"cli spec-kitty-events: {cli_constraints['spec-kitty-events']} (uv.lock {lock_versions['spec-kitty-events']})",
        f"cli spec-kitty-tracker: {cli_constraints['spec-kitty-tracker']} (uv.lock {lock_versions['spec-kitty-tracker']})",
        "cli spec-kitty-runtime: retired / not a dependency",
    ]
    for package, version in lock_versions.items():
        if package in sanctioned:
            continue  # a direct reference pins one artifact; its version is checked against the manifest
        if not requirement_contains_version(cli_constraints[package], version):
            issues.append(
                f"{package} uv.lock version {version} is outside CLI constraint "
                f"{cli_constraints[package]}"
            )

    if args.check_installed:
        installed_versions, installed_issues = collect_installed_version_issues(
            lock_versions, packages=PACKAGES
        )
        issues.extend(installed_issues)
        for package in PACKAGES:
            installed_version = installed_versions.get(package, "not installed")
            summary.append(
                f"installed {package}: {installed_version} (uv.lock {lock_versions[package]})"
            )

    runtime_pyproject = load_toml(args.runtime_pyproject)
    if runtime_pyproject is not None:
        summary.append(
            "runtime spec-kitty-events: ignored; spec-kitty-runtime is retired for CLI releases"
        )

    print("Shared Package Drift Summary")
    print("----------------------------")
    for line in summary:
        print(f"- {line}")

    if issues:
        print("\nShared package drift violations:")
        for idx, issue in enumerate(issues, start=1):
            print(f"  {idx}. {issue}")
        return 1

    print("\nShared package drift check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
