from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from ggge_ai_2.llm.contract import LlmCaller, LlmError, LlmIncomplete, LlmUnavailable
from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.llm import LlmTextReader
from tests.ggge_ai_2.fakes.llm import FakeLlm

IMAGE = np.full((40, 200, 3), 220, np.uint8)


def answer(lines: object) -> FakeLlm:
    return FakeLlm(json.dumps({"lines": lines}))


def read(llm: FakeLlm, kind: TextKind = TextKind.TEXT) -> tuple[str, ...] | None:
    return LlmTextReader(llm).read(IMAGE, kind)


def test_sends_the_image_with_a_closed_schema() -> None:
    llm = answer(["光之翼"])

    read(llm, TextKind.NAME)

    (request,) = llm.requests
    assert request.caller is LlmCaller.TEXT_READER
    assert request.schema["required"] == ["lines"]
    assert request.schema["additionalProperties"] is False
    assert request.image is not None and request.image.media_type == "image/png"
    decoded = cv2.imdecode(np.frombuffer(request.image.data, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None and np.array_equal(decoded, IMAGE)


def test_gives_the_lines_of_the_answer_without_blank_lines() -> None:
    lines = read(answer(["絕對命中", " ", "武裝屬性&武裝類型損傷減輕無效 "]))

    assert lines == ("絕對命中", "武裝屬性&武裝類型損傷減輕無效")


@pytest.mark.parametrize(
    "text",
    ["not json", '{"text": "光之翼"}', '{"lines": "光之翼"}', '{"lines": []}', '{"lines": [3]}'],
    ids=["no_json", "no_lines", "lines_not_a_list", "no_line", "line_not_text"],
)
def test_an_answer_out_of_the_schema_gives_no_lines(text: str) -> None:
    assert read(FakeLlm(text)) is None


@pytest.mark.parametrize(
    "line",
    [
        "对敌方造成的损伤提升25%(1回合)",
        # Run 20261126-172537 read '武装' in a line that is Traditional Chinese otherwise.
        "賦予敵方「特殊武装POWER減少10%」(1回合)",
        "地球联邦军(宇宙世纪)",
        "神圣軍事同盟",
        "「額外行动」+1次",
        "上述「标籤」時",
        # Run 20261127-154458 read '支援攻撃／支援反撃' where the frame shows '擊'.
        "支援攻撃／支援反撃",
    ],
)
def test_a_simplified_or_japanese_form_gives_no_lines(line: str) -> None:
    assert read(answer([line])) is None


@pytest.mark.parametrize("error", [LlmUnavailable("down"), LlmIncomplete("cut")])
def test_a_request_without_a_whole_answer_gives_no_lines(error: LlmError) -> None:
    llm = FakeLlm(error=error)

    assert read(llm) is None
    assert LlmTextReader(llm).to_chinese(("機動戦士",)) is None


def test_a_chip_asks_for_the_kind_word_and_the_text_in_two_lines() -> None:
    llm = answer(["SERIES", "機動戰士V鋼彈"])

    assert read(llm, TextKind.CHIP) == ("SERIES", "機動戰士V鋼彈")
    assert "兩個元素" in llm.requests[0].prompt


def test_a_logo_keeps_its_japanese_text() -> None:
    llm = answer(["機動戦士ガンダム", "STARDUST MEMORY"])

    assert read(llm, TextKind.LOGO) == ("機動戦士ガンダム", "STARDUST MEMORY")
    assert "日文" in llm.requests[0].prompt and "只用繁體中文" not in llm.requests[0].prompt


@pytest.mark.parametrize("kind", [kind for kind in TextKind if kind is not TextKind.LOGO])
def test_only_a_logo_can_hold_japanese_text(kind: TextKind) -> None:
    assert read(answer(["機動戦士"]), kind) is None


def test_the_chinese_form_of_a_logo_comes_from_its_text_without_an_image() -> None:
    llm = answer(["機動戰士鋼彈0083 STARDUST MEMORY"])

    name = LlmTextReader(llm).to_chinese(("機動戦士ガンダム0083", "STARDUST MEMORY"))

    assert name == "機動戰士鋼彈0083 STARDUST MEMORY"
    (request,) = llm.requests
    assert request.image is None
    assert "機動戦士ガンダム0083\nSTARDUST MEMORY" in request.prompt


@pytest.mark.parametrize(
    "lines",
    [[], ["機動戦士"], ["机动战士"], ["機動戰士", "鋼彈"]],
    ids=["no_line", "japanese", "simplified", "two_lines"],
)
def test_a_chinese_form_that_breaks_the_contract_gives_none(lines: list[str]) -> None:
    assert LlmTextReader(answer(lines)).to_chinese(("機動戦士",)) is None
