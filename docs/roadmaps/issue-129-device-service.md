# #129 device service 實作紀錄

> Type: working—#129 device service 的決定、量測與實作進度；issue 結束前，經使用者同意後刪除

分支 `issue-129-device-service`，從 `dev` 的 `47eee5d` 分出。

## 1. 已定案的決定

以下是 2026-12-10 到 12-11 討論的結論，原文是英文的留言草稿，使用者要求留在本文件，不貼到 issue。

### 1.1 Decisions for the device service

#### Language and transport

- The device service is written in Go. Parallel work, the control lease, and the deployment as one binary are easier in Go.
- The transport is gRPC on a Unix socket. If a bottleneck is measured later, shared memory for the frame data can be added.
- The service does not decode frames. It sends the packets as they come from the phone. The client decodes them.

#### Contract

The contract has three parts.

**Short calls** (each client, no lease):

- `GetStatus`: the lease holder, the idle time that remains, the stream settings, the default recording directory, the clock offset, and the contract version.
- `ForceRelease`: an administrator ends the current lease immediately.

**Subscription** (`Subscribe`, a two-way stream, each client, no lease):

- The service sends each packet that it gets from the phone to each subscriber.
- Each frame carries its encoding type (codec, pixel format, width, height), the frame number, the phone time, the host time, and the payload.
- A new subscriber first gets the last config packet and each packet since the last keyframe. Then it gets the live packets.
- On this stream, the client can start and stop one recording. See "Recording".

**Control lease** (`Control`, a two-way stream):

- To open the stream is to ask for the lease. If a different client holds the lease, the service refuses immediately and gives the holder.
- On this stream, the holder sends: renew, release, and gestures (tap, swipe, key). Each request has a request ID.
- The service replies with: granted, renewed, gesture done (with the times), errors, and lease ended (with the reason).
- The service does not limit where a gesture touches. Danger areas are the responsibility of the client.

#### Lease rules

1. One client at a time holds the lease.
2. The idle timeout is set when the service starts.
3. A gesture or a renew call starts the idle time again.
4. The client can release the lease.
5. When the stream closes, the lease is released.
6. When the idle timeout passes, the service ends the lease.
7. An administrator can end the lease with `ForceRelease`.

#### Recording

1. A subscriber starts and stops a recording on its subscription stream.
2. A recording starts now. It cannot start at a time in the past. The file starts at the last keyframe, with the config packet, so that it can be decoded alone.
3. When the subscription closes, the recording ends.
4. The default directory and the default file name are set when the service starts. The start command can give a different directory and file name.
5. If the file exists, the service refuses the recording. The subscription continues.
6. A recording keeps only the stream. The service does not record lossless frames.
7. The index has one row for each frame: the frame number, the phone time, the host time, the arrival time, and the keyframe flag. It also gives the wall time at the start and each clock offset estimate.

#### Time

Times:

- Frames: the phone time is measured (the scrcpy PTS is the phone CLOCK_MONOTONIC). The host time is derived with the clock offset.
- Gestures: only the service times before and after the injection. The service cannot know when the phone ran the gesture, so the reply gives no phone time. (Changed in grilling round 1.)
- Host times use CLOCK_MONOTONIC, the clock of Python `time.monotonic_ns()`.

#### No lossless frame call

The `Stream` contract of the agent gives frames. The still check of `settled()` is a behavior on top of that contract. If a client asks for a lossless frame because the stream is lossy, the client must know the implementation of the frame source. This breaks the contract. Thus the service has no lossless frame call. If the interpreter cannot read the decoded frames, the fix is in the interpreter or in the frame source, not in an extra call. #130 checks the interpreter on decoded frames.

#### Changes to the acceptance criteria

- AC1: a client gets each packet of the stream, with its encoding type, frame number, phone time, and host time. The client decodes it.
- AC2: removed.
- AC3: the reply gives the service time before and after it sent the gesture. (Changed in grilling round 1: the service cannot know when the phone ran the gesture.)
- AC4: the lease rules above.
- AC5: the service records the H.264 packets without encoding them again. Remove "and it keeps the lossless frames".
- AC6: the index as described under "Recording".

合約草稿：本文件第 4 節的 proto 是 grilling 前的版本，實作時以 repo 內的 `.proto` 為準。

## 2. 量測紀錄

已貼到 #129 的留言：

- 目的與延遲：https://github.com/DeanXu2357/ggge_ai/issues/129#issuecomment-7593918905
- settle time 的定義與更正：https://github.com/DeanXu2357/ggge_ai/issues/129#issuecomment-7594834258
- 目的與三個候選：https://github.com/DeanXu2357/ggge_ai/issues/129#issuecomment-7609648464
- B 的失敗結果：https://github.com/DeanXu2357/ggge_ai/issues/129#issuecomment-7610731797

