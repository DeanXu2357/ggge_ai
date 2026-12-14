# Device service protocol

> Type: spec—the authoritative description of an implemented mechanism or format

The device service is one Go process, `ggge-device`. It holds the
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
| `Subscribe` | server stream | no |
| `Control` | two-way stream | the stream is the lease |

## Control lease

1. The first message on `Control` must be `open`. To open the stream is
   to ask for the lease.
2. If a different client holds the lease, the stream ends at once with
   `FAILED_PRECONDITION`. The message gives the holder.
3. If the phone is not connected, the stream ends with `UNAVAILABLE`.
4. The first event is `granted`.
5. Each request has a `request_id`. Its reply has the same
   `request_id`. `ended` has `request_id` 0 when no request caused it.
6. The lease ends:
   - on `release`, with reason `RELEASED`;
   - on `ForceRelease`, with reason `FORCED`;
   - when the phone session ends, with reason `DEVICE_LOST`;
   - when the client closes the stream. The client gets no event.
7. After `ended`, the service closes the stream.
8. A bad request, for example an unknown key code, gives `error`. The
   lease stays.
9. The service does not limit where a gesture touches. The client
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

1. If `accept` is not empty and does not contain the codec of the
   service, the stream ends with `FAILED_PRECONDITION`.
2. The service first sends the cached config packet and each packet
   since the last keyframe, with `replay` true. Then it sends each live
   packet.
3. If the subscriber does not read fast enough and its buffer of 1024
   packets fills, the stream ends with `RESOURCE_EXHAUSTED`.
4. When the phone session ends, the subscriber gets `interrupted`. The
   next frame is the config packet of the new session.
