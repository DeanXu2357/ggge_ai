# Track the success rate of each change

> Type: working—dies with branch `change-success-rate`; deleted after user approval before the closing merge

**Goal:** the user sees the success rate of each change across all device runs,
and decides from it, with a known confidence, whether to apply the change.

A list of which change ran in which run is a means. On its own it does not
meet the goal.

**Branch:** `change-success-rate`, from `dev` at 10b0e31.

**Status:** the shared calculations are built in `scripts/statistics/`, and
the device service gives the environment of a run (requirement 9).

## Requirements from the user

1. A report of the confidence in each change. Today each change is judged on
   its own set of device runs, each time from the start.
2. Each device run can be traced to the code that it ran.
3. For each change, the user can look up the device runs that ran a version
   with the change.
4. For each of those runs, the user can see whether the target of the change
   triggered.
5. The trigger and the result correct the Bayesian estimate. The better
   confidence then decides whether the change can be applied.
6. `run.log` and `spans.jsonl` of a run let the user replay it and find the
   problem.
7. All data is in `data/`. The report brings it together.
8. Each report states its environment: the script version, the device service
   version, the platform (phone or emulator), and the game version.
9. The device service has an API that tells its running version, the versions
   of the environment, and the parameters of the environment. When a script
   connects to the service, it logs all of them and its own version. When the
   service cannot get a fact from the connection, the user gives it as an
   option at the start of the service.
10. Keep it simple, and do not narrow the goal to the tracking of versions.

Direction from the user: an aggregation store. ClickHouse was the first idea,
as a reference. The later messages use DuckDB over `data/`.

## Use, before the workflow (proposal of the user)

No full report. The user asks about one change, for example fix A, after many
device runs that also carry other commits:

1. Find all device runs that ran a version with fix A.
2. Compute the base metrics of these runs: completion rate, run time, steps,
   swipes, LLM calls, response time of a gesture, and cycle statistics.
3. Compute the custom metrics of fix A. The issue of the fix defines them, and
   DuckDB computes them from `data/`.

The user confirmed on 2026-12-23: the custom metric decides whether the change
works, and the base metrics show side effects.

The user also requires one place for the calculations. A query uses them and
does not write them again, and each base metric has one algorithm.

## Shared calculations (built)

- `scripts/statistics/` holds each definition one time, as DuckDB views and
  macros. The directory of a file is its category: `inputs/`, `sources/`,
  `metrics/`, `content/`, `breakdowns/` and `confidence/`. `run_stats.py`
  finds the runs of a change and prints the result.
  `docs/how-to/run-statistics.md` tells how to use it.
- The records come before the calculations. `inputs/` declares each record and
  field that the statistics read, and each SQL file names its needs.
  `run_stats.py --check` compares them with the current code and with each
  run. An output that a run did not record is unknown, not 0.
- One rule divides the runs: the version contains the commit of the change, or
  it is without it. Then only a run whose log and spans have the needed format
  is a sample. The user set this on 2026-12-23, and rejected a list of runs, a
  list of rules, and a third group for versions on a parallel branch.
- This is the baseline of a change: all samples without it, in the same
  environment.
- The issue of a fix holds only its commits and one `select` that gives `run`,
  `triggered` and `failed`. The shared part computes all other values.

| Name | Gives | Definition |
|---|---|---|
| `runs` | one row for each run | version, has the change, game version, path to the phone, ended |
| `events` | one row for each log record | the epoch time and the monotonic time are two columns; the full record and the map reading are JSON |
| `spans` | one row for each span | the name, the seconds and the attributes |
| `completed` | base metric | the log has a `survey result` record |
| `run_minutes` | base metric | the time from the first to the last record |
| `steps` | base metric | the count of `act` records |
| `swipes` | base metric | the count of `act` records with a swipe |
| `llm_calls` | base metric | the count of `llm` spans |
| `llm_unusable` | base metric | the `llm` spans without a `text read` or `llm answer` record |
| `llm_minutes` | base metric | the total time of the `llm` spans |
| `llm_input_tokens`, `llm_cached_tokens`, `llm_output_tokens` | base metrics | the usage on the spans of the Anthropic SDK |
| `llm_requests` | breakdown | the calls, the time and the tokens for each purpose, provider and model |
| `cycles`, `cycle_median_s`, `cycle_p95_s` | base metrics | the count of cycles, and the time from one cycle to the next |
| `p_fixed` | macro | the probability that the failure is gone: the method of #140, on the runs where the target triggered |
| `p_lower` | macro | the probability that the failure rate is lower than before |
| `rate_limit` | macro | the 95% upper limit of the new failure rate |

