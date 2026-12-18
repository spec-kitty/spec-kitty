---
title: Set Up a Claude Code Cloud Environment for Spec Kitty
description: Configure the Claude Code cloud environment for Spec Kitty work, covering network hosts, variables, the setup script, the standing way of working, validation and GitHub.
doc_status: active
kind: How-To
updated: '2026-12-18T00:00:00Z'
audience:
- profile: internal/maintainer
  guidance_text: Written for the Maintainer reader.
related:
- development/how-to/cloud-session-setup
- development/multi-session-orchestration
- development/how-to/run-a-multi-session-orchestration
---
# Set Up a Claude Code Cloud Environment for Spec Kitty

This page is for maintainers who run Spec Kitty work in Claude Code cloud
sessions. A cloud **environment** is the saved setup that every session started
in it shares: its network rules, its environment variables and a setup script
that runs when a container is built. When you finish, a new session in the
environment has:

- Java 25 for the service repositories;
- the core checkout warmed up;
- the released `spec-kitty` CLI, at a version the script pins, as the
  operating instrument;
- the standing way of working: an orientation in the user-level
  `~/.claude/CLAUDE.md`, and the released CLI's own `session-start` and
  `session-stop` hooks at user level;
- a summary of all of the above at the top of the setup log.

The whole arrangement is a setting of the environment, outside every
repository. This page keeps a copy of it and explains it, so that it can be
reproduced, rolled forward or repaired without the environment settings or
the conversations that shaped it.

The per-session steps (the repository script, the CodeGraph index) are on
[Set up a Claude Code cloud session](cloud-session-setup.md). This page covers
the layer underneath them.

## Before you start

- A claude.ai account with Claude Code cloud sessions.
- The repositories you work on, all in the `open-kitty` GitHub organization:
  core (`open-kitty/spec-kitty`) and, as needed, `spec-kitty-events`,
  `spec-kitty-charter`, `open-packs` and `doc-kitty`. These repositories moved
  from the `spec-kitty` organization, and Open Packs was renamed from
  `spec-kitty-open-packs`. An environment made before the move needs the clone
  URL in its setup script updated (Step 3).

## Step 1: Set the network access

In the environment's settings, choose **limited** network access, and allow
both **package managers** and **MCP servers**. The package-manager switch opens
the common registries (PyPI, npm and others) without listing them. The
MCP-server switch opens the hosts of the MCP servers a session has configured.

Then add the allowed hosts. The table is the SpecKitty environment's list,
read from the environment settings on 2026-12-18; keep the two in step when
either changes. The **Allowed domains** field in the environment settings
accepts a leading `*.` for every subdomain, and SpecKitty uses that for two
families. The session tools that propose environment edits accept exact
names only, so a session that adds a host adds one name at a time.

