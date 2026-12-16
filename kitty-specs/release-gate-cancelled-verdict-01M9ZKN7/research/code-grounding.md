---
type: explanation
updated: 2026-12-16
---

# Code grounding: release nightly gate, cancelled verdicts and the dispatched-run wait (#8301)

Audience: the maintainer who reviews this Mission and the operator who runs a release.
Read-only research, written before any code change. Every claim names its source;
an inference is labelled as one.

## 1. Responsibility map

`scripts/ci/release_nightly_gate.py` (600 lines on `origin/main` 341cb191). Two release
preconditions, judged on one snapshot (`_Verdicts`):

| Symbol | Responsibility |
|--------|----------------|
| `_performance_job_conclusion(jobs)` (l.158) | The conclusion of the first job whose name starts with `Performance suite`, unless it is in `_NOT_EXECUTED_CONCLUSIONS` (only `skipped`). So `cancelled` is returned as a conclusion. |
| `find_performance_verdict(client, sha, now)` (l.196) | Lists `ci-nightly` runs with `created>=now-7d&status=completed` (`list_recent_nightly_runs`), newest first; returns the first one that covers the release (same SHA, or a `main` ancestor) and has a non-`None` performance conclusion. That run is the verdict, green or not. |
| `_red_performance_summary` (l.217) | Refusal text. For `cancelled`: "Dispatch ci-nightly again ... or run this gate with --dispatch". |
| `_Verdicts` / `_evaluate` (l.240-259) | same-SHA green (any `success` run on the exact SHA) AND performance verdict green. |
| `_poll_to_terminal` (l.267) | Poll loop: pass as soon as both verdicts pass; draw a negative verdict only when the awaited runs (`baseline_ids` excluded) are all terminal; on the deadline: "timed out waiting for a nightly for <sha> to conclude". |
| `run_release_gate` (l.308) | Orchestration: green now -> pass; an in-flight same-SHA run -> wait; else (`--dispatch`) dispatch by the tag and wait. One deadline (`--timeout`, default `_DEFAULT_TIMEOUT_SECONDS = 3600`) bounds the whole gate. |
| `_CachingClient` | Memoises ancestry and jobs of completed runs. |
| `GitHubActionsClient.list_run_jobs` | `filter=latest`: only the newest attempt's jobs. |

Callers:

- `.github/workflows/release.yml` job `nightly-gate` (l.70-95): `python3 scripts/ci/release_nightly_gate.py --tag "${RELEASE_TAG}" --dispatch`. No `--timeout`, so 3600 s. **Neither the job nor the step sets `timeout-minutes`**, so the GitHub default (360 min) applies: the gate's own `--timeout` is the only bound.
- `.github/workflows/ci-nightly.yml` does not call the script; comments at l.1614, l.1878 and l.2057 note that the gate reads the run and job conclusions. Its `concurrency` group is `ci-nightly-${{ github.ref }}` with `cancel-in-progress: false` (l.66-68), so a newer nightly never cancels an older one on the same ref.

## 2. The incidents (from `gh api`, 2026-12-16)

