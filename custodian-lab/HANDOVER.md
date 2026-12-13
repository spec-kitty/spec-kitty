# Custodian lab — environment briefing and handover

Branch-only record (`claude/jolly-noether-nsp4d6`); not for merge. Updated 2026-12-13.

## Roles
| Role | Session | Notes |
|---|---|---|
| Dispatcher | `session_01JuXv6eDSzeQRZrSUUsSdWi` (DISPATCHER::Kitty-Lab) | Receives operator-approved commissions, spawns bounded workers |
| TRIAGE&PLAN::core | spawned child, tags `role:triage repo:spec-kitty dispatcher:<above>` | Stream D owner; idle between commissions |
| Workers / reviewers | fresh `create_session` children per bounded task | Reviewer = separate session, fresh context, never the producer |

Isolation: each actor is a separate cloud session (own container, own context). Handover is via this file, GitHub issues/PRs and `send_message`; no new coordination service.

## Environment
- Cloud env `SpecKitty` (personal). Network already allows `spec-kitty.github.io` and `*.sddevelopment.be` (patterns.sddevelopment.be → 200).
- Setup executed: env setup script (JDK 25, codegraph, uv, CLI editable install) + `scripts/dev/cloud-session-setup.sh` (exit 0: uv sync, packs, service extras rc.4, CLI).
- CLI `spec-kitty-cli 4.0.0rc9`; charter status FRESH. `gh` push/admin on all repos below.

## Repositories (checked-out revision at bootstrap)
| Repo | SHA | Role |
|---|---|---|
| spec-kitty/spec-kitty | 07efe7d464f1 | Core CLI (primary scope) |
| spec-kitty/wayfinder | 47f7d41f4ffb | Domain architecture; pages https://spec-kitty.github.io/wayfinder/ |
| spec-kitty/spec-kitty-charter | 9e5949a23be7 | Charter service (canonical name confirmed) |
| spec-kitty/spec-kitty-events | 86df42496c94 | Events package + Java services (core pins `>=11.5.0,<12`) |
| spec-kitty/spec-kitty-open-packs | c36da6cac161 | Packs source (K4 owns constructive changes) |
| spec-kitty/doc-kitty | 8f9366b60e46 | Docs tooling (v0.8.0 candidate) |
| spec-kitty/event-router | 8f4bb647fcfe | Preserved hosted/sync code (#6164) |

Access gaps: ChatGPT Central Databank pages (not reachable; need operator export).

## Existing work (not taken over)
Open core PRs at bootstrap: #8156 (draft, decalc2 typed upgrade refusal), #8155 (draft, doc-kitty v0.8.0 docsite adoption — relevant to stream D), #8150 (shard timings), #8128 (draft, rc9 notes / B10), #8115, #7975. Owned by the Legacy stack unless transferred.

## Open operator decisions
See dispatcher readiness report.

## Standing notes (13 Dec 2026, Phase II)

- Operation Last Watch: the Legacy environment is retiring. The lab will progressively take over
  outstanding Legacy remediation and RC9 qualification once the Captain relays the final handover.
  Do not duplicate active Legacy work. Phase II stream D's migration evidence
  (`unfinished-business/phase-2/stream-D.md`) goes with that handover.
- Before archiving a worker, check that its contributions are actually preserved (committed record,
  tracker comment, or reproducible elsewhere). The archive flag and status buckets are not evidence.
- Operator rulings recorded: Option A recommended for #8177 (Events contract change needs approval
  before landing); asset precedence is explicit > project > user-global > distribution; reporting is
  required for establishing an absent schema stamp, distinct from repairing invalid metadata; #8096
  is a confirmed integrity concern; #8172 retires the migration but keeps verification of historical
  rewritten rows unless their exclusion from support is justified; the floor stays 3.2.7.

- 13 Dec 2026 (operator): Events integration is not a priority unless new evidence reopens it. Option A parked as draft spec-kitty-events#331. Captain's current focus: RC9/core cleanup and disentanglement, and charter-service progress.
- 13 Dec 2026 (Second Watch, consolidated response endorsed):
  - Ownership: the lab owns #8176 (successor on #8188) and #8128. #8128 is the release-notes draft at edd4a58b: CI green, mergeable. Re-assemble its notes once the RC9 contributions land; do not create a replacement process.
  - #8187 corrections A and B ratified. #8180 contract corrections authorised, with exit semantics judged against the documented contract. #8183 contract extension authorised if needed.
  - #8177 has two Navigator findings recorded: a continuity bypass without force, and four Events rejection edges against three in Core. Option A is necessary but not sufficient; the full correction awaits the Wayfinder #46 handover.
  - Release allocation recommended as RC9: #8181 and #8189 (after #8162), #8182, #8190, #8193, #8194, #8195, #8180, #8183, #8187. #8191, #8192 and #8197 are outside RC9. No RC10 programme.
- 13 Dec 2026, operator steer:
  - Prefer a modest delay and a better RC9; resolve coherent clusters of defects. #8196 and #8198 are in RC9.
  - Review independence: same model family does not by itself make a review non-independent. Report the actual conditions: separation from authorship, access to evidence, context, freedom to challenge.
  - Verification technique worth keeping (#8196 review): a per-file probe plugin checks, after each test's call phase, that every loaded seam module is still patched. Run it on PR and base and compare the gap sets. Validate the probe by disabling the patch callbacks; that produced 44 gaps, while only 1 of the affected test files failed by itself.

## Drawbridge disposition (K4, relayed by the Captain, 2026-12-13)
The Drawbridge investigation is concluded; no further comparative experiments.
- **Direction:** Spec Kitty is the product aggregation and distribution system. Core provides coordination and tooling. Charter provides independently useful establishment and consultation capabilities. Integrated distribution does not mean every interaction is mediated through Core.
- **Sequence:**
  1. Complete RC9 restoration and qualification.
  2. Progress Charter towards coherent CLI integration.
  3. Establish an integrated product baseline, retiring superseded mechanisms where responsibilities have genuinely transferred.
  4. Then explore direct Charter consumption through practical use.
- **Standing:** decoupling and Decalcification continue within existing authority. Do not preserve historical mechanisms merely for compatibility with incidental behaviour. Further investigation is driven by concrete implementation obstacles only.
- **Lab interpretation:** this matches alternative B for RC9, with C1 (resolution and discovery through effective reads, Python read path removed, not shadowed) as the first meaningful integration after RC9. The assessment itself is an unversioned operator deliverable.
