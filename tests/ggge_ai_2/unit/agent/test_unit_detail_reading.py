import numpy as np

from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief import contract as belief
from ggge_ai_2.interpreter.contract import SeenGridMark
from ggge_ai_2.interpreter.seen_unit_detail import seen_unit_detail
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.unitdetailparser import contract as parsed


def test_a_unit_detail_reading_comes_back_whole_from_the_interpreter() -> None:
    reading = parsed.UnitDetailReading(
        total_power=91016,
        mech_condition=parsed.MechCondition(None, 20000, 271, 5, 40000),
        pilot_condition=parsed.PilotCondition(
            None, 80, 0, 12, parsed.PilotState.STRONG, 0, 30000, 2, 1, 3
        ),
        mech_parameters=parsed.MechParameters(
            10,
            parsed.Parameter(21000, parsed.ParameterKind.RAISED_TOTAL),
            parsed.Parameter(271, parsed.ParameterKind.TOTAL),
            None,
            parsed.Parameter(775, parsed.ParameterKind.BONUS),
            None,
            None,
        ),
        pilot_parameters=parsed.PilotParameters(
            9, None, None, None, None, None, parsed.Parameter(80, parsed.ParameterKind.TOTAL)
        ),
    )
    expected = belief.UnitDetailReading(
        total_power=91016,
        mech_condition=belief.MechCondition(None, 20000, 271, 5, 40000),
        pilot_condition=belief.PilotCondition(
            None, 80, 0, 12, belief.PilotState.STRONG, 0, 30000, 2, 1, 3
        ),
        mech_parameters=belief.MechParameters(
            10,
            belief.Parameter(21000, belief.ParameterKind.RAISED_TOTAL),
            belief.Parameter(271, belief.ParameterKind.TOTAL),
            None,
            belief.Parameter(775, belief.ParameterKind.BONUS),
            None,
            None,
        ),
        pilot_parameters=belief.PilotParameters(
            9, None, None, None, None, None, belief.Parameter(80, belief.ParameterKind.TOTAL)
        ),
    )

    assert unit_detail_reading(seen_unit_detail(reading)) == expected


def _empty_reading(**blocks: object) -> parsed.UnitDetailReading:
    return parsed.UnitDetailReading(None, None, None, None, None, **blocks)  # type: ignore[arg-type]


def test_the_weapon_skill_list_comes_back_whole_and_keeps_its_images() -> None:
    name, text, view = np.zeros((30, 80, 3)), np.zeros((60, 900, 3)), np.zeros((688, 1180))
    listing = parsed.WeaponSkillList(
        slices=parsed.slice_by_headers(
            ((parsed.ListSection.PILOT_SKILLS, 622),),
            (
                parsed.WeaponCard(293, 518, "MAP", 4200, 54),
                parsed.SkillCard(672, 890, 1, 5, parsed.TextImage(name), parsed.TextImage(text)),
            ),
            lambda card: card.top,
        ),
        view=view,
    )

    read = unit_detail_reading(seen_unit_detail(_empty_reading(weapon_skill_list=listing)))

    assert read.weapon_skill_list is not None
    assert read.weapon_skill_list.headers == (
        belief.ListHeader(belief.ListSection.PILOT_SKILLS, 622),
    )
    assert read.weapon_skill_list.weapons == (belief.WeaponCard(293, 518, "MAP", 4200, 54),)
    (skill,) = read.weapon_skill_list.skills
    assert (skill.top, skill.bottom, skill.level, skill.sp) == (672, 890, 1, 5)
    assert skill.name.image is name and skill.description.image is text
    assert read.weapon_skill_list.view is view


def test_the_weapon_info_comes_back_whole_and_keeps_its_images() -> None:
    crops = [np.zeros((30, 100, 3)) for _ in range(4)]
    info = parsed.WeaponInfoReading(
        level=5,
        ex=True,
        categories=frozenset({parsed.WeaponCategory.RANGED, parsed.WeaponCategory.AWAKEN}),
        range="1-4",
        power=7200,
        en=50,
        hit=100,
        critical=0,
        ammo=None,
        damage_types=frozenset({parsed.DamageType.BEAM, parsed.DamageType.SPECIAL}),
        target="敵方",
        grid=parsed.RangeGrid(
            11, {(5, 5): frozenset({parsed.GridMark.USE, parsed.GridMark.RANGE})}, (5, 5)
        ),
        name=parsed.TextImage(crops[0]),
        effect=parsed.TextImage(crops[1]),
        core=None,
        limit=parsed.TextImage(crops[3]),
    )

    read = unit_detail_reading(seen_unit_detail(_empty_reading(weapon_info=info)))

    assert read.weapon_info is not None
    got = read.weapon_info
    assert (got.level, got.ex, got.range, got.power, got.en, got.hit, got.critical) == (
        5,
        True,
        "1-4",
        7200,
        50,
        100,
        0,
    )
    assert (got.ammo, got.target, got.core) == (None, "敵方", None)
    assert got.categories == frozenset({belief.WeaponCategory.RANGED, belief.WeaponCategory.AWAKEN})
    assert got.damage_types == frozenset({belief.DamageType.BEAM, belief.DamageType.SPECIAL})
    assert got.grid == belief.RangeGrid(
        11, {(5, 5): frozenset({belief.GridMark.USE, belief.GridMark.RANGE})}, (5, 5)
    )
    assert got.name.image is crops[0] and got.effect.image is crops[1]
    assert got.limit is not None and got.limit.image is crops[3]


