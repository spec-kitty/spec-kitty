---
doc_status: draft
updated: '2026-11-28'
---

# Deepening of TR-core-landing

Proposals only; nothing was written to GitHub. Rows: `TR-core-landing-deepening.csv`.

## 1. What was read and what changed

I read 88 further bodies (first 2,500 characters, GET only): all 75 unread P1, epic or low-confidence rows with a relation other than "independent", plus 13 more low-confidence rows. Together with the 31 read before, 119 of 174 bodies are now read.

31 rows changed (57 confirmed). Relation changed in 20 rows, action in 19, "invest now" in 16.

| Direction | Rows |
|---|---|
| Live user-facing defect found where the first row held or said "independent" | #5227, #5464, #3041, #3260, #3874, #5933, #5543, #5159 |
| Plan-ids added to an "independent" row | #5227, #5464, #5411, #5069 |
| Tied to retired surfaces (sync, SaaS, dashboard, drivers) or to code T10a, T11, T14 remove | #1224-#1227, #2762, #5101, #5484, #5871 |
| Hardening of retired code, now held | #7698, #3158, #7218 (partly) |
| Moved from "superseded" to a decision | #1711 (D28, T19), #2840 (D3) |

## 2. Defects that deserve a minimal fix now

- **#5227** (acceptance-matrix epic): its children #4891 and #4974 are P0; #4934 means the API accept never evaluates the matrix. Link to T5a, T5c, T5d.
- **#5464**: accept never re-runs a stored negative invariant, so a forbidden pattern lands at exit 0. GP-17 and GP-18 hold in every design.
- **#7300 and #7121**: a late coordination commit is deleted at exit 0.
- **#5933**: a coordination Mission stuck between landed and torn down; no command finishes it. T9 and T11 are far (EV-3).
- **#5847**: squash refuses when the coordination branch is the lane~-merge branch. That shape may be the default for Missions above two WPs (ADR 2026-11-06-3). Check at head.
- **#5723, #5292**: cheap depth-exact fixes (a bookkeeping predicate that exempts `src/kitty-specs/<slug>/`; a merge-driver glob that overlays users' own `meta.json`).
- **#7888, #7844, #5251**: git-layer defects that survive every topology (porcelain misparse under `log.showSignature`; case-insensitive overwrite; looping symlink commit).
- **#5905, #5755, #5159 item 2**: implement commits the operator's in-progress edits; submodule landing leaves a stuck record; a review cycle overwrites the earlier one.
- **#3041, #3260, #7752**: external adopters fail the last review gate; false-red gates; every Mission that cancels a WP fails Gate 4.

## 3. Work to hold

- Forecast parity: #7362, #7268, #7296, #7324, #5861, #7229. Fix by running the real preflights read-only, not by adding forecast axes.
- Gate-axis extension: #7866, #7889, #5731.
- Landing residue and perf: #7698 (conflicts: reftable cache), #7717, #7838, #5784, #5791, #5748, #5643.
- Driver hardening: #5871, #5500, #7187.
- Rename churn: #3158 until T5c exists.
- Absolute-path fixes in the run cursor and lane lock: #5484 (T10a, T11).
- Build nothing new on the partition: #2840.

## 4. Evidence the assessment did not have

- **#5227 / #4934**: the API accept path never evaluates the acceptance summary, a third door gap beside S1 and S6.
- **#7752**: a third consumer outside the acceptable-ending authority (#2945); confirms T2.
- **#3943**: per-lane review never runs the architectural gates on the merged tree (F-61, F-63).
- **#2840**: "every branch-desync bug traced to the same ambiguity": evidence for the Mission ref (D1, D3).
- **#5933, #7300**: coordination teardown has two live hazards; D41 and T11 weigh them.
- **#7888**: user git config corrupts porcelain reads, a class the Mission ref does not remove.
- **#1224-#1227**: remnants of the SaaS proof-surface PRD; nothing in the plan needs them.
- **#2762**: its daemon (dashboard) was removed in #5530.
- **#3041**: post-merge review needs a branch that GitHub deletes on PR merge; informs D12.

## 5. What remains unread

55 bodies, mostly low-confidence rows with relation "independent and still valid" and P2 or P3 labels. I read no comments or linked pull requests. Whether #3874, #3926 and #5847 still reproduce at head was not tested. #7300 was read only for its overlap with #7121.