以下是 A（scrcpy 串流）的結果，未貼到 issue。

### 2.1 Result of candidate A: the scrcpy stream

The scrcpy stream gives a settle time of about 0.72 s (median) at every codec setting. This is near the minimum, the still window of 0.6 s. Candidate C is not necessary for the speed.

#### Encoders

scrcpy-server 5.0.1 `list_encoders` on the SM-G9900 (Android 12, `lahaina`):

- H.264: `c2.qti.avc.encoder` (hardware), `c2.android.avc.encoder` (software).
- H.265: `c2.qti.hevc.encoder`, `c2.qti.hevc.encoder.cq` (hardware), `c2.android.hevc.encoder` (software).
- VP8 and VP9: software only. No AV1 encoder.

Each value of `video_codec_options` that was tried stops the server with `stack corruption detected (-fstack-protector)`: `bitrate-mode`, `low-latency`, `i-frame-interval`, `repeat-previous-frame-after`. Thus these options are not available on this phone with this server.

#### Speed (measured on the phone, 20 to 30 s for each setting)

| Setting | Frames each second | Real bit rate | Decode median / p99 | Frame latency median | Settle time median / p90 |
|---|---|---|---|---|---|
| H.264 2M | 10.6 | 2.0 Mbps | 3.7 / 6.5 ms | 26 ms | 0.72 / 0.80 s |
| H.264 8M | 10.8 | 2.9 Mbps | 4.0 / 7.7 ms | 30 ms | 0.72 / 0.80 s |
| H.264 16M | 11.0 | 2.9 Mbps | 4.0 / 7.7 ms | 29 ms | 0.72 / 0.79 s |
| H.264 32M | 10.2 | 2.8 Mbps | 4.1 / 7.4 ms | 26 ms | 0.73 / 0.80 s |
| H.265 8M | 10.4 | 3.4 Mbps | 9.2 / 14.2 ms | 31 ms | 0.73 / 0.81 s |
| H.265 32M | 10.4 | 3.2 Mbps | 8.9 / 14.0 ms | 32 ms | 0.73 / 0.80 s |
| H.264 8M, `max_size` 1600 | 11.7 | 1.8 Mbps | 2.5 / 4.7 ms | 21 ms | 0.71 / 0.78 s |

- On a still screen, the game draws about 5 frames each second, and scrcpy sends the last frame again each 100 ms. Thus the stream gives about 10 frames each second.
- On a still screen, the real bit rate is 2 to 3.5 Mbps at each setting from 4M to 32M.
- One keyframe came at the start of each session. No second keyframe came in 30 s. (2026-12-14 follow-up in §5.2 confirmed a keyframe arrives every 600 packets: ~20 s at 30 fps, or ~60 s on a 10 fps still screen.)
- The scrcpy PTS is the phone CLOCK_MONOTONIC. The frame latency uses the PTS, a phone realtime-to-monotonic offset, and the phone-to-host offset. The absolute latency is accurate to about ±30 ms. The differences between settings are accurate to a few ms.

#### Interpreter results on decoded frames

The check used 437 lossless frames from past device runs, 10 screen types. Each frame was encoded with a software encoder at the same codec and bit rate, decoded, and read by the interpreter: the 39 detectors, the screen model, the map parser, and the unit detail parser.

| Setting | Screen match | Element match | Map cells that differ | Unit detail fields that differ |
|---|---|---|---|---|
| Only RGB to YUV 4:2:0 and back, no codec | 99.5% | 95.4% | 0.77% | 1.38% |
| H.264 2M, frame after 1 s | 99.3% | 92.0% | 0.83% | 4.16% |
| H.264 8M, frame after 1 s | 99.5% | 95.2% | 0.69% | 1.38% |
| H.264 16M, frame after 1 s | 99.5% | 95.4% | 0.75% | 1.41% |
| H.265 8M, frame after 1 s | 99.5% | 95.0% | 0.70% | 1.40% |
| H.264 8M, `max_size` 1600, frame after 1 s | 91.8% | 83.5% | 1.09% | 5.44% |

1. From 8M, the codec loss does not limit the interpreter. The results are at the level of the first row.
2. The first row is not 100%. The phone encoder gives YUV 4:2:0 only, and this conversion alone changes some results:
   - Unit detail numbers: for example hp 103168 is read as 103160, and ranged 658 as 650.
   - Map units: about 51 of 148 map frames have a different unit set, for example a 2x2 unit read as 3x3.
   - FAST_FORWARD is found on about 20 dark frames where it is not. On almost black pixels, the codec noise becomes edges in the saturation channel.
