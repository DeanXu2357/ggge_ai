from __future__ import annotations

from ggge_ai_2.interpreter.contract import (
    SeenAbilityChip,
    SeenAbilityIcon,
    SeenAbilityList,
    SeenAbilityPanel,
    SeenAbilitySection,
    SeenAbilityTitle,
    SeenChipKind,
    SeenCut,
    SeenEmptyMark,
    SeenCombinationInfo,
    SeenCombinationSection,
    SeenCombinationSeries,
    SeenCombinationTag,
    SeenDamageType,
    SeenFactionLabel,
    SeenGridMark,
    SeenListHeader,
    SeenListSection,
    SeenMechCondition,
    SeenMechParameters,
    SeenMechPropertyList,
    SeenMechPropertyRow,
    SeenModifierEffects,
    SeenModifierEffectState,
    SeenParameter,
    SeenParameterKind,
    SeenPilotCondition,
    SeenPilotParameters,
    SeenPilotState,
    SeenRangeGrid,
    SeenSectionSlice,
    SeenSkillCard,
    SeenTerrain,
    SeenTerrainAdaptability,
    SeenText,
    SeenUnitDetail,
    SeenUnitNames,
    SeenWeaponCard,
    SeenWeaponCategory,
    SeenWeaponInfo,
    SeenWeaponSkillList,
)
from ggge_ai_2.unitdetailparser.contract import (
    AbilityChip,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilityTitle,
    CombinationInfo,
    CombinationSeries,
    CombinationTag,
    EmptyMark,
    ListHeader,
    MechCondition,
    MechParameters,
    MechPropertyList,
    Parameter,
    PilotCondition,
    PilotParameters,
    RangeGrid,
    SkillCard,
    TerrainAdaptability,
    TextImage,
    UnitDetailReading,
    UnitNames,
    WeaponCard,
    WeaponInfoReading,
    WeaponSkillList,
)


def seen_unit_detail(reading: UnitDetailReading) -> SeenUnitDetail:
    return SeenUnitDetail(
        total_power=reading.total_power,
        mech_condition=_mech_condition(reading.mech_condition),
        pilot_condition=_pilot_condition(reading.pilot_condition),
        mech_parameters=_mech_parameters(reading.mech_parameters),
        pilot_parameters=_pilot_parameters(reading.pilot_parameters),
        weapon_skill_list=_weapon_skill_list(reading.weapon_skill_list),
        weapon_info=_weapon_info(reading.weapon_info),
        ability_list=_ability_list(reading.ability_list),
        mech_property_list=_mech_property_list(reading.mech_property_list),
        mech_property_slot=reading.mech_property_slot,
        terrain_adaptability=_terrain_adaptability(reading.terrain_adaptability),
        faction_label=(
            None if reading.faction_label is None else SeenFactionLabel(reading.faction_label.value)
        ),
        combination_info=_combination_info(reading.combination_info),
        unit_names=_unit_names(reading.unit_names),
    )


def _terrain_adaptability(
    reading: TerrainAdaptability | None,
) -> SeenTerrainAdaptability | None:
    if reading is None:
        return None
    return SeenTerrainAdaptability(
        {SeenTerrain(terrain.value): grade for terrain, grade in reading.grades.items()},
        None if reading.current is None else SeenTerrain(reading.current.value),
    )


def _mech_condition(condition: MechCondition | None) -> SeenMechCondition | None:
    if condition is None:
        return None
    return SeenMechCondition(
        condition.level, condition.hp, condition.en, condition.movement, condition.power
    )


def _pilot_condition(condition: PilotCondition | None) -> SeenPilotCondition | None:
    if condition is None:
        return None
    return SeenPilotCondition(
        level=condition.level,
        sp=condition.sp,
        mp=condition.mp,
        mp_max=condition.mp_max,
        state=None if condition.state is None else SeenPilotState(condition.state.value),
        damage=condition.damage,
        power=condition.power,
        support_attack=condition.support_attack,
        support_defense=condition.support_defense,
        chance_step=condition.chance_step,
    )


def _mech_parameters(parameters: MechParameters | None) -> SeenMechParameters | None:
    if parameters is None:
        return None
    return SeenMechParameters(
        level=parameters.level,
        hp=_seen(parameters.hp),
        en=_seen(parameters.en),
        movement=_seen(parameters.movement),
        attack=_seen(parameters.attack),
        defense=_seen(parameters.defense),
        mobility=_seen(parameters.mobility),
    )


def _pilot_parameters(parameters: PilotParameters | None) -> SeenPilotParameters | None:
    if parameters is None:
        return None
    return SeenPilotParameters(
        level=parameters.level,
        ranged=_seen(parameters.ranged),
        melee=_seen(parameters.melee),
        awaken=_seen(parameters.awaken),
        defense=_seen(parameters.defense),
        reaction=_seen(parameters.reaction),
        sp=_seen(parameters.sp),
    )


def _seen(parameter: Parameter | None) -> SeenParameter | None:
    if parameter is None:
        return None
    return SeenParameter(parameter.value, SeenParameterKind(parameter.kind.value))


