# Run data

> Type: spec—the authoritative description of an implemented mechanism or format

`scripts/run_loop_v2.py` writes the data of each run in one run
directory, `data/runs/<YYYYMMDD-HHMMSS>/`. The name is the local time
when the run started. This document gives the metadata file of a run,
the kept frames, and the rule that deletes the old kept frames.

## Metadata: `run.json`

`run.json` gives the facts of a run that the logs do not give. The run
writes the file when it starts, and again when it ends. When the
process stops before the second write, for example on `SIGKILL`,
`ended_at` stays `null`.

| Field | Type | Value |
|---|---|---|
| `run_id` | string | The name of the run directory. |
| `started_at` | string | The start time, in ISO 8601 with the UTC offset. |
| `ended_at` | string or null | The end time, in ISO 8601 with the UTC offset. `null` while the run continues. |
| `seconds` | number or null | The time from `started_at` to `ended_at`. |
| `exit_code` | integer or null | The exit code of the script. `null` when an exception ended the run. |
| `error` | string or null | The type name of the exception that ended the run. |
| `command` | array of strings | The command line of the script (`sys.argv`). |
| `code_version` | string | The short commit of the project, with `-dirty` when tracked files had changes. |
| `app_version` | string | The `versionName` of the game app on the phone. With `--device service`, it comes from the service. |
| `stage` | string | The value of `--stage`. |
| `seed` | integer | The seed of the random numbers of the survey. |
| `device` | string | `adb` or `service`: the path to the phone. |
| `serial` | string | The value of `--serial`. |
| `service` | object or null | The device service. `null` when `device` is `adb`. |
| `environment` | object | The versions and the parameters around the run. |
| `llm_config` | object | The LLM config that the run used. A run from before this field does not have it. |

The run reads the `service` object with `GetStatus` before it opens the
control session:

| Field | Type | Value |
|---|---|---|
| `contract_version` | string | The contract version of the service. |
| `build_revision` | string | The git commit of the service binary. Empty when the binary was built outside a git checkout. |
| `build_time` | string | The time of that commit, in RFC 3339. |
| `build_modified` | boolean | `true` when the checkout had uncommitted changes at the build. |
| `codec` | string | The video codec of the stream, for example `h264`. |
| `bit_rate` | integer | The video bit rate of the stream, in bits per second. |
| `max_size` | integer | The longest video side in pixels. 0 is the full size. |

The `environment` object has two fields:

| Field | Type | Value |
|---|---|---|
| `script` | object | The checkout of the script: `revision` is the full git commit, `time` is the commit time in RFC 3339, and `modified` is `true` when tracked files had changes. |
| `device_service` | object or null | The answer to `GetEnvironment`, with each field and each field name of `Environment` in `proto/ggge/device/v1/device.proto`. `null` when `device` is `adb`. |

An enum value is its name in the contract, for example
`PLATFORM_KIND_PHONE`. A 64-bit number, such as `version_code`, is a string,
as in the JSON form of protobuf.

The `llm_config` object has two fields:

| Field | Type | Value |
|---|---|---|
| `path` | string | The value of `--llm-config`. |
| `content` | object | The whole content of the file at the start of the run, for example `use`, `models` and `text_reader_workers`. |

The API key is not in this file, because the client reads it from the
environment. Do not put a password in a `base_url`.

The second record of `run.log`, `environment`, has the same two fields. When
the service does not answer `GetEnvironment`, the run does not start.

## Kept frames: `stream/`

With `--keep-frames`, `stream/` keeps each frame that the interpreter
reads, as `<seq>.png`. The run writes a frame one time, also when the
interpreter reads it again. The run does not keep the other frames of
the stream.

`stream/frames.csv` has one row for each kept frame: `seq` and
`captured_at`. `captured_at` is the capture time in seconds on the host
monotonic clock.

## Retention

At the end of each run, `run_loop_v2.py` deletes `stream/` of each run
before the newest 20 runs that have `stream/`. All other files of a run
stay. Only a directory with a name of the form `YYYYMMDD-HHMMSS` is a
run. The rule does not touch other directories in `data/runs/`, and it
does not touch `data/experiments/`.

`scripts/prune_runs.py` applies the same rule on request.
`docs/how-to/run-analysis.md` shows the command.
