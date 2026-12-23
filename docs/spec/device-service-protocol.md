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
- The service connects to the phone only while a control session is
  open. When the control session ends, the service closes the phone
  session.
- Each control session gets a new phone session. Thus the stream of
  each control session starts with a config packet and a keyframe. The service keeps no
  packet for a later client.
- When the phone session ends while a control session is open, the
  service connects again. The delay starts at 1 s and doubles up to
  30 s. A phone session of 30 s or more sets the delay to 1 s again.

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

| Call | Kind | Control session needed |
|---|---|---|
| `GetStatus` | unary | no |
| `GetEnvironment` | unary | no |
| `ForceRelease` | unary | no |
| `Control` | two-way stream | the stream is the control session |

## Phone state

`GetStatus` gives `phone_state`, the state of the connection between
the service and the phone:

| Value | Meaning |
|---|---|
| `IDLE` | No control session is open. The service does not connect. |
| `CONNECTING` | The first connect for the current control session. |
| `CONNECTED` | The phone session runs. |
| `RETRYING` | A connect failed or the phone session ended. The service connects again after the delay. |

`screen_width` and `screen_height` are pixels of the video frame. They
are 0 when the phone session does not run.

`GetStatus` also gives `build`, the source of the service binary. The
service reads it from the Go build information. `revision` is the git
commit, `time` is the commit time in RFC 3339, and `modified` is true
when the checkout had uncommitted changes. The fields are empty when the
binary was built outside a git checkout.

## Environment

`GetEnvironment` gives the versions and the parameters around a run. The
client names the Android package of the game in `game_package`.

- The service asks the phone at each call with `adb shell`: `getprop`,
  `wm size`, `wm density` and `dumpsys package`. It keeps no answer,
  because the game can update while the service runs.
- The call needs no control session and opens no phone session.
- `platform.kind` is the start option `--platform-kind`. All other values
  come from the phone or from the service itself. An emulator can hide
  itself, so the service cannot always see the kind.
- `ro.kernel.qemu` or `ro.boot.qemu` with the value 1 shows an emulator.
  Then the call refuses the option `--platform-kind phone`.
- An empty property is an error. The answer never has an empty value of the
  phone.
- `display_width`, `display_height` and `display_density` are the values
  in use. An override on the phone replaces the physical value.

| Error | Cause |
|---|---|
| `INVALID_ARGUMENT` | `game_package` is not an Android package name. |
| `NOT_FOUND` | The phone does not have the package. |
| `FAILED_PRECONDITION` | The phone says that it is an emulator, and the service started with `--platform-kind phone`. |
| `UNAVAILABLE` | adb failed, or the service cannot read an answer of the phone. |

A service from before this call answers with `UNIMPLEMENTED`. The
contract version stays 2, because the call changes no other call.

## Control session

1. The first message on `Control` must be `open`. To open the stream is
   to ask for the control session.
2. If `accept` is not empty and does not contain the codec of the
   service, the stream ends with `FAILED_PRECONDITION`.
3. If a different client holds the control session, the stream ends at
   once with `FAILED_PRECONDITION`. The message gives the holder.
4. If the service stops, the stream ends with `UNAVAILABLE`.
5. The first event is `granted`. Then the service connects to the
   phone.
6. Each request has a `request_id`. Its reply has the same
   `request_id`. `frame`, `interrupted`, and an `ended` that no request
   caused have `request_id` 0.
7. The service sends each packet of the phone as `frame`, from the
   config packet of each phone session.
8. When the phone session ends, the client gets `interrupted`. The
   control session stays. The next frame is the config packet of the
   next phone session.
9. A gesture waits up to 30 s for the phone session. If no phone
   session comes, the reply is `error`. The control session stays.
10. The control session ends:
    - on `release`, with reason `RELEASED`;
    - on `ForceRelease`, with reason `FORCED`;
    - when the buffer of 1024 packets of the client fills, with reason
      `OVERFLOW`. The service does not skip packets, because the client
      cannot decode the stream after a skip;
    - when the service stops, with reason `STOPPED`;
    - when the client closes the stream. The client gets no event.
11. After `ended`, the service closes the stream.
12. A bad request, for example an unknown key code, gives `error`. The
    control session stays.
13. The service does not limit where a gesture touches. The client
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