3. The interpreter thresholds and templates were made on lossless frames. #130 checks if the interpreter reads decoded frames correctly.
4. H.265 gives no better results than H.264 from 8M, and its decode is 2 to 3 times slower.
5. A smaller frame (`max_size` 1600) makes the unit detail results worse.

A check on the phone compared 3 decoded frames with raw frames of the same still screen. The pixel difference is mean 0.37 to 0.50, p99 2 to 4, max 10 to 13, at each bit rate. The software encoder is a little cleaner (mean +0.07). Only one dark screen was available, so this check is small.

#### Selected setting

H.264, `max_size` 0, `video_bit_rate` 8M to 16M.

#### Procedure to reproduce

1. Push `scrcpy-server` 5.0.1 to `/data/local/tmp`, forward a port to `localabstract:scrcpy_<scid>`, and start the server with `app_process` and `tunnel_forward=true audio=false control=false`. Run it once with `list_encoders=true`.
2. For each setting, read the stream for 20 to 30 s. Record each packet: the PTS, the size, the keyframe flag, and the host arrival time. Decode with PyAV and record the decode time.
3. Clock offsets: the phone-to-host offset from 30 `adb shell date +%s%N` calls (shortest round trip). The phone realtime-to-monotonic offset from `dumpsys SurfaceFlinger --latency` against `date`.
4. Settle simulation: stop times every 10 ms; c0 is the first frame captured at or after the stop; c1 is the first frame captured 0.6 s or more after c0; the settle time is the arrival of c1 minus the stop time.
5. Interpreter check: select lossless frames from past runs, stratified by screen. Encode each frame as a still sequence of 10 frames at 10 frames each second with libx264 or libx265 (veryfast, zerolatency, no B-frames). Decode, and run the interpreter on the first frame, the frame after 1 s, and the lossless frame. Elements match when the type and content are equal and each box is within 6 px.

Send only read commands to the phone. Do not send a gesture.

## 3. grilling：剩下的需求

### 第 1 輪（2026-12-11）

1. gesture 以 scrcpy control socket 注入；`adb shell input` 為備案，啟動參數 `--gesture=scrcpy|adb` 切換，預設 scrcpy。swipe 由 service 拆成每 16 ms 一次的 move 事件。
2. AC3 的時間：service 只能知道自己送出 gesture 的時間，不知道手機實際執行的時間。回覆只帶 service 送出前後的時間，不帶推算的手機時間。AC3 寫「host time when the device ran the gesture」是過早指定；它的用途是標注「哪個時間點有操作」，重播還沒有要實作。
3. 手機斷線或 scrcpy 掛掉：自動重連（遞增的重試間隔）；frame number 在 service 生命週期內不歸零；lease 以 DEVICE_LOST 結束；錄影以 DEVICE_LOST 停止；訂閱者先收到中斷事件，再收到新的 config packet。
4. 錄影：Annex-B `.h264` 加同名 `.index.jsonl`。索引第一行是 meta（開始 wall time、codec、寬高、clock offset），之後每幀一行，offset 重估時另寫一行事件。預設檔名 `{yyyyMMdd-HHmmss}-{client_name}`。兩個檔任一存在就拒絕。MP4 轉換不在 #129。
5. 只用命令列參數：`--serial`（必填）、`--socket`、`--idle-timeout`（120s）、`--record-dir`（`data/recordings`）、`--record-name`、`--codec`（h264）、`--bit-rate`（8M）、`--max-size`（0）、`--gesture`（scrcpy）、`--scrcpy-server`、`--offset-interval`（60s）。
6. gesture 和 renew 都讓閒置時間重新計算。
7. scrcpy-server 固定 5.0.1，`scripts/fetch_scrcpy_server.sh` 下載並比對 sha256，放 gitignored 的 `device/third_party/`。service 啟動時 push 到手機。
8. Go module `device/`；proto 在 `proto/ggge/device/v1/`；產生的 Go 程式碼 commit；Python stub 和 client 留給 #130。用 `uv run --with grpcio-tools` 的 protoc 加 `go install` 的 plugin，流程寫成 `scripts/gen_proto.sh`。~~另做 Go CLI `ggge-device`（status、watch、record、tap、release 等）。~~ 已撤回，見第 3 輪。
9. 測試只做介面的功能測試：fake device 加 fake clock，測 gRPC 介面的行為。不做錄影 fixture，不做 `-tags device` 的實機測試。
10. 寫 `docs/spec/device-service-protocol.md`。
11. 範圍只有 Go service、proto、spec、systemd 設定，不碰 Python agent 和 `run_loop_v2.py`。另外準備 systemd 設定檔，作為系統 service 並開機自動啟動。
12. 允許下載 Go module、protoc plugin、grpcio-tools、scrcpy-server。
13. 只在本地分支 commit；不 push、不開 PR、不 merge、不改 issue 本文；完成後通知使用者。

