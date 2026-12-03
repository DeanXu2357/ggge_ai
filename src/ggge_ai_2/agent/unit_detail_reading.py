from __future__ import annotations

from ggge_ai_2.belief.contract import (
    AbilityChip,
    AbilityHeader,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
    ChipKind,
    CombinationHeader,
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    ModifierEffects,
    ModifierEffectState,
    DamageType,
    FactionLabel,
    GridMark,
    ListHeader,
    ListSection,
    MechCondition,
    MechParameters,
    MechPropertyList,
    MechPropertyRow,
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
    WeaponSkillList,
)
from ggge_ai_2.interpreter.contract import (
    SeenAbilityChip,
    SeenAbilityList,
    SeenCombinationInfo,
    SeenMechCondition,
    SeenMechParameters,
    SeenMechPropertyList,
    SeenParameter,
    SeenPilotCondition,
    SeenPilotParameters,
    SeenRangeGrid,
    SeenTerrainAdaptability,
    SeenText,
    SeenUnitDetail,
    SeenUnitNames,
    SeenWeaponInfo,
    SeenWeaponSkillList,
)


def unit_detail_reading(seen: SeenUnitDetail) -> UnitDetailReading:
    return UnitDetailReading(
        total_power=seen.total_power,
        mech_condition=_mech_condition(seen.mech_condition),
        pilot_condition=_pilot_condition(seen.pilot_condition),
        mech_parameters=_mech_parameters(seen.mech_parameters),
        pilot_parameters=_pilot_parameters(seen.pilot_parameters),
        weapon_skill_list=_weapon_skill_list(seen.weapon_skill_list),
        weapon_info=_weapon_info(seen.weapon_info),
        ability_list=_ability_list(seen.ability_list),
        mech_property_list=_mech_property_list(seen.mech_property_list),
        mech_property_slot=seen.mech_property_slot,
        terrain_adaptability=_terrain_adaptability(seen.terrain_adaptability),
        faction_label=(
            None if seen.faction_label is None else FactionLabel(seen.faction_label.value)
        ),
        combination_info=_combination_info(seen.combination_info),
        unit_names=_unit_names(seen.unit_names),
    )


def _terrain_adaptability(seen: SeenTerrainAdaptability | None) -> TerrainAdaptability | None:
    if seen is None:
        return None
    return TerrainAdaptability(
        {Terrain(terrain.value): grade for terrain, grade in seen.grades.items()},
        None if seen.current is None else Terrain(seen.current.value),
    )


def _mech_condition(seen: SeenMechCondition | None) -> MechCondition | None:
    if seen is None:
        return None
    return MechCondition(seen.level, seen.hp, seen.en, seen.movement, seen.power)


def _pilot_condition(seen: SeenPilotCondition | None) -> PilotCondition | None:
    if seen is None:
        return None
    return PilotCondition(
        level=seen.level,
        sp=seen.sp,
        mp=seen.mp,
        mp_max=seen.mp_max,
        state=None if seen.state is None else PilotState(seen.state.value),
        damage=seen.damage,
        power=seen.power,
        support_attack=seen.support_attack,
        support_defense=seen.support_defense,
        chance_step=seen.chance_step,
    )


def _mech_parameters(seen: SeenMechParameters | None) -> MechParameters | None:
    if seen is None:
        return None
    return MechParameters(
        level=seen.level,
        hp=_parameter(seen.hp),
        en=_parameter(seen.en),
        movement=_parameter(seen.movement),
        attack=_parameter(seen.attack),
        defense=_parameter(seen.defense),
        mobility=_parameter(seen.mobility),
    )


def _pilot_parameters(seen: SeenPilotParameters | None) -> PilotParameters | None:
    if seen is None:
        return None
    return PilotParameters(
        level=seen.level,
        ranged=_parameter(seen.ranged),
        melee=_parameter(seen.melee),
        awaken=_parameter(seen.awaken),
        defense=_parameter(seen.defense),
        reaction=_parameter(seen.reaction),
        sp=_parameter(seen.sp),
    )


def _parameter(seen: SeenParameter | None) -> Parameter | None:
    if seen is None:
        return None
    return Parameter(seen.value, ParameterKind(seen.kind.value))


