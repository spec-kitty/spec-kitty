"""Tests for TrackerProjectConfig: project_slug, provider-aware is_configured, constants."""

from __future__ import annotations

import pytest

from specify_cli.tracker.config import (
    ALL_SUPPORTED_PROVIDERS,
    LOCAL_PROVIDERS,
    REMOVED_PROVIDERS,
    TrackerProjectConfig,
    load_tracker_config,
    save_tracker_config,
)


# ---------------------------------------------------------------------------
# YAML roundtrip tests
# ---------------------------------------------------------------------------


pytestmark = [pytest.mark.unit, pytest.mark.fast]


def test_workspace_roundtrip(tmp_path: object) -> None:
    """Local binding: workspace survives save + load cycle."""
    from pathlib import Path

    root = Path(str(tmp_path))
    config = TrackerProjectConfig(provider="beads", workspace="my-ws")
    save_tracker_config(root, config)
    loaded = load_tracker_config(root)
    assert loaded.workspace == "my-ws"
    assert loaded.provider == "beads"


# ---------------------------------------------------------------------------
# is_configured tests — former SaaS providers are now removed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("provider", ["linear", "jira", "github", "gitlab"])
def test_is_configured_former_saas_now_not_configured(provider: str) -> None:
    """The former SaaS providers are removed (#6164): never configured, even with fields."""
    assert not TrackerProjectConfig(provider=provider, workspace="w").is_configured


# ---------------------------------------------------------------------------
# is_configured tests — local providers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("provider", sorted(LOCAL_PROVIDERS))
def test_is_configured_local_with_workspace(provider: str) -> None:
    """Local provider with workspace is configured."""
    assert TrackerProjectConfig(provider=provider, workspace="w").is_configured


@pytest.mark.parametrize("provider", sorted(LOCAL_PROVIDERS))
def test_is_configured_local_without_workspace(provider: str) -> None:
    """Local provider without workspace is NOT configured."""
    assert not TrackerProjectConfig(provider=provider).is_configured


# ---------------------------------------------------------------------------
# is_configured tests — edge cases
# ---------------------------------------------------------------------------


def test_is_configured_no_provider() -> None:
    """No provider at all is NOT configured."""
    assert not TrackerProjectConfig().is_configured


def test_is_configured_removed_provider() -> None:
    """Removed provider (azure_devops) is NOT configured regardless of fields."""
    assert not TrackerProjectConfig(provider="azure_devops", workspace="w").is_configured


def test_is_configured_unknown_provider() -> None:
    """Unknown provider is NOT configured."""
    assert not TrackerProjectConfig(provider="some_unknown", workspace="w").is_configured


# ---------------------------------------------------------------------------
# Provider classification constants
# ---------------------------------------------------------------------------


def test_provider_constants_membership() -> None:
    """Spot-check key providers are in the right sets.

    The former SaaS providers (linear, jira, github, gitlab) were moved into
    REMOVED_PROVIDERS together with the hosted surface (#6164).
    """
    assert "linear" in REMOVED_PROVIDERS
    assert "jira" in REMOVED_PROVIDERS
    assert "github" in REMOVED_PROVIDERS
    assert "gitlab" in REMOVED_PROVIDERS
    assert "beads" in LOCAL_PROVIDERS
    assert "fp" in LOCAL_PROVIDERS
    assert "azure_devops" in REMOVED_PROVIDERS


def test_provider_sets_disjoint() -> None:
    """Local and removed sets must not overlap."""
    assert not LOCAL_PROVIDERS & REMOVED_PROVIDERS


def test_all_supported_is_local_only() -> None:
    """ALL_SUPPORTED_PROVIDERS == LOCAL (SaaS removed, removed excluded)."""
    assert ALL_SUPPORTED_PROVIDERS == LOCAL_PROVIDERS
    assert not REMOVED_PROVIDERS & ALL_SUPPORTED_PROVIDERS


def test_provider_constants_are_frozensets() -> None:
    """Constants are immutable frozensets."""
    assert isinstance(LOCAL_PROVIDERS, frozenset)
    assert isinstance(REMOVED_PROVIDERS, frozenset)
    assert isinstance(ALL_SUPPORTED_PROVIDERS, frozenset)


# ---------------------------------------------------------------------------
# from_dict / to_dict serialization
# ---------------------------------------------------------------------------


def test_from_dict_strips_whitespace() -> None:
    """from_dict strips surrounding whitespace from workspace."""
    config = TrackerProjectConfig.from_dict({"provider": "beads", "workspace": "  padded  "})
    assert config.workspace == "padded"


