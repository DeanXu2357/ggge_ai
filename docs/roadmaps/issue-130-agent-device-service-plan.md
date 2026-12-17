# #130 part 1 implementation plan

> Type: working—the task plan of part 1 of #130; it follows the life of `issue-130-agent-device-service.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `scripts/run_loop_v2.py` runs the map sync through the device service, and the survey result equals the adb reference on the stable fields.

**Architecture:** A new package `ggge_ai_2.device` holds the gRPC stubs, one control session, and an H.264 decoder. `ServiceStream` and `ServiceActuator` implement the existing `Stream` and `Actuator` protocols on that session. `Agent.sense` gets two spacing parameters. Two scripts collect and compare pairs of decoded and lossless frames, and a third script compares a survey result with the adb reference.

**Tech Stack:** Python 3.12, grpcio, protobuf, PyAV, OpenCV, pytest.

**Spec:** `docs/roadmaps/issue-130-agent-device-service.md` (commit 0ca4272).

## Global Constraints

- The adb path stays the default. Its behavior and its tests do not change.
- No code path in the agent exists only for a test.
- `OpenControl.accept` is `[CODEC_H264]`.
- A `host_*_ns` value becomes an `Instant` as `ns / 1e9`. It is the clock of `time.monotonic()`.
- Spacing of the still check: `first_delay` 0.4 s and `pair_gap` 0.6 s on the service; 0 and 0 on adb.
- Default socket: `$XDG_RUNTIME_DIR/ggge-device.sock`, else `/tmp/ggge-device.sock` (the rule of `device/main.go`).
- pyright strict and ruff skip the generated stubs in `src/ggge_ai_2/device/pb/`.
- Each adb call sets `ADB_LIBUSB=1`.
- Comments follow the "Code comments" section of `CLAUDE.md`.
- Each task ends with one commit. The commit message follows the `/commit-message` skill, with no AI trailer. Stop after each commit for the review of the user.

## Review Focus

1. A long LLM call (229 s in round 10 of the 1207 device test): the reader thread keeps decoding, and the service does not end the session with `OVERFLOW`. Test in Task 4.
2. A new phone session after `interrupted`: `latest()` returns the first frame of the new session, with its new frame number. Test in Task 4.
3. A gesture with no reply, for example while the service waits up to 30 s for a phone session: `dispatch()` raises within its timeout and the run stops; it does not hang. Test in Task 2.
4. The service does not run or the socket does not exist: `DeviceSession.open` raises an error that names the target. Test in Task 2.
5. Color order: the interpreter expects BGR. A swapped channel order breaks each template. Test in Task 3.

---

### Task 1: Python stubs and dependencies

**Files:**
- Modify: `scripts/gen_proto.sh`
- Create: `src/ggge_ai_2/device/__init__.py`, `src/ggge_ai_2/device/pb/__init__.py`
- Create (generated): `src/ggge_ai_2/device/pb/device_pb2.py`, `device_pb2.pyi`, `device_pb2_grpc.py`
- Modify: `pyproject.toml`
- Test: `tests/ggge_ai_2/unit/device/test_pb.py`
- Commit also: this plan file.

**Interfaces:**
- Produces: `from ggge_ai_2.device.pb import device_pb2, device_pb2_grpc`.

- [ ] **Step 1: Write the failing test**

```python
def test_stubs_name_the_service_of_the_contract():
    service = device_pb2.DESCRIPTOR.services_by_name["DeviceService"]
    assert service.full_name == "ggge.device.v1.DeviceService"
    assert hasattr(device_pb2_grpc, "DeviceServiceStub")

def test_a_gesture_request_survives_a_round_trip():
    request = device_pb2.ControlRequest(
        request_id=7, gesture=device_pb2.Gesture(tap=device_pb2.Tap(point=device_pb2.Point(x=1, y=2)))
    )
    assert device_pb2.ControlRequest.FromString(request.SerializeToString()) == request
```

- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/device/test_pb.py -q`. Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 3: Generate the stubs.** Add a second `protoc` call to `scripts/gen_proto.sh`. The path mapping makes the generated import `from ggge_ai_2.device.pb import device_pb2`:

```sh
uvx --from grpcio-tools python -m grpc_tools.protoc \
  -Iggge_ai_2/device/pb=proto/ggge/device/v1 \
  --python_out=src --pyi_out=src --grpc_python_out=src \
  ggge_ai_2/device/pb/device.proto