### Content of a run

The user asked for metrics that show the phase of a run and the result of each
phase: the map sync is complete, the units of each side, the cells of each
terrain, the skills and weapons of the units, and the errors and warnings of
the run. The user also asked to tell apart the phases in the map sync, and to
use spans for this and not log records, because each step needs the phase.

- The planner has clear phases, but did not record them. Each span
  `map_sync.decide` now has the attributes `map_sync.phase` and
  `map_sync.terrain_cells`.
- The phase is on the span of each step, and no span holds a full phase. A
  span is written when it ends, so a run that stops would lose the span of the
  phase where it stopped. In 14 of the 15 stopped runs with spans, also the
  last step has its span.
- `docs/how-to/run-statistics.md` has the phases and the metrics.
- A count without DuckDB gives the same content for each of the 92 runs.
- A replay of 20261220-225718, the run of #147, gives `explore` and then
  `confirm units` from decision 153 to the end. A replay of 20261222-010353
  goes from `explore` to `harvest` with decision 229.
- The old runs have no such attributes. So they have no time for the phases in
  the map sync, and the first full device run with this code must show them.

The response time of a gesture has no definition until #136 gives the data.
No record and no span has it today, so it is not in `inputs/`.

The user asked for LLM metrics from new log records or from the LLM spans, and
to tell apart the purpose, the model and the provider of a call. The spans have
all of it, with one exception: a call to a local model did not tell its
provider. The `llm` span of the Ollama reader now has `gen_ai.provider.name`.

- In each of the 68 runs with an `llm` span, the count of these spans is the
  count of usable and unusable answers in the log.
- Each of the 55,292 calls has one `llm` span with one span of the SDK in it.
  No call failed in these runs. A unit test shows that a failed call has a
  span.
- Each call of the runs from 20261220 on is in a `cycle` span, and no two
  calls overlap. So the loop waits for each call.
- A count without DuckDB gives the same LLM metrics for each run.

Result of the check on the 91 runs that ended and have a commit without
uncommitted changes:

- Each of them has the records of all base metrics except the LLM metrics.
- 22 of them have no `spans.jsonl`, because they are from before the tracing.
  Their LLM metrics are unknown.
- 20261218-002807 has no plan records, so a metric that reads them is unknown
  for this run. Before the check it counted as a run that did not trigger.
- `camera_room` is only in the log of c2d1d8d. 3aafe0f calculates the room from
  `places` and `borders`, which each run logs. The user rejected the field in
  the log, so a metric of #142 must use `places` and `borders`.

A trial of these definitions gives the same numbers as the first trial for
5b62fcd. `p_fixed` gives 0.976 and 0.910 for the counts of #140. `run_minutes`
differs from `seconds` in `run.json` by at most 0.02 min.

## Facts found

Source: the 97 runs from 20261206-025452 to 20261223-084230 in `data/runs`.

### Versions and environment

- Each run has the short commit. 7 runs are `-dirty`, and their changes are
  not saved. a57f1d2 has 10 runs and is on no branch, so git can delete it.
- 64 runs have the version of the device service. 18 runs used the service
  and have no version. 15 runs do not record how they reached the phone.
