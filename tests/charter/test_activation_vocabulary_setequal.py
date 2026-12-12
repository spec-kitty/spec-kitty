"""Set-equality guard + end-to-end drift regression (WP05 / T019, T032).

Hand-restated copies of the flat charter activation-key vocabulary used to
drift from the single derived authority
(``charter.activation.pack_manager.ACTIVATION_YAML_KEYS`` -- ``("activated_kinds",
*YAML_KEY_MAP.values())``, itself derived from
``charter.offering.artifact_kinds.CHARTER_KIND_TOKENS``, mission
``doctrine-built-in-seam-consolidation-01KYW3TX`` WP01). One copy, in the
finalize migration (removed with the migrations below the 3.2.7 upgrade
floor), was MISSING ``activated_glossary_packs`` and silently dropped an
activated glossary pack's activation (FR-010 / SC-005).

T019 (``test_*_set_equal_to_authority`` / ``test_activated_glossary_packs_
present_in_both_vocabularies``) pins set-equality of the remaining copies
against the single authority so this can never silently re-drift again.
"""

from __future__ import annotations

import subprocess
import sys

import pytest
from pydantic import ValidationError

from tests._factories.charters.charter_yaml import sound_charter_document

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def _authority() -> frozenset[str]:
    from charter.activation.pack_manager import ACTIVATION_YAML_KEYS

    return frozenset(ACTIVATION_YAML_KEYS)


#: ``pack_manager.ACTIVATION_YAML_KEYS`` as captured on the mission base
#: (persistent-deactivation-ledger WP02). The live order differs from the
#: activation ledger's ``LEDGER_KEYS``, so it is pinned by tuple equality.
_ACTIVATION_YAML_KEYS_ON_BASE: tuple[str, ...] = (
    "activated_kinds",
    "activated_directives",
    "activated_tactics",
    "activated_styleguides",
    "activated_toolguides",
    "activated_paradigms",
    "activated_procedures",
    "activated_agent_profiles",
    "activated_mission_step_contracts",
    "activated_glossary_packs",
    "activated_skills",
    "mission_type_activations",
    "activated_anti_patterns",
)


def test_activation_yaml_keys_keep_their_live_order() -> None:
    """The ledger vocabulary must not reorder the live write vocabulary (WP02 / D2)."""
    from charter.activation.pack_manager import ACTIVATION_YAML_KEYS

    assert ACTIVATION_YAML_KEYS == _ACTIVATION_YAML_KEYS_ON_BASE


# ---------------------------------------------------------------------------
# T019 -- set-equality guard
# ---------------------------------------------------------------------------


def test_charter_yaml_io_activation_keys_set_equal_to_authority() -> None:
    """``charter_yaml_io._ACTIVATION_KEYS`` must be set-equal to the authority."""
    from charter.activation.charter_yaml_io import _ACTIVATION_KEYS

    assert frozenset(_ACTIVATION_KEYS) == _authority()




def test_activated_glossary_packs_present_in_both_vocabularies() -> None:
    """The exact drift T017 fixes: ``activated_glossary_packs`` must be in both.

    A narrower, explicit regression on top of the two set-equality tests
    above -- pins the specific key so a future reader immediately sees which
    key previously drifted, without having to diff the full authority set.
    """
    from charter.activation.charter_yaml_io import _ACTIVATION_KEYS
    from charter.activation.compiler import _legacy_activation_keys

    assert "activated_glossary_packs" in _ACTIVATION_KEYS
    assert "activated_glossary_packs" in _legacy_activation_keys()


def test_compiler_legacy_activation_keys_set_equal_to_authority() -> None:
    """``compiler._legacy_activation_keys()`` must be set-equal to the authority.

    The third activation-vocabulary copy: the READ off the legacy
    ``config.yaml`` during ``charter.yaml`` bootstrap. Before it was derived,
    it was a 10-key literal missing ``activated_glossary_packs`` -- so a
    pre-WP02 project with an activated glossary pack silently lost it on the
    first charter compile (the same FR-010/SC-005 drift the WRITE-side copies
    already guard against).
    """
    from charter.activation.compiler import _legacy_activation_keys

    assert frozenset(_legacy_activation_keys()) == _authority()


# ---------------------------------------------------------------------------
# #6556 -- the CharterYaml model's activation fields are the fourth copy
# ---------------------------------------------------------------------------

