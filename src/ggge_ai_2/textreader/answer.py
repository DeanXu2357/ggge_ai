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
    TextKind.LOGO: (
        "這張圖是手機遊戲『SD鋼彈 G世代 永恆』畫面上的一個作品標誌。"
        "由上到下逐行抄錄標誌上看得到的文字，每一行是 lines 的一個元素。"
    ),
}
RULES = (
    "只用繁體中文，字形照畫面，不要改成簡體字，不要翻譯、改寫、補字或解釋。"
    "英文字母、數字與符號照畫面原樣保留，例如 EX、%、&、【】、()。"
)


LOGO_RULES = (
    "文字可能是日文、英文或數字，照標誌上的字形與語言抄錄，不要翻譯成中文。"
    "只寫看得到的字，不要從作品名稱的知識補字，不要解釋。"
    "看不到任何文字時，lines 是空的陣列。"
)


CHINESE_NAME = (
    "下面是手機遊戲『SD鋼彈 G世代 永恆』一個作品標誌上的文字。"
    "寫出這個作品的繁體中文名稱，用台灣的譯名，放進 lines 的唯一一個元素。"
    "不要用簡體字或日文字，不要解釋。沒有中文譯名的英文與數字照原樣保留。\n"
)


class Answer(BaseModel):
    lines: list[str]


def prompt(kind: TextKind) -> str:
    return PROMPTS[kind] + (LOGO_RULES if kind is TextKind.LOGO else RULES)


def chinese_prompt(lines: tuple[str, ...]) -> str:
    return CHINESE_NAME + "\n".join(lines)


def chinese_name(content: str, model: str) -> str | None:
    """Return the one name of the answer, or None when the contract rejects the answer."""
    kept = answer_lines(content, model, TextKind.NAME)
    if kept is None:
        return None
    if len(kept) != 1:
        log.warning("chinese name out of shape", extra={"model": model, "lines": kept})
        return None
    return kept[0]


def answer_lines(content: str, model: str, kind: TextKind) -> tuple[str, ...] | None:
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
    if kind is not TextKind.LOGO and any(has_foreign_form(line) for line in kept):
        log.warning(
            "text answer has a simplified or japanese form",
            extra={"model": model, "lines": kept},
        )
        return None
    return kept
