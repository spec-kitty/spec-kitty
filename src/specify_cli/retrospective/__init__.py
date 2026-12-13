"""Retrospective record schema, atomic writer, schema-validating reader, policy resolver,
and pure-Python generator (WP02).

Submodules:
    schema          — Pydantic v2 models for retrospective.yaml (schema_version=1)
                      + dataclass-based generator record types (GenRetrospectiveRecord etc.)
    writer          — write_record(): atomic YAML write via ruamel.yaml + os.replace
                      write_gen_record(): generator-record writer with error/overwrite/update modes
                      RecordExistsError: raised by write_gen_record(mode='error') on collision
    reader          — read_record(): YAML parse + schema validation + pending guard
    policy          — RetrospectivePolicy resolver (FR-001, FR-002, FR-003, FR-004, FR-015, FR-024)
    generator       — generate_retrospective(): pure-Python deterministic generator (WP02)
    lifecycle_events — Three canonical lifecycle event types + emit helpers (WP03)
    summary         — classify_mission_record(): per-mission state classifier (WP03 T017)
    deprecation     — warn_env_var_deprecated(): one-per-process deprecation for legacy env vars (WP06)

Import from the defining submodule. This package root re-exports nothing, so
importing one submodule (``specify_cli.status`` needs only ``schema.Mode``) does
not load the generator, the writer or the policy resolver, nor the charter
modules those import.
"""
