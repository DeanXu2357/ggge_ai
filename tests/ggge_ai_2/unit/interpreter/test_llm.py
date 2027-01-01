import json
import logging
from typing import cast

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.contract import Screen, Situation
from ggge_ai_2.interpreter.llm import ANSWER_SCHEMA, LlmInterpreter
from ggge_ai_2.llm.contract import LlmCaller, LlmIncomplete, LlmUnavailable
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.fakes.llm import FakeLlm

FRAME = Frame(image=np.zeros((1080, 2340, 3), dtype=np.uint8), captured_at=0.0, seq=7)
CANDIDATES = frozenset({Screen.SORTIE_PREP, Screen.BATTLE_MAIN_SETTING})


def _answer(screen: str) -> FakeLlm:
    return FakeLlm(json.dumps({"screen": screen, "reason": "test"}))


def _interpret(llm: FakeLlm) -> Situation | None:
    return LlmInterpreter(llm, "system text").interpret(FRAME, CANDIDATES)


def test_known_screen_returns_situation_without_auto() -> None:
    situation = _interpret(_answer("player_phase_overview"))

    assert situation == Situation(7, Screen.PLAYER_PHASE_OVERVIEW, auto=None)


def test_unknown_returns_none() -> None:
    assert _interpret(_answer("unknown")) is None


@pytest.mark.parametrize("screen", ["undefined", "title_screen", ""])
def test_value_outside_screen_returns_none(screen: str) -> None:
    assert _interpret(_answer(screen)) is None


@pytest.mark.parametrize(
    ("llm", "message"),
    [
        (FakeLlm(error=LlmIncomplete("refusal")), "llm answer incomplete"),
        (FakeLlm('{"reason": "the title"}'), "llm answer unreadable"),
    ],
    ids=["incomplete", "out_of_schema"],
)
def test_unreadable_answer_returns_none(
    llm: FakeLlm, message: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _interpret(llm) is None

    [record] = caplog.records
    assert record.getMessage() == message
    assert record.__dict__["frame_seq"] == 7


def test_an_unavailable_model_is_not_an_unknown_screen() -> None:
    with pytest.raises(LlmUnavailable):
        _interpret(FakeLlm(error=LlmUnavailable("down")))


@pytest.mark.parametrize("screen", [Screen.POWER_SAVE_DIM, Screen.POWER_SAVE_LOCK])
def test_only_the_local_rules_can_find_the_power_save(screen: Screen) -> None:
    llm = _answer(screen.value)

    situation = LlmInterpreter(llm, "system text").interpret(FRAME, CANDIDATES | {screen})

    assert situation is None
    assert llm.requests[0].prompt == "Candidate screens: battle_main_setting, sortie_prep"


def test_schema_lists_reason_first() -> None:
    assert list(cast(dict[str, object], ANSWER_SCHEMA["properties"])) == [
        "reason",
        "screen",
    ]
    assert ANSWER_SCHEMA["required"] == ["reason", "screen"]


def test_answer_is_logged_with_usage(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        _interpret(_answer("sortie_prep"))

    record = next(r for r in caplog.records if r.getMessage() == "llm answer")
    assert record.__dict__["frame_seq"] == 7
    assert record.__dict__["screen"] == "sortie_prep"
    assert "auto" not in record.__dict__
    assert record.__dict__["cache_read_input_tokens"] == 2000
    assert record.__dict__["input_tokens"] == 100


def test_request_carries_candidates_system_and_downscaled_image() -> None:
    llm = _answer("sortie_prep")

    _interpret(llm)

    (request,) = llm.requests
    assert request.caller is LlmCaller.INTERPRETER
    assert request.system == "system text"
    assert request.prompt == "Candidate screens: battle_main_setting, sortie_prep"
    assert request.image is not None and request.image.media_type == "image/jpeg"
    image = cv2.imdecode(np.frombuffer(request.image.data, np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    assert image.shape[:2] == (540, 1170)
