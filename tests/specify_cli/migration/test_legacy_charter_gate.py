"""The CLI-root ``LEGACY_CHARTER_STATE`` gate (FR-011, #3732, T072).

Unit tests drive :mod:`specify_cli.migration.legacy_charter_gate` directly; the
CLI tests invoke the real ``spec-kitty`` app in-process on small projects, one
per finding kind, and check the exemptions on the same legacy project.
"""

from __future__ import annotations

import ast
import contextlib
import json
import os
import statistics
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import click
import pytest
from typer.testing import CliRunner, Result

from specify_cli.migration import legacy_charter_gate as gate
from specify_cli.migration.legacy_charter_gate import (
    EXEMPT_COMMANDS,
    LEGACY_CHARTER_STATE,
    check_legacy_charter_layout,
    current_checkout_root,
    find_checkout_root,
    first_legacy_finding,
    legacy_charter_body,
    render_legacy_charter_message,
    usage_errors_first,
)
from tests.acceptance.charter_pack_cutover.legacy_fixtures import stamp_metadata

pytestmark = [pytest.mark.unit]

RUNBOOK = "docs/migrations/charter-pack-cutover.md"
WORKTREE_WORDS = ("merge the target into this lane", "do not rebase")

#: One project per finding kind the predicate reports: (relative path, text).
LEGACY_LAYOUTS: dict[str, tuple[str, str]] = {
    "legacy_project_root": (".kittify/doctrine/directive/x.directive.yaml", "id: X\n"),
    "legacy_governance_file": (".kittify/charter/governance.yaml", "doctrine:\n  selected_directives: [X]\n"),
    "legacy_org_packs_key": (".kittify/config.yaml", "doctrine:\n  org:\n    packs:\n    - name: acme\n      local_path: packs/acme\n"),
    "legacy_organisation_packs_key": (".kittify/config.yaml", "organisation_packs:\n- name: acme\n  path: packs/acme\n"),
    "legacy_governance_selection_key": (".kittify/config.yaml", "governance:\n  doctrine:\n    selected_directives: [X]\n"),
    "legacy_tracker_ownership_key": (".kittify/config.yaml", "tracker:\n  provider: beads\n  doctrine:\n    mode: external_authoritative\n"),
}


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _project(root: Path, *, layout: str | None = None, config: str = "vcs:\n  type: git\n") -> Path:
    """A stamped project; *layout* names a :data:`LEGACY_LAYOUTS` entry to plant."""
    _write(root / ".kittify" / "config.yaml", config)
    stamp_metadata(root)
    if layout is not None:
        rel, text = LEGACY_LAYOUTS[layout]
        target = root / rel
        if target.name == "config.yaml":
            text = config + text
        _write(target, text)
    return root


def _run(args: list[str], cwd: Path) -> Result:
    from specify_cli import app

    with contextlib.chdir(cwd):
        return CliRunner().invoke(app, args, catch_exceptions=True)


def _refused(result: Result) -> bool:
    return LEGACY_CHARTER_STATE in result.output


# --------------------------------------------------------------------------- #
# Message
# --------------------------------------------------------------------------- #


def test_message_names_the_code_the_finding_the_remedy_and_the_runbook() -> None:
    text = render_legacy_charter_message("legacy_project_root", in_checkout=False)

    assert text.startswith(f"Error ({LEGACY_CHARTER_STATE}): This project uses the retired doctrine layout (legacy_project_root).")
    assert "Run `spec-kitty upgrade` to migrate it." in text
    assert text.endswith(f"See {RUNBOOK}.")
    assert not any(word in text for word in WORKTREE_WORDS)


def test_message_adds_the_worktree_sentence_for_a_checkout_finding() -> None:
    text = render_legacy_charter_message("legacy_project_root", in_checkout=True)

    assert all(word in text for word in WORKTREE_WORDS)
    assert "upgrade the\nrepository root" in text


# --------------------------------------------------------------------------- #
# Checkout root
# --------------------------------------------------------------------------- #


def test_find_checkout_root_finds_a_git_directory(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)

    assert find_checkout_root(nested) == tmp_path