| Purpose | Hosts |
|---------|-------|
| JDK download (Temurin release on GitHub) | `api.adoptium.net`, `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` |
| JDK toolchain resolution for Gradle (the Foojay Disco API) | `api.foojay.io` |
| Gradle distribution and plugins | `services.gradle.org`, `downloads.gradle.org`, `plugins.gradle.org`, `plugins-artifacts.gradle.org` |
| Maven Central and its mirror | `repo.maven.apache.org`, `repo1.maven.org`, `maven-central.storage-download.googleapis.com` |
| Spec Kitty docsite and release index (`https://open-kitty.github.io/spec-kitty/simple/`) | `open-kitty.github.io` |
| Released `spec-kitty-cli` files (GitHub Releases, which redirect to the asset hosts) | `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` (also in the JDK row) |
| SonarCloud reports (`scripts/ci/sonarcloud_branch_review.sh`; organization `open-kitty`, project keys `spec-kitty_*`) | `sonarcloud.io` |
| GitHub Actions logs and artifacts | `productionresultssa0.blob.core.windows.net` to `productionresultssa4.blob.core.windows.net`, plus `productionresultssa18`, `productionresultssa31` and `productionresultssa32` on the same domain |
| Sigstore trust root for `gh attestation verify` (service pin provenance) | `tuf-repo-cdn.sigstore.dev`, `tuf-repo.github.com` |
| Open Source Vulnerabilities database lookups | `api.osv.dev` |
| Reference documentation for TypeScript and web work | `www.typescriptlang.org`, `typescript-eslint.io`, `rxjs.dev`, `ts.dev`, `google.github.io`, `developer.mozilla.org`, `www.w3.org` |
| Not recorded (see [Allowlist entries to review](#allowlist-entries-to-review)) | `codewalkers.com` |
| The team's own domains (see [Allowlist entries to review](#allowlist-entries-to-review)) | `spec-kitty.ai`, `*.spec-kitty.ai`, `*.sddevelopment.be` |

Notes:

- The purpose given for the Foojay, OSV and reference-documentation rows is
  what those hosts serve. The environment settings record no reason for them,
  and none is known for `codewalkers.com`. Ask the environment's owner before
  you copy such a host into another environment.
- GitHub serves Actions logs and artifacts from numbered storage shards. A new
  shard number shows up as a refused host the first time a session reads a log
  stored there. Add that exact name when it happens.
- The old `docs.spec-kitty.ai` and `spec-kitty.github.io` hosts no longer
  serve Spec Kitty content (both answered 404 on 2026-12-18). Both are off the
  SpecKitty list; remove them from an older environment's list.
- The proxy refuses any host that is not on the list. A research session that
  needs other sites either gets those hosts added or marks each external claim
  as verified or unverified.

### Allowlist entries to review

The table above documents the allowlist as it is. The entries below look
obsolete or questionable. Each is listed with its apparent purpose, what was
observed on 2026-12-18, and the consequence of removing it. These are
recommendations; whether to change the allowlist is the operator's decision.

| Entry | Apparent purpose | Observed | Consequence of removing it | Recommendation |
|-------|------------------|----------|----------------------------|----------------|
| `*.spec-kitty.ai`, `spec-kitty.ai` | The former docsite (`docs.spec-kitty.ai`) and the hosted Team Kitty surfaces (`app.`, `team.`), which open-core removed in #6164 | `spec-kitty.ai` and `www.spec-kitty.ai` answer 525; `docs.spec-kitty.ai` answers 404 | A session can no longer reach any `spec-kitty.ai` name. Nothing in core's install, tests or CI was found to need one; a future site under that domain would need an exact host added | Review with the domain's owner; narrow to exact hosts in use, or remove |
| `*.sddevelopment.be` | A maintainer's own domain (linked from `CONTRIBUTORS.md`) | `www.sddevelopment.be` answers 200. The wildcard does not cover the bare `sddevelopment.be`, which the proxy refuses | Sessions lose access to that site's pages. No repository workflow was found to depend on it | Keep if sessions read it; otherwise list the exact host needed, or remove |
| `codewalkers.com` | Not recorded | Answers 200. `www.codewalkers.com` is not allowed | Unknown, because no purpose is recorded | Ask the owner what it is for; remove if nobody does |

`spec-kitty.github.io` was on this list: it answered 404 and was removed from
the SpecKitty environment on the operator's instruction on 2026-12-18.

## Step 2: Set the environment variables

Under **Environment variables**, set:

```
CODEGRAPH_TELEMETRY=0
JAVA_HOME=/usr/lib/jvm/temurin-25
PLANTUML_JAR=/opt/plantuml/plantuml.jar
PWHEADLESS=1
SPEC_KITTY_NO_NAG=1
SPEC_KITTY_NO_UPGRADE_CHECK=1
```

- `CODEGRAPH_TELEMETRY=0` turns off CodeGraph usage reporting.
- `JAVA_HOME` points at the JDK the setup script installs (Step 3).
- `PLANTUML_JAR` points at the PlantUML jar the setup script places for
  `spec-kitty-charter`'s documentation checks (Step 3).
- `PWHEADLESS=1` runs Playwright tests headless.
- `SPEC_KITTY_NO_NAG=1` hides the "newer version available" banner. The
  environment pins the CLI version in the setup script (Step 3), so a newer
  release is picked up by changing that pin, not from inside a session.
- `SPEC_KITTY_NO_UPGRADE_CHECK=1` skips the upgrade check and its network call.
  The check reads the latest version from the release index on
  `open-kitty.github.io` (`RELEASE_INDEX_URL` in
  `src/specify_cli/distribution/release_index.py`), not from PyPI.

Variables are stored in plain text and shown to anyone who can edit the
environment. Never put a key or token in one. A credential for a host goes in
the environment's **network secrets**: the proxy adds it to requests to that
host. For example, a read token for `npm.pkg.github.com` lets sessions install
GitHub Packages.

The SpecKitty environment also sets `SPEC_KITTY_NON_INTERACTIVE`. The
variables to avoid, and what `SPEC_KITTY_NON_INTERACTIVE` does, are listed on
[Set up a Claude Code cloud session](cloud-session-setup.md#optional-environment-variables).

## Step 3: Add the setup script

Under **Setup script**, paste the script below. It runs as root each time a
container is built for a new session. It runs after the session's repositories
are cloned and before Claude starts, from the directory that holds the
checkouts (so core is at `./spec-kitty`).

This is the script of the core team's **SpecKitty** environment, copied from
the environment settings on 2026-12-17 (after the 20:30 UTC update that
records the accepted interim risk). The environment settings are where it
runs; this page is where it is kept, explained and reviewed. Change the two
together: when you edit the stored script, update this copy in the same pull
request as any page text that depends on it.

```bash
#!/bin/bash
set -euo pipefail
fetch() { curl -fsSL --retry 5 --retry-delay 3 --retry-all-errors -o "$2" "$1"; }  # retries transient errors; artefacts are checksum-verified
npm install -g @colbymchenry/codegraph@1.6.2
codegraph install --yes --target claude --location global || true
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
# Java 25: the Temurin release spec-kitty-events pins (scripts/ensure_jdk25.sh); bump together.
JDK_DIR=/usr/lib/jvm/temurin-25; JDK_TAR=OpenJDK25U-jdk_x64_linux_hotspot_25.0.5_8.tar.gz
JDK_SHA=68982529869257d0ee6b824ec5aa270ff8b118bb438670da0b97ebdab178d7fb
if [ ! -x "$JDK_DIR/bin/java" ]; then
  tmp=$(mktemp -d)
  if fetch "https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5%2B8/$JDK_TAR" "$tmp/jdk.tar.gz" \
     && echo "$JDK_SHA  $tmp/jdk.tar.gz" | sha256sum -c -; then
    mkdir -p "$JDK_DIR" && tar -xzf "$tmp/jdk.tar.gz" -C "$JDK_DIR" --strip-components=1
  else
    echo "note: JDK 25 download failed; falling back to the image's java"
  fi
  rm -rf "$tmp"
fi
# Make it the default java so ensure_jdk25.sh and Gradle toolchain detection find it.
if [ -x "$JDK_DIR/bin/java" ]; then
  for b in java javac jar; do ln -sf "$JDK_DIR/bin/$b" /usr/local/bin/$b; done
fi
java -version || true
# Charter docs: Graphviz + the pinned PlantUML jar for `check_docs.py plantuml` (PLANTUML_JAR).
PUML_PINS=spec-kitty-charter/scripts/docs/plantuml_pins.json
if [ -f "$PUML_PINS" ]; then
  command -v dot >/dev/null || { apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq graphviz; } \
    || echo "note: graphviz install failed"
  url=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['plantuml_jar_url'])" "$PUML_PINS")
  sha=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['plantuml_jar_sha256'])" "$PUML_PINS")
  jar=/opt/plantuml/plantuml.jar; mkdir -p /opt/plantuml
  if ! echo "$sha  $jar" | sha256sum -c - >/dev/null 2>&1; then
    { fetch "$url" "$jar.tmp" && echo "$sha  $jar.tmp" | sha256sum -c - && mv "$jar.tmp" "$jar"; } \
      || echo "note: plantuml jar download failed"
  fi
fi
# Core: warm the pinned packs and service assets (idempotent, digest-verified, cached).
if [ -d spec-kitty ]; then
  (cd spec-kitty && uv sync --frozen --all-extras \
     && make sync-packs && make sync-services) || echo "note: core cache warm-up failed; sessions will retry"
fi
# Spec Kitty CLI: the released version from the Open Kitty index is the operating instrument, never an editable build. Roll by SK_VERSION.
SK_VERSION=4.0.0rc9; SK_INDEX=https://open-kitty.github.io/spec-kitty/simple/
# uv fails (proxy 401; RC9 needs events<12, tracker 0.5 not on the index). pip with PyPI as extra index: accepted interim risk (operator, 2026-12-17).
if ! uv tool install --force --prerelease=allow --index "$SK_INDEX" "spec-kitty-cli==$SK_VERSION"; then
  echo "note: uv install of spec-kitty-cli $SK_VERSION failed; trying pip"
  uv tool uninstall spec-kitty-cli >/dev/null 2>&1 || true
  { python3 -m venv --clear /opt/spec-kitty-cli \
    && /opt/spec-kitty-cli/bin/pip install -q --pre --index-url "$SK_INDEX" \
         --extra-index-url https://pypi.org/simple/ "spec-kitty-cli==$SK_VERSION" \
    && ln -sf /opt/spec-kitty-cli/bin/spec-kitty /usr/local/bin/spec-kitty; } \
    || echo "note: spec-kitty-cli $SK_VERSION install failed (uv and pip)"
fi
# Standing way of working: orientation in ~/.claude/CLAUDE.md and RC9's own hooks at user scope (idempotent; never fails a session).
M="$HOME/.claude/CLAUDE.md"; mkdir -p "$HOME/.claude"; touch "$M"; sed -i '/CUSTODIAN_LAB_START/,/CUSTODIAN_LAB_END/d' "$M"
cat >> "$M" <<'MD'
<!-- CUSTODIAN_LAB_START -->
## How we work here (Custodian Lab standing orientation)
- **Instrument**: run governance through the released `spec-kitty` on PATH (4.0.0rc9, vendored doctrine; check `spec-kitty --version`). A repo's `.venv`/`uv run spec-kitty` is the product under test.
- **Choose the unit first**, whatever the request's wording (RC9 `DIRECTIVE_053`, `tactic:op-or-mission-selection`). Use the unit your brief names; otherwise choose one and say which.
  - **Mission**: the work needs a spec or plan, work packages, a specified review gate, several sittings or a hand-over. `spec-kitty specify`, then `spec-kitty next`.
    An ordinary PR review does not, on its own, make a change Mission-sized.
  - **Op**: a one-off question, review, advice, read-only investigation or small fix. `spec-kitty dispatch "<request>" [--profile <id>]` on a topic branch (refused on `main`).
    Commit `kitty-ops/<id>.jsonl` with the work (if you may not push, keep it local and say so); close it: `spec-kitty profile-invocation complete --invocation-id <id> --outcome <...>`.
  - **Ad hoc**: only for work outside Spec Kitty governance; say so. Each repository's own governance and review rules still apply.
- **Guidance**: `spec-kitty profiles list`, `agent profile show <id>`, and `charter context --action <a> --profile <id>` or `--include procedure|tactic|directive:<id>`.
  For doctrine RC9 does not vendor (for example the dispatcher and runner procedures), read the source in `open-kitty/open-packs` `packs/`. Attach it read-only with `add_repo` if it is absent.
- **Research before substantial design**: a profile-loaded squad (`procedure:adversarial-squad-deployment`), distinct lenses incl. an opposed one; check findings first-hand.
- **Wayfinder** (`open-kitty/wayfinder`; attach it read-only if absent) holds the Kitty ecosystem's shared architectural knowledge: accepted decisions (`docs/adr`),
  responsibilities and boundaries, research and evidence (`docs/research`), the rationale behind decisions (including rejected alternatives and open questions), terminology and lessons.
  Consult it before architectural work and before proposing any accommodation. Don't infer intended architecture from the incumbent implementation; explore beyond given starting points.
  Return consequential findings, open questions and proposed decisions through its contribution practice (a draft PR to `docs/research/`).
  Label statements as observation, interpretation, hypothesis, proposal or decision; research is not authority. Extend, don't duplicate. Cite `<repo> ADR-NNNN`.
  Wayfinder = what we understand and intend; Charter and Open Packs = how we work; Spec Kitty Core = the instrument that runs the work.
- **Purpose before proxy**: keep the guarantee, not a suggested mechanism; ask first whether the generating constraint should exist at all. Challenge a brief that does not fit.
  Bring blockers back as constraint questions (scenario, intent, guarantees, owners, consequences), not as patches.
- **Coordinating sessions**: apply `cloud-session-dispatch` (open-packs `packs/internal/procedures/`); consult Wayfinder before commissioning design. One session per objective.
  Each commission gives purpose and guarantee, unit, research first, boundaries and authority, Wayfinder starting points, and invites challenge. Report outcomes read back, not CI colour.
<!-- CUSTODIAN_LAB_END -->
MD
python3 - "$HOME/.claude/settings.json" <<'PY' || echo "note: spec-kitty hook install failed"
import json, os, sys; p = sys.argv[1]; s = json.load(open(p)) if os.path.exists(p) else {}; H = s.setdefault("hooks", {})
sk = 'SK=/root/.local/bin/spec-kitty; [ -x "$SK" ] || SK=$(command -v spec-kitty) || exit 0'
for ev, sub in (("SessionStart", "session-start"), ("Stop", "session-stop")):
    c = f"sh -c '{sk}; SPEC_KITTY_NO_UPGRADE_CHECK=1 \"$SK\" {sub} 2>/dev/null || true'"
    H[ev] = [g for g in H.get(ev, []) if "spec-kitty" not in json.dumps(g)] + [{"hooks": [{"type": "command", "command": c}]}]
json.dump(s, open(p, "w"), indent=2)
PY
# Environment summary (informational; never fails setup).
echo "=== environment summary ==="; {
  echo "java: $(java -version 2>&1 | head -1) | node/pnpm: $(node -v 2>/dev/null) / $(pnpm -v 2>/dev/null) | uv: $(uv --version 2>/dev/null)"
  echo "python: $(python3 --version 2>/dev/null) | codegraph: $(codegraph --version 2>/dev/null || echo n/a) | graphviz: $(dot -V 2>&1 || echo n/a)"
  echo "plantuml: $([ -f /opt/plantuml/plantuml.jar ] && echo /opt/plantuml/plantuml.jar || echo n/a) | spec-kitty: $(spec-kitty --version 2>/dev/null || echo 'not installed')"
  for r in spec-kitty spec-kitty-events spec-kitty-charter doc-kitty; do [ -d "$r/.git" ] && echo "repo $r: $(git -C "$r" log -1 --format='%D %h %cs' 2>/dev/null)"; done
  [ -d spec-kitty ] && { echo "--- core service pins ---"; grep -h '^tag:' spec-kitty/pins/*.source.yaml 2>/dev/null | sed 's/^/  /' || true; }
  [ -d spec-kitty ] && { echo "--- charter status (core) ---"; (cd spec-kitty && timeout 60 spec-kitty charter status 2>&1 | tail -15) || true; }
} || true; echo "==========================="
```

### What each part does

**Tools.** `fetch` downloads with retries for transient errors; everything it
downloads is checked against a pinned SHA-256 before use. The next lines
install CodeGraph at a pinned version, register it with Claude Code
(`|| true`: a failure there must not stop the build), and install `uv` if the
image lacks it.

**Pinned Temurin JDK 25.** The service repositories build with Java 25. The
script downloads the exact Temurin release that `spec-kitty-events` pins in its
`scripts/ensure_jdk25.sh`, so change the two together.

- `sha256sum -c` checks the archive against the pinned digest. A failed
  download or a digest mismatch prints a note and installs nothing, so an
  unverified JDK is never unpacked. The build goes on with the image's own
  Java.
- The `if [ ! -x ... ]` guard skips the download when the JDK is already there.
- The `ln -sf` loop links `java`, `javac` and `jar` into `/usr/local/bin`.
  `JAVA_HOME` (Step 2) covers Gradle, but some tools find Java on `PATH` only,
  and the image may carry an older default Java.

**Charter documentation tools.** Only when `spec-kitty-charter` is attached
(its `scripts/docs/plantuml_pins.json` exists), the script installs Graphviz
and places the PlantUML jar that file pins at `/opt/plantuml/plantuml.jar`,
for that repository's `check_docs.py plantuml`. The jar is checked against the
pinned digest and fetched again only when the placed copy does not match. A
failure prints a note and the build goes on.

**Core warm-up.** When core is attached, the script runs three steps in the
checkout:

- `uv sync --frozen --all-extras` installs the dev and test extras, and the
  checkout itself into `.venv`. That copy is the product under test, not the
  instrument (see [The instrument and the product under test](#the-instrument-and-the-product-under-test)).
- `make sync-packs` fetches the pinned `packs/built-in` tree from
  `open-kitty/open-packs` (the `repository` in `packs/built-in.source.yaml`).
  Without it a command fails with `BuiltInPackMissing`.
- `make sync-services` fetches the pinned service assets.

The step is non-fatal: a failure prints a note and the build goes on, so a
broken pin does not lock you out of the session that fixes it.

**Released CLI install.** Releases are no longer published to PyPI. They go
to GitHub Releases, with a PEP 503 index at
`https://open-kitty.github.io/spec-kitty/simple/` (ADR `2026-12-15-1`). The
script installs the version in `SK_VERSION` from that index. That released
CLI is the session's operating instrument. Install it here, not from a
session: a session's permission classifier can refuse installing code from an
external source.

- **uv is tried first.** `uv tool install --prerelease=allow --index <index>
  spec-kitty-cli==<version>` places the command at `~/.local/bin/spec-kitty`
  (`/root/.local/bin/spec-kitty`, since the script runs as root).
- **pip is the fallback.** The script falls back to pip in a virtual
  environment under `/opt/spec-kitty-cli`, linked as
  `/usr/local/bin/spec-kitty`. The release index lists only Spec Kitty's own
  packages, so pip also takes PyPI as an extra index (`--extra-index-url`).
  After a fallback, `/root/.local/bin/spec-kitty` does not exist; the hooks
  below allow for that.
- **Why uv fails today, for two reasons.** The script's comment names both.
  - **The proxy's 401.** Before it downloads a wheel, uv sends a `HEAD`
    request to the wheel's URL. In a live Claude cloud session, a `HEAD` for a
    release file of a repository attached to the session is redirected to
    `objects.githubusercontent.com`, which returns 401. The same file fetched
    with `GET` is redirected to `release-assets.githubusercontent.com` and
    succeeds, and pip sends only `GET`. A `HEAD` for a release of a repository
    not attached to the session succeeds; after that repository was attached,
    the same `HEAD` got the 401. So the 401 follows the repository's
    attachment, not uv or the index.
  - **The index cannot satisfy RC9's dependencies.** `spec-kitty-cli`
    4.0.0rc9 requires `spec-kitty-events>=11.5.0,<12` and
    `spec-kitty-tracker>=0.5.2,<0.6`. On 2026-12-17 the release index carried
    `spec-kitty-events` 12.0.0 only and no `spec-kitty-tracker`. uv takes each
    package from the first index that lists it, so it will not take
    `spec-kitty-events` from PyPI, and the resolution fails. pip compares
    versions across both indexes and installs `spec-kitty-events` 11.5.0 and
    `spec-kitty-tracker` 0.5.2 from PyPI.

  On 2026-12-17 a fresh session with `open-kitty/spec-kitty` attached had no
  `/root/.local/bin/spec-kitty`; `spec-kitty` resolved to the pip install
  under `/opt/spec-kitty-cli`. The setup script's output is not kept, so a
  probe there has to write to a file (for example under `/tmp`) to be read
  afterwards.
- **Accepted interim risk (operator decision, 2026-12-17).** RC9 is installed
  through the pip fallback with PyPI as an extra index, so its transitive
  dependencies (`spec-kitty-events` 11.5.x and `spec-kitty-tracker` 0.5.x,
  which the Open Kitty index does not carry) may come from PyPI. Because pip
  searches both indexes for every package, a package of the same name on PyPI
  is eligible too, `spec-kitty-cli` included. This is the dependency-confusion
  exposure the built-in `python-supply-chain` toolguide warns about
  (`--extra-index-url` with more than one index). The operator accepted it for
  the RC9 interim only: RC9 is not a long-term release, and the focus is 4.0.
  The script's comment records the same decision. Do not carry this
  arrangement to a later version without a new decision. The same route for
  users outside this environment is documented, with how it was verified, in
  [Install the RC9 release](../../guides/how-to/installation/install-spec-kitty.md#install-the-rc9-release).
- **Never an editable build.** The instrument is always a released version
  from the index. Do not install the CLI from a checkout
  (`uv tool install --editable`, `pip install -e`) as the instrument, not even
  to recover a failed install: that runs unreleased governance code, whose
  vendored doctrine and behaviour may differ from the release the work is
  meant to be governed by.
- **If both installs fail**, the build goes on and the summary prints
  `spec-kitty: not installed`. Recover with the released version: in the
  session, rerun the `uv tool install` line, or the pip lines, from the
  script. If the session refuses the install, fix the cause in the
  environment and start a fresh session (Step 4).

**Standing way of working.** The last part of the script gives every session
in the environment, including sessions nobody commissioned, the same starting
orientation and the same Spec Kitty hooks. It writes two user-level files and
nothing in any repository.

Why the operator set this up, what it guarantees and what it does not, and
how it differs from a commission's own context, are recorded as research in
Wayfinder:
[Standing orientation for cloud sessions, December 2026](https://github.com/open-kitty/wayfinder/blob/main/docs/research/standing-orientation-2026-12/README.md).
That page is evidence and rationale, not authority. This page describes what
the script does.

- **The orientation block** goes into `~/.claude/CLAUDE.md`, between the
  `CUSTODIAN_LAB_START` and `CUSTODIAN_LAB_END` markers. The `sed` line first
  deletes any earlier block between those markers, so rerunning the script
  replaces the block instead of adding a second one, and leaves the rest of
  the file alone (for example CodeGraph's own block, which `codegraph install`
  writes above). Claude Code loads this user-level file in every session,
  beside the checked-out repository's own `CLAUDE.md`. The block covers:
  - which `spec-kitty` is the instrument and which is the product under test;
  - choosing the unit of work first, Mission, Op or ad hoc, under
    `DIRECTIVE_053` and the `op-or-mission-selection` tactic (see
    [Ops vs. Missions](../../context/ops-vs-missions.md));
  - where to find profiles and doctrine, including doctrine the release does
    not vendor (the `open-kitty/open-packs` source);
  - a research squad before substantial design;
  - Wayfinder (`open-kitty/wayfinder`) as the ecosystem's shared architectural
    knowledge, and how to contribute back to it;
  - purpose before proxy;
  - how a session that coordinates others commissions and reports
    (see [Run a multi-session orchestration](run-a-multi-session-orchestration.md)).

  It does not replace a repository's governance: each repository's own
  `CLAUDE.md`, charter and review rules still apply, and the block says so.
- **The hooks** go into `~/.claude/settings.json`. The embedded Python adds a
  `SessionStart` hook that runs `spec-kitty session-start` (the orientation
  banner, with the version and the Op-or-Mission choice) and a `Stop` hook
  that runs `spec-kitty session-stop` (the reminder of Ops left open). Both are
  the released CLI's own commands. Each hook:
  - prefers `/root/.local/bin/spec-kitty`, the uv-installed release, and
    otherwise takes the first `spec-kitty` on `PATH` (the pip fallback). It
    runs nothing when neither exists;
  - sets `SPEC_KITTY_NO_UPGRADE_CHECK=1` and discards errors (`|| true`), so a
    hook never blocks or fails a session.

  Before it adds its two entries, the script removes every `SessionStart` and
  `Stop` entry whose text mentions `spec-kitty`, so rerunning it does not
  duplicate them. Other hooks and settings, such as the CodeGraph hook, are
  kept.
- **Why user level.** Spec Kitty manages the same two hooks in a project's
  `.claude/settings.json`, which core does not track, so a fresh cloud
  checkout has none. A committed project hook would dirty every checkout
  ([why](cloud-session-setup.md#why-this-is-not-a-committed-sessionstart-hook)).
  The user-level hooks give the session the hooks without touching the
  repository. If Spec Kitty later installs its project hooks in the checkout
  (`spec-kitty init` does, and so can the `spec-kitty agent config`
  commands), both sets run and the banner prints twice. That is harmless.
- **The block names the version.** The orientation's first line names
  `4.0.0rc9`, the released `spec-kitty` on `PATH`, and how to check it
  (`spec-kitty --version`). Change it together with `SK_VERSION`.

**Summary block.** The setup script's output is not kept anywhere a session can
read later. The summary prints the tool versions, the PlantUML jar, the
`spec-kitty` version, the last commit of each attached repository, core's
service pins and the tail of `spec-kitty charter status` in core. A failure
inside it (`|| true`) never fails setup.

### The instrument and the product under test

A core session has two `spec-kitty` commands, and they have different jobs:

| | Instrument | Product under test |
|---|---|---|
| What | The released CLI at `SK_VERSION`, from the release index | The core checkout, installed editable into its `.venv` |
| Where | `/root/.local/bin/spec-kitty` (uv) or `/usr/local/bin/spec-kitty` (pip fallback): plain `spec-kitty` on `PATH` | `.venv/bin/spec-kitty`, or `uv run spec-kitty` in the checkout |
| Use it for | Governance: `dispatch`, `specify`, `next`, `implement`, `review`, `consolidate`, `charter context`, the hooks | Tests, and trying out a change to the CLI |

Run the work with the instrument, and run the change under test with the
product. The tests that start `spec-kitty` as a subprocess use the checkout's
own `.venv/bin/spec-kitty`, which `uv sync` (above) or
`scripts/dev/cloud-session-setup.sh` installs (see
[Set up a Claude Code cloud session](cloud-session-setup.md)). The instrument
on `PATH` does not replace it, and it does not replace the instrument.

### Roll forward, roll back, repair

- **Roll the CLI forward or back.** Change `SK_VERSION` and the version in the
  orientation block's first line, update the copy on this page in the same
  pull request, and check a fresh session (Step 4). Every version the index
  lists can be installed; the install has been checked with `4.0.0rc8` and
  `4.0.0rc9`. Before you roll, check that the new release still has the
  `session-start` and `session-stop` commands and the doctrine the orientation
  names (`DIRECTIVE_053`, `tactic:op-or-mission-selection`,
  `procedure:adversarial-squad-deployment`); amend the block if not.
- **Change the orientation.** Edit the text between the markers in the stored
  script and in the copy here. Keep the markers: they are how a rerun finds
  and replaces the block.
- **Repair a live session.** The script's last part is idempotent and safe to
  rerun as root. When a session lacks the orientation or the hooks, rerun the
  lines from `M="$HOME/.claude/CLAUDE.md"` to the closing `PY`. A missing
  orientation takes effect from the next session, and a hook change only after
  Claude Code reloads its settings. When the CLI is missing, see **If both
  installs fail** above. When repair in the session is refused or does not
  hold, fix the stored script and start a fresh session.
- **Remove it.** Delete the block between the markers in
  `~/.claude/CLAUDE.md` and the two `spec-kitty` entries in
  `~/.claude/settings.json`, and remove the part from the stored script, or
  the next fresh container puts them back.

### Optional: a Maven Central mirror for Gradle

The SpecKitty script above does not configure one. Add this to the script when
parallel Gradle builds of the service repositories stall on Maven Central's
per-address rate limit (HTTP 429). All sessions in an environment share an
address, so such builds can stall or cache false 404s.

```bash
mkdir -p ~/.gradle/init.d
cat > ~/.gradle/init.d/central-mirror.gradle <<'EOF'
// Resolve Maven Central through Google's mirror (same artifacts) to avoid Central's per-address HTTP 429.
// The build's strict SHA-256 dependency verification still checks every artifact.
// Plugin resolution keeps the build's own repository order (e.g. gradlePluginPortal first): only Central
// URLs there are rewritten, so plugin-marker POMs come from where the verification metadata expects.
def mirror = 'https://maven-central.storage-download.googleapis.com/maven2/'
def centralHosts = ['repo.maven.apache.org', 'repo1.maven.org']
def rewrite = { RepositoryHandler repos ->
    repos.withType(MavenArtifactRepository).configureEach { r ->
        if (r.url?.host in centralHosts) { r.url = mirror }
    }
}
def useMirror = { RepositoryHandler repos ->
    rewrite(repos)
    if (repos.findByName('CentralMirror') == null) {
        def m = repos.maven { url = mirror; name = 'CentralMirror' }
        repos.remove(m)
        repos.addFirst(m)
    }
}
settingsEvaluated { settings ->
    rewrite(settings.pluginManagement.repositories)
    if (!settings.dependencyResolutionManagement.repositories.isEmpty()) {
        useMirror(settings.dependencyResolutionManagement.repositories)
    }
}
allprojects {
    afterEvaluate {
        if (!buildscript.repositories.isEmpty()) { rewrite(buildscript.repositories) }
        if (!repositories.isEmpty()) { useMirror(repositories) }
    }
}
EOF
```

The init script lives outside every repository, so no tracked file changes,
and the builds' strict SHA-256 dependency verification still checks every
artifact.

- **Dependency repositories** (`dependencyResolutionManagement`, and each
  project's `repositories`) get both treatments, through `useMirror`. Central
  URLs are rewritten, and a `CentralMirror` repository goes first.
- **Plugin repositories** (`pluginManagement`, and each project's
  `buildscript`) get the URL rewrite only, through `rewrite`. Their order stays
  as the build declares it, normally `gradlePluginPortal()` first. The build's
  dependency-verification metadata records where each plugin-marker POM came
  from. Putting the mirror in front of the portal would fetch those POMs from
  elsewhere and fail verification.

## Step 4: Check a change with a fresh session

The setup script runs only when a container is built fresh. Saving a change
does not rerun it in sessions that already exist. To check a change:

1. Start a new session in the environment, with core attached.
2. Give it a short read-only brief. Ask it to report:
   - `java -version` and `which java`;
   - `command -v spec-kitty` and `spec-kitty --version`: the version in
     `SK_VERSION`, from `/root/.local/bin` or `/usr/local/bin`, never from a
     checkout;
   - whether its context opened with the `Spec Kitty v<version>` orientation
     banner (the `SessionStart` hook) and the "How we work here" block (the
     user-level `CLAUDE.md`);
   - `grep -c CUSTODIAN_LAB ~/.claude/CLAUDE.md` (expect `2`: one block) and the
     `SessionStart` and `Stop` entries of `~/.claude/settings.json`;
   - the variables from Step 2;
   - `uv run --frozen python scripts/sync_packs.py --check` in core.

   Tell it to change nothing and to stop after reporting.
3. Compare the report with what the script should produce. Archive the session
   when you are done.

## Step 5: Connect GitHub

- **Connector.** Connect your GitHub account to claude.ai. In a cloud session,
  `gh api` (REST) works, but GraphQL calls and the commands built on them, such
  as `gh pr` and `gh issue`, are refused. Use `gh api` or the GitHub MCP tools
  for issues, pull requests and comments.
- **Claude GitHub App.** Install the app on each repository a session reads or
  writes, or ask an owner of the repository's organization to install it.
  Without it, a clone or push to that repository is refused.
- **Repositories on the session.** A session works only on the repositories
  attached to it. Name the repository a session writes to when you start it.
  An `add_repo` call from inside a session can be refused for a repository the
  brief did not name; see
  [Repository access is per session](../multi-session-orchestration.md#repository-access-is-per-session).
- **One repository per name.** Each attached repository is cloned into a
  folder named after the repository, so a session cannot hold two repositories
  with the same name. A session started with `spec-kitty/doc-kitty` cannot also
  attach `open-kitty/doc-kitty`. Start a new session sourced from the
  `open-kitty` repositories instead.

## Known limits

- **One edit call carries at most 4,096 bytes**, unless it changes only the
  setup script or only the variables. When an edit to the environment through
  the session tools is refused for size, send the script, the variables and the
  hosts in separate calls.
- **The setup script runs only on a fresh container.** Use Step 4 to check a
  change.
- **Setup output is not kept.** Make the summary block print what you need to
  know.
- **Hosts proposed from a session are exact names.** The session tools take
  no wildcards, IP addresses or internal-only names. A `*.` family is set in
  the environment settings.
- **No secrets in variables or the script.** Both are plain text; use network
  secrets.
- **`gh` works through `gh api` only** in a cloud session. GraphQL and the
  commands built on it (`gh pr`, `gh issue`) are refused.
- **One repository per name.** Two repositories with the same name, such as
  the old `spec-kitty/doc-kitty` and `open-kitty/doc-kitty`, cannot be attached
  to one session. Start a new session from the `open-kitty` repositories.
- **uv cannot install RC9 here; pip does, with PyPI as an extra index.** uv
  meets the proxy's 401 on its `HEAD` request and cannot resolve RC9's
  `spec-kitty-events` and `spec-kitty-tracker` ranges from the release index.
  The pip fallback installs it, and the hooks then find the CLI on `PATH`.
  The fallback's extra index is a dependency-confusion exposure, accepted by
  the operator on 2026-12-17 for the RC9 interim only. See
  [Released CLI install](#what-each-part-does).
- **The orientation applies from the next session.** Claude Code reads
  `~/.claude/CLAUDE.md` when a session starts, so a change to the block, or a
  repair in a live session, reaches the sessions started after it.
- **`gh attestation verify` needs the Sigstore hosts** from Step 1. Without
  them it cannot load the trust root, and the service pin provenance check
  fails.

## See also

- [Set up a Claude Code cloud session](cloud-session-setup.md): the per-session repository script.
- [Ops vs. Missions](../../context/ops-vs-missions.md): the choice the orientation asks every session to make first.
- [Standing orientation for cloud sessions, December 2026](https://github.com/open-kitty/wayfinder/blob/main/docs/research/standing-orientation-2026-12/README.md) (Wayfinder research): the rationale behind the standing way of working.
- [Run a multi-session orchestration](run-a-multi-session-orchestration.md): how coordinating sessions commission others.
- [Multi-session orchestration](../multi-session-orchestration.md): the sessions that share this environment.
- [How to sync and bump the built-in pack](sync-packs.md)
- [How-to index](README.md)
