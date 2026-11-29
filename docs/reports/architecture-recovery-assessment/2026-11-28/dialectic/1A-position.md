---
doc_status: draft
updated: '2026-11-29'
---

# 1A. The final 3.x cut is the present `main`

Profile: planner-priti. A proposal only.

## Position

1. "The tag before the freeze" is the tag on the stop commit of `main` (A/18 A.3). The response changes its name, not its commit.
2. Released as a stable 3.x, it gives every stable user the 12,346 commits they have never received, and keeps the number 4.0.0 for the architecture the steer describes.
3. It is not a renumbering only. Four comparisons in core read the installed version against 4.0.0 values; one of them would silently skip 19 migrations.
4. "Viable and functional" should mean: no worse than 3.2.7 on what 3.2.7 does, a proven upgrade from 3.2.7, and no waiver. If that fails, the same commit is a 3.x candidate and the freeze starts anyway.
5. The 3.x final serves 3.2.7 users and new users. Projects already touched by a 4.0.0 candidate go forward on 4.x; I concede they cannot use it.

## 1. Why this reading

**The text.** The response says "agreed with provisionary plan, though the tag before the freeze should be the latest 3.X release, not the first 4.X" (`A/direction/steer-2026-11-29b.md`). The plan it agrees with defines the tag: "One commit on `core:` `main` with a green nightly" (`A/18-planning-reset.md` section 0). The freeze is a freeze of `main` (A.4). A release from the 3.2.x line is not a tag before that freeze: `v3.2.7` is not an ancestor of `main`, it is 12,346 commits behind and 33 beside it [ran: `git rev-list --count v3.2.7..HEAD`, `HEAD..v3.2.7`, `git merge-base --is-ancestor`]. Core's charter calls the line "Closed" (`core:.kittify/charter/charter.md:522`).

**The number.** The steer opens with "We are not committed to the existing 4.0.0 release trajectory" (section 1) and says the present implementation "must earn its place" (section 11). A stable `4.0.0` on the present `main` would put the major number on the implementation the steer declines to commit to. A/18 C.4 could find no clean name for the Charter pre-release for exactly this reason: `4.0.0rc10` "restates the trajectory", `4.1.0a1` skips 4.0.0. With the stop named 3.x that table resolves: 4.0.0 remains ahead, as the Charter-integrated release, and its next candidate is `4.0.0rc10`.

**The stable user.** The package index answers `info.version: 3.2.7`, uploaded 2026-09-09 [ran: GET `pypi.org/pypi/spec-kitty-cli/json`]. A plain install today gets that build. Eight candidates followed (rc1 2026-09-13 to rc8 2026-11-09) and none reached a user who did not ask for pre-releases. Every other reading leaves that user on the September build until the new architecture ships, with no date.

## 2. What it means, part by part