def test_find_checkout_root_finds_a_worktree_git_file(tmp_path: Path) -> None:
    _write(tmp_path / "lane" / ".git", "gitdir: /elsewhere\n")

    assert find_checkout_root(tmp_path / "lane") == tmp_path / "lane"


def test_find_checkout_root_outside_git_is_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate.os.path, "lexists", lambda _path: False)

    assert find_checkout_root(tmp_path) is None


def test_current_checkout_root_of_an_unreadable_cwd_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def _gone() -> Path:
        raise FileNotFoundError("cwd removed")

    monkeypatch.setattr(gate.Path, "cwd", staticmethod(_gone))

    assert current_checkout_root() is None


def test_current_checkout_root_reads_the_cwd(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    with contextlib.chdir(tmp_path):
        assert current_checkout_root() == tmp_path


# --------------------------------------------------------------------------- #
# First finding
# --------------------------------------------------------------------------- #


def test_clean_project_has_no_finding(tmp_path: Path) -> None:
    assert first_legacy_finding(_project(tmp_path), tmp_path) is None


@pytest.mark.parametrize("layout", sorted(LEGACY_LAYOUTS))
def test_every_finding_kind_is_found_in_the_project(tmp_path: Path, layout: str) -> None:
    assert first_legacy_finding(_project(tmp_path, layout=layout), None) == (layout, False)


def test_a_finding_in_a_different_checkout_is_marked_as_such(tmp_path: Path) -> None:
    project = _project(tmp_path / "root")
    lane = _project(tmp_path / "lane", layout="legacy_project_root")

    assert first_legacy_finding(project, lane) == ("legacy_project_root", True)


def test_the_checkout_is_not_checked_twice_when_it_is_the_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path)
    calls: list[Path] = []
    monkeypatch.setattr(gate, "detect_legacy_charter_layout", lambda root: calls.append(root) or ())

    assert first_legacy_finding(project, project) is None
    assert calls == [project]


def test_roots_without_a_kittify_directory_are_not_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Path] = []
    monkeypatch.setattr(gate, "detect_legacy_charter_layout", lambda root: calls.append(root) or ("x",))
    (tmp_path / "lane").mkdir()
    _write(tmp_path / "file-kittify" / ".kittify", "a file, not a directory\n")

    assert first_legacy_finding(tmp_path, tmp_path / "lane") is None
    assert first_legacy_finding(tmp_path / "file-kittify", None) is None
    assert calls == []


def test_unresolvable_roots_compare_by_path(tmp_path: Path) -> None:
    missing = tmp_path / "missing"

    assert gate._same_directory(missing, missing)
    assert not gate._same_directory(missing, tmp_path / "other")


# --------------------------------------------------------------------------- #
# The check
# --------------------------------------------------------------------------- #


def _check(
    project: Path,
    *,
    sub: str | None = "charter",
    argv: tuple[str, ...] = ("charter", "list"),
    hook: Callable[[], None] | None = None,
    json_mode: bool = False,
) -> None:
    check_legacy_charter_layout(project, None, invoked_subcommand=sub, argv=argv, before_refusal=hook, json_mode=json_mode)


def test_refusal_exits_1_and_writes_the_message_to_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _project(tmp_path, layout="legacy_org_packs_key")
    hook_calls: list[str] = []

    with pytest.raises(SystemExit) as caught:
        _check(project, hook=lambda: hook_calls.append("probed"))

    assert caught.value.code == 1
    err = capsys.readouterr().err
    assert f"({LEGACY_CHARTER_STATE})" in err and "(legacy_org_packs_key)" in err and RUNBOOK in err
    assert hook_calls == ["probed"]


def test_clean_project_passes_without_running_the_hook(tmp_path: Path) -> None:
    hook_calls: list[str] = []

    _check(_project(tmp_path), hook=lambda: hook_calls.append("probed"))

    assert hook_calls == []