### 第 2 輪（2026-12-11）

14. 實機驗證由 Claude 自己操作手機：確認 scrcpy 注入和 adb 備案的 gesture 都被手機接受。gesture 次數盡量少，選不影響遊戲進度的位置。
15. systemd 用系統層級的 unit，開機自動啟動。repo 只放範本：`User`、`Group`、路徑和裝置序號用佔位符，不寫入實際的使用者。安裝步驟寫在 how-to。

合約的變更：`GestureDone` 刪除 `device_sent_ns`，只留 `host_sent_ns` 和 `host_done_ns`（service 的時間）。AC3 改為：the reply gives the service time before and after it sent the gesture.

### 第 3 輪（2026-12-12）

16. `ggge-device` 只做 server，不帶 client 子指令。原因：client 邏輯藏在 server 的執行檔裡，使用者看不出真正的介面是 gRPC 合約，而且 CLI 自己決定了 lease 的用法（每個指令取得一次 lease）。
17. engine 和 device 各自一個執行檔、一個職責，不合併，也不用 cobra。兩者沒有共用程式碼，生命週期和部署方式不同，而且都只有「啟動 server」一個指令。
18. `main.go` 跟 engine 一樣放在 module 根目錄，只解析參數、組裝依賴、啟動 server。沒有 `serve` 子指令。
19. client 一律在執行檔以外：agent 和腳本用 #130 的 Python client library（`grpcio` 由 uv 管理，不需要系統工具）。grpcurl 只是開發者選用的除錯工具，不是 client。
20. （未定）#130 之前，#129 的實機 lease 驗證用什麼 client。

### 第 4 輪（2026-12-12）：core 與傳輸層分開

21. `internal/service` 拆成 `internal/core`（不 import pb）和 `internal/transport/grpcserver`（只做 pb 轉換、第一則 open 的檢查、request_id、錯誤碼對應、stream 結束時結束對應的物件）。換協定時只換 transport。
22. core 的合約：`Status`、`ForceRelease`、`Subscribe(client, accept) → Subscription`、`Acquire(ctx, client, pid) → ControlSession`、`Run`。
    - `Subscription`：`Events()`、`Err()`、`StartRecording`、`StopRecording`、`Close()`。錄影結果一律走事件。
    - `ControlSession`：`Gesture`（同步回傳 service 時間）、`Renew`、`Release`、`Done()`、`Reason()`。沒有 `Close()`：session 的存續由 `Acquire` 的 context 控制，context 結束就釋放 lease。
23. 依賴元件的合約維持，只改兩處：`lease.Manager` 的 `Acquire` 拒絕時一次回傳持有者和剩餘時間（`*HeldError`），`End` 一次回傳被結束的持有者和剩餘時間；`link.Link` 加 `Size()`。
24. 一併修正：取得 lease 和「手機是否連上」在同一把鎖內判斷，手機斷線後不會再發出 lease。
25. 實作中的判斷：訂閱被 hub 斷開（overflow）時立刻結束，不再送 `RecordingStopped`，原因寫在錄影索引裡；`StartRecording` 和 `StopRecording` 在訂閱收下請求後才返回，所以之後發布的 packet 一定排在請求後面。
26. 測試分兩層：core 測規則（16 個），gRPC adapter 測對應（5 個）。共用的假手機放在 `internal/link/linktest`。

### 第 5 輪（2026-12-13）：兩層職責拆解與無計時器 lease

27. `Acquire` 的三條件改拆成兩層，每層只綁兩件事：
    - 第一層（`core.phoneSession`）：綁「手機連線 ↔ 所有權」。`Device` 改持有單一 `phone *phoneSession`，斷線時 `ps.close()` 原子結束當次連線的 lease（`EndDeviceLost`）並拒絕後續取得；`Status()` 與 `Gesture()` 直接對該 `phoneSession` 操作，不再分開查 `link` 與 `leases`。
    - 第二層（`ControlSession.Close()` + `grpcserver.Control`）：綁「所有權 ↔ control session 存活」。`Device.Acquire(client, pid)` 拿掉 `ctx` 並移除背景 `watch(ctx)` goroutine，改由呼叫端（`grpcserver.Control`）以 `defer cs.Close()` 同步釋放，與 `Subscribe` 對齊。
28. `internal/lease` 改為純同步、無 timer 的所有權狀態機：只靠 `expiresAt`（與單調遞增 `revision`）在操作進入時懶惰判定過期；`Touch`/`touchLocked` 更名為 `Renew`，新增 `Revoke()`，且 `Status()` 維持純唯讀，讓下一次 `Acquire` 接手已過期租約時仍能取得前任資訊（`ControlSession.ExpiredPrevious()`，目前僅留在 `lease`/`core` 與 log，不改 `.proto`）。原本的 `Done()`、`Reason()`、`EndReason`、`onEnd`、`Close` 全數自 `internal/lease` 移回 `core`（`phoneSession` + `ControlSession`），`grpcserver` 不再直接依賴 `internal/lease`。
29. 全模組僅 `lease` 使用 `clock.AfterFunc` / `clock.Timer`，一併自 `internal/clock` 移除。

