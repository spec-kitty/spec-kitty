"""Owner test for the adversarial-squad doctrine.

Pins the shape of the single-owner squad doctrine: ``adversarial-squad-deployment``
(the procedure) is the ONLY shipped artifact that states the squad playbook,
the point-cut list, the profile-per-task rule, and the findings-disposition
contract. Every other citer references it by id instead of restating it.
Absence of the retired ``adversarial-squad-cadence`` styleguide is guarded in
``test_retired_ids_absent.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from charter.offering import pack_paths
from charter.offering.agent_profiles.repository import AgentProfileRepository
from charter.offering.artifact_kinds import ArtifactKind

from tests.charter_offering._single_owner_detectors import (
    has_headcount_language,
    restates_point_cut_list,
)

pytestmark = [pytest.mark.unit, pytest.mark.fast, pytest.mark.doctrine]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BUILT_IN_ROOT = pack_paths.built_in_root()

_PROCEDURE_PATH = _BUILT_IN_ROOT / "procedures" / "adversarial-squad-deployment.procedure.yaml"
_SKILL_PATH = _REPO_ROOT / "src" / "charter" / "offering" / "skills" / "adversarial-squad" / "SKILL.md"

_CASTING_ANCHOR = "Example casting (examples, not rules):"
_CASTING_LINE_RE = re.compile(r"^\s*-\s*(?P<label>[a-z][a-z-]*)\s*:\s*(?P<ids>(?:`[a-z][a-z0-9-]*`,?\s*)+)—", re.MULTILINE)
_ID_RE = re.compile(r"`([a-z][a-z0-9-]*)`")

_VALID_CASTING_LABELS = frozenset({"pre-spec", "post-spec", "post-plan", "post-tasks", "pre-merge", "ad-hoc", "escalation"})

# Fixture reproducing a SKILL.md "When to use" block that restates the point-cut
# list byte-for-byte. Used as the detector's positive control so a vacuous
# detector cannot pass silently.
_RESTATED_POINT_CUT_LIST_FIXTURE = """\
A squad is worth its tokens at a high-leverage point-cut where one reviewer's blind spot
is expensive:

- **after `/spec-kitty.specify`** -> pre-spec investigation (scope, prior art, live repros)
- **after `/spec-kitty.plan`** -> post-planning brownfield check (foldable issues, split-brain, deprecations)
- **after `/spec-kitty.tasks`** -> post-tasks anti-laziness pass (fakeable DoDs, decomposition realism)
- **before merge** -> architectural-gate / cross-base sweep
- **ad-hoc decision** -> proponent + adversaries + synthesizer (e.g. delete-vs-migrate)
"""


def _raw_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _profile_repo() -> AgentProfileRepository:
    return AgentProfileRepository(built_in_dir=pack_paths.built_in_dir(ArtifactKind.AGENT_PROFILE))


def _parse_casting_block(text: str) -> list[tuple[str, list[str]]]:
    """Parse the procedure notes' casting table into (label, [ids]) rows."""
    anchor_index = text.index(_CASTING_ANCHOR)
    tail = text[anchor_index:]
    rows: list[tuple[str, list[str]]] = []
    for match in _CASTING_LINE_RE.finditer(tail):
        label = match.group("label")
        ids = _ID_RE.findall(match.group("ids"))
        rows.append((label, ids))
    return rows


# ---------------------------------------------------------------------------
# The profile-per-task rule
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# The single point-cut list
# ---------------------------------------------------------------------------


def test_point_cut_detector_positive_control() -> None:
    """The detector must flag a SKILL.md 'When to use' block that restates the list."""
    assert restates_point_cut_list(_RESTATED_POINT_CUT_LIST_FIXTURE)


def test_skill_does_not_restate_the_point_cut_list() -> None:
    assert not restates_point_cut_list(_raw_text(_SKILL_PATH))


# ---------------------------------------------------------------------------
# No headcount in the procedure or the skill
# ---------------------------------------------------------------------------


