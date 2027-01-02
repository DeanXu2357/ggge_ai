# Review a stage run

> Type: how-to—must match the current workflow

The script `scripts/analyze_run.py` writes review pages for one run of
`scripts/run_loop_v2.py`. The stage run does not start the analysis. You
start it yourself, after the run or at the end of a pipeline.

## Before the run

The analysis needs the plan trace. Start the run with `--trace-plans`.
The pages show the frames of `frames/`, so do not delete `frames/` before
the analysis. The analysis does not need `--keep-frames`.

## Analyze while the run goes on

Send the output of the run into the analysis:

```sh
uv run --python 3.12 python scripts/run_loop_v2.py --stage story-1-1-hard \
    --trace-plans 2>&1 \
  | uv run --python 3.12 python scripts/analyze_run.py
```

The analysis prints each line of the run. When the run prints
`run directory: ...`, the analysis starts on that directory. Ctrl-C
stops the run only; the analysis then reads the run directory and
writes the pages.

## Analyze a finished run

```sh
uv run --python 3.12 python scripts/analyze_run.py data/runs/<timestamp>
```

## Output

The analysis writes these files in the run directory:

- `analysis.html`: one row for each cycle. The row shows the frame with
  the gesture, the units and the tap mark; the screen and the
  expectation; the step; the map judgment with the next exploration
  move of the planner; and the flags. A check box hides the rows without
  flags.
- `analysis.json`: the same rows as data.
- `analysis/`: the frames of the rows.

The analysis flags these events:

- `unexpected screen`: the screen after the step is not one that the
  step expected.
- `outside candidates`: the interpreter found a screen outside the
  candidates.
- `same step N times`: the same step and gesture, N cycles in a row.
- `swipe reversed N times`: N survey swipes in a row, each against the
  direction of the swipe before it.
- `view joins nothing`: the newest view joins no other view.
- `tap on (x, y) read mark ...`: the reading after a tap on an empty cell
  does not show the mark on that cell.
- `replay differs`: the replayed survey step is not the logged step.

## Determinism

The analysis reads only the run directory. It replays the map sync
planner on the traced map readings, with the seed of the run log. The
same run directory and the same code give the same files. The page
shows the code version of the run and the code version of the
analysis. When the two differ, a `replay differs` flag can come from the
code change and not from the run.

An older run log has pickled readings and no seed in its stage line.
The analysis does not read such a run.

Runs recorded at or before commit `d815be0` predate `decisions.jsonl`
and the split `mapgeom` / `map_assembly` contract. Replaying those runs
on later code is not supported; check out `d815be0` or earlier to read
them.

Known limit: the replay of the map sync planner does not follow the
run. In the runs of 2026-12-06, the replayed step differs from the
logged step from frame 42, and most cycles then show `replay differs`.
The cause is not known. The plan trace also holds no unit detail
readings, so the replay cannot follow a unit visit. Until this is
fixed, use the logged steps and the frames of the page, not the
replayed steps. To see what the current code decides in the states of
the run, use a follow replay (next section).

The analysis replays every survey step and joins all views again at each
step. A run of 100 survey steps takes about four minutes.

## Follow a run with the current planner

A follow replay gives the decision of the current map sync planner in
each state of a past run. Use it to find the step where a bug starts,
or to check a fix on the run that showed the bug before you use the
device.

The replay of `analyze_run.py` gives the replayed steps to the planner.
After the first step that differs, the state of the planner and the
logged senses do not agree. A follow replay applies the logged step
each time, so the planner stays on the run.

The repository has no tool for this method. The method:

1. Read `run.log` of a run with `--trace-plans`. Make one sense for
   each `sense` record. The sense has the screen of the belief and the
   map reading of that frame, from the field `newest` of the `plan
   input` record of `MapSyncPlan`.
2. Make the planner with the seed of the `stage` record. Give it the
   history of the senses.
3. Before each map decision, copy the action state of the planner: the
   tap count, the pending tap, the live tap, the mark move, the last
   drag, the unit surveys, the terrain survey and the state of the
   random generator. Also record what the decision looks at, for
   example the shift of the view, the target and the move.
4. Compare the step and the gesture of the planner with the logged
   `plan output` record.
5. When they differ, put the copy back, then apply the logged step to
   the action state. For example, a logged swipe sets the last drag,
   and a logged tap on an empty cell sets the pending tap.
6. The trace has no unit detail readings, so the planner cannot see the
   end of a unit visit. Mark a unit as visited when the run logged its
   `ability list` or `ability list unread` record.
