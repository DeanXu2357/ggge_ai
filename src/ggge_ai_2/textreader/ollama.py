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
from pydantic import BaseModel, ValidationError

from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.foreign_forms import has_foreign_form

log = logging.getLogger(__name__)

SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": {"type": "string"}}},
    "required": ["lines"],
}
PROMPTS = {
    TextKind.NAME: (
        "這張圖是手機遊戲『SD鋼彈 G世代 永恆』畫面的一小段，只有一行名稱。"
        "逐字抄錄這一行，放進 lines 的唯一一個元素。"
    ),
    TextKind.TEXT: (
        "這張圖是手機遊戲『SD鋼彈 G世代 永恆』畫面的一小段說明文字。"
        "依畫面上的換行逐行抄錄，每一行是 lines 的一個元素。"
    ),
    TextKind.CHIP: (
        "這張圖是手機遊戲『SD鋼彈 G世代 永恆』畫面的一個標籤，"
        "左邊小框裡是一個英文詞，右邊是一段文字。"
        "lines 剛好放兩個元素：第一個是左邊小框裡的英文詞，第二個是右邊的文字。"
    ),
}
RULES = (
    "只用繁體中文，字形照畫面，不要改成簡體字，不要翻譯、改寫、補字或解釋。"
    "英文字母、數字與符號照畫面原樣保留，例如 EX、%、&、【】、()。"
)

MAX_TOKENS = 400

Post = Callable[[str, bytes, float], bytes]


class Answer(BaseModel):
    lines: list[str]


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
                "messages": [
                    {
                        "role": "user",
                        "content": PROMPTS[kind] + RULES,
                        "images": [base64.b64encode(png.tobytes()).decode()],
                    }
                ],
            }
        ).encode()
        start = time.monotonic()
        try:
            raw = self.post(f"{self.base_url}/api/chat", body, self.timeout)
            content = str(json.loads(raw)["message"]["content"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.warning("text read failed", extra={"model": self.model, "error": str(error)})
            return None
        try:
            answer = Answer.model_validate_json(content)
        except ValidationError:
            log.warning("text answer out of schema", extra={"model": self.model})
            return None
        kept = tuple(line.strip() for line in answer.lines if line.strip())
        if not kept:
            log.warning("text answer has no line", extra={"model": self.model})
            return None
        if any(has_foreign_form(line) for line in kept):
            log.warning(
                "text answer has a simplified or japanese form",
                extra={"model": self.model, "lines": kept},
            )
            return None
        log.info(
            "text read",
            extra={"model": self.model, "seconds": round(time.monotonic() - start, 2)},
        )
        return kept
