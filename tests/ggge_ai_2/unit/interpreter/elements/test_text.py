"""The text templates against the labeled frames that show the text."""

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.elements import session, stage_select
from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.text import has_text
from ggge_ai_2.screenmodel.contract import Rect
from tests.ggge_ai_2.dataset import cases, load_image

TEXTS = [
    ("text_series_challenge", stage_select.CHALLENGE_BOX, "series_list"),
    ("text_series_history_stage", stage_select.HISTORY_STAGE_BOX, "series_list"),
    ("text_series_roadmap", stage_select.ROADMAP_BOX, "series_stage_info"),
    ("download_label", session.DOWNLOAD_LABEL_BOX, "download_progress"),
    ("download_note", session.DOWNLOAD_NOTE_BOX, "download_progress"),
    ("battle_menu_title", session.BATTLE_MENU_TITLE_BOX, "battle_main_setting"),
    ("game_title_data_sync", session.GAME_TITLE_DATA_SYNC_BOX, "game_title"),
]


@pytest.mark.parametrize(("name", "box", "screen"), TEXTS, ids=[name for name, _, _ in TEXTS])
def test_shows_the_text_only_on_its_screen(name: str, box: Rect, screen: str) -> None:
    found = {
        case.screen
        for case in cases()
        if not case.power_save and has_text(load_image(case), box, name)
    }
    assert found == {screen}


@pytest.mark.parametrize(("name", "box", "screen"), TEXTS, ids=[name for name, _, _ in TEXTS])
def test_template_fills_its_box_and_cuts_no_stroke(name: str, box: Rect, screen: str) -> None:
    left, top, right, bottom = box
    ink = template(name)
    assert ink.shape == (bottom - top, right - left)
    border = np.concatenate([ink[0], ink[-1], ink[:, 0], ink[:, -1]])
    assert np.ptp(border) <= 8
    strokes = cv2.absdiff(ink, np.full_like(ink, int(np.median(border)))) > 60
    assert strokes.any(axis=0).mean() > 0.6
