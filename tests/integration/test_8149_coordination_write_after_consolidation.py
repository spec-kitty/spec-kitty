"""#8149: a coordination-partition write after consolidation closed lands where the content lives.

A ``lanes_with_coord`` Mission consolidates into a feature branch (``feat/x``), and ``feat/x`` then
merges into ``main`` by pull request and is kept. Before the fix, "the Target Ref still exists"
stood in for "not yet published", so the Mission stayed CONSOLIDATED (E1) forever and an
``acceptance-verdict`` routed to the coordination branch:

* coordination branch retained: committed there, ``success`` / exit 0, nothing on ``main``;
* coordination branch torn down: routed to ``feat/x`` and refused (``main`` checked out), the
  matrix left modified.

Both cases, through the real CLI in an isolated HOME. The positive control in the retained case
records a verdict between the landing and the pull request merge: it lands on ``feat/x`` (the
consolidated surface while the Mission is not yet published), never on the coordination branch.
No case recreates a deleted branch, and the coordination branch never moves after consolidation.
The same seam carries #4169's ``mission close --discard`` flatten commit, checked once here.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.integration.test_6715_consolidate_lane_evidence import (
    _BANNER,
    _CLI,
    _commit_specs,
    _env,
    _git,
    _Mission,
    _sk,
    _wp_file,
    drive,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(1200)]

_TARGET = "feat/x"


def _setup(tmp_path: Path, *, topology: str | None = "lanes_with_coord") -> _Mission:
    """A one-WP Mission targeting ``feat/x`` (FR-001 and FR-002): ``lanes_with_coord``, or a default Mission (*topology* ``None``)."""
    env = _env(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _sk((repo, env), "init", "--ai", "claude", "--non-interactive", check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "shared.py").write_text("A = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    _git(repo, "checkout", "-q", "-b", _TARGET)
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", *(("--topology", topology) if topology else ())),
        *("--branch-strategy", "already-confirmed", "--target-branch", _TARGET, "--friendly-name", "fx"),
        *("--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    slug = json.loads(created.stdout)["mission_slug"]
    fd = repo / "kitty-specs" / slug
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n- **FR-002**: proven after merge.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (fd / "tasks").mkdir(exist_ok=True)
    (fd / "tasks.md").write_text(
        "# Tasks\n\n## Work Package WP01: WP01\n\n**Dependencies**: None\n\nRequirement refs: FR-001, FR-002\n\n- [ ] T1 do\n\n",
        encoding="utf-8",
    )
    (fd / "tasks" / "WP01-m1.md").write_text(_wp_file("WP01", "T1", "src/m1/**").replace("[FR-001]", "[FR-001, FR-002]"), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "planning")
    mission = _Mission(repo, env, slug, fd)
    _sk(mission, "agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    (tmp_path / "analysis.md").write_text("# Analysis\n\nNo blocking findings.\n", encoding="utf-8")
    _sk(mission, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(tmp_path / "analysis.md"))
    _commit_specs(repo)
    return mission


def _consolidate(mission: _Mission, *, keep: bool) -> None:
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    _sk(
        mission,
        *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass"),
        *("--actor", "operator", "--evidence", "qa"),
        check=True,
    )
    _commit_specs(mission.repo)
    retention = ("--keep-branch", "--keep-worktree") if keep else ()
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug, *retention)
    output = consolidated.stdout + consolidated.stderr
    assert consolidated.returncode == 0 and _BANNER in output, f"fixture: consolidate must land. output:\n{output[-3000:]}"


def _verdict(mission: _Mission, result: str, *extra: str) -> dict[str, object]:
    proc = _sk(
        mission,
        *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-002", "--result", result),
        *("--verification-method", "manual_test", "--actor", "operator", "--evidence", f"{result} proof", "--json", *extra),
    )
    try:
        payload: dict[str, object] = json.loads(proc.stdout)
    except ValueError:
        pytest.fail(f"acceptance-verdict --json printed no JSON (rc={proc.returncode}).\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}")
    payload["_rc"] = proc.returncode
    return payload


def _fr002_on(mission: _Mission, ref: str) -> str:
    blob = _git(mission.repo, "show", f"{ref}:kitty-specs/{mission.slug}/acceptance-matrix.json")
    return next(c["pass_fail"] for c in json.loads(blob)["criteria"] if c["criterion_id"] == "FR-002")


def _heads(mission: _Mission) -> dict[str, str]:
    out = _git(mission.repo, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")
    return dict(line.split(" ", 1) for line in out.splitlines())


def _merge_pr_keep_branch(mission: _Mission) -> None:
    """The pull request merge of ``feat/x`` into ``main``; ``feat/x`` is kept."""
    _git(mission.repo, "checkout", "-q", "main")
    _git(mission.repo, "merge", "-q", "--no-ff", _TARGET, "-m", f"Merge pull request: {_TARGET}")


def _assert_landed_on_main(mission: _Mission, payload: dict[str, object]) -> None:
    assert payload["_rc"] == 0 and payload["write_status"] == "committed", payload
    assert payload["destination_surface"] == "main", f"the verdict must land where the content now lives. payload:\n{payload}"
    assert _fr002_on(mission, "main") == "pass"
    assert _git(mission.repo, "status", "--porcelain", "--", "kitty-specs") == "", "no matrix residue may stay behind"


def test_retained_coordination_branch_is_never_the_destination_after_consolidation(tmp_path: Path) -> None:
    mission = _setup(tmp_path)
    _consolidate(mission, keep=True)
    coordination = next(b for b in _heads(mission) if b.startswith("kitty/mission-") and "-lane-" not in b)
    coord_tip = _heads(mission)[coordination]

    # Positive control: landed but not yet published -- the consolidated surface is feat/x.
    deferred = _verdict(mission, "deferred", "--reason", "needs the merged build", "--follow-up", "#8149")
    assert deferred["_rc"] == 0 and deferred["destination_surface"] == _TARGET, deferred
    assert _fr002_on(mission, _TARGET) == "deferred"

    # A checkout whose branch does not carry the landing (the pre-landing planning commit) refuses
    # before writing, naming a branch that does; nothing is left behind.
    planning = _git(mission.repo, "log", "--format=%H", "-1", "--grep=^planning$", _TARGET)
    stale = mission.repo.parent / "stale"
    _git(mission.repo, "worktree", "add", "-q", "-b", "stale", str(stale), planning)
    refused = subprocess.run(
        [*_CLI, *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-002", "--result", "pass", "--json")],
        cwd=stale,
        env=mission.env,
        capture_output=True,
        text=True,
        timeout=400,
    )
    assert refused.returncode != 0 and "CONSOLIDATED_CHECKOUT_MISMATCH" in refused.stdout, refused.stdout[-2000:] + refused.stderr[-2000:]
    assert _git(stale, "status", "--porcelain") == "" and _git(mission.repo, "status", "--porcelain") == "", "a refused write leaves no residue"
    assert _fr002_on(mission, _TARGET) == "deferred"
    _git(mission.repo, "worktree", "remove", "--force", str(stale))

    _merge_pr_keep_branch(mission)
    _assert_landed_on_main(mission, _verdict(mission, "pass"))
    assert _heads(mission)[coordination] == coord_tip, "nothing may be committed to the retained coordination branch"


def test_torn_down_coordination_branch_is_not_recreated_and_the_write_lands_on_main(tmp_path: Path) -> None:
    mission = _setup(tmp_path)
    _consolidate(mission, keep=False)
    _merge_pr_keep_branch(mission)
    before = _heads(mission)

    _assert_landed_on_main(mission, _verdict(mission, "pass"))
    after = _heads(mission)
    assert set(after) == set(before), f"no branch may be created or deleted: {sorted(set(after) ^ set(before))}"
    assert {b for b in after if after[b] != before[b]} == {"main"}
    assert subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=mission.repo, capture_output=True, text=True).stdout.count("worktree ") == 1


def test_discard_after_the_kept_target_merged_commits_its_flatten_on_main(tmp_path: Path) -> None:
    """#4169, the same seam: ``mission close --discard`` once the kept Target Ref merged into ``main``.

    Before the fix the Mission stayed E1, the flatten's commit was aimed at ``feat/x`` and refused
    (``main`` is checked out), leaving ``meta.json`` modified behind a remedy naming that branch.
    """
    mission = _setup(tmp_path)
    _consolidate(mission, keep=True)
    _merge_pr_keep_branch(mission)

    discarded = _sk(mission, "mission", "close", "--mission", mission.slug, "--discard", "--force")
    output = discarded.stdout + discarded.stderr

    assert discarded.returncode == 0, output[-3000:]
    assert "could not commit it" not in output, output[-3000:]
    assert _git(mission.repo, "status", "--porcelain", "--", "kitty-specs") == "", output[-3000:]
    assert "flatten discarded mission metadata" in _git(mission.repo, "log", "-1", "--format=%s", "main")


def _setup_default_on_protected_main(tmp_path: Path) -> _Mission:
    """The supported default journey: a Mission targeting ``main`` with no ``--topology`` and NO protection override."""
    env = _env(tmp_path)
    env.pop("SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS", None)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "QA")
    _git(repo, "config", "user.email", "qa@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    _sk((repo, env), "init", "--ai", "claude", "--non-interactive", check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "shared.py").write_text("A = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    created = _sk(
        (repo, env),
        *("agent", "mission", "create", "fx", "--mission-type", "software-dev", "--branch-strategy", "already-confirmed"),
        *("--target-branch", "main", "--friendly-name", "fx", "--purpose-tldr", "fx", "--purpose-context", "QA fixture.", "--json"),
        check=True,
    )
    slug = json.loads(created.stdout)["mission_slug"]
    fd = repo / "kitty-specs" / slug
    (fd / "spec.md").write_text("# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n- **FR-002**: proven in production.\n", encoding="utf-8")
    (fd / "plan.md").write_text("# Plan\n\nModules.\n", encoding="utf-8")
    (fd / "tasks").mkdir(exist_ok=True)
    (fd / "tasks.md").write_text(
        "# Tasks\n\n## Work Package WP01: WP01\n\n**Dependencies**: None\n\nRequirement refs: FR-001, FR-002\n\n- [ ] T1 do\n\n",
        encoding="utf-8",
    )
    (fd / "tasks" / "WP01-m1.md").write_text(_wp_file("WP01", "T1", "src/m1/**").replace("[FR-001]", "[FR-001, FR-002]"), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "planning")
    mission = _Mission(repo, env, slug, fd)
    _sk(mission, "agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    (tmp_path / "analysis.md").write_text("# Analysis\n\nNo blocking findings.\n", encoding="utf-8")
    _sk(mission, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(tmp_path / "analysis.md"))
    _commit_specs(repo)
    return mission


def test_default_journey_on_protected_main_records_the_later_verdict_on_a_topic_branch(tmp_path: Path) -> None:
    """The supported journey end to end (operator ruling 2026-12-13: the invoking checkout's branch).

    Execute a Mission targeting protected ``main``, leave FR-002 legitimately deferred, consolidate with
    the normal teardown, then record the later verdict: refused on protected ``main`` itself (clean, the
    topic-branch route named), recorded on a topic branch made from ``main`` (root checkout or a linked
    worktree), and the authoritative record on ``main`` reflects it once that branch is integrated.
    """
    mission = _setup_default_on_protected_main(tmp_path)
    drive(mission, "WP01", "T1", implementer="alice", reviewer="bob", owned_path="src/m1/real.py")
    _sk(
        mission,
        *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-001", "--result", "pass"),
        *("--actor", "operator", "--evidence", "qa"),
        check=True,
    )
    deferred = _verdict(mission, "deferred", "--reason", "needs production data", "--follow-up", "#8149")
    assert deferred["_rc"] == 0, deferred
    _commit_specs(mission.repo)
    consolidated = _sk(mission, "consolidate", "--mission", mission.slug)
    assert consolidated.returncode == 0 and _BANNER in consolidated.stdout + consolidated.stderr, (consolidated.stdout + consolidated.stderr)[-3000:]
    assert _git(mission.repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert _fr002_on(mission, "main") == "deferred"

    on_main = _verdict(mission, "pass")
    assert on_main["_rc"] != 0 and "PROTECTED_BRANCH_REFUSED" in json.dumps(on_main) and "switch -c" in json.dumps(on_main), on_main
    assert _git(mission.repo, "status", "--porcelain") == ""

    # A linked worktree on a topic branch made from main.
    worktree = tmp_path / "x"
    _git(mission.repo, "worktree", "add", "-q", "-b", "docs/x", str(worktree), "main")
    in_worktree = subprocess.run(
        [*_CLI, *("agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-002", "--result", "pass")],
        cwd=worktree,
        env=mission.env,
        capture_output=True,
        text=True,
        timeout=400,
    )
    assert in_worktree.returncode == 0, in_worktree.stdout[-2000:] + in_worktree.stderr[-2000:]
    assert _fr002_on(mission, "docs/x") == "pass" and _git(worktree, "status", "--porcelain") == ""

    # The root checkout on its own topic branch, then integration into main (the PR).
    _git(mission.repo, "switch", "-q", "-c", "verdict/fr-002")
    recorded = _verdict(mission, "pass", "--notes", "proved in production")
    assert recorded["_rc"] == 0 and recorded["destination_surface"] == "verdict/fr-002", recorded
    _git(mission.repo, "switch", "-q", "main")
    subprocess.run(["git", "merge", "-q", "--no-ff", "verdict/fr-002", "-m", "Merge pull request: verdict"], cwd=mission.repo, check=True, capture_output=True)
    assert _fr002_on(mission, "main") == "pass"


def test_a_write_under_an_open_consolidation_record_of_a_landed_mission_warns(tmp_path: Path) -> None:
    """A landed Mission whose consolidation record was left open keeps the coordination placement, and says so.

    The placement is what a resumed run needs, so it does not change. For an abandoned run it is
    the original #8149 symptom (exit 0, the verdict on a branch nothing lands), so both verdict
    commands name the open record and the two ways out on stderr. A closed Mission prints no such
    warning.
    """
    mission = _setup(tmp_path)
    _consolidate(mission, keep=True)
    coordination = next(b for b in _heads(mission) if b.startswith("kitty/mission-") and "-lane-" not in b)
    mission_id = json.loads((mission.feature_dir / "meta.json").read_text(encoding="utf-8"))["mission_id"]
    closed = _sk(mission, "agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-002", "--result", "fail", "--actor", "operator")
    assert closed.returncode == 0 and "consolidate --resume" not in closed.stderr, closed.stdout[-2000:] + closed.stderr[-2000:]

    record = mission.repo / ".kittify" / "runtime" / "merge" / mission_id / "state.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{}\n", encoding="utf-8")
    _git(mission.repo, "switch", "-q", "-c", "verdict/topic")

    acceptance = _sk(mission, "agent", "acceptance-verdict", "--mission", mission.slug, "--criterion", "FR-002", "--result", "pass", "--json")
    issue = _sk(mission, "agent", "issue-verdict", "--mission", mission.slug, "--issue", "#8149", "--verdict", "fixed", "--actor", "operator", "--json")

    for proc in (acceptance, issue):
        assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
        assert json.loads(proc.stdout)["destination_surface"] == coordination, proc.stdout[-2000:]
        warning = " ".join(proc.stderr.split())
        assert str(record) in warning and coordination in warning, proc.stderr[-2000:]
        assert "spec-kitty consolidate --resume" in warning and "spec-kitty consolidate --abort" in warning, proc.stderr[-2000:]


def test_a_landed_default_mission_is_never_sent_to_its_retained_mission_branch(tmp_path: Path) -> None:
    """#8176 fold: a stale checkout with no ``meta.json`` must not be routed to the retained, un-landed Mission branch.

    The retained Mission branch's ``meta.json`` still records ``mission_branch`` and no
    ``merged_at``; the target's copy records the landing. The refusal names the target, and
    following its remedy (a topic branch made from the target) commits the verdict there.
    """
    mission = _setup(tmp_path, topology=None)
    retained = f"kitty/mission-{mission.slug}"
    _consolidate(mission, keep=True)
    assert retained in _heads(mission), "fixture: the Mission branch must be retained"
    root_commit = _git(mission.repo, "rev-list", "--max-parents=0", "HEAD").splitlines()[-1]
    _git(mission.repo, "switch", "-q", "-c", "stale", root_commit)
    before = _heads(mission)

    emitted = _sk(mission, "agent", "status", "emit", "WP01", "--to", "planned", "--actor", "operator", "--force", "--reason", "r", "--mission", mission.slug)

    out = " ".join((emitted.stdout + emitted.stderr).split())
    assert emitted.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out and "Traceback" not in out, out
    assert f"git switch {retained}" not in out, out
    assert f"`git switch -c <topic> {_TARGET}`" in out, out
    assert _heads(mission) == before

    _git(mission.repo, "switch", "-q", "-c", "verdict/fr-002", _TARGET)  # the printed remedy
    retried = _sk(mission, "agent", "status", "emit", "WP01", "--to", "planned", "--actor", "operator", "--force", "--reason", "r", "--mission", mission.slug)

    assert retried.returncode == 0, retried.stdout[-2000:] + retried.stderr[-2000:]  # the refused command, retried as told
    emitted_heads = _heads(mission)
    assert {name for name in emitted_heads if emitted_heads[name] != before.get(name)} == {"verdict/fr-002"}  # committed there only
    assert emitted_heads["verdict/fr-002"] != before[_TARGET]

    payload = _verdict(mission, "pass")

    assert payload["_rc"] == 0 and payload["write_status"] == "committed", payload
    assert payload["destination_surface"] == "verdict/fr-002", payload
    after = _heads(mission)
    assert after[retained] == before[retained], "nothing may be committed to the retained Mission branch"
    assert after[_TARGET] == before[_TARGET]
    assert _fr002_on(mission, "verdict/fr-002") == "pass"
