from __future__ import annotations

from dataclasses import replace

import numpy as np

from ggge_ai_2.agent.stage_survey import UnitAbilities, differences, stage_data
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
    unit_cells: dict[geo.MapCell, geo.UnitId], units: dict[geo.UnitId, geo.MapUnit]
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
        current=frozenset(),
    )


def enemy(seed: int = 1, hp: int = 5000) -> geo.MapUnit:
    return geo.MapUnit(False, geo.Faction.ENEMY, brief(seed, hp))


def surveyed(
    found: geo.MapJudgment,
    code_version: str = "9416000a",
    details: dict[geo.MapCell, tuple[read.UnitDetailReading, ...]] | None = None,
) -> stage.StageData:
    return stage_data(found, details or {}, STAGE, "1.4.0", code_version)


def test_the_stage_data_takes_the_map_size_and_the_versions():
    data = surveyed(judgment({}, {}))

    assert (data.stage, data.app_version, data.code_version) == (STAGE, "1.4.0", "9416000a")
    assert (data.columns, data.rows) == (6, 4)
    assert (data.terrain, data.deploy_cells, data.victory, data.events) == ({}, (), (), ())


def test_the_stage_data_keeps_only_the_units_that_the_player_does_not_control():
    sortie = geo.MapUnit(True, None, None)

    data = surveyed(judgment({(1, 1): 0, (4, 2): 1}, {0: enemy(), 1: sortie}))

    assert [unit.pos for unit in data.units] == [(1, 1)]


def test_a_unit_takes_its_top_left_cell_and_its_size():
    cells = {(2, 1): 0, (3, 1): 0, (2, 2): 0, (3, 2): 0}

    (unit,) = surveyed(judgment(cells, {0: enemy()})).units

    assert (unit.pos, unit.size) == ((2, 1), (2, 2))


def test_a_unit_without_the_enemy_faction_is_an_ally():
    npc = geo.MapUnit(False, None, brief(2))

    (unit,) = surveyed(judgment({(0, 0): 0}, {0: npc})).units

    assert unit.faction is stage.Faction.ALLY


def test_the_brief_takes_the_stage_types():
    (unit,) = surveyed(judgment({(0, 0): 0}, {0: enemy(3)})).units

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
        judgment({(4, 0): 0, (1, 2): 1, (2, 0): 2}, {0: enemy(), 1: enemy(), 2: enemy()})
    )

    assert [unit.pos for unit in data.units] == [(2, 0), (4, 0), (1, 2)]


def test_two_surveys_of_one_board_have_no_difference():
    found = judgment({(1, 1): 0}, {0: enemy()})

    assert differences(surveyed(found), surveyed(found)) == ()


def test_another_code_version_is_no_difference():
    found = judgment({(1, 1): 0}, {0: enemy()})

    assert differences(surveyed(found, "aaaaaaaa"), surveyed(found, "bbbbbbbb")) == ()


def test_a_name_crop_that_moves_by_one_pixel_is_no_difference():
    moved = brief(1)
    moved = replace(moved, mech_name=geo.NameMask(np.roll(mask(1), 1, axis=1)))
    old = surveyed(judgment({(1, 1): 0}, {0: enemy()}))

    new = surveyed(judgment({(1, 1): 0}, {0: geo.MapUnit(False, geo.Faction.ENEMY, moved)}))

    assert differences(old, new) == ()


def test_another_map_size_is_a_difference():
    old = surveyed(judgment({}, {}))
    new = replace(old, columns=7)

    assert differences(old, new) == ("columns: 6 -> 7",)


def test_a_missing_and_a_new_unit_are_differences():
    old = surveyed(judgment({(1, 1): 0}, {0: enemy()}))
    new = surveyed(judgment({(2, 2): 0}, {0: enemy()}))

    assert differences(old, new) == ("unit (1, 1): missing", "unit (2, 2): new")


def test_another_hp_is_a_difference():
    old = surveyed(judgment({(1, 1): 0}, {0: enemy(hp=5000)}))
    new = surveyed(judgment({(1, 1): 0}, {0: enemy(hp=5100)}))

    assert differences(old, new) == ("unit (1, 1): hp 5000 -> 5100",)


def test_another_name_is_a_difference():
    old = surveyed(judgment({(1, 1): 0}, {0: enemy(1)}))
    new = surveyed(judgment({(1, 1): 0}, {0: enemy(2)}))

    assert differences(old, new) == (
        "unit (1, 1): mech_name differs",
        "unit (1, 1): pilot_name differs",
    )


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
    cells = {(2, 1): 0, (3, 1): 0}
    readings = (SUMMARY_PAGE, tab(RAISED), tab(BONUS))

    (unit,) = surveyed(judgment(cells, {0: enemy()}), details={(2, 1): readings}).units

    detail = unit.detail
    assert detail.total_power == 91016
    assert detail.mech_condition == stage.MechCondition(None, 20000, 271, 5, 40000)
    assert detail.pilot_condition.state is stage.PilotState.SUPER_STRONG
    assert detail.pilot_condition.chance_step == 3
    assert detail.mech_parameters.hp == stage.Parameter(21000, 775)
    assert detail.mech_parameters.en == stage.Parameter(100, 0)
    assert detail.pilot_parameters.level == 9


