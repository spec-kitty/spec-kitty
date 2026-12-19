"""Pinning tests for the substantive-plan gate's tolerance of source formats.

WP01 / FR-013 (#1896): ``_has_substantive_technical_context`` must accept a
Technical Context section whose fields are rendered as Markdown bullets
(``- **Language/Version**: ...``) — the exact shape the canonical plan
template emits — not only the un-bulleted ``**Field**: value`` form. A real,
populated bulleted section was previously rejected as non-substantive,
falsely blocking ``setup-plan``.

These tests pin the FIXED behaviour: mutate the peer-field regex back to the
bullet-intolerant form and ``test_bulleted_technical_context_is_substantive``
fails — proving the pin genuinely reproduces #1896.

WP03 / #3832 (FR-006/FR-008, NFR-003/004/005): the classes below extend this
file with the template-derived, per-mission-type generalization of the same
gate. ``TestNonVacuityFixtureMatrix`` is the NFR-005 proof obligation —  a
positive (must PASS) and negative (must FAIL) fixture for every mission type
the gate applies to (``software-dev``, ``research`` and ``plan``; the
scaffolds are the pinned Open Packs templates, since Core ships none, and the
pinned revision carries no ``documentation`` type, so that type keeps only its
positive case). ``software-dev``'s own
positive/negative coverage already exists above and in
``tests/integration/test_specify_plan_commit_boundary.py`` (NFR-003: unchanged
behaviour) — the matrix below adds a same-shape direct-call pair for
self-containment of the table plan.md documents.

#3830 (fix round, severity 3+4): the ``qa`` mission-type name was removed
from core's hardcoded ``_PLAN_FIELD_DECLARATIONS`` — core must not carry a
field declaration for an org-tier pack it has never seen (a real
``qa`` pack's shipped template uses numbered headings and has no bold
``Primary Item`` field at all, so the old core entry matched on name and
then failed permanently with misleading guidance). The pack-provided
declaration seam that once let a custom type's own pack register its plan
fields was cut with the governance package (WP02, core-consumes-only): a type
Core registers no declaration for fails closed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.missions._substantive import (
    _is_plan_substantive_for_type,
    _PLAN_FIELD_DECLARATIONS,
    describe_technical_context_gap,
    is_substantive,
)
from specify_cli.requirement_mapping import parse_requirement_ids_from_spec_md
from tests._support.mission_definition import PINNED_DEFINITIONS, record_mission_type

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _research_mission(tmp_path: Path, *, recorded: bool = True) -> Path:
    """A research Mission directory, with the pinned research definition recorded in it."""
    mission_dir = tmp_path / "kitty-specs" / "research-mission"
    mission_dir.mkdir(parents=True)
    if recorded:
        record_mission_type(mission_dir, "research")
    return mission_dir


def _question_and_scope_filled() -> str:
    template = (PINNED_DEFINITIONS / "research/templates/research-spec-template.md").read_text(encoding="utf-8")
    body = template.replace("[What specific question does this research aim to answer?]", "Which process is most reliable?")
    return body.replace("[What will be investigated]", "The process in three teams")


def test_research_template_with_only_question_and_scope_filled_is_not_substantive(tmp_path: Path) -> None:
    """Requirement rows left exactly as the recorded spec template wrote them are scaffold.

    The template is read from the Mission's recorded definition
    (``<mission>/mission-type/``), never from a pack (FR-003).
    """
    spec = _research_mission(tmp_path) / "spec.md"
    spec.write_text(_question_and_scope_filled(), encoding="utf-8")
    assert not is_substantive(spec, "spec", mission_type="research")


def test_research_spec_compares_against_the_recorded_template_only(tmp_path: Path) -> None:
    """The recorded template decides which rows are scaffold; no template means no comparison.

    Same spec text in both Missions: with the research definition recorded, its
    unedited unbracketed rows (DR-002, AR-002, QR-...) match the recorded
    template and do not count; in a Mission that recorded no definition there
    is no template to compare against, so those rows count as written.
    Editing one row of each kind away from the recorded template makes the
    recorded Mission's spec substantive (the positive control).
    """
    body = _question_and_scope_filled()
    recorded = _research_mission(tmp_path / "recorded") / "spec.md"
    unrecorded = _research_mission(tmp_path / "unrecorded", recorded=False) / "spec.md"
    recorded.write_text(body, encoding="utf-8")
    unrecorded.write_text(body, encoding="utf-8")

    assert not is_substantive(recorded, "spec", mission_type="research")
    assert is_substantive(unrecorded, "spec", mission_type="research")

    edited = body.replace(
        "All sources MUST be documented in `research/source-register.csv`",
        "All sources MUST be documented in the team's source register",
    ).replace(
        "Methodology MUST be clearly documented and reproducible",
        "Methodology MUST be documented so a second team can repeat it",
    )
    qr_rows = [line for line in edited.splitlines() if "**QR-" in line and "[" not in line]
    assert qr_rows, "fixture setup: the recorded template carries no unbracketed QR row"
    edited = edited.replace(qr_rows[0], qr_rows[0] + " for every claim")
    recorded.write_text(edited, encoding="utf-8")
    assert is_substantive(recorded, "spec", mission_type="research")


# Canonical bulleted Technical Context (real values) — the plan-template shape.
_BULLETED_REAL = """# Implementation Plan

