from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from random import Random
from typing import Protocol

from ggge_ai_2.belief.contract import (
    Belief,
    MechPropertyRow,
    Terrain,
    UnitDetailReading,
    UnitPanel,
)
from ggge_ai_2.mapgeom.contract import MapCell, MapGeometry, MapJudgment
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import (
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
)
from ggge_ai_2.planner.unit_gaps import Gap
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import UiSearch, Unreachable
from ggge_ai_2.uisim.contract import UiSim


@dataclass(frozen=True)
class SurveyDone:
    judgment: MapJudgment


MapSyncAction = (
    UiAction | TapAlly | TapEnemy | TapEmpty | SwipeMap | Wait | SurveyDone | Unreachable
)


class MapSync(Protocol):
    @property
    def judgment(self) -> MapJudgment | None: ...

    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]: ...

    @property
    def terrain_boxes(self) -> Mapping[MapCell, frozenset[Terrain]]: ...

    @property
    def unit_terrain(self) -> Mapping[MapCell, Terrain]: ...

    @property
    def terrain_unread(self) -> Mapping[MapCell, str]: ...

    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]: ...

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]: ...

    @property
    def combinations(self) -> Mapping[MapCell, SurveyedCombination | None]: ...

    @property
    def gaps(self) -> Mapping[MapCell, tuple[Gap, ...]]: ...

    @property
    def panels(self) -> Mapping[MapCell, UnitPanel | None]: ...

    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]: ...

    def finished(self) -> bool: ...

    def decide(self, belief: Belief) -> MapSyncAction: ...


class MapSyncFactory(Protocol):
    def __call__(
        self,
        stage: str,
        start: int,
        geometry: MapGeometry,
        uisim: UiSim,
        search: UiSearch,
        rng: Random,
        /,
    ) -> MapSync: ...