def test_every_layer_has_every_grid_mark() -> None:
    values = {mark.value for mark in parsed.GridMark}

    assert {mark.value for mark in SeenGridMark} == values
    assert {mark.value for mark in belief.GridMark} == values
    assert {mark.value for mark in stage.GridMark} == values


def test_the_ability_list_comes_back_whole_and_keeps_its_images() -> None:
    name, lines, chip, icon, view = (np.zeros((30, 80, 3)) for _ in range(5))
    listing = parsed.AbilityList(
        slices=parsed.slice_by_headers(
            ((parsed.AbilitySection.MECH_ABILITIES, 243),),
            (
                parsed.AbilityTitle(293, 349, 3, False, parsed.TextImage(name)),
                parsed.AbilityPanel(
                    366,
                    520,
                    parsed.AbilityChip(parsed.ChipKind.TAG, parsed.TextImage(chip)),
                    parsed.TextImage(lines),
                ),
                parsed.AbilityIcon(305, 405, icon),
            ),
            lambda element: element.top,
        ),
        none=(parsed.AbilitySection.OPTIONAL_PARTS,),
        view=view,
    )

    read = unit_detail_reading(seen_unit_detail(_empty_reading(ability_list=listing)))

    got = read.ability_list
    assert got is not None
    assert got.headers == (belief.AbilityHeader(belief.AbilitySection.MECH_ABILITIES, 243),)
    assert got.none == (belief.AbilitySection.OPTIONAL_PARTS,)
    (title,) = got.titles
    assert (title.top, title.bottom, title.level, title.group) == (293, 349, 3, False)
    assert title.name.image is name
    (panel,) = got.panels
    assert panel.chip is not None and panel.chip.kind is belief.ChipKind.TAG
    assert panel.chip.image.image is chip and panel.lines.image is lines
    (tile,) = got.icons
    assert (tile.top, tile.bottom) == (305, 405) and tile.image is icon
    assert got.view is view


def test_the_mech_property_list_and_the_slot_come_back_whole() -> None:
    icon, name, text = (np.zeros((30, 80, 3)) for _ in range(3))
    listing = parsed.MechPropertyList(
        rows=(
            parsed.MechPropertyRow(160, 383, icon, parsed.TextImage(name), parsed.TextImage(text)),
        ),
        cut=True,
    )

    read = unit_detail_reading(
        seen_unit_detail(_empty_reading(mech_property_list=listing, mech_property_slot=True))
    )

    assert read.mech_property_slot is True
    assert read.mech_property_list is not None and read.mech_property_list.cut is True
    (row,) = read.mech_property_list.rows
    assert (row.top, row.bottom) == (160, 383) and row.icon is icon
    assert row.name.image is name and row.description.image is text


def test_the_terrain_adaptability_and_the_faction_label_come_back_whole() -> None:
    grades = {
        terrain: grade for terrain, grade in zip(parsed.Terrain, (3, 2, 1, None, 3), strict=True)
    }
    panel = parsed.TerrainAdaptability(grades, parsed.Terrain.SPACE)

    read = unit_detail_reading(
        seen_unit_detail(
            _empty_reading(terrain_adaptability=panel, faction_label=parsed.FactionLabel.ENEMY)
        )
    )

    assert read.faction_label is belief.FactionLabel.ENEMY
    assert read.terrain_adaptability == belief.TerrainAdaptability(
        {belief.Terrain(terrain.value): grade for terrain, grade in grades.items()},
        belief.Terrain.SPACE,
    )


def test_the_combination_info_comes_back_whole_and_keeps_its_images() -> None:
    images = [np.full((2, 2, 3), value, np.uint8) for value in range(3)]
    view = np.zeros((4, 4), np.uint8)
    info = parsed.CombinationInfo(
        slices=parsed.slice_by_headers(
            tuple((section, top) for top, section in enumerate(parsed.CombinationSection)),
            (
                *(
                    parsed.CombinationTag(10, column, parsed.TextImage(images[0]), mark)
                    for column, mark in enumerate((True, False, None))
                ),
                parsed.CombinationSeries(20, 1, parsed.TextImage(images[1])),
            ),
            lambda item: item.top,
        ),
        modifier_effects=parsed.ModifierEffects(parsed.ModifierEffectState.PRESENT, images[2]),
        view=view,
    )

    read = unit_detail_reading(seen_unit_detail(_empty_reading(combination_info=info)))

    found = read.combination_info
    assert found is not None
    assert [(header.section.value, header.top) for header in found.headers] == [
        (section.value, top) for top, section in enumerate(parsed.CombinationSection)
    ]
    assert [(tag.top, tag.column, tag.applied_bonus) for tag in found.tags] == [
        (10, 0, True),
        (10, 1, False),
        (10, 2, None),
    ]
    assert all(tag.text.image is images[0] for tag in found.tags)
    ((top, column, logo),) = [(item.top, item.column, item.logo) for item in found.series]
    assert (top, column) == (20, 1) and logo.image is images[1]
    assert found.modifier_effects is not None
    assert found.modifier_effects.state.value == "present"
    assert found.modifier_effects.image is images[2]
    assert found.view is view


def test_the_unit_names_come_back_whole_and_keep_their_images() -> None:
    mech, pilot = (np.zeros((47, 785, 3), np.uint8) for _ in range(2))
    names = parsed.UnitNames(parsed.TextImage(mech), parsed.TextImage(pilot))

    read = unit_detail_reading(seen_unit_detail(_empty_reading(unit_names=names)))

    assert read.unit_names is not None
    assert read.unit_names.mech.image is mech and read.unit_names.pilot.image is pilot
