from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from ggge_ai_2.actuator.contract import Dispatch, GestureBlocked, Key, Rect, Swipe, Tap
from ggge_ai_2.actuator.service import ServiceActuator
from ggge_ai_2.device.pb import device_pb2

BAND = (Rect(0, 0, 100, 100),)


@dataclass
class FakeChannel:
    times: tuple[int, int] = (1_500_000_000, 1_600_000_000)
    sent: list[tuple[device_pb2.Gesture, float]] = field(default_factory=list)

    def gesture(self, gesture: device_pb2.Gesture, timeout: float) -> tuple[int, int]:
        self.sent.append((gesture, timeout))
        return self.times


def test_tap_swipe_and_key_reach_the_service_as_proto_gestures():
    channel = FakeChannel()
    actuator = ServiceActuator(channel)

    actuator.dispatch(Tap((110, 120)), ())
    actuator.dispatch(Swipe((101, 102), (203, 204), 0.3), ())
    actuator.dispatch(Key("KEYCODE_BACK"), ())

    tap, swipe, key = (gesture for gesture, _ in channel.sent)
    assert tap.tap.point == device_pb2.Point(x=110, y=120)
    assert swipe.swipe.start == device_pb2.Point(x=101, y=102)
    assert swipe.swipe.end == device_pb2.Point(x=203, y=204)
    assert swipe.swipe.duration_s == pytest.approx(0.3)
    assert key.key.code == "KEYCODE_BACK"
    assert {timeout for _, timeout in channel.sent} == {5.0}


def test_dispatch_gives_the_service_times_in_seconds():
    actuator = ServiceActuator(FakeChannel())

    assert actuator.dispatch(Tap((150, 150)), BAND) == Dispatch(1.5, 1.6)


@pytest.mark.parametrize(
    "gesture",
    [Tap((10, 10)), Swipe((150, 150), (50, 50), 0.3), Swipe((50, 50), (150, 150), 0.3)],
)
def test_gesture_in_the_band_is_blocked_and_not_sent(gesture: Tap | Swipe):
    channel = FakeChannel()

    with pytest.raises(GestureBlocked):
        ServiceActuator(channel).dispatch(gesture, BAND)

    assert channel.sent == []


def test_key_is_never_blocked():
    channel = FakeChannel()

    ServiceActuator(channel).dispatch(Key("KEYCODE_BACK"), BAND)

    assert len(channel.sent) == 1
