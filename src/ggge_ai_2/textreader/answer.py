"""The prompt and the answer rules that every text reader shares."""

from __future__ import annotations

import logging

from pydantic import BaseModel, ValidationError

from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.foreign_forms import has_foreign_form

log = logging.getLogger(__name__)

SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": {"type": "string"}}},
    "required": ["lines"],
    "additionalProperties": False,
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


class Answer(BaseModel):
    lines: list[str]


def prompt(kind: TextKind) -> str:
    return PROMPTS[kind] + RULES


def answer_lines(content: str, model: str) -> tuple[str, ...] | None:
    """Return the text lines of the answer, or None when the contract rejects the answer."""
    try:
        answer = Answer.model_validate_json(content)
    except ValidationError:
        log.warning("text answer out of schema", extra={"model": model})
        return None
    kept = tuple(line.strip() for line in answer.lines if line.strip())
    if not kept:
        log.warning("text answer has no line", extra={"model": model})
        return None
    if any(has_foreign_form(line) for line in kept):
        log.warning(
            "text answer has a simplified or japanese form",
            extra={"model": model, "lines": kept},
        )
        return None
    return kept