### 第 6 輪（2026-12-13）：取消 idle timeout 與 Renew

30. 在本機 Unix socket 長連線模型下，client crash 或 `kill -9` 會由 OS 立即關閉 socket 並同步觸發 `defer cs.Close()` 釋放所有權；唯一需要 `idle_timeout` 的情境「行程活著但卡死」可改由 `GetStatus` + `ForceRelease` 處理。保留無 owner token 的 timeout 反而逼使 #130 Python client 必須維護背景心跳。因此決議完全取消 idle timeout 與 `Renew`：
    - `.proto` 與產生的 Go stub：自 `Status` 移除 `idle_timeout_s`、自 `LeaseHolder` 移除 `idle_remaining_s`、自 `LeaseGranted` 移除 `idle_timeout_s`（改為空訊息）、移除 `ControlRequest.renew` / `Renew`、`ControlEvent.renewed` / `Renewed` 與 `LEASE_END_REASON_IDLE_TIMEOUT`。
    - `device/main.go` 移除 `--idle-timeout` 參數。
    - `internal/lease` 精簡為純單一持有者鎖（`Acquire`、`Check`、`Release`、`Revoke`、`Status`）；`internal/core` 移除 `EndIdleTimeout`、`IdleTimeout`、`Renew` 與 `ExpiredPrevious`；`grpcserver` 同步移除對應欄位與請求分支。
    - 更新 `docs/spec/device-service-protocol.md`、`docs/how-to/device-service.md` 與 AC4 規則（控制權僅由 stream 生命週期、`Release`、`ForceRelease` 與 `DeviceLost` 決定）。
31. 收掉整個 `internal/lease` package：移除原本多餘的 `Manager` / `Lease` / `Holder` 包裝，將單一持有者鎖、型別（`Holder`、`HeldError`、`ErrLeaseHeld`）與狀態直接整併進 `core.phoneSession`（沿用單一把 `sync.Mutex`）與 `core.ControlSession`。
32. 將具體 `phoneSession` 與 `ControlSession` 實作移出 `core`，獨立成 `device/internal/phonesession`；`core` 僅定義並依賴 `PhoneConnector`、`PhoneSession` 與 `ControlSession` 合約，由 `main.go` 與測試組裝注入。
33. 自 `core` 移除 `Device.Run`、`PhoneConnector` 與 `Device.mu`：`Device` 在初始化後即持有不可變的三方法 `PhoneSession` 合約，並對外提供 `Publish`/`Interrupt`；連線與重連迴圈改由獨立的 `phonesession.Run` 維護，重連時僅替換 `phonesession.Session` 內部的 `link`，不再替換 `Device` 持有的 session。
34. 在 `core.PhoneSession` 新增 `Events() <-chan PhoneEvent`，移除 `phonesession.StreamSink` 與 `Device.Publish`/`Interrupt`；`core.New` 在 `Events() != nil` 時啟動內部 fan-out pipeline，當 `phonesession.Run` 結束並關閉 `Events()` 時自動級聯呼叫 `stream.Hub.Close()` 乾淨關閉所有 `Subscription`。
35. 將 `phonesession.Run` 收進 `phonesession.New(connector, clock, log)` 成為內部背景 goroutine，並新增同步且冪等的 `Session.Close()`；`main.go` 改先執行 `listen(*socket)` 再建立 `phone` 與 `dev`，結束時以 `phone.Close()` 收尾。

### 第 7 輪（2026-12-14）：移除 server 端錄影並簡化為單向 Subscribe

36. 錄影本質上等同於多開一條訂閱連線將接收的封包寫檔，因此將錄影職責移出 `ggge-device` 至 client 端：
    - 移除 `device/internal/record`、`--record-dir` / `--record-name` 參數與 `Status.default_recording_dir`。
    - 自 `proto/ggge/device/v1/device.proto` 移除 `StartRecording`、`StopRecording`、`RecordingStarted`、`RecordingStopped`、`RecordingRejected` 與 `StopReason`，並將 `Subscribe` 從雙向串流改為單向 server-streaming（`rpc Subscribe(SubscribeRequest) returns (stream SubscribeEvent)`）。
    - 移除 `clock.Clock.Wall()` 與 `core.Device` 對 `clock.Clock` 的依賴，同步移除 `stream.Hub.Cached()` 與 `Item.Offset` 推播。