```

  Run the script. Add to `dependencies`: `grpcio`, `protobuf`, and `av`, each with a floor at the version that generated the files (`GRPC_GENERATED_VERSION` and the "Protobuf Python Version" line; a trial on 2026-12-17 gave grpcio 1.86.1 and protobuf 7.35.1; PyAV 19.1.0). Add `src/ggge_ai_2/device/pb` to `[tool.pyright] exclude` and to `[tool.ruff] extend-exclude`. Run `uv sync`.
- [ ] **Step 4: Run** the test, `uv run pyright`, and `uv run ruff check`. Expected: PASS, 0 errors.
- [ ] **Step 5: Commit.**

### Task 2: Control session

**Files:**
- Create: `src/ggge_ai_2/device/session.py`
- Create: `tests/ggge_ai_2/unit/device/fake_service.py` (an in-process `DeviceServiceServicer` on `localhost:0`)
- Test: `tests/ggge_ai_2/unit/device/test_session.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class Packet:
    n: int
    host_capture_ns: int
    config: bool
    keyframe: bool
    payload: bytes

class SessionEnded(Exception): ...      # args[0]: the ControlEndReason name, or the gRPC status
class GestureRejected(Exception): ...   # args[0]: RequestError.message

class DeviceSession:
    @classmethod
    def open(cls, target: str, client_name: str,
             on_packet: Callable[[Packet], None], on_interrupted: Callable[[], None],
             timeout: float = 10.0) -> DeviceSession: ...
    def gesture(self, gesture: device_pb2.Gesture, timeout: float) -> tuple[int, int]: ...  # (host_sent_ns, host_done_ns)
    def close(self) -> None: ...         # sends release, joins the reader thread
```

- [ ] **Step 1: Write the failing tests** in `test_session.py`:
  - `test_open_sends_the_client_name_and_accepts_only_h264`: the fake records the first request; `open.client_name == "test"`, `open.client_pid == os.getpid()`, `list(open.accept) == [device_pb2.CODEC_H264]`.
  - `test_open_raises_when_another_client_holds_the_session`: the fake aborts with `FAILED_PRECONDITION`; `pytest.raises(SessionEnded)`.
  - `test_open_names_the_target_when_no_service_listens` (Review Focus 4): target `unix:///nonexistent/ggge.sock`, `timeout=0.5`; the error text contains `/nonexistent/ggge.sock`.
  - `test_frames_reach_on_packet_in_order`: the fake sends three `frame` events; `on_packet` gets `Packet` values with `n == [1, 2, 3]` and the given `host_capture_ns`, `config`, `keyframe`, `payload`.
  - `test_gesture_returns_the_service_times`: the fake answers `GestureDone(host_sent_ns=100, host_done_ns=200)` with the same `request_id`; result `(100, 200)`; two gestures use two different `request_id` values.
  - `test_gesture_error_raises_gesture_rejected`: `RequestError(message="bad key")` gives `GestureRejected("bad key")`.
  - `test_gesture_without_reply_raises_within_the_timeout` (Review Focus 3): the fake does not answer; `pytest.raises(TimeoutError)` with `timeout=0.2`, elapsed under 1 s.
  - `test_ended_fails_a_pending_gesture_with_the_reason`: the fake sends `ended(OVERFLOW)` while a gesture waits; `SessionEnded("CONTROL_END_REASON_OVERFLOW")`.
  - `test_interrupted_calls_on_interrupted`.
  - `test_close_sends_release`.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/device/test_session.py -q`. Expected: FAIL, import error.
- [ ] **Step 3: Implement `DeviceSession`.** A `queue.Queue` feeds the request iterator of the bidirectional call. One daemon thread reads the events: `frame` calls `on_packet`, `interrupted` calls `on_interrupted`, `gesture_done` and `error` complete the `concurrent.futures.Future` of their `request_id`, and `ended` or a gRPC error fails every pending future with `SessionEnded`. `open` waits for `granted` up to `timeout`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 3: H.264 decoder

**Files:**
- Create: `src/ggge_ai_2/device/decode.py`
- Create: `tests/ggge_ai_2/unit/device/h264.py`: `encode(images: Sequence[np.ndarray], first_n: int = 1, first_ns: int = 0, step_ns: int = 33_000_000) -> list[Packet]`. It encodes with PyAV `libx264` and returns one config packet (the SPS and PPS) and one packet for each image, as scrcpy sends them. The config packet takes `first_n` and `first_ns`; image `i` takes `first_n + 1 + i` and `first_ns + i * step_ns`.
- Test: `tests/ggge_ai_2/unit/device/test_decode.py`

**Interfaces:**
- Consumes: `Packet` (Task 2).
- Produces: `class H264Decoder` with `feed(self, packet: Packet) -> av.VideoFrame | None` and `reset(self) -> None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_decodes_each_frame_after_the_config_packet`: five gray images of shade 20, 60, 100, 140, 180 (2340x1080); the config packet gives `None`; each later packet gives a frame whose `to_ndarray(format="bgr24")` mean is within 3 of its shade.
  - `test_decoded_frame_keeps_the_bgr_order` (Review Focus 5): an image with BGR (255, 0, 0); the decoded channel 0 mean is above 200 and channels 1 and 2 are below 60.
  - `test_reset_drops_packets_until_the_next_config_packet`: after `reset()`, a non-config packet gives `None`; then a new config packet and a keyframe give a frame.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/device/test_decode.py -q`. Expected: FAIL, import error.
