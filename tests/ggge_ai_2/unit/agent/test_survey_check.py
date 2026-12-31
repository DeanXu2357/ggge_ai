from __future__ import annotations

from dataclasses import replace

import pytest

from ggge_ai_2.agent.survey_check import Missing, missing_data, tag_spellings
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.planner.unit_gaps import Gap, Part
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    ChipKind,
    Faction,
    MechCondition,
    MechParameters,
    ModifierEffectState,
    Parameter,
    PilotCondition,
    PilotParameters,
    SortieUnit,
    StageAbility,
    StageAbilityEntry,
    StageChip,
    StageCombination,
    StageModifierEffects,
    StageNames,
    StageSeries,
    StageSkill,
    StageTag,
    StageTextItem,
    StageWeapon,
    Terrain,
    TerrainSource,
    UnitDetail,
    UnitRole,
)

NUMBER = Parameter(100, 0)
WEAPON = StageWeapon(
    name=("光束步槍",),
    level=None,
    ex=False,
    categories=frozenset(),
    range="1-3",
    power=2000,
    en=10,
    hit=100,
    critical=5,
    ammo=None,
    damage_types=frozenset(),
    target=None,
    grid=None,
    effect=("無",),
    # An empty text is a section that the page does not show.
    core=(),
    limit=(),
    crops={},
)
ABILITY = StageAbility(
    ("新人類",),
    3,
    False,
    (StageAbilityEntry((StageChip(ChipKind.TAG, "TAG", "主角"),), ("命中率+10%",)),),
    {},
)
COMBINATION = StageCombination(
    StageModifierEffects(ModifierEffectState.NONE, {}),
    (StageTag(("試作機",), True, {}),),
    (StageTag(("軍人",), False, {}),),
    (StageSeries(("ガンダム",), "機動戰士鋼彈", {}),),
    (StageSeries(("ガンダム",), "機動戰士鋼彈", {}),),
)
DETAIL = UnitDetail(
    total_power=1,
    mech_condition=MechCondition(None, 1, 1, 1, 1),
    pilot_condition=PilotCondition(None, 1, 0, 12, None, None, 1, 0, 0, 1),
    mech_parameters=MechParameters(None, *[NUMBER] * 6),
    pilot_parameters=PilotParameters(None, *[NUMBER] * 6),
    weapons=(WEAPON,),
    mech_skills=(StageSkill(("變形",), None, None, ("變形",), {}),),
    pilot_skills=(),
    mech_abilities=(ABILITY,),
    pilot_abilities=(),
    optional_parts=(StageTextItem(("推進器",), ("移動力+1",), {}),),
    mech_properties=(),
    combination=COMBINATION,
    names=StageNames(("鋼彈",), ("阿姆羅・雷",), {}),
)
OURS = SortieUnit(
    WorldCell((4, 2)), (1, 1), Faction.ALLY, "我軍", UnitRole.ATTACK, None, None, DETAIL
)
BOX = CellTerrain(frozenset({Terrain.SPACE}), TerrainSource.BOX)


def check(detail: UnitDetail) -> list[tuple[tuple[int, int] | None, str]]:
    found = missing_data({WorldCell((1, 1)): detail}, (), {}, {WorldCell((0, 0)): BOX}, 1, 1, {})
    return [(item.unit, item.field) for item in found]


def with_combination(**change: object) -> UnitDetail:
    return replace(DETAIL, combination=replace(COMBINATION, **change))  # type: ignore[arg-type]


def test_whole_data_with_a_section_that_the_page_does_not_show_misses_nothing() -> None:
    assert check(DETAIL) == []


