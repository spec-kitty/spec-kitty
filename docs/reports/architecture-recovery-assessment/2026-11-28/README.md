---
doc_status: draft
updated: '2026-11-28'
---

# Architecture recovery assessment (2026-11-28)

An assessment and design exercise: which mechanisms of Spec Kitty deserve to remain, what a simpler coherent architecture could look like, what obstructs it, and how to get there in steps. It changes no code, test, rule, CI configuration or existing document, and it starts no remediation.

**Status: closed by the product owner's final steer of 2026-11-29. Read [20-closure.md](20-closure.md) first: the final decisions, the four open release decisions, and where everything is. [21-consolidated-writeup.md](21-consolidated-writeup.md) is the one-document digest of the whole investigation (written by a three-part squad under `writeup/`, consolidated, then reviewed independently), and [report/wtf-did-we-learn-about-spec-kitty.md](report/wtf-did-we-learn-about-spec-kitty.md) is the closing debrief; its PDF was handed over and is not committed. The rest of this folder is reference evidence, not a design baseline.**

Earlier status, kept for the record: complete as a draft for the human architect (2026-11-28), in two editions. Nothing is approved and no remediation is started.

- **The final report (2026-11-29):** [report/wtf-now-for-spec-kitty.md](report/wtf-now-for-spec-kitty.md): what is decided, the plan as it now stands, the dialectic on the product owner's three additions ([19-dialectic-record.md](19-dialectic-record.md), papers under `dialectic/`), and the decisions that come next. Its PDF was handed to the product owner and is not committed.
- **The governing direction and the current plan (2026-11-29):** the product owner's direction and steer, verbatim, are under `direction/`; [18-planning-reset.md](18-planning-reset.md) is the planning response and [17-direction-reconciliation.md](17-direction-reconciliation.md) the reconciliation behind it. They supersede the plan below.
- **The earlier plan:** [15-revised-plan.md](15-revised-plan.md). It was revised after a three-lens review squad (`squad/`) and separates what can happen now from what waits for the Events service, the Charter service, or a decision. It carries Amendment 1, made after the tracker triage, which corrects several placements and restates decisions the operator had already ruled on. It supersedes the sequence in `07`, in `14` section 5 and in both editions of the report.
- **The tracker triage:** [16-tracker-triage.md](16-tracker-triage.md), with a row for each of the 1,307 open issues (`16-tracker-triage.csv`) and 42 proposed additions (`16-proposed-additions.csv`). Proposals only; nothing was written to any tracker.
- **The findings:** the second edition of the consolidated report, [report/wtf-should-spec-kitty-4-keep-second-edition.md](report/wtf-should-spec-kitty-4-keep-second-edition.md). It is self-contained. Its statements about the two services were corrected by the squad; where it differs from `15`, `15` prevails.
- **What changed between the editions:** [14-revisions.md](14-revisions.md), including the status of every decision.
- The first edition of the report and deliverables 01 to 09 stay as issued. Where they differ from deliverables 10 to 14, the later ones prevail.
- The mandate, all rulings (R1 to R27), the vehicles and the list of the fourteen deliverables are in [00-mandate-and-rulings.md](00-mandate-and-rulings.md).

Working material: `needs/`, `mechanisms/`, `duplication/`, `candidates/`, `challenge/`, `tests/`, `surfaces/`, `state/`, `squad/`, `tracker/`, and `dispatch/` (every brief as given).

Everything here is a draft for the human architect, who decides.