**Users on 3.2.7.** They are offered the final 3.x by a plain upgrade. They meet removals: the hosted commands (#6164) and the bundled dashboard (#5530) are gone (`core:AGENTS.md`). `merge` still resolves, to consolidate (`core:src/specify_cli/cli/commands/__init__.py:299`, `:565`). `RELEASE_CHECKLIST.md:14-16` defines a major as "breaking changes"; a 3.x minor with removals bends the project's own rule. I concede this; section 5.

**Users on a 4.0.0 candidate.** Every 3.x sorts below `4.0.0rc1`. An installer will not move them down, so nobody is "offered a newer 3.x"; they stay on rc8, which is 1,382 commits behind the head studied [ran: `git rev-list --count v4.0.0rc8..HEAD`]. Their projects cannot use a 3.x at all: a project upgraded by a candidate is stamped with it, and a lower installed version reports "Your project is NEWER than your CLI" (`core:src/specify_cli/core/version_checker.py:113`, `:230`), and `upgrade` answers "Refusing to downgrade project metadata" (`core:src/specify_cli/upgrade/runner.py:170`). That includes the ecosystem's own repositories: core and `spec-kitty-qa` are stamped `4.0.0rc9`, Events and the container `4.0.0rc8` [ran: grep of each `.kittify/metadata.yaml`]. Their way forward is the next 4.x pre-release (question 3).

**The eight candidates.** Nothing is yanked or superseded. They stay what they are: candidates of a 4.0.0 not yet made. The index already carries two yanked 4.x versions from April 2026 (`4.1.5`, `4.2.0a1`) [ran: same GET]; this is a point against jumping to 4.1.

**Migrations.** Three separate things.

- Ids. Names such as `4.0.0rc8_activation_ledger` stay. An id that does not match the release is already normal: `3_3_0_op_record_schema_v2`, `3.2.8_provision_kitty_env` and `3_3_1_context_sources_consolidation` sit in the manifest with targets of 3.2.0rc39 and 3.2.6rc2 (`core:src/specify_cli/upgrade/migrations/order_manifest.txt`, tie comments).
- Comparisons among migrations. The adoption ceiling is read from the registry, the lowest `target_version` of the adoption migrations (`registry.py:229-246`). It does not read the installed version. Unaffected.
- The upper bound. This is the real cost. Selection keeps a migration only when `Version(target_version) <= Version(to_version)` (`registry.py:138`, `:317-326`). At least nineteen migration classes declare `target_version` 4.0.0rc5 to rc9 [ran: grep]. Under an installed 3.x number all nineteen are out of scope: a 3.2.7 project would upgrade with no activation ledger, while the code refuses writes on an unmigrated project. Editing their targets is the wrong repair: a shipped migration is not edited and the content hash exists to show it (`core:AGENTS.md`, Migration Ledger Model). The repair is one rule where the target is compared, with a recorded amendment to ADR `2026-10-17-1`. An architect chooses its form.

**Pins.** The built-in pack pin says `requires_core: '>=4.0.0rc7,<5'` and the read-service pin `'>=4.0.0rc8,<5'`. Both exclude any 3.x. Both are checked only when a pin is bumped (`pack_vendor.py:116-131`; `services/vendor.py:189-191`, `:390`); `check_requires_core` has no other caller [ran: grep]. A 3.x wheel therefore installs and runs with the pins as they are. It ships two lines that are untrue of itself, and a pin cannot be bumped on a 3.x line without a change. Under the freeze no pin moves there; the Charter pin moves on 4.x, where the ranges are true again. I would leave them and say so in the limitations.

**The release tooling.** `validate_release.py:609-619` refuses a version that "does not advance beyond latest tag". Against `v4.0.0rc8`, any 3.x fails. The check needs to compare within a release line, or a recorded waiver. The companion wheel `spec-kitty-services` is pinned `==<version>` and is published at the same number (`RELEASE_CHECKLIST.md`).

**Documentation and changelog.** 148 fragments wait in `docs/changelog/unreleased/` and assemble under the new heading. 165 documentation files and 124 test files mention 4.0.0 [ran: grep -l]. Almost all stay true: 4.0.0 remains the destination. What must change: the charter's release section (`charter.md:505-522`, "3.x - Closed"; a change of stated direction is a version bump of the charter by its own rule, line 7), `RELEASE_CHECKLIST.md:7`, and one release page. The number 3.3.0 has a history: `docs/changelog/3.3.x.md` exists for a cycle "retired on 2026-08-23 without shipping" (`charter.md:522`), and three migration ids carry it. Question 2.

## 3. "Viable and functional" as a bar

Each line true or false, on the stop commit.

1. A/18 A.3 lines 2 to 6 hold, and line 1 holds without its waiver clause: the nightly is green for the exact commit, performance job included, and `skip_nightly` is not used (`release.yml:13-14`).
2. A project stamped 3.2.7, upgraded by the built wheel, shows every declared step "already in place" in `spec-kitty migrate ledger`: none out of scope, none failed.
3. A software-development Mission runs from specify to consolidate from the installed wheel, on a clean install.
4. Nothing a 3.2.7 user can do today stops working without a line in the release notes.
5. The limitations list (A.2) is in the release notes, and the two Mission types that cannot be finished are named in the first paragraph, not the last.

On research and documentation Missions (#4221, #4034, #4906): the bar is "no worse than the present stable", not "complete". #4034 was opened on 2026-09-08, the day before 3.2.7 was uploaded [ran: `gh api` GET], so the documentation limit is not a regression [inferred from dates; 3.2.7 was not run]. #4221 and #4906 were opened after it; whether 3.2.7 has them is not established. The repair edits guard tables the Charter integration replaces (`A/direction/reset/CYC.md` 3.2), so I would not ask for it. A stable label on a type that cannot finish is still a cost; question 4.

If a line fails, the response's own condition applies ("non-RC release if viable and functional"): the same commit is tagged as a 3.x candidate, and the freeze begins there. The stop does not wait for the bar.

## 4. Smallest honest set of changes

| # | Change | Kind |
|---|---|---|
| 1 | Version in `pyproject.toml`; changelog assembled; limitations section | release mechanics |
| 2 | One rule for the migration upper bound, with its test and the ADR amendment | product code; integration-neutral; needs the product owner's exception under A.4 |
| 3 | The progression check in `validate_release.py`, or a recorded waiver | release tooling |
| 4 | Charter release section, `RELEASE_CHECKLIST.md:7`, agent guide: 3.x is the stable line, 4.x opens after it | documents |
| 5 | The check of bar line 2, run once and recorded | verification |
| 6 | After the tag: `main` returns to a 4.0.0 candidate version | release mechanics |

Not in the set: renaming migrations, rewriting pins, yanking candidates, repairing the two Mission types. Items 2 and 3 are the only code.

## 5. The freeze, and a maintenance obligation

A.4 was written for a pre-release. A stable release changes one thing: its users may expect a repair when it loses their work. The narrowest honest obligation:

- A branch at the tag, by the existing pattern (`release/3.2.6.x` exists [ran: `git branch -a`]).
- It takes only: security fixes; defects where the CLI reports success while it loses, overwrites or strands local work (the charter's own first gate, `charter.md:521`); defects that stop an upgrade from 3.2.7. Each by the exception form of A.4, on the issue.
- No features, no pin moves, no backports of 4.x work. It ends at the first stable 4.x, or earlier by decision.
- A patch release needs a green nightly on that branch's commit. That is a second pipeline target, and it is the true running cost.

The freeze table of A.4 stays as written and now reads on `main` in the 4.x cycle. "No fixes for P1 to P3 defects, however small" holds on both lines.

## What I concede

- It is more than a renumbering. Item 2 is a change to the migration selection rule, made under a freeze, for a release line that then closes.
- The 3.x final and the candidates invert: the higher number holds the older code. No 3.x number avoids that.
- Candidate users and their projects, the ecosystem's own included, get nothing from it.
- It breaks the checklist's own versioning rule: removals in a minor.
- A stable label is carried by code with two Mission types that cannot finish.
- If stable users are few and candidate users are most of the base, most of the benefit in section 1 disappears. I have no usage figures. [conjecture either way]

## What would change my mind

- Evidence that the upper-bound rule cannot be changed without editing shipped migrations, or that bar line 2 fails for a reason other than the bound.
- Usage figures showing the stable line has no meaningful users.
- A statement from the product owner that "the latest 3.X release" meant the release line, not the stop commit.
- A second comparison of the installed version against a 4.0.0 value that I did not find. I searched `src/` for the literal and read the upgrade, compat and pin modules; I did not read all 144 migration modules for checks inside `detect()`.

## Questions for the product owner

1. Is the 3.x final the stop commit of `main`? (yes / no, the 3.2.x line)
2. Its number: 3.3.0, despite the retired 3.3.x cycle, or 3.4.0?
3. Should `4.0.0rc10` be cut from the same content straight after, so that candidate users and the ecosystem's own repositories are not left on rc8 until the Charter pre-release? (yes / no, they wait)
4. For the stable label, are research and documentation Missions a stated limitation, or the first exception?
5. Is the maintenance obligation of section 5 accepted, and until when?
6. Is the migration upper-bound change granted as an exception to the freeze, before the tag?
