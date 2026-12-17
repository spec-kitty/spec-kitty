---
title: Install Spec Kitty — macOS, Linux, and Windows Installation Guide
description: Step-by-step guide to install Spec Kitty on macOS, Linux, and Windows. Set up the CLI, initialize your project, and configure AI coding agents.
doc_status: active
kind: How-To
updated: '2026-12-18T00:00:00Z'
audience:
- profile: external/project-owner
  guidance_text: Written for the Project Owner reader.
related:
- api/slash-commands
- guides/how-to/installation/install-and-upgrade
- guides/how-to/collaboration/manage-agents
- guides/how-to/installation/install-linux
- guides/how-to/installation/install-macos
- guides/how-to/installation/install-windows
- guides/how-to/installation/non-interactive-init
---
# Installation Guide

> Spec Kitty is inspired by GitHub's [Spec Kit](https://github.com/github/spec-kit). Installation commands below target the spec-kitty distribution while crediting the original project.

> **📖 Looking for the complete workflow?** See the [README: Getting Started guide](https://github.com/spec-kitty/spec-kitty#-getting-started-complete-workflow) for the full lifecycle from CLI installation through feature development and merging.

![Install Spec Kitty — Mission Kitty as a detective with a toolbox and gears](../../../assets/images/install-spec-kitty-mission-kitty.png)

_Stylized splash — decorative only. Platform install paths and CLI steps are in the text below._

> [!TIP]
> Platform-specific notes: [Linux](install-linux.md) · [macOS](install-macos.md) · [Windows](install-windows.md)

## Prerequisites

- **Linux/macOS** (or Windows; PowerShell scripts now supported without WSL)
- AI coding agent: [Claude Code](https://www.anthropic.com/claude-code), [GitHub Copilot](https://code.visualstudio.com/), or [Gemini CLI](https://github.com/google-gemini/gemini-cli)
- [Python 3.11+](https://www.python.org/downloads/)
- [Git](https://git-scm.com/downloads)
- [pipx](https://pipx.pypa.io/stable/installation/) for the recommended CLI install path
- Optional: [uv](https://docs.astral.sh/uv/) if your team standardizes on uv-managed tools

## Installation

### Install Spec Kitty CLI

#### From the release index (Recommended)

> **Where Spec Kitty is published.** Spec Kitty is released on [GitHub Releases](https://github.com/open-kitty/spec-kitty/releases) and installed through the release index `https://open-kitty.github.io/spec-kitty/simple/`, not PyPI: versions after 4.0.0rc8 are not published to PyPI. Every install command passes that index (`--index` for uv, `--extra-index-url` for pip and pipx); the index also serves the CLI's `spec-kitty-events` dependency, which is released on GitHub only since 12.0.0, and the CLI's other dependencies still come from PyPI. With pip and pipx, keep `--extra-index-url`: a plain `--index-url` would hide PyPI. uv is the recommended route: its `--index` takes `spec-kitty-cli` and `spec-kitty-events` from the release index only. pip's `--extra-index-url` merges the release index with PyPI, so pip would install a higher version of either package if one ever appeared on PyPI.

> **Installing 4.0.0rc9?** The uv and pipx commands below do not install it today. Use the [verified RC9 route](#install-the-rc9-release).

> **4.x is in release candidate.** Until 4.0.0 is released, a plain install gets the latest stable 3.x release, which has no `consolidate` command. The pre-release flag in each install command on this page (`--pip-args=--pre` for pipx, `--prerelease=allow` for uv, `--pre` for pip) installs the latest 4.x release candidate.

**Using pipx (preferred):**
```bash
pipx install --pip-args="--pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/" spec-kitty-cli
```

`pipx` installs Spec Kitty as an application in an isolated virtual environment
and places the `spec-kitty` command on your PATH. This is the safest default on
modern Python installations because many Linux distributions now block direct
system-wide `pip install` commands with PEP 668
`externally-managed-environment` errors.

If this is your first `pipx` install, make sure its binary directory is on your
PATH:

```bash
pipx ensurepath
```

Then open a new shell and verify:

```bash
spec-kitty --version
```

**Using uv:**
```bash
uv tool install --prerelease=allow --index https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli
```

**Using pip in an activated virtual environment or managed CI Python image:**
```bash
python -m pip install --pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli
```

Use `pip` when you are already inside a project-specific virtual environment,
CI image, or other Python environment you intentionally manage. Avoid direct
system-wide `pip install spec-kitty-cli` on distro-managed Python installs.

#### Install the RC9 release

The commands above are the intended route: the CLI from GitHub Releases, through
the release index ([ADR `2026-12-15-1`](../../../adr/4.x/2026-12-15-1-distribution-moves-from-pypi-to-github-releases.md)).
For 4.0.0rc9 they do not work today, so use this route instead.

**Install it.** Pin the version, and let pip resolve it:

```bash
# pipx: name the pip backend explicitly
pipx install --backend pip --pip-args="--pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/" "spec-kitty-cli==4.0.0rc9"

# or pip, inside a virtual environment you manage
python -m pip install --pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ "spec-kitty-cli==4.0.0rc9"
```

Then check the result:

```bash
spec-kitty --version   # spec-kitty-cli version 4.0.0rc9
```

`--backend pip` needs a pipx with backend selection (1.21.8 has it). An older
pipx installs with pip anyway, so leave the flag out there.

**Why the usual commands fail for RC9.** RC9 declares
`spec-kitty-events>=11.5.0,<12` and `spec-kitty-tracker>=0.5.2,<0.6`. Since
2026-12-17 (#8328), the release index also serves `spec-kitty-events`, and it
carries 12.0.0 only. The 11.x builds and every `spec-kitty-tracker` build are
on PyPI only. Every earlier 4.0 release candidate also requires an events
version below 12, so pinning an older one does not help.

- **uv** (`uv tool install --index ...`) takes all versions of a package from
  the first index that lists it, so it sees events 12.0.0 only. RC9 is then
  unsatisfiable. Without a pin, uv looks for an older CLI on the index that
  it can resolve. By the dependency metadata, the newest such version is
  0.14.2, which declares no events dependency. So check
  `spec-kitty --version` after any install.
- **pipx** 1.21.8 uses uv as its backend whenever `uv` is on `PATH`, and then
  fails the same way. `--backend pip` avoids that.
- **pip** with `--extra-index-url` compares versions across both indexes, so
  it takes `spec-kitty-cli` 4.0.0rc9 from the release index, and events
  11.5.0 and tracker 0.5.2 from PyPI.

**Where each Spec Kitty package comes from on this route** (observed with
pip 26.2.2 on 2026-12-18):

| Package | Version | Source |
|---------|---------|--------|
| `spec-kitty-cli` | 4.0.0rc9 | GitHub Releases, through the release index |
| `spec-kitty-events` | 11.5.0 | PyPI |
| `spec-kitty-tracker` | 0.5.2 | PyPI |

Every other dependency comes from PyPI on every route.

**This is an RC9 exception, not the intended arrangement.** The operator has
accepted it as an interim risk for RC9 only: RC9 is not a long-term release,
and the enduring distribution arrangement is 4.0's work. With
`--extra-index-url`, pip treats PyPI and the release index as equals. A
package of the same name on PyPI with a higher version would win, including
`spec-kitty-cli`. That is the dependency-confusion exposure the built-in
`python-supply-chain` toolguide warns about. Pinning `==4.0.0rc9` narrows it
for the CLI itself, but not for its dependencies.

The intended arrangement stays GitHub Releases with the release index. How 4.0
lines up the index with the events versions each release needs is not decided
yet; per-line indexes are one candidate, not a decision.

**uv, if you accept what it gives up.** uv installs RC9 when told to compare
versions across indexes:

```bash
uv tool install --prerelease=allow --index https://open-kitty.github.io/spec-kitty/simple/ --index-strategy unsafe-best-match "spec-kitty-cli==4.0.0rc9"
```

`--index-strategy unsafe-best-match` gives up uv's first-index protection for
every package in the install: like pip with `--extra-index-url`, it takes
the best version from any index. That is the same exposure, so it is no safer
than the pip route.

**What was verified, and what was not.** This was checked on 2026-12-18 on
Linux with Python 3.13.18, each in a fresh environment:

- **Verified against the live release index:** pip, pinned and unpinned,
  installs 4.0.0rc9; pipx 1.21.8 with `--backend pip`, pinned, installs
  4.0.0rc9. In each case `spec-kitty --version` printed
  `spec-kitty-cli version 4.0.0rc9`, with the sources in the table above.
- **Verified against a local copy of the index's files:** uv 0.11.32 and
  pipx's uv backend could not resolve pinned RC9, and uv with
  `--index-strategy unsafe-best-match` installed it with events 11.5.0 and
  tracker 0.5.2. The copy held the index's RC9 wheel and events 12.0.0 wheel.
  The uv routes could not be run against the live index from the
  verification environment, whose network proxy refused uv's release-asset
  download.
- **Not verified:** macOS and Windows; other pip, pipx and uv versions; an
  unpinned uv install run end to end. The 0.14.2 outcome comes from the
  dependency metadata of every CLI version on the index, and a pip dry run
  held to events 12.0.0.

#### From GitHub (Latest Development)

Use the GitHub install path when you need the latest unreleased code from
`main`. These commands also pass the release index, which serves the `spec-kitty-events` dependency.

**Using pipx (preferred):**
```bash
pipx install --pip-args="--extra-index-url https://open-kitty.github.io/spec-kitty/simple/" git+https://github.com/spec-kitty/spec-kitty.git
```

**Using uv:**
```bash
uv tool install --index https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli --from git+https://github.com/spec-kitty/spec-kitty.git
```

**Using pip in an activated virtual environment or managed CI Python image:**
```bash
python -m pip install --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ git+https://github.com/spec-kitty/spec-kitty.git
```

### Initialize a New Project

After installation, initialize a new project:

**If installed with pipx, uv, or an active virtual environment:**
```bash
spec-kitty init <PROJECT_NAME>
```

**One-time usage (without installing):**

**Using pipx:**
```bash
pipx run --pip-args=--pre --spec spec-kitty-cli spec-kitty init <PROJECT_NAME>
```

**Using uvx:**
```bash
uvx --prerelease=allow --from spec-kitty-cli spec-kitty init <PROJECT_NAME>
```

`uvx` runs the executable named after the *distribution*, and this distribution
ships `spec-kitty`, so the short form `uvx spec-kitty-cli …` fails with `An
executable named 'spec-kitty-cli' is not provided by package 'spec-kitty-cli'`.
Add a version to pin one (`uvx --from "spec-kitty-cli==4.0.0rc8" spec-kitty …`);
without a pin or `--prerelease=allow`, `uvx` resolves to the latest stable release.

### Add to an Existing Project

To add Spec Kitty to an existing repository, run `init` from that repository root:

```bash
cd /path/to/existing-project
spec-kitty init . --ai claude
```

What this does today:
- Creates the `.kittify/` scaffold in the current directory
- Adds the selected agent command directories
- Updates ignore files such as `.gitignore` / `.claudeignore`
- Leaves your Git history untouched; `init` does not initialize Git or create commits

**Best practices for existing projects:**
1. Commit or stash your current work before adding Spec Kitty.
2. Review `.gitignore` after init: Spec Kitty ignores only the files it generates in agent folders (the `# >>> Spec Kitty agent files` block), so team files such as `.claude/settings.json` stay committable.
3. Use `spec-kitty doctor skills --json` if you want a post-install skill health check.
4. Start the workflow with `/spec-kitty.specify`; mission selection happens there, not during `init`.

### Choose AI Agent

You can proactively specify your AI agent during initialization:

```bash
spec-kitty init <project_name> --ai claude
spec-kitty init <project_name> --ai gemini
spec-kitty init <project_name> --ai codex
spec-kitty init <project_name> --ai claude,codex
```

### Managing Agents After Initialization

After running `spec-kitty init`, you can add or remove agents at any time using the `spec-kitty agent config` command family.

To manage agents post-init:
- **Add agents**: `spec-kitty agent config add <agents>`
- **Remove agents**: `spec-kitty agent config remove <agents>`
- **Check status**: `spec-kitty agent config status`

See [Managing AI Agents](../collaboration/manage-agents.md) for complete documentation on agent management workflows.

### Non-Interactive Setup

For CI or scripts, use the non-interactive mode documented by `spec-kitty init --help`:

```bash
spec-kitty init <project_name> --ai claude --non-interactive
```

## Verification

After initialization, you should see the following commands available in your AI agent:
- `/spec-kitty.specify` - Create specifications
- `/spec-kitty.plan` - Generate implementation plans  
- `/spec-kitty.research` - Record discovery findings in `research.md` (research-type missions can also scaffold their research templates after planning)
- `/spec-kitty.tasks` - Break down into actionable tasks

Those four cover the start of a mission. For everything your agent can now run —
including `/spec-kitty.implement`, `/spec-kitty.review`, `/spec-kitty.accept`, and
`/spec-kitty.consolidate` — with syntax and prerequisites for each, see the
[slash command reference](../../../api/slash-commands.md).

Run `spec-kitty agent tasks status` at any time to see where each work package stands.

## Troubleshooting

### `pip install` fails with `externally-managed-environment`

On Ubuntu 24.04, Debian 12, Fedora, and other modern distributions, Python may
refuse direct system-wide `pip install spec-kitty-cli` commands because the OS
owns the system Python environment. Install the CLI with `pipx` instead:

```bash
pipx install --pip-args="--pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/" spec-kitty-cli
pipx ensurepath
```

If you must use `pip`, create and activate a virtual environment first:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli
```

### Git Credential Manager on Linux

If you're having issues with Git authentication on Linux, you can install Git Credential Manager:

```bash
#!/usr/bin/env bash
set -e
echo "Downloading Git Credential Manager v2.6.1..."
wget https://github.com/git-ecosystem/git-credential-manager/releases/download/v2.6.1/gcm-linux_amd64.2.6.1.deb
echo "Installing Git Credential Manager..."
sudo dpkg -i gcm-linux_amd64.2.6.1.deb
echo "Configuring Git to use GCM..."
git config --global credential.helper manager
echo "Cleaning up..."
rm gcm-linux_amd64.2.6.1.deb
```

## Command Reference

- [`spec-kitty init`](../../../api/cli-commands.md#spec-kitty-init)
- [`spec-kitty upgrade`](../../../api/cli-commands.md#spec-kitty-upgrade)
- [`spec-kitty doctor skills`](../../../api/cli-commands.md)

## See Also

- [Non-Interactive Init](non-interactive-init.md)
- [Upgrade to 0.11.0](install-and-upgrade.md)

## Background

- [Spec-Driven Development](../../../architecture/spec-driven-development.md)
- [Mission System](../../../architecture/mission-system.md)
