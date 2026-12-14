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
    """Record fixture acceptance when *args* is a fresh ``consolidate --mission <slug>`` run (not ``--abort`` / ``--resume``)."""
    if not args or args[0] != "consolidate" or "--abort" in args or "--resume" in args or "--mission" not in args:
        return
    record_fixture_acceptance(repo, args[args.index("--mission") + 1])
