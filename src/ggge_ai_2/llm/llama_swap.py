from __future__ import annotations

import base64
from dataclasses import dataclass, field

from opentelemetry import trace
from pydantic import BaseModel, Field

from ggge_ai_2.llm.contract import LlmAnswer, LlmIncomplete, LlmRequest, LlmUnavailable
from ggge_ai_2.llm.http import Http, exchange, send

tracer = trace.get_tracer(__name__)


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    finish_reason: str
    message: _Message


class _CachedTokens(BaseModel):
    cached_tokens: int = 0


class _Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    prompt_tokens_details: _CachedTokens = _CachedTokens()


class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Usage


class _Model(BaseModel):
    id: str


class _Models(BaseModel):
    data: list[_Model]


@dataclass(frozen=True)
class LlamaSwapLlm:
    """A model of llama-swap, which loads the model that the request names."""

    base_url: str
    model: str
    # Warning: the first request after an idle time also waits for the load of the model.
    timeout: float
    http: Http = field(default=send)

    def ask(self, request: LlmRequest) -> LlmAnswer:
        body = {
            "model": self.model,
            "temperature": 0,
            # A model that repeats a line can run until the timeout; the limit ends it.
            "max_tokens": request.max_tokens,
            # The switch of the chat template is not enough: NemoChonk Nano has none.
            "thinking_budget_tokens": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": request.schema},
            },
            "messages": _messages(request),
        }
        attributes = {
            "llm.model": self.model,
            "llm.caller": request.caller.value,
            "gen_ai.provider.name": "llama-swap",
        }
        with tracer.start_as_current_span("llm", attributes=attributes):
            url = f"{self.base_url}/v1/chat/completions"
            reply = exchange(self.http, url, body, self.timeout, _Reply)
            choice = reply.choices[0]
            text = choice.message.content
            if choice.finish_reason != "stop" or not text:
                raise LlmIncomplete(f"{self.model}: {choice.finish_reason}")
        usage = reply.usage
        cached = usage.prompt_tokens_details.cached_tokens
        return LlmAnswer(
            text, self.model, usage.prompt_tokens - cached, cached, usage.completion_tokens
        )

    def check(self) -> None:
        reply = exchange(self.http, f"{self.base_url}/v1/models", None, self.timeout, _Models)
        if self.model not in [model.id for model in reply.data]:
            raise LlmUnavailable(f"{self.base_url} does not have the model {self.model}")


def _messages(request: LlmRequest) -> list[dict[str, object]]:
    parts: list[dict[str, object]] = [{"type": "text", "text": request.prompt}]
    if request.image is not None:
        data = base64.b64encode(request.image.data).decode()
        url = f"data:{request.image.media_type};base64,{data}"
        parts.insert(0, {"type": "image_url", "image_url": {"url": url}})
    user: dict[str, object] = {"role": "user", "content": parts}
    return [{"role": "system", "content": request.system}, user] if request.system else [user]
