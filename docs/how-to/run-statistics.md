# Get the statistics of a change

> Type: how-to—must match the current workflow

`scripts/statistics/run_stats.py` tells how a change did in the device runs.
It puts each run in one of two groups, the runs that contain the change and the
runs without it, and compares the two groups. The output is Markdown, so you
can paste it into the issue.

Read the result in this order. The skill `change-confidence` in
`.claude/skills/` has the steps, and tells what to do when one of them fails.

1. The table of the samples tells if the two groups can be compared.
2. The metric of the issue decides whether the change works.
3. The base metrics show side effects. They do not prove that the change
   works, because the runs also carry other commits. The table of the versions
   shows with which version a base metric moved.
4. The content tells how far each run came and what it read. A run that
   stopped shows the phase where it stopped.

## Read the confidence

| Line of the report | Tells |
|---|---|
| `confidence that the failure is fixed` | the probability that the failure does not occur again, for two priors. One failure with the change makes it 0 |
| `confidence that the failure rate is lower` | the probability that the failure is less frequent with the change, also when it still occurs. Compare it with the prior after it, which is the value without a run with the change |
| `failure rate with the change` | the upper limit of the new failure rate, with a probability of 95% |
| `stopped early, but counted as a run without the failure` | how many runs without the failure have no result. The line shows only when there are such runs. Examine if the metric must give an empty `failed` for them |

The first two lines are `unknown` when no run without the change failed,
because the runs do not show that the failure exists.

`docs/explanation/change-confidence.md` has the reasoning, a table that tells
what to do for each result, and the calculation of each number. A Chinese
version is in `docs/explanation/change-confidence.zh-TW.md`.

## Check the records first

The statistics can use a run only when the run recorded what they read. Before
the device runs, check the code that you will run:

```sh
uv run python scripts/statistics/run_stats.py --check --issue NUMBER
```

| Part of the output | Tells |
|---|---|
| `needs`, `start option` | the records and the fields of each output, and the start option that a run needs to have them |
| `Current code` | each needed name that your working tree does not write. The exit code is then 1 |
| `Runs that recorded each output` | for each version, how many of its runs have the records |
| `Not recorded` | each run without the records, with the reason |

The check of the code looks only for the names in the source. It cannot see
if the code reaches the line, or if the type is correct. So do the check again
after the first run of a version, and read the row of this version.

The needs are in `scripts/statistics/inputs/`:

- `run_log.yaml` has the records of `run.log`, with the type of each field.
- `spans.yaml` has the spans of `spans.jsonl`, with the type of each
  attribute. The Anthropic SDK writes some of them, so the check looks for
  these names in the installed package. Do the check after an SDK upgrade.
- `survey_result.yaml` has the fields of `survey_result.json`. Only a run with
  the record `survey result` must have this file.
- `identity.yaml` has the fields that tell the version and the environment of
  a run, and what occurs when a field is missing.

The `trace_id` of a record links it to its spans, so you can find the place of
a failure. A run from before 20261218-160101 has no `trace_id` and no spans, so
it is not a sample.

An output that a sample did not record shows as `-`, and is not a zero. When
the metric gives an empty value for a sample, the sample is not in the counts
of `triggered` and `failed`, and thus not in the confidence.

## Write the metric in the issue

Put one `sql` block in the body of the issue:

```sql
-- contains: 1a2b3c4
-- needs: plan output.step, survey result
select run,
       true as triggered,
       case when bool_or(step = 'map_sync_wait') then true
            when bool_or(event = 'survey result') then false
       end as failed
from events
group by run
```

This example is for a change after which the map sync does not wait. A run
that stopped before its result, and did not wait until then, has an empty
`failed`.

- Before you write the query, write in one sentence what the issue calls the
  failure. Then look in some runs if the query finds this failure, and not
  only an event that comes before it.
- `-- contains:` tells how to divide the runs. A run has the change when its
  version contains the commit, and each other run is without the change.
  - When the change has more than one commit, give the last one.
  - When you do the change again on a different branch, add the new commit,
    with a comma between them. One of them in the version is sufficient.
- The query gives one row for each run, with three columns. `triggered` is
  true when the situation that the change corrects occurred. `failed` is true
  when the failure occurred. A run without a row did not trigger.
- Give an empty `failed` for a run that stopped before the situation was over,
  and did not fail until then. The run is then not in the counts. If it counts
  as a run without the failure, a change that makes runs stop looks good. When
  the situation was over before the stop, `failed` is false.
