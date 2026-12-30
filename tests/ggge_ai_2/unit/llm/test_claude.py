from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, cast

import anthropic
import httpx2
import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.llm.claude import ClaudeLlm
from ggge_ai_2.llm.contract import (
    LlmAnswer,
    LlmCaller,
    LlmImage,
    LlmIncomplete,
    LlmRequest,
    LlmUnavailable,
)
from tests.ggge_ai_2.spans import named, recorded_spans

SCHEMA: dict[str, object] = {"type": "object"}
REQUEST = LlmRequest(
    LlmCaller.INTERPRETER, "name it", SCHEMA, 400, "system text", LlmImage("image/jpeg", b"jpeg")
)


@dataclass
class Block:
    type: str
    text: str = ""


@dataclass
class Usage:
    input_tokens: int = 100
    cache_read_input_tokens: int | None = 2000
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
    api_key: str | None = "test"


def claude(messages: Messages, api_key: str | None = "test") -> ClaudeLlm:
    return ClaudeLlm(cast(anthropic.Anthropic, Client(messages, api_key)), "claude-haiku-5-5")


def test_the_request_has_the_image_the_cached_system_text_and_low_effort() -> None:
    messages = Messages(Response([Block("text", "{}")]))

    answer = claude(messages).ask(REQUEST)

    assert answer == LlmAnswer("{}", "claude-haiku-5-5", 100, 2000, 20)
    (call,) = messages.calls
    assert call["model"] == "claude-haiku-5-5"
    assert call["system"] == [
        {"type": "text", "text": "system text", "cache_control": {"type": "ephemeral"}}
    ]
    assert call["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": SCHEMA},
    }
    assert not call.keys() & {"temperature", "top_p", "top_k"}
    image, text = call["messages"][0]["content"]
    assert image["source"] == {
        "type": "base64",
        "media_type": "image/jpeg",
        "data": base64.b64encode(b"jpeg").decode(),
    }
    assert text == {"type": "text", "text": "name it"}


def test_the_limit_leaves_room_for_the_thinking() -> None:
    messages = Messages(Response([Block("text", "{}")]))

    claude(messages).ask(REQUEST)

    assert messages.calls[0]["max_tokens"] > 10 * REQUEST.max_tokens


def test_a_request_without_an_image_and_a_system_text_has_none() -> None:
    messages = Messages(Response([Block("text", "{}")]))

    claude(messages).ask(LlmRequest(LlmCaller.TEXT_READER, "name it", SCHEMA, 400))

    (call,) = messages.calls
    assert not call["system"]
    assert [part["type"] for part in call["messages"][0]["content"]] == ["text"]


def test_the_answer_comes_after_a_thinking_block() -> None:
    messages = Messages(Response([Block("thinking"), Block("text", "{}")]))

    assert claude(messages).ask(REQUEST).text == "{}"


@pytest.mark.parametrize(
    "response",
    [
        Response([]),
        Response([Block("thinking")], "max_tokens"),
        Response([Block("text", "{}")], "refusal"),
    ],
    ids=["no_text", "cut", "refusal"],
)
def test_an_answer_that_is_not_whole_is_incomplete(response: Response) -> None:
    with pytest.raises(LlmIncomplete, match=response.stop_reason):
        claude(Messages(response)).ask(REQUEST)


def test_a_failed_request_is_unavailable() -> None:
    exporter = recorded_spans()
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    messages = Messages(error=anthropic.APITimeoutError(request=request))

    with pytest.raises(LlmUnavailable, match="APITimeoutError"):
        claude(messages).ask(REQUEST)

    [span] = named(exporter, "llm")
    assert span.status.status_code is StatusCode.ERROR


def test_each_request_is_one_llm_span_with_the_model() -> None:
    exporter = recorded_spans()

    claude(Messages(Response([Block("text", "{}")]))).ask(REQUEST)

    [span] = named(exporter, "llm")
    assert dict(span.attributes or {}) == {
        "llm.model": "claude-haiku-5-5",
        "llm.caller": "interpreter",
    }


def test_the_check_needs_an_api_key_and_sends_nothing() -> None:
    messages = Messages()

    claude(messages).check()
    with pytest.raises(LlmUnavailable, match="ANTHROPIC_API_KEY"):
        claude(messages, api_key=None).check()

    assert not messages.calls


def test_a_request_without_an_api_key_is_unavailable() -> None:
    with pytest.raises(LlmUnavailable, match="ANTHROPIC_API_KEY"):
        claude(Messages(), api_key=None).ask(REQUEST)