## Technical Context
- **Language/Version**: Python 3.12
- **Primary Dependencies**: typer, rich, ruamel.yaml
- **Testing**: pytest

## Constitution Check
"""

# Bulleted form but every value is still a placeholder → NOT substantive.
_BULLETED_PLACEHOLDERS = """# Implementation Plan

## Technical Context
- **Language/Version**: [e.g., Python 3.12]
- **Primary Dependencies**: [e.g., typer]
- **Testing**: [NEEDS CLARIFICATION]

## Constitution Check
"""

# Real Language/Version but every PEER field is a placeholder → not substantive,
# and the gap reason should name the peer-field shape.
_BULLETED_PEERS_PLACEHOLDER = """# Implementation Plan

## Technical Context
- **Language/Version**: Python 3.12
- **Primary Dependencies**: [e.g., typer]
- **Testing**: [NEEDS CLARIFICATION]

## Constitution Check
"""

# Un-bulleted form (already worked before #1896) — guard against regressing it.
_PLAIN_REAL = """# Implementation Plan

## Technical Context
**Language/Version**: Python 3.12
**Primary Dependencies**: typer, rich

## Constitution Check
"""

# Asterisk-bullet variant (``* **Field**: value``).
_STAR_BULLETED_REAL = """# Implementation Plan

## Technical Context
* **Language/Version**: Python 3.12
* **Primary Dependencies**: typer, rich

## Constitution Check
"""


def test_bulleted_technical_context_is_substantive() -> None:
    """#1896 pin: a real, dash-bulleted Technical Context is substantive."""
    assert _is_plan_substantive_for_type(_BULLETED_REAL, "software-dev") is True


def test_star_bulleted_technical_context_is_substantive() -> None:
    """The asterisk-bullet rendering is equally tolerated."""
    assert _is_plan_substantive_for_type(_STAR_BULLETED_REAL, "software-dev") is True


def test_bulleted_placeholders_remain_non_substantive() -> None:
    """Bulleting MUST NOT relax the placeholder filter (no false positives)."""
    assert _is_plan_substantive_for_type(_BULLETED_PLACEHOLDERS, "software-dev") is False


def test_plain_technical_context_still_substantive() -> None:
    """The pre-#1896 un-bulleted shape keeps passing (no regression)."""
    assert _is_plan_substantive_for_type(_PLAIN_REAL, "software-dev") is True


def test_describe_gap_none_when_substantive() -> None:
    """No gap is reported for a real bulleted section."""
    assert describe_technical_context_gap(_BULLETED_REAL) is None


