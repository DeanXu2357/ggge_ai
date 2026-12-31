from __future__ import annotations


from dataclasses import replace

import numpy as np
import pytest

from ggge_ai_2.agent.stage_survey import UnitAbilities, UnitData, sortie_units, stage_data
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.belief import contract as read

STAGE = "story-1-1-hard"


def mask(seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 2, (14, 60), np.uint8) * 255


def brief(seed: int, hp: int = 5000) -> geo.UnitBrief:
    return geo.UnitBrief(
        mech_role=geo.UnitRole.ATTACK,
        mech_name=geo.NameMask(mask(seed)),
        hp=hp,
        en=120,
        pilot_role=geo.UnitRole.NO_ROLE,
        pilot_name=geo.NameMask(mask(seed + 1000)),
        mp=30,
        mp_max=40,
        state=geo.PilotState.STRONG,
    )


def judgment(
    unit_cells: dict[WorldCell, geo.UnitId], units: dict[geo.UnitId, geo.MapUnit]
) -> geo.MapJudgment:
    return geo.MapJudgment(
        stage=None,
        turn=1,
        phase=geo.ViewPhase.PLAYER,
        columns=geo.Axis(6, True, True),
        rows=geo.Axis(4, True, True),
        cells={},
        uncertain=frozenset(),
        unit_cells=unit_cells,
        units=units,
    )


def enemy(seed: int = 1, hp: int = 5000) -> geo.MapUnit:
    return geo.MapUnit(False, True, brief(seed, hp))


def surveyed(
    found: geo.MapJudgment,
    code_version: str = "9416000a",
    details: dict[WorldCell, tuple[read.UnitDetailReading, ...]] | None = None,
) -> stage.StageData:
    return stage_data(found, STAGE, "1.4.0", code_version, UnitData(details=details or {}))


def test_the_stage_data_takes_the_map_size_and_the_versions():
    data = surveyed(judgment({}, {}))

    assert (data.stage, data.app_version, data.code_version) == (STAGE, "1.4.0", "9416000a")
    assert (data.columns, data.rows) == (6, 4)
    assert (data.terrain, data.deploy_cells, data.victory, data.events) == ({}, (), (), ())


def test_the_stage_data_keeps_only_the_units_that_the_player_does_not_control():
    sortie = geo.MapUnit(True, None, None)

    data = surveyed(judgment({WorldCell((1, 1)): 0, WorldCell((4, 2)): 1}, {0: enemy(), 1: sortie}))

    assert [unit.pos for unit in data.units] == [(1, 1)]


def test_a_unit_takes_its_top_left_cell_and_its_size():
    cells = {WorldCell(cell): 0 for cell in ((2, 1), (3, 1), (2, 2), (3, 2))}

    (unit,) = surveyed(judgment(cells, {0: enemy()})).units

    assert (unit.pos, unit.size) == ((2, 1), (2, 2))


def test_a_unit_without_the_enemy_faction_is_an_ally():
    npc = geo.MapUnit(False, None, brief(2))

    (unit,) = surveyed(judgment({WorldCell((0, 0)): 0}, {0: npc})).units

    assert unit.faction is stage.Faction.ALLY


def test_the_brief_takes_the_stage_types():
    (unit,) = surveyed(judgment({WorldCell((0, 0)): 0}, {0: enemy(3)})).units

    assert (unit.faction, unit.controllable) == (stage.Faction.ENEMY, False)
    assert (unit.brief.mech_role, unit.brief.pilot_role, unit.brief.state) == (
        stage.UnitRole.ATTACK,
        stage.UnitRole.NO_ROLE,
        stage.PilotState.STRONG,
    )
    assert (unit.brief.hp, unit.brief.en, unit.brief.mp, unit.brief.mp_max) == (5000, 120, 30, 40)
    assert np.array_equal(unit.brief.mech_name.mask, mask(3))
    assert np.array_equal(unit.brief.pilot_name.mask, mask(1003))


def test_the_units_are_in_reading_order():
    data = surveyed(
        judgment(
            {WorldCell((4, 0)): 0, WorldCell((1, 2)): 1, WorldCell((2, 0)): 2},
            {0: enemy(), 1: enemy(), 2: enemy()},
        )
    )

    assert [unit.pos for unit in data.units] == [(2, 0), (4, 0), (1, 2)]


def tab(hp: read.Parameter | None, power: int | None = 91016) -> read.UnitDetailReading:
    total = read.Parameter(100, read.ParameterKind.TOTAL)
    return read.UnitDetailReading(
        power,
        None,
        None,
        read.MechParameters(10, hp, total, total, total, total, total),
        read.PilotParameters(9, total, total, total, total, total, total),
    )


SUMMARY_PAGE = read.UnitDetailReading(
    None,
    read.MechCondition(None, 20000, 271, 5, 40000),
    read.PilotCondition(None, 80, 0, 12, read.PilotState.SUPER_STRONG, 0, 30000, 2, 1, 3),
    None,
    None,
)
RAISED = read.Parameter(21000, read.ParameterKind.RAISED_TOTAL)
BONUS = read.Parameter(775, read.ParameterKind.BONUS)


