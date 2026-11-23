from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.interpreter.contract import AutoMode, Phase, Screen, Situation, UnitList
from ggge_ai_2.interpreter.elements.contract import ElementDetector
from ggge_ai_2.interpreter.seen_map import seen_map
from ggge_ai_2.interpreter.seen_unit_detail import (
    seen_mech_condition,
    seen_mech_parameters,
    seen_pilot_condition,
    seen_pilot_parameters,
)
from ggge_ai_2.mapparser.contract import MapParser, MapScope
from ggge_ai_2.screenmodel.contract import ScreenModel
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailParser


@dataclass(frozen=True)
class ElementFirstInterpreter:
    detectors: Sequence[ElementDetector]
    model: ScreenModel
    mapparser: MapParser
    unitdetailparser: UnitDetailParser

    # Warning: the candidates are not used until task I3 of roadmap section 8.14.
    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        elements = [found for detector in self.detectors for found in detector.detect(frame.image)]
        judgment = self.model.judge(elements)
        if judgment.screen is None:
            return None
        reading = (
            None
            if judgment.map is None
            else self.mapparser.parse(frame, MapScope(judgment.occlusion, judgment.map.chevrons))
        )
        detail = (
            None
            if not judgment.reading_blocks
            else self.unitdetailparser.parse(
                frame, frozenset(ReadingBlock(block.value) for block in judgment.reading_blocks)
            )
        )
        return Situation(
            frame.seq,
            Screen(judgment.screen.value),
            auto=None if judgment.auto is None else AutoMode(judgment.auto.value),
            phase=None if judgment.phase is None else Phase(judgment.phase.value),
            unit_list=None if judgment.unit_list is None else UnitList(judgment.unit_list.value),
            turn=judgment.turn,
            map=None if reading is None else seen_map(reading),
            total_power=None if detail is None else detail.total_power,
            mech_condition=None if detail is None else seen_mech_condition(detail.mech_condition),
            pilot_condition=(
                None if detail is None else seen_pilot_condition(detail.pilot_condition)
            ),
            mech_parameters=(
                None if detail is None else seen_mech_parameters(detail.mech_parameters)
            ),
            pilot_parameters=(
                None if detail is None else seen_pilot_parameters(detail.pilot_parameters)
            ),
        )
