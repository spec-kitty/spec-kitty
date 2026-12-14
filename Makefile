.DEFAULT_GOAL := help

.PHONY: help dev-setup sync-packs sync-services lint format-check format-check-files docs-lint docs-site docs-site-plantuml docs-site-bump typecheck test-fast test-full convergence-census ci-parity test-quality-scan

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

dev-setup: ## Sync deps and install all slash commands for configured agents
	uv sync --frozen --all-extras
	$(MAKE) sync-packs
	$(MAKE) sync-services ARGS=--extras-only
	uv run --frozen spec-kitty doctor skills --fix

sync-packs: ## Fetch and verify packs/built-in and packs/internal (test-fast does NOT sync; run once per worktree)
	uv run --frozen python scripts/sync_packs.py --pack all

# dev-setup runs this with ARGS=--extras-only: the conformance and golden tests read the pinned
# extras; only the nightly corpus compare and the release need the service build (#6915).
sync-services: ## Fetch and verify the pinned service assets for this host (ARGS=--check verifies only, ARGS=--offline uses the cache, ARGS=--extras-only skips the service build)
	uv run --frozen python scripts/sync_services.py --service all $(ARGS)

lint: ## Run ruff linter
	uv run --frozen ruff check src/

# The enforced copy of this check is the `ruff format --check .` step of
# ci-router.yml's lint job.
format-check: ## Run ruff formatter check on the whole repo (issue #473's gate)
	uv run --frozen ruff format --check .

# Per-file check that honors the [tool.ruff.format].exclude ratchet (#5301):
# an explicitly-passed path is checked even when excluded, unless
# --force-exclude is given. Usage: make format-check-files FILES="a.py b.py"
format-check-files: ## Run ruff formatter check on explicit paths, honoring the format-exclude ratchet
	uv run --frozen ruff format --check --force-exclude $(FILES)

docs-lint: ## Spell-check docs (typos + scoped US spelling), check the changelog [Unreleased] style and gate new retired-surface mentions
	uv run --frozen python -m scripts.docs.check_spelling
	uv run --frozen python -m scripts.docs.check_changelog_style
	uv run --frozen python -m scripts.docs.retired_surface_gate
	uv run --frozen python scripts/generate_contextive_glossaries.py check

# doc-kitty docsite (#6930; ADR docs/adr/4.x/2026-10-31-1, D-1 and D-2). Needs node >= 22.22 and pnpm.
# Any dockitty-* gate added here runs from site/ with `--astro-config astro.config.mjs` (D-1), except
# dockitty-assert-diagrams, which reads only the built HTML and takes no config.
#
# Diagrams (#6936) render at build time against the pinned PlantUML server in the SANDBOX
# profile: the image the docs-site CI job runs as its `services: plantuml:` container (keep the
# two digests equal; bump the tag and the digest together). Start it with `make docs-site-plantuml`
# (needs docker). The two DK_* variables are read from the process environment only, never from
# site/.env.production. Build mode needs the exact-pinned Playwright's Chromium (playwright 1.62.1 in
# site/package.json, matching doc-kitty's optional exact peer; pnpm warns on drift); on a bare host
# also run `pnpm --dir site exec playwright install-deps chromium` once.
DOCS_SITE_PLANTUML_IMAGE := plantuml/plantuml-server:jetty-v1.2026.9@sha256:065c66adc6728ba6dd353a29d4ada73f8358b68549a0f710c4bf46b43c103618
DOCS_SITE_PLANTUML_CONTAINER := spec-kitty-docs-plantuml
DOCS_SITE_PLANTUML_PORT := 8091
DOCS_SITE_PLANTUML_RUN := docker run --rm -d --name $(DOCS_SITE_PLANTUML_CONTAINER) -p 127.0.0.1:$(DOCS_SITE_PLANTUML_PORT):8080 -e PLANTUML_SECURITY_PROFILE=SANDBOX $(DOCS_SITE_PLANTUML_IMAGE)
DOCS_SITE_PLANTUML_GATEWAY := docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' $(DOCS_SITE_PLANTUML_CONTAINER)

