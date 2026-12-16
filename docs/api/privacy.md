---
title: Privacy and network use
description: What Spec Kitty sends over the network and to whom. It runs on your machine, sends no telemetry, and contacts only release hosts and the sources you configure.
doc_status: active
kind: Reference
updated: '2026-12-15T00:00:00Z'
related:
- api/configuration
- api/environment-variables
---
# Privacy and network use

Spec Kitty is a command-line tool and a set of agent plugins that run on your machine, in your
repository. The Open Kitty Community, which maintains it, runs no service that receives your
project, your missions or your usage. Spec Kitty sends no telemetry and no analytics.

## What Spec Kitty contacts

Spec Kitty opens a network connection only for the following. It sends nothing about your
project to anyone except the git remotes and pack sources you configure yourself:

- **Upgrade checks.** To tell you that a newer release exists, Spec Kitty reads the release
  index on the project's GitHub Pages site (`open-kitty.github.io/spec-kitty/simple/`). The
  compatibility planner can also read the package's public metadata from `pypi.org`. Each
  request carries only a `User-Agent` header naming the Spec Kitty version.
- **Release downloads.** When you install or upgrade a service component, Spec Kitty downloads
  the release asset from GitHub Releases.
- **Charter pack sources you configure.** A pack source with an HTTPS or API location is fetched
  from the host you named, and only when you ask for it.
- **Git remotes you configure.** Commands that fetch, push or open pull requests talk to your own
  remotes, with your own credentials.

Like any network request, each one reveals your IP address to the host it reaches. The hosts
involved, GitHub and the Python Package Index, apply their own privacy policies to those
requests.

## Your AI agent

The agent you run Spec Kitty with (for example Claude Code or Codex) sends your prompts and the
files it reads to its own provider, under that provider's terms. Spec Kitty does not change what
the agent sends and receives none of it.

## Questions

Ask in the project's issue tracker, [github.com/open-kitty/spec-kitty/issues](https://github.com/open-kitty/spec-kitty/issues).
