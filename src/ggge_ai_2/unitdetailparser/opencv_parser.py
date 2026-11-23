from __future__ import annotations

from dataclasses import dataclass

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailReading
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
        return UnitDetailReading(
            total_power=read_total_power(image) if ReadingBlock.TOTAL_POWER in blocks else None,
            mech_condition=(
                read_mech_condition(image) if ReadingBlock.MECH_CONDITION in blocks else None
            ),
            pilot_condition=(
                read_pilot_condition(image) if ReadingBlock.PILOT_CONDITION in blocks else None
            ),
            mech_parameters=(
                read_mech_parameters(image) if ReadingBlock.MECH_PARAMETERS in blocks else None
            ),
            pilot_parameters=(
                read_pilot_parameters(image) if ReadingBlock.PILOT_PARAMETERS in blocks else None
            ),
        )
