"""The parts of the battle menu and the game title."""

from __future__ import annotations

from ggge_ai_2.screenmodel.contract import Rect

SESSION_SCORE = 0.8
# The box of each text, in pixels of the key frames of the run 20261230-131219.
BATTLE_MENU_TITLE_BOX: Rect = (1095, 70, 1266, 116)
BATTLE_MENU_GIVE_UP_BOX: Rect = (417, 826, 536, 872)
BATTLE_MENU_RETRY_BOX: Rect = (693, 826, 812, 872)
GAME_TITLE_MENU_BOX: Rect = (253, 40, 331, 82)
GAME_TITLE_DATA_SYNC_BOX: Rect = (492, 40, 636, 82)
