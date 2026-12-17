from __future__ import annotations

import itertools
import os
import queue
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Protocol, cast

import grpc

from ggge_ai_2.device.pb import device_pb2, device_pb2_grpc


@dataclass(frozen=True)
class Packet:
    n: int
    host_capture_ns: int
    config: bool
    keyframe: bool
    payload: bytes


class SessionEnded(Exception):
    pass


class GestureRejected(Exception):
    pass


class _ControlCall(Protocol):
    def __iter__(self) -> Iterator[device_pb2.ControlEvent]: ...
    def cancel(self) -> bool: ...


class _Stub(Protocol):
    def Control(self, requests: Iterator[device_pb2.ControlRequest]) -> _ControlCall: ...  # noqa: N802


_Requests = queue.Queue[device_pb2.ControlRequest | None]


class DeviceSession:
    """The control session of one client: the frame packets and the gestures of the phone."""

    def __init__(
        self,
        target: str,
        channel: grpc.Channel,
        requests: _Requests,
        on_packet: Callable[[Packet], None],
        on_interrupted: Callable[[], None],
    ) -> None:
        self._target = target
        self._channel = channel
        self._requests = requests
        self._on_packet = on_packet
        self._on_interrupted = on_interrupted
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._pending: dict[int, Future[tuple[int, int]]] = {}
        self._granted = threading.Event()
        self._ended: SessionEnded | None = None
        self._reader: threading.Thread | None = None

    @classmethod
    def open(
        cls,
        target: str,
        client_name: str,
        on_packet: Callable[[Packet], None],
        on_interrupted: Callable[[], None],
        timeout: float = 10.0,
    ) -> DeviceSession:
        channel = grpc.insecure_channel(target)
        requests: _Requests = queue.Queue()
        session = cls(target, channel, requests, on_packet, on_interrupted)
        opening = device_pb2.OpenControl(
            client_name=client_name, client_pid=os.getpid(), accept=[device_pb2.CODEC_H264]
        )
        requests.put(device_pb2.ControlRequest(request_id=session._next_id(), open=opening))
        # The generated gRPC module has no type information.
        stub = cast(_Stub, device_pb2_grpc.DeviceServiceStub(channel))
        call = stub.Control(iter(requests.get, None))
        session._reader = threading.Thread(target=session._read, args=(call,), daemon=True)
        session._reader.start()
        if not session._granted.wait(timeout):
            session._fail(SessionEnded(f"{target}: no grant in {timeout} s"))
            call.cancel()
        if session._ended is not None:
            session._stop()
            raise session._ended
        return session

    def gesture(self, gesture: device_pb2.Gesture, timeout: float) -> tuple[int, int]:
        future: Future[tuple[int, int]] = Future()
        with self._lock:
            if self._ended is not None:
                raise self._ended
            request_id = next(self._ids)
            self._pending[request_id] = future
        self._requests.put(device_pb2.ControlRequest(request_id=request_id, gesture=gesture))
        try:
            return future.result(timeout)
        except TimeoutError:
            with self._lock:
                self._pending.pop(request_id, None)
            raise TimeoutError(f"{self._target}: no reply to gesture {request_id} in {timeout} s")

    def close(self) -> None:
        if self._ended is None:
            release = device_pb2.Release()
            self._requests.put(
                device_pb2.ControlRequest(request_id=self._next_id(), release=release)
            )
        self._stop()

    def _next_id(self) -> int:
        with self._lock:
            return next(self._ids)

    def _stop(self) -> None:
        self._requests.put(None)
        if self._reader is not None:
            self._reader.join(timeout=2.0)
        self._channel.close()

    def _read(self, call: _ControlCall) -> None:
        try:
            for event in call:
                self._dispatch(event)
        except grpc.RpcError as error:
            rpc = cast(grpc.Call, error)
            self._fail(SessionEnded(f"{self._target}: {rpc.code().name} {rpc.details()}"))
        self._fail(SessionEnded(f"{self._target}: the service closed the stream"))

    def _dispatch(self, event: device_pb2.ControlEvent) -> None:
        match event.WhichOneof("event"):
            case "granted":
                self._granted.set()
            case "frame":
                frame = event.frame
                self._on_packet(
                    Packet(
                        frame.n, frame.host_capture_ns, frame.config, frame.keyframe, frame.payload
                    )
                )
            case "interrupted":
                self._on_interrupted()
            case "gesture_done":
                done = event.gesture_done
                self._settle(event.request_id, result=(done.host_sent_ns, done.host_done_ns))
            case "error":
                self._settle(event.request_id, error=GestureRejected(event.error.message))
            case "ended":
                self._fail(SessionEnded(device_pb2.ControlEndReason.Name(event.ended.reason)))
            case _:
                pass

    def _settle(
        self,
        request_id: int,
        result: tuple[int, int] | None = None,
        error: Exception | None = None,
    ) -> None:
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future is None:
            return
        if error is not None:
            future.set_exception(error)
        elif result is not None:
            future.set_result(result)

    def _fail(self, ended: SessionEnded) -> None:
        with self._lock:
            if self._ended is not None:
                return
            self._ended = ended
            pending = list(self._pending.values())
            self._pending.clear()
        for future in pending:
            future.set_exception(ended)
        self._granted.set()
