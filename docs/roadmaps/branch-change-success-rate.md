# Track the success rate of each change

> Type: working—dies with branch `change-success-rate`; deleted after user approval before the closing merge

**Goal:** the user sees the success rate of each change across all device runs,
and decides from it, with a known confidence, whether to apply the change.

A list of which change ran in which run is a means. On its own it does not
meet the goal.

**Branch:** `change-success-rate`, from `dev` at 10b0e31.

**Status:** the shared calculations are built in `scripts/statistics/`. The
`GetEnvironment` call of requirement 9 is not built.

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
   connects to the service, it logs all of them and its own version.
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
  `metrics/` and `confidence/`. `run_stats.py` finds the runs of a change and
  prints the result. `docs/how-to/run-statistics.md` tells how to use it.
- The records come before the calculations. `inputs/` declares each record and
  field that the statistics read, and each SQL file names its needs.
  `run_stats.py --check` compares them with the current code and with each
  run. An output that a run did not record is unknown, not 0.
- The issue of a fix holds only its commits and one `select` that gives `run`,
  `triggered` and `failed`. The shared part computes all other values.

| Name | Gives | Definition |
|---|---|---|
| `runs` | one row for each run | version, has the change, game version, path to the phone, ended |
| `events` | one row for each log record | the epoch time and the monotonic time are two columns; the full record and the map reading are JSON |
| `completed` | base metric | the log has a `survey result` record |
| `run_minutes` | base metric | the time from the first to the last record |
| `steps` | base metric | the count of `act` records |
| `swipes` | base metric | the count of `act` records with a swipe |
| `llm_text_calls`, `llm_screen_calls` | base metrics | the counts of `text read` and of `llm answer` |
| `cycles`, `cycle_median_s`, `cycle_p95_s` | base metrics | the count of cycles, and the time from one cycle to the next |
| `p_works` | macro | the method of #140, on the runs where the target triggered |

The response time of a gesture has no definition until #136 gives the data.
No record and no span has it today, so it is not in `inputs/`.

Result of the check on the 90 runs that ended and have a commit without
uncommitted changes:

- Each of them has the records of all base metrics.
- 20261218-002807 has no plan records, so a metric that reads them is unknown
  for this run. Before the check it counted as a run that did not trigger.
- `camera_room` is only in the log of c2d1d8d. 3aafe0f calculates the room from
  `places` and `borders`, which each run logs. The user rejected the field in
  the log, so a metric of #142 must use `places` and `borders`.

A trial of these definitions gives the same numbers as the first trial for
5b62fcd. `p_works` gives 0.976 and 0.910 for the counts of #140. `run_minutes`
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
- No run records the platform. One adb call gives it.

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

- #140 has the method: Beta(9, 14) from 8 errors in 21 runs, then 0 errors in
  9 runs, a Bayes factor of 40.5 and P(fixed) 0.976 for a prior of 0.5. The
  numbers were computed again and agree.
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

## Contract draft for requirement 9

Each fact that the service tells is one field, and the comment gives its
source. The script logs the message as it is, so the log has the same 25
fields. The version of the script is not in the message, because the script
reads it from git itself. The log record is
`{"script": {revision, time, modified}, "device_service": <Environment>}`.

```proto
service DeviceService {
  // The versions and the parameters of the environment. The service asks the
  // phone at each call, so the values are never older than the call. When the
  // phone does not answer, the call fails with UNAVAILABLE.
  rpc GetEnvironment(GetEnvironmentRequest) returns (Environment);
}

message GetEnvironmentRequest {
  string game_package = 1;            // the service knows no game, so the client names it
}

message Environment {
  ServiceVersion service = 1;
  PlatformVersion platform = 2;
  GameVersion game = 3;
  EnvironmentParameters parameters = 4;
}

message ServiceVersion {
  string contract_version = 1;
  Build build = 2;                    // revision, time, modified
  string scrcpy_server_version = 3;
}

enum PlatformKind {
  PLATFORM_KIND_UNSPECIFIED = 0;
  PLATFORM_KIND_PHONE = 1;
  PLATFORM_KIND_EMULATOR = 2;
}

message PlatformVersion {
  string serial = 1;
  PlatformKind kind = 2;              // ro.kernel.qemu and ro.boot.qemu
  string manufacturer = 3;            // ro.product.manufacturer
  string model = 4;                   // ro.product.model
  string hardware = 5;                // ro.hardware
  string android_version = 6;         // ro.build.version.release
  uint32 android_sdk = 7;             // ro.build.version.sdk
  string build_fingerprint = 8;       // ro.build.fingerprint
}

message GameVersion {
  string package = 1;
  string version_name = 2;            // versionName of dumpsys package
  int64 version_code = 3;             // versionCode of dumpsys package
  string updated_at = 4;              // lastUpdateTime of dumpsys package, in phone local time
}

enum GesturePath {
  GESTURE_PATH_UNSPECIFIED = 0;
  GESTURE_PATH_SCRCPY = 1;
  GESTURE_PATH_ADB = 2;
}

message EnvironmentParameters {
  uint32 display_width = 1;           // wm size, in the natural orientation of the phone
  uint32 display_height = 2;
  uint32 display_density = 3;         // wm density
  StreamConfig stream = 4;            // codec, bit_rate, max_size
  GesturePath gesture_path = 5;       // --gesture
  int64 offset_window_ns = 6;         // --offset-window
}

// Already in the contract:
// Build { revision, time, modified }
// StreamConfig { codec, bit_rate, max_size }
```

`kind` can be wrong on an emulator that hides itself. `model`, `hardware` and
`build_fingerprint` let the user see that later.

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

1. How much confidence is enough to apply a change?
2. Which runs are the baseline of a change: only the runs of the version just
   before it, or all runs without it?

## Mismatches found in the device service

- `device/internal/adb/adb.go:47`: the comment says that `Start` starts the
  command. It only builds the command, and `connector.go:104` starts it.
- `device.proto:45` and `:159`: `screen_width`, `screen_height` and `Point` say
  screen pixels. The values are pixels of the video, which are the same only
  with `--max-size 0`.