37. 將核心型別（`PhoneEvent`、`Frame`、`Offset`、`Event`、`ErrOverflow`）與合約（`StreamHub`、`Subscription`）統一留在 `core`，對 `internal/stream` 做依賴反轉：`stream.Hub` 改為實作 `core.StreamHub`／`core.Subscription` 並直接消費 `phone.Events()` 做 fan-out，`hub.Subscribe()` 回傳含 `Events()`、`ID()`、`Done()`、`Err()` 與 `Close()` 的訂閱物件；`core.Device` 省去 `pipe` 與轉發 goroutine，`grpcserver` 不再依賴 `internal/stream` 且以 `<-sub.Done()` 優先檢查 `ErrOverflow`，改由 `main.go` 明確組裝 `phone.Events()` → `stream.NewHub` → `core.New`。

## 4. 合約草稿（grilling 前）

```proto
syntax = "proto3";

package ggge.device.v1;

// Time convention:
// - host_*_ns: CLOCK_MONOTONIC of the host in nanoseconds. Python
//   time.monotonic_ns() reads the same clock.
// - device_*_ns: CLOCK_MONOTONIC of the phone in nanoseconds.
// - ClockOffset converts between the two. Each field states if it is
//   measured or derived with the offset.

service DeviceService {
  // ---- Short calls: any client, no lease needed ----

  rpc GetStatus(GetStatusRequest) returns (Status);

  // Administrator call: end the current lease now.
  rpc ForceRelease(ForceReleaseRequest) returns (ForceReleaseResponse);

  // ---- Long connections ----

  // Subscription. Any client. The service pushes every packet it receives.
  // A new subscriber first gets the cached config packet and every packet
  // since the last keyframe, then the live packets.
  // The client can start and stop one recording on this stream.
  // When the stream closes, the recording ends.
  rpc Subscribe(stream SubscribeRequest) returns (stream SubscribeEvent);

  // Control lease. Opening the stream asks for the lease. Gestures are sent
  // only on this stream. The service does not limit where a gesture touches:
  // danger areas are the client's responsibility. The first event is
  // LeaseGranted, or the stream ends with FAILED_PRECONDITION and the holder.
  // The lease ends when the client releases, when the stream closes, when the
  // idle timeout passes, or on ForceRelease.
  rpc Control(stream ControlRequest) returns (stream ControlEvent);
}

// ---------- Status ----------

message GetStatusRequest {}

message Status {
  string device_serial = 1;
  uint32 screen_width = 2;
  uint32 screen_height = 3;
  StreamConfig stream = 4;
  double idle_timeout_s = 5;          // set at service start
  LeaseHolder holder = 6;             // unset when nobody holds the lease
  string default_recording_dir = 7;   // set at service start
  string contract_version = 8;
  ClockOffset clock_offset = 9;
}

// device time = host time + offset_ns
message ClockOffset {
  int64 offset_ns = 1;
  int64 uncertainty_ns = 2;           // half of the best round trip
  int64 measured_host_ns = 3;         // when the service measured it
}

message StreamConfig {
  Codec codec = 1;
  uint32 bit_rate = 2;
  uint32 max_size = 3;                // 0: full resolution
}

message LeaseHolder {
  string client_name = 1;             // given by the client in ControlRequest.open
  uint32 client_pid = 2;
  int64 since_host_ns = 3;
  double idle_remaining_s = 4;
}

message ForceReleaseRequest {
  string reason = 1;
}

message ForceReleaseResponse {
  bool released = 1;                  // false: nobody held the lease
  LeaseHolder previous = 2;
}

// ---------- Frames ----------

enum Codec {
  CODEC_UNSPECIFIED = 0;
  CODEC_H264 = 1;
  CODEC_H265 = 2;
  CODEC_RAW = 3;                      // uncompressed pixels; see pixel_format (reserved for a later frame source)
}

enum PixelFormat {
  PIXEL_FORMAT_UNSPECIFIED = 0;       // compressed codecs
  PIXEL_FORMAT_RGBA8888 = 1;
}

message Frame {
  uint64 n = 1;                       // frame number, one sequence for the service lifetime
  Codec codec = 2;
  PixelFormat pixel_format = 3;
  uint32 width = 4;
  uint32 height = 5;
  int64 device_capture_ns = 6;        // measured: phone CLOCK_MONOTONIC (from the scrcpy PTS)
  int64 host_capture_ns = 7;          // derived: device_capture_ns - offset
  int64 host_receive_ns = 8;          // measured: arrival at the service
  bool keyframe = 9;
  bool config = 10;                   // codec config packet (SPS/PPS); carries no picture
  bool replay = 11;                   // part of the catch-up for a new subscriber
  bytes payload = 12;
}

// ---------- Subscription ----------

message SubscribeRequest {
  oneof op {
    Subscribe open = 1;
    StartRecording start_recording = 2;
    StopRecording stop_recording = 3;
  }
}

message Subscribe {
  string client_name = 1;
  repeated Codec accept = 2;          // the service refuses the stream if it cannot send one of these
}

message StartRecording {
  // Both are optional. Empty: the service uses the defaults set at its start.
  string directory = 1;
  string file_name = 2;
}

message StopRecording {}

message SubscribeEvent {
  oneof event {
    Frame frame = 1;
    RecordingStarted recording_started = 2;
    RecordingStopped recording_stopped = 3;
    StreamInterrupted interrupted = 4;
    RecordingRejected recording_rejected = 5;
  }
}

// The subscription continues; only the recording request fails.
message RecordingRejected {
  string reason = 1;                  // for example: the file already exists
  string path = 2;
}

message RecordingStarted {
  string recording_id = 1;
  string video_path = 2;              // config packet + H.264 packets, not encoded again
  string index_path = 3;              // one row per frame: n, device_capture_ns, host_capture_ns, host_receive_ns, keyframe
  int64 start_wall_unix_ns = 4;
  ClockOffset clock_offset = 7;       // the index also records each new estimate
  uint64 first_n = 5;                 // the first frame after the request
  uint64 keyframe_n = 6;              // the keyframe where the file starts
}

message RecordingStopped {
  string recording_id = 1;
  uint64 last_n = 2;
  StopReason reason = 3;
}

enum StopReason {
  STOP_REASON_UNSPECIFIED = 0;
  STOP_REASON_CLIENT = 1;
  STOP_REASON_DISCONNECT = 2;
  STOP_REASON_DEVICE_LOST = 3;
  STOP_REASON_ERROR = 4;
}

message StreamInterrupted {
  string reason = 1;                  // after a restart, the next frame is a config packet
}

// ---------- Control lease ----------

message ControlRequest {
  uint64 request_id = 1;
  oneof op {
    OpenLease open = 2;               // first message only
    Renew renew = 3;
    Release release = 4;
    Gesture gesture = 5;
  }
}

message OpenLease {
  string client_name = 1;
  uint32 client_pid = 2;
}

message Renew {}
message Release {}

// Screen pixels in the landscape frame (2340x1080).
message Point {
  int32 x = 1;
  int32 y = 2;
}

message Gesture {
  oneof kind {
    Tap tap = 1;
    Swipe swipe = 2;
    Key key = 3;
  }
}

message Tap {
  Point point = 1;
}

message Swipe {
  Point start = 1;
  Point end = 2;
  double duration_s = 3;
}

message Key {
  string code = 1;                    // Android key code name, for example KEYCODE_BACK
}

message ControlEvent {
  uint64 request_id = 1;              // 0 for events that answer no request
  oneof event {
    LeaseGranted granted = 2;
    Renewed renewed = 3;
    GestureDone gesture_done = 4;
    LeaseEnded ended = 5;             // the service closes the stream after it
    RequestError error = 6;
  }
}

message LeaseGranted {
  double idle_timeout_s = 1;
}

message Renewed {
  double idle_remaining_s = 1;
}

message GestureDone {
  int64 host_sent_ns = 1;             // measured: before the injection
  int64 host_done_ns = 2;             // measured: after the injection call returned
  // derived: host_sent_ns + offset. The injection path reports no phone time,
  // so this is an estimate.
  int64 device_sent_ns = 3;
}

message LeaseEnded {
  LeaseEndReason reason = 1;
}

enum LeaseEndReason {
  LEASE_END_REASON_UNSPECIFIED = 0;
  LEASE_END_REASON_RELEASED = 1;
  LEASE_END_REASON_IDLE_TIMEOUT = 2;
  LEASE_END_REASON_FORCED = 3;
  LEASE_END_REASON_DEVICE_LOST = 4;
}

message RequestError {
  string message = 1;                 // the lease stays; for example a bad gesture
}
```

