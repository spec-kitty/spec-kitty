"""#8219: a real ``consolidate``, then ``accept``, through the real CLI.

Before the fix every route (``auto``, ``local``, ``pr``, an attestation) failed late with
``IMPLEMENTATION_UNREADABLE`` and a remedy that asked for the pruned lane branches back, on an
unprotected target too. Now each refuses up front with ``CONSOLIDATION_ALREADY_CLOSED``, names the
supported order (accept, then consolidate) and writes nothing. The supported order itself is
``tests/integration/test_accept_pr_then_consolidate_8009.py``; the per-PR guard is
``tests/specify_cli/acceptance/test_accept_after_closed_consolidation_8219.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import _BANNER, _commit_specs, _git, _sk, drive
from tests.integration.test_accept_consolidate_canceled_lane_7881 import _setup

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_CODE = "CONSOLIDATION_ALREADY_CLOSED"


def test_accept_after_a_real_consolidate_refuses_on_every_route_and_writes_nothing(tmp_path: Path) -> None:
    mission = _setup(tmp_path, wp02_depends_on_wp01=False)
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    drive(mission, "WP02", "T2", implementer="alice", reviewer="bob", owned_path="src/m2/real.py")
    _sk(mission, "agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass", "--actor", "operator", "--evidence", "qa")
    _commit_specs(mission.repo)
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug)
    assert consolidated.returncode == 0 and _BANNER in consolidated.stdout + consolidated.stderr, (consolidated.stdout + consolidated.stderr)[-3000:]
    _commit_specs(mission.repo)

    events = mission.feature_dir / "status.events.jsonl"
    meta = mission.feature_dir / "meta.json"
    for route in (("--mode", "auto"), ("--mode", "local"), ("--mode", "pr"), ("--attest-no-implementation", "WP01", "--attest-reason", "QA")):
        before = (_git(mission.repo, "rev-parse", "HEAD"), _git(mission.repo, "status", "--porcelain"), events.read_bytes(), meta.read_bytes())

        accepted = _sk(mission, "accept", "--mission", mission.slug, "--lenient", "--json", *route)

        assert accepted.returncode == 1, (route, accepted.stdout[-3000:], accepted.stderr[-3000:])
        payload = json.loads(accepted.stdout)
        assert payload["error_code"] == _CODE, (route, payload)
        assert "before `spec-kitty consolidate`" in payload["error"], (route, payload)
        after = (_git(mission.repo, "rev-parse", "HEAD"), _git(mission.repo, "status", "--porcelain"), events.read_bytes(), meta.read_bytes())
        assert after == before, f"accept wrote something on route {route}"
