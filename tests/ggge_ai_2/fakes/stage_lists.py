"""A game that shows the series list and the stage list, for the search of one stage."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ggge_ai_2.actuator.contract import Swipe, Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import (
    Belief,
    ElementReading,
    OptionReading,
    Sensed,
    UiBasis,
    UiSource,
)
from ggge_ai_2.interpreter.elements.scroll_options import LOGO_ROW
from ggge_ai_2.planner.map_moves import UiAction
from ggge_ai_2.screenmodel.scroll_order import Difficulty, Series, Stage
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiAutoMode, UiScreen
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

UISIM = ChartUiSim(
    load_chart(Path(__file__).resolve().parents[3] / "assets" / "ui_stages" / "stages.json")
)
WIDTH = 2340
TILE = 300


@dataclass
class StageLists:
    screen: UiScreen = UiScreen.SERIES_LIST
    series: Series | None = None
    selected: Stage = Stage(Difficulty.HARD, 3)
    locked: frozenset[Stage] = frozenset()
    normal_stages: int = 14
    offset: int = 0
    # The pixels that the strip still moves after each swipe.
    fling: int = 0
    dead_taps: bool = False
    dead_sortie: bool = False
    # The day changes when the player presses the sortie for the first time.
    new_day_at_sortie: bool = False
    # The game downloads the data of the stage after the sortie, and then starts the stage.
    download_first: bool = False
    # The game asks first when the formation has an empty place.
    vacancy: bool = False
    # The game asks first when a unit of the formation does not fit the terrain of the stage.
    bad_terrain: bool = False
    locked_series: frozenset[Series] = frozenset()
    auto: UiAutoMode | None = None
    elements: tuple[ElementReading, ...] = ()
    log: list[str] = field(default_factory=list[str])
    clock: float = 10.0
    belief: Belief = field(init=False)
    _rest: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.belief = Belief(None, UiBasis(UiSource.LOST), FakeDomain())

    def names(self) -> list[str]:
        if self.screen is UiScreen.SERIES_LIST:
            return [series.value for series in Series]
        if self.screen is UiScreen.STORY_STAGE_LIST:
            normal = [Stage(Difficulty.NORMAL, n + 1) for n in range(self.normal_stages)]
            return [
                str(stage) for stage in (*normal, *(Stage(Difficulty.HARD, n) for n in (1, 2, 3)))
            ]
        return []

    def options(self) -> tuple[OptionReading, ...]:
        shown: list[OptionReading] = []
        width = WIDTH if self.screen is UiScreen.SERIES_LIST else 1330
        for index, name in enumerate(self.names()):
            left = index * TILE - self.offset
            if not 0 <= left <= width - 200:
                continue
            # The panels at the bottom left cover the logos of the lowest row.
            low = self.screen is UiScreen.SERIES_LIST and LOGO_ROW[Series(name)] == 2
            if low and left < 870:
                continue
            top = 780 if low else 600
            stage = self.screen is UiScreen.STORY_STAGE_LIST
            shown.append(
                OptionReading(
                    name,
                    (left, top, left + 200, top + 100),
                    selected=stage and name == str(self.selected),
                    locked=stage and Stage.parse(name) in self.locked,
                )
            )
        return tuple(shown)

    def sense(self) -> Belief:
        self.clock += 1.0
        still = StillWindow(self.clock - 0.2, self.clock, int(self.clock * 10))
        self.belief = self.belief.update(
            Sensed(
                still,
                self.screen,
                auto=self.auto,
                options=self.options(),
                page_button_locked=self.screen is UiScreen.SERIES_STAGE_INFO
                and self.series in self.locked_series,
                elements=self.elements,
            )
        )
        moved, self._rest = self._rest, 0
        self._move(moved)
        return self.belief

    def act(self, action: UiAction) -> None:
        belief = self.belief
        self.do(
            operation_step(
                action.operation, belief, UISIM, (WIDTH, 1080), action.point, action.reverse
            )
        )

    def do(self, step: Step) -> None:
        gesture = step.gesture
        if gesture is None:
            return
        name = step.name.split("__")[1]
        if isinstance(gesture, Swipe):
            distance = gesture.start[0] - gesture.end[0]
            self.log.append(name if distance > 0 else f"{name}_back")
            self._move(distance)
            self._rest = self.fling if distance > 0 else -self.fling
            return
        self.log.append(name)
        if name in ("series", "stage_node"):
            assert isinstance(gesture, Tap)
            x, y = gesture.point
            hit = next(
                option.name
                for option in self.options()
                if option.box[0] <= x <= option.box[2] and option.box[1] <= y <= option.box[3]
            )
            if self.dead_taps:
                return
            if name == "series":
                self.series = Series(hit)
                self._open(UiScreen.SERIES_STAGE_INFO)
            else:
                self.selected = Stage.parse(hit)
            return
        if name == "sortie" and self.dead_sortie:
            return
        if name == "sortie" and self.new_day_at_sortie:
            self.new_day_at_sortie = False
            self._open(UiScreen.DAY_CHANGE_NOTIFY)
            return
        if step.name == "sortie_prep__sortie" and self.vacancy:
            self._open(UiScreen.UNIT_VACANCY_CHECK)
            return
        if step.name == "sortie_prep__sortie" and self.bad_terrain:
            self._open(UiScreen.TERRAIN_ADAPTABILITY_CHECK)
            return
        if name == "sortie" and self.download_first:
            self._open(UiScreen.DOWNLOAD_CHECK)
            return
        if name == "download" and self.download_first:
            self._open(UiScreen.BATTLE_INFO_PREVIEW)
            return
        assert step.expected[0].ui is not None
        self._open(step.expected[0].ui.screen)

    def _open(self, screen: UiScreen) -> None:
        self.screen, self.offset, self._rest = screen, 0, 0

    def _move(self, distance: int) -> None:
        width = WIDTH if self.screen is UiScreen.SERIES_LIST else 1330
        end = max(0, len(self.names()) * TILE - width)
        self.offset = min(max(self.offset + distance, 0), end)
