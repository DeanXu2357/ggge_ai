"""The texts of the battle menu, the game title and the download progress screen."""

from __future__ import annotations

from ggge_ai_2.screenmodel.contract import Rect

# The box of each text, in pixels of the labeled frames.
BATTLE_MENU_TITLE_BOX: Rect = (1096, 71, 1266, 115)
BATTLE_MENU_GIVE_UP_BOX: Rect = (440, 829, 512, 868)
BATTLE_MENU_RETRY_BOX: Rect = (716, 830, 788, 868)
GAME_TITLE_MENU_BOX: Rect = (256, 42, 328, 80)
GAME_TITLE_DATA_SYNC_BOX: Rect = (495, 41, 633, 80)
# The dots after 'Downloading' move, so the box ends before them.
DOWNLOAD_LABEL_BOX: Rect = (629, 915, 845, 963)
DOWNLOAD_NOTE_BOX: Rect = (676, 1014, 1656, 1050)
