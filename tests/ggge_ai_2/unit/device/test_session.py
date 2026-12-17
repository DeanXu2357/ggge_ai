from __future__ import annotations

import os
import threading
import time

import grpc
import pytest

from ggge_ai_2.device.pb import device_pb2
from ggge_ai_2.device.session import DeviceSession, GestureRejected, Packet, SessionEnded
from tests.ggge_ai_2.unit.device.fake_service import FakeService, serve

TAP = device_pb2.Gesture(tap=device_pb2.Tap(point=device_pb2.Point(x=5, y=6)))


def ignore(packet: Packet) -> None:
    pass


def nothing() -> None:
    pass


def open_session(target: str, **callbacks) -> DeviceSession:
    return DeviceSession.open(
        target,
        "test",
        callbacks.get("on_packet", ignore),
        callbacks.get("on_interrupted", nothing),
        timeout=2.0,
    )


def frame_event(n: int, host_capture_ns: int, config: bool = False) -> device_pb2.ControlEvent:
    return device_pb2.ControlEvent(
        frame=device_pb2.Frame(
            n=n,
            host_capture_ns=host_capture_ns,
            config=config,
            keyframe=n == 2,
            payload=bytes([n]),
        )
    )


def gesture_in_background(session: DeviceSession, timeout: float = 2.0):
    result: dict[str, object] = {}

    def run() -> None:
        try:
            result["value"] = session.gesture(TAP, timeout)
        except Exception as error:
            result["error"] = error

    thread = threading.Thread(target=run)
    thread.start()
    return thread, result


def test_open_sends_the_client_name_and_accepts_only_h264():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        request = fake.next_request()
        session.close()

    assert request.open.client_name == "test"
    assert request.open.client_pid == os.getpid()
    assert list(request.open.accept) == [device_pb2.CODEC_H264]


def test_open_raises_when_another_client_holds_the_session():
    fake = FakeService(abort=grpc.StatusCode.FAILED_PRECONDITION)
    with serve(fake) as target, pytest.raises(SessionEnded, match="held by other-client"):
        open_session(target)


def test_open_names_the_target_when_no_service_listens():
    with pytest.raises(SessionEnded, match="/nonexistent/ggge.sock"):
        DeviceSession.open("unix:///nonexistent/ggge.sock", "test", ignore, nothing, timeout=0.5)


def test_frames_reach_on_packet_in_order():
    fake = FakeService()
    packets: list[Packet] = []
    arrived = threading.Event()

    def on_packet(packet: Packet) -> None:
        packets.append(packet)
        if len(packets) == 3:
            arrived.set()

    with serve(fake) as target:
        session = open_session(target, on_packet=on_packet)
        fake.send(frame_event(1, 100, config=True))
        fake.send(frame_event(2, 200))
        fake.send(frame_event(3, 300))
        assert arrived.wait(2.0)
        session.close()

    assert packets == [
        Packet(1, 100, config=True, keyframe=False, payload=b"\x01"),
        Packet(2, 200, config=False, keyframe=True, payload=b"\x02"),
        Packet(3, 300, config=False, keyframe=False, payload=b"\x03"),
    ]


def test_gesture_returns_the_service_times():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        fake.next_request()
        ids = []
        for sent in (100, 300):
            thread, result = gesture_in_background(session)
            request = fake.next_request()
            ids.append(request.request_id)
            assert request.gesture == TAP
            fake.send(
                device_pb2.ControlEvent(
                    request_id=request.request_id,
                    gesture_done=device_pb2.GestureDone(host_sent_ns=sent, host_done_ns=sent + 100),
                )
            )
            thread.join(2.0)
            assert result["value"] == (sent, sent + 100)
        session.close()

    assert len(set(ids)) == 2


def test_gesture_error_raises_gesture_rejected():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        fake.next_request()
        thread, result = gesture_in_background(session)
        request = fake.next_request()
        fake.send(
            device_pb2.ControlEvent(
                request_id=request.request_id,
                error=device_pb2.RequestError(message="bad key"),
            )
        )
        thread.join(2.0)
        session.close()

    error = result["error"]
    assert isinstance(error, GestureRejected)
    assert str(error) == "bad key"


def test_gesture_without_reply_raises_within_the_timeout():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            session.gesture(TAP, 0.2)
        elapsed = time.monotonic() - started
        session.close()

    assert elapsed < 1.0


def test_ended_fails_a_pending_gesture_with_the_reason():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        fake.next_request()
        thread, result = gesture_in_background(session)
        fake.next_request()
        fake.send(
            device_pb2.ControlEvent(
                ended=device_pb2.ControlEnded(reason=device_pb2.CONTROL_END_REASON_OVERFLOW)
            )
        )
        thread.join(2.0)
        session.close()

    error = result["error"]
    assert isinstance(error, SessionEnded)
    assert str(error) == "CONTROL_END_REASON_OVERFLOW"


def test_interrupted_calls_on_interrupted():
    fake = FakeService()
    called = threading.Event()
    with serve(fake) as target:
        session = open_session(target, on_interrupted=called.set)
        fake.send(
            device_pb2.ControlEvent(interrupted=device_pb2.StreamInterrupted(reason="restart"))
        )
        assert called.wait(2.0)
        session.close()


def test_close_sends_release():
    fake = FakeService()
    with serve(fake) as target:
        session = open_session(target)
        fake.next_request()
        session.close()
        request = fake.next_request()

    assert request.WhichOneof("op") == "release"