def test_describe_gap_names_peer_field_format() -> None:
    """FR-013: real Language/Version but placeholder peers → name the format."""
    reason = describe_technical_context_gap(_BULLETED_PEERS_PLACEHOLDER)
    assert reason is not None
    # The diagnostic must mention the offending peer-field shape.
    assert "peer field" in reason
    assert "bulleted" in reason


def test_describe_gap_names_language_version_when_missing() -> None:
    """A placeholder Language/Version is reported with field-level precision."""
    reason = describe_technical_context_gap(_BULLETED_PLACEHOLDERS)
    assert reason is not None
    assert "Language/Version" in reason


def test_describe_gap_missing_section() -> None:
    """An absent Technical Context section is named explicitly."""
    reason = describe_technical_context_gap("# Plan\n\n## Other\n")
    assert reason is not None
    assert "missing" in reason


# ---------------------------------------------------------------------------
# WP03 / #3832: per-type shape detectors (T003-T006)
# ---------------------------------------------------------------------------

# documentation: real Documentation Framework, and Build Commands (sub-list
# -valued, Decision 3(a)'s value-capture extension) is the ONLY populated
# peer — the other three declared peers are placeholder-only, so this fixture
# would falsely read as non-substantive if the sub-list-value-capture
# extension regressed (plan.md §Architectural Gate Non-Vacuity).
_DOCUMENTATION_BUILD_COMMANDS_ONLY = """# Implementation Plan: Docs

## Technical Context

**Documentation Framework**: Sphinx
**Languages Detected**: [NEEDS CLARIFICATION]
**Output Format**: [NEEDS CLARIFICATION]
**Hosting Platform**: [NEEDS CLARIFICATION]
**Build Commands**:

- sphinx-build -b html docs/ docs/_build/html/
"""

# research: real Research Question (primary) plus real Data Sources content
# (peer, sub-shape c-ii — Decision 3(c)).
_RESEARCH_REAL = """# Research Plan

## Research Context

**Research Question**: Does async I/O reduce p95 latency under load?
**Research Type**: Empirical Study

## Methodology

### Research Design

**Approach**: Experiment

### Data Sources

**Keywords**: async io benchmarking, latency
**Inclusion Criteria**: peer-reviewed within 5 years

### Analysis Framework

**Coding Scheme**: thematic
"""

# plan: real Problem Decomposition (primary, shape (b)) plus real content in
# every peer (Scope-MoSCoW shape (a), Sequencing shape (b), Decisions shape
# (c-i)).
_PLAN_REAL = """# Plan

## Problem Decomposition

| # | Sub-problem | Cluster / bounded context | Depends on |
|---|-------------|----------------------------|------------|
| SP-1 | Split the monolith into services | Core platform | none |

## Scope — MoSCoW

- **Must**: Ship the core split
- **Should**: Add observability
- **Could**: Add tracing
- **Won't (this cut)**: Rewrite the UI

## Sequencing & Prioritisation

| Order | Sub-problem | Importance | Urgency | Rationale |
|-------|-------------|------------|---------|-----------|
| 1 | SP-1 | High | High | Blocks everything else |

## Decisions

### Decision D-1: Use a strangler fig migration

- **Context**: The monolith cannot be rewritten in one pass
- **Decision**: Route new traffic through a facade
"""

# plan: shape-dispatch fixture (TASKS-FRESH2-001) — the PRIMARY field
# (Problem Decomposition, shape (b)) is genuinely populated, but every
# declared PEER (Scope-MoSCoW shape (a), Sequencing shape (b), Decisions
# shape (c-i)) is placeholder-only. A naive label-only relabeling of the
# pre-#3832 shape-(a)-only diagnosis would misreport this as "primary field
# missing" even though the primary is real — the real failure is the peer.
_PLAN_PRIMARY_ONLY = """# Plan

## Problem Decomposition

| # | Sub-problem | Cluster / bounded context | Depends on |
|---|-------------|----------------------------|------------|
| SP-1 | Split the monolith into services | Core platform | none |

## Scope — MoSCoW

- **Must**: [Without this, the plan fails its purpose]
- **Should**: [Important, painful to omit, but not fatal if deferred]
- **Could**: [Desirable, included only if Must/Should leave room]
- **Won't (this cut)**: [Explicitly deferred — may return in a later cut]

## Sequencing & Prioritisation

| Order | Sub-problem | Importance | Urgency | Rationale |
|-------|-------------|------------|---------|-----------|
| 1 | [SP-#] | [High/Low] | [High/Low] | [Why it goes first] |

## Decisions

### Decision D-1: [Decision title]

- **Context**: [Problem, drivers, constraints forcing this decision now]
- **Decision**: [Chosen option, stated plainly]
- **Rationale**: [Why this option wins]
- **Alternatives considered**:
  - [Alternative A] — rejected because [reason]
- **Consequences**: [Accepted trade-offs, positive and negative]
"""