- `-- needs:` names each record or field that the query reads from JSON, for
  example `act, plan input.newest.borders`. A name is a record, or a record
  and the path of a field. The needs of `base_metrics` and `run_content` need
  no line.
- `-- spans:` names each span and attribute that the query reads, for example
  `llm[llm.caller]`.
- `-- result:` names each field of `survey_result.json` that the query reads,
  for example `stage.terrain`.
- A metric needs one or more of these three lines. A `?` after a name tells
  that a run can have no value there, and still counts.
- Do not calculate a rate, a count or a confidence in the query. The shared
  definitions do this.
- The query can read only the tables below. It cannot read a
  file.
- When the log does not hold a fact that the metric needs, log the fact in its
  own commit, before the change. Then do some runs of that version. Only these
  runs can be the samples without the change, because no older run has the
  record. When the change is already there, compare the old code and the new
  code in a re-execution of a recorded run. Do not put a `?` after the name to
  keep the older runs, because each of them can then count as a run without the
  failure.

| Table | One row for each | Columns |
|---|---|---|
| `runs` | run | `run`, `version`, `has_change`, `game_version`, `path`, `stage`, `platform`, `service_version`, `model`, `crash` |
| `base_metrics` | run | `run` and each base metric |
| `run_content` | run | `run` and each content metric |
| `events` | log record | `run`, `event`, `logged_at`, `cycle_at`, `level`, `step`, `gesture`, `trace_id`, `record` |
| `survey_results` | `survey_result.json` | `run`, `result` |
| `spans` | span | `run`, `name`, `trace_id`, `span_id`, `parent_id`, `seconds`, `attributes` |

`record` is the full log record as JSON. A `plan input` record is there
without `belief` and `readings`. `attributes` is a map of text, so convert a
number: `attributes['gen_ai.usage.input_tokens']::bigint`.

## Know which runs are samples

You do not select single runs. A run is a sample when it passes each step:

1. It has a version, a game version and a stage. It ended, had no uncommitted
   changes, and git knows its commit.
2. It has each record and each span that the metric of the issue and the base
   metrics need, and each field has the correct type. A record that does not
   occur in each run can be absent, when the code of the version writes it.
3. A sample with the change has the same environment.

The first table of the report counts the runs of each group that pass step 1,
and tells how many of them are samples:

| Column | Tells |
|---|---|
| `samples` | the runs that pass all steps |
| `wrong records` | the runs that fail step 2 |
| `other environment` | the runs that fail step 3 |

`Runs left out` lists each run that is not a sample, with the reason, and
tells for step 2 if the run has the change. Read this list before you use the
result:

- A run that stopped before its first gesture has no `act` record, so it is
  left out also. When there are many such runs with the change, the change can
  be the reason for the stop.
- When a run lacks a record that the metric can work without, put a `?` after
  the name in the metric.

The content and the tokens of the LLM are not necessary for a sample, because
older runs or a local model do not write them. They show as `-`.

git cannot tell these facts, so look at the table of the versions:

- A later commit removed the change. The version still contains the change.
- A version without the change has a different change for the same failure.
  The old failure rate is then too low.

## Read the content

`phase` is the last phase that the run reached:

| Phase | Starts with | The time is in |
|---|---|---|
| `entry` | the start of the run | |
| `map sync: explore` | the first step on the map | `explore_minutes` |
| `map sync: confirm units` | all four borders and each cell are known | `confirm_minutes` |
| `map sync: harvest` | each unit is known also. The map is then finished | the three parts below |
| `text` | the terrain and the units are read. The run waits for the texts that are not read yet | `text_minutes` |
| `result` | the survey wrote its result | |

The harvest does its work by turns, so its time has three parts:

- `terrain_minutes`: the taps on empty cells.
- `unit_detail_minutes`: the locks and the pages of the units.
- `harvest_move_minutes`: the moves of the camera and the waits. A move can go
  to a cell or to a unit, and the step does not tell which.

The planner writes its phase on the span `map_sync.decide` of each step, in
the attribute `map_sync.phase`. The `trace_id` of a step links it to this span,
so a metric can find the phase of each step.

When a run stopped in a phase, the time of this phase goes on to its last
record.