@pytest.mark.parametrize(
    ("detail", "field"),
    [
        (replace(DETAIL, weapons=(replace(WEAPON, effect=None),)), "weapons[0].effect"),
        (
            replace(DETAIL, mech_skills=(StageSkill(("變形",), None, None, None, {}),)),
            "mech_skills[0].description",
        ),
        (
            replace(DETAIL, mech_abilities=(replace(ABILITY, name=None),)),
            "mech_abilities[0].name",
        ),
        (
            replace(
                DETAIL,
                mech_abilities=(replace(ABILITY, entries=(StageAbilityEntry((), None),)),),
            ),
            "mech_abilities[0].entries[0].lines",
        ),
        (
            replace(
                DETAIL,
                mech_abilities=(
                    replace(
                        ABILITY,
                        entries=(StageAbilityEntry((StageChip(None, "TAG", None),), ("a",)),),
                    ),
                ),
            ),
            "mech_abilities[0].entries[0].chips[0].text",
        ),
        (
            replace(DETAIL, optional_parts=(StageTextItem(("推進器",), None, {}),)),
            "optional_parts[0].description",
        ),
        (replace(DETAIL, names=StageNames(None, ("阿姆羅・雷",), {})), "names.mech"),
        (with_combination(mech_tags=(StageTag(None, True, {}),)), "mech_tags[0].text"),
        (
            with_combination(pilot_tags=(StageTag(("軍人",), None, {}),)),
            "pilot_tags[0].applied_bonus",
        ),
        (
            with_combination(mech_series=(StageSeries(("ガンダム",), None, {}),)),
            "mech_series[0].chinese",
        ),
        (with_combination(pilot_series=(StageSeries(None, None, {}),)), "pilot_series[0].logo"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_an_unread_text_or_mark_is_missing(detail: UnitDetail, field: str) -> None:
    assert ((1, 1), field) in check(detail)


def test_an_unread_hit_value_does_not_hide_an_unread_text_of_the_weapon() -> None:
    weapon = replace(WEAPON, hit=None, effect=None)

    assert check(replace(DETAIL, weapons=(weapon,))) == [((1, 1), "weapons[0].effect")]


def test_a_weapon_without_its_info_page_has_no_text_to_read() -> None:
    """The visit reports the info page that it did not read."""
    weapon = replace(WEAPON, ex=None, name=None, effect=None, core=None, limit=None)

    assert check(replace(DETAIL, weapons=(weapon,))) == []


def test_a_gap_of_the_screen_keeps_its_reason_and_its_frame() -> None:
    gap = Gap(Part.ABILITIES, "abilities", "the list end does not show", 41)

    found = missing_data({}, (), {WorldCell((1, 1)): (gap,)}, {WorldCell((0, 0)): BOX}, 1, 1, {})

    assert found == (Missing(WorldCell((1, 1)), "abilities", "the list end does not show", 41),)


def test_an_unread_list_is_missing_one_time() -> None:
    """The visit reports an unread list, so the text check does not report it again."""
    detail = replace(DETAIL, weapons=None, combination=None, names=None)

    assert check(detail) == []


def test_each_cell_without_a_terrain_is_missing() -> None:
    found = missing_data(
        {}, (), {}, {WorldCell((0, 0)): BOX}, 2, 1, {WorldCell((1, 0)): "no terrain box"}
    )

    assert found == (Missing(None, "terrain (1, 0)", "no terrain box", None),)


def test_our_units_are_checked_as_the_other_units() -> None:
    names = StageNames(("鋼彈",), None, {})
    ours = replace(OURS, detail=replace(DETAIL, names=names))

    found = missing_data({}, (ours,), {}, {WorldCell((0, 0)): BOX}, 1, 1, {})

    assert [(item.unit, item.field) for item in found] == [((4, 2), "names.pilot")]


@pytest.mark.parametrize("label", [None, "敵軍"])
def test_a_controlled_unit_that_is_not_classified_is_missing_its_faction(
    label: str | None,
) -> None:
    ours = replace(OURS, faction=None, label=label)

    (found,) = missing_data({}, (ours,), {}, {WorldCell((0, 0)): BOX}, 1, 1, {})

    assert (found.unit, found.field) == ((4, 2), "faction")
    assert str(label) in found.reason


def test_similar_spellings_of_tags_are_listed_together() -> None:
    def tagged(*texts: str) -> UnitDetail:
        return with_combination(mech_tags=tuple(StageTag((text,), False, {}) for text in texts))

    found = tag_spellings(
        [tagged("宇宙世紀系列", "試作機"), tagged("宇宙世記系列", "量產機"), tagged("軍人")]
    )

    assert found == (("宇宙世紀系列", "宇宙世記系列"),)


def test_short_tags_that_differ_in_one_character_are_not_similar() -> None:
    """'試作機' and '量產機' are two tags, and so are '主角' and '配角'."""
    details = [
        with_combination(
            mech_tags=tuple(StageTag((text,), False, {}) for text in ("主角", "配角", "白色"))
        )
    ]

    assert tag_spellings(details) == ()
