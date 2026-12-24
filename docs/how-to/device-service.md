# Run the device service

> Type: how-to—must match the current workflow

The device service `ggge-device` holds the only connection to the phone.
Clients read the video stream and send gestures through it. The binary
is only the server. It has no client commands. The contract
is `proto/ggge/device/v1/device.proto`, and
`docs/spec/device-service-protocol.md` describes its rules.

## Build

1. Download scrcpy-server. The script checks the SHA-256 of the file.

   ```
   scripts/fetch_scrcpy_server.sh
   ```

2. Build the binary.

   ```
   cd device && go build -o ggge-device .
   ```

3. After a change of the `.proto` file, generate the Go code again.
   Install the two plugins one time.

   ```
   go install google.golang.org/protobuf/cmd/protoc-gen-go@latest
   go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@latest
   scripts/gen_proto.sh
   ```

## Run in the foreground

```
ADB_LIBUSB=1 device/ggge-device --serial R5CRC37JBYJ --platform-kind phone
```

The default socket is `$XDG_RUNTIME_DIR/ggge-device.sock`. The options:

| Option | Default | Meaning |
|---|---|---|
| `--serial` | (required) | adb serial of the phone |
| `--platform-kind` | (required) | `phone` or `emulator`; the service cannot always see it, because an emulator can hide itself |
| `--socket` | `$XDG_RUNTIME_DIR/ggge-device.sock` | Unix socket path |
| `--codec` | `h264` | `h264` or `h265` |
| `--bit-rate` | `32M` | video bit rate |
| `--max-size` | `0` | longest video side; 0 is the full size |
| `--gesture` | `scrcpy` | `scrcpy` (control socket) or `adb` (`adb shell input`) |
| `--scrcpy-server` | `device/third_party/scrcpy-server` | the scrcpy-server file |
| `--offset-window` | `60s` | window of the clock offset estimate |

## Update the service

`scripts/run_loop_v2.py` stops at the start when the service has no
`GetEnvironment` call. After a change of the service, do these steps when no
client holds it:

1. Build the binary again (see "Build").
2. Stop the service and start it again with the options above. For the
   system service, compare the unit with the template, then run
   `sudo systemctl restart ggge-device`.

## Check the service

The service log goes to standard error. The service connects to the
phone only after a client opens `Control`. Then a line `phone session
started` shows that the stream runs.

Clients use the gRPC contract. The Python client library of #130 is the
client of the agent and of the scripts.

## Install as a system service

The service starts at boot and starts again after a failure. The
service connects to the phone only while a control session is open.
While the phone is not connected, the service tries again with a delay
up to 30 s.

1. Build the binary and download scrcpy-server (see "Build").
2. Copy the template and replace each `<...>` value: the user and the
   group that own the adb keys, the repository root, the adb serial, and
   the platform kind.

   ```
   sudo cp device/deploy/ggge-device.service.example /etc/systemd/system/ggge-device.service
   sudo $EDITOR /etc/systemd/system/ggge-device.service
   ```

3. Start the service, and start it at each boot.

   ```
   sudo systemctl daemon-reload
   sudo systemctl enable --now ggge-device
   ```

4. Read the log.

   ```
   journalctl -u ggge-device -f
   ```

The clients then use `--socket /run/ggge-device/ggge-device.sock`.

Warning: the service holds the scrcpy session while it runs. A script
that calls adb directly, for example the direct path of
`scripts/run_loop_v2.py`, shares the USB link with the service. Do not
enable the service before #130 moves the agent to the service.
