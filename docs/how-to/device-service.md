# Run the device service

> Type: how-to—must match the current workflow

The device service `ggge-device` holds the only connection to the phone.
Clients read the video stream and send gestures through it. The contract
is `proto/ggge/device/v1/device.proto`, and
`docs/spec/device-service-protocol.md` describes its rules.

## Build

1. Download scrcpy-server. The script checks the SHA-256 of the file.

   ```
   scripts/fetch_scrcpy_server.sh
   ```

2. Build the binary.

   ```
   cd device && go build -o ggge-device ./cmd/ggge-device
   ```

3. After a change of the `.proto` file, generate the Go code again.
   Install the two plugins one time.

   ```
   go install google.golang.org/protobuf/cmd/protoc-gen-go@latest
   go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@latest
   scripts/gen_proto.sh
   ```

## Run in the foreground

Run the service from the repository root, so that the default recording
directory `data/recordings` is in the repository.

```
ADB_LIBUSB=1 device/ggge-device serve --serial R5CRC37JBYJ
```

The default socket is `$XDG_RUNTIME_DIR/ggge-device.sock`. The options:

| Option | Default | Meaning |
|---|---|---|
| `--serial` | (required) | adb serial of the phone |
| `--socket` | `$XDG_RUNTIME_DIR/ggge-device.sock` | Unix socket path |
| `--idle-timeout` | `120s` | the lease ends after this idle time |
| `--record-dir` | `data/recordings` | default recording directory |
| `--record-name` | `{time}-{client}` | default recording name |
| `--codec` | `h264` | `h264` or `h265` |
| `--bit-rate` | `8M` | video bit rate |
| `--max-size` | `0` | longest video side; 0 is the full size |
| `--gesture` | `scrcpy` | `scrcpy` (control socket) or `adb` (`adb shell input`) |
| `--scrcpy-server` | `device/third_party/scrcpy-server` | the scrcpy-server file |
| `--offset-window` | `60s` | window of the clock offset estimate |

## Check the service

In a second terminal:

```
device/ggge-device status
device/ggge-device watch --seconds 10
device/ggge-device watch --seconds 10 --record --name check1
device/ggge-device tap 1170 540
device/ggge-device force-release --reason stuck
```

Each client command takes `--socket` when the service does not use the
default socket.

## Install as a system service

The service starts at boot and starts again after a failure. While the
phone is not connected, the service tries again with a delay up to
30 s.

1. Build the binary and download scrcpy-server (see "Build").
2. Copy the template and replace each `<...>` value: the user and the
   group that own the adb keys, the repository root, and the adb
   serial.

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
