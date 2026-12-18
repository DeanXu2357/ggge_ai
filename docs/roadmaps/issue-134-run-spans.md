# #134: record the time of each step of a run as spans

> Type: working—the design and the progress of #134; delete it after user approval, before the merge that closes #134.

## 1. Intent

The agent records the time of each step of a run as OpenTelemetry spans in
the run directory. An analysis compares runs with these spans now, and a
trace backend can read the same file later. This gives #124 (a faster map
sync) and F1 of #112 a measured base.

## 2. Goals

- One device run writes `spans.jsonl` in its run directory, in the OTLP
  JSON form. A `BatchSpanProcessor` writes it from a background thread.
- Each loop cycle is one trace. The trace ID goes through the cycle from
  the start of the sense to the end of the record.
- The trace ID of the cycle is also in each line of `run.log` and in each
  entry of `steps.jsonl`, so a log line, a step, and a span link to each
  other.
- A script in `scripts/` takes one or more run directories and gives, for
  each run, the total time of each span name and of the LLM calls.

## 3. Non-goals

- The map sync phase. A phase covers many cycles, so a cycle trace cannot
  carry it. A later issue records it with a different method (user
  decision). Acceptance criterion 3 of #134 is met without the phase part.
- The recording ID. d562be6 removed the recording from the device service,
  so the resource has no recording attribute until the recording returns.
- Trace propagation to the Go device service. The user discusses it after
  the Python part is complete.

## 4. Approaches

- Chosen: one cycle root span per loop iteration in `Agent.run`, set as
  the current context. Child spans and log lines get the trace ID through
  `contextvars`. All work of one cycle runs on the main thread (the only
  other threads are the `KeptStream` writer and the gRPC reader), so the
  context does not break.
- Rejected: an agent-made cycle ID passed as an argument. It changes the
  signature of each call in the cycle, and OpenTelemetry already carries
  the context.
- Rejected: auto-instrumentation of the Anthropic client. It is not an
  official package, and it covers only the LLM calls.

## 5. Design

- Dependencies: `opentelemetry-sdk` and
  `opentelemetry-exporter-otlp-proto-common`. Version 1.46.2 resolves with
  `protobuf>=7.35`.
- Exporter: a `SpanExporter` encodes each batch with `otlp-proto-common`
  into an `ExportTraceServiceRequest`, converts it with `json_format`, and
  writes one line for each batch. `json_format` gives `traceId`, `spanId`,
  and `parentSpanId` in base64; the exporter writes them in hex, as OTLP
  JSON requires. The Collector receiver `otlpjsonfile` reads this form.
- Resource: `service.name`, `run.id` (the name of the run directory), the
  git commit (`code_version()`), and the stage.
- Cycle span: opened at the top of the loop body in `Agent.run`, with the
  attribute `cycle`. The attribute `frame_seq` is set after the sense
  returns. The `with` block closes the span on each `return` and `break`,
  and records an exception as the span error.
- Trace ID: the SDK makes a random W3C trace ID for each cycle. The agent
  does not make or count trace IDs. A later Go integration propagates this
  ID to the gRPC calls of the agent, and links a cycle to the frames of
  the service with span links.
- Cycle number: a counter local to one `Agent.run()` call, from 1. Numbers
  do not repeat in one call. Each call is a different execution (user
  decision). My call: each call also draws a random execution ID, and each
  cycle span carries it, so phase 1 and phase 2 of `play()` stay apart in
  one span file.
- Child spans: the interpretation, each LLM call, each text reader call,
  the wait for a still screen (the pair loop of `Agent.sense`), and the
  gesture. Wrappers set at composition in `run_loop_v2.py` add the spans
  of the interpreter, the LLM, the text reader, and the actuator, as
  `LoggedInterpreter` does for logs. The sense wait span is in
  `Agent.sense`.
- Planner spans (user request after the device run): wrappers at
  composition give a span to each call of the plan controller
  (`goal_reached`, `think`, `review`) and of its plan (`still_valid`,
  `next`), and to each `decide` of the map sync planner. The sub-plans
  inside `StagePlan` and the planners inside `MapSyncPlanner` have no
  span, because the composition cannot reach them.
- Logs: a logging filter puts `trace_id` and `span_id` of the current span
  into each record. `JsonLineFormatter` already writes the extra fields.
- Steps: `StepRecord` gets the field `trace_id`.
- Shutdown: `play()` shuts down the tracer provider on exit, so the last
  batch is in the file.
- Trace backend (user request after Task 6): the option `--otlp-endpoint`
  of `run_loop_v2.py` also sends the spans to an OTLP gRPC endpoint, for
  example a local Jaeger from `scripts/fetch_jaeger.sh`. The file export
  does not change. The gRPC exporter uses the `grpcio` that the project
  already has.
- Tests: `InMemorySpanExporter` for the span tree; a round trip of the file
  exporter for the hex IDs and the resource.

## 6. Left to the builder

- The module layout and the span names.
- The attribute names other than those above.

## 7. Device run

Run `20261218-160101`, at commit 5f17c466, on stage `uc-hard-1-20261130`
with `--resurvey --device service --trace-plans --otlp-endpoint
localhost:14317`. The spans went to a local Jaeger 2.23.0 from
`scripts/fetch_jaeger.sh`. The run reached the map sync and stopped on
SIGINT after 108 cycles.

- `spans.jsonl` holds 764 spans. Each span has `service.name`, `run.id`,
  `git.commit`, and `stage.id`.
- Each of the 107 entries of `steps.jsonl` gives a trace ID, and each ID
  is the trace ID of one cycle span. The last cycle stopped in its sense,
  so it has a span and no step.
- 853 of 854 lines of `run.log` give the trace ID of a cycle. The one line
  without it is the stage line, before the first cycle.
- A cycle has 1 to 5 `capture` spans, with a median of 2.
- The last cycle is in the file and in Jaeger, so the stop flushed the
  last batch to both exporters.
- The Anthropic SDK adds its own span `anthropic.messages.create` as a
  child of each `llm` span.
- `scripts/span_times.py` gives the totals of the run: cycle 212.1 s,
  settle 178.3 s, interpret 127.8 s, capture 50.5 s, gesture 28.8 s,
  and LLM 3.7 s. Run `20261218-144625`, from before this change, gives
  the message `no spans.jsonl`.
