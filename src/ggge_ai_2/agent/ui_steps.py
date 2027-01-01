from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.actuator.contract import Gesture, Key, Rect, ScreenPoint, Swipe, Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.belief.contract import Belief, ElementReading
from ggge_ai_2.uisim.contract import (
    Operation,
    RatioPoint,
    RatioRect,
    UiKey,
    UiScreen,
    UiSim,
    UiSwipe,
    UiTap,
)

NOTICE_FRAME_ELEMENT = "notice_frame"
NOTICE_BUTTON_ELEMENTS = frozenset(
    {"notice_left_button", "notice_right_button", "notice_center_button"}
)
RETURN_NOTICE_BUTTON_LABELS = frozenset({"return_to_title", "go_home"})
NOTICE_RETURN_SCREENS = frozenset({UiScreen.ERROR_300_NOTIFY, UiScreen.DAY_CHANGE_NOTIFY})
NOTICE_RETURN_OPERATIONS = frozenset(
    {"error_300_notify__return_to_title", "day_change_notify__go_home"}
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


def single_notice_button(belief: Belief) -> ElementReading | None:
    """Return the sole return button of a single-button notice, or None."""
    elements = belief.current_elements
    if not any(item.element == NOTICE_FRAME_ELEMENT for item in elements):
        return None
    buttons = [item for item in elements if item.element in NOTICE_BUTTON_ELEMENTS]
    if len(buttons) != 1:
        return None
    button = buttons[0]
    return button if button.content in RETURN_NOTICE_BUTTON_LABELS else None


def notice_button_allowed(belief: Belief) -> bool:
    """Return False when a return notice screen has elements other than one return button."""
    if belief.ui is None or belief.ui.screen not in NOTICE_RETURN_SCREENS:
        return True
    if not belief.current_elements:
        return True
    return single_notice_button(belief) is not None


def notice_operation_step(
    operation: Operation,
    belief: Belief,
    uisim: UiSim,
    screen: tuple[int, int],
) -> Step:
    """Use the detected button box when tapping a single-button return notice."""
    step = operation_step(operation, belief, uisim, screen)
    if operation.name not in NOTICE_RETURN_OPERATIONS:
        return step
    button = single_notice_button(belief)
    if button is None:
        return step
    left, top, right, bottom = button.box
    return replace(step, gesture=Tap(((left + right) // 2, (top + bottom) // 2)))


def any_operation(operation: Operation) -> bool:
    return True
