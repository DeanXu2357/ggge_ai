from __future__ import annotations

from ggge_ai_2.device.pb import device_pb2
from ggge_ai_2.device.status import ServiceInfo, service_info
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
