from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest

from ggge_ai_2.belief import contract as read
from ggge_ai_2.belief.contract import (
    Belief,
    CameraView,
    CellReading,
    MapReading,
    MechPanel,
    PilotPanel,
    ScreenLock,
    Sensed,
    TapMarkReading,
    UiBasis,
    UiSource,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.agent.camera_room import camera_room
from ggge_ai_2.agent.generic_plans import AutoOffPlan, TapToContinuePlan
from ggge_ai_2.agent.map_sync_plan import MapSyncPlan
from ggge_ai_2.agent.stage_plan_controller import (
    StageEntry,
    StagePlan,
    StagePlanController,
    StageSurvey,
)
from ggge_ai_2.agent.skill_texts import SurveyTexts
from ggge_ai_2.agent.stage_survey import UnitData, stage_data
from ggge_ai_2.agent.stage_terrain import check_factions
from ggge_ai_2.belief.decisions import DecisionHistory
from ggge_ai_2.cells import ScreenCell, WorldCell, to_screen, to_world
from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.mapgeom.contract import MapGeometry
from ggge_ai_2.planner.map_moves import CameraRoom
from ggge_ai_2.planner.map_sync import MapSync, MapSyncPlanner
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    Faction,
    StageData,
    Terrain,
    TerrainSource,
)
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import UiSearch
from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.uisim.contract import UiAutoMode, UiScreen, UiSim, UiState
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
BATTLE_SIM = ChartUiSim(load_chart(REAL_STAGES))
SEARCH = BfsUiSearch(BATTLE_SIM)
SCREEN = (2340, 1080)
# The screen shows 8 by 7 squares: the map of 4 by 3 cells and 2 squares beyond each border.
ORIGIN = WorldCell((-2, -2))
CAMERA = CameraView((4.0, 3.5), 8.0, 8.0, 7.0)
GOAL = UiScreen.DROP_REWARD_RESULT
PREVIEW = UiScreen.BATTLE_INFO_PREVIEW
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
STAGE = "story-1-1-hard"
APP_VERSION = "1.4.0"
RUN = "20261201-154626"
FULL, MANUAL = UiAutoMode.FULL, UiAutoMode.MANUAL


@dataclass
class MockStageStore:
    # Every saved record, the newest last.
    stored: list[StageData] = field(default_factory=lambda: list[StageData]())

    def load(self, stage: str, app_version: str, run_id: str | None = None) -> StageData | None:
        found = [
            data
            for data in self.stored
            if (data.stage, data.app_version) == (stage, app_version)
            and run_id in (None, data.run_id)
        ]
        return found[-1] if found else None

    def save(self, data: StageData) -> None:
        self.stored.append(data)


@dataclass(frozen=True)
class MockMapGeometry:
    judgment: geo.MapJudgment | None
    placed: bool = True

    def judge(self, views: Sequence[geo.View]) -> geo.GeometryResult:
        if self.judgment is None:
            return geo.GeometryResult((), ())
        placed = range(len(views)) if self.placed else ()
        group = geo.ViewGroup(self.judgment, {index: ORIGIN for index in placed})
        return geo.GeometryResult((group,), ())

    def locate(
        self, judgment: geo.MapJudgment, view: geo.View, marked: WorldCell | None
    ) -> WorldCell | None:
        return ORIGIN


def on(screen: UiScreen, auto: UiAutoMode | None = MANUAL, at: float = 10.0) -> Belief:
    return Belief(
        UiState(screen, auto=auto),
        UiBasis(UiSource.SEEN, int(at)),
        FakeDomain(),
        history=(Sensed(still(at), screen, auto=auto),),
    )


def still(at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, int(at))


def readings(*times: float) -> tuple[Sensed, ...]:
    empty = MapReading({}, frozenset(), (), {}, {}, None, None, CAMERA)
    return tuple(Sensed(still(at), map=empty) for at in times)


def given(belief: Belief, history: tuple[Sensed, ...]) -> Belief:
    """Put the senses before the current sense of the belief. A sense of the same frame takes
    its place."""
    (current,) = belief.history
    if history and history[-1].still == current.still:
        return replace(belief, history=history)
    return replace(belief, history=(*history, current))


