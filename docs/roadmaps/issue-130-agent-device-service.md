# #130 part 1: run the agent through the device service

> Type: working—the design and the progress of part 1 of #130. #130 closes in parts, so this document stays until the last part; delete it after user approval, before the merge that closes #130.

## 1. Intent

The script `scripts/run_loop_v2.py` runs the agent on the phone through the
device service of #129, and the map sync gives the same result as a run on
the direct adb path.

#130 has two parts:

- Part 1, this document: the client of the device service, a `Stream` and an
  `Actuator` on that client, an option of the run script, and the
  interpreter fixes that make the survey result equal to the adb result.
- Part 2: the work of #137 (recording, playback, re-execution). A later
  discussion defines part 2.

## 2. Goals, non-goals, anti-goals

Goals:

1. One device run through the device service finishes a map sync of the
   stage of the 1207 device test.
2. The survey result of that run equals the adb reference on each field
   that is stable on the adb path (section 6).
3. Each event of the run log gives the frame number of the device service.
4. The `sense` event gives the time of each sense, to compare with an adb
   run.

Non-goals:

- Acceptance criterion 3 of #130 (the run directory names the recording).
  The device service has no recording now (commit d562be6). Part 2 owns it.
- The `pending ruling` of #137 on the times of a playback. On a live phone,
  `host_capture_ns` and `time.monotonic()` read the same clock, so part 1
  does not need the ruling.
- A faster map sync. #124 owns the speed.
- A reconnect policy after `ended`.

Anti-goals:

- A change of the behavior of the adb path. The adb path stays the default,
  and its tests stay unchanged.
- A code path in the agent that exists only for a test.

## 3. Facts that constrain the design

The device service (`docs/spec/device-service-protocol.md`):

- The service pushes each H.264 packet to the client of the control
  session. The client decodes. The service gives no lossless frame.
- The stream of each phone session starts with a config packet and a
  keyframe. The next keyframe comes after about 600 packets. Thus the
  client must decode every packet from the start of a phone session.
- When the buffer of 1024 packets of the client fills, the control session
  ends with `OVERFLOW`.
- After `interrupted`, the next frame is the config packet of a new phone
  session.
- On a still screen, scrcpy sends the last frame again each 100 ms, so the
  stream gives about 10 frames each second.
- A field that starts with `host_` is the host `CLOCK_MONOTONIC`, the clock
  of `time.monotonic()`.

The agent:

- `Agent.sense` (`src/ggge_ai_2/agent/loop.py:156`) calls `Stream.latest`
  for each frame. The screen counts as settled when two consecutive frames
  give the same screen and the same AUTO value (commit b347c17, a ruling of
  the user). The agent does not call `Stream.settled`; only `KeptStream`
  passes it on.
- `Agent._capture` (`src/ggge_ai_2/agent/loop.py:338`) requires each frame
  to be newer than the last frame and newer than the start of the last
  gesture (`Dispatch.t0`).
- Each event already cites `Frame.seq`. When `seq` is the frame number of
  the service, goal 3 follows.
- On the adb path, each `screencap` takes about 1.3 s, and this time spaces
  the frames. Rounds 1 and 10 of the 1207 device test, from the `act` and
  `sense` events:

  | Measure | Minimum | p1 | p10 | Median |
  |---|---|---|---|---|
  | Gesture start (`t0`) to the first frame of the still check | 0.32 s | 0.38 s | 0.47 s | 1.35 s |
  | First to second frame of the still check | 0.41 s | 0.64 s | 0.75 s | 1.45 s |

- On the stream, a frame comes each 33 to 100 ms. The first frame can come
  before the phone shows the result of the gesture (#136: 0.17 to 0.27 s,
  single samples), and the second frame comes after only the
  interpretation time of the first frame. Thus the agent can settle on the
  screen before the gesture, or on a map that still moves.