## 5. 實作進度

### 5.1 實作時的判斷（grilling 之外）

- clock offset 不用 adb 呼叫估計：取滑動視窗（預設 60 s）內 `device_capture_ns - host_receive_ns` 的最大值。所以換算出的 host 時間晚了視窗內最小的傳輸延遲。`--offset-interval` 改為 `--offset-window`。
- config packet 也取一個 frame number。
- tap 按住 50 ms；swipe 每 16 ms 送一次 move。
- `Status` 加 `device_connected`。
- 手機未連線時，`Control` 以 `UNAVAILABLE` 拒絕。
- 訂閱者的緩衝為 1024 個 packet，滿了就以 `RESOURCE_EXHAUSTED` 斷開（解碼器不能跳過 packet）。
- 錄影檔案名稱不可含路徑分隔符；目錄不存在時自動建立。

### 5.2 實機驗證（2026-12-11，USB 3）

service 與錄影放在 scratchpad，不寫入 `data/`。當時用的 client 是後來撤回的 CLI 子指令（見第 3 輪）。

| 檢查 | 結果 |
|---|---|
| 啟動並連上手機 | 約 1.1 s 內開始串流，2340x1080，h264 |
| 兩個訂閱者同時收流 | 兩者的 frame number 一致；新訂閱者先收到 72 個補送 packet |
| 錄影 | `check1.h264` 用 ffprobe 解出 160 幀（161 個 packet，含 config packet）；同名再錄被拒絕 |
| 換算的 capture 時間 | receive − capture：中位數 12.8 ms，p90 17.2 ms，最大 31 ms |
| scrcpy tap | 畫面靜止 51 s 後，tap 送出 0.21 s 時畫面開始變化（叫出遊戲的省電遮罩面板，見下方更正） |
| scrcpy swipe（0.3 s） | 送出 0.17 s 時畫面開始變化（同上，叫出面板） |
| scrcpy swipe 拖開鎖定圖示 | 遊戲的省電遮罩解除，亮度從約 3 升到約 37，畫面回到關卡簡報 |
| adb 備案 tap | 送出前 1.5 s 畫面靜止（最大差 0.10），送出 0.27 s 時畫面開始變化（叫出面板） |
| 手機端 server 被 kill | 訂閱者收到 `interrupted`，0.8 s 內重新連上，frame number 繼續 |
| SIGINT 停止 service | 第一次留下 adb forward；修正（`2b195de`）後 forward、手機上的 server、socket 檔都清除 |

