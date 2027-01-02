from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from random import Random

from opentelemetry import trace

from ggge_ai_2.belief.contract import Belief, MechPropertyRow, Terrain, UnitDetailReading
from ggge_ai_2.belief.contract import UnitPanel
from ggge_ai_2.belief.decisions import DecisionHistory
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.mapgeom.contract import MapGeometry, MapJudgment
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import CameraRoom
from ggge_ai_2.planner.map_sync import MapSync, MapSyncAction, MapSyncFactory, MapSyncPhase
from ggge_ai_2.planner.unit_gaps import Gap
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import UiSearch
from ggge_ai_2.uisim.contract import UiSim

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class TracedMapSync:
    inner: MapSync

    @property
    def judgment(self) -> MapJudgment | None:
        return self.inner.judgment

    @property
    def details(self) -> Mapping[WorldCell, tuple[UnitDetailReading, ...]]:
        return self.inner.details

    @property
    def phase(self) -> MapSyncPhase:
        return self.inner.phase

    @property
    def terrain_boxes(self) -> Mapping[WorldCell, frozenset[Terrain]]:
        return self.inner.terrain_boxes

    @property
    def unit_terrain(self) -> Mapping[WorldCell, Terrain]:
        return self.inner.unit_terrain

    @property
    def terrain_unread(self) -> Mapping[WorldCell, str]:
        return self.inner.terrain_unread

    @property
    def lists(self) -> Mapping[WorldCell, SurveyedList | None]:
        return self.inner.lists

    @property
    def abilities(self) -> Mapping[WorldCell, SurveyedAbilities | None]:
        return self.inner.abilities

    @property
    def combinations(self) -> Mapping[WorldCell, SurveyedCombination | None]:
        return self.inner.combinations

    @property
    def gaps(self) -> Mapping[WorldCell, tuple[Gap, ...]]:
        return self.inner.gaps

    @property
    def panels(self) -> Mapping[WorldCell, UnitPanel | None]:
        return self.inner.panels

    @property
    def mech_properties(self) -> Mapping[WorldCell, tuple[MechPropertyRow, ...] | None]:
        return self.inner.mech_properties

    @property
    def visits(self) -> Mapping[WorldCell, int]:
        return self.inner.visits

    @property
    def last_excluded_frames(self) -> frozenset[int]:
        return self.inner.last_excluded_frames

    def finished(self) -> bool:
        return self.inner.finished()

    def can_continue(self, belief: Belief) -> bool:
        return self.inner.can_continue(belief)

    def decide(self, belief: Belief) -> MapSyncAction:
        with tracer.start_as_current_span("map_sync.decide") as span:
            action = self.inner.decide(belief)
            span.set_attribute("action", type(action).__name__)
            span.set_attribute("map_sync.phase", self.inner.phase.value)
            span.set_attribute("map_sync.terrain_cells", len(self.inner.terrain_boxes))
            return action


@dataclass(frozen=True)
class TracedMapSyncFactory:
    inner: MapSyncFactory

    def __call__(
        self,
        stage: str,
        start: int,
        geometry: MapGeometry,
        uisim: UiSim,
        search: UiSearch,
        rng: Random,
        camera_room: CameraRoom,
        decisions: DecisionHistory | None = None,
        /,
    ) -> MapSync:
        return TracedMapSync(
            self.inner(stage, start, geometry, uisim, search, rng, camera_room, decisions)
        )
