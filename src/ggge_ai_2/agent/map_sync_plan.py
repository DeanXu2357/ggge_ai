from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import ClassVar

from ggge_ai_2.actuator.contract import Tap
from ggge_ai_2.agent.contract import Step, UnreachableGoal
from ggge_ai_2.agent.map_swipe import camera_swipe
from ggge_ai_2.agent.skill_texts import SurveyTexts
from ggge_ai_2.agent.trace import traced
from ggge_ai_2.agent.ui_steps import danger_rects, operation_step
from ggge_ai_2.belief.contract import Belief, MechPropertyRow, Terrain, UnitDetailReading, UnitPanel
from ggge_ai_2.belief.decisions import (
    DecisionIntent,
    MoveCameraIntent,
    TapAllyIntent,
    TapEmptyIntent,
    TapEnemyIntent,
)
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import MapJudgment
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import (
    MoveCamera,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
)
from ggge_ai_2.planner.map_sync import MapSync, SurveyDone
from ggge_ai_2.planner.unit_gaps import Gap
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.contract import UiScreen, UiSim, UiState

log = logging.getLogger(__name__)

WAIT = Step("map_sync_wait", None, (), 0.0, ())


@dataclass(frozen=True)
class MapSyncPlan:
    # The deadline of 'player_phase_overview__map_enemy_unit' in 'stages.json'. The
    # transition has no rect, so the uisim does not offer it.
    TAP_DEADLINE: ClassVar[float] = 4.6
    SWIPE_DEADLINE: ClassVar[float] = 1.5

    planner: MapSync
    uisim: UiSim
    screen: tuple[int, int]
    # None reads no text before the end of the survey.
    texts: SurveyTexts | None = None

    @property
    def judgment(self) -> MapJudgment | None:
        return self.planner.judgment

    @property
    def details(self) -> Mapping[WorldCell, tuple[UnitDetailReading, ...]]:
        return self.planner.details

    @property
    def terrain_boxes(self) -> Mapping[WorldCell, frozenset[Terrain]]:
        return self.planner.terrain_boxes

    @property
    def unit_terrain(self) -> Mapping[WorldCell, Terrain]:
        return self.planner.unit_terrain

    @property
    def terrain_unread(self) -> Mapping[WorldCell, str]:
        return self.planner.terrain_unread

    @property
    def lists(self) -> Mapping[WorldCell, SurveyedList | None]:
        return self.planner.lists

    @property
    def abilities(self) -> Mapping[WorldCell, SurveyedAbilities | None]:
        return self.planner.abilities

    @property
    def combinations(self) -> Mapping[WorldCell, SurveyedCombination | None]:
        return self.planner.combinations

    @property
    def gaps(self) -> Mapping[WorldCell, tuple[Gap, ...]]:
        return self.planner.gaps

    @property
    def panels(self) -> Mapping[WorldCell, UnitPanel | None]:
        return self.planner.panels

    @property
    def mech_properties(self) -> Mapping[WorldCell, tuple[MechPropertyRow, ...] | None]:
        return self.planner.mech_properties

    def finished(self) -> bool:
        return self.planner.finished()

    def still_valid(self, belief: Belief) -> bool:
        return not self.planner.finished() and self.planner.can_continue(belief)

    @traced
    def next(self, belief: Belief) -> Step:
        action = self.planner.decide(belief)
        excluded = self.planner.last_excluded_frames
        if self.texts is not None:
            self.texts.read_ahead(self.planner)
        match action:
            case Wait() | SurveyDone():
                return WAIT if not excluded else replace(WAIT, excluded_frames=excluded)
            case UiAction(operation, point, reverse):
                step = operation_step(operation, belief, self.uisim, self.screen, point, reverse)
                return step if not excluded else replace(step, excluded_frames=excluded)
            case Unreachable(goal):
                raise UnreachableGoal(belief, goal)
            case TapEnemy(cell):
                return self._map_tap(
                    "map_sync_tap_enemy", cell, belief, belief, TapEnemyIntent(cell), excluded
                )
            case TapAlly(cell):
                return self._map_tap(
                    "map_sync_tap_ally", cell, belief, _menu(belief), TapAllyIntent(cell), excluded
                )
            case TapEmpty(cell):
                return self._map_tap(
                    "map_sync_tap_empty", cell, belief, belief, TapEmptyIntent(cell), excluded
                )
            case MoveCamera(move):
                return self._map_swipe(move, belief, excluded)

    def _map_swipe(
        self, move: tuple[float, float], belief: Belief, excluded: frozenset[int]
    ) -> Step:
        reading = belief.history[-1].map if belief.history else None
        swipe = None if reading is None else camera_swipe(reading, move)
        if swipe is None:
            log.warning("no valid map swipe", extra={"move": move})
            return Step(
                "map_sync_swipe",
                None,
                (),
                0.0,
                (),
                intent=MoveCameraIntent(move),
                excluded_frames=excluded,
            )
        band = danger_rects(self.uisim, belief, self.screen)
        return Step(
            "map_sync_swipe",
            swipe,
            band,
            self.SWIPE_DEADLINE,
            (belief,),
            intent=MoveCameraIntent(move),
            excluded_frames=excluded,
        )

    def _map_tap(
        self,
        name: str,
        cell: ScreenCell,
        belief: Belief,
        expected: Belief,
        intent: DecisionIntent,
        excluded: frozenset[int],
    ) -> Step:
        reading = belief.history[-1].map if belief.history else None
        place = None if reading is None else reading.places.get(cell)
        if place is None:
            log.info("cell not tappable", extra={"step": name, "cell": cell})
            return Step(name, None, (), 0.0, (), intent=intent, excluded_frames=excluded)
        band = danger_rects(self.uisim, belief, self.screen)
        return Step(
            name,
            Tap(place.center),
            band,
            self.TAP_DEADLINE,
            (expected,),
            intent=intent,
            excluded_frames=excluded,
        )


def _menu(belief: Belief) -> Belief:
    """Return the belief after a tap on a unit that the player controls."""
    assert belief.ui is not None, "the planner taps a unit only on a known screen"
    return replace(belief, ui=UiState(UiScreen.SELECT_ACTION_IN_BATTLE, belief.ui.auto))
