# Get the statistics of a change

> Type: how-to—must match the current workflow

`scripts/statistics/run_stats.py` tells how a change did in the device runs.
It finds each run that ran a version with the change, and compares these runs
with the runs without the change. The output is Markdown, so you can paste it
into the issue.

Read the result in this order:

1. The metric of the issue decides whether the change works.
2. The base metrics show side effects. They do not prove that the change
   works, because the runs also carry other commits. The table of the versions
   shows with which version a base metric moved.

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
- `identity.yaml` has the fields that tell the version and the environment of
  a run, and what occurs when a field is missing.

No calculation reads `spans.jsonl`. The `trace_id` of a record links it to its
spans, so you can find the place of a failure. A run from before
20261218-160101 has no `trace_id`.

An output that a run did not record shows as `-`, and is not a zero. Such a
run is not in the counts of `triggered` and `failed`, and thus not in the
confidence.

## Write the metric in the issue

Put one `sql` block in the body of the issue:

```sql
-- commits: 1a2b3c4
-- needs: plan output.step
select run,
       true as triggered,
       bool_or(step = 'map_sync_wait') as failed
from events
where event = 'plan output'
group by run
```

This example is for a change after which the map sync does not wait.

- Before you write the query, write in one sentence what the issue calls the
  failure. Then look in some runs if the query finds this failure, and not
  only an event that comes before it.
- `-- commits:` lists each commit of the change, with a comma between them.
  When you do the change again on a different branch, add the new commit. The
  new commit does not contain the old one, so the script cannot find it.
- The query gives one row for each run, with three columns. `triggered` is
  true when the situation that the change corrects occurred. `failed` is true
  when the failure occurred. A run without a row did not trigger.
- `-- needs:` names each record or field that the query reads from JSON, for
  example `act, plan input.newest.borders`. A name is a record, or a record
  and the path of a field. The needs of `base_metrics` need no line.
- Do not calculate a rate, a count or a confidence in the query. The shared
  definitions do this.
- The query can read only the tables below. It cannot read a
  file.
- When the log does not hold a fact that the metric needs, log the fact in the
  same change.

| Table | One row for each | Columns |
|---|---|---|
| `runs` | run | `run`, `version`, `has_change`, `game_version`, `path`, `stage`, `platform`, `service_version`, `model` |
| `base_metrics` | run | `run` and each base metric |
| `events` | log record | `run`, `event`, `logged_at`, `cycle_at`, `step`, `gesture`, `trace_id`, `record` |

`record` is the full log record as JSON. A `plan input` record is there
without `belief` and `readings`.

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
stages or kinds of platform, phone or emulator. It leaves out a run with
uncommitted changes and a run that did not end, and it names each of them.

The device service gives the platform, and a run from before that has none.
Such a run counts as a run on a phone, and its model shows as unknown.

## Change or add a calculation

Each calculation is in one SQL file. The directory is its category:

| Directory in `scripts/statistics/` | Holds |
|---|---|
| `inputs/` | the records and the fields that a run must have |
| `sources/` | the tables that hold the run logs |
| `metrics/` | the base metrics |
| `confidence/` | the probability that a change works |

To add a base metric, add a file to `metrics/`. The file creates a view with
the name of the file, with the column `run` and one row for each run. The
script then shows each other column: the share of the runs for a boolean, and
the median of the complete runs for a number.

The first line of the file is `-- needs:`, with each record or field that it
reads. Add a new name to `inputs/run_log.yaml` also. A test fails when the
needs and the inputs are different.

The line `statistics:` of the output is the commit of these files. Two results
with a different commit can use different calculations.

Warning: do not put an `__init__.py` in `scripts/statistics/`. The directory
then hides the `statistics` module of Python from each script in `scripts/`.
