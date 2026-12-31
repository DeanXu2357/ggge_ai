from __future__ import annotations

from dataclasses import replace

import numpy as np

from ggge_ai_2.belief.contract import (
    AbilityList,
    AbilitySection,
    CameraView,
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    FactionLabel,
    ListHeader,
    ListSection,
    MapReading,
    MechCondition,
    MechPanel,
    MechParameters,
    ModifierEffectState,
    ModifierEffects,
    NameTemplate,
    PanelIcon,
    Parameter,
    ParameterKind,
    PilotCondition,
    PilotPanel,
    PilotParameters,
    PilotState,
    SectionSlice,
    Sensed,
    Terrain,
    TerrainAdaptability,
    TextCrop,
    UnitDetailReading,
    UnitNames,
    UnitPanel,
    WeaponSkillList,
    slice_by_headers,
)
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.planner.map_moves import (
    ABILITY_TAB,
    COMBINATION_TAB,
    DETAIL_TAB,
    MENU,
    OVERVIEW,
    SUMMARY,
)
from ggge_ai_2.planner.unit_gaps import Part
from ggge_ai_2.planner.unit_survey import GoToScreens, PageAction, UnitSurvey, WaitIntent
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import UiOperation, UiScreen

NAME = NameTemplate(np.ones((4, 4), np.uint8))
CROP = TextCrop(np.zeros((30, 300, 3), np.uint8))
LIST_VIEW = np.random.default_rng(7).integers(0, 255, (688, 300), dtype=np.uint8)
TOTAL = Parameter(100, ParameterKind.TOTAL)
GRADES = {terrain: 3 for terrain in Terrain}


def still(at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, int(at * 10))


def panel(icon: PanelIcon | None = PanelIcon.RED, hp: int = 5000) -> UnitPanel:
    return UnitPanel(
        MechPanel(icon, NAME, hp, 120, None, None, None),
        PilotPanel(PanelIcon.YELLOW, NAME, 0, 12, PilotState.NORMAL, None, 1),
    )


def summary_page(
    current: Terrain | None = Terrain.SPACE,
    faction: FactionLabel | None = FactionLabel.PLAYER,
) -> UnitDetailReading:
    return UnitDetailReading(
        None,
        MechCondition(None, 20000, 271, 5, 40000),
        PilotCondition(None, 80, 0, 12, PilotState.NORMAL, 0, 30000, 0, 0, 0),
        None,
        None,
        mech_property_slot=False,
        terrain_adaptability=TerrainAdaptability(GRADES, current),
        faction_label=faction,
        unit_names=UnitNames(CROP, CROP),
    )