def test_a_unit_takes_the_numbers_of_the_readings_at_its_anchor():
    cells = {WorldCell((2, 1)): 0, WorldCell((3, 1)): 0}
    readings = (SUMMARY_PAGE, tab(RAISED), tab(BONUS), tab(RAISED), tab(BONUS))

    (unit,) = surveyed(judgment(cells, {0: enemy()}), details={WorldCell((2, 1)): readings}).units

    detail = unit.detail
    assert detail.total_power == 91016
    assert detail.mech_condition == stage.MechCondition(None, 20000, 271, 5, 40000)
    assert detail.pilot_condition.state is stage.PilotState.SUPER_STRONG
    assert detail.pilot_condition.chance_step == 3
    assert detail.mech_parameters.hp == stage.Parameter(21000, 775)
    assert detail.mech_parameters.en == stage.Parameter(100, 0)
    assert detail.pilot_parameters.level == 9


def test_a_steady_number_takes_the_last_reading_that_gives_it():
    readings = (tab(RAISED, power=91000), tab(RAISED), tab(None, power=None))

    (unit,) = surveyed(
        judgment({WorldCell((0, 0)): 0}, {0: enemy()}), details={WorldCell((0, 0)): readings}
    ).units

    assert unit.detail.total_power == 91016


def test_a_blinking_number_takes_the_value_that_most_frames_agree_on():
    misread = read.Parameter(21800, read.ParameterKind.RAISED_TOTAL)
    readings = (tab(RAISED), tab(BONUS), tab(RAISED), tab(None), tab(BONUS), tab(misread))

    (unit,) = surveyed(
        judgment({WorldCell((0, 0)): 0}, {0: enemy()}), details={WorldCell((0, 0)): readings}
    ).units

    assert unit.detail.mech_parameters.hp == stage.Parameter(21000, 775)


def test_a_blinking_number_without_agreement_stays_unread():
    readings = (tab(RAISED), tab(BONUS), tab(BONUS))

    (unit,) = surveyed(
        judgment({WorldCell((0, 0)): 0}, {0: enemy()}), details={WorldCell((0, 0)): readings}
    ).units

    assert unit.detail.mech_parameters.hp == stage.Parameter(None, 775)


def test_a_unit_without_readings_has_no_numbers():
    (unit,) = surveyed(judgment({WorldCell((0, 0)): 0}, {0: enemy()})).units

    assert unit.detail.total_power is None
    assert unit.detail.mech_parameters.hp == stage.Parameter(None, None)
    assert unit.detail.pilot_condition.state is None


SKILL = stage.StageSkill(("射程增幅",), 1, 5, ("武裝最大射程提升1",), {})
WEAPON = stage.StageWeapon(
    ("光束軍刀",),
    5,
    False,
    None,
    "1-2",
    4320,
    22,
    100,
    5,
    None,
    None,
    None,
    None,
    ("無",),
    (),
    ("對水下敵人的傷害減半",),
    {},
)


def test_a_unit_takes_the_lists_surveyed_at_its_anchor():
    found = judgment({WorldCell((1, 1)): 7, WorldCell((3, 2)): 8}, {7: enemy(1), 8: enemy(2)})
    lists = {WorldCell((1, 1)): ((WEAPON,), (), (SKILL,)), WorldCell((3, 2)): None}

    data = stage_data(found, STAGE, "1.4.0", "9416000a", UnitData(lists=lists))

    first, second = data.units
    assert (first.detail.weapons, first.detail.mech_skills, first.detail.pilot_skills) == (
        (WEAPON,),
        (),
        (SKILL,),
    )
    assert (second.detail.weapons, second.detail.pilot_skills) == (None, None)


def test_a_unit_takes_the_abilities_and_the_mech_properties_surveyed_at_its_anchor():
    found = judgment({WorldCell((1, 1)): 7, WorldCell((3, 2)): 8}, {7: enemy(1), 8: enemy(2)})
    ability = stage.StageAbility(
        ("新人類",), 3, False, (stage.StageAbilityEntry((), ("命中率提升",)),), {}
    )
    item = stage.StageTextItem(("I力場",), ("光束傷害減輕",), {})
    abilities = {WorldCell((1, 1)): UnitAbilities((ability,), (), (item,), None)}

    data = stage_data(found, STAGE, "1.4.0", "9416000a", UnitData(abilities=abilities))

    first, second = data.units
    detail = first.detail
    assert (detail.mech_abilities, detail.pilot_abilities) == ((ability,), ())
    assert (detail.optional_parts, detail.mech_properties) == ((item,), None)
    assert second.detail.mech_abilities is None


BOX, UNIT = stage.TerrainSource.BOX, stage.TerrainSource.UNIT
AIR_AND_GROUND = frozenset({stage.Terrain.ATMOSPHERIC, stage.Terrain.GROUND})
AIR = frozenset({stage.Terrain.ATMOSPHERIC})