| Run | Workflow / event | SHA | Created | Ended | Conclusion |
|-----|------------------|-----|---------|-------|------------|
| 49724502280 | Publish Release, push `v4.0.0rc9` | 5876f31f | 05:12:41Z | 06:32:53Z | success (attempt 2) |
| — gate job, attempt 1 (153175699502) | | | started 05:13:54Z, script 05:14:12Z | 06:14:38Z | failure |
| — gate job, attempt 2 (153204248084) | | | 06:16:45Z | 06:17:12Z | success: "performance verdict from run 49724734847" |
| 49724734847 | CI Nightly, workflow_dispatch `v4.0.0rc9` (the gate's own dispatch) | 5876f31f | 05:14:16Z | 06:14:22Z | success; performance job success 05:17:12-05:35:37Z |
| 49620327351 | CI Nightly, workflow_dispatch `main` | f4201272 | 2026-12-15 18:53:02Z | 19:23:35Z | cancelled |

Attempt 1's log, 06:14:37Z: `error: the newest performance verdict covering 5876f31f… was cancelled: run 49620327351 …; an older green run does not outvote it. Dispatch ci-nightly again by the release tag …`.

**What the timing shows.** The script started at 05:14:12Z, so its deadline was about 06:14:12Z. The dispatched run completed at 06:14:22Z and the gate exited at 06:14:37Z with the *performance* refusal, not the deadline text ("timed out waiting…"). In `_poll_to_terminal` the performance refusal on the dispatch path is only reachable when the awaited (dispatched) run is completed and green and `same_sha_green` is true; the deadline check comes after that branch. So the last poll (after the deadline, one `sleep(30)` late) saw run 49724734847 completed green on the per-SHA listing, yet `find_performance_verdict` did not return it and fell back to the cancelled run. *Inference:* the `status=completed&created>=…` listing that `find_performance_verdict` reads had not yet indexed a run completed ~15 s earlier, while the `head_sha=` listing had. Attempt 2, two minutes later, found it. Whatever the listing lag, two defects decided the outcome: the cancelled run counted as a verdict (defect 1), and a 60-minute wait ran out on a 60-minute nightly (defect 2), leaving the decision to the second-freshest data the gate had.

**Why 49620327351 was cancelled.** Every job still running ended `cancelled` at the same instant (19:18:27Z; jobs started later ended 19:18:30-19:23:27Z as the cancel propagated). No job hit its `timeout-minutes` (the earliest-started cancelled jobs ran 25 min against limits of 30-51 min), and the concurrency group does not cancel in progress. *Inference:* a run-level cancel (manual or API). The actor is not exposed by the runs API.

**The run before (same tag, f4201272, 2026-12-15).** Release 49625180770's gate (19:18:33-19:23:54Z) found 49620327351 in flight, waited, and refused with `nightly for f4201272… concluded non-success`: the same cancel, read as a red same-SHA nightly, and with `--dispatch` set it did not dispatch. Release 49635152497's gate (20:08:52-21:09:39Z) dispatched 49635953562 and timed out after 60 min (`timed out waiting for a nightly for f4201272… to conclude`); that nightly ran 74 min (20:09:15-21:23:40Z) and failed. Two earlier attempts (49627437336, 49633371119) failed on the token 403 that #5043 named. So the gate gave up on its own dispatch twice in a row, and a cancel was read as red twice.

## 3. Nightly durations (the wait budget's ground)

The last 21 successful `ci-nightly` runs (`gh api …/workflows/ci-nightly.yml/runs?status=success`), created-to-completed, which is what the gate waits through:

60.1, 50.9, 30.0, 33.3, 31.8, 32.9, 34.6, 36.4, 33.1, 48.1, 40.5, 93.9 (attempt 2: includes a re-run), 27.4, 29.9, 48.5, 46.6, 43.4, 49.6, 32.5, 11.0, 132.0 min.

n=21, min 11.0, median 36.4, p90 50.9, max 132.0. The failed dispatched run 49635953562 took 74.4 min. The two newest dispatched (full, performance-executing) runs took 60.1 and 74.4 min, and the trend over December is upward. A 60-minute wait is below the newest observations; the gate lost both times. Single-attempt runs fall within 120 min except one (132.0 min, 2026-09-09).

## 4. Invariants that must survive

- **Newest executed verdict decides** (b4f57aec9, #7704 squad finding by the architect: "an older green run never outvotes a newer red one"; ADR `2026-07-17-1` Amendment 2026-11-18; tests `test_a_newer_red_performance_run_outvotes_an_older_green_one`, `test_a_red_performance_job_refuses_and_names_the_performance_job`).
- **In flight is not a verdict; skipped is not a verdict** (a6dafe745, the ADR amendment: "A skipped job is no verdict, and neither is a covering run still in flight").
- **The performance job alone decides** the performance verdict (9e09d798e).
- **Fail closed** on API errors, truncated listings (bf1a1e7e9), missing token, and the deadline (module docstring; ADR rules 1-5).
- **A pre-existing red never stands in for the awaited run** (`baseline_ids`, 92f1ffec1).
- **#5043's refusals** (b9485fb15): the dispatch 403 text; publishing logic untouched by this Mission.

**The 2026-11-18 rule this Mission reverses.** b4f57aec9 says "A cancelled performance job counts as an executed red" (pinned by `test_a_cancelled_performance_job_counts_as_an_executed_red_verdict` and `test_a_cancelled_performance_verdict_names_a_redispatch_not_a_fix`). The commit gives no separate reason; *inference:* it closed the hole that a cancel could hide a red. That hole is real only in one form: the jobs listing uses `filter=latest`, so a run whose performance job **failed** in attempt 1 and was **cancelled** in a re-run would show only `cancelled`. If `cancelled` simply became "no verdict", the attempt-1 red would vanish and an older green would decide. The fix must therefore read every attempt and let the newest attempt in which the job executed (`success` or a real red) decide. A cancelled run with no executed attempt has proved nothing: it is not a newer red, so it neither blocks nor passes; the gate looks further back or keeps waiting.

## 5. Test seams

`tests/ci/test_release_nightly_gate.py` (936 lines, `pytest.mark.fast`): a `FakeClient` (per-poll `run_batches`, `perf_runs`, `jobs`, `recent_by_poll` to model listing lag), a `FakeClock`, and `_fixed_now`. It drives `run_release_gate` and `find_performance_verdict` through their public signatures, so both defects can be reproduced through the pre-existing entry points without new seams. Real-client tests patch `GitHubActionsClient._request`.

Architectural references: `tests/architectural/global_state_allowlist/S6.yaml` lists the test file (module-global `mod`); unaffected unless the test's global changes. `tests/ci/test_memory_sampler.py` only mentions the file in a docstring. No release test under `tests/release/` references the script (grep). `tests/ci/test_performance_weekly_cadence.py` pins the job-name prefix.

## 6. Churn (90 days)

`git log --since=90.days -- scripts/ci/release_nightly_gate.py`: 3d0ca4f8f (2026-09-26, the gate), a6dafe745 / b4f57aec9 / 92f1ffec1 / 9e09d798e / bf1a1e7e9 (2026-11-18, #7704 performance verdict and squad folds), b9485fb15 (2026-12-10, #5043 dispatch reason). Every change since September has been a correctness fold of the verdict rules; none touched the wait budget.

## 7. Decision on defect 2

Options: (a) a wait budget that covers a nightly's observed duration with margin; (b) when the gate's own dispatched nightly (or the in-flight run it chose to wait for) is still running at the deadline, refuse naming it and never fall back to an older verdict over it.

- **(b) always.** The incident shows the fallback is the harm: the gate judged on older data while the run it started was the one that mattered. A deadline with the awaited run still in flight must refuse with a message naming that run and the remedy "re-run the release once it completes; do not dispatch another nightly" (a re-run finds it green and passes, as attempt 2 did). Already the code never *passes* on an older verdict at the deadline; the fix makes the last poll's refusal honest and also covers the listing lag: the awaited run's own record is fed to the verdict search, so a run completed between two listings is not missed.
- **(a) as well.** Nothing caps the job: no `timeout-minutes` on the gate job or step (360-minute default). The newest dispatched runs took 60.1 and 74.4 min; p90 of successful runs is 50.9; all single-attempt runs but one fall within 120. Raising the default `--timeout` from 3600 to 7200 s covers the observed dispatched durations with ~1.6x margin over the worst recent one, and costs only runner minutes while a release is pending. The workflow passes no `--timeout`, so the default is the one number to change; the workflow comment is updated to say so. No `timeout-minutes` is added: the gate's own deadline already bounds the job, and a second bound would be enforcement with no new protection.

Also in scope, same defect class (a cancel is not a verdict): an awaited same-SHA run that was **cancelled** (release 49625180770) no longer reads as "concluded non-success". With `--dispatch` the gate dispatches; without it, it refuses naming the cancelled run and the dispatch remedy. A same-SHA run that failed stays a red.
