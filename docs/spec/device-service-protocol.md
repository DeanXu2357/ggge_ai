# Device service protocol

> Type: spec—the authoritative description of an implemented mechanism or format

The device service is one Go process, `ggge-device serve`. It holds the
only connection to the phone. Clients reach the phone through it on a
Unix socket with gRPC. The messages and the calls are in
`proto/ggge/device/v1/device.proto`. This document gives the rules that
the `.proto` file cannot show.

## Process model

- One service serves one phone.
- The service reads the video stream of scrcpy-server 5.0.1 and sends
  gestures on its control socket. `--gesture=adb` sends the gestures
  with `adb shell input` instead.
- The service does not decode the stream. The client decodes it.
- When the phone session ends, the service connects again. The delay
  starts at 1 s and doubles up to 30 s.

## Times

- A field that ends in `_host_ns` or starts with `host_` is the host
  CLOCK_MONOTONIC in nanoseconds. Python `time.monotonic_ns()` reads
  the same clock.
- A field that starts with `device_` is the phone CLOCK_MONOTONIC in
  nanoseconds. For a frame, it comes from the scrcpy PTS.
- Device time = host time + `ClockOffset.offset_ns`. The service sets
  the offset to the largest `device_capture_ns - host_receive_ns` in the
  last `window_ns`. Thus the derived `host_capture_ns` is late by the
  smallest transfer latency of the window.
- `start_wall_unix_ns` of a recording is the host wall time.
- A gesture reply gives only service times. The service cannot know
  when the phone ran the gesture.

## Frame numbers

- Each packet from the phone takes the next frame number `n`. A config
  packet also takes a number.
- The first number is 1. The numbers do not restart while the service
  runs, also after a new phone session.

## Calls

| Call | Kind | Lease needed |
|---|---|---|
| `GetStatus` | unary | no |
| `ForceRelease` | unary | no |
| `Subscribe` | two-way stream | no |
| `Control` | two-way stream | the stream is the lease |

## Control lease

1. The first message on `Control` must be `open`. To open the stream is
   to ask for the lease.
2. If a different client holds the lease, the stream ends at once with
   `FAILED_PRECONDITION`. The message gives the holder.
3. If the phone is not connected, the stream ends with `UNAVAILABLE`.
4. The first event is `granted`, with the idle timeout.
5. Each request has a `request_id`. Its reply has the same
   `request_id`. `ended` has `request_id` 0 when no request caused it.
6. A gesture and a renew call start the idle time again. The idle time
   also starts again when a gesture is done.
7. The lease ends:
   - on `release`, with reason `RELEASED`;
   - when the idle time reaches the idle timeout of the service, with
     reason `IDLE_TIMEOUT`;
   - on `ForceRelease`, with reason `FORCED`;
   - when the phone session ends, with reason `DEVICE_LOST`;
   - when the client closes the stream. The client gets no event.
8. After `ended`, the service closes the stream.
9. A bad request, for example an unknown key code, gives `error`. The
   lease stays.
10. The service does not limit where a gesture touches. The client
    checks its danger areas.

Gestures:

- `tap`: a finger down, 50 ms, a finger up.
- `swipe`: a finger down at `start`, a move each 16 ms on the line to
  `end`, a finger up at `end`.
- `key`: a key down and a key up. `code` is an Android key code name
  such as `KEYCODE_BACK`, the name without `KEYCODE_`, or a decimal
  code.
- Coordinates are pixels of the video frame (2340x1080 on the phone of
  this project, with `--max-size 0`).

## Subscription

1. The first message on `Subscribe` must be `open`. If `accept` is not
   empty and does not contain the codec of the service, the stream ends
   with `FAILED_PRECONDITION`.
2. The service first sends the cached config packet and each packet
   since the last keyframe, with `replay` true. Then it sends each live
   packet.
3. If the subscriber does not read fast enough and its buffer of 1024
   packets fills, the stream ends with `RESOURCE_EXHAUSTED`.
4. When the phone session ends, the subscriber gets `interrupted`. The
   next frame is the config packet of the new session.
5. When the client closes its send side, the stream continues. The
   stream ends when the client cancels it.

## Recording

1. A subscriber sends `start_recording` on its subscription. A
   recording starts now. It cannot start at a time in the past.
   If the stream has no keyframe yet, for example just after a phone
   session started, the recording starts at the first keyframe, and
   `first_n` is that keyframe. A `stop_recording` before it gives
   `recording_rejected`.
2. `directory` and `file_name` are optional. The defaults come from
   `--record-dir` and `--record-name`. In the name template, `{time}`
   becomes the start time as `yyyyMMdd-HHmmss`, and `{client}` becomes
   the client name.
3. The service writes two files: `<name>.h264` and
   `<name>.index.jsonl`. If one of them exists, the service sends
   `recording_rejected`, and the subscription continues.
4. One subscription has a maximum of one recording at a time.
5. The recording ends on `stop_recording` (reason `CLIENT`), when the
   phone session ends (`DEVICE_LOST`), when a write fails (`ERROR`),
   and when the subscription ends (`DISCONNECT`, no event).
6. A recording keeps only the stream.

`<name>.h264` is an Annex-B H.264 stream: the config packet, the last
keyframe, and each packet after it, without a new encoding. It decodes
alone.

`<name>.index.jsonl` has one JSON object on each line. `type` gives
the kind:

| `type` | When | Fields |
|---|---|---|
| `meta` | the first line | `recording_id`, `start_wall_unix_ns`, `codec`, `width`, `height`, `first_n` (the first packet after the request), `keyframe_n` (the packet where the file starts), `clock_offset` |
| `frame` | each packet | `n`, `device_capture_ns`, `host_capture_ns`, `host_receive_ns`, `keyframe`, `config`, `byte_offset` (in the `.h264` file), `size` |
| `offset` | when the clock offset changes by more than 1 ms | `offset_ns`, `window_ns`, `updated_host_ns` |
| `stop` | the last line | `last_n`, `reason` |
