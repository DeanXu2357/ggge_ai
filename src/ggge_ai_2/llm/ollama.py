from __future__ import annotations

import base64
from dataclasses import dataclass, field

from opentelemetry import trace
from pydantic import BaseModel

from ggge_ai_2.llm.contract import LlmAnswer, LlmIncomplete, LlmRequest, LlmUnavailable
from ggge_ai_2.llm.http import Http, exchange, send

tracer = trace.get_tracer(__name__)


class _Message(BaseModel):
    content: str


class _Reply(BaseModel):
    message: _Message
    done_reason: str | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None


class _Model(BaseModel):
    name: str


class _Models(BaseModel):
    models: list[_Model]


@dataclass(frozen=True)
class OllamaLlm:
    base_url: str
    model: str
    timeout: float
    num_ctx: int
    http: Http = field(default=send)

    def ask(self, request: LlmRequest) -> LlmAnswer:
        body = {
            "model": self.model,
            "stream": False,
            "format": request.schema,
            # A model that repeats a line can run until the timeout; the limit ends it.
            "options": {
                "temperature": 0,
                "num_ctx": self.num_ctx,
                "num_predict": request.max_tokens,
            },
            "think": False,
            "messages": _messages(request),
        }
        attributes = {
            "llm.model": self.model,
            "llm.caller": request.caller.value,
            "gen_ai.provider.name": "ollama",
        }
        with tracer.start_as_current_span("llm", attributes=attributes):
            url = f"{self.base_url}/api/chat"
            reply = exchange(self.http, url, body, self.timeout, _Reply)
            text = reply.message.content
            if reply.done_reason != "stop" or not text:
                raise LlmIncomplete(f"{self.model}: {reply.done_reason}")
        return LlmAnswer(text, self.model, reply.prompt_eval_count, None, reply.eval_count)

    def check(self) -> None:
        reply = exchange(self.http, f"{self.base_url}/api/tags", None, self.timeout, _Models)
        if self.model not in [model.name for model in reply.models]:
            raise LlmUnavailable(f"{self.base_url} does not have the model {self.model}")


def _messages(request: LlmRequest) -> list[dict[str, object]]:
    user: dict[str, object] = {"role": "user", "content": request.prompt}
    if request.image is not None:
        user["images"] = [base64.b64encode(request.image.data).decode()]
    return [{"role": "system", "content": request.system}, user] if request.system else [user]