- [ ] **Step 3: Implement `H264Decoder`** with `av.CodecContext.create("h264", "r")`. Keep the payload of a config packet and put it in front of the next packet, as the scrcpy client does. `reset()` makes a new codec context and drops packets until the next config packet.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 4: `ServiceStream`

**Files:**
- Create: `src/ggge_ai_2/stream/service.py`
- Modify: `src/ggge_ai_2/stream/adb.py`: move the loop of `AdbScreencapStream.settled` and `_same_screen` into a module function that both streams call. The adb behavior does not change.
- Test: `tests/ggge_ai_2/unit/stream/test_service.py`

**Interfaces:**
- Consumes: `Packet`, `H264Decoder`.
- Produces:

```python
def settle_by_frame_difference(latest: Callable[[], Frame], clock: Callable[[], float],
                               after: Instant, deadline: Instant,
                               still_seconds: float, diff_threshold: float) -> Observation: ...  # in stream/adb.py

@dataclass
class ServiceStream:
    frame_timeout: float = 5.0
    still_seconds: float = 0.6
    diff_threshold: float = 2.0
    def on_packet(self, packet: Packet) -> None: ...
    def on_interrupted(self) -> None: ...
    def latest(self) -> Frame: ...
    def settled(self, after: Instant, deadline: Instant) -> Observation: ...
```

- [ ] **Step 1: Write the failing tests** (packets from `h264.encode`; no gRPC):
  - `test_latest_gives_the_service_number_and_time`: after packets n 1 to 4 (config, then three frames, `first_ns = 5_000_000_000`), `latest()` has `seq == 4` and `captured_at == pytest.approx(5.0 + 2 * 0.033)`.
  - `test_latest_waits_for_a_newer_frame`: after one `latest()`, a thread feeds one more packet after 0.1 s; the next `latest()` returns it.
  - `test_latest_raises_when_no_newer_frame_comes`: `frame_timeout=0.1`; `pytest.raises(TimeoutError)`.
  - `test_only_the_newest_frame_is_kept_while_nobody_reads` (Review Focus 1): feed 200 packets without `latest()`; each `on_packet` call returns in under 50 ms; `latest()` gives the last one.
  - `test_latest_after_interrupted_gives_the_new_phone_session` (Review Focus 2): frames n 1 to 3, `on_interrupted()`, then a config packet and a keyframe with n 10 and 11; `latest()` has `seq == 11`.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/stream -q`. Expected: the new tests FAIL; the adb tests PASS.
- [ ] **Step 3: Implement.** `on_packet` decodes in the reader thread and keeps only the newest `(n, host_capture_ns, av.VideoFrame)` under a `threading.Condition`. `latest()` converts to BGR only for the frame it returns. `settled` calls `settle_by_frame_difference`.
- [ ] **Step 4: Run** `uv run pytest tests/ggge_ai_2/unit/stream -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 5: `ServiceActuator`

**Files:**
- Create: `src/ggge_ai_2/actuator/service.py`
- Modify: `src/ggge_ai_2/actuator/contract.py`: move `_touched_points` from `actuator/adb.py` as the public `touched_points`; `adb.py` imports it.
- Test: `tests/ggge_ai_2/unit/actuator/test_service.py`

