# The options of the stage run

> Type: spec—the authoritative description of an implemented mechanism. Change it together with
> the options of `scripts/run_loop_v2.py`.

```bash
uv run python scripts/run_loop_v2.py --stage STAGE [options]
uv run python scripts/run_loop_v2.py --survey-stage STAGE [options]
```

Start the run on any screen that the agent knows. The run finds the stage in the lists and enters
it. It always gives up a battle that is open at the start, also a battle of the same stage.
Give `--stage` or `--survey-stage`. The run accepts only one of them.

## Stage and survey

| Option | Default | Effect |
|---|---|---|
| `--stage STAGE` | none | Clear the stage. The run completes when it is back on the stage list. The value is the id of the stage that the run enters, for example `story-1-1-hard`: the place of the series in the list, the number of the stage, and the difficulty. With an id of another form, the run logs a warning and does not look for the stage. |
| `--survey-stage STAGE` | none | Survey the stage, and complete when the map sync ends. The value has the same form as for `--stage`. The run always surveys, also when the store has data for the stage. It then stops and leaves the battle open. |
| `--resurvey` | off | Survey the stage again when the store has its data. `--survey-stage` always does this. |
| `--auto-checked` | off | Start on the overview of a stage in progress, and stay in that battle. The run does not check its stage. First turn AUTO off by hand. |

## Phone

| Option | Default | Effect |
|---|---|---|
| `--device adb\|service` | `adb` | Reach the phone with adb directly, or through the device service. The service must run. |
| `--serial SERIAL` | `R5CRC37JBYJ` | The adb serial of the phone. With `--device service`, the service selects the phone. |
| `--device-socket PATH` | `$XDG_RUNTIME_DIR/ggge-device.sock` | The Unix socket of the device service. Without `XDG_RUNTIME_DIR`, the directory is `/tmp`. |

## Models and screens

| Option | Default | Effect |
|---|---|---|
| `--llm-config PATH` | `config/llm.yaml` | The models of the interpreter and of the text reader. |
| `--stages PATH` | `assets/ui_stages/stages.json` | The chart of the UI screens. It is not a list of stages. |

In the file of `--llm-config`, `use.interpreter` and `use.text_reader` each give a list of model
names. The first name is the model of that use, and the other names are its fallbacks.
`docs/spec/llm-contract.md` gives the details. The former options `--text-reader` and
`--interpreter` do not exist.

## Records

| Option | Default | Effect |
|---|---|---|
| `--keep-frames` | off | Also keep each frame that the interpreter reads, and its capture time, in `stream/`. |
| `--trace-plans` | off | Write the input and the output of each plan step to `run.log`. |
| `--otlp-endpoint HOST:PORT` | none | Also send the spans to this OTLP gRPC endpoint, for example `localhost:4317`. |

The run always keeps the frame of each cycle, without loss, in `frames/`.

The run always writes `spans.jsonl`, also without `--otlp-endpoint`. `docs/spec/run-data.md`
gives the files of a run.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The run completed. With `--survey-stage`, this does not tell that the data is complete: read `complete` and `missing` in `survey_result.json`. |
| 1 | The run stopped before its end, for example on Ctrl-C or when it found no next step. An exception also gives this code. |
| 2 | An option or a check at the start failed. |

## Environment

| Variable | Use |
|---|---|
| `ANTHROPIC_API_KEY` | Necessary only when the run asks a model of Anthropic. |
| `GGGE_DATABASE_URL` | The database of the stage store. The code has a default for the local database. |

## Checks at the start

The run checks the first model of the interpreter and the first model of the text reader. It
looks for the API key of Anthropic, or for the model in the list of the local server. When a
check fails, the run prints the reason and ends with exit code 2, before it makes a run
directory. The run does not check the fallbacks.