更正：前 3 次 gesture（tap、swipe、tap）時，遊戲停在自己的省電遮罩上：畫面幾乎全黑（平均亮度約 3）。`dumpsys` 顯示 Android 沒有鎖定（`isKeyguardShowing=false`），前景是遊戲。每次 gesture 都叫出遮罩的面板（時鐘、電量、「拖曳鎖定圖示以解鎖」），約 3 s 後面板消失，畫面回到原狀，遊戲狀態沒有前進。之前寫「遊戲往後翻了幾頁」是錯的。interpreter 在這種近黑畫面判出的 `battle_info_preview` 也不可信。

之後用 scrcpy 送 tap（1170,416）叫出面板，再 swipe（1170,416 → 1900,416，0.6 s）拖開鎖定圖示，遮罩解除。小模型 subagent 確認畫面是「機動戰士鋼彈UC HARD STAGE 1」的關卡簡報（`- TAP TO NEXT -`），沒有遮罩。這次驗證共送 5 次 gesture，遊戲進度沒有前進。

同一次驗證發現：service 剛連上就要求錄影時，因為還沒有 keyframe 而被拒絕。修正後（`e2067a9`）請求會等到第一個 keyframe。

#### 補測：keyframe 間隔與重構後唯讀驗證（2026-12-14）

以重編後的 `device/ggge-device` 連上實機 `R5CRC37JBYJ`（SM-G9900、Android 12、`2340x1080` H.264），透過唯讀 gRPC 測試工具（只呼叫 `GetStatus` 與 `Subscribe`，零手勢）量測 40.16 s（共 1202 幀、平均 29.93 fps）：

- **keyframe 週期**：分別在 `n=602`（`replay=true`，389,504 B）、`n=1202`（`delta_n=600`、`19.36 s`，389,600 B）與 `n=1802`（`delta_n=600`、`20.76 s`，83,536 B）收到 keyframe，確認 `c2.qti.avc.encoder` 穩定每 **600 個封包**產生一次 keyframe（在 30 fps 動態畫面約 20 s；先前靜止畫面 ~10.5 fps 則需 ~60 s 才會出第 602 幀，因此 30 s 內沒等到）。
- **replay 與關閉清理**：晚進訂閱者（`late-probe`）收到 `replay_count=2`（`config n=1` 加最近 keyframe `n=1802`）後無縫銜接 `first_live_n=1803`；全程服務 log 無 `WARN`，`SIGINT` 後正常印出 `phone session stopped` 並清除 Unix socket 與 `adb forward`。
- **結論**：單一 GOP 上限 600 封包遠低於 `maxCachedPackets = 4096`，維持超出上限才印 `WARN` 清空即可，無需另送 `TYPE_RESET_VIDEO`。

### 5.3 未做

- Python stub 和 client：#130。
- MP4 轉換：#133。
- systemd unit 沒有安裝到本機。
- 結單前待辦：開一張新單，讓使用者能知道 gesture 從送出到手機畫面反應的時間（類似 ping）。見 #129 留言 7618088016。