def tab_page() -> UnitDetailReading:
    weapons = WeaponSkillList((ListHeader(ListSection.WEAPONS, 243),), LIST_VIEW)
    return UnitDetailReading(
        91016,
        None,
        None,
        MechParameters(10, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
        PilotParameters(9, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
        weapon_skill_list=weapons,
    )


ABILITY_PAGE = UnitDetailReading(
    None,
    None,
    None,
    None,
    None,
    ability_list=AbilityList((SectionSlice(AbilitySection.MECH_ABILITIES, 10, ()),), (), LIST_VIEW),
)

COMBINATION_PAGE = UnitDetailReading(
    None,
    None,
    None,
    None,
    None,
    combination_info=CombinationInfo(
        slices=slice_by_headers(
            (
                (CombinationSection.MODIFIER_EFFECTS, 230),
                (CombinationSection.MECH_TAGS, 300),
                (CombinationSection.PILOT_TAGS, 400),
                (CombinationSection.MECH_SERIES, 500),
                (CombinationSection.PILOT_SERIES, 700),
            ),
            (
                CombinationTag(340, 0, CROP, False),
                CombinationTag(440, 0, CROP, True),
                CombinationSeries(540, 0, CROP),
                CombinationSeries(740, 0, CROP),
            ),
            lambda item: item.top,
        ),
        modifier_effects=ModifierEffects(ModifierEffectState.NONE, np.zeros((4, 4, 3), np.uint8)),
        view=LIST_VIEW,
    ),
)


def see(
    survey: UnitSurvey,
    at: float,
    screen: UiScreen,
    shown: UnitPanel | None = None,
    detail: UnitDetailReading | None = None,
) -> object:
    reading = (
        MapReading(
            {},
            frozenset(),
            (),
            {},
            {},
            shown,
            None,
            CameraView((0.0, 0.0), 18.0, 18.0, 8.0),
        )
        if shown
        else None
    )
    window = still(at)
    survey.observe(Sensed(window, screen, map=reading, detail=detail))
    return survey.next_intent(screen, window.since, window.frame_seq)


def complete_detail(
    survey: UnitSurvey,
    start_at: float,
    summary: UnitDetailReading,
) -> None:
    assert see(survey, start_at, SUMMARY, detail=summary) == GoToScreens(
        (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB)
    )
    assert see(survey, start_at + 1.0, DETAIL_TAB, detail=tab_page()) == PageAction(
        UiOperation.UNIT_DETAIL_ACTION_SCROLL
    )
    assert see(survey, start_at + 2.0, DETAIL_TAB, detail=tab_page()) == GoToScreens(
        (ABILITY_TAB, COMBINATION_TAB)
    )
    assert see(survey, start_at + 3.0, ABILITY_TAB, detail=ABILITY_PAGE) == PageAction(
        UiOperation.UNIT_DETAIL_ABILITY_SCROLL
    )
    assert see(survey, start_at + 4.0, ABILITY_TAB, detail=ABILITY_PAGE) == GoToScreens(
        (COMBINATION_TAB,)
    )
    assert see(survey, start_at + 5.0, COMBINATION_TAB, detail=COMBINATION_PAGE) == PageAction(
        UiOperation.UNIT_DETAIL_STATE_SCROLL
    )
    assert see(survey, start_at + 6.0, COMBINATION_TAB, detail=COMBINATION_PAGE) == GoToScreens(
        (OVERVIEW,)
    )


def test_with_a_whole_panel_on_the_menu_the_survey_asks_for_the_needed_detail_pages() -> None:
    survey = UnitSurvey(WorldCell((2, 3)), controllable=True)
    survey.begin_visit(start=10)

    assert see(survey, 2.0, MENU, shown=panel()) == GoToScreens(
        (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB, SUMMARY)
    )
    assert survey.panel is not None and survey.panel.mech.icon is PanelIcon.RED


def test_the_survey_waits_for_a_whole_panel_and_keeps_it() -> None:
    survey = UnitSurvey(WorldCell((2, 3)), controllable=True)
    survey.begin_visit(start=10)

    assert see(survey, 2.0, MENU, shown=panel(icon=None)) == WaitIntent()
    assert see(survey, 3.0, MENU, shown=panel()) == GoToScreens(
        (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB, SUMMARY)
    )
    survey.observe(
        Sensed(
            still(4.0),
            MENU,
            map=MapReading(
                {},
                frozenset(),
                (),
                {},
                {},
                panel(icon=None),
                None,
                CameraView((0.0, 0.0), 18.0, 18.0, 8.0),
            ),
        )
    )

    assert survey.panel is not None and survey.panel.mech.icon is PanelIcon.RED


def test_without_a_whole_panel_the_survey_moves_on_after_the_panel_wait() -> None:
    survey = UnitSurvey(WorldCell((2, 3)), controllable=True)
    survey.begin_visit(start=10)

    assert see(survey, 2.0, MENU, shown=panel(icon=None)) == WaitIntent()
    assert see(survey, 2.0 + UnitSurvey.PANEL_WAIT + 1.0, MENU, shown=panel(icon=None)) == (
        GoToScreens((DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB, SUMMARY))
    )
    assert survey.panel is not None and survey.panel.mech.icon is None


def test_on_the_summary_the_survey_waits_for_the_blue_frame_up_to_the_limit() -> None:
    survey = UnitSurvey(WorldCell((1, 1)), controllable=False)
    survey.begin_visit(start=10)
    without_frame = summary_page(current=None, faction=FactionLabel.ENEMY)

    assert see(survey, 2.0, SUMMARY, detail=without_frame) == WaitIntent()
    assert see(survey, 3.0, SUMMARY, detail=without_frame) == WaitIntent()
    assert see(survey, 2.0 + UnitSurvey.SUMMARY_WAIT + 1.0, SUMMARY, detail=without_frame) == (
        GoToScreens((DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB))
    )


def test_a_revisit_that_only_needs_the_panel_leaves_from_the_menu() -> None:
    survey = UnitSurvey(WorldCell((2, 3)), controllable=True)
    survey.begin_visit(start=10)
    see(survey, 2.0, MENU, shown=panel(icon=None))
    assert see(survey, 6.0, MENU, shown=panel(icon=None)) == GoToScreens(
        (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB, SUMMARY)
    )
    complete_detail(survey, 7.0, summary_page())
    survey.finish_visit(left_overview=True)

    assert [gap.part for gap in survey.gaps()] == [Part.PANEL]
    assert survey.needs_revisit(2)

    survey.begin_visit(start=150)
    assert not survey.needs_detail
    assert see(survey, 16.0, MENU, shown=panel()) == GoToScreens((OVERVIEW,))
    survey.finish_visit(left_overview=True)

    assert survey.gaps() == ()
    assert survey.revisits == 1


def test_a_missing_blue_frame_triggers_a_revisit_of_only_the_summary() -> None:
    survey = UnitSurvey(WorldCell((1, 1)), controllable=False)
    survey.begin_visit(start=10)
    without_frame = summary_page(current=None, faction=FactionLabel.ENEMY)
    assert see(survey, 2.0, SUMMARY, detail=without_frame) == WaitIntent()
    complete_detail(survey, 6.0, without_frame)
    survey.finish_visit(left_overview=True)

    assert [(gap.part, gap.field) for gap in survey.gaps()] == [
        (Part.SUMMARY, "terrain_adaptability.current")
    ]
    assert survey.needs_revisit(2)

    survey.begin_visit(start=150)
    with_frame = replace(
        without_frame, terrain_adaptability=TerrainAdaptability(GRADES, Terrain.SPACE)
    )
    assert see(survey, 16.0, SUMMARY, detail=with_frame) == GoToScreens((OVERVIEW,))
    survey.finish_visit(left_overview=True)

    assert survey.gaps() == ()
    assert survey.revisits == 1


def test_a_parameter_only_gap_accepts_any_tab_without_extra_switches() -> None:
    survey = UnitSurvey(WorldCell((1, 1)), controllable=False)
    survey.begin_visit(start=10)
    raised = Parameter(21000, ParameterKind.RAISED_TOTAL)
    tab_raised = replace(
        tab_page(),
        mech_parameters=MechParameters(10, raised, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
    )
    assert see(
        survey, 2.0, SUMMARY, detail=summary_page(faction=FactionLabel.ENEMY)
    ) == GoToScreens((DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB))
    assert see(survey, 3.0, DETAIL_TAB, detail=tab_raised) == PageAction(
        UiOperation.UNIT_DETAIL_ACTION_SCROLL
    )
    assert see(survey, 4.0, DETAIL_TAB, detail=tab_raised) == GoToScreens(
        (ABILITY_TAB, COMBINATION_TAB)
    )
    assert see(survey, 5.0, ABILITY_TAB, detail=ABILITY_PAGE) == PageAction(
        UiOperation.UNIT_DETAIL_ABILITY_SCROLL
    )
    assert see(survey, 6.0, ABILITY_TAB, detail=ABILITY_PAGE) == GoToScreens((COMBINATION_TAB,))
    assert see(survey, 7.0, COMBINATION_TAB, detail=COMBINATION_PAGE) == PageAction(
        UiOperation.UNIT_DETAIL_STATE_SCROLL
    )
    assert see(survey, 8.0, COMBINATION_TAB, detail=COMBINATION_PAGE) == WaitIntent()
    bonus = Parameter(775, ParameterKind.BONUS)
    tab_bonus = replace(
        COMBINATION_PAGE,
        total_power=91016,
        mech_parameters=MechParameters(10, bonus, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
        pilot_parameters=PilotParameters(9, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
    )
    assert see(survey, 9.0, COMBINATION_TAB, detail=tab_bonus) == WaitIntent()
    assert see(survey, 10.0, COMBINATION_TAB, detail=tab_bonus) == GoToScreens((OVERVIEW,))


def test_an_unopened_first_visit_stays_unvisited_and_keeps_the_menu_panel() -> None:
    survey = UnitSurvey(WorldCell((2, 3)), controllable=True)
    survey.begin_visit(start=10)
    assert see(survey, 2.0, MENU, shown=panel()) == GoToScreens(
        (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB, SUMMARY)
    )
    survey.finish_visit(left_overview=True)

    assert not survey.visited
    assert survey.revisits == 0
    assert survey.panel is not None and survey.panel.mech.icon is PanelIcon.RED