@pytest.mark.parametrize(
    ("sub", "argv"),
    [
        *((name, (name,)) for name in sorted(EXEMPT_COMMANDS)),
        ("merge-driver-meta", ("merge-driver-meta", "b", "o", "t")),
        ("live-work", ("live-work", "hook", "claude")),
        ("charter", ("charter", "list", "--help")),
        ("charter", ("charter", "-h")),
        (None, ("--version",)),
        (None, ("-v",)),
    ],
)
def test_exempt_invocations_pass_on_a_legacy_project(tmp_path: Path, sub: str | None, argv: tuple[str, ...]) -> None:
    _check(_project(tmp_path, layout="legacy_project_root"), sub=sub, argv=argv)


@pytest.mark.parametrize("argv", [("live-work", "matrix"), ("live-work", "install", "claude"), ("live-work",)], ids=["matrix", "install", "bare"])
def test_only_the_live_work_hook_is_exempt(tmp_path: Path, argv: tuple[str, ...]) -> None:
    """AR-S3 exempts the hook entry point, not the whole ``live-work`` group."""
    with pytest.raises(SystemExit):
        _check(_project(tmp_path, layout="legacy_project_root"), sub="live-work", argv=argv)


def test_a_late_version_flag_is_not_an_exemption(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _check(_project(tmp_path, layout="legacy_project_root"), argv=("charter", "list", "-v"))


# --------------------------------------------------------------------------- #
# --json refusal: gate units (#6232)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("in_checkout", [False, True])
def test_body_has_no_prefix_and_the_message_is_prefix_plus_body(in_checkout: bool) -> None:
    body = legacy_charter_body("legacy_project_root", in_checkout=in_checkout)

    assert not body.startswith("Error (")
    assert render_legacy_charter_message("legacy_project_root", in_checkout=in_checkout) == f"Error ({LEGACY_CHARTER_STATE}): " + body


def test_json_refusal_writes_one_object_to_stdout_and_nothing_to_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = _project(tmp_path, layout="legacy_org_packs_key")
    hook_calls: list[str] = []

    with pytest.raises(SystemExit) as caught:
        _check(project, hook=lambda: hook_calls.append("probed"), json_mode=True)

    assert caught.value.code == 1
    captured = capsys.readouterr()
    expected_message = legacy_charter_body("legacy_org_packs_key", in_checkout=False)
    assert json.loads(captured.out) == {"ok": False, "error": {"code": LEGACY_CHARTER_STATE, "message": expected_message}}
    assert captured.err == ""
    assert hook_calls == ["probed"]


def test_json_refusal_of_a_checkout_finding_carries_the_worktree_sentence(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean = _project(tmp_path / "root")
    legacy = _project(tmp_path / "lane", layout="legacy_project_root")

    with pytest.raises(SystemExit) as caught:
        check_legacy_charter_layout(clean, legacy, invoked_subcommand="charter", argv=("charter", "list", "--json"), json_mode=True)

    assert caught.value.code == 1
    message = json.loads(capsys.readouterr().out)["error"]["message"]
    assert all(word in message for word in WORKTREE_WORDS)


def test_json_mode_does_not_change_exemptions_or_clean_projects(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    hook_calls: list[str] = []
    legacy = _project(tmp_path / "legacy", layout="legacy_project_root")

    _check(legacy, sub="upgrade", argv=("upgrade", "--agent-check", "--json"), hook=lambda: hook_calls.append("probed"), json_mode=True)
    _check(_project(tmp_path / "clean"), hook=lambda: hook_calls.append("probed"), json_mode=True)

    assert hook_calls == []
    assert capsys.readouterr() == ("", "")


# --------------------------------------------------------------------------- #
# Usage errors first
# --------------------------------------------------------------------------- #


@click.group()
@click.option("--root-flag", is_flag=True)
def _probe_cli(root_flag: bool) -> None:
    """A tiny CLI for the usage probe."""


@_probe_cli.group()
def tracker() -> None:
    """A nested group."""


@tracker.command()
@click.argument("wp_id")
@click.option("--json", "as_json", is_flag=True)
def status(wp_id: str, as_json: bool) -> None:
    """A leaf with a required argument."""


def _probe(args: list[str]) -> Callable[[], None]:
    return usage_errors_first(click.Context(_probe_cli, info_name="spec-kitty"), args)


def test_an_unknown_leaf_option_raises_the_usage_error() -> None:
    with pytest.raises(click.UsageError, match="--doctrine-mode"):  # noqa: TID251 — test names the click universe of the command it built itself, or deliberately the standalone-click spelling
        _probe(["tracker", "status", "WP01", "--doctrine-mode", "x"])()


def test_an_unknown_group_option_raises_the_usage_error() -> None:
    with pytest.raises(click.UsageError, match="--nope"):  # noqa: TID251 — test names the click universe of the command it built itself, or deliberately the standalone-click spelling
        _probe(["tracker", "--nope", "status"])()


@pytest.mark.parametrize(
    "args",
    [["tracker", "status", "WP01", "--json"], ["--root-flag", "tracker", "status"], ["tracker", "no-such-command"], ["tracker"], ["no-such-group", "x"]],
    ids=["valid", "missing-argument", "unknown-subcommand", "bare-group", "unknown-top-level"],
)
def test_other_invocations_leave_the_refusal_to_proceed(args: list[str]) -> None:
    _probe(args)()


def test_a_failing_probe_leaves_the_refusal_to_proceed() -> None:
    usage_errors_first(object(), ["tracker"])()


def test_a_non_usage_error_from_resolution_propagates_to_the_probe_guard() -> None:
    class _Broken:
        def resolve_command(self, _ctx: object, _args: list[str]) -> None:
            raise RuntimeError("broken group")

    with pytest.raises(RuntimeError, match="broken group"):
        gate._resolve(_Broken(), None, ["x"])


# --------------------------------------------------------------------------- #
# The real CLI root
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("layout", sorted(LEGACY_LAYOUTS))
def test_cli_refuses_every_finding_kind(tmp_path: Path, layout: str) -> None:
    result = _run(["charter", "list"], _project(tmp_path, layout=layout))

    assert result.exit_code == 1, result.output
    assert _refused(result) and f"({layout})" in result.output and RUNBOOK in result.output
    assert "spec-kitty upgrade" in result.output


@pytest.mark.parametrize(
    "args",
    [["--help"], ["--version"], ["init", "--help"], ["charter", "list", "--help"], ["merge-driver-meta", "--help"], ["session-stop"], ["session-start"]],
    ids=["help", "version", "init-help", "leaf-help", "merge-driver-help", "session-stop", "session-start"],
)
def test_cli_exempt_invocations_are_not_refused(tmp_path: Path, args: list[str]) -> None:
    result = _run(args, _project(tmp_path, layout="legacy_project_root"))

    assert not _refused(result), result.output
    assert result.exit_code == 0, result.output


def test_cli_merge_driver_runs_on_a_legacy_project(tmp_path: Path) -> None:
    """Git runs a merge driver inside the checkout being merged; it is never refused."""
    project = _project(tmp_path / "p", layout="legacy_project_root")
    blobs = {name: _write(tmp_path / name, json.dumps({"mission_slug": "m", "field": name}) + "\n") for name in ("base", "ours", "theirs")}

    result = _run(["merge-driver-meta", str(blobs["base"]), str(blobs["ours"]), str(blobs["theirs"])], project)

    assert not _refused(result), result.output


def test_cli_commit_guard_hook_is_not_refused(tmp_path: Path) -> None:
    result = _run(["commit-guard-hook"], _project(tmp_path, layout="legacy_project_root"))

    assert not _refused(result), result.output


def test_cli_unknown_option_on_a_legacy_project_is_a_usage_error(tmp_path: Path) -> None:
    result = _run(["tracker", "status", "--doctrine-mode", "x"], _project(tmp_path, layout="legacy_tracker_ownership_key"))

    assert result.exit_code == 2, result.output
    assert not _refused(result)


def test_cli_passes_a_migrated_project(tmp_path: Path) -> None:
    result = _run(["charter", "list", "--json"], _project(tmp_path))

    assert not _refused(result), result.output


def test_cli_passes_a_config_with_the_word_only_in_a_comment(tmp_path: Path) -> None:
    project = _project(tmp_path, config="# migrated from the doctrine layout\nvcs:\n  type: git\n")

    assert not _refused(_run(["charter", "list"], project))


def test_cli_outside_a_project_is_a_no_op(tmp_path: Path) -> None:
    result = _run(["charter", "list"], tmp_path)

    assert not _refused(result), result.output


def test_cli_refuses_a_stale_lane_worktree_of_a_migrated_root(tmp_path: Path) -> None:
    root = _project(tmp_path / "root")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    lane = tmp_path / "lane"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "lane", str(lane)], cwd=root, check=True)
    _write(lane / ".kittify" / "doctrine" / "directive" / "x.directive.yaml", "id: X\n")

    assert not _refused(_run(["charter", "list"], root))
    stale = _run(["charter", "list"], lane)

    assert stale.exit_code == 1, stale.output
    assert all(word in stale.output for word in WORKTREE_WORDS)


def test_cli_refuses_migrate_too(tmp_path: Path) -> None:
    """``migrate`` defers the root bootstrap, not the legacy gate."""
    result = _run(["migrate"], _project(tmp_path, layout="legacy_project_root"))

    assert result.exit_code == 1, result.output
    assert _refused(result)


@pytest.mark.parametrize("invoking_checkout", ["primary", "owned"])
def test_cli_creates_in_migrated_owned_checkout_when_primary_is_legacy(tmp_path: Path, invoking_checkout: str) -> None:
    root = _project(tmp_path / "primary", config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "t"],
        ["config", "user.email", "t@t"],
        ["add", "-A"],
        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"],
    ):
        subprocess.run(["git", *args], cwd=root, check=True)
    owned = tmp_path / "owned"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "owned", str(owned)], cwd=root, check=True)
    _write(root / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")

    result = _run(
        [
            "agent",
            "mission",
            "create",
            "owned-startup-proof",
            "--owned-checkout",
            str(owned),
            "--mission-type",
            "software-dev",
            "--friendly-name",
            "Owned startup proof",
            "--purpose-tldr",
            "Preserve owned admission",
            "--purpose-context",
            "An upgraded linked checkout owns its project safety gates.",
            "--branch-strategy",
            "already-confirmed",
            "--json",
        ],
        root if invoking_checkout == "primary" else owned,
    )

    assert not _refused(result), result.output
    assert result.exit_code == 0, result.output
    assert list((owned / "kitty-specs").glob("owned-startup-proof-*/meta.json"))
    assert not (root / "kitty-specs").exists()
    assert _refused(_run(["charter", "list", "--json"], root))


@pytest.mark.parametrize("claim_kind", ["primary", "foreign", "missing", "legacy"])
def test_cli_owned_flag_never_bypasses_invalid_or_legacy_claim(tmp_path: Path, claim_kind: str) -> None:
    root = _project(tmp_path / "primary", config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    claimed = root
    if claim_kind == "foreign":
        claimed = _project(tmp_path / "foreign")
        subprocess.run(["git", "init", "-q"], cwd=claimed, check=True)
    elif claim_kind == "missing":
        claimed = tmp_path / "missing"
    elif claim_kind == "legacy":
        claimed = tmp_path / "owned"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "owned", str(claimed)], cwd=root, check=True)
        _write(claimed / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")
    _write(root / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")
    result = _run(
        [
            "agent",
            "mission",
            "create",
            "must-not-create",
            "--owned-checkout",
            str(claimed),
            "--mission-type",
            "software-dev",
            "--friendly-name",
            "Refusal control",
            "--purpose-tldr",
            "Must refuse",
            "--purpose-context",
            "Invalid claims confer no startup authority.",
            "--branch-strategy",
            "already-confirmed",
            "--json",
        ],
        root,
    )

    assert result.exit_code != 0, result.output
    assert _refused(result), result.output
    assert not (root / "kitty-specs").exists()
    assert not (claimed / "kitty-specs").exists()


# #8152: a recorded schema above the supported range is too new (5), as ``upgrade`` itself
# refuses it; metadata that is not valid YAML is corrupt (6), not a migration ``upgrade``
# could perform.
@pytest.mark.parametrize("metadata_kind, expected_exit", [("too-new", 5), ("out-of-range", 5), ("malformed", 6)])
def test_cli_owned_checkout_keeps_its_schema_gate(tmp_path: Path, metadata_kind: str, expected_exit: int) -> None:
    from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA
    from specify_cli.upgrade.runner import MigrationRunner

    root = _project(tmp_path / "primary", config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    owned = tmp_path / "owned"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "owned", str(owned)], cwd=root, check=True)
    _write(root / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")
    if metadata_kind == "too-new":
        MigrationRunner._stamp_schema_version(owned / ".kittify", MAX_SUPPORTED_SCHEMA + 1)
    elif metadata_kind == "out-of-range":
        MigrationRunner._stamp_schema_version(owned / ".kittify", 1001)
    else:
        _write(owned / ".kittify/metadata.yaml", "[malformed yaml\n")

    result = _run(
        [
            "agent",
            "mission",
            "create",
            "must-not-create",
            "--owned-checkout",
            str(owned),
            "--mission-type",
            "software-dev",
            "--friendly-name",
            "Schema refusal",
            "--purpose-tldr",
            "Keep the schema gate",
            "--purpose-context",
            "Selected metadata is still validated.",
            "--branch-strategy",
            "already-confirmed",
            "--json",
        ],
        root,
    )

    assert result.exit_code == expected_exit, result.output
    assert not _refused(result), "The selected schema refusal must precede the unrelated primary legacy finding."
    assert not (owned / "kitty-specs").exists()
    assert not (root / "kitty-specs").exists()


@pytest.mark.parametrize("command_kind", ["positional", "unsupported"])
def test_cli_raw_owned_text_grants_no_startup_authority(tmp_path: Path, command_kind: str) -> None:
    root = _project(tmp_path / "primary", config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    owned = tmp_path / "owned"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "owned", str(owned)], cwd=root, check=True)
    _write(root / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")
    args = ["dispatch", "--", f"--owned-checkout={owned}"] if command_kind == "positional" else ["charter", "list", "--owned-checkout", str(owned)]

    result = _run(args, root)

    assert result.exit_code == (1 if command_kind == "positional" else 2), result.output
    assert _refused(result) == (command_kind == "positional"), result.output
    assert not (owned / "kitty-ops").exists()
    assert not (root / "kitty-ops").exists()


@pytest.fixture
def fresh_owned_startup_topology() -> Iterator[None]:
    from kernel.git_topology import clear_caches

    clear_caches()
    try:
        yield
    finally:
        clear_caches()


@pytest.mark.parametrize("first_fails", [False, True])
def test_cli_startup_claim_is_not_reused_by_later_commands(tmp_path: Path, first_fails: bool, fresh_owned_startup_topology: None) -> None:
    from kernel.git_topology import clear_caches
    from mission_runtime import ActionContextError
    from specify_cli.core.owned_mission import resolve_owned_create_root

    root = _project(tmp_path / "primary", config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "t"],
        ["config", "user.email", "t@t"],
        ["add", "-A"],
        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"],
    ):
        subprocess.run(["git", *args], cwd=root, check=True)
    owned = tmp_path / "owned"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "owned", str(owned)], cwd=root, check=True)
    _write(root / ".kittify/doctrine/directive/legacy.directive.yaml", "id: legacy\n")
    if first_fails:
        from specify_cli.upgrade.runner import MigrationRunner

        MigrationRunner._stamp_schema_version(owned / ".kittify", 1001)
    args = [
        "agent",
        "mission",
        "create",
        "scoped-claim",
        "--owned-checkout",
        str(owned),
        "--mission-type",
        "software-dev",
        "--friendly-name",
        "Scoped claim",
        "--purpose-tldr",
        "Bound ownership to a command",
        "--purpose-context",
        "Later commands must freshly validate the selected checkout.",
        "--branch-strategy",
        "already-confirmed",
        "--json",
    ]
    first = _run(args, root)
    assert not _refused(first), first.output
    assert (first.exit_code != 0) == first_fails, first.output

    subprocess.run(["git", "worktree", "remove", "--force", str(owned)], cwd=root, check=True)
    _project(owned, config="vcs:\n  type: git\nmission_type_activations: [software-dev]\n")
    subprocess.run(["git", "init", "-q"], cwd=owned, check=True)
    # A new CLI process has fresh topology caches; keep this in-process runner
    # faithful to that boundary while checking the command-scoped claim expires.
    clear_caches()
    with pytest.raises(ActionContextError):
        resolve_owned_create_root(root, owned)
    second = _run(args, root)
    assert _refused(second), second.output
    assert not (owned / "kitty-specs").exists()


