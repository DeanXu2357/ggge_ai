from __future__ import annotations

# Simplified Chinese and Japanese forms of characters that the text of this game uses in their
# Traditional form. The lists are not complete: they hold the forms that a vision model gave
# in place of the game text, and the common forms of the same words.
SIMPLIFIED = frozenset(
    "们这个为发动击损伤减级机体战斗时对敌驾驶员弹药场胜门选择详范围应载阵"
    "复强两状态单设无属类远离尽数据线钢导装备护卫进过会头实开关号变"
    "联军纪圣额标签览"
)
JAPANESE = frozenset(
    "撃戦闘応対発弾単変関気経続実転軽両数様総継斉帯険験処歩竜鉄読伝価広拡図歴労録"
    "剤圧囲検増担団遅独売払弁満来乱覧涙礼霊齢恋黒円駅栄与当灯万"
)


def has_foreign_form(text: str) -> bool:
    return any(char in SIMPLIFIED or char in JAPANESE for char in text)