**Interfaces:**
- Consumes: `DeviceSession.gesture` through a protocol, so the test can use a fake:

```python
class GestureChannel(Protocol):
    def gesture(self, gesture: device_pb2.Gesture, timeout: float) -> tuple[int, int]: ...

@dataclass(frozen=True)
class ServiceActuator:
    channel: GestureChannel
    timeout: float = 5.0
    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch: ...
```

- [ ] **Step 1: Write the failing tests:**
  - `test_tap_swipe_and_key_reach_the_service_as_proto_gestures`: `Tap((10, 20))` gives `tap.point == Point(x=10, y=20)`; `Swipe((1, 2), (3, 4), 0.3)` gives `start`, `end`, `duration_s == 0.3`; `Key("KEYCODE_BACK")` gives `key.code`.
  - `test_dispatch_gives_the_service_times_in_seconds`: the channel returns `(1_500_000_000, 1_600_000_000)`; `Dispatch(1.5, 1.6)`.
  - `test_gesture_in_the_band_is_blocked_and_not_sent`: `GestureBlocked`, the channel got nothing.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/unit/actuator -q`. Expected: the new tests FAIL; the adb tests PASS.
- [ ] **Step 3: Implement** the conversion and `dispatch`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 6: Spacing of the still check

**Files:**
- Modify: `src/ggge_ai_2/agent/loop.py` (`Agent` fields, `act`, `sense`, `_capture`)
- Test: `tests/ggge_ai_2/integration/test_loop.py`

**Interfaces:**
- Produces: `Agent.first_delay: float = 0.0`, `Agent.pair_gap: float = 0.0`. `act` keeps the start of the last step (`Dispatch.t0`, or `at` of a wait step) in `_step_at`. `_capture(self, not_before: Instant) -> Frame` calls `stream.latest()` until `captured_at >= not_before`; it does not interpret the skipped frames.

- [ ] **Step 1: Write the failing tests** (`FakeInterpreter` records the `seq` of each frame it reads):
  - `test_sense_skips_frames_before_the_first_delay`: `first_delay=0.4`; after a step with `Dispatch(10.0, 10.1)`, frames at 10.1 (seq 1), 10.5 (seq 2), 11.2 (seq 3), all the same screen; the interpreter reads seq 2 and 3; the sensed frame is seq 3.
  - `test_sense_spaces_the_two_frames_by_the_pair_gap`: `pair_gap=0.6`; frames at 1.0, 1.2, 1.7 of the same screen; the interpreter reads 1.0 and 1.7.
  - The existing sense tests stay unchanged and pass with the defaults.
- [ ] **Step 2: Run** `uv run pytest tests/ggge_ai_2/integration/test_loop.py -q`. Expected: the two new tests FAIL.
- [ ] **Step 3: Implement.** In `sense`, the first frame uses `not_before = _step_at + first_delay`, and each second frame uses `not_before = first.captured_at + pair_gap`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 7: `--device` option and a short device run

**Files:**
- Modify: `scripts/run_loop_v2.py`

**Interfaces:**
- Consumes: `DeviceSession.open`, `ServiceStream`, `ServiceActuator`, `Agent.first_delay`, `Agent.pair_gap`.

- [ ] **Step 1: Implement** `--device {adb,service}` (default `adb`) and `--device-socket` (default from Global Constraints). On `service`: make a `ServiceStream`, open a `DeviceSession` on `unix://<socket>` with client name `run_loop_v2` and the two callbacks of the stream, make a `ServiceActuator` on the session, and set `first_delay=0.4`, `pair_gap=0.6`. The `ExitStack` closes the session. `KeptStream` wraps either stream.
- [ ] **Step 2: Run** `uv run pytest -q` and `uv run pyright`. Expected: PASS, 0 errors.
- [ ] **Step 3: Device check, with the approval of the user.** Start the device service. Run `uv run python scripts/run_loop_v2.py --device service --stage uc-hard-1-20261130 --resurvey --keep-frames`, with the environment of `data/experiments/issue-109-device-test-20261207/tools/rounds.sh`,, and stop it with Ctrl-C after the first map sense. Expected: `run.log` events give service frame numbers; `sense` events give `waited`; `stream/` holds the kept frames. Record the result in section 8 of the design document.
- [ ] **Step 4: Commit** the script and the section 8 entry.