# A well-formed plan of a type Core registers no field declaration for: the
# gate must fail it closed (no pack can supply a declaration any more).
_EXAMPLE_CUSTOM_REAL = """# Test Plan: Checkout flow

## Summary

Verify the checkout flow end to end.

## Test Items

**Primary Item**: Checkout API happy path
**Secondary Item**: Payment retries

## Environments

**Target OS**: Ubuntu 22.04, macOS 14

## Test-Data Strategy

Use synthetic card numbers from the sandbox test suite.

## Suite Breakdown

Smoke, regression, load.

## Tooling

pytest, k6

## Schedule

Sprint 42

## Responsibilities

QA guild owns execution.

## Traceability-Matrix Skeleton

Linked to REQ-118.
"""


def test_documentation_build_commands_only_peer_is_substantive() -> None:
    """Decision 3(a) value-capture extension: a sub-list-valued peer counts."""
    assert _is_plan_substantive_for_type(_DOCUMENTATION_BUILD_COMMANDS_ONLY, "documentation") is True


def test_research_real_data_sources_is_substantive() -> None:
    """Decision 3(c-ii): the named-sibling nested-heading detector."""
    assert _is_plan_substantive_for_type(_RESEARCH_REAL, "research") is True


def test_research_spec_requires_question_scope_and_native_requirements(tmp_path: Path) -> None:
    from specify_cli.missions._substantive import is_substantive

    template = _read_template("research/templates/research-spec-template.md")
    spec = tmp_path / "spec.md"
    spec.write_text(template, encoding="utf-8")
    assert not is_substantive(spec, "spec", mission_type="research")

    populated = template.replace("[What specific question does this research aim to answer?]", "How do teams assess evidence?")
    populated = populated.replace("[What will be investigated]", "Evidence assessment across three teams")
    populated = populated.replace("Research MUST collect data from [specific sources]", "Research MUST collect data from interviews")
    populated = populated.replace("Findings MUST be synthesized into [specific output]", "Findings MUST be synthesized into a report")
    populated = populated.replace("All claims MUST be supported by cited evidence", "All claims MUST be supported by cited interviews")
    spec.write_text(populated, encoding="utf-8")
    assert is_substantive(spec, "spec", mission_type="research")
    assert not is_substantive(spec, "spec", mission_type="software-dev")

    spec.write_text(populated.replace("**Scope**:", "**Other**:"), encoding="utf-8")
    assert not is_substantive(spec, "spec", mission_type="research")


def test_plan_real_all_peers_is_substantive() -> None:
    """Decision 3(b)/(c-i): table primary plus every peer shape populated."""
    assert _is_plan_substantive_for_type(_PLAN_REAL, "plan") is True


def test_qa_has_no_core_declaration() -> None:
    """#3830 FIX-2: core must not carry a field declaration for an org-tier
    pack it has never seen. Removing this entry is the operator-ruled fix —
    a real ``qa`` pack's shipped template (numbered headings, no bold
    ``Primary Item`` field) would otherwise match on name and fail
    permanently with misleading "missing peer field" guidance instead of an
    honest "unregistered type" diagnosis."""
    assert "qa" not in _PLAN_FIELD_DECLARATIONS


