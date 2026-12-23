from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class PhoneState(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PHONE_STATE_UNSPECIFIED: _ClassVar[PhoneState]
    PHONE_STATE_IDLE: _ClassVar[PhoneState]
    PHONE_STATE_CONNECTING: _ClassVar[PhoneState]
    PHONE_STATE_CONNECTED: _ClassVar[PhoneState]
    PHONE_STATE_RETRYING: _ClassVar[PhoneState]

class PlatformKind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PLATFORM_KIND_UNSPECIFIED: _ClassVar[PlatformKind]
    PLATFORM_KIND_PHONE: _ClassVar[PlatformKind]
    PLATFORM_KIND_EMULATOR: _ClassVar[PlatformKind]

class GesturePath(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    GESTURE_PATH_UNSPECIFIED: _ClassVar[GesturePath]
    GESTURE_PATH_SCRCPY: _ClassVar[GesturePath]
    GESTURE_PATH_ADB: _ClassVar[GesturePath]

class Codec(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    CODEC_UNSPECIFIED: _ClassVar[Codec]
    CODEC_H264: _ClassVar[Codec]
    CODEC_H265: _ClassVar[Codec]
    CODEC_RAW: _ClassVar[Codec]

class PixelFormat(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PIXEL_FORMAT_UNSPECIFIED: _ClassVar[PixelFormat]
    PIXEL_FORMAT_RGBA8888: _ClassVar[PixelFormat]

class ControlEndReason(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    CONTROL_END_REASON_UNSPECIFIED: _ClassVar[ControlEndReason]
    CONTROL_END_REASON_RELEASED: _ClassVar[ControlEndReason]
    CONTROL_END_REASON_FORCED: _ClassVar[ControlEndReason]
    CONTROL_END_REASON_OVERFLOW: _ClassVar[ControlEndReason]
    CONTROL_END_REASON_STOPPED: _ClassVar[ControlEndReason]
PHONE_STATE_UNSPECIFIED: PhoneState
PHONE_STATE_IDLE: PhoneState
PHONE_STATE_CONNECTING: PhoneState
PHONE_STATE_CONNECTED: PhoneState
PHONE_STATE_RETRYING: PhoneState
PLATFORM_KIND_UNSPECIFIED: PlatformKind
PLATFORM_KIND_PHONE: PlatformKind
PLATFORM_KIND_EMULATOR: PlatformKind
GESTURE_PATH_UNSPECIFIED: GesturePath
GESTURE_PATH_SCRCPY: GesturePath
GESTURE_PATH_ADB: GesturePath
CODEC_UNSPECIFIED: Codec
CODEC_H264: Codec
CODEC_H265: Codec
CODEC_RAW: Codec
PIXEL_FORMAT_UNSPECIFIED: PixelFormat
PIXEL_FORMAT_RGBA8888: PixelFormat
CONTROL_END_REASON_UNSPECIFIED: ControlEndReason
CONTROL_END_REASON_RELEASED: ControlEndReason
CONTROL_END_REASON_FORCED: ControlEndReason
CONTROL_END_REASON_OVERFLOW: ControlEndReason
CONTROL_END_REASON_STOPPED: ControlEndReason

class GetStatusRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class Status(_message.Message):
    __slots__ = ("device_serial", "screen_width", "screen_height", "stream", "holder", "contract_version", "clock_offset", "phone_state", "build")
    DEVICE_SERIAL_FIELD_NUMBER: _ClassVar[int]
    SCREEN_WIDTH_FIELD_NUMBER: _ClassVar[int]
    SCREEN_HEIGHT_FIELD_NUMBER: _ClassVar[int]
    STREAM_FIELD_NUMBER: _ClassVar[int]
    HOLDER_FIELD_NUMBER: _ClassVar[int]
    CONTRACT_VERSION_FIELD_NUMBER: _ClassVar[int]
    CLOCK_OFFSET_FIELD_NUMBER: _ClassVar[int]
    PHONE_STATE_FIELD_NUMBER: _ClassVar[int]
    BUILD_FIELD_NUMBER: _ClassVar[int]
    device_serial: str
    screen_width: int
    screen_height: int
    stream: StreamConfig
    holder: Holder
    contract_version: str
    clock_offset: ClockOffset
    phone_state: PhoneState
    build: Build
    def __init__(self, device_serial: _Optional[str] = ..., screen_width: _Optional[int] = ..., screen_height: _Optional[int] = ..., stream: _Optional[_Union[StreamConfig, _Mapping]] = ..., holder: _Optional[_Union[Holder, _Mapping]] = ..., contract_version: _Optional[str] = ..., clock_offset: _Optional[_Union[ClockOffset, _Mapping]] = ..., phone_state: _Optional[_Union[PhoneState, str]] = ..., build: _Optional[_Union[Build, _Mapping]] = ...) -> None: ...

class Build(_message.Message):
    __slots__ = ("revision", "time", "modified")
    REVISION_FIELD_NUMBER: _ClassVar[int]
    TIME_FIELD_NUMBER: _ClassVar[int]
    MODIFIED_FIELD_NUMBER: _ClassVar[int]
    revision: str
    time: str
    modified: bool
    def __init__(self, revision: _Optional[str] = ..., time: _Optional[str] = ..., modified: _Optional[bool] = ...) -> None: ...

class ClockOffset(_message.Message):
    __slots__ = ("offset_ns", "window_ns", "updated_host_ns")
    OFFSET_NS_FIELD_NUMBER: _ClassVar[int]
    WINDOW_NS_FIELD_NUMBER: _ClassVar[int]
    UPDATED_HOST_NS_FIELD_NUMBER: _ClassVar[int]
    offset_ns: int
    window_ns: int
    updated_host_ns: int
    def __init__(self, offset_ns: _Optional[int] = ..., window_ns: _Optional[int] = ..., updated_host_ns: _Optional[int] = ...) -> None: ...

class StreamConfig(_message.Message):
    __slots__ = ("codec", "bit_rate", "max_size")
    CODEC_FIELD_NUMBER: _ClassVar[int]
    BIT_RATE_FIELD_NUMBER: _ClassVar[int]
    MAX_SIZE_FIELD_NUMBER: _ClassVar[int]
    codec: Codec
    bit_rate: int
    max_size: int
    def __init__(self, codec: _Optional[_Union[Codec, str]] = ..., bit_rate: _Optional[int] = ..., max_size: _Optional[int] = ...) -> None: ...

class Holder(_message.Message):
    __slots__ = ("client_name", "client_pid", "since_host_ns")
    CLIENT_NAME_FIELD_NUMBER: _ClassVar[int]
    CLIENT_PID_FIELD_NUMBER: _ClassVar[int]
    SINCE_HOST_NS_FIELD_NUMBER: _ClassVar[int]
    client_name: str
    client_pid: int
    since_host_ns: int
    def __init__(self, client_name: _Optional[str] = ..., client_pid: _Optional[int] = ..., since_host_ns: _Optional[int] = ...) -> None: ...

class ForceReleaseRequest(_message.Message):
    __slots__ = ("reason",)
    REASON_FIELD_NUMBER: _ClassVar[int]
    reason: str
    def __init__(self, reason: _Optional[str] = ...) -> None: ...

class ForceReleaseResponse(_message.Message):
    __slots__ = ("released", "previous")
    RELEASED_FIELD_NUMBER: _ClassVar[int]
    PREVIOUS_FIELD_NUMBER: _ClassVar[int]
    released: bool
    previous: Holder
    def __init__(self, released: _Optional[bool] = ..., previous: _Optional[_Union[Holder, _Mapping]] = ...) -> None: ...

class GetEnvironmentRequest(_message.Message):
    __slots__ = ("game_package",)
    GAME_PACKAGE_FIELD_NUMBER: _ClassVar[int]
    game_package: str
    def __init__(self, game_package: _Optional[str] = ...) -> None: ...

class Environment(_message.Message):
    __slots__ = ("service", "platform", "game", "parameters")
    SERVICE_FIELD_NUMBER: _ClassVar[int]
    PLATFORM_FIELD_NUMBER: _ClassVar[int]
    GAME_FIELD_NUMBER: _ClassVar[int]
    PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    service: ServiceVersion
    platform: PlatformVersion
    game: GameVersion
    parameters: EnvironmentParameters
    def __init__(self, service: _Optional[_Union[ServiceVersion, _Mapping]] = ..., platform: _Optional[_Union[PlatformVersion, _Mapping]] = ..., game: _Optional[_Union[GameVersion, _Mapping]] = ..., parameters: _Optional[_Union[EnvironmentParameters, _Mapping]] = ...) -> None: ...

class ServiceVersion(_message.Message):
    __slots__ = ("contract_version", "build", "scrcpy_server_version")
    CONTRACT_VERSION_FIELD_NUMBER: _ClassVar[int]
    BUILD_FIELD_NUMBER: _ClassVar[int]
    SCRCPY_SERVER_VERSION_FIELD_NUMBER: _ClassVar[int]
    contract_version: str
    build: Build
    scrcpy_server_version: str
    def __init__(self, contract_version: _Optional[str] = ..., build: _Optional[_Union[Build, _Mapping]] = ..., scrcpy_server_version: _Optional[str] = ...) -> None: ...

class PlatformVersion(_message.Message):
    __slots__ = ("serial", "kind", "manufacturer", "model", "hardware", "android_version", "android_sdk", "build_fingerprint")
    SERIAL_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    MANUFACTURER_FIELD_NUMBER: _ClassVar[int]
    MODEL_FIELD_NUMBER: _ClassVar[int]
    HARDWARE_FIELD_NUMBER: _ClassVar[int]
    ANDROID_VERSION_FIELD_NUMBER: _ClassVar[int]
    ANDROID_SDK_FIELD_NUMBER: _ClassVar[int]
    BUILD_FINGERPRINT_FIELD_NUMBER: _ClassVar[int]
    serial: str
    kind: PlatformKind
    manufacturer: str
    model: str
    hardware: str
    android_version: str
    android_sdk: int
    build_fingerprint: str
    def __init__(self, serial: _Optional[str] = ..., kind: _Optional[_Union[PlatformKind, str]] = ..., manufacturer: _Optional[str] = ..., model: _Optional[str] = ..., hardware: _Optional[str] = ..., android_version: _Optional[str] = ..., android_sdk: _Optional[int] = ..., build_fingerprint: _Optional[str] = ...) -> None: ...

class GameVersion(_message.Message):
    __slots__ = ("package", "version_name", "version_code", "updated_at")
    PACKAGE_FIELD_NUMBER: _ClassVar[int]
    VERSION_NAME_FIELD_NUMBER: _ClassVar[int]
    VERSION_CODE_FIELD_NUMBER: _ClassVar[int]
    UPDATED_AT_FIELD_NUMBER: _ClassVar[int]
    package: str
    version_name: str
    version_code: int
    updated_at: str
    def __init__(self, package: _Optional[str] = ..., version_name: _Optional[str] = ..., version_code: _Optional[int] = ..., updated_at: _Optional[str] = ...) -> None: ...

class EnvironmentParameters(_message.Message):
    __slots__ = ("display_width", "display_height", "display_density", "stream", "gesture_path", "offset_window_ns")
    DISPLAY_WIDTH_FIELD_NUMBER: _ClassVar[int]
    DISPLAY_HEIGHT_FIELD_NUMBER: _ClassVar[int]
    DISPLAY_DENSITY_FIELD_NUMBER: _ClassVar[int]
    STREAM_FIELD_NUMBER: _ClassVar[int]
    GESTURE_PATH_FIELD_NUMBER: _ClassVar[int]
    OFFSET_WINDOW_NS_FIELD_NUMBER: _ClassVar[int]
    display_width: int
    display_height: int
    display_density: int
    stream: StreamConfig
    gesture_path: GesturePath
    offset_window_ns: int
    def __init__(self, display_width: _Optional[int] = ..., display_height: _Optional[int] = ..., display_density: _Optional[int] = ..., stream: _Optional[_Union[StreamConfig, _Mapping]] = ..., gesture_path: _Optional[_Union[GesturePath, str]] = ..., offset_window_ns: _Optional[int] = ...) -> None: ...

class Frame(_message.Message):
    __slots__ = ("n", "codec", "pixel_format", "width", "height", "device_capture_ns", "host_capture_ns", "host_receive_ns", "keyframe", "config", "payload")
    N_FIELD_NUMBER: _ClassVar[int]
    CODEC_FIELD_NUMBER: _ClassVar[int]
    PIXEL_FORMAT_FIELD_NUMBER: _ClassVar[int]
    WIDTH_FIELD_NUMBER: _ClassVar[int]
    HEIGHT_FIELD_NUMBER: _ClassVar[int]
    DEVICE_CAPTURE_NS_FIELD_NUMBER: _ClassVar[int]
    HOST_CAPTURE_NS_FIELD_NUMBER: _ClassVar[int]
    HOST_RECEIVE_NS_FIELD_NUMBER: _ClassVar[int]
    KEYFRAME_FIELD_NUMBER: _ClassVar[int]
    CONFIG_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_FIELD_NUMBER: _ClassVar[int]
    n: int
    codec: Codec
    pixel_format: PixelFormat
    width: int
    height: int
    device_capture_ns: int
    host_capture_ns: int
    host_receive_ns: int
    keyframe: bool
    config: bool
    payload: bytes
    def __init__(self, n: _Optional[int] = ..., codec: _Optional[_Union[Codec, str]] = ..., pixel_format: _Optional[_Union[PixelFormat, str]] = ..., width: _Optional[int] = ..., height: _Optional[int] = ..., device_capture_ns: _Optional[int] = ..., host_capture_ns: _Optional[int] = ..., host_receive_ns: _Optional[int] = ..., keyframe: _Optional[bool] = ..., config: _Optional[bool] = ..., payload: _Optional[bytes] = ...) -> None: ...

class StreamInterrupted(_message.Message):
    __slots__ = ("reason",)
    REASON_FIELD_NUMBER: _ClassVar[int]
    reason: str
    def __init__(self, reason: _Optional[str] = ...) -> None: ...

class ControlRequest(_message.Message):
    __slots__ = ("request_id", "open", "release", "gesture")
    REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    OPEN_FIELD_NUMBER: _ClassVar[int]
    RELEASE_FIELD_NUMBER: _ClassVar[int]
    GESTURE_FIELD_NUMBER: _ClassVar[int]
    request_id: int
    open: OpenControl
    release: Release
    gesture: Gesture
    def __init__(self, request_id: _Optional[int] = ..., open: _Optional[_Union[OpenControl, _Mapping]] = ..., release: _Optional[_Union[Release, _Mapping]] = ..., gesture: _Optional[_Union[Gesture, _Mapping]] = ...) -> None: ...

class OpenControl(_message.Message):
    __slots__ = ("client_name", "client_pid", "accept")
    CLIENT_NAME_FIELD_NUMBER: _ClassVar[int]
    CLIENT_PID_FIELD_NUMBER: _ClassVar[int]
    ACCEPT_FIELD_NUMBER: _ClassVar[int]
    client_name: str
    client_pid: int
    accept: _containers.RepeatedScalarFieldContainer[Codec]
    def __init__(self, client_name: _Optional[str] = ..., client_pid: _Optional[int] = ..., accept: _Optional[_Iterable[_Union[Codec, str]]] = ...) -> None: ...

class Release(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class Point(_message.Message):
    __slots__ = ("x", "y")
    X_FIELD_NUMBER: _ClassVar[int]
    Y_FIELD_NUMBER: _ClassVar[int]
    x: int
    y: int
    def __init__(self, x: _Optional[int] = ..., y: _Optional[int] = ...) -> None: ...

class Gesture(_message.Message):
    __slots__ = ("tap", "swipe", "key")
    TAP_FIELD_NUMBER: _ClassVar[int]
    SWIPE_FIELD_NUMBER: _ClassVar[int]
    KEY_FIELD_NUMBER: _ClassVar[int]
    tap: Tap
    swipe: Swipe
    key: Key
    def __init__(self, tap: _Optional[_Union[Tap, _Mapping]] = ..., swipe: _Optional[_Union[Swipe, _Mapping]] = ..., key: _Optional[_Union[Key, _Mapping]] = ...) -> None: ...

class Tap(_message.Message):
    __slots__ = ("point",)
    POINT_FIELD_NUMBER: _ClassVar[int]
    point: Point
    def __init__(self, point: _Optional[_Union[Point, _Mapping]] = ...) -> None: ...

class Swipe(_message.Message):
    __slots__ = ("start", "end", "duration_s")
    START_FIELD_NUMBER: _ClassVar[int]
    END_FIELD_NUMBER: _ClassVar[int]
    DURATION_S_FIELD_NUMBER: _ClassVar[int]
    start: Point
    end: Point
    duration_s: float
    def __init__(self, start: _Optional[_Union[Point, _Mapping]] = ..., end: _Optional[_Union[Point, _Mapping]] = ..., duration_s: _Optional[float] = ...) -> None: ...

class Key(_message.Message):
    __slots__ = ("code",)
    CODE_FIELD_NUMBER: _ClassVar[int]
    code: str
    def __init__(self, code: _Optional[str] = ...) -> None: ...

class ControlEvent(_message.Message):
    __slots__ = ("request_id", "granted", "gesture_done", "ended", "error", "frame", "interrupted")
    REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    GRANTED_FIELD_NUMBER: _ClassVar[int]
    GESTURE_DONE_FIELD_NUMBER: _ClassVar[int]
    ENDED_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    FRAME_FIELD_NUMBER: _ClassVar[int]
    INTERRUPTED_FIELD_NUMBER: _ClassVar[int]
    request_id: int
    granted: ControlGranted
    gesture_done: GestureDone
    ended: ControlEnded
    error: RequestError
    frame: Frame
    interrupted: StreamInterrupted
    def __init__(self, request_id: _Optional[int] = ..., granted: _Optional[_Union[ControlGranted, _Mapping]] = ..., gesture_done: _Optional[_Union[GestureDone, _Mapping]] = ..., ended: _Optional[_Union[ControlEnded, _Mapping]] = ..., error: _Optional[_Union[RequestError, _Mapping]] = ..., frame: _Optional[_Union[Frame, _Mapping]] = ..., interrupted: _Optional[_Union[StreamInterrupted, _Mapping]] = ...) -> None: ...

class ControlGranted(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GestureDone(_message.Message):
    __slots__ = ("host_sent_ns", "host_done_ns")
    HOST_SENT_NS_FIELD_NUMBER: _ClassVar[int]
    HOST_DONE_NS_FIELD_NUMBER: _ClassVar[int]
    host_sent_ns: int
    host_done_ns: int
    def __init__(self, host_sent_ns: _Optional[int] = ..., host_done_ns: _Optional[int] = ...) -> None: ...

class ControlEnded(_message.Message):
    __slots__ = ("reason",)
    REASON_FIELD_NUMBER: _ClassVar[int]
    reason: ControlEndReason
    def __init__(self, reason: _Optional[_Union[ControlEndReason, str]] = ...) -> None: ...

class RequestError(_message.Message):
    __slots__ = ("message",)
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    message: str
    def __init__(self, message: _Optional[str] = ...) -> None: ...
