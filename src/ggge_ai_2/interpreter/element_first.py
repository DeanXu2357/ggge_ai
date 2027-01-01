from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.interpreter.contract import (
    AutoMode,
    Phase,
    Screen,
    SeenUiElement,
    Situation,
    TransitionFrame,
    UnitList,
)
from ggge_ai_2.interpreter.elements.contract import ElementDetector
from ggge_ai_2.interpreter.elements.notice import NoticeButton, notice_body
from ggge_ai_2.interpreter.seen_map import seen_map
from ggge_ai_2.interpreter.seen_options import seen_options
from ggge_ai_2.interpreter.seen_unit_detail import seen_unit_detail
from ggge_ai_2.mapparser.contract import MapParser, MapScope
from ggge_ai_2.screenmodel.contract import ModelElement, ModelScreen, ScreenModel, SeenElement
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.textreader.contract import TextKind, TextReader
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailParser

log = logging.getLogger(__name__)

NOTICE_BUTTON_ELEMENTS = frozenset(
    {
        ModelElement.NOTICE_LEFT_BUTTON,
        ModelElement.NOTICE_RIGHT_BUTTON,
        ModelElement.NOTICE_CENTER_BUTTON,
    }
)
RETURN_NOTICE_LABELS = frozenset({NoticeButton.RETURN_TO_TITLE.value, NoticeButton.GO_HOME.value})


@dataclass(frozen=True)
class ElementFirstInterpreter:
    detectors: Sequence[ElementDetector]
    model: ScreenModel
    mapparser: MapParser
    unitdetailparser: UnitDetailParser
    text_reader: TextReader | None = None

    # Warning: the candidates are not used until task I3 of roadmap section 8.14.
    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        elements = [found for detector in self.detectors for found in detector.detect(frame.image)]
        judgment = self.model.judge(elements)
        if judgment.transition or judgment.auto_unread:
            raise TransitionFrame(frame.seq)
        if judgment.screen is None:
            return None
        self._log_single_button_notice(frame, judgment.screen, elements)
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
            unit_detail=None if detail is None else seen_unit_detail(detail),
            options=seen_options(elements),
            page_button_locked=any(
                found.element is ModelElement.PAGE_BUTTON_LOCK for found in elements
            ),
            elements=tuple(
                SeenUiElement(found.element.value, found.content, found.box) for found in elements
            ),
        )

    def _log_single_button_notice(
        self, frame: Frame, screen: ModelScreen, elements: Sequence[SeenElement]
    ) -> None:
        if self.text_reader is None:
            return
        frame_box = next(
            (found.box for found in elements if found.element is ModelElement.NOTICE_FRAME), None
        )
        buttons = [found for found in elements if found.element in NOTICE_BUTTON_ELEMENTS]
        if frame_box is None or len(buttons) != 1 or buttons[0].content not in RETURN_NOTICE_LABELS:
            return
        crop = notice_body(frame.image, frame_box)
        if crop.size == 0:
            log.warning(
                "notice message unread",
                extra={"screen": screen.value, "frame_seq": frame.seq},
            )
            return
        lines = self.text_reader.read(crop, TextKind.TEXT)
        if lines is None:
            log.warning(
                "notice message unread",
                extra={"screen": screen.value, "frame_seq": frame.seq},
            )
            return
        log.info(
            "notice message",
            extra={"screen": screen.value, "frame_seq": frame.seq, "lines": list(lines)},
        )