def _weapon_skill_list(seen: SeenWeaponSkillList | None) -> WeaponSkillList | None:
    if seen is None:
        return None
    return WeaponSkillList(
        headers=tuple(
            ListHeader(ListSection(header.section.value), header.top) for header in seen.headers
        ),
        weapons=tuple(
            WeaponCard(card.top, card.bottom, card.range, card.power, card.en)
            for card in seen.weapons
        ),
        skills=tuple(
            SkillCard(
                card.top,
                card.bottom,
                card.level,
                card.sp,
                _crop(card.name),
                _crop(card.description),
            )
            for card in seen.skills
        ),
        view=seen.view,
    )


def _crop(seen: SeenText) -> TextCrop:
    return TextCrop(seen.image, seen.none)


def _weapon_info(seen: SeenWeaponInfo | None) -> WeaponInfo | None:
    if seen is None:
        return None
    return WeaponInfo(
        level=seen.level,
        ex=seen.ex,
        categories=None
        if seen.categories is None
        else frozenset(WeaponCategory(kind.value) for kind in seen.categories),
        range=seen.range,
        power=seen.power,
        en=seen.en,
        hit=seen.hit,
        critical=seen.critical,
        ammo=seen.ammo,
        damage_types=None
        if seen.damage_types is None
        else frozenset(DamageType(kind.value) for kind in seen.damage_types),
        target=seen.target,
        grid=_grid(seen.grid),
        name=_crop(seen.name),
        effect=_crop(seen.effect),
        core=None if seen.core is None else _crop(seen.core),
        limit=None if seen.limit is None else _crop(seen.limit),
    )


def _grid(seen: SeenRangeGrid | None) -> RangeGrid | None:
    if seen is None:
        return None
    return RangeGrid(
        seen.size,
        {
            cell: frozenset(GridMark(mark.value) for mark in marks)
            for cell, marks in seen.cells.items()
        },
        seen.origin,
    )


def _ability_list(seen: SeenAbilityList | None) -> AbilityList | None:
    if seen is None:
        return None
    return AbilityList(
        headers=tuple(
            AbilityHeader(AbilitySection(header.section.value), header.top)
            for header in seen.headers
        ),
        none=tuple(AbilitySection(section.value) for section in seen.none),
        titles=tuple(
            AbilityTitle(title.top, title.bottom, title.level, title.group, _crop(title.name))
            for title in seen.titles
        ),
        panels=tuple(
            AbilityPanel(panel.top, panel.bottom, _chip(panel.chip), _crop(panel.lines))
            for panel in seen.panels
        ),
        icons=tuple(AbilityIcon(icon.top, icon.bottom, icon.image) for icon in seen.icons),
        view=seen.view,
    )


def _chip(seen: SeenAbilityChip | None) -> AbilityChip | None:
    if seen is None:
        return None
    return AbilityChip(None if seen.kind is None else ChipKind(seen.kind.value), _crop(seen.image))


def _mech_property_list(seen: SeenMechPropertyList | None) -> MechPropertyList | None:
    if seen is None:
        return None
    return MechPropertyList(
        rows=tuple(
            MechPropertyRow(row.top, row.bottom, row.icon, _crop(row.name), _crop(row.description))
            for row in seen.rows
        ),
        cut=seen.cut,
    )


def _combination_info(
    seen: SeenCombinationInfo | None,
) -> CombinationInfo | None:
    if seen is None:
        return None
    effects = seen.modifier_effects
    return CombinationInfo(
        headers=tuple(
            CombinationHeader(CombinationSection(header.section.value), header.top)
            for header in seen.headers
        ),
        tags=tuple(
            CombinationTag(tag.top, tag.column, _crop(tag.text), tag.applied_bonus)
            for tag in seen.tags
        ),
        series=tuple(
            CombinationSeries(item.top, item.column, _crop(item.logo)) for item in seen.series
        ),
        modifier_effects=None
        if effects is None
        else ModifierEffects(ModifierEffectState(effects.state.value), effects.image),
        view=seen.view,
        low_confidence=seen.low_confidence,
    )


def _unit_names(names: SeenUnitNames | None) -> UnitNames | None:
    return None if names is None else UnitNames(_crop(names.mech), _crop(names.pilot))