# --------------------------------------------------------------------------- #
# --json refusal (#6232)
# --------------------------------------------------------------------------- #

JSON_COMMANDS = [
    ["doctor", "tool-surfaces", "--json"],
    ["doctor", "skills", "--json"],
    ["doctor", "state-roots", "--json"],
    ["charter", "status", "--json"],
    ["context", "info", "--json"],
]
_REFUSAL_PREFIX = f"Error ({LEGACY_CHARTER_STATE}): "


def _lane_of_a_migrated_root(tmp_path: Path) -> Path:
    """A lane worktree that carries the retired layout while its root is migrated."""
    root = _project(tmp_path / "root")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    lane = tmp_path / "lane"
    subprocess.run(["git", "worktree", "add", "-q", "-b", "lane", str(lane)], cwd=root, check=True)
    _write(lane / ".kittify" / "doctrine" / "directive" / "x.directive.yaml", "id: X\n")
    return lane


@pytest.mark.parametrize("args", JSON_COMMANDS, ids=lambda a: " ".join(a[:-1]))
def test_cli_json_refusal_is_one_json_object_on_stdout(tmp_path: Path, args: list[str]) -> None:
    """#6232: RED on f0e17e47e: stdout is empty, the prose is on stderr."""
    result = _run(args, _project(tmp_path, layout="legacy_project_root"))

    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert payload == {"ok": False, "error": {"code": LEGACY_CHARTER_STATE, "message": payload["error"]["message"]}}
    assert "(legacy_project_root)" in payload["error"]["message"]
    assert result.stderr == ""


