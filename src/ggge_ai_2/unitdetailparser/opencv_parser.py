from __future__ import annotations

from dataclasses import dataclass

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.ability_list import read_ability_list
from ggge_ai_2.unitdetailparser.combination_info import read_combination_info
from ggge_ai_2.unitdetailparser.contract import BlocksNotShown, ReadingBlock, UnitDetailReading
from ggge_ai_2.unitdetailparser.mech_property import (
    read_mech_property_list,
    read_mech_property_slot,
)
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.summary import (
    read_mech_condition,
    read_pilot_condition,
    read_unit_names,
)
from ggge_ai_2.unitdetailparser.tabs import (
    read_mech_parameters,
    read_pilot_parameters,
    read_total_power,
)
from ggge_ai_2.unitdetailparser.terrain import read_faction_label, read_terrain_adaptability
from ggge_ai_2.unitdetailparser.weapon_info import read_weapon_info
from ggge_ai_2.unitdetailparser.weapon_list import read_weapon_skill_list


@dataclass(frozen=True)
class OpenCvUnitDetailParser:
    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        image = frame.image
        shifts, missing = block_shifts(image, blocks)
        if missing:
            raise BlocksNotShown(missing)
        unmatched: list[str] = []
        return UnitDetailReading(
            total_power=(
                read_total_power(image, unmatched, shifts[ReadingBlock.TOTAL_POWER])
                if ReadingBlock.TOTAL_POWER in blocks
                else None
            ),
            mech_condition=(
                read_mech_condition(image, unmatched, shifts[ReadingBlock.MECH_CONDITION])
                if ReadingBlock.MECH_CONDITION in blocks
                else None
            ),
            pilot_condition=(
                read_pilot_condition(image, unmatched, shifts[ReadingBlock.PILOT_CONDITION])
                if ReadingBlock.PILOT_CONDITION in blocks
                else None
            ),
            mech_parameters=(
                read_mech_parameters(image, unmatched, shifts[ReadingBlock.MECH_PARAMETERS])
                if ReadingBlock.MECH_PARAMETERS in blocks
                else None
            ),
            pilot_parameters=(
                read_pilot_parameters(image, unmatched, shifts[ReadingBlock.PILOT_PARAMETERS])
                if ReadingBlock.PILOT_PARAMETERS in blocks
                else None
            ),
            weapon_skill_list=(
                read_weapon_skill_list(image, unmatched, shifts[ReadingBlock.WEAPON_SKILL_LIST])
                if ReadingBlock.WEAPON_SKILL_LIST in blocks
                else None
            ),
            weapon_info=(
                read_weapon_info(image, unmatched, shifts[ReadingBlock.WEAPON_INFO])
                if ReadingBlock.WEAPON_INFO in blocks
                else None
            ),
            ability_list=(
                read_ability_list(image, unmatched, shifts[ReadingBlock.ABILITY_LIST])
                if ReadingBlock.ABILITY_LIST in blocks
                else None
            ),
            mech_property_list=(
                read_mech_property_list(image, shifts[ReadingBlock.MECH_PROPERTY_LIST])
                if ReadingBlock.MECH_PROPERTY_LIST in blocks
                else None
            ),
            mech_property_slot=(
                read_mech_property_slot(image, shifts[ReadingBlock.MECH_PROPERTY_SLOT])
                if ReadingBlock.MECH_PROPERTY_SLOT in blocks
                else None
            ),
            terrain_adaptability=(
                read_terrain_adaptability(
                    image, unmatched, shifts[ReadingBlock.TERRAIN_ADAPTABILITY]
                )
                if ReadingBlock.TERRAIN_ADAPTABILITY in blocks
                else None
            ),
            faction_label=(
                read_faction_label(image, unmatched, shifts[ReadingBlock.FACTION_LABEL])
                if ReadingBlock.FACTION_LABEL in blocks
                else None
            ),
            combination_info=(
                read_combination_info(image, shifts[ReadingBlock.COMBINATION_INFO])
                if ReadingBlock.COMBINATION_INFO in blocks
                else None
            ),
            unit_names=(
                read_unit_names(image, shifts[ReadingBlock.UNIT_NAMES])
                if ReadingBlock.UNIT_NAMES in blocks
                else None
            ),
            unmatched=tuple(unmatched),
        )