def test_plan_primary_only_shape_dispatch_message_names_the_real_peer_failure() -> None:
    """TASKS-FRESH2-001: primary real, peers placeholder -> peer diagnosis, not primary."""
    assert _is_plan_substantive_for_type(_PLAN_PRIMARY_ONLY, "plan") is False
    reason = describe_technical_context_gap(_PLAN_PRIMARY_ONLY, "plan")
    assert reason is not None
    assert "no peer field" in reason
    assert "Problem Decomposition" in reason
    assert "Technical Context" not in reason
    assert "Language/Version" not in reason


# ---------------------------------------------------------------------------
# WP03 / #3832 / NFR-005: non-vacuity fixture matrix — a positive (must PASS)
# and negative (must FAIL) fixture for every mission type the gate applies
# to, read from the REAL, live template files (not a hand-copied excerpt) so
# a future template edit that drifts from its declaration shows up here as a
# newly-failing fixture (plan.md Decision 1's non-vacuity justification).
# ---------------------------------------------------------------------------


def _read_template(relative_path: str) -> str:
    """A template of the pinned Open Packs definitions (Core ships none)."""
    return (PINNED_DEFINITIONS / relative_path).read_text(encoding="utf-8")


class TestNonVacuityFixtureMatrix:
    """NFR-005: the gate must be able to PASS and FAIL for every mission type."""

    def test_software_dev_positive(self) -> None:
        assert _is_plan_substantive_for_type(_BULLETED_REAL, "software-dev") is True

    def test_software_dev_negative_unfilled_scaffold(self) -> None:
        scaffold = _read_template("software-dev/templates/plan-template.md")
        assert _is_plan_substantive_for_type(scaffold, "software-dev") is False

    def test_documentation_positive(self) -> None:
        assert _is_plan_substantive_for_type(_DOCUMENTATION_BUILD_COMMANDS_ONLY, "documentation") is True

    def test_research_positive(self) -> None:
        assert _is_plan_substantive_for_type(_RESEARCH_REAL, "research") is True

    def test_research_negative_unfilled_scaffold(self) -> None:
        scaffold = _read_template("research/templates/research-plan-template.md")
        assert _is_plan_substantive_for_type(scaffold, "research") is False

    def test_plan_positive(self) -> None:
        assert _is_plan_substantive_for_type(_PLAN_REAL, "plan") is True

    def test_plan_negative_unfilled_scaffold(self) -> None:
        scaffold = _read_template("plan/templates/plan-plan-skeleton.md")
        assert _is_plan_substantive_for_type(scaffold, "plan") is False


class TestFailClosedEdgeCases:
    """T008: two DISTINCT fail-closed edge cases — neither substitutes for the other."""

    def test_malformed_missing_template_fails_closed(self, tmp_path: Path) -> None:
        """A plan.md that cannot even be read must not crash or silently pass."""
        missing = tmp_path / "plan.md"
        with pytest.raises(OSError):
            is_substantive(missing, "plan", mission_type="software-dev")

    def test_undeclared_mission_type_fails_closed(self) -> None:
        """T002(b): a RESOLVABLE template whose type has NO declaration entry.

        Different code path from the malformed-template case above (there,
        resolution/reading itself fails; here, the content is real and
        well-formed but the declaration lookup has nothing to check it
        against).
        """
        assert _is_plan_substantive_for_type(_EXAMPLE_CUSTOM_REAL, "unlisted") is False
        reason = describe_technical_context_gap(_EXAMPLE_CUSTOM_REAL, "unlisted")
        assert reason is not None
        assert "no field declaration is registered" in reason.lower()
        assert "unlisted" in reason


# ---------------------------------------------------------------------------
# #3830/#3832 fold: parity guard between the built-in mission types that ship
# a ``plan.md`` artifact and the built-in ``_PLAN_FIELD_DECLARATIONS`` table.
# A future 5th built-in mission type that requires a plan.md but forgets to
# register its own declaration would otherwise silently fail the gate closed
# with no signal at authoring time -- this test fails loud instead, at the
# same commit that adds the new type's mission.yaml.
# ---------------------------------------------------------------------------


