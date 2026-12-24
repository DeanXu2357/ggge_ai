from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.actuator.contract import (
    Dispatch,
    Gesture,
    GestureBlocked,
    Key,
    Rect,
    ScreenPoint,
    Swipe,
    Tap,
)
from ggge_ai_2.device.pb import device_pb2


class GestureChannel(Protocol):
    def gesture(self, gesture: device_pb2.Gesture, timeout: float) -> tuple[int, int]: ...


def _touched_points(gesture: Gesture) -> tuple[ScreenPoint, ...]:
    match gesture:
        case Tap(point):
            return (point,)
        case Swipe(start, end, _):
            return (start, end)
        case Key():
            return ()


def _point(point: ScreenPoint) -> device_pb2.Point:
    x, y = point
    return device_pb2.Point(x=x, y=y)


def _proto(gesture: Gesture) -> device_pb2.Gesture:
    match gesture:
        case Tap(point):
            return device_pb2.Gesture(tap=device_pb2.Tap(point=_point(point)))
        case Swipe(start, end, duration):
            swipe = device_pb2.Swipe(start=_point(start), end=_point(end), duration_s=duration)
            return device_pb2.Gesture(swipe=swipe)
        case Key(code):
            return device_pb2.Gesture(key=device_pb2.Key(code=code))


@dataclass(frozen=True)
class ServiceActuator:
    channel: GestureChannel
    timeout: float = 5.0

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        if any(r.contains(p) for p in _touched_points(gesture) for r in band):
            raise GestureBlocked(gesture)
        sent_ns, done_ns = self.channel.gesture(_proto(gesture), self.timeout)
        return Dispatch(sent_ns / 1e9, done_ns / 1e9)
