from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, cast

import anthropic
import cv2
import httpx2
import numpy as np
import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.textreader.claude import ClaudeTextReader
from ggge_ai_2.textreader.contract import TextKind
from tests.ggge_ai_2.spans import named, recorded_spans

IMAGE = np.full((40, 200, 3), 220, np.uint8)


@dataclass
class Block:
    type: str
    text: str = ""


@dataclass
class Usage:
    input_tokens: int = 100
    output_tokens: int = 20


@dataclass
class Response:
    content: list[Block]
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)


@dataclass
class Messages:
    response: Response | None = None
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=lambda: [])

    def create(self, **kwargs: Any) -> Response:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


@dataclass
class Client:
    messages: Messages


def reader(messages: Messages) -> ClaudeTextReader:
    return ClaudeTextReader(cast(anthropic.Anthropic, Client(messages)), "claude-haiku-5-5")


def answer(lines: object) -> Response:
    return Response([Block("text", json.dumps({"lines": lines}))])


def test_sends_the_image_with_a_closed_schema_and_no_sampling_parameter() -> None:
    messages = Messages(answer(["光之翼"]))

    reader(messages).read(IMAGE, TextKind.NAME)

    (call,) = messages.calls
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert not call.keys() & {"temperature", "top_p", "top_k"}
    image, _ = call["messages"][0]["content"]
    png = base64.b64decode(image["source"]["data"])
    decoded = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None and decoded.shape == IMAGE.shape


def test_gives_the_lines_after_a_thinking_block() -> None:
    response = answer(["絕對命中", " ", "損傷減輕無效 "])
    response.content.insert(0, Block("thinking"))

    lines = reader(Messages(response)).read(IMAGE, TextKind.TEXT)

    assert lines == ("絕對命中", "損傷減輕無效")


@pytest.mark.parametrize(
    "response",
    [
        answer([]),
        answer("光之翼"),
        answer(["对敌方造成的损伤"]),
        answer(["支援攻撃"]),
        Response([Block("thinking")], stop_reason="max_tokens"),
        Response([Block("text", '{"lines": ["光之翼"]}')], stop_reason="refusal"),
    ],
    ids=["no_line", "not_a_list", "simplified", "japanese", "cut", "refusal"],
)
def test_an_answer_that_breaks_the_contract_gives_no_lines(response: Response) -> None:
    assert reader(Messages(response)).read(IMAGE, TextKind.TEXT) is None


def test_a_logo_keeps_its_japanese_text() -> None:
    messages = Messages(answer(["機動戦士ガンダム", "STARDUST MEMORY"]))

    lines = reader(messages).read(IMAGE, TextKind.LOGO)

    assert lines == ("機動戦士ガンダム", "STARDUST MEMORY")
    _, text = messages.calls[0]["messages"][0]["content"]
    assert "日文" in text["text"] and "只用繁體中文" not in text["text"]


@pytest.mark.parametrize("kind", [kind for kind in TextKind if kind is not TextKind.LOGO])
def test_only_a_logo_can_hold_japanese_text(kind: TextKind) -> None:
    assert reader(Messages(answer(["機動戦士"]))).read(IMAGE, kind) is None


def test_the_chinese_form_of_a_logo_comes_from_its_text_without_an_image() -> None:
    messages = Messages(answer(["機動戰士鋼彈0083 STARDUST MEMORY"]))

    name = reader(messages).to_chinese(("機動戦士ガンダム0083", "STARDUST MEMORY"))

    assert name == "機動戰士鋼彈0083 STARDUST MEMORY"
    (part,) = messages.calls[0]["messages"][0]["content"]
    assert part["type"] == "text"
    assert "機動戦士ガンダム0083\nSTARDUST MEMORY" in part["text"]


@pytest.mark.parametrize(
    "response",
    [answer([]), answer(["機動戦士"]), answer(["机动战士"]), answer(["機動戰士", "鋼彈"])],
    ids=["no_line", "japanese", "simplified", "two_lines"],
)
def test_a_chinese_form_that_breaks_the_contract_gives_none(response: Response) -> None:
    assert reader(Messages(response)).to_chinese(("機動戦士",)) is None


def test_a_failed_request_gives_no_lines() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    messages = Messages(error=anthropic.APITimeoutError(request=request))

    assert reader(messages).read(IMAGE, TextKind.NAME) is None


def test_each_request_is_one_llm_span_with_the_model() -> None:
    exporter = recorded_spans()

    reader(Messages(answer(["光之翼"]))).read(IMAGE, TextKind.NAME)

    [span] = named(exporter, "llm")
    assert dict(span.attributes or {}) == {
        "llm.model": "claude-haiku-5-5",
        "llm.caller": "text_reader",
    }


def test_a_failed_request_ends_the_llm_span_as_an_error() -> None:
    exporter = recorded_spans()
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    messages = Messages(error=anthropic.APITimeoutError(request=request))

    assert reader(messages).read(IMAGE, TextKind.NAME) is None

    [span] = named(exporter, "llm")
    assert span.status.status_code is StatusCode.ERROR
