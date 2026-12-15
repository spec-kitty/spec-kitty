"""Stale-entry guard over `pyproject.toml`'s `[tool.ruff.format].exclude`.

Issue #559 (filed by the adversarial squad reviewing #531, which introduced
the exclude list): nothing caught stale entries (a reformatted or renamed
file's entry silently drops out of the format gate forever). This guard
asserts the property live, against the real ruff config: every entry is an
exact path that exists and that `ruff format` would still reformat.

It does not cap the size of the list. A new entry is visible in the diff of
`pyproject.toml` and is judged in review (charter, Allowlist Policy).
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

pytestmark = [pytest.mark.architectural, pytest.mark.fast]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PYPROJECT = _REPO_ROOT / "pyproject.toml"


def _load_exclude_list() -> list[str]:
    config = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    return config["tool"]["ruff"]["format"]["exclude"]


def test_exclude_list_has_no_duplicate_or_glob_entries() -> None:
    """The baseline is a flat list of exact paths, never a glob or a repeat.

    A glob or duplicate would let one line quietly cover more files than the
    header comment's "remove entries as files are reformatted" policy can
    account for.
    """
    entries = _load_exclude_list()
    duplicates = {entry for entry in entries if entries.count(entry) > 1}
    assert not duplicates, f"Duplicate exclude entries: {sorted(duplicates)}"
    globs = [entry for entry in entries if "*" in entry]
    assert not globs, f"Glob exclude entries widen scope silently: {globs}"


def test_every_exclude_entry_exists_on_disk() -> None:
    """A renamed or deleted file's entry must be removed, not left dangling.

    A dangling entry is a permanently-unguarded path with no signal that it
    ever mattered — the second gap #559 identified.
    """
    entries = _load_exclude_list()
    missing = [entry for entry in entries if not (_REPO_ROOT / entry).exists()]
    assert not missing, (
        f"{len(missing)} exclude entries no longer exist on disk: "
        f"{missing[:20]}{'...' if len(missing) > 20 else ''}. Remove stale "
        "entries when their file is renamed or deleted."
    )


def test_every_exclude_entry_still_genuinely_reformats() -> None:
    """No entry may protect a file that already passes `ruff format --check`.

    Once a file is reformatted, its entry becomes dead weight: it still
    silently drops the file out of the format gate even though the gate
    would now pass anyway. Passing every entry explicitly bypasses the
    exclude list itself (explicit paths on the command line are always
    checked), so a file that ruff would now format cleanly shows up as
    absent from the "Would reformat" output.
    """
    entries = _load_exclude_list()
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--check",
            "--no-cache",
            *entries,
        ],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    reformatted = {line.removeprefix("Would reformat: ").strip() for line in proc.stdout.splitlines() if line.startswith("Would reformat: ")}
    unformattable = {
        line.removeprefix("error: Failed to format ").split(":", 1)[0].strip() for line in proc.stderr.splitlines() if line.startswith("error: Failed to format ")
    }
    assert not unformattable, (
        f"{len(unformattable)} exclude entries cannot be checked by "
        f"`ruff format`: {sorted(unformattable)[:20]}"
        f"{'...' if len(unformattable) > 20 else ''}. This is not evidence "
        "that they are formatted; remove the invalid entry or use a "
        "formatter that supports it.\nruff stderr:\n"
        f"{proc.stderr}"
    )
    assert proc.returncode in (0, 1), (
        f"`ruff format --check` failed before the clean-entry inference could be made.\nreturn code: {proc.returncode}\nruff stderr:\n{proc.stderr}"
    )
    already_clean = [entry for entry in entries if entry not in reformatted and entry not in unformattable]
    assert not already_clean, (
        f"{len(already_clean)} exclude entries are already formatted and no "
        f"longer need the exclusion: {already_clean[:20]}"
        f"{'...' if len(already_clean) > 20 else ''}. Remove them from "
        "`[tool.ruff.format].exclude`.\nruff stderr:\n"
        f"{proc.stderr}"
    )


def test_unformattable_exclude_entry_is_not_reported_as_clean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A formatter error must not be mistaken for a successful clean check."""
    monkeypatch.setattr(sys.modules[__name__], "_load_exclude_list", lambda: ["README.md"])
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            args=[],
            returncode=2,
            stdout="",
            stderr=("error: Failed to format README.md: Markdown formatting is experimental, enable preview mode.\n"),
        ),
    )

    with pytest.raises(AssertionError) as caught:
        test_every_exclude_entry_still_genuinely_reformats()

    failure = str(caught.value)
    assert "cannot be checked by `ruff format`" in failure
    assert "README.md" in failure
    assert "already formatted" not in failure


def test_unexpected_ruff_failure_is_not_reported_as_clean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Any other ruff failure is reported as a failed check, not cleanliness."""
    monkeypatch.setattr(sys.modules[__name__], "_load_exclude_list", lambda: ["example.py"])
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            args=[],
            returncode=2,
            stdout="",
            stderr="error: Internal ruff failure\n",
        ),
    )

    with pytest.raises(AssertionError, match="failed before the clean-entry inference"):
        test_every_exclude_entry_still_genuinely_reformats()