7. Write one row for each cycle: the logged step, the replayed step and
   the recorded values. The rows where the steps differ show the
   decisions that the code change makes.

To check a fix, run the replay from the worktree of the fix, and give
the absolute paths of the script and of the run directory. The replay
then uses the planner of the worktree.

Limits:

- The replay checks decisions only. The next sense is always the
  logged sense, so the replay does not show the camera or the game
  after a different step. Only a device run shows the effect of the
  different step.
- A new field in the action state of the planner needs a change in the
  copy and in the code that applies the logged step.

A local copy of the method is in
`data/experiments/issue-140-follow-replay/follow.py`. Git ignores
`data/`, so only the computer of the study has it. Some parts of it fit
only the runs of that study, for example a list of the units of one
stage and a patch for code version 7705748f. Run it from the root of a
checkout:

```sh
uv run python data/experiments/issue-140-follow-replay/follow.py \
    data/runs/<timestamp> <output directory>
```

It writes `<timestamp>.follow.cycles.jsonl` with one row for each cycle
(the fields `logged`, `replayed`, `level` and `explain`), and
`<timestamp>.follow.summary.json`.

Example: in run 20261221-235718, the terrain harvest moved the camera
left and right at random. A follow replay with the fix of that bug gave
a fixed move in each of the 17 states of the random moves.

## Draw the saved stage map

When a survey saves stage data, draw the saved map over the frames that
the survey saw:

```sh
uv run --python 3.12 python scripts/render_stage_map.py data/runs/<timestamp>
```

The run needs `--trace-plans` and its `frames/`, and the stage store
must run. The script writes these files in the run directory:

- `stage_map.html`: the saved map size and fields, the map image, and a
  table of the saved units with their name masks.
- `stage_map.png`: a mosaic of the top view of each cell, from the
  newest view that showed the cell. Red boxes are the saved units, green
  boxes are the units that the player controls, and orange diagonals are
  uncertain cells. A black cell is a cell that no view showed.
- `stage_map_plain.png`: the same mosaic without marks.

The page tells whether the replayed survey gives the same map size and
units as the store. The survey ends on a reading that the plan trace
does not hold, so the script reads that last frame again from
`frames/`. Add `--views` to print the shift and the units of each view
on the map.

## Compare the span times of runs

Each run writes its spans to `spans.jsonl` in the run directory. Each
loop cycle is one trace. To compare the time of the steps of runs, give
the run directories to the script:

```sh
uv run --python 3.12 python scripts/span_times.py \
    data/runs/<timestamp> data/runs/<timestamp>
```

The script prints one block for each run: the number of loop cycles,
the total seconds of each span name, and the total seconds of the LLM
calls. A span can hold spans of other names, so the totals of different
names overlap. A run without `spans.jsonl` gives a message, and the
script continues with the other runs.

Each line of `steps.jsonl` and each line of `run.log` in a cycle gives
the trace ID of that cycle. Use the trace ID to find the spans of one
step.

## View the spans in Jaeger

A run can also send its spans to a local Jaeger. The file
`spans.jsonl` does not change.

1. Download Jaeger one time. The binary goes to `tools/jaeger/`, and
   git ignores that directory:

   ```sh
   scripts/fetch_jaeger.sh
   ```

2. Start Jaeger. It keeps the spans in memory, and it receives OTLP
   gRPC on port 4317:

   ```sh
   tools/jaeger/jaeger
   ```

   When another program uses port 4317, give Jaeger a different port:

   ```sh
   tools/jaeger/jaeger \
       --set=receivers.otlp.protocols.grpc.endpoint=127.0.0.1:14317 \
       --set=receivers.otlp.protocols.http.endpoint=127.0.0.1:14318
   ```

3. Start the run with the endpoint of Jaeger:

   ```sh
   uv run --python 3.12 python scripts/run_loop_v2.py --stage story-1-1-hard \
       --otlp-endpoint localhost:4317
   ```

4. Open `http://localhost:16686` and select the service
   `ggge-ai-agent`. Each trace is one loop cycle.

When Jaeger does not run, the run continues and writes `spans.jsonl`.
The end of the run then waits about 7 seconds for the last send, and
the terminal shows an export error.

## Delete the old kept frames

The end of each run deletes `stream/` of each run before the newest 20
runs that kept frames. `docs/spec/run-data.md` gives the rule. To apply
the rule without a run, for example after you copy runs into
`data/runs/`:

```sh
uv run --python 3.12 python scripts/prune_runs.py --dry-run
uv run --python 3.12 python scripts/prune_runs.py
```

`--dry-run` names the directories and deletes nothing. `--keep N` keeps
the frames of the newest N runs.