#: The one authority-owned shape rule for the model's activation fields: a
#: declared field is an activation field iff its name is ``mission_type_activations``
#: or starts with ``activated_`` (mirrors ``pack_manager._yaml_key_for_token``'s
#: ``activated_<plural>`` + mission-type outlier naming). This is a naming
#: predicate, not a vocabulary: it names no kind.
_MISSION_TYPE_KEY = "mission_type_activations"


def _is_activation_field_name(name: str) -> bool:
    """Whether *name* is an activation-shaped field name on the model."""
    return name == _MISSION_TYPE_KEY or name.startswith("activated_")


def _model_activation_fields() -> frozenset[str]:
    """The activation-shaped field names declared on ``CharterYaml``."""
    from charter.activation.schemas import CharterYaml

    return frozenset(name for name in CharterYaml.model_fields if _is_activation_field_name(name))


def test_every_authority_key_is_a_model_field_name_shape() -> None:
    """The parity gate below can only see keys this naming predicate matches.

    If the authority ever grows a key outside the ``activated_<plural>`` /
    ``mission_type_activations`` shape, set-equality would fail with a message
    telling the maintainer to declare a field the predicate cannot see -- an
    unfixable instruction. Fail here first, where the reason is the predicate.
    """
    unmatchable = sorted(key for key in _authority() if not _is_activation_field_name(key))
    assert not unmatchable, (
        f"ACTIVATION_YAML_KEYS holds {unmatchable}, which _is_activation_field_name does not "
        "match, so the CharterYaml parity gate cannot see them. Widen the predicate (and the "
        "model field naming) before trusting that gate."
    )


def test_charter_yaml_activation_fields_set_equal_to_authority() -> None:
    """``CharterYaml``'s activation fields must be set-equal to the authority.

    #6556: the model is documented as the shape of ``charter.yaml`` and its
    activation fields are a static list (pydantic needs them at class-definition
    time), while the writer's vocabulary is derived from ``ArtifactKind``. The
    list had fallen three keys behind -- ``activated_glossary_packs``,
    ``activated_skills`` and ``activated_anti_patterns`` -- so a charter the
    activation writer produced failed ``model_validate`` with
    ``extra_forbidden``. The expectation is read from the authority, so a new
    activatable kind fails here until the model declares its field.
    """
    authority = _authority()
    declared = _model_activation_fields()

    missing = sorted(authority - declared)
    stray = sorted(declared - authority)
    assert declared == authority, (
        "CharterYaml's activation fields drifted from "
        "pack_manager.ACTIVATION_YAML_KEYS. Hidden by the model: "
        f"{missing or 'none'} -- declare them on CharterYaml. Declared but not "
        f"a legal activation key: {stray or 'none'} -- drop them, the activation "
        "writer refuses those keys."
    )


def test_charter_yaml_has_no_activated_assets_field() -> None:
    """Regression for the stale half of #6556: no ``activated_assets`` field.

    ``ArtifactKind.ASSET.activatable`` is ``False`` -- an asset is a
    loose-contract blob, never a live governance rule -- and
    ``prepare_activation_write`` refuses ``activated_assets`` with "Unknown
    activation ledger key(s)". The issue listed it because it had drifted in the
    opposite direction earlier; pinning the absence keeps a future reader from
    "completing" the four-key list.
    """
    from charter.activation.schemas import CharterYaml

    assert "activated_assets" not in CharterYaml.model_fields


