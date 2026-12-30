"""Find one stage in the series list and the stage list, up to the sortie preparation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import Belief, OptionReading, Sensed, screen_history
from ggge_ai_2.planner.map_moves import UiAction, Wait
from ggge_ai_2.screenmodel.contract import Rect
from ggge_ai_2.screenmodel.scroll_order import (
    Difficulty,
    Place,
    Series,
    Side,
    Stage,
    place_of_series,
    place_of_stage,
    stands_still,
)
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim

SEARCH_SCREENS = frozenset(
    {
        UiScreen.SERIES_LIST,
        UiScreen.SERIES_STAGE_INFO,
        UiScreen.STORY_STAGE_LIST,
        UiScreen.SORTIE_PREP,
    }
)


@dataclass(frozen=True)
class StageTarget:
    series: Series
    stage: Stage

    @classmethod
    def parse(cls, stage_id: str) -> StageTarget | None:
        """Read an id such as 'story-1-1-hard': the place of the series in the list, the number
        of the stage and the difficulty. Return None for an id of another form."""
        match stage_id.split("-"):
            case ["story", series, number, difficulty] if (
                series.isdecimal()
                and number.isdecimal()
                and 1 <= int(series) <= len(Series)
                and difficulty.upper() in Difficulty.__members__
            ):
                stage = Stage(Difficulty[difficulty.upper()], int(number))
                return cls(list(Series)[int(series) - 1], stage)
            case _:
                return None


@dataclass(frozen=True)
class StageReady:
    """The sortie preparation shows the target stage."""


@dataclass(frozen=True)
class FindFailed:
    reason: str


FindStageAction = UiAction | Wait | StageReady | FindFailed


@dataclass
class _Search:
    """The search for one option in one scroll area."""

    before: Mapping[str, Rect] | None = None
    side: Side | None = None
    covered: Side = Side.LEFT
    # The sides where the strip did not move any more, since the last swipe that moved it.
    ends: set[Side] = field(default_factory=set[Side])
    swipes: int = 0
    taps: int = 0


@dataclass
class FindStagePlanner:
    MAX_SWIPES: ClassVar[int] = 40
    MAX_TAPS: ClassVar[int] = 3
    # The time after the deadline of a swipe that a strip can take to stand still.
    SETTLE_LIMIT: ClassVar[float] = 5.0

    target: StageTarget
    uisim: UiSim
    _failure: str | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _screen: UiScreen | None = field(default=None, init=False)
    _boxes: Mapping[str, Rect] = field(default_factory=dict[str, Rect], init=False)
    _search: _Search = field(default_factory=_Search, init=False)
    # The last action, and the time until which its result can still come.
    _action: UiOperation | None = field(default=None, init=False)
    _wait_until: float = field(default=0.0, init=False)
    # No screen names its series, so only the own tap tells which series is open.
    _in_series: bool = field(default=False, init=False)
    _stage_chosen: bool = field(default=False, init=False)

    @property
    def failure(self) -> str | None:
        return self._failure

    def can_continue(self, belief: Belief) -> bool:
        if self._failure is not None:
            return False
        return belief.ui is None or belief.ui.screen in SEARCH_SCREENS

    def decide(self, belief: Belief) -> FindStageAction:
        if self._failure is not None:
            return FindFailed(self._failure)
        if belief.ui is None or not belief.history:
            return Wait()
        sensed, screen = belief.history[-1], belief.ui.screen
        if sensed.still.frame_seq == self._last_frame:
            return Wait()
        self._last_frame = sensed.still.frame_seq
        if screen is not self._screen:
            self._enter(screen)
        before, self._boxes = self._boxes, {option.name: option.box for option in sensed.options}
        match screen:
            case UiScreen.SERIES_LIST:
                return self._find_series(belief, sensed, before)
            case UiScreen.SERIES_STAGE_INFO if self._in_series and sensed.page_button_locked:
                return self._fail(f"the series {self.target.series.value} is locked")
            case UiScreen.SERIES_STAGE_INFO:
                select, back = (
                    UiOperation.SERIES_STAGE_INFO_SELECT,
                    UiOperation.SERIES_STAGE_INFO_BACK,
                )
                return self._press(select if self._in_series else back, belief, sensed)
            case UiScreen.STORY_STAGE_LIST if self._in_series:
                return self._find_stage(belief, sensed, before)
            case UiScreen.STORY_STAGE_LIST:
                return self._press(UiOperation.STORY_STAGE_LIST_BACK, belief, sensed)
            case UiScreen.SORTIE_PREP if self._stage_chosen:
                return StageReady()
            case UiScreen.SORTIE_PREP:
                return self._press(UiOperation.SORTIE_PREP_BACK, belief, sensed)
            case _:
                return self._fail(f"the screen {screen.value} is not a part of the search")

    def _enter(self, screen: UiScreen) -> None:
        opened = self._action
        self._in_series = (
            (screen is UiScreen.SERIES_STAGE_INFO and opened is UiOperation.SERIES_LIST_SERIES)
            or (screen is UiScreen.STORY_STAGE_LIST and self._in_series)
            or (screen is UiScreen.SORTIE_PREP and self._in_series)
        )
        self._stage_chosen = (
            screen is UiScreen.SORTIE_PREP
            and self._in_series
            and opened is UiOperation.STORY_STAGE_LIST_SORTIE_PREPARE
        )
        self._screen, self._boxes, self._search = screen, {}, _Search()
        self._action, self._wait_until = None, 0.0

    def _find_series(
        self, belief: Belief, sensed: Sensed, before: Mapping[str, Rect]
    ) -> FindStageAction:
        if self._action is UiOperation.SERIES_LIST_SERIES and self._pending(sensed):
            return Wait()
        seen = [Series(option.name) for option in sensed.options]
        place = place_of_series(self.target.series, seen)
        scroll = self._settle(place, UiOperation.SERIES_LIST_SCROLL, belief, sensed, before)
        if scroll is not None:
            return scroll
        return self._tap(
            self.target.series.value, UiOperation.SERIES_LIST_SERIES, belief, sensed, before
        )

    def _find_stage(
        self, belief: Belief, sensed: Sensed, before: Mapping[str, Rect]
    ) -> FindStageAction:
        name = str(self.target.stage)
        option = _option(name, sensed)
        if self._action is not UiOperation.STORY_STAGE_LIST_SCROLL:
            if self._action is UiOperation.STORY_STAGE_LIST_SORTIE_PREPARE and self._pending(
                sensed
            ):
                return Wait()
            if option is not None and option.selected:
                return self._press(UiOperation.STORY_STAGE_LIST_SORTIE_PREPARE, belief, sensed)
            # The ring of the selection shows about 2 seconds after the tap.
            if self._action is UiOperation.STORY_STAGE_LIST_STAGE and self._pending(sensed):
                return Wait()
        seen = [Stage.parse(option.name) for option in sensed.options]
        place = place_of_stage(self.target.stage, seen)
        scroll = self._settle(place, UiOperation.STORY_STAGE_LIST_SCROLL, belief, sensed, before)
        if scroll is not None:
            return scroll
        assert option is not None, "a visible target has an option"
        if option.locked:
            return self._fail(f"the stage {name} is locked")
        if option.selected:
            return self._press(UiOperation.STORY_STAGE_LIST_SORTIE_PREPARE, belief, sensed)
        return self._tap(name, UiOperation.STORY_STAGE_LIST_STAGE, belief, sensed, before)

    def _settle(
        self,
        place: Place,
        scroll: UiOperation,
        belief: Belief,
        sensed: Sensed,
        before: Mapping[str, Rect],
    ) -> FindStageAction | None:
        """Return None when the target shows and the strip stands still, so that a tap hits it."""
        search = self._search
        if self._action is scroll:
            moving = not stands_still(before, self._boxes)
            if moving and sensed.still.since <= self._wait_until + self.SETTLE_LIMIT:
                return Wait()
            assert search.before is not None and search.side is not None
            if stands_still(search.before, self._boxes):
                search.ends.add(search.side)
            else:
                search.ends.clear()
            self._action = None
        match place.side:
            case Side.VISIBLE:
                return None
            case Side.LEFT | Side.RIGHT:
                side = place.side
                if side in search.ends:
                    return self._fail(f"the target is not in the list, whose end is {side.value}")
            case Side.COVERED:
                side = search.covered
                search.covered = _other(side)
            case Side.UNKNOWN:
                side = Side.LEFT
        if side in search.ends:
            side = _other(side)
        if side in search.ends or search.swipes >= self.MAX_SWIPES:
            return self._fail("the target does not show")
        search.swipes += 1
        search.before, search.side = self._boxes, side
        return self._press(scroll, belief, sensed, reverse=side is Side.LEFT)

    def _tap(
        self,
        name: str,
        operation: UiOperation,
        belief: Belief,
        sensed: Sensed,
        before: Mapping[str, Rect],
    ) -> FindStageAction:
        # The list can still move after it opens.
        if name not in before or not stands_still({name: before[name]}, {name: self._boxes[name]}):
            return Wait()
        if self._search.taps >= self.MAX_TAPS:
            return self._fail(f"a tap on {name} does nothing")
        self._search.taps += 1
        left, top, right, bottom = self._boxes[name]
        point = ((left + right) // 2, (top + bottom) // 2)
        return self._press(operation, belief, sensed, point=point)

    def _press(
        self,
        name: UiOperation,
        belief: Belief,
        sensed: Sensed,
        *,
        point: tuple[int, int] | None = None,
        reverse: bool = False,
    ) -> FindStageAction:
        if self._action is name and self._pending(sensed):
            return Wait()
        operation = self._operation(belief, name)
        if operation is None:
            return self._fail(f"the screen does not offer {name.value}")
        self._action = name
        self._wait_until = sensed.still.until + operation.deadline
        return UiAction(operation, point, reverse)

    def _pending(self, sensed: Sensed) -> bool:
        return sensed.still.since <= self._wait_until

    def _operation(self, belief: Belief, name: UiOperation) -> Operation | None:
        assert belief.ui is not None
        successors = self.uisim.successors(belief.ui, screen_history(belief))
        return next((operation for operation in successors if operation.name == name), None)

    def _fail(self, reason: str) -> FindFailed:
        self._failure = reason
        return FindFailed(reason)


def _option(name: str, sensed: Sensed) -> OptionReading | None:
    return next((option for option in sensed.options if option.name == name), None)


def _other(side: Side) -> Side:
    return Side.RIGHT if side is Side.LEFT else Side.LEFT