docs-site: ## Build the doc-kitty docsite (site/) as CI does: contract check, frozen install, gates, PlantUML canary and guard, build, diagram, section-PDF and built-site checks
	uv run --frozen python -m scripts.docs.site_contract --check
	uv run --frozen python -m scripts.docs.site_redirects --check
	cd site && pnpm install --frozen-lockfile --ignore-scripts
	uv run --frozen python -m scripts.docs.site_toolkit_verify
	cd site && pnpm rebuild
	cd site && pnpm exec dockitty-validate-frontmatter ../docs --astro-config astro.config.mjs
	uv run --frozen python -m scripts.docs.site_link_gates check-links -- pnpm --dir site exec dockitty-check-links ../docs --strict --astro-config astro.config.mjs
	@curl -sf -o /dev/null --max-time 5 http://localhost:$(DOCS_SITE_PLANTUML_PORT)/ || { \
	  echo "docs-site: no PlantUML server answers on localhost:$(DOCS_SITE_PLANTUML_PORT); diagrams render at build time against it." >&2; \
	  echo "Start the pinned SANDBOX server with 'make docs-site-plantuml', which runs:" >&2; \
	  echo "  $(DOCS_SITE_PLANTUML_RUN)" >&2; \
	  exit 2; }
	cd site && pnpm exec playwright install chromium
	cd site && pnpm exec dockitty-assert-plantuml-no-remote-include --service-container $(DOCS_SITE_PLANTUML_CONTAINER) --canary-host "$$($(DOCS_SITE_PLANTUML_GATEWAY))" --astro-config astro.config.mjs
	cd site && pnpm exec dockitty-plantuml-guard --astro-config astro.config.mjs
	cd site && pnpm run build
	cd site && pnpm exec dockitty-assert-diagrams dist
	cd site && SOURCE_DATE_EPOCH="$$(git log -1 --format=%ct)" pnpm exec dockitty-pdf --dist dist --base /spec-kitty/
	cd site && pnpm exec dockitty-assert-pdf dist
	uv run --frozen python -m scripts.docs.site_built_check site/dist --docs docs
	cd site && pnpm exec dockitty-check-redirect-coverage url-baseline.txt dist --docs ../docs --declared-redirects legacy-redirects.json --astro-config astro.config.mjs
	cd site && pnpm exec dockitty-check-redirect-coverage url-baseline.txt dist --astro-config astro.config.mjs
	uv run --frozen python -m scripts.docs.site_redirects_selftest site/dist
	uv run --frozen python -m scripts.docs.site_link_gates built-links -- pnpm --dir site exec dockitty-assert-no-broken-links dist --base /spec-kitty/ --site https://open-kitty.github.io --docs ../docs --astro-config astro.config.mjs

# Build-mode diagram rendering for every docs-site step (the canary reads the server URL too).
docs-site: export DK_DIAGRAM_BUILD_RENDER := build
docs-site: export DK_PLANTUML_SERVER_URL := http://localhost:$(DOCS_SITE_PLANTUML_PORT)/svg/

docs-site-plantuml: ## Start the pinned SANDBOX PlantUML server `make docs-site` renders diagrams against (needs docker)
	$(DOCS_SITE_PLANTUML_RUN)
	@for i in $$(seq 1 30); do \
	  if curl -sf -o /dev/null http://localhost:$(DOCS_SITE_PLANTUML_PORT)/; then echo "PlantUML ready on localhost:$(DOCS_SITE_PLANTUML_PORT) (stop it with: docker stop $(DOCS_SITE_PLANTUML_CONTAINER))"; exit 0; fi; \
	  echo "waiting for PlantUML ($$i/30)..."; sleep 2; \
	done; \
	echo "PlantUML did not become ready on :$(DOCS_SITE_PLANTUML_PORT)" >&2; exit 1

docs-site-bump: ## Bump the doc-kitty pin and peer ranges (REF=<tag|sha>; ADR D-2 steps 1-2)
	@test -n "$(REF)" || { echo "Usage: make docs-site-bump REF=<doc-kitty tag or commit>"; exit 2; }
	uv run --frozen python -m scripts.docs.site_bump "$(REF)"

convergence-census: ## Fetch upstream and report convergence dispositions
	git fetch old
	uv run --frozen python scripts/convergence/census_status.py

typecheck: ## Run targeted mypy strict type checking
	uv run --frozen mypy --strict \
	  src/specify_cli/runtime/agent_commands.py \
	  src/specify_cli/git/commit_helpers.py

ci-parity: ## Preview locally which CI gates/shards your diff selects (#2476 parity)
	uv run --frozen python scripts/ci/local_gate_parity.py

# Static first pass of the internal `test-suite-quality-assessment` procedure:
# ranks every test file for squad review and runs no tests. The scanner is the
# internal-pack asset `test-quality-scan` (same file `spec-kitty charter pack
# asset path test-quality-scan` resolves). Extra flags via SCAN_ARGS, e.g.
# SCAN_ARGS="--paths tests/status" or SCAN_ARGS="--since <rev>".
TEST_QUALITY_OUT ?= work/test-quality/$(shell date +%F)
test-quality-scan: ## Rank test files for a quality review (static; runs no tests)
	uv run --frozen python packs/internal/assets/test-quality-scan.py --out $(TEST_QUALITY_OUT) $(SCAN_ARGS)