### Task 8: Pair collection script

**Files:**
- Create: `scripts/collect_frame_pairs.py`
- Test: `tests/ggge_ai_2/unit/scripts/test_collect_frame_pairs.py`

**Interfaces:**
- Consumes: `ServiceStream`, `DeviceSession`, `settle_by_frame_difference`, `ggge_ai_2.stream.adb.screencap`.
- Produces: `collect_once(latest: Callable[[], Frame], capture: Callable[[], np.ndarray], clock: Callable[[], float], last: Frame | None) -> Pair | None`, with `Pair(decoded: Frame, lossless: np.ndarray, capture_start: float, capture_end: float)`.

- [ ] **Step 1: Write the failing tests** with fake `latest`, `capture`, and `clock`:
  - `test_a_pair_is_kept_when_the_screen_stays_still_around_the_capture`.
  - `test_no_pair_when_the_screen_changes_during_the_capture`.
  - `test_no_pair_when_the_screen_equals_the_last_kept_pair`.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** `collect_once` waits for 1.0 s of stillness by frame difference, takes one `screencap`, waits for stillness again, and keeps the pair when the decoded frames before and after the capture are the same screen. `main` holds the control session and writes `<n>_decoded.png`, `<n>_lossless.png`, and a row of `pairs.csv` to `data/experiments/issue-130-frame-pairs/<timestamp>/` until Ctrl-C. The user moves through the screens by hand.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Device collection, with the approval of the user.** Collect the screens of section 5.6 of the design document.
- [ ] **Step 6: Commit** the script and a section 8 entry with the pair count for each screen type.

### Task 9: Pair comparison and the first report

**Files:**
- Create: `scripts/compare_frame_pairs.py`
- Test: `tests/ggge_ai_2/unit/scripts/test_compare_frame_pairs.py`

**Interfaces:**
- Produces: `compare_pair(decoded: np.ndarray, lossless: np.ndarray, interpreter: ElementFirstInterpreter) -> list[Difference]`, with `Difference(part: str, path: str, decoded: object, lossless: object)`. `part` is one of `screen`, `element`, `map`, `unit_detail`.

- [ ] **Step 1: Write the failing tests:**
  - `test_identical_images_have_no_difference`.
  - `test_a_changed_situation_field_is_reported_with_its_path`: a fake interpreter returns two `Situation` values that differ only in `unit_detail` hp; one `Difference` with part `unit_detail`.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** Run `DETECTORS` on both images for the element part, and the `ElementFirstInterpreter` of `run_loop_v2.py` without the LLM fallback for the other parts. `main` writes one TSV row for each difference and prints a table: for each part, the pairs that differ.
- [ ] **Step 4: Run** the tests, then the script on the pairs of Task 8.
- [ ] **Step 5: Commit** the script and the report in section 8.

### Tasks 10 and later: interpreter fixes

The report of Task 9 decides these tasks. After Task 9, add one task for each group of differences that changes a stable field or stops the run (section 5.7 of the design document), in the format of this plan, and get the approval of the user before the work starts.

### Last task: survey comparison and the device run

**Files:**
- Create: `scripts/compare_survey.py`
- Test: `tests/ggge_ai_2/unit/scripts/test_compare_survey.py`

**Interfaces:**
- Produces: `stable_differences(candidate: object, references: Sequence[object]) -> list[str]`, the JSON paths of the stable leaves where the candidate differs or has no value. A leaf is stable when it has one value in all references. The keys `code_version`, `run_id`, and `surveyed_at` are not compared.

- [ ] **Step 1: Write the failing tests** with small JSON values:
  - `test_a_stable_leaf_that_differs_is_reported`.
  - `test_a_leaf_that_differs_between_references_is_ignored`.
  - `test_excluded_keys_are_ignored`.
  - `test_a_missing_stable_leaf_is_reported`.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** `main` takes the candidate and the four reference files of section 6 of the design document, prints the paths, and exits 1 when the list is not empty.
- [ ] **Step 4: Run** the tests, then the script on one adb reference against the other three. Expected: exit 0.
- [ ] **Step 5: Device run, with the approval of the user.** One run through the service as in section 6 of the design document, then `compare_survey.py` on its `survey_result.json`.
- [ ] **Step 6: Commit** the script and the result in section 8.
