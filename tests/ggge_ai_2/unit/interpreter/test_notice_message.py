from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pytest

from ggge_ai_2.interpreter.contract import Screen, Situation, TransitionFrame
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.interpreter.elements.notice import BODY_INSET, notice_frame
from ggge_ai_2.interpreter.notice_message import NoticeMessageInterpreter
from ggge_ai_2.mapparser.contract import CameraView, MapReading, MapScope
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailReading
from tests.ggge_ai_2.dataset import cases, load_image

LOGGER = "ggge_ai_2.interpreter.notice_message"
EMPTY_READING = MapReading(
    {}, frozenset(), (), {}, {}, None, None, CameraView((0.0, 0.0), 18.0, 18.0, 8.0)
)
EMPTY_DETAIL = UnitDetailReading(None, None, None, None, None)


class _EmptyMapParser:
    def parse(self, frame: Frame, scope: MapScope) -> MapReading | None:
        return EMPTY_READING


class _EmptyUnitDetailParser:
    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        return EMPTY_DETAIL


@dataclass
class _FakeReader:
    reply: tuple[str, ...] | None
    calls: list[tuple[np.ndarray, TextKind]] = field(
        default_factory=list[tuple[np.ndarray, TextKind]]
    )

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.calls.append((image, kind))
        return self.reply

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return None


@dataclass
class _SequenceInterpreter:
    outputs: list[Situation | None | Exception]

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _frame(image: np.ndarray, seq: int) -> Frame:
    return Frame(image, captured_at=float(seq), seq=seq)


def _image(case_id: str) -> np.ndarray:
    case = next(item for item in cases() if item.id == case_id)
    return load_image(case)


@pytest.mark.parametrize(
    ("case_id", "screen"),
    [
        ("cap20270101-data_update_notify", Screen.ERROR_300_NOTIFY),
        ("vid20261230-131219-4778", Screen.ERROR_300_NOTIFY),
        ("cap20261219-day_change_notify", Screen.DAY_CHANGE_NOTIFY),
    ],
)
def test_reads_and_logs_notice_body_for_single_button_return_notices(
    caplog: pytest.LogCaptureFixture, case_id: str, screen: Screen
) -> None:
    image = _image(case_id)
    frame = notice_frame(image)
    pad_left, body_top, pad_right, body_bottom = BODY_INSET
    reader = _FakeReader(("第一行", "第二行"))
    inner = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        _EmptyMapParser(),
        _EmptyUnitDetailParser(),
    )
    interpreter = NoticeMessageInterpreter(inner, reader)
    caplog.set_level(logging.INFO, logger=LOGGER)

    situation = interpreter.interpret(_frame(image, 42), frozenset())

    assert situation is not None and situation.screen is screen
    assert len(reader.calls) == 1
    crop, kind = reader.calls[0]
    assert kind is TextKind.TEXT
    assert crop.shape[:2] == (
        body_bottom - body_top,
        (frame.box[2] - frame.box[0]) - pad_left - pad_right,
    )
    notices = [record for record in caplog.records if record.getMessage() == "notice message"]
    assert len(notices) == 1
    assert getattr(notices[0], "screen") == screen.value
    assert getattr(notices[0], "frame_seq") == 42
    assert getattr(notices[0], "lines") == ["第一行", "第二行"]


def test_reads_once_per_appearance_across_repeated_and_transition_frames() -> None:
    image = _image("cap20270101-data_update_notify")
    reader = _FakeReader(("有更新資料，", "將返回標題。"))
    inner = _SequenceInterpreter(
        [
            Situation(1, Screen.ERROR_300_NOTIFY),
            Situation(2, Screen.ERROR_300_NOTIFY),
            TransitionFrame(3),
            Situation(4, Screen.ERROR_300_NOTIFY),
            Situation(5, Screen.GAME_TITLE),
            Situation(6, Screen.ERROR_300_NOTIFY),
            None,
            Situation(8, Screen.DAY_CHANGE_NOTIFY),
        ]
    )
    interpreter = NoticeMessageInterpreter(inner, reader)

    assert interpreter.interpret(_frame(image, 1), frozenset()) is not None
    assert interpreter.interpret(_frame(image, 2), frozenset()) is not None
    with pytest.raises(TransitionFrame):
        interpreter.interpret(_frame(image, 3), frozenset())
    assert interpreter.interpret(_frame(image, 4), frozenset()) is not None
    assert len(reader.calls) == 1

    assert interpreter.interpret(_frame(image, 5), frozenset()) is not None
    assert interpreter.interpret(_frame(image, 6), frozenset()) is not None
    assert len(reader.calls) == 2

    assert interpreter.interpret(_frame(image, 7), frozenset()) is None
    assert interpreter.interpret(_frame(image, 8), frozenset()) is not None
    assert len(reader.calls) == 3


def test_warns_and_returns_situation_when_reader_returns_none(
    caplog: pytest.LogCaptureFixture,
) -> None:
    image = _image("cap20270101-data_update_notify")
    reader = _FakeReader(None)
    inner = _SequenceInterpreter([Situation(9, Screen.ERROR_300_NOTIFY)])
    interpreter = NoticeMessageInterpreter(inner, reader)
    caplog.set_level(logging.WARNING, logger=LOGGER)

    situation = interpreter.interpret(_frame(image, 9), frozenset())

    assert situation == Situation(9, Screen.ERROR_300_NOTIFY)
    assert len(reader.calls) == 1
    warnings = [
        record for record in caplog.records if record.getMessage() == "notice message unread"
    ]
    assert len(warnings) == 1
    assert getattr(warnings[0], "screen") == Screen.ERROR_300_NOTIFY.value
    assert getattr(warnings[0], "frame_seq") == 9


def test_warns_and_skips_reader_when_frame_is_smaller_than_notice_box(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reader = _FakeReader(("不會被讀",))
    inner = _SequenceInterpreter([Situation(11, Screen.DAY_CHANGE_NOTIFY)])
    interpreter = NoticeMessageInterpreter(inner, reader)
    caplog.set_level(logging.WARNING, logger=LOGGER)

    situation = interpreter.interpret(_frame(np.zeros((100, 100, 3), np.uint8), 11), frozenset())

    assert situation == Situation(11, Screen.DAY_CHANGE_NOTIFY)
    assert reader.calls == []
    warnings = [
        record for record in caplog.records if record.getMessage() == "notice message unread"
    ]
    assert len(warnings) == 1
    assert getattr(warnings[0], "screen") == Screen.DAY_CHANGE_NOTIFY.value
    assert getattr(warnings[0], "frame_seq") == 11


def test_ignores_non_notice_screens_and_none() -> None:
    image = _image("cap20270101-data_update_notify")
    reader = _FakeReader(("不該讀",))
    inner = _SequenceInterpreter([Situation(1, Screen.STORY_STAGE_LIST), None])
    interpreter = NoticeMessageInterpreter(inner, reader)

    assert interpreter.interpret(_frame(image, 1), frozenset()) == Situation(
        1, Screen.STORY_STAGE_LIST
    )
    assert interpreter.interpret(_frame(image, 2), frozenset()) is None
    assert reader.calls == []