def test_from_dict_empty_string_becomes_none() -> None:
    """from_dict treats empty/whitespace-only workspace as None."""
    config = TrackerProjectConfig.from_dict({"provider": "beads", "workspace": "   "})
    assert config.workspace is None


# ---------------------------------------------------------------------------
# New fields: binding_ref, display_label, provider_context, _extra (T001/T003)
# ---------------------------------------------------------------------------


def test_extra_field_not_in_repr() -> None:
    """_extra field is excluded from repr."""
    config = TrackerProjectConfig(provider="linear", _extra={"future_field": 42})
    r = repr(config)
    assert "_extra" not in r


# ---------------------------------------------------------------------------
# Roundtrip tests (T004)
# ---------------------------------------------------------------------------


def test_removed_hosted_keys_survive_a_load_and_save_unchanged(tmp_path: object) -> None:
    """A config written by a hosted-era version keeps its four hosted keys (#6164).

    Nothing reads ``binding_ref``, ``project_slug``, ``display_label`` or
    ``provider_context`` any more, and they are no longer fields. A load
    followed by a save must still write them back as they were.
    """
    from pathlib import Path

    from ruamel.yaml import YAML

    root = Path(str(tmp_path))
    config_path = root / ".kittify" / "config.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)

    hosted = {
        "binding_ref": "ref-1",
        "project_slug": "old-proj",
        "display_label": "Board",
        "provider_context": {"team": "core"},
    }
    yaml = YAML()
    payload = {
        "tracker": {
            "provider": "linear",
            **hosted,
            "workspace": None,
            "ownership": {"mode": "external_authoritative", "field_owners": {}},
        }
    }
    with config_path.open("w", encoding="utf-8") as f:
        yaml.dump(payload, f)

    loaded = load_tracker_config(root)
    assert loaded.provider == "linear"
    # `linear` is a removed provider (#6164): the config parses, but is not configured.
    assert loaded.is_configured is False

    save_tracker_config(root, loaded)

    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.load(f)
    for key, value in hosted.items():
        assert raw["tracker"][key] == value


def test_a_new_config_writes_none_of_the_removed_hosted_keys() -> None:
    written = TrackerProjectConfig(provider="beads", workspace="w").to_dict()
    assert not {"binding_ref", "project_slug", "display_label", "provider_context"} & set(written)


def test_unknown_field_passthrough(tmp_path: object) -> None:
    """Unknown keys in YAML survive load -> save round-trip."""
    from pathlib import Path

    from ruamel.yaml import YAML

    root = Path(str(tmp_path))
    config_path = root / ".kittify" / "config.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)

    # Write config with an unknown future field
    yaml = YAML()
    payload = {
        "tracker": {
            "provider": "linear",
            "future_field": 42,
            "another_unknown": "hello",
            "ownership": {"mode": "external_authoritative", "field_owners": {}},
        }
    }
    with config_path.open("w", encoding="utf-8") as f:
        yaml.dump(payload, f)

    # Load, then save back
    loaded = load_tracker_config(root)
    assert loaded._extra == {"future_field": 42, "another_unknown": "hello"}

    save_tracker_config(root, loaded)

    # Reload and verify unknown fields survived
    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.load(f)
    assert raw["tracker"]["future_field"] == 42
    assert raw["tracker"]["another_unknown"] == "hello"


def test_retired_doctrine_key_is_not_read_as_ownership() -> None:
    """The retired ``tracker.doctrine`` key is no ownership source (FR-011).

    It is kept as an unknown key (written back unchanged), which is safe only
    because the CLI-root ``LEGACY_CHARTER_STATE`` gate refuses such a project
    before any tracker command runs (``tests/specify_cli/migration/test_legacy_charter_gate.py``).
    """
    config = TrackerProjectConfig.from_dict({"provider": "beads", "doctrine": {"mode": "split_ownership", "field_owners": {"title": "spec_kitty"}}})

    assert config.ownership_mode == "external_authoritative"
    assert config.ownership_field_owners == {}
    assert config._extra == {"doctrine": {"mode": "split_ownership", "field_owners": {"title": "spec_kitty"}}}


def test_to_dict_extra_does_not_override_known_fields() -> None:
    """_extra keys with the same name as known fields are overridden by known values."""
    config = TrackerProjectConfig(
        provider="beads",
        workspace="real-ws",
        _extra={"workspace": "fake-ws", "future": 99},
    )
    d = config.to_dict()
    assert d["workspace"] == "real-ws"  # Known field wins
    assert d["future"] == 99  # Unknown field preserved
