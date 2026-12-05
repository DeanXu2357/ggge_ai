"""Builders of senses and beliefs for the tests of the map sync planners."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np

from ggge_ai_2.belief.contract import (
    Belief,
    CellReading,
    Edge,
    MapReading,
    MechPanel,
    NameTemplate,
    PanelIcon,
    PilotPanel,
    PilotState,
    Sensed,
    UiBasis,
    UiSource,
    UnitDetailReading,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.planner.map_moves import SwipeMap
from ggge_ai_2.planner.map_sync_neo import MapSyncAction
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
BATTLE_SIM = ChartUiSim(load_chart(REAL_STAGES))
STAGE = "story-1-1-hard"
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW


def name(seed: int) -> NameTemplate:
    return NameTemplate(np.random.default_rng(seed).integers(0, 2, (14, 60), np.uint8) * 255)


def panel(seed: int, hp: int = 5000) -> UnitPanel:
    return UnitPanel(
        MechPanel(PanelIcon.RED, name(seed), hp, 120, None, None, None),
        PilotPanel(PanelIcon.GRAY, name(seed + 1000), 30, 40, PilotState.STRONG, None, None),
    )


def unit(
    pos: tuple[int, int],
    controllable: bool | None = False,
    selected: bool = False,
    enemy_selected: bool = False,
    cropped: bool = False,
) -> UnitReading:
    return UnitReading(pos, (1, 1), controllable, selected, enemy_selected, cropped)


def still(at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, int(at))


def on(screen: UiScreen, at: float) -> Belief:
    return Belief(
        UiState(screen),
        UiBasis(UiSource.SEEN, int(at)),
        FakeDomain(),
        history=(Sensed(still(at), screen),),
    )


def history(
    *readings: tuple[float, MapReading],
    details: tuple[tuple[float, UnitDetailReading], ...] = (),
) -> tuple[Sensed, ...]:
    senses = [Sensed(still(at), OVERVIEW, map=item) for at, item in readings]
    senses.extend(Sensed(still(at), detail=item) for at, item in details)
    return tuple(sorted(senses, key=lambda sensed: sensed.still.frame_seq))


def given(belief: Belief, history: tuple[Sensed, ...]) -> Belief:
    """Put the senses before the current sense of the belief. A sense of the same frame takes
    its place."""
    (current,) = belief.history
    if history and history[-1].still == current.still:
        return replace(belief, history=(*history[:-1], replace(history[-1], screen=current.screen)))
    return replace(belief, history=(*history, current))


def board(
    width: int,
    height: int,
    units: tuple[UnitReading, ...] = (),
    borders: frozenset[Edge] = frozenset(),
    unreadable: tuple[tuple[int, int], ...] = (),
    enemy_panel: UnitPanel | None = None,
    ally_panel: UnitPanel | None = None,
) -> MapReading:
    cells = {(x, y): CellReading.EMPTY for x in range(width) for y in range(height)}
    for item in units:
        cells[item.pos] = CellReading.OCCUPIED
    for cell in unreadable:
        cells[cell] = CellReading.UNREADABLE
    return MapReading(cells, borders, units, {}, {}, ally_panel, enemy_panel)


def full_map(units: tuple[UnitReading, ...], enemy_panel: UnitPanel | None) -> MapReading:
    return board(4, 3, units, frozenset(Edge), enemy_panel=enemy_panel)


def swipe_of(action: MapSyncAction) -> tuple[int, int]:
    assert isinstance(action, SwipeMap), action
    (start_x, start_y), (end_x, end_y) = action.start, action.end
    return end_x - start_x, end_y - start_y