def test_a_number_takes_the_last_reading_that_gives_it():
    readings = (tab(RAISED), tab(None, power=None))

    (unit,) = surveyed(judgment({(0, 0): 0}, {0: enemy()}), details={(0, 0): readings}).units

    assert (unit.detail.total_power, unit.detail.mech_parameters.hp) == (
        91016,
        stage.Parameter(21000, None),
    )


def test_a_unit_without_readings_has_no_numbers():
    (unit,) = surveyed(judgment({(0, 0): 0}, {0: enemy()})).units

    assert unit.detail.total_power is None
    assert unit.detail.mech_parameters.hp == stage.Parameter(None, None)
    assert unit.detail.pilot_condition.state is None


def test_a_number_of_the_detail_that_differs_is_a_difference():
    found = judgment({(1, 1): 0}, {0: enemy()})
    old = surveyed(found, details={(1, 1): (tab(RAISED),)})
    new = surveyed(found, details={(1, 1): (tab(replace(RAISED, value=21100)),)})

    assert differences(old, new) == ("unit (1, 1): mech_parameters.hp.total 21000 -> 21100",)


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
    found = judgment({(1, 1): 7, (3, 2): 8}, {7: enemy(1), 8: enemy(2)})
    lists = {(1, 1): ((WEAPON,), (), (SKILL,)), (3, 2): None}

    data = stage_data(found, {}, STAGE, "1.4.0", "9416000a", lists)

    first, second = data.units
    assert (first.detail.weapons, first.detail.mech_skills, first.detail.pilot_skills) == (
        (WEAPON,),
        (),
        (SKILL,),
    )
    assert (second.detail.weapons, second.detail.pilot_skills) == (None, None)


def test_lists_that_differ_are_no_difference():
    found = judgment({(1, 1): 7}, {7: enemy(1)})
    before = stage_data(found, {}, STAGE, "1.4.0", "9416000a", {(1, 1): ((WEAPON,), (), ())})
    after = stage_data(found, {}, STAGE, "1.4.0", "9416000a", {(1, 1): None})

    assert differences(before, after) == ()


def test_a_unit_takes_the_abilities_and_the_mech_properties_surveyed_at_its_anchor():
    found = judgment({(1, 1): 7, (3, 2): 8}, {7: enemy(1), 8: enemy(2)})
    ability = stage.StageAbility(
        ("新人類",), 3, False, (stage.StageAbilityEntry(None, ("命中率提升",)),), {}
    )
    item = stage.StageTextItem(("I力場",), ("光束傷害減輕",), {})
    abilities = {(1, 1): UnitAbilities((ability,), (), (item,), None)}

    data = stage_data(found, {}, STAGE, "1.4.0", "9416000a", None, abilities)

    first, second = data.units
    detail = first.detail
    assert (detail.mech_abilities, detail.pilot_abilities) == ((ability,), ())
    assert (detail.optional_parts, detail.mech_properties) == ((item,), None)
    assert second.detail.mech_abilities is None
    assert differences(data, stage_data(found, {}, STAGE, "1.4.0", "9416000a")) == ()


BOX, UNIT = stage.TerrainSource.BOX, stage.TerrainSource.UNIT
AIR_AND_GROUND = frozenset({stage.Terrain.ATMOSPHERIC, stage.Terrain.GROUND})
AIR = frozenset({stage.Terrain.ATMOSPHERIC})


def with_terrain(cells: dict[geo.MapCell, stage.CellTerrain]) -> stage.StageData:
    return stage_data(judgment({}, {}), {}, STAGE, "1.4.0", "9416000a", terrain=cells)


def test_the_stage_data_keeps_the_terrain_and_its_source():
    cells = {(0, 0): stage.CellTerrain(AIR_AND_GROUND, BOX), (1, 0): stage.CellTerrain(AIR, UNIT)}

    assert with_terrain(cells).terrain == cells


def test_a_terrain_box_that_differs_is_a_difference():
    old = with_terrain({(2, 1): stage.CellTerrain(AIR_AND_GROUND, BOX)})
    new = with_terrain({(2, 1): stage.CellTerrain(AIR, BOX)})

    assert differences(old, new) == ("terrain (2, 1): atmospheric+ground -> atmospheric",)


def test_a_unit_terrain_or_a_cell_of_one_side_is_no_difference():
    old = with_terrain(
        {(0, 0): stage.CellTerrain(AIR_AND_GROUND, BOX), (1, 0): stage.CellTerrain(AIR, BOX)}
    )
    new = with_terrain({(0, 0): stage.CellTerrain(AIR, UNIT), (2, 0): stage.CellTerrain(AIR, BOX)})

    assert differences(old, new) == ()


def test_a_unit_takes_the_last_read_grade_of_each_terrain():
    def page(ground: int | None, space: int | None) -> read.UnitDetailReading:
        grades = {read.Terrain.GROUND: ground, read.Terrain.SPACE: space}
        panel = read.TerrainAdaptability(grades, None)
        return read.UnitDetailReading(None, None, None, None, None, terrain_adaptability=panel)

    found = judgment({(1, 1): 0}, {0: enemy()})
    (unit,) = surveyed(found, details={(1, 1): (page(3, 2), page(None, 1))}).units

    assert unit.detail.terrain_adaptability == stage.TerrainAdaptability(space=1, ground=3)
