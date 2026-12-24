from __future__ import annotations

import base64
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import anthropic
import cv2
import numpy as np
from anthropic.types import ImageBlockParam, TextBlockParam
from opentelemetry import trace

from ggge_ai_2.textreader.answer import (
    SCHEMA,
    answer_lines,
    chinese_name,
    chinese_prompt,
    prompt,
)
from ggge_ai_2.textreader.contract import TextKind

log = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

# The thinking of the model counts toward this limit, so it is far above the longest text.
MAX_TOKENS = 4096


@dataclass(frozen=True)
class ClaudeTextReader:
    client: anthropic.Anthropic
    model: str

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("PNG encoding failed")
        picture: ImageBlockParam = {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": base64.standard_b64encode(png.tobytes()).decode(),
            },
        }
        return self._ask(
            [picture, {"type": "text", "text": prompt(kind)}],
            lambda content: answer_lines(content, self.model, kind),
        )

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return self._ask(
            [{"type": "text", "text": chinese_prompt(lines)}],
            lambda content: chinese_name(content, self.model),
        )

    def _ask[Kept](
        self,
        parts: list[ImageBlockParam | TextBlockParam],
        keep: Callable[[str], Kept | None],
    ) -> Kept | None:
        """Return what 'keep' keeps of the answer, or None without a whole answer."""
        start = time.monotonic()
        attributes = {"llm.model": self.model, "llm.caller": "text_reader"}
        try:
            with tracer.start_as_current_span("llm", attributes=attributes):
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=MAX_TOKENS,
                    output_config={
                        "effort": "low",
                        "format": {"type": "json_schema", "schema": SCHEMA},
                    },
                    messages=[{"role": "user", "content": parts}],
                )
        except anthropic.APIError as error:
            log.warning(
                "text read failed",
                extra={"model": self.model, "error": type(error).__name__},
            )
            return None
        content = next((block.text for block in response.content if block.type == "text"), None)
        if response.stop_reason != "end_turn" or content is None:
            log.warning(
                "text answer incomplete",
                extra={"model": self.model, "stop_reason": response.stop_reason},
            )
            return None
        kept = keep(content)
        if kept is None:
            return None
        log.info(
            "text read",
            extra={
                "model": self.model,
                "seconds": round(time.monotonic() - start, 2),
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
        )
        return kept