def _builtin_mission_types_requiring_plan_md() -> set[str]:
    """Directory names under ``src/specify_cli/missions/`` whose ``mission.yaml``
    declares ``plan.md`` as a required artifact."""
    import yaml

    missions_root = _REPO_ROOT / "src" / "specify_cli" / "missions"
    types: set[str] = set()
    for mission_dir in missions_root.iterdir():
        mission_yaml = mission_dir / "mission.yaml"
        if not mission_yaml.is_file():
            continue
        raw = yaml.safe_load(mission_yaml.read_text(encoding="utf-8"))
        required = (raw or {}).get("artifacts", {}).get("required", [])
        if "plan.md" in required:
            types.add(mission_dir.name)
    return types


def test_plan_field_declarations_cover_every_builtin_plan_md_type() -> None:
    """Every built-in mission type that ships a ``plan.md`` artifact must have
    a registered ``_PLAN_FIELD_DECLARATIONS`` entry -- no silent gap."""
    assert set(_PLAN_FIELD_DECLARATIONS) == _builtin_mission_types_requiring_plan_md()


# ---------------------------------------------------------------------------
# The live software-dev spec template's trailing ``Delivery`` /
# ``No-op passable?`` columns (+ legend + filled example) must not let the
# unfilled scaffold pass the spec-commit substantive gate, and must not add
# a phantom declared requirement id via the legend's filled example row.
# ---------------------------------------------------------------------------

_SPEC_TEMPLATE_PATH = PINNED_DEFINITIONS / "software-dev" / "templates" / "spec-template.md"


class TestSpecTemplateDeliveryLabels:
    """Reads the LIVE built-in template directly off disk (repo-root relative).

    This repository carries no ``.kittify/overrides`` mission copy (removed by
    #5128), so the built-in template is the one its own missions resolve.
    """

    def _template_text(self) -> str:
        return _SPEC_TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_unfilled_scaffold_is_not_substantive(self, tmp_path: Path) -> None:
        """(1) Ratchet -- the unfilled scaffold marks itself
        ``[ratchet] · no-op passable: yes``, controlled by (2) below on the
        SAME fixture."""
        scaffold = tmp_path / "spec.md"
        scaffold.write_text(self._template_text(), encoding="utf-8")

        assert is_substantive(scaffold, "spec") is False

    def test_scaffold_with_title_and_user_story_filled_is_substantive(self, tmp_path: Path) -> None:
        """(2) Positive control (same fixture as (1)): fill only the first FR
        row's Title/User Story -- label placeholders stay untouched -- and the
        gate must flip to True. This is what proves (1) is a real, live
        assertion and not a vacuously-always-False detector."""
        text = self._template_text()
        filled = text.replace(
            "| FR-001 | [Short title] | As a [role], I want [goal] so that [benefit]. | High | Open",
            "| FR-001 | Real title | As a user, I want a real goal so that a real benefit. | High | Open",
            1,
        )
        assert filled != text, "fixture setup: the FR-001 row text to replace was not found in the live template"

        scaffold = tmp_path / "spec.md"
        scaffold.write_text(filled, encoding="utf-8")

        assert is_substantive(scaffold, "spec") is True

    def test_declared_id_set_is_unchanged_by_the_new_columns(self) -> None:
        """(3) The template's declared id set equals the frozen pre-existing
        set (FR-001..003, NFR-001..003, C-001..003, plus SC-001..004 -- the
        grammar-rewire mission (requirement-id-grammar-01M3NRCA, FR-003)
        makes success criteria a declared kind, and the live template
        already declares SC-001..004 in its Success Criteria section) --
        the legend's filled example (``FR-EXAMPLE``) declares nothing extra.

        Positive control on the same fixture: the example line is genuinely
        present in the template text, so the exact-set equality below is a
        real id-parser result, not a vacuous pass over a template that never
        contained the example at all.
        """
        text = self._template_text()
        assert "| FR-EXAMPLE |" in text

        declared = parse_requirement_ids_from_spec_md(text)
        assert set(declared["all"]) == {
            "FR-001",
            "FR-002",
            "FR-003",
            "NFR-001",
            "NFR-002",
            "NFR-003",
            "C-001",
            "C-002",
            "C-003",
            "SC-001",
            "SC-002",
            "SC-003",
            "SC-004",
        }