def brief(seed: int, hp: int = 5000) -> geo.UnitBrief:
    def name(offset: int) -> geo.NameMask:
        rng = np.random.default_rng(seed + offset)
        return geo.NameMask(rng.integers(0, 2, (14, 60), np.uint8) * 255)

    return geo.UnitBrief(
        geo.UnitRole.ATTACK,
        name(0),
        hp,
        120,
        geo.UnitRole.NO_ROLE,
        name(1000),
        30,
        40,
        geo.PilotState.STRONG,
    )


def board(hp: int = 5000, uncertain: frozenset[WorldCell] = frozenset()) -> geo.MapJudgment:
    enemy = geo.MapUnit(False, True, brief(1, hp))
    sortie = geo.MapUnit(True, None, None)
    occupied = {(1, 1), (2, 0)}
    cells = {
        WorldCell((x, y)): geo.CellContent.OCCUPIED if (x, y) in occupied else geo.CellContent.EMPTY
        for x in range(4)
        for y in range(3)
        if (x, y) not in uncertain
    }
    return geo.MapJudgment(
        stage=None,
        turn=1,
        phase=geo.ViewPhase.PLAYER,
        columns=geo.Axis(4, True, True),
        rows=geo.Axis(3, True, True),
        cells=cells,
        uncertain=uncertain,
        unit_cells={WorldCell((1, 1)): 0, WorldCell((2, 0)): 1},
        units={0: enemy, 1: sortie},
    )


class ConstantReader:
    def __init__(self, lines: tuple[str, ...]) -> None:
        self.lines = lines

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        return self.lines

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return "".join(lines)


def survey(
    store: MockStageStore, judged: geo.MapJudgment | None = None, resurvey: bool = False
) -> StageSurvey:
    return StageSurvey(
        store,
        STAGE,
        APP_VERSION,
        "9416000a",
        RUN,
        resurvey,
        MockMapGeometry(judged),
        Random(0),
        text_reader=ConstantReader(("文字",)),
    )


def controller(setup: StageSurvey) -> StagePlanController:
    return StagePlanController(GOAL, BATTLE_SIM, SEARCH, SCREEN, setup)


def stage_plan(entry: StageEntry, setup: StageSurvey, surveying: bool = False) -> StagePlan:
    sync = MapSyncPlanner(STAGE, 0, setup.geometry, BATTLE_SIM, SEARCH, setup.rng, camera_room)
    reader = setup.text_reader
    ahead = isinstance(reader, BackgroundTextReader)
    texts = SurveyTexts(reader, setup.run_dir, Path("crops")) if ahead else None
    return StagePlan(
        GOAL,
        BATTLE_SIM,
        SEARCH,
        SCREEN,
        AutoOffPlan(BATTLE_SIM, SCREEN),
        TapToContinuePlan(SCREEN),
        entry=entry,
        survey=MapSyncPlan(sync, BATTLE_SIM, SCREEN, texts) if surveying else None,
    )


