from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

import grpc

from ggge_ai_2.device.pb import device_pb2, device_pb2_grpc


@dataclass(frozen=True)
class ServiceInfo:
    """The version and the stream settings of the device service."""

    contract_version: str
    build_revision: str
    build_time: str
    build_modified: bool
    codec: str
    bit_rate: int
    max_size: int


class _StatusStub(Protocol):
    def GetStatus(  # noqa: N802
        self, request: device_pb2.GetStatusRequest, timeout: float
    ) -> device_pb2.Status: ...


def service_info(target: str, timeout: float = 5.0) -> ServiceInfo:
    with grpc.insecure_channel(target) as channel:
        # The generated gRPC module has no type information.
        stub = cast(_StatusStub, device_pb2_grpc.DeviceServiceStub(channel))
        status = stub.GetStatus(device_pb2.GetStatusRequest(), timeout=timeout)
    return ServiceInfo(
        contract_version=status.contract_version,
        build_revision=status.build.revision,
        build_time=status.build.time,
        build_modified=status.build.modified,
        codec=device_pb2.Codec.Name(status.stream.codec).removeprefix("CODEC_").lower(),
        bit_rate=status.stream.bit_rate,
        max_size=status.stream.max_size,
    )
