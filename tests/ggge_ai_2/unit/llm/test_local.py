"""The two adapters that reach a local server by HTTP."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from typing import Any

import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.llm.contract import (
    Llm,
    LlmAnswer,
    LlmCaller,
    LlmImage,
    LlmIncomplete,
    LlmRequest,
    LlmUnavailable,
)
from ggge_ai_2.llm.llama_swap import LlamaSwapLlm
from ggge_ai_2.llm.ollama import OllamaLlm
from tests.ggge_ai_2.spans import named, recorded_spans

SCHEMA: dict[str, object] = {"type": "object"}
REQUEST = LlmRequest(
    LlmCaller.TEXT_READER, "read it", SCHEMA, 400, "be exact", LlmImage("image/png", b"png")
)


class FakeHttp:
    def __init__(self, answer: object = None, error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, Any, float]] = []

    def __call__(self, url: str, body: bytes | None, timeout: float) -> bytes:
        self.calls.append((url, None if body is None else json.loads(body), timeout))
        if self.error is not None:
            raise self.error
        return self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode()


def llama_swap(http: FakeHttp) -> Llm:
    return LlamaSwapLlm("http://localhost:9292", "gemma4-26b", 60.0, http)


def ollama(http: FakeHttp) -> Llm:
    return OllamaLlm("http://localhost:11434", "gemma4:31b", 60.0, 8192, http)


def llama_swap_answer(content: object, finish: str = "stop") -> dict[str, object]:
    return {
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": {
            "prompt_tokens": 195,
            "completion_tokens": 24,
            "prompt_tokens_details": {"cached_tokens": 190},
        },
    }


def ollama_answer(content: object, finish: str = "stop") -> dict[str, object]:
    return {
        "message": {"content": content},
        "done_reason": finish,
        "prompt_eval_count": 195,
        "eval_count": 24,
    }


BOTH = pytest.mark.parametrize(
    ("make", "reply"),
    [(llama_swap, llama_swap_answer), (ollama, ollama_answer)],
    ids=["llama_swap", "ollama"],
)
Make = Callable[[FakeHttp], Llm]
Reply = Callable[..., dict[str, object]]


def test_llama_swap_gets_the_schema_and_the_image_without_thinking() -> None:
    http = FakeHttp(llama_swap_answer("{}"))

    answer = llama_swap(http).ask(REQUEST)

    assert answer == LlmAnswer("{}", "gemma4-26b", 5, 190, 24)
    ((url, body, timeout),) = http.calls
    assert (url, timeout) == ("http://localhost:9292/v1/chat/completions", 60.0)
    assert (body["model"], body["temperature"], body["max_tokens"]) == ("gemma4-26b", 0, 400)
    assert body["thinking_budget_tokens"] == 0
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    system, user = body["messages"]
    assert system == {"role": "system", "content": "be exact"}
    picture = base64.b64encode(b"png").decode()
    assert user["content"] == [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{picture}"}},
        {"type": "text", "text": "read it"},
    ]


def test_ollama_gets_the_schema_and_the_image_without_thinking() -> None:
    http = FakeHttp(ollama_answer("{}"))

    answer = ollama(http).ask(REQUEST)

    assert answer == LlmAnswer("{}", "gemma4:31b", 195, None, 24)
    ((url, body, timeout),) = http.calls
    assert (url, timeout) == ("http://localhost:11434/api/chat", 60.0)
    assert (body["model"], body["stream"], body["think"]) == ("gemma4:31b", False, False)
    assert body["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 400}
    assert body["format"] == SCHEMA
    system, user = body["messages"]
    assert system == {"role": "system", "content": "be exact"}
    assert user["images"] == [base64.b64encode(b"png").decode()]


@BOTH
def test_a_request_without_an_image_and_a_system_text_has_none(make: Make, reply: Reply) -> None:
    http = FakeHttp(reply("{}"))

    make(http).ask(LlmRequest(LlmCaller.TEXT_READER, "name it", SCHEMA, 400))

    [message] = http.calls[0][1]["messages"]
    assert "images" not in message and "image_url" not in json.dumps(message)


@BOTH
@pytest.mark.parametrize("error", [TimeoutError("timed out"), ConnectionRefusedError("refused")])
def test_a_failed_request_is_unavailable(make: Make, reply: Reply, error: Exception) -> None:
    exporter = recorded_spans()

    with pytest.raises(LlmUnavailable, match=str(error)):
        make(FakeHttp(error=error)).ask(REQUEST)

    [span] = named(exporter, "llm")
    assert span.status.status_code is StatusCode.ERROR


@BOTH
@pytest.mark.parametrize("raw", [b"not json", b"[]", b"{}"])
def test_a_reply_of_another_form_is_unavailable(make: Make, reply: Reply, raw: bytes) -> None:
    with pytest.raises(LlmUnavailable):
        make(FakeHttp(raw)).ask(REQUEST)


@BOTH
def test_a_cut_answer_is_incomplete(make: Make, reply: Reply) -> None:
    with pytest.raises(LlmIncomplete, match="length"):
        make(FakeHttp(reply('{"li', "length"))).ask(REQUEST)


@pytest.mark.parametrize(
    ("make", "reply", "provider", "model"),
    [
        (llama_swap, llama_swap_answer, "llama-swap", "gemma4-26b"),
        (ollama, ollama_answer, "ollama", "gemma4:31b"),
    ],
)
def test_each_request_is_one_llm_span(make: Make, reply: Reply, provider: str, model: str) -> None:
    exporter = recorded_spans()

    make(FakeHttp(reply("{}"))).ask(REQUEST)

    [span] = named(exporter, "llm")
    assert dict(span.attributes or {}) == {
        "llm.model": model,
        "llm.caller": "text_reader",
        "gen_ai.provider.name": provider,
    }


@pytest.mark.parametrize(
    ("make", "listing", "url"),
    [
        (llama_swap, {"data": [{"id": "gemma4-26b"}]}, "http://localhost:9292/v1/models"),
        (ollama, {"models": [{"name": "gemma4:31b"}]}, "http://localhost:11434/api/tags"),
    ],
)
def test_the_check_looks_for_the_model_and_loads_nothing(
    make: Make, listing: dict[str, object], url: str
) -> None:
    http = FakeHttp(listing)

    make(http).check()

    assert [(call[0], call[1]) for call in http.calls] == [(url, None)]


@pytest.mark.parametrize(
    ("make", "listing"),
    [(llama_swap, {"data": [{"id": "other"}]}), (ollama, {"models": [{"name": "other"}]})],
)
def test_the_check_fails_for_a_model_that_the_server_does_not_have(
    make: Make, listing: dict[str, object]
) -> None:
    with pytest.raises(LlmUnavailable, match="does not have the model"):
        make(FakeHttp(listing)).check()
