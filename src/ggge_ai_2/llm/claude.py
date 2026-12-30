from __future__ import annotations

import base64
from dataclasses import dataclass

import anthropic
from anthropic.types import ImageBlockParam, TextBlockParam
from opentelemetry import trace

from ggge_ai_2.llm.contract import LlmAnswer, LlmIncomplete, LlmRequest, LlmUnavailable

tracer = trace.get_tracer(__name__)

# The API counts the thinking of the model toward the limit of the answer.
THINKING_TOKENS = 4096


@dataclass(frozen=True)
class ClaudeLlm:
    client: anthropic.Anthropic
    model: str

    def ask(self, request: LlmRequest) -> LlmAnswer:
        # Without a key, the SDK raises an error that is not an 'APIError'.
        self.check()
        system: list[TextBlockParam] = []
        if request.system:
            system.append(
                {"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}
            )
        attributes = {"llm.model": self.model, "llm.caller": request.caller.value}
        with tracer.start_as_current_span("llm", attributes=attributes):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=THINKING_TOKENS + request.max_tokens,
                    system=system,
                    output_config={
                        "effort": "low",
                        "format": {"type": "json_schema", "schema": dict(request.schema)},
                    },
                    messages=[{"role": "user", "content": _parts(request)}],
                )
            except anthropic.APIError as error:
                raise LlmUnavailable(f"{self.model}: {type(error).__name__}: {error}") from error
            text = next((block.text for block in response.content if block.type == "text"), None)
            if response.stop_reason != "end_turn" or text is None:
                raise LlmIncomplete(f"{self.model}: {response.stop_reason}")
        usage = response.usage
        return LlmAnswer(
            text,
            self.model,
            usage.input_tokens,
            usage.cache_read_input_tokens,
            usage.output_tokens,
        )

    def check(self) -> None:
        if self.client.api_key is None:
            raise LlmUnavailable(f"{self.model}: ANTHROPIC_API_KEY is not set")


def _parts(request: LlmRequest) -> list[ImageBlockParam | TextBlockParam]:
    text: TextBlockParam = {"type": "text", "text": request.prompt}
    if request.image is None:
        return [text]
    image: ImageBlockParam = {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": request.image.media_type,
            "data": base64.b64encode(request.image.data).decode(),
        },
    }
    return [image, text]
