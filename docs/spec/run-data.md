# Run data

> Type: spec—the authoritative description of an implemented mechanism or format

`scripts/run_loop_v2.py` writes the data of each run in one run
directory, `data/runs/<YYYYMMDD-HHMMSS>/`. The name is the local time
when the run started. This document gives the kept frames
of a run.

## Kept frames: `stream/`

With `--keep-frames`, `stream/` keeps each frame that the interpreter
reads, as `<seq>.png`. The run writes a frame one time, also when the
interpreter reads it again. The run does not keep the other frames of
the stream.

`stream/frames.csv` has one row for each kept frame: `seq` and
`captured_at`. `captured_at` is the capture time in seconds on the host
monotonic clock.