- The game version is 2.8.1 in 15 runs and 2.9.0 in 82 runs. The game can
  also load new data with the same version (#146). No way to read the version
  of that data is known.
- No run of these records the platform. Each of the 67 runs with a serial used
  R5CRC37JBYJ.

### Result of a run

- `exit_code` is 1 or null in each `run.json`, also for a complete survey.
- The reason of the stop is only in `results.tsv` of the round directories in
  `data/experiments`. It covers 81 of the 97 runs.

### Data to load

- `run.log` has 3.0 GB in total. Without the `plan input` records it has
  281 MB. This is small for DuckDB.
- `data/experiments` holds 28 copies of runs with the same `run.log`. A load
  of all of `data/` counts them twice.
- 108,944 records of `ggge_ai_2.agent.loop.cycle` have the monotonic clock in
  `time`, and all other records have the epoch.
- 27 runs have no trace ID, so nothing links them to `spans.jsonl`.
- Only the newest 20 runs keep `stream/`. A replay of a parser change needs
  these frames.

### Trial of the use, with 5b62fcd as fix A

One DuckDB query over all runs in `data/runs` took about 2 s. It compares the
runs of game 2.9.0 through the service, without the `-dirty` runs.

| | Runs | Complete | Median min | Steps | Swipes | LLM calls |
|---|---|---|---|---|---|---|
| Without A | 47 | 70% | 62.3 | 1233 | 330 | 1050 |
| With A | 28 | 86% | 59.0 | 1241 | 347 | 918 |

The medians are of the complete runs.

- The LLM calls did not fall because of A. The calls that went away are the
  `llm answer` records, and de2f9ea came between the two groups. So a
  base metric shows a side effect, and does not prove that A works.
- Ancestry misses a change that was done again. 3aafe0f repeats c2d1d8d and
  does not contain it. The issue must list each commit of the change.
- The logs have no response time of a gesture. The time from the gesture to
  the still screen is 0.42 s in each version, because the agent waits 0.4 s
  before the first frame. #136 covers the response time.
- SQL cannot find the trigger of c2d1d8d, because the log does not hold the
  target of the planner.
- The metric of #148 is not settled, and it is not in this branch.

### Confidence

- The user asked for the full reasoning, from the old failure rate to the
  decision, in English and in Chinese. It is in
  `docs/explanation/change-confidence.md` and `change-confidence.zh-TW.md`.
- #140 has the method: Beta(9, 14) from 8 errors in 21 runs, then 0 errors in
  9 runs, a Bayes factor of 40.5 and P(fixed) 0.976 for a prior of 0.5. The
  numbers were computed again and agree.
- A review by the user on 2026-12-23 gave these rules. The confidence is
  unknown when no run without the change failed. A high P(fixed) alone does
  not close an issue. A run that stopped early has no result, except when it
  failed before.
- The last rule matters for the real runs. In the two groups that git gives
  for 5b62fcd, with `terrain tap failed` as the failure, 12 of the 22 old runs
  without a failure stopped early, after 28 min in the median. A complete run
  takes 62 min.
- The method does not use the trigger. For c2d1d8d (#142) it gives P 0.92 with
  all 7 runs, and 0.83 with the 4 complete runs.
- In these 4 runs the change never took effect. A replay called
  `move_to_box_place` 127 times and compared the result with and without
  `_within_room`. The room excluded a move in 86 calls and changed 0 results.
  So the runs give no evidence, and P stays at the prior.
- Not verified: the same count on runs that must trigger. The runs of c48e169
  have no `camera_room` in the log, so the room must be estimated first.
- 3 of the 7 runs of c2d1d8d stopped with no new unit visit for 15 min. Of the
  19 runs of 8f49db1 and c48e169 with a stop reason, 1 stopped on a stall. The
  cause is not known.

## Environment of a run, requirement 9 (built)

- The device service has the call `GetEnvironment`. Its answer has 25 fields:
  the version of the service, the platform, the game version, and the
  parameters. The contract is `proto/ggge/device/v1/device.proto`, and
  `docs/spec/device-service-protocol.md` has the rules.
- Only the platform kind cannot come from the connection, because an emulator
  can hide itself. The service has the required option `--platform-kind`.
- `run_loop_v2.py` writes the answer as it is, and the version of the script,
  to `run.log` and to `environment` in `run.json`. It does not start when the
  service has no such call.
- `run_stats.py` reads the platform from there and keeps a phone and an
  emulator apart.
- Checked on the phone on 2026-12-23, through a second service on a separate
  socket: 25 fields in 0.36 s, with no phone session. A full device run with
  the new service is not done. The service that runs now must be built again
  and restarted first.

## Proposals, not confirmed

- A run where the target did not trigger is no evidence for or against the
  change.
- For a planner change, the target triggers when the old code and the new code
  decide differently on the same log.
- Runs of different platforms, game versions, stages or paths to the phone do
  not go into one rate.
- A fact that a run did not record shows as unknown.
- A change can have more than one commit, because a change can be done again on
  a new branch, as c2d1d8d will be.

## Open questions

1. Is 0.95 the correct level of confidence? The user set it on 2026-12-23 as a
   starting choice. The share of closed issues where the failure returned tells
   if it must change.
2. Which failure rate is acceptable in a closed issue?
