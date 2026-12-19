"""Cross-platform path resolution for the spec-kitty runtime.

Provides the canonical functions for locating:
- The user-global ~/.kittify/ directory (cross-platform)
- The package-bundled mission assets (for ensure_runtime to copy from)

These functions have no spec-kitty-specific dependencies and are consumed
by multiple packages in the stack (specify_cli, charter).  They live
in kernel so that neither package needs to import from the other.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path, PurePath, PurePosixPath

from kernel.sibling_paths import resolve_installed_sibling

#: PUBLIC: canonical name of the runtime STATE directory — the single owner of
#: the string, so no consumer re-types it (DIRECTIVE_044). The user-global
#: runtime root ends in it (``~/.spec-kitty`` on POSIX). Repository-LOCAL lock
#: state deliberately shares the name (``<repo_root>/.spec-kitty``); those
#: consumers take it from here or through the ``specify_cli.paths`` re-export.
RUNTIME_STATE_DIR_NAME = ".spec-kitty"

#: PUBLIC: the project's charter document and structured charter, relative to the
#: project root. Path constants only: Core reads neither file's content as
#: governance (Mission core-consumes-only-01MA3P9W, FR-018; moved from the deleted
#: ``charter.bundle``).
CHARTER_MD = Path(".kittify/charter/charter.md")
CHARTER_YAML = Path(".kittify/charter/charter.yaml")

#: The ``built-in`` pack directory name, formerly ``kernel.pack_tiers.BUILT_IN``
#: (deleted with the pack machinery, Mission core-consumes-only-01MA3P9W). Private,
#: and kept only until the pack-root resolution below is retired with its last
#: callers (see :func:`get_package_asset_root` for who owns them).
_BUILT_IN_PACK_DIR = "built-in"


class PackageAssetRootRetiredError(FileNotFoundError):
    """Raised by :func:`get_package_asset_root`: Core no longer bundles mission assets.

    The built-in pack and its build hook are deleted (Mission
    core-consumes-only-01MA3P9W, FR-001/FR-002; ADR-0007 I-2): a Mission runs from
    the definition recorded at its creation, never from package-bundled assets.
    Subclasses :class:`FileNotFoundError` so callers that already handled the
    door's fail-closed error keep failing closed.
    """


#: Environment variable naming the pack root (default- or operator-supplied).
#: Read here, at the kernel floor, so built-in-pack-root *resolution* has exactly
#: ONE ``SPEC_KITTY_PACKS_ROOT`` read (FR-001/DR-1) -- the resolve in
#: :func:`get_built_in_pack_root`; every layer above -- the
#: ``get_package_asset_root`` door here and ``charter.offering.pack_paths`` -- must
#: delegate to it rather than forking a second resolver. (The door also reads
#: the var once as a *presence gate* to decide ``PACKS_ROOT``-vs-``TEMPLATE_ROOT``
#: precedence; that read resolves no path, so the single-resolver invariant --
#: enforced by ``test_packs_root_env_read_lives_only_in_kernel_paths`` at module
#: granularity -- holds.)
_PACKS_ROOT_ENV = "SPEC_KITTY_PACKS_ROOT"

#: The named refusal of :func:`get_package_asset_root` once the pack is deleted.
_MISSION_ASSETS_RETIRED_MSG = (
    "Spec Kitty no longer bundles mission assets: a Mission runs from the definition recorded at its creation (PACKAGE_ASSET_ROOT_RETIRED)."
)


def is_windows() -> bool:
    """Return True when running on Windows.

    The one canonical, patchable OS-detection seam (FR-004/FR-005, C-003).
    Consumers import this module attribute -- ``from kernel.paths import
    is_windows`` -- and call it (``is_windows()``), never an inline
    ``os.name``/``sys.platform``/``platform.system()`` literal, so tests can
    monkeypatch ``kernel.paths.is_windows`` without ever faking ``os.name``
    (which flips ``pathlib`` to ``WindowsPath`` and crashes pytest). Binding
    the imported name too early -- ``import kernel.paths; kernel.paths.is_windows()``
    at *module* scope, then calling the bound name later -- would freeze the
    pre-monkeypatch function object; call through the module attribute at
    call time instead.
    """
    return os.name == "nt"


def get_kittify_home() -> Path:
    """Return the path to the user-global ~/.kittify/ directory.

    Resolution order:
    1. SPEC_KITTY_HOME environment variable (all platforms)
    2. ~/.kittify/ on macOS/Linux (Path.home() / ".kittify")
    3. %LOCALAPPDATA%\\spec-kitty\\ on Windows (via platformdirs, app name "spec-kitty")

    On Windows the app name used is ``"spec-kitty"`` so that ``kernel.paths``
    resolves to the same root as ``specify_cli.paths.get_runtime_root().base``
    (FR-005 / C-002: unified Windows root, no long-term dual root).
    The ``roaming=False`` flag matches ``get_runtime_root()`` exactly so that
    both resolve to ``%LOCALAPPDATA%\\spec-kitty``.

    On POSIX the behaviour is unchanged: ``~/.kittify/``.

    Returns:
        Path: Absolute path to the global runtime directory.

    Raises:
        RuntimeError: If the home directory cannot be determined.
    """
    if env_home := os.environ.get("SPEC_KITTY_HOME"):
        return Path(env_home)

    if is_windows():
        # platformdirs is the only sanctioned third-party import in kernel/.
        # Use app name "spec-kitty" (not "kittify") so this matches
        # specify_cli.paths.get_runtime_root().base — the two resolutions must
        # agree to satisfy the single-root invariant (FR-005 / C-002).
        # kernel/ must not import specify_cli (architectural layer rule), so we
        # call platformdirs directly with the same arguments.
        from platformdirs import user_data_dir  # noqa: PLC0415

        return Path(str(user_data_dir("spec-kitty", appauthor=False, roaming=False)))

    return Path.home() / ".kittify"


#: The ``missions`` leaf of the built-in pack tree.
_MISSION_ASSETS_DIR_NAME = "missions"

#: The relative shape handed to :func:`kernel.sibling_paths.resolve_installed_sibling`
#: for the non-env-var (ancestor-walk) branch. Mission
#: ``doctrine-consumer-surface-missions-extraction-01KZ6G6H`` (FR-005, WP05)
#: relocated the missions *data* subdirectories from ``src/charter/offering/missions``
#: to ``packs/built-in/missions`` -- ``packs/`` ships as a fixed-name,
#: site-packages-level sibling of every top-level package (the root
#: ``pyproject.toml``'s ``force-include = {"packs" = "packs"}``), so this
#: pattern is a **literal** relative path, not a per-package wildcard: it can
#: only ever match the one real data location, never accidentally the
#: still-existing-but-now-data-less ``src/charter/offering/missions`` package
#: directory (the ``.py`` logic modules stay there) that a generic
#: ``"*/missions"`` wildcard pattern would keep matching post-move. This is
#: the exact self-match trap the mission's reader inventory names as the
#: highest-severity finding: a bare wildcard pattern still finds *a* directory
#: named "missions" one ancestor level up from ``src/charter/offering/missions``
#: itself, it is just the wrong (data-less) one. A fully-qualified pattern
#: naming ``packs/built-in/missions`` structurally cannot make that mistake.
#:
#: PUBLIC (exported via ``kernel.__all__``): the ``packs/built-in`` sibling
#: shape used by :func:`get_built_in_pack_root` to locate the built-in pack
#: root, and the single owner of that shape (FR-012 / C-R1) so
#: ``charter.offering.pack_paths`` delegates to a public kernel symbol rather than
#: forking the literal. Built with the multi-argument ``PurePosixPath``
#: constructor (not ``/`` joins) so the shape is a single owned constant, not a
#: scattered ``<path> / "built-in"`` filesystem-join literal.
BUILT_IN_PACK_SIBLING_PATTERN = PurePosixPath("packs", _BUILT_IN_PACK_DIR)

#: PUBLIC: the full ``packs/built-in/missions`` sibling shape -- the built-in
#: pack pattern above composed with the ``missions`` leaf. The one owned
#: composition every consumer (this module's ancestor walk; WP02's
#: ``charter.offering.missions.repository``) reuses instead of re-spelling the literal.
MISSION_ASSETS_SIBLING_PATTERN = BUILT_IN_PACK_SIBLING_PATTERN / _MISSION_ASSETS_DIR_NAME


def get_built_in_pack_root() -> Path:
    """Return the ``built-in`` pack root (missions included), ``PACKS_ROOT``-aware.

    The single kernel-floor resolution of the built-in pack root (FR-001/FR-002,
    DR-1). ``SPEC_KITTY_PACKS_ROOT`` -- joined with the fixed ``built-in``
    child -- wins as the env override when it names an existing directory;
    otherwise the shared ancestor-walk primitive
    (:func:`kernel.sibling_paths.resolve_installed_sibling`) locates the
    ``packs/built-in`` sibling (:data:`BUILT_IN_PACK_SIBLING_PATTERN`), covering
    both an editable checkout and an installed wheel in one bounded walk.

    Fail-open-but-loud on a misconfigured override (supersedes DR-1's original
    silent-parity framing, operator decision 2026-08-07 -- see the ADR
    addendum on ``docs/adr/3.x/2026-08-05-1-mission-type-availability-before-kind-promotion.md``):
    when ``SPEC_KITTY_PACKS_ROOT`` is set but ``<value>/built-in`` does not
    resolve to an existing directory, this emits a :class:`UserWarning` naming
    the misconfigured path before falling through to the ancestor walk --
    informing an operator of a broken override beats silently loading whatever
    Charter Pack the ancestor walk happens to find instead. Resolution
    still does not raise on the override itself; only the silence is removed.

    Callers above this layer -- the :func:`get_package_asset_root` door here,
    and ``charter.offering.pack_paths`` (WP02) -- delegate to this one primitive rather
    than forking a second ``SPEC_KITTY_PACKS_ROOT`` read.

    Returns:
        Path: Absolute path to the built-in pack root.

    Raises:
        SiblingPathNotFound: fail-closed when neither the env override nor the
            ancestor walk resolves. The caller translates it -- the door to
            ``FileNotFoundError``; ``charter.offering.pack_paths`` to ``PackRootNotFound``
            -- so kernel need not know either upward-layer error type.
    """
    env_value = os.environ.get(_PACKS_ROOT_ENV)
    env_override = Path(env_value) / _BUILT_IN_PACK_DIR if env_value else None
    if env_override is not None and not env_override.is_dir():
        warnings.warn(
            f"{_PACKS_ROOT_ENV}={env_value!r} does not resolve to a directory "
            f"(expected {env_override} to exist). Ignoring the override and "
            "falling back to the installed built-in pack tree -- fix or unset "
            f"{_PACKS_ROOT_ENV} if this is unexpected.",
            UserWarning,
            stacklevel=2,
        )
    return resolve_installed_sibling(
        anchor_file=Path(__file__),
        env_override=env_override,
        sibling_relative_path=BUILT_IN_PACK_SIBLING_PATTERN,
    )


def get_packs_root_default() -> Path:
    """Return the default value for the ``${SPEC_KITTY_PACKS_ROOT}`` env token.

    The token names the **parent** of the built-in pack directory:
    ``get_built_in_pack_root()`` resolves ``.../packs/built-in``, so the
    token's default is ``.../packs`` -- one ``.parent`` hop, not the
    resolver's own return value. Using the resolver's return directly as the
    default would double-join ``/built-in`` when a downstream template
    appends it back on (e.g. ``${SPEC_KITTY_PACKS_ROOT}/built-in/...``), per
    the ``_PACKS_ROOT_ENV`` override shape documented above
    (:func:`get_built_in_pack_root`).

    This is the single kernel-floor authority for that default -- callers
    needing the ``${SPEC_KITTY_PACKS_ROOT}`` default (e.g.
    :mod:`kernel.env_expand`'s default-injection registry) resolve through
    this function rather than hand-rolling ``get_built_in_pack_root().parent``
    at each call site.

    Returns:
        Path: The parent of the built-in pack root.
    """
    return get_built_in_pack_root().parent


def get_runtime_state_root() -> Path:
    """Return the spec-kitty runtime STATE root for the current platform.

    This is a **different** root from :func:`get_kittify_home` (the
    ``.kittify`` ASSET home) -- the two are deliberately kept separate and
    this function must never collapse them. It exists so a pre-import loader
    (e.g. a future ``.kitty.env`` reader) can resolve the runtime state root
    using stdlib + ``kernel.paths`` only, without importing ``specify_cli``.

    Resolution order (``specify_cli.paths.windows_paths.get_runtime_root()``
    delegates here for its ``base``, so there is one rule):

    1. ``SPEC_KITTY_HOME`` environment variable, used verbatim (all
       platforms).
    2. Windows: ``platformdirs.user_data_dir("spec-kitty", appauthor=False,
       roaming=False)`` (non-roaming ``%LOCALAPPDATA%\\spec-kitty``), falling
       back to ``Path.home() / ".spec-kitty"`` if the platformdirs call
       raises (e.g. a constrained/simulated Windows runtime where the
       underlying ctypes/registry lookup is unavailable).
    3. POSIX: ``~/.spec-kitty``.

    This function is pure -- it performs no I/O and creates no directories.

    Returns:
        Path: Absolute path to the runtime state root.
    """
    if env_home := os.environ.get("SPEC_KITTY_HOME"):
        return Path(env_home)

    if is_windows():
        # platformdirs is the only sanctioned third-party import in kernel/.
        from platformdirs import user_data_dir  # noqa: PLC0415

        try:
            return Path(str(user_data_dir("spec-kitty", appauthor=False, roaming=False)))
        except Exception:
            # Keep a constrained/simulated Windows runtime (ctypes/registry lookup
            # unavailable) from crashing before callers can patch or inspect
            # this resolver.
            return Path.home() / RUNTIME_STATE_DIR_NAME

    return Path.home() / RUNTIME_STATE_DIR_NAME


def ensure_runtime_state_root() -> Path:
    """Create (or re-harden) the runtime STATE root at ``0o700``, returning it.

    The single side-effecting door for the runtime-state root.
    :func:`get_runtime_state_root` (and its specify_cli mirror
    ``specify_cli.paths.get_runtime_root``) stay **pure** resolvers, pinned by
    their own contracts ("resolution creates no directories"), so the actual
    ``mkdir``/``chmod`` cannot live in either. This kernel-floor door lets
    BOTH the specify_cli hardening path
    (``specify_cli.paths.windows_paths.ensure_runtime_root``, #4812/#4760) and
    the runtime prompt-namespace path
    (``runtime.next._tmp_namespace.prompt_tmp_dir``, #4721) share ONE
    hardening implementation without either importing the other -- ``runtime``
    must not import ``specify_cli`` (enforced layer direction
    ``kernel <- runtime <- specify_cli``), but both may import ``kernel``.
    Before this door the two hardened the same root with two independent
    ``mkdir(mode=0o700)+chmod(0o700)`` copies ("redundant but not divergent"),
    a DIRECTIVE_044 canonical-source gap that would drift the moment the mode
    policy changed in one and not the other.

    Idempotent and safe to call on every write: an already-existing directory
    is re-chmod'd to ``0o700`` rather than trusted at whatever mode a pre-fix
    write left it (ambient umask, typically ``0o755``).
    """
    root = get_runtime_state_root()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    return root


def get_package_asset_root() -> Path:
    """Refuse: Core no longer bundles mission assets.

    Mission core-consumes-only-01MA3P9W deleted the built-in pack this door
    resolved (FR-001/FR-002). WP02 retired its execution-path callers (the
    runtime migrate now reports that it has no package target). It stays as a
    named refusal for the callers handed on, and is deleted with the last of them:

    - ``specify_cli.runtime.agent_commands`` (command delivery): WP03, which
      owns where command templates come from once the pack is gone;
    - the two rc8 migrations ``m_4_0_0rc8_retire_stale_mission_template_forks``
      and ``m_4_0_0rc8_repair_historical_sweep_overrides``: WP04, which retires
      or consolidates the shipped migrations (never edited in place).

    Raises:
        PackageAssetRootRetiredError: always.
    """
    raise PackageAssetRootRetiredError(_MISSION_ASSETS_RETIRED_MSG)


def render_runtime_path(path: Path, *, for_user: bool = True) -> str:
    """Render a runtime-state path for user-facing output.

    - On Windows: returns the real absolute path string (no tilde substitution).
    - On POSIX: if ``for_user=True`` and ``path`` is under ``$HOME``, returns
      ``~/<relpath>`` form; otherwise returns the absolute path.

    This helper exists in ``kernel`` so that every layer can render runtime
    paths without reintroducing POSIX-tilde literals in user-facing output
    on Windows (SC-002 of the Windows Compatibility Hardening mission).
    Mirrors :func:`specify_cli.paths.render_runtime_path` with identical
    semantics; kept here to preserve the kernel<-charter<-specify_cli
    dependency direction.
    """
    abs_path = Path(path).resolve(strict=False)
    if not for_user:
        return str(abs_path)
    if is_windows():
        return str(abs_path)
    try:
        home = Path.home().resolve(strict=False)
        rel = abs_path.relative_to(home)
        return "~/" + to_posix(rel)
    except ValueError:
        return str(abs_path)


def to_posix(path: Path | str) -> str:
    """Normalize a path (or path-like string) to a forward-slashed string.

    The single separator-normalization seam. For a ``PurePath`` it returns
    ``.as_posix()``; for a ``str`` (git stdout, a glob pattern, user input) it
    swaps ``\\`` for ``/``. Git object/pathspec syntax and cross-platform path
    comparison require forward slashes (#2836); scattering
    ``str(x).replace(...)`` across the tree re-invited the exact per-site Windows
    drift #2836 fixed, so every such normalization routes here. Only the
    separator is touched — surrounding concerns (``.strip()``, ``.rstrip("/")``,
    splitting) stay at the call site.
    """
    if isinstance(path, PurePath):
        return path.as_posix()
    return path.replace("\\", "/")


def posix_tree_path(parts: tuple[str, ...]) -> str:
    """Join path ``parts`` into a git tree path (always forward-slashed).

    Git's ``HEAD:<path>`` object syntax and ``ls-files`` pathspec require
    forward slashes. Rendering with ``str(Path(*parts))`` uses ``os.sep`` — a
    backslash on Windows — which git rejects, making committed specs misreport
    as uncommitted (#2836). ``PurePosixPath`` renders with ``/`` on every host,
    closing the defect by construction: the string is built from the
    separator-agnostic ``parts`` tuple, never re-parsed through a host-native
    ``Path``.

    This lives in ``kernel`` as the single behaviour-agnostic tree-path seam so
    consumers in different layers (``specify_cli.missions._substantive`` and
    ``cli.commands.agent.mission_finalize``) render tree paths identically
    without importing from one another. It is the seam the #2836 regression is
    witnessed against: because the bug is a POSIX/Windows *rendering* difference
    it cannot be caught by a black-box input test on POSIX, so the guard
    substitutes ``PureWindowsPath`` for the module ``Path`` symbol to prove a
    reverted ``str(Path(*parts))`` form would reintroduce backslashes.
    """
    return PurePosixPath(*parts).as_posix() if parts else ""


def repo_tree_path(file_path: Path, repo_root: Path) -> tuple[Path, str]:
    """Return ``(git_cwd, tree_path)`` for a repo file; tree path forward-slashed.

    ``git_cwd`` is the linked-worktree root when ``file_path`` lives under
    ``.worktrees/<name>/`` — branch tree paths start at that worktree root, so a
    file at ``.worktrees/<name>/kitty-specs/<slug>/spec.md`` is addressed as
    ``kitty-specs/<slug>/spec.md`` — else the primary repo root. The tree path is
    always forward-slashed via :func:`posix_tree_path` (#2836).

    Canonical worktree-aware tree-path seam: both the committedness check
    (``specify_cli.missions._substantive._git_commit_check_context``) and
    finalize's branch-artifact reporting
    (``cli.commands.agent.mission_finalize._branch_tree_relative_path``) route
    through here, so the worktree-strip logic lives in exactly one place. Raises
    ``ValueError`` when ``file_path`` is not under ``repo_root``.
    """
    repo_abs = repo_root.resolve()
    rel = file_path.resolve().relative_to(repo_abs)
    parts = rel.parts
    if len(parts) > 2 and parts[0] == ".worktrees":
        worktree_root = repo_abs / parts[0] / parts[1]
        if worktree_root.is_dir():
            return worktree_root, posix_tree_path(parts[2:])
    return repo_abs, posix_tree_path(parts)


__all__ = [
    "BUILT_IN_PACK_SIBLING_PATTERN",
    "CHARTER_MD",
    "CHARTER_YAML",
    "PackageAssetRootRetiredError",
    "MISSION_ASSETS_SIBLING_PATTERN",
    "get_built_in_pack_root",
    "get_kittify_home",
    "get_package_asset_root",
    "get_runtime_state_root",
    "is_windows",
    "render_runtime_path",
    "repo_tree_path",
    "to_posix",
]
# ``get_packs_root_default`` is intentionally NOT exported: its only caller is
# in-package (``kernel.env_expand``'s default-injection registry), which imports
# it by module path (demoted, never deleted -- dead-port-disposition-01M1TZVN,
# FR-014).
# ``posix_tree_path`` is intentionally NOT exported: it is the internal
# forward-slash-join primitive behind ``repo_tree_path`` (the public seam other
# layers consume). It stays a module-level function so the #2836 regression
# witness can substitute ``Path`` and call it directly, but it is not part of the
# public API — keeping it out of ``__all__`` satisfies the dead-symbol gate.
