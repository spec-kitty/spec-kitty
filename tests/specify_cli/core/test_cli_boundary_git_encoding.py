"""UTF-8 git metadata retains non-ASCII exclusion patterns."""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.core.git_ops import exclude_from_git_index

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def test_non_ascii_repository_exclusions(tmp_path: Path) -> None:
    exclude = tmp_path / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True)
    exclude.write_text("déjà/\n", encoding="utf-8")
    exclude_from_git_index(tmp_path, ["déjà/", "nouveau-é/"])
    assert exclude.read_text(encoding="utf-8").count("déjà/") == 1
    assert "nouveau-é/" in exclude.read_text(encoding="utf-8")
