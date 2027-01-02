from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from random import Random
from typing import cast

from ggge_ai_2.belief.contract import Belief, MechPropertyRow, Terrain, UnitDetailReading
from ggge_ai_2.belief.contract import UiBasis, UiSource, UnitPanel
from ggge_ai_2.belief.decisions import DecisionHistory
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import MapGeometry, MapJudgment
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
ACTION = TapEnemy(ScreenCell((1, 2)))
CELL: WorldCell = WorldCell((3, 4))


@dataclass
class FakeSync:
    judgment: MapJudgment | None = None
    details: Mapping[WorldCell, tuple[UnitDetailReading, ...]] = field(default_factory=dict)
    terrain_boxes: Mapping[WorldCell, frozenset[Terrain]] = field(default_factory=dict)
    unit_terrain: Mapping[WorldCell, Terrain] = field(default_factory=dict)
    terrain_unread: Mapping[WorldCell, str] = field(default_factory=lambda: {CELL: "unread"})
    lists: Mapping[WorldCell, SurveyedList | None] = field(default_factory=dict)
    abilities: Mapping[WorldCell, SurveyedAbilities | None] = field(default_factory=dict)
    combinations: Mapping[WorldCell, SurveyedCombination | None] = field(default_factory=dict)
    gaps: Mapping[WorldCell, tuple[Gap, ...]] = field(default_factory=dict)
    panels: Mapping[WorldCell, UnitPanel | None] = field(default_factory=dict)
    mech_properties: Mapping[WorldCell, tuple[MechPropertyRow, ...] | None] = field(
        default_factory=dict
    )
    visits: Mapping[WorldCell, int] = field(default_factory=lambda: {CELL: 2})
    last_excluded_frames: frozenset[int] = frozenset()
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
    decisions: DecisionHistory | None = None
    sync = TracedMapSyncFactory(factory)(
        "stage",
        7,
        cast(MapGeometry, geometry),
        cast(UiSim, uisim),
        cast(UiSearch, search),
        rng,
        cast(CameraRoom, room),
        decisions,
    )

    assert isinstance(sync, TracedMapSync) and sync.inner is inner
    assert made == [("stage", 7, geometry, uisim, search, rng, room, decisions)]
