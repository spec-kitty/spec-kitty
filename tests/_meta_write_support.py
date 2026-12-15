"""Test-only helper that seeds a ``meta.json`` in the canonical sorted-key form (no lock: fixtures are single-threaded)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def write_meta_canonical(meta_path: Path, meta: dict[str, Any]) -> None:
    """Persist ``meta`` as sorted-key, 2-space-indented JSON with a trailing newline."""
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


#: The acceptance record ``spec-kitty accept`` writes into ``meta.json`` (``record_acceptance``). A
#: fixture that models a Mission ready to consolidate carries it: ``consolidate`` refuses a Mission
#: with no recorded acceptance (``ACCEPTANCE_NOT_RECORDED``, #8241).
ACCEPTED_META_FIELDS: dict[str, str] = {
    "accepted_at": "2026-01-01T00:00:00+00:00",
    "accepted_by": "fixture-acceptor",
    "acceptance_mode": "local",
}


def record_fixture_acceptance(repo: Path, mission_slug: str) -> None:
    """Record acceptance the way ``spec-kitty accept`` does (``record_acceptance``) and commit ``meta.json``.

    For fixtures built through the real CLI that then consolidate: ``consolidate`` refuses a Mission
    with no recorded acceptance (#8241). Idempotent: an existing ``accepted_at`` is left alone.
    """
    import subprocess

    from specify_cli.acceptance import accept_record_dir
    from specify_cli.mission_metadata import load_meta, record_acceptance

    record_dir = accept_record_dir(repo, mission_slug)
    if (load_meta(record_dir) or {}).get("accepted_at"):
        return
    record_acceptance(record_dir, accepted_by=ACCEPTED_META_FIELDS["accepted_by"], mode="local")
    subprocess.run(["git", "-C", str(record_dir), "add", "meta.json"], check=True)
    subprocess.run(["git", "-C", str(record_dir), "commit", "-qm", "chore: record fixture acceptance"], check=True)


def accept_before_consolidate(repo: Path, args: Sequence[str]) -> None:
    """Record fixture acceptance when *args* is a fresh ``consolidate --mission <slug>`` run (not ``--abort`` / ``--resume``).

    Leaves acceptance alone when the directory ``accept`` would write holds no ``meta.json``, the
    way ``consolidate`` defers an absent ``meta.json`` to its placement refusal: a re-run after
    ``--abort`` reads a coordination surface the CLI rematerializes itself, so a Mission accepted
    there earlier stays accepted, and one never accepted is still refused by the CLI.
    """
    if not args or args[0] != "consolidate" or "--abort" in args or "--resume" in args or "--mission" not in args:
        return
    from specify_cli.acceptance import accept_record_dir

    mission_slug = args[args.index("--mission") + 1]
    if not (accept_record_dir(repo, mission_slug) / "meta.json").is_file():
        return
    record_fixture_acceptance(repo, mission_slug)


def stamp_fixture_acceptance(repo: Path, mission_slug: str) -> None:
    """Merge :data:`ACCEPTED_META_FIELDS` into the ``meta.json`` ``accept`` writes, and commit it when it is tracked.

    For a fixture whose minimal ``meta.json`` the real recorder's validation would reject (it lacks
    fields ``agent mission create`` writes). Reads the same directory ``consolidate`` reads.
    """
    import json
    import subprocess

    from specify_cli.acceptance import accept_record_dir

    meta_path = accept_record_dir(repo, mission_slug) / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update(ACCEPTED_META_FIELDS)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    tracked = subprocess.run(["git", "-C", str(meta_path.parent), "ls-files", "--error-unmatch", "meta.json"], capture_output=True, check=False)
    if tracked.returncode == 0:
        subprocess.run(["git", "-C", str(meta_path.parent), "commit", "-qm", "chore: record fixture acceptance", "--", "meta.json"], check=True)
