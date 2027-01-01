from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
from pydantic import BaseModel, ValidationError

from ggge_ai_2.interpreter.contract import Screen, Situation
from ggge_ai_2.interpreter.llm_prompt import POWER_SAVE
from ggge_ai_2.llm.contract import Llm, LlmCaller, LlmImage, LlmIncomplete, LlmRequest
from ggge_ai_2.stream.contract import Frame

log = logging.getLogger(__name__)

MAX_TOKENS = 1024

ANSWER_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "screen": {"type": "string"},
    },
    "required": ["reason", "screen"],
    "additionalProperties": False,
}


class Answer(BaseModel):
    reason: str
    screen: str


@dataclass(frozen=True)
class LlmInterpreter:
    llm: Llm
    system: str
    width: int = 1170

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        request = LlmRequest(
            LlmCaller.INTERPRETER,
            "Candidate screens: " + ", ".join(sorted(c.value for c in candidates - POWER_SAVE)),
            ANSWER_SCHEMA,
            MAX_TOKENS,
            self.system,
            LlmImage("image/jpeg", self._encode(frame)),
        )
        # 'LlmUnavailable' goes to the loop. None would tell it that no known screen shows, and
        # the recovery then taps the screen.
        try:
            reply = self.llm.ask(request)
        except LlmIncomplete as error:
            log.warning(
                "llm answer incomplete", extra={"frame_seq": frame.seq, "error": str(error)}
            )
            return None
        try:
            answer = Answer.model_validate_json(reply.text)
        except ValidationError:
            log.warning(
                "llm answer unreadable", extra={"frame_seq": frame.seq, "model": reply.model}
            )
            return None
        log.info(
            "llm answer",
            extra={
                "frame_seq": frame.seq,
                "model": reply.model,
                "screen": answer.screen,
                "reason": answer.reason,
                "cache_read_input_tokens": reply.cached_tokens,
                "input_tokens": reply.input_tokens,
            },
        )
        if answer.screen not in Screen or answer.screen in POWER_SAVE:
            return None
        return Situation(frame.seq, Screen(answer.screen))

    def _encode(self, frame: Frame) -> bytes:
        h, w = frame.image.shape[:2]
        size = (self.width, round(h * self.width / w))
        small = cv2.resize(frame.image, size, interpolation=cv2.INTER_AREA)
        ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise ValueError("JPEG encoding failed")
        return jpeg.tobytes()