def test_cli_text_refusal_is_the_json_message_with_the_prefix(tmp_path: Path) -> None:
    """FR-003/FR-004: the prose is the prefix plus the JSON message; text mode stays on stderr."""
    project = _project(tmp_path, layout="legacy_project_root")
    as_json = _run(["charter", "status", "--json"], project)
    as_text = _run(["charter", "status"], project)

    message = json.loads(as_json.stdout)["error"]["message"]
    assert as_text.exit_code == 1 and as_json.exit_code == 1
    assert as_text.stdout == ""
    assert as_text.stderr == _REFUSAL_PREFIX + message + "\n"


def test_cli_json_refusal_message_is_actionable_and_unprefixed(tmp_path: Path) -> None:
    result = _run(["charter", "status", "--json"], _project(tmp_path, layout="legacy_project_root"))

    message = json.loads(result.stdout)["error"]["message"]
    assert "Run `spec-kitty upgrade` to migrate it." in message
    assert message.endswith(f"See {RUNBOOK}.")
    assert not message.startswith("Error (")


def test_cli_json_refusal_in_a_stale_lane_worktree_carries_the_worktree_sentence(tmp_path: Path) -> None:
    result = _run(["charter", "status", "--json"], _lane_of_a_migrated_root(tmp_path))

    assert result.exit_code == 1, result.output
    message = json.loads(result.stdout)["error"]["message"]
    assert all(word in message for word in WORKTREE_WORDS)
    assert "upgrade the\nrepository root" in message
    assert result.stderr == ""