TOTAL = read.Parameter(100, read.ParameterKind.TOTAL)
NAME_CROP = read.TextCrop(np.zeros((47, 785, 3), np.uint8))
SUMMARY_PAGE = read.UnitDetailReading(
    None,
    read.MechCondition(None, 5000, 120, 5, 40000),
    read.PilotCondition(None, 80, 30, 40, read.PilotState.STRONG, 0, 30000, 0, 0, 0),
    None,
    None,
    mech_property_slot=False,
    terrain_adaptability=read.TerrainAdaptability(
        {terrain: 3 for terrain in read.Terrain}, read.Terrain.SPACE
    ),
    faction_label=read.FactionLabel.ENEMY,
    unit_names=read.UnitNames(NAME_CROP, NAME_CROP),
)
SORTIE_PAGE = replace(SUMMARY_PAGE, faction_label=read.FactionLabel.PLAYER)
TAB_PAGE = read.UnitDetailReading(
    91016,
    None,
    None,
    read.MechParameters(10, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
    read.PilotParameters(9, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
)
DETAILS = {WorldCell((1, 1)): (SUMMARY_PAGE, TAB_PAGE)}


def on_map(x: int, y: int) -> ScreenCell:
    return to_screen(ORIGIN, WorldCell((x, y)))


# The enemy of 'board' is locked and its panel shows.
LOCKED = MapReading(
    {on_map(x, y): CellReading.EMPTY for x in range(4) for y in range(3)}
    | {on_map(1, 1): CellReading.OCCUPIED, on_map(2, 0): CellReading.OCCUPIED},
    frozenset(),
    (
        UnitReading(on_map(1, 1), (1, 1), False, False, True, False),
        UnitReading(on_map(2, 0), (1, 1), True, False, False, False),
    ),
    {},
    {},
    None,
    UnitPanel(
        MechPanel(None, None, 5000, 120, None, None, None),
        PilotPanel(None, None, 30, 40, None, None, None),
    ),
    CAMERA,
)


EMPTY_CELLS = tuple(
    on_map(x, y) for y in range(3) for x in range(4) if (x, y) not in {(1, 1), (2, 0)}
)
MENU = UiScreen.SELECT_ACTION_IN_BATTLE
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
MASK = read.NameTemplate(np.ones((4, 4), np.uint8))
# The command menu shows the panel of our unit.
IN_MENU = replace(
    LOCKED,
    enemy_panel=None,
    panel=UnitPanel(
        MechPanel(read.PanelIcon.RED, MASK, 5000, 120, None, None, None),
        PilotPanel(read.PanelIcon.BLUE, MASK, 0, 12, read.PilotState.NORMAL, None, None),
    ),
)


def ability_page(view: np.ndarray) -> read.UnitDetailReading:
    return read.UnitDetailReading(
        None,
        None,
        None,
        None,
        None,
        ability_list=read.AbilityList(
            (read.SectionSlice(read.AbilitySection.MECH_ABILITIES, 10, ()),), (), view
        ),
    )


def combination_page(view: np.ndarray) -> read.UnitDetailReading:
    crop = read.TextCrop(np.zeros((30, 300, 3), np.uint8))
    section = read.CombinationSection
    tops = {
        section.MODIFIER_EFFECTS: 230,
        section.MECH_TAGS: 300,
        section.PILOT_TAGS: 400,
        section.MECH_SERIES: 500,
        section.PILOT_SERIES: 700,
    }
    items: tuple[read.CombinationTag | read.CombinationSeries, ...] = (
        *(read.CombinationTag(top, 0, crop, False) for top in (340, 440)),
        *(read.CombinationSeries(top, 0, crop) for top in (540, 740)),
    )
    return read.UnitDetailReading(
        None,
        None,
        None,
        None,
        None,
        combination_info=read.CombinationInfo(
            read.slice_by_headers(tuple(tops.items()), items, lambda item: item.top),
            read.ModifierEffects(read.ModifierEffectState.NONE, crop.image),
            view,
        ),
    )


def unplaced(setup: StageSurvey) -> StageSurvey:
    """The survey where no frame finds its place on the map."""
    assert isinstance(setup.geometry, MockMapGeometry)
    return replace(setup, geometry=replace(setup.geometry, placed=False))


def surveyed(
    setup: StageSurvey,
    tabs: tuple[tuple[UiScreen, read.UnitDetailReading], ...],
    boxes: tuple[ScreenCell, ...] = EMPTY_CELLS,
    sortie: read.UnitDetailReading = SORTIE_PAGE,
    finished: bool = True,
) -> tuple[StagePlan, Belief]:
    """Run the survey of 'board' to its end, and return the plan and the last belief.

    The survey first sees the terrain box of each cell in 'boxes'. Then it reads the summary
    page and 'tabs' of the enemy, and the summary page 'sortie' and 'tabs' of the controlled
    unit.
    """
    plan = stage_plan(StageEntry.PASSED, setup, surveying=True)
    sync = plan.survey
    assert isinstance(sync, MapSyncPlan)
    senses = tuple(
        Sensed(
            still(float(index)),
            OVERVIEW,
            map=replace(LOCKED, tap_mark=TapMarkReading(cell, (read.Terrain.GROUND,))),
        )
        for index, cell in enumerate(boxes, 1)
    )
    visits: tuple[tuple[UiScreen, read.UnitDetailReading | None], ...] = (
        (OVERVIEW, None),
        (SUMMARY, SUMMARY_PAGE),
        *tabs,
        (OVERVIEW, None),
        (MENU, None),
        (SUMMARY, sortie),
        *tabs,
        (MENU, None),
        (OVERVIEW, None),
    )
    belief = on(OVERVIEW)
    for at, (screen, detail) in enumerate(visits, len(boxes) + 1):
        reading = {OVERVIEW: LOCKED, MENU: IN_MENU}.get(screen)
        senses = (*senses, Sensed(still(float(at)), screen, map=reading, detail=detail))
        belief = given(on(screen, at=float(at)), senses)
        sync.next(belief)
    assert sync.finished() is finished
    return plan, belief


def surveyed_plan(
    setup: StageSurvey,
    boxes: tuple[ScreenCell, ...] = EMPTY_CELLS,
    sortie: read.UnitDetailReading = SORTIE_PAGE,
) -> tuple[StagePlan, Belief]:
    """Run the survey with each list of the enemy read to its end."""
    view = np.random.default_rng(5).integers(0, 255, (688, 300), dtype=np.uint8)
    weapons = read.WeaponSkillList((read.ListHeader(read.ListSection.WEAPONS, 243),), view)
    tab = (UiScreen.UNIT_DETAIL_ACTION, replace(TAB_PAGE, weapon_skill_list=weapons))
    ability = (UiScreen.UNIT_DETAIL_ABILITY, ability_page(view))
    combination = (UiScreen.UNIT_DETAIL_STATE, combination_page(view))
    tabs = (tab, tab, ability, ability, combination, combination)
    return surveyed(setup, tabs, boxes, sortie)


def test_a_manual_battle_info_preview_passes_the_auto_check():
    setup = survey(MockStageStore())
    plan = controller(setup).think(on(PREVIEW), [stage_plan(StageEntry.AUTO_CHECK, setup)])

    assert plan is not None
    assert plan.entry is StageEntry.SURVEY_CHECK
    assert plan.next(on(PREVIEW)).name == "battle_info_preview__tap_next"


def test_an_unread_auto_mode_on_the_battle_info_preview_halts():
    setup = survey(MockStageStore())
    entered = stage_plan(StageEntry.AUTO_CHECK, setup)

    assert controller(setup).think(on(PREVIEW, None), [entered]) is None


def test_auto_on_the_battle_info_preview_goes_off_before_the_tap_next():
    stage = controller(survey(MockStageStore()))
    live = stage.think(on(PREVIEW, FULL, 10.0), [])
    assert live is not None
    assert live.next(on(PREVIEW, FULL, 10.0)).name == "battle_info_preview__auto"

    manual = on(PREVIEW, MANUAL, 11.0)
    assert not live.still_valid(manual)
    thought = stage.think(manual, [stage.review(live, manual)])

    assert thought is not None
    assert thought.next(manual).name == "battle_info_preview__tap_next"


def test_the_overview_without_the_auto_check_halts():
    setup = survey(MockStageStore())
    entered = stage_plan(StageEntry.AUTO_CHECK, setup)

    assert controller(setup).think(on(OVERVIEW), [entered]) is None


def test_a_run_that_checked_auto_by_hand_starts_the_survey_on_the_overview():
    setup = replace(survey(MockStageStore()), auto_checked=True)

    plan = controller(setup).think(given(on(OVERVIEW, at=3.0), readings(1.0, 2.0, 3.0)), [])

    assert plan is not None and plan.survey is not None
    assert isinstance(plan.survey.planner, MapSyncPlanner)
    assert plan.survey.planner.start == 3


def test_the_survey_counts_the_camera_room_from_the_map_reading():
    setup = replace(survey(MockStageStore()), auto_checked=True)

    plan = controller(setup).think(given(on(OVERVIEW, at=3.0), readings(1.0, 2.0, 3.0)), [])

    assert plan is not None and plan.survey is not None
    assert isinstance(plan.survey.planner, MapSyncPlanner)
    assert plan.survey.planner.camera_room == camera_room


def test_the_survey_uses_the_map_sync_of_the_setup():
    made: list[MapSync] = []

    def map_sync(
        stage: str,
        start: int,
        geometry: MapGeometry,
        uisim: UiSim,
        search: UiSearch,
        rng: Random,
        camera_room: CameraRoom,
        decisions: DecisionHistory | None = None,
    ) -> MapSync:
        made.append(
            MapSyncPlanner(stage, start, geometry, uisim, search, rng, camera_room, decisions)
        )
        return made[-1]

    setup = replace(survey(MockStageStore()), auto_checked=True, map_sync=map_sync)

    plan = controller(setup).think(given(on(OVERVIEW, at=3.0), readings(1.0, 2.0, 3.0)), [])

    assert plan is not None and plan.survey is not None
    assert len(made) == 1 and plan.survey.planner is made[0]


def test_a_plan_before_the_survey_decision_is_invalid_on_the_overview():
    setup = survey(MockStageStore())

    assert not stage_plan(StageEntry.SURVEY_CHECK, setup).still_valid(on(OVERVIEW))


def test_a_stage_without_data_goes_to_the_survey():
    setup = survey(MockStageStore())
    previous = stage_plan(StageEntry.SURVEY_CHECK, setup)

    plan = controller(setup).think(given(on(OVERVIEW, at=3.0), readings(1.0, 2.0, 3.0)), [previous])

    assert plan is not None and plan.survey is not None
    assert isinstance(plan.survey.planner, MapSyncPlanner)
    assert plan.survey.planner.start == 3
    assert plan.next(given(on(OVERVIEW, at=3.0), readings(1.0, 2.0, 3.0))).name == "map_sync_wait"


def test_a_stage_with_data_skips_the_survey():
    store = MockStageStore()
    store.save(stage_data(board(), STAGE, APP_VERSION, "aaaaaaaa", UnitData(details=DETAILS)))
    setup = survey(store)

    plan = controller(setup).think(on(OVERVIEW), [stage_plan(StageEntry.SURVEY_CHECK, setup)])

    assert plan is not None and plan.survey is None
    assert plan.next(on(OVERVIEW)).name == "player_phase_overview__unit_card"


def test_a_resurvey_surveys_a_stage_with_data():
    store = MockStageStore()
    store.save(stage_data(board(), STAGE, APP_VERSION, "aaaaaaaa", UnitData(details=DETAILS)))
    setup = survey(store, resurvey=True)

    plan = controller(setup).think(on(OVERVIEW), [stage_plan(StageEntry.SURVEY_CHECK, setup)])

    assert plan is not None and plan.survey is not None


def test_an_unfinished_survey_goes_on_after_a_rethink():
    setup = unplaced(survey(MockStageStore(), board(uncertain=frozenset({WorldCell((3, 2))}))))
    previous = stage_plan(StageEntry.PASSED, setup, surveying=True)
    belief = given(on(OVERVIEW, at=1.0), readings(1.0))
    previous.next(belief)

    plan = controller(setup).think(belief, [previous])

    assert plan is not None
    assert plan.survey is previous.survey


def test_a_finished_survey_of_a_stage_without_data_saves_it():
    store = MockStageStore()
    setup = survey(store, board())
    previous, belief = surveyed_plan(setup)

    plan = controller(setup).think(belief, [previous])

    saved = store.load(STAGE, APP_VERSION)
    assert saved is not None
    assert (saved.code_version, [unit.pos for unit in saved.units]) == ("9416000a", [(1, 1)])
    assert saved.run_id == RUN and saved.surveyed_at is not None
    assert plan is not None and plan.survey is None
    assert plan.next(on(OVERVIEW)).name == "player_phase_overview__unit_card"


@pytest.mark.parametrize("hp", [5000, 5100], ids=["same_data", "other_data"])
def test_a_finished_resurvey_adds_its_run_and_compares_nothing(
    hp: int, caplog: pytest.LogCaptureFixture
):
    store = MockStageStore()
    before = stage_data(board(5000), STAGE, APP_VERSION, "aaaaaaaa", UnitData(details=DETAILS))
    store.save(before)
    setup = survey(store, board(hp), resurvey=True)
    previous, belief = surveyed_plan(setup)

    with caplog.at_level(logging.INFO):
        controller(setup).think(belief, [previous])

    first, second = store.stored
    assert first is before
    assert (second.run_id, second.code_version) == (RUN, "9416000a")
    assert second.units[0].brief.hp == hp
    messages = [record.getMessage() for record in caplog.records]
    assert "stage data saved" in messages
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]


def test_a_lock_frame_in_the_survey_gives_the_unlock_step():
    setup = survey(MockStageStore(), board(uncertain=frozenset({WorldCell((3, 2))})))
    locked = replace(on(OVERVIEW, at=1.0), screen_lock=ScreenLock.ICON)

    step = stage_plan(StageEntry.PASSED, setup, surveying=True).next(given(locked, readings(1.0)))

    assert step.name == "power_save_unlock"


LIST_VIEW = np.random.default_rng(3).integers(0, 255, (688, 300), dtype=np.uint8)
PILOT_SKILL = read.SkillCard(
    450,
    667,
    1,
    5,
    read.TextCrop(np.full((30, 200, 3), 210, np.uint8)),
    read.TextCrop(np.full((80, 900, 3), 210, np.uint8)),
)
LISTED_TAB = replace(
    TAB_PAGE,
    weapon_skill_list=read.WeaponSkillList(
        (
            read.ListHeader(read.ListSection.WEAPONS, 243),
            read.ListHeader(read.ListSection.PILOT_SKILLS, 400),
            PILOT_SKILL,
        ),
        LIST_VIEW,
    ),
)


LISTED_TABS = (
    (UiScreen.UNIT_DETAIL_ACTION, LISTED_TAB),
    (UiScreen.UNIT_DETAIL_ACTION, LISTED_TAB),
    (UiScreen.UNIT_DETAIL_ABILITY, ability_page(LIST_VIEW)),
    (UiScreen.UNIT_DETAIL_ABILITY, ability_page(LIST_VIEW)),
    (UiScreen.UNIT_DETAIL_STATE, combination_page(LIST_VIEW)),
    (UiScreen.UNIT_DETAIL_STATE, combination_page(LIST_VIEW)),
)


def test_a_finished_survey_saves_the_lists_with_the_read_text_and_the_crops(tmp_path: Path):
    store = MockStageStore()
    setup = replace(
        survey(store, board()), text_reader=ConstantReader(("射程增幅",)), run_dir=tmp_path
    )
    plan, back = surveyed(setup, LISTED_TABS)

    controller(setup).think(back, [plan])

    saved = store.load(STAGE, APP_VERSION)
    assert saved is not None
    detail = saved.units[0].detail
    assert (detail.weapons, detail.mech_skills) == ((), ())
    assert detail.pilot_skills is not None
    (skill,) = detail.pilot_skills
    assert (skill.name, skill.level, skill.sp) == (("射程增幅",), 1, 5)
    assert all((tmp_path / path).is_file() for path in skill.crops.values())


def test_a_finished_survey_saves_the_ability_lists_and_the_mech_properties(tmp_path: Path):
    store = MockStageStore()
    setup = replace(
        survey(store, board()), text_reader=ConstantReader(("新人類",)), run_dir=tmp_path
    )
    previous, belief = surveyed_plan(setup)

    controller(setup).think(belief, [previous])

    saved = store.load(STAGE, APP_VERSION)
    assert saved is not None
    detail = saved.units[0].detail
    assert (detail.mech_abilities, detail.pilot_abilities, detail.optional_parts) == ((), (), ())
    assert detail.mech_properties == ()


class CountingReader(ConstantReader):
    calls = 0

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.calls += 1
        return super().read(image, kind)


def test_the_survey_saves_the_terrain_and_its_source():
    store = MockStageStore()
    setup = survey(store, board())
    previous, belief = surveyed_plan(setup)

    controller(setup).think(belief, [previous])

    saved = store.load(STAGE, APP_VERSION)
    assert saved is not None
    ground = CellTerrain(frozenset({Terrain.GROUND}), TerrainSource.BOX)
    space = CellTerrain(frozenset({Terrain.SPACE}), TerrainSource.UNIT)
    assert saved.terrain == {to_world(ORIGIN, cell): ground for cell in EMPTY_CELLS} | {
        (1, 1): space,
        (2, 0): space,
    }
    assert saved.units[0].detail.terrain_adaptability.space == 3


def test_no_text_is_read_and_nothing_is_saved_before_the_terrain_is_read():
    store = MockStageStore()
    reader = CountingReader(("射程增幅",))
    setup = replace(survey(store, board()), text_reader=reader)
    tab = (UiScreen.UNIT_DETAIL_ACTION, LISTED_TAB)
    previous, belief = surveyed(setup, (tab, tab), EMPTY_CELLS[1:], finished=False)
    stage = controller(setup)

    plan = stage.think(belief, [previous])

    assert plan is not None and plan.survey is previous.survey and plan.still_valid(belief)
    assert (reader.calls, store.stored) == (0, [])


def test_after_the_terrain_the_texts_are_read_once_and_the_data_is_saved_once():
    store = MockStageStore()
    reader = CountingReader(("射程增幅",))
    setup = replace(survey(store, board()), text_reader=reader)
    previous, belief = surveyed(setup, LISTED_TABS)
    stage = controller(setup)

    plan = stage.think(belief, [previous])
    assert plan is not None and plan.survey is None
    read_once = reader.calls
    stage.think(belief, [plan])

    assert read_once > 0 and reader.calls == read_once
    assert len(store.stored) == 1


class RecordingBackground(BackgroundTextReader):
    ahead = 0

    def read_ahead(self, image: np.ndarray, kind: TextKind) -> None:
        self.ahead += 1
        super().read_ahead(image, kind)


def test_a_background_reader_reads_during_the_survey_and_gives_the_same_data(tmp_path: Path):
    stores = MockStageStore(), MockStageStore()
    inner = CountingReader(("射程增幅",))
    plain = replace(survey(stores[0], board()), text_reader=inner, run_dir=tmp_path / "plain")
    previous, belief = surveyed(plain, LISTED_TABS)
    controller(plain).think(belief, [previous])

    with RecordingBackground(inner, 2) as reader:
        ahead = replace(plain, store=stores[1], text_reader=reader, run_dir=tmp_path / "ahead")
        previous, belief = surveyed(ahead, LISTED_TABS)
        assert reader.ahead > 0 and stores[1].stored == []
        started = reader.ahead
        assert list((tmp_path / "ahead" / "crops").glob("*.png"))
        controller(ahead).think(belief, [previous])

    assert reader.ahead == started
    details = [[unit.detail for unit in store.stored[0].units] for store in stores]
    assert details[0] == details[1] and details[0][0].pilot_skills


def test_the_survey_gets_the_background_reader():
    with BackgroundTextReader(ConstantReader(("文字",)), 1) as reader:
        setup = replace(survey(MockStageStore()), text_reader=reader)
        plan = controller(setup).think(on(OVERVIEW), [stage_plan(StageEntry.SURVEY_CHECK, setup)])

    assert plan is not None and plan.survey is not None
    assert plan.survey.texts is not None


@pytest.mark.parametrize("label", [None, read.FactionLabel.ENEMY])
def test_a_controlled_unit_without_our_label_logs_an_error_and_is_not_stored(
    label: read.FactionLabel | None, caplog: pytest.LogCaptureFixture
):
    details = {
        WorldCell((1, 1)): (SUMMARY_PAGE,),
        WorldCell((2, 0)): (replace(SORTIE_PAGE, faction_label=label),),
    }

    with caplog.at_level(logging.WARNING):
        check_factions(board(), details)

    (record,) = caplog.records
    assert (record.getMessage(), record.levelno) == (
        "controlled unit not classified",
        logging.ERROR,
    )
    assert [
        unit.pos for unit in stage_data(board(), STAGE, "1", "a", UnitData(details=details)).units
    ] == [(1, 1)]


def test_a_label_that_differs_keeps_the_classification(caplog: pytest.LogCaptureFixture):
    details = {WorldCell((1, 1)): (SORTIE_PAGE,), WorldCell((2, 0)): (SORTIE_PAGE,)}

    with caplog.at_level(logging.WARNING):
        check_factions(board(), details)

    assert [record.getMessage() for record in caplog.records] == ["faction label differs"]
    (unit,) = stage_data(board(), STAGE, "1", "a", UnitData(details=details)).units
    assert unit.faction is Faction.ENEMY


def settled(tmp_path: Path, store: MockStageStore, reader: ConstantReader | None) -> dict[str, Any]:
    """Finish a survey whose screens are whole, and return the result file."""
    setup = replace(survey(store, board()), text_reader=reader, run_dir=tmp_path)
    previous, belief = surveyed_plan(setup)

    plan = controller(setup).think(belief, [previous])

    assert plan is not None and plan.survey is None
    return json.loads((tmp_path / "survey_result.json").read_text(encoding="utf-8"))


def test_a_complete_survey_writes_its_result_and_saves_the_stage(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    store = MockStageStore()

    with caplog.at_level(logging.INFO):
        result = settled(tmp_path, store, ConstantReader(("新人類",)))

    assert (result["complete"], result["missing"]) == (True, [])
    assert [unit["pos"] for unit in result["sortie"]] == [[2, 0]]
    (saved,) = store.stored
    assert [unit.pos for unit in saved.units] == [(1, 1)]
    (record,) = [r for r in caplog.records if r.getMessage() == "survey result"]
    assert record.levelno == logging.INFO
    assert record.__dict__["path"] == str(tmp_path / "survey_result.json")
    assert (record.__dict__["units"], record.__dict__["sortie"]) == (1, 1)


def test_an_incomplete_survey_writes_its_result_and_saves_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    store = MockStageStore()

    with caplog.at_level(logging.INFO):
        result = settled(tmp_path, store, None)

    assert result["complete"] is False
    assert store.stored == []
    (record,) = [r for r in caplog.records if r.getMessage() == "survey data incomplete"]
    assert record.levelno == logging.ERROR
    assert len(record.__dict__["missing"]) == len(result["missing"]) > 0


class BrokenStore(MockStageStore):
    def save(self, data: StageData) -> None:
        raise ConnectionError("the database is gone")


def test_the_result_file_stays_when_the_store_fails(tmp_path: Path):
    with pytest.raises(ConnectionError):
        settled(tmp_path, BrokenStore(), ConstantReader(("新人類",)))

    result = json.loads((tmp_path / "survey_result.json").read_text(encoding="utf-8"))
    assert result["complete"] is True


@pytest.mark.parametrize("reader", [ConstantReader(("新人類",)), None], ids=["complete", "missing"])
def test_a_survey_stage_run_reaches_its_goal_when_the_survey_ends(
    tmp_path: Path, reader: ConstantReader | None
):
    setup = replace(
        survey(MockStageStore(), board()),
        text_reader=reader,
        run_dir=tmp_path,
        survey_stage=True,
    )
    previous, belief = surveyed_plan(setup)
    stage = controller(setup)
    assert not stage.goal_reached(belief)

    plan = stage.think(belief, [previous])

    assert plan is None
    assert stage.goal_reached(belief)
    assert (tmp_path / "survey_result.json").is_file()


def test_a_survey_stage_run_surveys_a_stage_with_data():
    store = MockStageStore()
    store.save(stage_data(board(), STAGE, APP_VERSION, "aaaaaaaa", UnitData(details=DETAILS)))
    setup = replace(survey(store), survey_stage=True)

    plan = controller(setup).think(on(OVERVIEW), [stage_plan(StageEntry.SURVEY_CHECK, setup)])

    assert plan is not None and plan.survey is not None


def test_a_survey_stage_run_goes_on_during_the_survey():
    setup = unplaced(survey(MockStageStore(), board(uncertain=frozenset({WorldCell((3, 2))}))))
    setup = replace(setup, survey_stage=True)
    previous = stage_plan(StageEntry.PASSED, setup, surveying=True)
    belief = given(on(OVERVIEW, at=1.0), readings(1.0))
    previous.next(belief)
    stage = controller(setup)

    plan = stage.think(belief, [previous])

    assert plan is not None and plan.survey is previous.survey
    assert not stage.goal_reached(belief)
