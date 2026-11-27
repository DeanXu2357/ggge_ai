from __future__ import annotations

# Simplified forms of characters that the text of this game uses in their Traditional form.
# The list is not complete: it holds the forms that a vision model gave in place of the
# game text, and the common forms of the same words.
SIMPLIFIED = frozenset(
    "们这个为发动击损伤减级机体战斗时对敌驾驶员弹药场胜门选择详范围应载阵"
    "复强两状态单设无属类远离尽数据线钢导装备护卫进过会头实开关号变"
    "联军纪圣额标签览"
)


def has_simplified(text: str) -> bool:
    return any(char in SIMPLIFIED for char in text)