# The subsystem directories an implementer's blast radius typically covers
# (see AGENTS.md "Test policy"). `make test-fast` is a baseline, not a
# substitute for running the tests of the modules your diff actually touches.
FAST_TIER_DIRS := tests/unit tests/status tests/cli tests/specify_cli/runtime tests/architectural/test_no_retired_subsystems.py

# Fast tier = pure-logic tests only; every slow tier is deselected by marker.
FAST_TIER_MARKERS = (fast or unit) and not slow and not e2e and not integration and not regression and not distribution and not live_adapter and not stress and not windows_ci and not platform_darwin

# Parallel-unsafe marker families (pytest.ini): `stress` spawns real
# multi-process/subprocess concurrency and `timing` measures wall-clock — both
# are corrupted by co-scheduled xdist workers, so they are deselected from the
# parallel pass below and get their own dedicated -n0 passes in the
# `test-full` target below.
PARALLEL_UNSAFE_MARKERS = not stress and not timing

# Pytest entry point. Prefer an existing local virtualenv over `uv run --frozen`:
# a bare `uv run` re-syncs the environment and can destroy a hand-built `.venv`
# (AGENTS.md, UI-testing section). Falls back to `uv run --frozen` when there is
# no local venv to protect, so CI and a fresh clone behave exactly as before.
# Both POSIX (`.venv/bin/pytest`) and Windows (`.venv/Scripts/pytest.exe`)
# layouts are honoured. (#3950)
#
# Deliberately lowercase. `_recipe_commands` in
# tests/architectural/test_makefile_tier_topology.py picks out `test-fast`'s
# recipe lines by the literal text `pytest`, so an upper-case `$(PYTEST)`
# reference would make that gate miss the command and red on "expected exactly
# one pytest command". The upper-case variables in this file are the ones that
# gate parses via `_VAR_RE`; this one is recipe plumbing only.
pytest_cmd := $(firstword $(wildcard .venv/bin/pytest .venv/Scripts/pytest.exe))
ifeq ($(strip $(pytest_cmd)),)
  pytest_cmd := uv run --frozen pytest
endif

test-fast: ## Run fast tier of the typical blast-radius dirs (target <2 min)
	env -u FORCE_COLOR NO_COLOR=1 PWHEADLESS=1 $(pytest_cmd) $(FAST_TIER_DIRS) \
	  -m "$(FAST_TIER_MARKERS)" -n auto --dist loadfile -p no:cacheprovider -q

# Keep make test-full green in under 30 minutes on main. Re-measure if a
# future change materially bloats the suite.
#
# Each test-full pass writes its failure, if any, to this marker instead of
# stopping the target: a red parallel pass must not skip the stress/timing
# passes, or a CI round-trip diagnosing red main gets signal on only one of
# the three families. The final recipe line aggregates.
TEST_FULL_STATUS := .test-full-status

test-full: ## Run everything: one parallel pass + serial marker passes
	@rm -f $(TEST_FULL_STATUS)
	env -u FORCE_COLOR NO_COLOR=1 PWHEADLESS=1 uv run --frozen pytest tests/ \
	  -m "$(PARALLEL_UNSAFE_MARKERS)" -n auto --dist loadfile -p no:cacheprovider -q || echo parallel >> $(TEST_FULL_STATUS)
	# Serial passes: the two parallel-unsafe marker families run serially under
	# -n0. The per-test timeout that guards a hung fork/process from stalling a
	# lane indefinitely is no longer passed here: since #3143 it is set once, in
	# pytest.ini (`timeout = 240`, `timeout_method` unset -> signal on this POSIX
	# runner). The previously explicit `--timeout=240 --timeout-method=signal`
	# was byte-for-byte redundant with that default on Linux/macOS and actively
	# Windows-hostile (forcing the SIGALRM-only signal method where no SIGALRM
	# exists), so it was dropped in favour of the single authority. These passes
	# stay serial (-n0) for the stress/timing reasons above, not for the timeout.
	env -u FORCE_COLOR NO_COLOR=1 PWHEADLESS=1 uv run --frozen pytest tests/ \
	  -m "stress and not windows_ci" -n0 -q || echo stress >> $(TEST_FULL_STATUS)
	env -u FORCE_COLOR NO_COLOR=1 PWHEADLESS=1 uv run --frozen pytest tests/ \
	  -m timing -n0 -q || echo timing >> $(TEST_FULL_STATUS)
	@if [ -s $(TEST_FULL_STATUS) ]; then \
	  echo "test-full: FAILED passes: $$(tr '\n' ' ' < $(TEST_FULL_STATUS))"; \
	  rm -f $(TEST_FULL_STATUS); exit 1; fi