class TestSpecGateReadsTheRequirementIdGrammar:
    """#5387: the setup-plan spec gate reads FR ids through the shared grammar.

    Before this fix the gate carried its own ``FR-\\d{3}`` row pattern, so a
    spec whose functional requirements were all letter-suffixed (``FR-006a``)
    or wider than three digits (``FR-1001``) -- both declared ids under the
    grammar, accepted by ``finalize-tasks`` and ``map-requirements`` -- was
    judged "not substantive" at ``setup-plan``. The gate now counts a row only
    when its lead is a local functional id the grammar declares.
    """

    @staticmethod
    def _spec(tmp_path: Path, body: str) -> Path:
        path = tmp_path / "spec.md"
        path.write_text(f"# Spec\n\n## Functional Requirements\n\n{body}\n", encoding="utf-8")
        return path

    @pytest.mark.parametrize(
        "body",
        [
            "| ID | Title | Description |\n|----|-------|-------------|\n| FR-006a | Export | Operators can export the ledger as CSV. |",
            "| ID | Title | Description |\n|----|-------|-------------|\n| FR-1001 | Export | Operators can export the ledger as CSV. |",
            "| **FR-006a** | Export | Operators can export the ledger as CSV. |",
            "- **FR-006a**: Operators can export the ledger as CSV.",
            "- FR-1001: Operators can export the ledger as CSV.",
            "1. **FR-006a**: Operators can export the ledger as CSV.",
        ],
        ids=["table-suffixed", "table-four-digit", "table-bold-suffixed", "bullet-bold-suffixed", "bullet-four-digit", "numbered-suffixed"],
    )
    def test_grammar_valid_functional_ids_are_substantive(self, tmp_path: Path, body: str) -> None:
        spec = self._spec(tmp_path, body)
        # Positive control: the grammar authority declares a functional id here.
        assert parse_requirement_ids_from_spec_md(spec.read_text(encoding="utf-8"))["functional"]
        assert is_substantive(spec, "spec") is True

    @pytest.mark.parametrize(
        "body",
        [
            "| NFR-001 | Latency | p95 under 300ms. |",
            "| SC-001 | Adoption | Ten teams use it. |",
            "| other-mission#FR-001 | Export | Operators can export the ledger as CSV. |",
            "| FR-001.1 | Export | Operators can export the ledger as CSV. |",
            "| FR-006A | Export | Operators can export the ledger as CSV. |",
            "<!--\n| FR-001 | Export | Operators can export the ledger as CSV. |\n-->",
            "- **FR-001-mandated**: Operators can export the ledger as CSV.",
        ],
        ids=["nfr-only", "sc-only", "foreign-qualified", "dotted-tail", "uppercase-suffix", "html-commented", "compound-tail"],
    )
    def test_rows_the_grammar_does_not_declare_as_local_frs_are_not_substantive(self, tmp_path: Path, body: str) -> None:
        spec = self._spec(tmp_path, body)
        assert parse_requirement_ids_from_spec_md(spec.read_text(encoding="utf-8"))["functional"] == []
        assert is_substantive(spec, "spec") is False

    def test_suffixed_placeholder_row_stays_non_substantive(self, tmp_path: Path) -> None:
        spec = self._spec(tmp_path, "| FR-006a | [Short title] | As a [role], I want [goal] so that [benefit]. | High | Open |")
        assert is_substantive(spec, "spec") is False

    def test_bullet_separator_hyphen_still_accepted(self, tmp_path: Path) -> None:
        spec = self._spec(tmp_path, "- **FR-001** - Operators can export the ledger as CSV.")
        assert is_substantive(spec, "spec") is True