def test_schemas_import_does_not_pull_in_pack_manager() -> None:
    """NFR-001: ``schemas`` must not import the authority at module scope.

    ``charter.activation.pack_manager`` already imports this module's package,
    so a module-level back-import would be a circular import. The parity guard
    above is a test-time dependency; the library import graph is unchanged.
    """
    code = (
        "import sys; import charter.activation.schemas; "
        "assert 'charter.activation.pack_manager' not in sys.modules, "
        "'schemas imported pack_manager at module scope'"
    )
    completed = subprocess.run(  # noqa: S603 -- fixed argv, this interpreter
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr


# ---------------------------------------------------------------------------
# #6855 -- the deny side is NOT part of the charter.yaml shape
# ---------------------------------------------------------------------------
#
# The allow-side gate above pins "every key the writer may put on charter.yaml is a
# model field". The deny side is the deliberate mirror image: ``deactivated_<kind>``
# is activation-ledger content (ADR 2026-10-19-1 Decision 1, constraint C-003) and is
# never ``charter.yaml`` content, so it must NOT be a model field and every one of the
# ledger's deny keys must be refused. That decision is recorded here, beside the
# allow-side gate, instead of only in prose (#6855; the deny-side twin of #6556).

#: The deny-list key prefix, the same naming predicate the ledger uses
#: (``activation_ledger._DENY_PREFIX``). A predicate, not a vocabulary: it names no kind,
#: and the keys it is applied to come from the authority below.
_DENY_KEY_PREFIX = "deactivated_"

#: The one fact a refusal message must carry: where a deactivation is actually recorded.
_LEDGER_PATH = ".kittify/charter/activation.yaml"


def _deny_vocabulary() -> frozenset[str]:
    """The ledger's deny vocabulary, from its single authority (lazy: #6556 import discipline)."""
    from charter.activation.activation_ledger import DENY_KEYS

    return frozenset(DENY_KEYS)


def test_deny_vocabulary_is_non_empty_and_deny_shaped() -> None:
    """Guard on the helper: an empty or mis-shaped authority would make the pins vacuous."""
    deny = _deny_vocabulary()

    assert deny, "DENY_KEYS is empty, so the refusal/disjointness pins below prove nothing"
    unmatchable = sorted(key for key in deny if not key.startswith(_DENY_KEY_PREFIX))
    assert not unmatchable, (
        f"DENY_KEYS holds {unmatchable}, which do not have the {_DENY_KEY_PREFIX!r} shape, "
        "so the model-side pins below cannot see them. Widen the predicate before trusting them."
    )


def test_deny_vocabulary_is_disjoint_from_the_activation_allow_vocabulary() -> None:
    """A deny key must never be a legal activation key: one ledger, two disjoint vocabularies."""
    overlap = sorted(_deny_vocabulary() & _authority())

    assert not overlap, (
        f"{overlap} appears in BOTH ACTIVATION_YAML_KEYS and the ledger's DENY_KEYS. The activation "
        "writer and the deny side must not share a key: a deactivation is an exclusion, not an "
        "activation of the same kind."
    )


def test_charter_yaml_declares_no_deny_field() -> None:
    """``CharterYaml`` must not advertise a deny field forbidden by ADR C-003 (#6855)."""
    from charter.activation.schemas import CharterYaml

    declared_deny = sorted(name for name in CharterYaml.model_fields if name.startswith(_DENY_KEY_PREFIX))
    inherited = sorted(_deny_vocabulary() & set(CharterYaml.model_fields))

    assert not declared_deny, (
        f"CharterYaml declares {declared_deny}. A declared deny field advertises an unsupported authoring key and "
        "contradicts ADR 2026-10-19-1 C-003 ('deactivated_* keys never appear in charter.yaml')."
    )
    assert not inherited, f"CharterYaml declares deny keys {inherited} from the ledger's deny vocabulary."


@pytest.mark.parametrize(
    ("deny_key", "denied_ids"),
    [pytest.param(key, ["some-id"], id=key) for key in sorted(_deny_vocabulary())]
    + [
        pytest.param("deactivated_directives", [], id="empty-deny-list"),
        pytest.param("deactivated_future_kind", ["some-id"], id="unknown-deny-kind"),
    ],
)
def test_charter_yaml_refuses_every_deny_key_with_the_contract_message(deny_key: str, denied_ids: list[str]) -> None:
    """Every ledger deny key is REFUSED, and the refusal states the contract (#6855).

    Same fixture, half by half: the document validates without the key (positive
    control) and raises with it, so the refusal is attributable to the key rather than
    to the fixture. The message must name the ledger and the "never applied" fact; the
    surrounding prose is not pinned.
    """
    from charter.activation.schemas import CharterYaml

    document = sound_charter_document()
    # Positive control, same fixture: sound, with the absent-key default intact.
    charter = CharterYaml.model_validate(document)
    assert charter.activated_tactics is None

    with pytest.raises(ValidationError) as excinfo:
        CharterYaml.model_validate({**document, deny_key: denied_ids})

    message = str(excinfo.value)
    assert _LEDGER_PATH in message, f"the refusal for {deny_key} must name the activation ledger, got: {message}"
    assert "never applied" in message, f"the refusal for {deny_key} must say the deny key was never applied, got: {message}"
