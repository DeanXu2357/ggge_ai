# #134 implementation plan

> Type: working—the task plan of #134; it follows the life of `issue-134-run-spans.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A device run writes its spans to `spans.jsonl` in the run directory, one trace for each loop cycle, and a script totals the span times of runs.

**Architecture:** A new package `ggge_ai_2.telemetry` holds the OTLP JSON file exporter, the tracer provider setup, and the logging filter. `Agent.run` opens one cycle span for each iteration as the current context. Wrappers set in `run_loop_v2.py` add the spans of the interpreter, the text reader, and the actuator. The LLM clients open an `llm` span around each request.

**Tech Stack:** Python 3.12, opentelemetry-sdk 1.46, opentelemetry-exporter-otlp-proto-common 1.46, protobuf `json_format`, pytest.

**Spec:** `docs/roadmaps/issue-134-run-spans.md`.

## Global Constraints

- Production code gets its tracer with `trace.get_tracer(__name__)` at module level. Only `start_tracing` sets the global provider.
- Without a configured provider, each span is a no-op and the agent behaves as before. `StepRecord.trace_id` is then `None`.
- Span names: `cycle`, `settle`, `capture`, `interpret`, `gesture`, `text_read`, `llm`.
- Resource attributes: `service.name` = `ggge-ai-agent`, `run.id`, `git.commit`, `stage.id`.
- Cycle attributes: `cycle` (from 1 in each `Agent.run()` call), `execution.id` (a `uuid4().hex` for each call), `frame_seq` (after the sense), `step` (when a step is taken).
- IDs in `spans.jsonl` are lowercase hex: 32 characters for a trace, 16 for a span. Enums are integers.
- Comments follow the "Code comments" section of `CLAUDE.md`.
- Each task ends with one commit. The message follows the `/commit-message` skill. Stop before each commit for the review of the user.

## Review Focus

1. A run that ends with Ctrl-C or an exception still flushes the last batch: `play()` shuts down the provider in its `ExitStack`. Test in Task 1 (`shutdown` writes the pending batch).
2. A cycle that returns early (goal reached, halt, unreachable goal) ends its span with the same trace ID in `steps.jsonl`. Test in Task 2.
3. An exception inside a cycle marks the cycle span as an error and propagates. Test in Task 2.
4. A text read or an LLM call that fails still ends its span. Test in Tasks 3 and 4.
5. A run directory without `spans.jsonl` (an old run) gives a clear message in the analysis script and does not stop the other runs. Test in Task 6.

---

### Task 0: Commit the design and the plan

- [ ] Commit `docs/roadmaps/issue-134-run-spans.md` and this plan, after user review.

### Task 1: OTLP JSON file exporter and tracer setup

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (`uv add opentelemetry-sdk opentelemetry-exporter-otlp-proto-common`)
- Create: `src/ggge_ai_2/telemetry/__init__.py`, `src/ggge_ai_2/telemetry/otlp_file.py`, `src/ggge_ai_2/telemetry/setup.py`
- Test: `tests/ggge_ai_2/unit/telemetry/__init__.py`, `tests/ggge_ai_2/unit/telemetry/test_otlp_file.py`

**Interfaces:**
- Produces: `class OtlpJsonFileExporter(SpanExporter)` with `__init__(self, path: Path)`; `def tracer_provider(path: Path, run_id: str, commit: str, stage: str) -> TracerProvider` (a `BatchSpanProcessor` on the exporter, no global change); `def start_tracing(path: Path, run_id: str, commit: str, stage: str) -> TracerProvider` (calls `tracer_provider` and sets it as the global provider).

