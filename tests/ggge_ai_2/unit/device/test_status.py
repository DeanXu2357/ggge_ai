from __future__ import annotations

import pytest

from ggge_ai_2.device.pb import device_pb2
from ggge_ai_2.device.status import ServiceInfo, read_environment, service_info
from tests.ggge_ai_2.unit.device.fake_service import FakeService, serve


def test_service_info_gives_the_build_and_the_stream_of_the_service() -> None:
    status = device_pb2.Status(
        contract_version="2",
        stream=device_pb2.StreamConfig(
            codec=device_pb2.CODEC_H264, bit_rate=32_000_000, max_size=0
        ),
        build=device_pb2.Build(
            revision="04bc1db9a95702ba2a6f56e9746f5cba6b70a202",
            time="2026-12-17T11:40:07Z",
            modified=True,
        ),
    )

    with serve(FakeService(status=status)) as target:
        info = service_info(target)

    assert info == ServiceInfo(
        contract_version="2",
        build_revision="04bc1db9a95702ba2a6f56e9746f5cba6b70a202",
        build_time="2026-12-17T11:40:07Z",
        build_modified=True,
        codec="h264",
        bit_rate=32_000_000,
        max_size=0,
    )


ENVIRONMENT = device_pb2.Environment(
    service=device_pb2.ServiceVersion(
        contract_version="2",
        build=device_pb2.Build(revision="a978c3ab022acdb9", time="2026-12-18T14:41:00Z"),
        scrcpy_server_version="5.0.1",
    ),
    platform=device_pb2.PlatformVersion(
        serial="TEST",
        kind=device_pb2.PLATFORM_KIND_PHONE,
        manufacturer="samsung",
        model="SM-G9900",
        hardware="qcom",
        android_version="12",
        android_sdk=31,
        build_fingerprint="samsung/r9q",
    ),
    game=device_pb2.GameVersion(
        package="com.example.game",
        version_name="2.9.0",
        version_code=26120900,
        updated_at="2026-12-17 12:46:08",
    ),
    parameters=device_pb2.EnvironmentParameters(
        display_width=1080,
        display_height=2340,
        display_density=480,
        stream=device_pb2.StreamConfig(codec=device_pb2.CODEC_H264, bit_rate=32_000_000),
        gesture_path=device_pb2.GESTURE_PATH_SCRCPY,
        offset_window_ns=60_000_000_000,
    ),
)


def test_the_environment_has_each_field_of_the_answer_also_a_zero() -> None:
    fake = FakeService(environment=ENVIRONMENT)

    with serve(fake) as target:
        environment = read_environment(target, "com.example.game")

    assert fake.game_package == "com.example.game"
    assert environment == {
        "service": {
            "contract_version": "2",
            "build": {
                "revision": "a978c3ab022acdb9",
                "time": "2026-12-18T14:41:00Z",
                "modified": False,
            },
            "scrcpy_server_version": "5.0.1",
        },
        "platform": {
            "serial": "TEST",
            "kind": "PLATFORM_KIND_PHONE",
            "manufacturer": "samsung",
            "model": "SM-G9900",
            "hardware": "qcom",
            "android_version": "12",
            "android_sdk": 31,
            "build_fingerprint": "samsung/r9q",
        },
        "game": {
            "package": "com.example.game",
            "version_name": "2.9.0",
            "version_code": "26120900",
            "updated_at": "2026-12-17 12:46:08",
        },
        "parameters": {
            "display_width": 1080,
            "display_height": 2340,
            "display_density": 480,
            "stream": {"codec": "CODEC_H264", "bit_rate": 32_000_000, "max_size": 0},
            "gesture_path": "GESTURE_PATH_SCRCPY",
            "offset_window_ns": "60000000000",
        },
    }


def test_a_service_without_the_call_gives_what_to_do() -> None:
    with (
        serve(FakeService()) as target,
        pytest.raises(RuntimeError, match="docs/how-to/device-service.md"),
    ):
        read_environment(target, "com.example.game")