| Metric | Tells |
|---|---|
| `map_finished`, `harvested` | the run finished the map, and the harvest |
| `enemy_units`, `our_units`, `npc_allies` | the units that the run read, by the panel that opened them |
| `weapons`, `pilot_skills`, `mech_skills`, `pilot_abilities`, `mech_abilities` | what it read from these units. A second visit of a unit replaces the first |
| `terrain_cells` | the cells with a terrain. For a run that stopped in the harvest, the attribute `map_sync.terrain_cells` gives it, without the cells under the units |
| `missing` | the data that the survey did not read |
| `errors`, `warnings` | the log records of this level. A crash is an error also |

The table `terrain_kinds` gives the cells for each kind of terrain, and the
table `problem_kinds` gives each error and warning by its message.
`problem_kinds` also counts the runs that are not complete, because a problem
can be the reason for the stop.

A run from before the attribute `map_sync.phase` has no time for the explore
phase, the confirm phase, the terrain and the moves. Its `phase` comes from
the steps: `map sync: harvest` starts with the first unit that it opened, and
all steps on the map before that show as `map sync: explore`.

## Read the LLM metrics

The LLM metrics come from the spans. The log has a record only for a usable
answer, and has no time for a call of the interpreter.

| Metric | Tells |
|---|---|
| `llm_calls` | all calls, also the failed calls |
| `llm_unusable` | the calls that gave no usable answer: a failed call, or an answer that the code refused |
| `llm_minutes` | the total time of the calls. The text reader reads during the survey and can make calls at the same time, so this time is not a part of `run_minutes` |
| `llm_input_tokens` | all input tokens, also those from the cache |
| `llm_cached_tokens` | the part of `llm_input_tokens` that came from the cache |
| `llm_output_tokens` | the output tokens |

A run where a local model answered some calls has no tokens, because only the
Anthropic SDK records them.

The table `llm_requests` gives the parts of these metrics, with one row for
each purpose, provider and model, without and with the change:

| Column | Tells |
|---|---|
| `purpose` | `read` with the kind of text (`name`, `text`, `chip`, `logo`), `to_chinese` for the name of a series, or `interpreter` for the name of a screen |
| `provider` | the service that got the call, for example `anthropic`, `llama-swap` or `ollama` |
| `model` | the model that the call asked for |
| `runs` | how many of the complete runs made such calls. The medians are of these runs only |
| `median_s`, `p95_s` | the time of one call. It includes the retries of the SDK |

Compare the time of a call in this table and not in total: a logo takes three
times as long as a name, so a total moves when the mix of the purposes moves.
`llm_unusable` has no parts, because the log does not tell the purpose of an
answer.

## Run the script

```sh
uv run python scripts/statistics/run_stats.py --issue NUMBER
```

To try a metric before you put it in the issue, give a file:

```sh
uv run python scripts/statistics/run_stats.py --metric metric.sql
```

In a worktree, add `--runs` with the path of `data/runs` in the main checkout.

The script does not mix runs of different game versions, paths to the phone,
stages or kinds of platform, phone or emulator.

The device service gives the platform, and a run from before that has none.
Such a run counts as a run on a phone, and its model shows as unknown.

## Change or add a calculation

Each calculation is in one SQL file. The directory is its category:

| Directory in `scripts/statistics/` | Holds |
|---|---|
| `inputs/` | the records, the spans and the fields that a run must have |
| `sources/` | the tables that hold the run logs, the spans and the survey results |
| `metrics/` | the base metrics |
| `content/` | the phase that a run reached, and what it read |
| `breakdowns/` | the parts of a metric |
| `confidence/` | the probability that a failure is fixed or less frequent |

To add a base metric, add a file to `metrics/`. The file creates a view with
the name of the file, with the column `run` and one row for each run. The
script then shows each other column: the share of the runs for a boolean, and
the median of the complete runs for a number. A file in `content/` has the
same form, and the report also shows its values for each run with the change.

A file in `breakdowns/` creates a view with one row for each run and part. Each
text column is a part of the name, and each number shows as a median. The
medians are of the complete runs. With the line `-- runs: all`, they are of all
runs.

The file starts with one or more of the lines `-- needs:`, `-- spans:` and
`-- result:`, with each name that it reads. Add a new name to `inputs/` also.
A test fails when the needs and the inputs are different.

The line `statistics:` of the output is the commit of these files. Two results
with a different commit can use different calculations.

Warning: do not put an `__init__.py` in `scripts/statistics/`. The directory
then hides the `statistics` module of Python from each script in `scripts/`.
