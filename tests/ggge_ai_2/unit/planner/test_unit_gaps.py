from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    DamageType,
    FactionLabel,
    MechCondition,
    MechParameters,
    ModifierEffects,
    ModifierEffectState,
    Parameter,
    ParameterKind,
    PilotCondition,
    PilotParameters,
    PilotState,
    RangeGrid,
    SkillCard,
    Terrain,
    TerrainAdaptability,
    TextCrop,
    UnitDetailReading,
    UnitNames,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
)
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.unit_gaps import Part, SurveyedUnit, unit_gaps
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon

CROP = TextCrop(np.zeros((30, 300, 3), np.uint8))
TOTAL = Parameter(100, ParameterKind.TOTAL)
MECH = MechCondition(None, 20000, 271, 5, 40000)
PILOT = PilotCondition(None, 15, 0, 12, PilotState.NORMAL, 0, 30000, 0, 0, 1)
SUMMARY = UnitDetailReading(
    None,
    MECH,
    PILOT,
    None,
    None,
    terrain_adaptability=TerrainAdaptability({terrain: 3 for terrain in Terrain}, Terrain.SPACE),
    faction_label=FactionLabel.ENEMY,
    unit_names=UnitNames(CROP, CROP),
)
TAB = UnitDetailReading(
    91016,
    None,
    None,
    MechParameters(None, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
    PilotParameters(None, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL, TOTAL),
)
INFO = WeaponInfo(
    level=None,
    ex=False,
    categories=frozenset({WeaponCategory.RANGED}),
    range="1-3",
    power=2000,
    en=10,
    hit=100,
    critical=5,
    ammo=None,
    damage_types=frozenset({DamageType.BEAM}),
    target=None,
    grid=None,
    name=CROP,
    effect=CROP,
    core=None,
    limit=None,
)
MAP_INFO = replace(INFO, range="MAP", ammo=1, target="敵方", grid=RangeGrid(3, {}, (1, 1)))


def weapon(info: WeaponInfo | None) -> SurveyedWeapon:
    card = WeaponCard(0, 100, "1-3", 2000, 10)
    return SurveyedWeapon(0, card, info)


def unit(
    summary: UnitDetailReading | None = SUMMARY,
    tab: UnitDetailReading | None = TAB,
    weapons: tuple[SurveyedWeapon, ...] = (weapon(INFO), weapon(MAP_INFO)),
) -> SurveyedUnit:
    no_effect = ModifierEffects(ModifierEffectState.NONE, CROP.image)
    mech_skill = SurveyedSkill(0, SkillCard(0, 100, None, None, CROP, CROP))
    return SurveyedUnit(
        # The parameter rows blink, so a whole unit has its tab read on two frames.
        details=tuple(page for page in (summary, tab, tab) if page is not None),
        weapons=SurveyedList(weapons, (mech_skill,), ()),
        abilities=SurveyedAbilities((), (), ()),
        combination=SurveyedCombination(no_effect, (), (), (), ()),
        properties=(),
        reasons={},
        frame_seq=40,
    )


def found(surveyed: SurveyedUnit) -> list[tuple[Part, str]]:
    return [(gap.part, gap.field) for gap in unit_gaps(surveyed)]


def test_a_whole_enemy_without_levels_has_no_gap() -> None:
    assert found(unit()) == []


def test_a_gap_holds_its_reason_and_the_last_frame_of_the_visit() -> None:
    surveyed = replace(
        unit(), combination=None, reasons={Part.COMBINATION: "no header of mech_tags"}
    )

    (gap,) = unit_gaps(surveyed)

    assert (gap.part, gap.field) == (Part.COMBINATION, "combination")
    assert gap.reason == "no header of mech_tags"
    assert gap.frame_seq == 40


@pytest.mark.parametrize(
    ("summary", "gap"),
    [
        (replace(SUMMARY, mech_condition=replace(MECH, hp=None)), "mech_condition.hp"),
        (replace(SUMMARY, pilot_condition=replace(PILOT, sp=None)), "pilot_condition.sp"),
        (replace(SUMMARY, unit_names=None), "unit_names"),
        (replace(SUMMARY, faction_label=None), "faction_label"),
        (
            replace(SUMMARY, terrain_adaptability=TerrainAdaptability({Terrain.SPACE: 3}, None)),
            "terrain_adaptability.atmospheric",
        ),
        (
            replace(
                SUMMARY,
                terrain_adaptability=TerrainAdaptability({terrain: 3 for terrain in Terrain}, None),
            ),
            "terrain_adaptability.current",
        ),
    ],
)
def test_an_unread_value_of_the_summary_is_a_gap(summary: UnitDetailReading, gap: str) -> None:
    assert (Part.SUMMARY, gap) in found(unit(summary=summary))


def test_an_unread_damage_bonus_is_no_gap_because_the_engine_does_not_need_it() -> None:
    summary = replace(SUMMARY, pilot_condition=replace(PILOT, damage=None))

    assert found(unit(summary=summary)) == []


def test_a_value_that_another_summary_frame_read_is_no_gap() -> None:
    first = replace(SUMMARY, mech_condition=replace(MECH, hp=None))
    surveyed = replace(unit(), details=(first, SUMMARY, TAB, TAB))

    assert found(surveyed) == []


def test_a_raised_total_without_its_bonus_is_a_gap() -> None:
    assert TAB.mech_parameters is not None
    raised = replace(TAB.mech_parameters, attack=Parameter(12725, ParameterKind.RAISED_TOTAL))

    assert found(unit(tab=replace(TAB, mech_parameters=raised))) == [
        (Part.PARAMETERS, "mech_parameters.attack")
    ]


def test_a_blinking_value_read_on_one_frame_is_a_gap_without_agreement() -> None:
    surveyed = replace(unit(), details=(SUMMARY, TAB))

    gaps = unit_gaps(surveyed)

    assert len(gaps) == 12
    assert {gap.reason for gap in gaps} == {"the blinking value has no agreement"}


def test_a_blinking_value_that_most_frames_agree_on_is_no_gap() -> None:
    assert TAB.mech_parameters is not None
    misread = replace(
        TAB, mech_parameters=replace(TAB.mech_parameters, attack=Parameter(8, ParameterKind.TOTAL))
    )
    surveyed = replace(unit(), details=(SUMMARY, TAB, misread, TAB))

    assert found(surveyed) == []


def test_a_unit_without_any_page_has_a_gap_in_each_part_of_the_numbers() -> None:
    parts = {part for part, _ in found(unit(summary=None, tab=None))}

    assert parts == {Part.SUMMARY, Part.PARAMETERS}


@pytest.mark.parametrize(
    ("info", "gap"),
    [
        (None, "weapons[0].info"),
        (replace(INFO, power=None), "weapons[0].power"),
        (replace(INFO, categories=None), "weapons[0].categories"),
        (replace(MAP_INFO, ammo=None), "weapons[0].ammo"),
        (replace(MAP_INFO, grid=None), "weapons[0].grid"),
        (replace(MAP_INFO, target=None), "weapons[0].target"),
    ],
)
def test_an_unread_value_of_a_weapon_is_a_gap(info: WeaponInfo | None, gap: str) -> None:
    assert found(unit(weapons=(weapon(info),))) == [(Part.WEAPONS, gap)]


def test_an_unread_sp_cost_of_a_pilot_skill_is_no_gap() -> None:
    skill = SurveyedSkill(0, SkillCard(0, 100, 1, None, CROP, CROP))
    surveyed = replace(unit(), weapons=SurveyedList((), (), (skill,)))

    assert found(surveyed) == []


def test_present_modifier_effects_are_a_gap_until_their_page_has_a_reader() -> None:
    surveyed = unit()
    assert surveyed.combination is not None
    present = ModifierEffects(ModifierEffectState.PRESENT, CROP.image)
    surveyed = replace(
        surveyed, combination=replace(surveyed.combination, modifier_effects=present)
    )

    (gap,) = unit_gaps(surveyed)

    assert gap.field == "combination.modifier_effects"
    assert not gap.can_read_again
