from __future__ import annotations

import base64
import json
import logging
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np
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

MAX_TOKENS = 400

Post = Callable[[str, bytes, float], bytes]


def _post(url: str, body: bytes, timeout: float) -> bytes:
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


@dataclass(frozen=True)
class OllamaTextReader:
    base_url: str
    model: str
    timeout: float
    num_ctx: int
    post: Post = field(default=_post)

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("PNG encoding failed")
        picture = base64.b64encode(png.tobytes()).decode()
        return self._ask(
            {"role": "user", "content": prompt(kind), "images": [picture]},
            lambda content: answer_lines(content, self.model, kind),
        )

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return self._ask(
            {"role": "user", "content": chinese_prompt(lines)},
            lambda content: chinese_name(content, self.model),
        )

    def _ask[Kept](
        self, message: dict[str, object], keep: Callable[[str], Kept | None]
    ) -> Kept | None:
        """Return what 'keep' keeps of the answer, or None without an answer."""
        body = json.dumps(
            {
                "model": self.model,
                "stream": False,
                "format": SCHEMA,
                # A model that repeats a line can run until the timeout; the cap ends it. The
                # longest text of the labeled cases is 6 lines of about 20 characters.
                "options": {
                    "temperature": 0,
                    "num_ctx": self.num_ctx,
                    "num_predict": MAX_TOKENS,
                },
                "think": False,
                "messages": [message],
            }
        ).encode()
        start = time.monotonic()
        attributes = {
            "llm.model": self.model,
            "llm.caller": "text_reader",
            "gen_ai.provider.name": "ollama",
        }
        try:
            with tracer.start_as_current_span("llm", attributes=attributes):
                raw = self.post(f"{self.base_url}/api/chat", body, self.timeout)
            content = str(json.loads(raw)["message"]["content"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.warning("text read failed", extra={"model": self.model, "error": str(error)})
            return None
        kept = keep(content)
        if kept is None:
            return None
        log.info(
            "text read",
            extra={"model": self.model, "seconds": round(time.monotonic() - start, 2)},
        )
        return kept
