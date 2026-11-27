from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.actuator.contract import Gesture, Key, Rect, ScreenPoint, Swipe, Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.belief.contract import Belief
from ggge_ai_2.uisim.contract import (
    Operation,
    RatioPoint,
    RatioRect,
    UiKey,
    UiSim,
    UiSwipe,
    UiTap,
)


def operation_step(
    operation: Operation,
    belief: Belief,
    uisim: UiSim,
    screen: tuple[int, int],
    point: ScreenPoint | None = None,
    reverse: bool = False,
) -> Step:
    """'point' is the frame point that the planner picked inside the tap area of a button
    whose place the screen content gives. 'reverse' swipes from the end to the start."""
    width, height = screen

    def touch(point: RatioPoint) -> ScreenPoint:
        return (round(point[0] * width), round(point[1] * height))

    gesture: Gesture | None
    match operation.gesture:
        case UiTap(centre, area):
            gesture = Tap(
                touch(centre) if point is None else _inside(operation.name, area, point, screen)
            )
        case UiSwipe(start, end, duration):
            if reverse:
                start, end = end, start
            gesture = Swipe(touch(start), touch(end), duration)
        case UiKey(code):
            gesture = Key(code)
        case None:
            gesture = None
    if reverse and not isinstance(operation.gesture, UiSwipe):
        raise ValueError(f"{operation.name}: a reverse of a gesture that is not a swipe")
    expected = tuple(replace(belief, ui=outcome.then) for outcome in operation.outcomes)
    band = danger_rects(uisim, belief, screen)
    return Step(operation.name, gesture, band, operation.deadline, expected)


def _inside(
    name: str, area: RatioRect | None, point: ScreenPoint, screen: tuple[int, int]
) -> ScreenPoint:
    if area is None:
        raise ValueError(f"{name}: a point for a button with no tap area")
    width, height = screen
    x, y = point
    if not (
        area.left * width <= x <= area.right * width
        and area.top * height <= y <= area.bottom * height
    ):
        raise ValueError(f"{name}: the point {point} is outside the tap area")
    return point


def danger_rects(uisim: UiSim, belief: Belief, screen: tuple[int, int]) -> tuple[Rect, ...]:
    if belief.ui is None:
        return ()
    width, height = screen
    return tuple(
        Rect(
            round(region.left * width),
            round(region.top * height),
            round(region.right * width),
            round(region.bottom * height),
        )
        for region in uisim.danger_band(belief.ui).regions
    )


def any_operation(operation: Operation) -> bool:
    return True
