---
title: Reference
description: 'Authoritative Spec Kitty specifications: CLI and agent subcommands, slash commands, charter commands, configuration, environment variables, schemas, skills, and agent profiles.'
doc_status: active
kind: Hub
updated: '2026-12-15T00:00:00Z'
audience:
- profile: internal/maintainer
  guidance_text: Written for the Maintainer reader.
related:
- api/agent-subcommands
- api/agent_profiles
- api/charter-commands
- api/cli-commands
- api/configuration
- api/environment-variables
- api/event-envelope
- api/file-structure
- api/missions
- api/orchestrator-api
- api/privacy
- api/retrospective-schema
- api/skills
- api/slash-commands
- api/supported-agents
- api/supported-harnesses
- api/terminology
---
# Reference

Precise, authoritative specifications for Spec Kitty's command surfaces, configuration, and
schemas. Use these pages to look up exact flags, fields, and values — "what it is, not what to
do with it." For task-oriented instructions see the [How-to guides](../guides/README.md); for
conceptual background see [Explanation](../architecture/README.md).

## Commands

- [CLI commands](cli-commands.md) — the full `spec-kitty` CLI surface.
- [Agent subcommands](agent-subcommands.md) — the `spec-kitty agent` group.
- [Slash commands](slash-commands.md) — agent-facing `/spec-kitty.*` commands.
- [Charter commands](charter-commands.md) — the `charter` subcommands.
- [Orchestrator API](orchestrator-api.md) — external orchestration contract.

## Configuration and schemas

- [Configuration](configuration.md) and [environment variables](environment-variables.md).
- [Privacy and network use](privacy.md) — what Spec Kitty contacts over the network, and what it does not send.
- [File structure](file-structure.md) — layout of a Spec Kitty project.
- [Missions](missions.md) — mission types and configuration.
- [Event envelope](event-envelope.md) and [retrospective schema](retrospective-schema.md).
- [Terminology](terminology.md) — canonical glossary.
- [Supported agents](supported-agents.md) and [supported harnesses](supported-harnesses.md).

## Catalogs

- [Skills](skills/README.md) — the operator-facing skill catalog: what each skill does and when
  to invoke it.
- [Agent profiles](agent_profiles/README.md) — the built-in agent profile roster: identity,
  roles, and routing for each shipped profile.