- [ ] **Step 1: Write the failing tests** in `test_otlp_file.py`. Each test builds `tracer_provider(tmp_path / "spans.jsonl", "20261218-120000", "f82f4cba", "stage-1")`, makes spans with `provider.get_tracer("t")`, and calls `provider.shutdown()`.
  - `test_each_line_is_one_otlp_request_with_the_resource_of_the_run`: each line parses as JSON with `resourceSpans`; the resource attributes hold `service.name`, `run.id`, `git.commit`, `stage.id` with the given values.
  - `test_ids_are_lowercase_hex`: `traceId` matches `^[0-9a-f]{32}$`, `spanId` and `parentSpanId` match `^[0-9a-f]{16}$`, and a child has the `traceId` of its parent and `parentSpanId` = the parent `spanId`.
  - `test_enums_are_integers`: `kind` of a span is `1` (internal).
  - `test_shutdown_writes_the_pending_batch`: one span, no `force_flush`, `shutdown()`; the file has the span.
  - `test_the_file_parses_back_into_a_request`: `json_format.Parse` of a line with the IDs back in base64 gives an `ExportTraceServiceRequest` with the same span count (the form a Collector reads).
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/telemetry -q`. Expected: FAIL, module not found.
- [ ] **Step 3: Implement.** `export` calls `encode_spans(spans)`, then `json_format.MessageToDict(request, use_integers_for_enums=True)`, converts `traceId`, `spanId`, `parentSpanId` of each span and of each link from base64 to hex, and appends one line. It returns `SpanExportResult.SUCCESS`, or `FAILURE` on `OSError`.
- [ ] **Step 4: Run** the tests, `uv run pyright`, `uv run ruff check`. Expected: PASS, no errors.
- [ ] **Step 5: Commit** after user review.

### Task 2: One trace for each cycle

**Files:**
- Modify: `src/ggge_ai_2/agent/loop.py`, `src/ggge_ai_2/agent/runlog.py`
- Test: `tests/ggge_ai_2/integration/test_loop.py`, `tests/ggge_ai_2/unit/agent/test_runlog.py`, `tests/ggge_ai_2/spans.py` (new)

**Interfaces:**
- Consumes: none from Task 1 (tests use the SDK directly).
- Produces: `StepRecord.trace_id: str | None` (last field, 32 hex characters); `tests/ggge_ai_2/spans.py` with `def recorded_spans() -> InMemorySpanExporter`. It sets a global `TracerProvider` with a `SimpleSpanProcessor` once for each process, clears the exporter, and returns it.

- [ ] **Step 1: Write the failing tests** in `test_loop.py`, with `exporter = recorded_spans()`:
  - `test_each_cycle_is_one_trace_with_its_number`: a run of two cycles to `DONE`; two `cycle` spans with different trace IDs, `cycle` 1 and 2, and one `execution.id`.
  - `test_the_cycle_span_gives_the_frame_and_the_step`: `frame_seq` = the seq of the settled frame, `step` = the step name.
  - `test_settle_and_capture_are_children_of_the_cycle`: each `settle` span has the cycle span as parent; each `capture` span has the trace ID of its cycle.
  - `test_two_runs_have_two_execution_ids_and_count_from_one`: two `Agent.run()` calls; each starts at `cycle` 1 with its own `execution.id`.
  - `test_steps_jsonl_gives_the_trace_id_of_the_cycle`: with a `RunLog`, each line has `trace_id` = the trace ID of its cycle span, in hex. This includes the cycle that returns `DONE` early.
  - `test_an_exception_in_a_cycle_marks_its_span_as_an_error`: an actuator that raises `RuntimeError`; the error propagates, and the cycle span has status `ERROR`.
  - In `test_runlog.py`, `entry()` gives `trace_id="0" * 32`; the line holds it.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/integration/test_loop.py tests/ggge_ai_2/unit/agent/test_runlog.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** In `Agent.run`: one `execution_id = uuid4().hex` and a local counter; wrap the loop body in `tracer.start_as_current_span("cycle", attributes=...)`. In `Agent.sense`: a `settle` span from the start to the still window. In `Agent._capture`: a `capture` span. In `_record`: `trace_id` from `trace.get_current_span().get_span_context()`, `None` when not valid; set `frame_seq` and `step` on the current span.
- [ ] **Step 4: Run** the full test files, pyright, ruff. Expected: PASS.
- [ ] **Step 5: Commit** after user review.

### Task 3: Spans of the interpretation, the gesture, and the text read

**Files:**
- Create: `src/ggge_ai_2/interpreter/traced.py`, `src/ggge_ai_2/actuator/traced.py`, `src/ggge_ai_2/textreader/traced.py`
- Test: `tests/ggge_ai_2/unit/interpreter/test_traced.py`, `tests/ggge_ai_2/unit/actuator/test_traced.py`, `tests/ggge_ai_2/unit/textreader/test_traced.py`

**Interfaces:**
- Produces: `TracedInterpreter(inner: Interpreter, role: str)`, span `interpret` with `interpreter.role` and `frame_seq`; `TracedActuator(inner: Actuator)`, span `gesture` with `gesture.kind` (`tap`, `swipe`, `key`); `TracedTextReader(inner: TextReader)`, span `text_read` with `text.op` (`read` or `to_chinese`) and `text.kind` for `read`. Each is a frozen dataclass that satisfies its protocol.

- [ ] **Step 1: Write the failing tests**, one file for each wrapper, with `recorded_spans()`: the wrapper returns what the inner returns; one span with the name and the attributes above; when the inner raises (`TransitionFrame`, `GestureBlocked`, `RuntimeError`), the exception propagates and the span ends. `TransitionFrame` and `GestureBlocked` are a normal flow, so the span status stays `UNSET` for those two.
- [ ] **Step 2: Run** the three files. Expected: FAIL, module not found.
- [ ] **Step 3: Implement** the three wrappers with `start_as_current_span`. Pass `record_exception=False, set_status_on_exception=False` and handle the two normal-flow exceptions; mark other exceptions as `ERROR`.
- [ ] **Step 4: Run** the tests, pyright, ruff. Expected: PASS.
- [ ] **Step 5: Commit** after user review.

### Task 4: Spans of the LLM calls

**Files:**
- Modify: `src/ggge_ai_2/interpreter/llm.py`, `src/ggge_ai_2/textreader/claude.py`, `src/ggge_ai_2/textreader/ollama.py`
- Test: the existing test files of the three modules (find them with `grep -rl "LlmInterpreter\|ClaudeTextReader\|OllamaTextReader" tests`)

**Interfaces:**
- Produces: span `llm` around each request, with `llm.model` and `llm.caller` (`interpreter`, `text_reader`).

- [ ] **Step 1: Write the failing tests**: with a fake client or the existing fake `post`, each call gives one `llm` span with the model; a request that raises `anthropic.APIError` (Claude) or `URLError` (Ollama) still ends the span with status `ERROR`, and the reader still returns `None` as before.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the span around `messages.create` and around the Ollama `post`.
- [ ] **Step 4: Run** the tests, pyright, ruff. Expected: PASS.
- [ ] **Step 5: Commit** after user review.

### Task 5: Turn the spans on in the loop script

**Files:**
- Create: `src/ggge_ai_2/telemetry/log_filter.py`
- Modify: `scripts/run_loop_v2.py`
- Test: `tests/ggge_ai_2/unit/telemetry/test_log_filter.py`

**Interfaces:**
- Consumes: `start_tracing` (Task 1); the wrappers (Task 3).
- Produces: `class TraceContextFilter(logging.Filter)`; inside a valid span it sets `record.trace_id` (32 hex) and `record.span_id` (16 hex), and outside a span it sets neither. It always returns `True`.

- [ ] **Step 1: Write the failing tests**: a record inside a span of `recorded_spans()` gets the two IDs of the span; a record outside gets neither.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the filter. In `run_loop_v2.py`: `configure_logging` adds the filter to the file handler; `play()` calls `start_tracing(run_dir / "spans.jsonl", run_dir.name, survey.code_version, survey.stage)` and registers `provider.shutdown` on its `ExitStack` first, so it runs last; `main()` wraps the primary and fallback interpreters in `TracedInterpreter(..., "primary")` and `TracedInterpreter(..., "fallback")`, the text reader in `TracedTextReader`, and `play()` wraps the actuator from `connect` in `TracedActuator`.
- [ ] **Step 4: Run** `uv run pytest -n 8 -q`, pyright, ruff. Expected: no new failure (the 8 known failures of `test_unit_panel.py` stay).
- [ ] **Step 5: Commit** after user review.

### Task 6: The span time script

**Files:**
- Create: `scripts/span_times.py`
- Modify: `docs/how-to/run-analysis.md` (one section on the script)
- Test: `tests/test_span_times.py`

**Interfaces:**
- Consumes: the file form of Task 1.
- Produces: `def span_totals(path: Path) -> dict[str, float]` (seconds for each span name); `def main(argv: list[str] | None = None) -> int`. The output has one block for each run: `run.id`, the number of `cycle` spans, the total of each span name, and the `llm` total.

- [ ] **Step 1: Write the failing tests**: a file from `tracer_provider` with two `cycle` spans of known start and end times and one `llm` span gives the exact totals; `main` on two run directories prints a block for each; a run directory without `spans.jsonl` prints a message for that run, the other runs still print, and the exit code is 1.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the script.
- [ ] **Step 4: Run** the tests, ruff. Expected: PASS.
- [ ] **Step 5: Commit** after user review.

### Task 7: Device run

- [ ] Ask the user for a device run with `--device service`. Check that `spans.jsonl` exists, that each span has the resource attributes, that `steps.jsonl` and `run.log` give the trace IDs, and run `scripts/span_times.py` on it and on one older run. Record the result in the design document.