def test_headcount_detector_positive_control() -> None:
    assert has_headcount_language("Invariants: bounded (3-4)")
    assert has_headcount_language("3-4 distinct lenses")
    assert has_headcount_language("three to four distinct lenses"), "word-number range must be flagged, not just the digit-range form"


def test_skill_has_no_headcount() -> None:
    assert not has_headcount_language(_raw_text(_SKILL_PATH))


# ---------------------------------------------------------------------------
# Model tier delegated to model-task-routing
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# The procedure carries the squad-cadence guidance (highest-value point-cut, timebox)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# squad-delegate cross-reference
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("profile_id", ["debugger-debbie", "paula-patterns"])
def test_fixed_lens_profiles_declare_squad_delegate_mode(profile_id: str) -> None:
    repo = _profile_repo()
    profile = repo.get(profile_id)
    assert profile is not None, f"{profile_id} must be loadable"
    mode_names = {m.mode for m in profile.mode_defaults}
    assert "squad-delegate" in mode_names, f"{profile_id} must declare a squad-delegate mode"


# ---------------------------------------------------------------------------
# Reference ratchets: citers name the procedure
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Findings-disposition contract
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Casting table
# ---------------------------------------------------------------------------


def test_casting_table_labels_and_ids_resolve() -> None:
    text = _raw_text(_PROCEDURE_PATH)
    rows = _parse_casting_block(text)
    assert rows, "expected at least one casting row"

    repo = _profile_repo()
    escalation_ids: set[str] = set()
    for label, ids in rows:
        assert label in _VALID_CASTING_LABELS, f"unexpected casting label: {label}"
        assert ids, f"casting row for '{label}' has no ids"
        for profile_id in ids:
            profile = repo.get(profile_id)
            assert profile is not None, f"casting id '{profile_id}' must resolve via AgentProfileRepository"
        if label == "escalation":
            escalation_ids.update(ids)
        else:
            for profile_id in ids:
                profile = repo.get(profile_id)
                assert profile is not None
                assert "first-occurrence" not in profile.specialization.avoidance_boundary, (
                    f"'{profile_id}' avoids first-occurrence work and must only be cast on escalation, not '{label}'"
                )

    first_occurrence_avoiders = {
        profile_id
        for profile_id in escalation_ids
        if (profile := repo.get(profile_id)) is not None and "first-occurrence" in profile.specialization.avoidance_boundary
    }
    assert {"debugger-debbie", "paula-patterns"} <= first_occurrence_avoiders


def test_casting_table_negative_control_rejects_researcher_ryan() -> None:
    """A casting line naming researcher-ryan parses but must not resolve.

    Feeds a mutated casting line through the same ``_parse_casting_block``
    parser the real assertions use, then through ``AgentProfileRepository``,
    so this control exercises "a line casting researcher-ryan fails" end to
    end rather than only checking the resolver in isolation.
    """
    mutated_text = f"{_CASTING_ANCHOR}\n- escalation: `researcher-ryan` — mutated casting row\n"
    rows = _parse_casting_block(mutated_text)
    assert rows, "expected the mutated casting line to parse"
    label, ids = rows[0]
    assert label == "escalation"
    assert "researcher-ryan" in ids

    repo = _profile_repo()
    for profile_id in ids:
        assert repo.get(profile_id) is None, f"casting id '{profile_id}' must not resolve via AgentProfileRepository"


def test_casting_table_ids_are_shipped_builtin_profiles() -> None:
    shipped = frozenset(profile.profile_id for profile in _profile_repo().list_all())
    text = _raw_text(_PROCEDURE_PATH)
    rows = _parse_casting_block(text)
    all_ids = {profile_id for _, ids in rows for profile_id in ids}
    missing = all_ids - shipped
    assert not missing, f"casting ids that are not shipped built-in agent profiles: {sorted(missing)}"
    assert {"doctrine-daphne", "randy-reducer"} <= all_ids
