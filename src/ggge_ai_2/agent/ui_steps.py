from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.actuator.contract import Gesture, Key, Rect, ScreenPoint, Swipe, Tap
from ggge_ai_2.agent.belief import Belief, Sensed
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.uisim.contract import (
    Operation,
    RatioPoint,
    ScreenHistory,
    UiKey,
    UiSim,
    UiSwipe,
    UiTap,
)


def operation_step(
    operation: Operation, belief: Belief, uisim: UiSim, screen: tuple[int, int]
) -> Step:
    width, height = screen

    def touch(point: RatioPoint) -> ScreenPoint:
        return (round(point[0] * width), round(point[1] * height))

    gesture: Gesture | None
    match operation.gesture:
        case UiTap(point):
            gesture = Tap(touch(point))
        case UiSwipe(start, end, duration):
            gesture = Swipe(touch(start), touch(end), duration)
        case UiKey(code):
            gesture = Key(code)
        case None:
            gesture = None
    expected = tuple(replace(belief, ui=outcome.then) for outcome in operation.outcomes)
    band = danger_rects(uisim, belief, screen)
    return Step(operation.name, gesture, band, operation.deadline, expected)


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


def screen_changes(belief: Belief) -> tuple[Sensed, ...]:
    """Return the senses of the history that show a screen other than the screen before."""
    changes: list[Sensed] = []
    for sensed in belief.history:
        if sensed.screen is not None and (not changes or changes[-1].screen is not sensed.screen):
            changes.append(sensed)
    return tuple(changes)


def screen_history(belief: Belief) -> ScreenHistory:
    screens = tuple(sensed.screen for sensed in screen_changes(belief) if sensed.screen is not None)
    if screens and belief.ui is not None and screens[-1] is belief.ui.screen:
        return screens[:-1]
    return screens


def any_operation(operation: Operation) -> bool:
    return True