Decoded frames (#129, check of 437 lossless frames): the conversion to YUV
4:2:0 alone changes some interpreter results. Examples: hp 103168 read as
103160; a different unit set on about 51 of 148 map frames, such as a 2x2
unit read as 3x3; a false FAST_FORWARD on about 20 dark frames. The
templates and thresholds were made on lossless frames.

## 4. Approaches

- A, selected: connect first, then fix the interpreter. Build the client,
  the `Stream`, and the `Actuator`. Then collect pairs of a decoded frame and
  a lossless frame of the same still screen on the phone, compare the
  interpreter results, and fix the differences. The fixes are made on the
  frames of the hardware encoder of the phone.
- B: fix the interpreter first, on lossless frames that a software encoder
  encodes again, as the spike of #129 did. The software encoder gives
  cleaner frames than the phone, so the fixes need a second check on real
  frames.
- Dropped: still check on the stream and a lossless `screencap` for the
  interpreter. Every client must reach the device through the service
  (#129), and on USB 2.0 a lossless frame costs 0.91 s.

The user selected A.

## 5. Design

### 5.1 Client of the device service

A new package `src/ggge_ai_2/device/` holds the client. The `Stream` and the
`Actuator` share one control session, so one object owns it.

- Python stubs come from `proto/ggge/device/v1/device.proto`.
  `scripts/gen_proto.sh` also generates them, and the repository keeps the
  generated files, as it keeps the Go files in `device/gen/`.
- `open` sends `OpenControl` with `accept` set to H.264 and waits for
  `granted`.
- One reader thread reads the `ControlEvent` stream. It decodes each frame
  packet with PyAV and keeps the newest decoded frame with its frame number
  and its `host_capture_ns`. The decode stays in this thread, so a slow
  interpretation does not fill the buffer of the service.
- After `interrupted`, the decoder starts again at the next config packet.
- A gesture gets the next `request_id`. The reply with the same
  `request_id` completes it.
- `ended`, for each reason, ends the run with an error that gives the
  reason.
- New dependencies: `grpcio`, `protobuf`, `av`.

### 5.2 `ServiceStream`

- `latest()` returns the newest decoded frame that is newer than the last
  returned frame. When no newer frame exists, it waits, with a timeout.
  `Frame.seq` is the frame number of the service. `Frame.captured_at` is
  `host_capture_ns` in seconds.
- `settled()` uses the same frame difference rule as
  `AdbScreencapStream.settled`.
- The conversion to BGR uses BT.601 in the limited range. The phone marks
  its stream as YCgCo, and swscale cannot convert YCgCo.

### 5.3 `ServiceActuator`

- The same danger area check as `AdbActuator`.
- `dispatch()` sends the gesture and waits for `GestureDone`, with a
  timeout. `Dispatch.t0` is `host_sent_ns` and `Dispatch.t1` is
  `host_done_ns`, in seconds.

### 5.4 Spacing of the still check

The user selected this rule on 2026-12-17. The rule of commit b347c17 stays:
two consecutive frames with the same screen and the same AUTO value.
`Agent.sense` gets two parameters. The first frame comes at least
`first_delay` after the gesture end (`Dispatch.t1`), and the second frame comes at least
`pair_gap` after the first frame. The run script sets them for each path:
0 and 0 on adb, so the adb path does not change, and 0.4 s and 0.6 s on the
service, near the p1 values of the adb path in section 3. #124 can make
them shorter later.

The rule is a time floor because the agent gets no signal when a gesture
takes effect on the phone. A probe of the gesture response (#136) could
replace it. The user deferred one more option: wait and read again while
the screen stays the screen before the gesture. It changes the adb path, and
a swipe on the map keeps the same screen.

Other options that the user did not select: no spacing, which can settle
on the screen before the gesture; and a pixel still check, which commit
b347c17 removed because animated backgrounds never become still.

### 5.5 Run script

`scripts/run_loop_v2.py` gets `--device adb|service`, default `adb`, and
`--device-socket`, default the socket of the service. `--keep-frames` works
on both paths.

### 5.6 Pairs of decoded and lossless frames

A script holds the control session and watches the decoded stream. When the
stream is still for 1 s, the script takes one `screencap` through adb. When
the stream is still also after the `screencap`, the script saves the pair:
the decoded frame, the lossless frame, the frame number, and the times. The
user moves through the screens by hand. The screens to collect are the
screen types of the #129 check, the map with units, the unit detail pages,
and dark screens.

A second script runs the interpreter on each pair and reports the
differences: the screen, the elements, the map cells, and the unit detail
fields.

### 5.7 Interpreter fixes

The report lists the differences. A difference is fixed when it changes a
stable field of the survey result (section 6) or stops the run. Each other
difference is recorded in section 8 of this document. One group of fixes is
one commit.

## 6. Acceptance of part 1

The adb reference is the four complete rounds of the 1207 device test:
`20261206-203653`, `20261206-222717`, `20261207-002650`, and
`20261207-112830` in `data/experiments/issue-109-device-test-20261207/runs/`.

A field of `survey_result.json` is stable when it has the same value in all
four rounds. A check on 2026-12-17 found these groups stable: the terrain,
the position, the size, the faction, and the control flag of each unit, and
the mech parameters, the pilot parameters, the terrain adaptability, and
the total power of each sortie unit. These groups vary between the rounds:
the abilities, the combination logos, and some unit detail fields.
`code_version`, `run_id`, and `surveyed_at` are not compared.

1. A run through the device service ends with a complete survey result.
2. A comparison script reports no stable field that differs from the
   reference. If a field differs, an adb run on the same day decides if
   the game or the service caused the difference.
3. A round that stops at a known problem A, B, or C of
   `docs/roadmaps/issue-109-device-test-20261207.md` does not count. Run
   another round.
4. The run log of that run satisfies goals 3 and 4.
5. The tests of the adb path pass with no change.

## 7. Commits

The work stops after each commit for a review by the user.

| # | Commit | Check |
|---|---|---|
| 1 | This document | Review |
| 2 | Python stubs and the new dependencies | An import test |
| 3 | The control session of the client, without decode | Tests with a fake gRPC server in the test process |
| 4 | The decode in the reader thread | Tests with a short recorded H.264 stream |
| 5 | `ServiceStream` | Unit tests |
| 6 | `ServiceActuator` | Unit tests |
| 7 | The `--device` option of the run script and the spacing of the still check (5.4) | A short device run: through the service to the map |
| 8 | The pair collection script | Pairs collected on the phone |
| 9 | The comparison script and its first report | The report in section 8 |
| 10 and later | One commit for each group of interpreter fixes | The pairs of the group read the same |
| Last | The survey comparison script and the device run | Section 6 |

## 8. Progress and findings

Tasks 1 to 7 are done. Device runs on 2026-12-17, app version 2.9.0:

- 20261217-164054 and 20261217-164320 stopped before the first gesture.
  The first failed on the YCgCo color mark (section 5.2). The second failed
  on an invalid API key.
- 20261217-164914, a short run from the stage list, reached map sync. The
  user stopped it there.
- 20261217-165200, one round from `battle_info_preview` with the stop rules
  of the 1207 `rounds.sh`: 88 min, against 112.4 min for the adb round
  20261207-112830. The survey was incomplete: 80 missing fields, 77 of them
  `weapons[].categories` ("the reader gave no value"). The stage data was
  not saved.

Pace of one sense-plan-act cycle, median and p90, with `first_delay`
counted from `Dispatch.t0`:

| Part | Service | adb (20261207-112830) |
|---|---|---|
| Gesture, `t0` to `t1` | 0.05 s, 2.05 s | 0.09 s, 2.08 s |
| `t1` to the first frame | 0.36 s, 2.27 s | 0.97 s, 2.77 s |
| First frame to the second frame | 0.63 s, 0.69 s | 1.45 s, 3.24 s |
| Second frame to the next `t0` | 0.22 s, 0.72 s | 0.98 s, 2.00 s |
| Cycle | 1.88 s, 3.12 s | 4.35 s, 6.65 s |

Map sync ended at 71.4 min (adb: 96.1 min) in 1904 steps (adb: 1214). The
extra steps are in the unit detail: 231 weapon cards (adb: 77), 30 ally
taps (adb: 10), 56 `unit_detail_action__close` (adb: 0), and 117
`unmatched glyphs` warnings (adb: 39). Hypothesis: the reader cannot read
the weapon categories on decoded frames, and the agent reads the unit
again. Tasks 8 and 9 check it.

Other differences from adb:

- The time from `t1` to the first frame was negative on swipes: the
  first frame could come before the swipe ended. `first_delay` now counts
  from `Dispatch.t1` (user decision, 2026-12-17).
- A fade to black reads as `power_save_dim` (mean gray below 20). The stream
  catches fades that last about 1 s, and the agent taps (1170, 90) during
  the transition. The 10 adb rounds read `power_save_dim` 2 times.
- The first tap on 出擊 in `sortie_prep` showed no change for 5 s. The
  second tap started `loading`. The cause is not known.

Pairs of decoded and lossless frames (2026-12-17). The tools and the frames
are in `data/experiments/issue-130-pairs/` and are not in git. The user
navigated by hand. At each pair the stream frames did not change during
the screencap.

- At 8M: 13 pairs on 9 screens, each with a difference. No pair showed a
  digit read as another digit; the decoded frame lost values (`None`). The
  weapon card lost its table, its category and its 限制 header.
- At 32M: the weapon card table came back. The category and the 限制
  header stayed under the threshold of 0.8 (0.766 and 0.771) until they
  matched on blurred outlines. The likely cause is the 4:2:0 color of the
  stream. The service default is now 32M.
- At 32M after the outline match: 8 pairs on 8 screens. 4 are equal. The
  rest show 1 to 2 px shifts of the map geometry, and two animations: the
  map markers of `select_action_in_battle` and the bonus values of the
  unit detail. A bonus value blinks; on one lossless frame it was dim and
  read 36486 in place of 38496. This also concerns the adb path. It needs
  more frames over a longer stay on the screen, because the agent cannot
  choose the moment of the blink. The user deferred it until the end of
  this issue.