@pytest.mark.parametrize(
    "args",
    [
        ["agent", "tasks", "status", "--mission", "--json"],
        ["charter", "status", "--", "--json"],
    ],
    ids=["option-value", "after-double-dash"],
)
def test_cli_json_as_a_value_or_after_double_dash_is_text_mode(tmp_path: Path, args: list[str]) -> None:
    """FR-005: only ``--json`` as a flag selects the JSON form."""
    result = _run(args, _project(tmp_path, layout="legacy_project_root"))

    assert result.exit_code == 1, result.output
    assert result.stdout == ""
    assert result.stderr.startswith(_REFUSAL_PREFIX)


def test_cli_unknown_option_under_json_is_still_a_usage_error_first(tmp_path: Path) -> None:
    """FR-006: the usage-error-first ordering is kept."""
    result = _run(["charter", "status", "--json", "--doctrine-mode", "x"], _project(tmp_path, layout="legacy_project_root"))

    assert result.exit_code == 2, result.output
    assert LEGACY_CHARTER_STATE not in result.stdout


def test_cli_json_command_on_a_migrated_project_is_not_refused(tmp_path: Path) -> None:
    """SC-004: a migrated project is untouched."""
    result = _run(["charter", "status", "--json"], _project(tmp_path))

    assert LEGACY_CHARTER_STATE not in result.stdout + result.stderr
    assert isinstance(json.loads(result.stdout), dict), result.output


