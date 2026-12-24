from __future__ import annotations

import queue
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import grpc

from ggge_ai_2.device.pb import device_pb2, device_pb2_grpc


class FakeService(device_pb2_grpc.DeviceServiceServicer):
    """A device service in the test process. The test sends the events and reads the
    requests."""

    def __init__(
        self,
        grant: bool = True,
        abort: grpc.StatusCode | None = None,
        status: device_pb2.Status | None = None,
        environment: device_pb2.Environment | None = None,
    ) -> None:
        self.grant = grant
        self.abort = abort
        self.status = status or device_pb2.Status()
        self.environment = environment
        self.game_package: str | None = None
        self.requests: queue.Queue[device_pb2.ControlRequest] = queue.Queue()
        self.events: queue.Queue[device_pb2.ControlEvent | None] = queue.Queue()

    def send(self, event: device_pb2.ControlEvent) -> None:
        self.events.put(event)

    def next_request(self, timeout: float = 2.0) -> device_pb2.ControlRequest:
        return self.requests.get(timeout=timeout)

    def GetStatus(self, request, context):  # noqa: N802
        return self.status

    def GetEnvironment(self, request, context):  # noqa: N802
        if self.environment is None:
            context.abort(grpc.StatusCode.UNIMPLEMENTED, "Method not found!")
        self.game_package = request.game_package
        return self.environment

    def Control(self, request_iterator, context):  # noqa: N802
        if self.abort is not None:
            context.abort(self.abort, "held by other-client")
        threading.Thread(target=self._read, args=(request_iterator,), daemon=True).start()
        if self.grant:
            yield device_pb2.ControlEvent(granted=device_pb2.ControlGranted())
        while context.is_active():
            try:
                event = self.events.get(timeout=0.05)
            except queue.Empty:
                continue
            if event is None:
                return
            yield event
            if event.WhichOneof("event") == "ended":
                return

    def _read(self, request_iterator) -> None:
        try:
            for request in request_iterator:
                self.requests.put(request)
                if request.WhichOneof("op") == "release":
                    self.send(
                        device_pb2.ControlEvent(
                            ended=device_pb2.ControlEnded(
                                reason=device_pb2.CONTROL_END_REASON_RELEASED
                            )
                        )
                    )
        except grpc.RpcError:
            pass


@contextmanager
def serve(fake: FakeService) -> Iterator[str]:
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    device_pb2_grpc.add_DeviceServiceServicer_to_server(fake, server)
    port = server.add_insecure_port("localhost:0")
    server.start()
    try:
        yield f"localhost:{port}"
    finally:
        fake.events.put(None)
        server.stop(grace=None)
