from __future__ import annotations

import base64
import json
from typing import Any

import cv2
import numpy as np
import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.ollama import OllamaTextReader
from tests.ggge_ai_2.spans import named, recorded_spans

IMAGE = np.full((40, 200, 3), 220, np.uint8)


class FakePost:
    def __init__(self, answer: object = None, error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, dict[str, Any], float]] = []

    def __call__(self, url: str, body: bytes, timeout: float) -> bytes:
        self.calls.append((url, json.loads(body), timeout))
        if self.error is not None:
            raise self.error
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return json.dumps({"message": {"content": content}, "total_duration": 1}).encode()


def reader(post: FakePost) -> OllamaTextReader:
    return OllamaTextReader("http://localhost:11434", "gemma4:31b", 60.0, 8192, post)


def test_sends_the_image_with_a_closed_schema_and_no_sampling_spread() -> None:
    post = FakePost({"lines": ["光之翼"]})

    reader(post).read(IMAGE, TextKind.NAME)

    ((url, body, timeout),) = post.calls
    assert url == "http://localhost:11434/api/chat"
    assert timeout == 60.0
    assert body["model"] == "gemma4:31b"
    assert body["stream"] is False
    assert body["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 400}
    assert body["think"] is False
    assert body["format"]["required"] == ["lines"]
    (message,) = body["messages"]
    png = base64.b64decode(message["images"][0])
    decoded = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None and decoded.shape == IMAGE.shape


def test_gives_the_lines_of_the_answer_without_blank_lines() -> None:
    post = FakePost({"lines": ["絕對命中", " ", "武裝屬性&武裝類型損傷減輕無效 "]})

    lines = reader(post).read(IMAGE, TextKind.TEXT)

    assert lines == ("絕對命中", "武裝屬性&武裝類型損傷減輕無效")


@pytest.mark.parametrize(
    "answer",
    ["not json", {"text": "光之翼"}, {"lines": "光之翼"}, {"lines": []}, {"lines": [3]}],
    ids=["no_json", "no_lines", "lines_not_a_list", "no_line", "line_not_text"],
)
def test_an_answer_out_of_the_schema_gives_no_lines(answer: object) -> None:
    assert reader(FakePost(answer)).read(IMAGE, TextKind.NAME) is None


def test_an_answer_with_simplified_chinese_gives_no_lines() -> None:
    post = FakePost({"lines": ["对敌方造成的损伤提升25%(1回合)"]})

    assert reader(post).read(IMAGE, TextKind.TEXT) is None


def test_a_failed_request_gives_no_lines() -> None:
    post = FakePost(error=TimeoutError("timed out"))

    assert reader(post).read(IMAGE, TextKind.NAME) is None


def test_a_simplified_form_inside_traditional_text_gives_no_lines() -> None:
    # Run 20261126-172537 read '武装' in a line that is Traditional Chinese otherwise.
    post = FakePost({"lines": ["賦予敵方「特殊武装POWER減少10%」(1回合)"]})

    assert reader(post).read(IMAGE, TextKind.TEXT) is None


def test_a_chip_asks_for_the_kind_word_and_the_text_in_two_lines() -> None:
    post = FakePost({"lines": ["SERIES", "機動戰士V鋼彈"]})

    lines = reader(post).read(IMAGE, TextKind.CHIP)

    assert lines == ("SERIES", "機動戰士V鋼彈")
    ((_, body, _),) = post.calls
    assert "兩個元素" in body["messages"][0]["content"]
    assert body["options"]["temperature"] == 0


def test_a_chip_answer_with_simplified_chinese_gives_no_lines() -> None:
    post = FakePost({"lines": ["SERIES", "机动战士V高达"]})

    assert reader(post).read(IMAGE, TextKind.CHIP) is None


@pytest.mark.parametrize(
    "text", ["地球联邦军(宇宙世纪)", "神圣軍事同盟", "「額外行动」+1次", "上述「标籤」時"]
)
def test_a_simplified_form_of_the_ability_text_gives_no_lines(text: str) -> None:
    post = FakePost({"lines": ["TAG", text]})

    assert reader(post).read(IMAGE, TextKind.CHIP) is None


def test_a_japanese_form_of_a_character_gives_no_lines() -> None:
    # Run 20261127-154458 read '支援攻撃／支援反撃' where the frame shows '擊'.
    post = FakePost({"lines": ["支援攻撃／支援反撃"]})

    assert reader(post).read(IMAGE, TextKind.NAME) is None


def test_the_chinese_form_of_a_logo_comes_from_its_text_without_an_image() -> None:
    post = FakePost({"lines": ["機動戰士鋼彈0083"]})

    name = reader(post).to_chinese(("機動戦士ガンダム", "0083"))

    assert name == "機動戰士鋼彈0083"
    ((_, body, _),) = post.calls
    (message,) = body["messages"]
    assert "images" not in message
    assert "機動戦士ガンダム\n0083" in message["content"]


def test_each_request_is_one_llm_span_with_the_model_and_the_provider() -> None:
    exporter = recorded_spans()

    reader(FakePost({"lines": ["光之翼"]})).read(IMAGE, TextKind.NAME)

    [span] = named(exporter, "llm")
    assert dict(span.attributes or {}) == {
        "llm.model": "gemma4:31b",
        "llm.caller": "text_reader",
        "gen_ai.provider.name": "ollama",
    }


def test_a_failed_request_ends_the_llm_span_as_an_error() -> None:
    exporter = recorded_spans()

    assert reader(FakePost(error=TimeoutError("timed out"))).read(IMAGE, TextKind.NAME) is None

    [span] = named(exporter, "llm")
    assert span.status.status_code is StatusCode.ERROR