def test_cli_migrate_json_refusal_is_one_json_object_on_stdout(tmp_path: Path) -> None:
    """FR-007: the deferred-bootstrap ``migrate`` path honors ``--json`` too."""
    result = _run(["migrate", "backfill-identity", "--json"], _project(tmp_path, layout="legacy_project_root"))

    assert result.exit_code == 1, result.output
    assert json.loads(result.stdout)["error"]["code"] == LEGACY_CHARTER_STATE
    assert result.stderr == ""


def test_cli_json_refusal_merged_stream_parses_as_one_object(tmp_path: Path) -> None:
    """SC-003: ``result.output`` is the merged stream; the only deliberate use of it."""
    result = _run(["charter", "status", "--json"], _project(tmp_path, layout="legacy_project_root"))

    assert json.loads(result.output)["error"]["code"] == LEGACY_CHARTER_STATE


# --------------------------------------------------------------------------- #
# Layering and cost
# --------------------------------------------------------------------------- #


def test_gate_module_imports_nothing_from_charter() -> None:
    tree = ast.parse(Path(gate.__file__).read_text(encoding="utf-8"))
    modules = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}

    assert not {m for m in modules if m == "charter" or m.startswith("charter.")}, modules


def test_gate_parses_no_yaml_on_a_clean_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import yaml

    project = _project(tmp_path)

    def _no_parse(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("YAML parsed on the common path")

    monkeypatch.setattr(yaml, "safe_load", _no_parse)
    _check(project)


def test_gate_latency_on_a_clean_project(tmp_path: Path) -> None:
    """Evidence, not a budget: the gate's own time on a clean project (median of 5)."""
    project = _project(tmp_path)
    (tmp_path / ".git").mkdir()
    samples = []
    for _ in range(5):
        started = time.perf_counter()
        _check(project)
        samples.append(time.perf_counter() - started)

    median_ms = statistics.median(samples) * 1000
    print(f"legacy charter gate, clean project: median {median_ms:.3f} ms over 5 runs ({os.name})")
    assert median_ms >= 0


def _gate_tree() -> ast.Module:
    return ast.parse(Path(gate.__file__).read_text(encoding="utf-8"))


def _import_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.ImportFrom):
        if node.level:
            # Resolve a relative import against the gate's package so ``from .. import x`` counts too.
            package = gate.__name__.rsplit(".", node.level)[0]
            return [f"{package}.{node.module}" if node.module else package]
        return [node.module or ""]
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return []


def test_gate_module_never_imports_the_cli_root() -> None:
    """C-001: the migration layer must not import the CLI root package (exact name)."""
    names = {name for node in ast.walk(_gate_tree()) for name in _import_names(node)}

    assert "specify_cli" not in names, names


def test_output_layer_imports_live_only_in_the_refusal_path() -> None:
    """NFR-002, by AST: a ``sys.modules`` probe is vacuous (the package root already loads the console)."""
    tree = _gate_tree()

    def is_cli(name: str) -> bool:
        return name == "specify_cli.cli" or name.startswith("specify_cli.cli.")

    assert not [name for node in tree.body for name in _import_names(node) if is_cli(name)]

    refusal = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_emit_refusal")
    inside = {id(n) for n in ast.walk(refusal)}
    outside = [name for node in ast.walk(tree) if id(node) not in inside for name in _import_names(node) if is_cli(name)]
    assert not outside
    assert {name for node in ast.walk(refusal) for name in _import_names(node)} >= {"specify_cli.cli.console", "specify_cli.cli.json_contract"}
