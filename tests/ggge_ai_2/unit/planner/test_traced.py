from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from random import Random
from typing import cast

from ggge_ai_2.belief.contract import Belief, MechPropertyRow, Terrain, UnitDetailReading
from ggge_ai_2.belief.contract import UiBasis, UiSource, UnitPanel
from ggge_ai_2.mapgeom.contract import MapCell, MapGeometry, MapJudgment
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import CameraRoom, TapEnemy
from ggge_ai_2.planner.map_sync import MapSync, MapSyncAction, MapSyncPhase
from ggge_ai_2.planner.traced import TracedMapSync, TracedMapSyncFactory
from ggge_ai_2.planner.unit_gaps import Gap
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import UiSearch
from ggge_ai_2.uisim.contract import UiScreen, UiSim, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.spans import named, recorded_spans

BELIEF = Belief(UiState(UiScreen.PLAYER_PHASE_OVERVIEW), UiBasis(UiSource.SEEN, 1), FakeDomain())
ACTION = TapEnemy((1, 2))
CELL: MapCell = (3, 4)


@dataclass
class FakeSync:
    judgment: MapJudgment | None = None
    details: Mapping[MapCell, tuple[UnitDetailReading, ...]] = field(default_factory=dict)
    terrain_boxes: Mapping[MapCell, frozenset[Terrain]] = field(default_factory=dict)
    unit_terrain: Mapping[MapCell, Terrain] = field(default_factory=dict)
    terrain_unread: Mapping[MapCell, str] = field(default_factory=lambda: {CELL: "unread"})
    lists: Mapping[MapCell, SurveyedList | None] = field(default_factory=dict)
    abilities: Mapping[MapCell, SurveyedAbilities | None] = field(default_factory=dict)
    combinations: Mapping[MapCell, SurveyedCombination | None] = field(default_factory=dict)
    gaps: Mapping[MapCell, tuple[Gap, ...]] = field(default_factory=dict)
    panels: Mapping[MapCell, UnitPanel | None] = field(default_factory=dict)
    mech_properties: Mapping[MapCell, tuple[MechPropertyRow, ...] | None] = field(
        default_factory=dict
    )
    visits: Mapping[MapCell, int] = field(default_factory=lambda: {CELL: 2})
    done: bool = False
    phase: MapSyncPhase = MapSyncPhase.EXPLORE

    def can_continue(self, belief: Belief) -> bool:
        return True

    def finished(self) -> bool:
        return self.done

    def decide(self, belief: Belief) -> MapSyncAction:
        return ACTION


def test_decide_is_one_span_with_the_action_type_and_the_progress():
    exporter = recorded_spans()
    inner = FakeSync(phase=MapSyncPhase.HARVEST, terrain_boxes={CELL: frozenset()})

    assert TracedMapSync(inner).decide(BELIEF) == ACTION

    [span] = named(exporter, "map_sync.decide")
    assert dict(span.attributes or {}) == {
        "action": "TapEnemy",
        "map_sync.phase": "harvest",
        "map_sync.terrain_cells": 1,
    }


def test_the_survey_results_come_from_the_inner_map_sync():
    inner = FakeSync(done=True)
    sync = TracedMapSync(inner)

    assert sync.finished()
    assert sync.terrain_unread == {CELL: "unread"}
    assert sync.visits == {CELL: 2}
    assert sync.judgment is inner.judgment


def test_the_factory_wraps_the_map_sync_that_the_inner_factory_makes():
    made: list[tuple[object, ...]] = []
    inner = FakeSync()

    def factory(*args: object) -> MapSync:
        made.append(args)
        return inner

    geometry, uisim, search, room = object(), object(), object(), object()
    rng = Random(1)
    sync = TracedMapSyncFactory(factory)(
        "stage",
        7,
        cast(MapGeometry, geometry),
        cast(UiSim, uisim),
        cast(UiSearch, search),
        rng,
        cast(CameraRoom, room),
    )

    assert isinstance(sync, TracedMapSync) and sync.inner is inner
    assert made == [("stage", 7, geometry, uisim, search, rng, room)]
