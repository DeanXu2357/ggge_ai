"""The parts of an advertisement: a large picture with the buttons '關閉' and '移動' below it.

The picture changes with each offer, so only the frame and the buttons tell the window. The
buttons have the common shape of the game, and '移動' is the text that no other window has.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from ggge_ai_2.screenmodel.contract import Rect

# The frame gives 1.0 on both captured offers.
AD_FRAME_SCORE = 0.8
AD_FRAME_BOX: Rect = (232, 4, 2139, 925)


class AdButton(StrEnum):
    CLOSE = "close"
    MOVE = "move"


AD_BUTTON_BOXES: Mapping[AdButton, Rect] = {
    AdButton.CLOSE: (800, 925, 1180, 1065),
    AdButton.MOVE: (1185, 925, 1560, 1065),
}
AD_LABEL_BOXES: Mapping[AdButton, Rect] = {
    AdButton.CLOSE: (961, 977, 1030, 1013),
    AdButton.MOVE: (1336, 976, 1406, 1013),
}
