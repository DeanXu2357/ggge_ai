from __future__ import annotations

from dataclasses import dataclass

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import BlocksNotShown, ReadingBlock, UnitDetailReading
from ggge_ai_2.unitdetailparser.shown import not_shown
from ggge_ai_2.unitdetailparser.summary import read_mech_condition, read_pilot_condition
from ggge_ai_2.unitdetailparser.tabs import (
    read_mech_parameters,
    read_pilot_parameters,
    read_total_power,
)


@dataclass(frozen=True)
class OpenCvUnitDetailParser:
    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        image = frame.image
        missing = not_shown(image, blocks)
        if missing:
            raise BlocksNotShown(missing)
        unmatched: list[str] = []
        return UnitDetailReading(
            total_power=(
                read_total_power(image, unmatched) if ReadingBlock.TOTAL_POWER in blocks else None
            ),
            mech_condition=(
                read_mech_condition(image, unmatched)
                if ReadingBlock.MECH_CONDITION in blocks
                else None
            ),
            pilot_condition=(
                read_pilot_condition(image, unmatched)
                if ReadingBlock.PILOT_CONDITION in blocks
                else None
            ),
            mech_parameters=(
                read_mech_parameters(image, unmatched)
                if ReadingBlock.MECH_PARAMETERS in blocks
                else None
            ),
            pilot_parameters=(
                read_pilot_parameters(image, unmatched)
                if ReadingBlock.PILOT_PARAMETERS in blocks
                else None
            ),
            unmatched=tuple(unmatched),
        )