def with_terrain(cells: dict[WorldCell, stage.CellTerrain]) -> stage.StageData:
    return stage_data(judgment({}, {}), STAGE, "1.4.0", "9416000a", UnitData(), cells)


def test_the_stage_data_keeps_the_terrain_and_its_source():
    cells = {
        WorldCell((0, 0)): stage.CellTerrain(AIR_AND_GROUND, BOX),
        WorldCell((1, 0)): stage.CellTerrain(AIR, UNIT),
    }

    assert with_terrain(cells).terrain == cells


def test_a_unit_takes_the_last_read_grade_of_each_terrain():
    def page(ground: int | None, space: int | None) -> read.UnitDetailReading:
        grades = {read.Terrain.GROUND: ground, read.Terrain.SPACE: space}
        panel = read.TerrainAdaptability(grades, None)
        return read.UnitDetailReading(None, None, None, None, None, terrain_adaptability=panel)

    found = judgment({WorldCell((1, 1)): 0}, {0: enemy()})
    (unit,) = surveyed(found, details={WorldCell((1, 1)): (page(3, 2), page(None, 1))}).units

    assert unit.detail.terrain_adaptability == stage.TerrainAdaptability(space=1, ground=3)


COMBINATION = stage.StageCombination(
    stage.StageModifierEffects(stage.ModifierEffectState.NONE, {}),
    (stage.StageTag(("試作機",), True, {}),),
    (stage.StageTag(("軍人",), False, {}),),
    (),
    (),
)
NAMES = stage.StageNames(("諾耶・吉爾 (EX)",), ("阿納貝爾・卡多",), {})


def test_a_unit_takes_the_combination_info_and_the_names_surveyed_at_its_anchor():
    found = judgment({WorldCell((1, 1)): 7, WorldCell((3, 2)): 8}, {7: enemy(1), 8: enemy(2)})
    data = UnitData(
        combinations={WorldCell((1, 1)): COMBINATION, WorldCell((3, 2)): None},
        names={WorldCell((1, 1)): NAMES},
    )

    first, second = stage_data(found, STAGE, "1.4.0", "9416000a", data).units

    assert (first.detail.combination, first.detail.names) == (COMBINATION, NAMES)
    assert (second.detail.combination, second.detail.names) == (None, None)


def sortie_panel(icon: read.PanelIcon | None = read.PanelIcon.BLUE) -> read.UnitPanel:
    return read.UnitPanel(
        read.MechPanel(icon, None, 5000, 120, None, None, None),
        read.PilotPanel(read.PanelIcon.YELLOW, None, 0, 12, read.PilotState.STRONG, None, None),
    )


def labeled(label: read.FactionLabel | None) -> read.UnitDetailReading:
    return replace(SUMMARY_PAGE, faction_label=label)


OURS = judgment(
    {
        WorldCell((1, 1)): 0,
        WorldCell((4, 2)): 1,
        WorldCell((5, 2)): 1,
        WorldCell((4, 3)): 1,
        WorldCell((5, 3)): 1,
        WorldCell((0, 0)): 2,
    },
    {0: enemy(), 1: geo.MapUnit(True, None, None), 2: geo.MapUnit(True, None, None)},
)


def test_the_sortie_holds_each_unit_that_the_player_controls_with_its_whole_detail():
    page = labeled(read.FactionLabel.PLAYER)
    data = UnitData(
        details={
            WorldCell((4, 2)): (page, tab(RAISED), tab(BONUS), tab(RAISED), tab(BONUS)),
            WorldCell((0, 0)): (page,),
        },
        lists={WorldCell((4, 2)): ((WEAPON,), (), (SKILL,))},
        combinations={WorldCell((4, 2)): COMBINATION},
        names={WorldCell((4, 2)): NAMES},
    )

    first, large = sortie_units(OURS, data, {WorldCell((4, 2)): sortie_panel()})

    assert (first.pos, first.size) == ((0, 0), (1, 1))
    assert (large.pos, large.size) == ((4, 2), (2, 2))
    assert (large.faction, large.label) == (stage.Faction.ALLY, "我軍")
    assert (large.mech_role, large.pilot_role, large.state) == (
        stage.UnitRole.ENDURANCE,
        stage.UnitRole.SUPPORT,
        stage.PilotState.STRONG,
    )
    assert large.detail.mech_parameters.hp == stage.Parameter(21000, 775)
    assert large.detail.weapons == (WEAPON,)
    assert (large.detail.combination, large.detail.names) == (COMBINATION, NAMES)
    assert (first.mech_role, first.pilot_role, first.state) == (None, None, None)


@pytest.mark.parametrize("label", [None, read.FactionLabel.ENEMY])
def test_a_controlled_unit_without_our_label_stays_in_the_sortie_without_a_faction(
    label: read.FactionLabel | None,
):
    data = UnitData(details={WorldCell((4, 2)): (labeled(label),)})

    _, unit = sortie_units(OURS, data, {})

    assert unit.faction is None
    assert unit.label == (None if label is None else label.value)
