from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

from ggge_ai_2.llm.contract import Llm, LlmAnswer, LlmCaller, LlmError, LlmImage, LlmRequest
from ggge_ai_2.textreader.answer import (
    SCHEMA,
    answer_lines,
    chinese_name,
    chinese_prompt,
    prompt,
)
from ggge_ai_2.textreader.contract import TextKind

log = logging.getLogger(__name__)

# The longest text of the labeled cases is 6 lines of about 20 characters.
MAX_TOKENS = 400


@dataclass(frozen=True)
class LlmTextReader:
    llm: Llm

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("PNG encoding failed")
        return self._ask(
            prompt(kind),
            LlmImage("image/png", png.tobytes()),
            lambda answer: answer_lines(answer.text, answer.model, kind),
        )

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return self._ask(
            chinese_prompt(lines), None, lambda answer: chinese_name(answer.text, answer.model)
        )

    def _ask[Kept](
        self, text: str, image: LlmImage | None, keep: Callable[[LlmAnswer], Kept | None]
    ) -> Kept | None:
        """Return what 'keep' keeps of the answer, or None without a whole answer."""
        start = time.monotonic()
        request = LlmRequest(LlmCaller.TEXT_READER, text, SCHEMA, MAX_TOKENS, image=image)
        try:
            answer = self.llm.ask(request)
        except LlmError as error:
            log.warning("text read failed", extra={"error": str(error)})
            return None
        kept = keep(answer)
        if kept is None:
            return None
        log.info(
            "text read",
            extra={
                "model": answer.model,
                "seconds": round(time.monotonic() - start, 2),
                "input_tokens": answer.input_tokens,
                "output_tokens": answer.output_tokens,
            },
        )
        return kept