def _weapon_skill_list(listing: WeaponSkillList | None) -> SeenWeaponSkillList | None:
    if listing is None:
        return None
    return SeenWeaponSkillList(
        items=tuple(_seen_item(item) for item in listing.items),
        view=listing.view,
    )


def _seen_item(
    item: ListHeader | WeaponCard | SkillCard | EmptyMark,
) -> SeenListHeader | SeenWeaponCard | SeenSkillCard | SeenEmptyMark:
    if isinstance(item, EmptyMark):
        return SeenEmptyMark(item.top, item.bottom)
    cut = None if item.cut is None else SeenCut(item.cut.value)
    if isinstance(item, ListHeader):
        section = None if item.section is None else SeenListSection(item.section.value)
        return SeenListHeader(section, item.top, cut)
    if isinstance(item, WeaponCard):
        return SeenWeaponCard(item.top, item.bottom, item.range, item.power, item.en, cut)
    return SeenSkillCard(
        item.top,
        item.bottom,
        item.level,
        item.sp,
        _text(item.name),
        _text(item.description),
        cut,
        item.locked,
    )


def _text(text: TextImage) -> SeenText:
    return SeenText(text.image, text.none)


def _weapon_info(info: WeaponInfoReading | None) -> SeenWeaponInfo | None:
    if info is None:
        return None
    return SeenWeaponInfo(
        level=info.level,
        ex=info.ex,
        categories=None
        if info.categories is None
        else frozenset(SeenWeaponCategory(kind.value) for kind in info.categories),
        range=info.range,
        power=info.power,
        en=info.en,
        hit=info.hit,
        critical=info.critical,
        ammo=info.ammo,
        damage_types=None
        if info.damage_types is None
        else frozenset(SeenDamageType(kind.value) for kind in info.damage_types),
        target=info.target,
        grid=_grid(info.grid),
        name=_text(info.name),
        effect=_text(info.effect),
        core=None if info.core is None else _text(info.core),
        limit=None if info.limit is None else _text(info.limit),
    )


def _grid(grid: RangeGrid | None) -> SeenRangeGrid | None:
    if grid is None:
        return None
    return SeenRangeGrid(
        grid.size,
        {
            cell: frozenset(SeenGridMark(mark.value) for mark in marks)
            for cell, marks in grid.cells.items()
        },
        grid.origin,
    )


def _ability_list(listing: AbilityList | None) -> SeenAbilityList | None:
    if listing is None:
        return None
    return SeenAbilityList(
        slices=tuple(
            SeenSectionSlice(
                None if s.section is None else SeenAbilitySection(s.section.value),
                s.header_top,
                tuple(_seen_ability_element(item) for item in s.items),
            )
            for s in listing.slices
        ),
        none=tuple(SeenAbilitySection(section.value) for section in listing.none),
        view=listing.view,
    )


def _seen_ability_element(
    element: AbilityTitle | AbilityPanel | AbilityIcon,
) -> SeenAbilityTitle | SeenAbilityPanel | SeenAbilityIcon:
    if isinstance(element, AbilityTitle):
        return SeenAbilityTitle(
            element.top, element.bottom, element.level, element.group, _text(element.name)
        )
    if isinstance(element, AbilityPanel):
        return SeenAbilityPanel(
            element.top,
            element.bottom,
            tuple(_chip(chip) for chip in element.chips),
            _text(element.lines),
        )
    return SeenAbilityIcon(element.top, element.bottom, element.image)


def _chip(chip: AbilityChip) -> SeenAbilityChip:
    return SeenAbilityChip(
        None if chip.kind is None else SeenChipKind(chip.kind.value), _text(chip.image)
    )


def _mech_property_list(listing: MechPropertyList | None) -> SeenMechPropertyList | None:
    if listing is None:
        return None
    return SeenMechPropertyList(
        rows=tuple(
            SeenMechPropertyRow(
                row.top, row.bottom, row.icon, _text(row.name), _text(row.description)
            )
            for row in listing.rows
        ),
        cut=listing.cut,
    )


def _combination_info(
    info: CombinationInfo | None,
) -> SeenCombinationInfo | None:
    if info is None:
        return None
    effects = info.modifier_effects
    return SeenCombinationInfo(
        slices=tuple(
            SeenSectionSlice(
                None if s.section is None else SeenCombinationSection(s.section.value),
                s.header_top,
                tuple(_seen_combination_item(item) for item in s.items),
            )
            for s in info.slices
        ),
        modifier_effects=None
        if effects is None
        else SeenModifierEffects(SeenModifierEffectState(effects.state.value), effects.image),
        view=info.view,
        low_confidence=info.low_confidence,
    )


def _seen_combination_item(
    item: CombinationTag | CombinationSeries,
) -> SeenCombinationTag | SeenCombinationSeries:
    if isinstance(item, CombinationTag):
        return SeenCombinationTag(item.top, item.column, _text(item.text), item.applied_bonus)
    return SeenCombinationSeries(item.top, item.column, _text(item.logo))


def _unit_names(names: UnitNames | None) -> SeenUnitNames | None:
    return None if names is None else SeenUnitNames(_text(names.mech), _text(names.pilot))
