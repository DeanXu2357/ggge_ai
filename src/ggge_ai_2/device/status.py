from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, cast

import grpc
from google.protobuf.json_format import MessageToDict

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

    def GetEnvironment(  # noqa: N802
        self, request: device_pb2.GetEnvironmentRequest, timeout: float
    ) -> device_pb2.Environment: ...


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


def read_environment(target: str, game_package: str, timeout: float = 20.0) -> dict[str, Any]:
    """Return each field of 'Environment', with the names of the contract."""
    request = device_pb2.GetEnvironmentRequest(game_package=game_package)
    with grpc.insecure_channel(target) as channel:
        # The generated gRPC module has no type information.
        stub = cast(_StatusStub, device_pb2_grpc.DeviceServiceStub(channel))
        try:
            environment = stub.GetEnvironment(request, timeout=timeout)
        except grpc.RpcError as error:
            if cast(grpc.Call, error).code() is not grpc.StatusCode.UNIMPLEMENTED:
                raise
            raise RuntimeError(
                "the device service has no GetEnvironment call; build it again and restart it,"
                " as docs/how-to/device-service.md tells"
            ) from error
    return MessageToDict(
        environment, preserving_proto_field_name=True, always_print_fields_with_no_presence=True
    )
