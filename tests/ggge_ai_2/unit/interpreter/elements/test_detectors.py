from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.screenmodel.contract import ModelElement

DECODED = Path(__file__).resolve().parents[4] / "fixtures" / "decoded"


def test_a_map_frame_gives_no_pilot_panel() -> None:
    # The crop holds the pilot panel region and its margin, from a decoded map frame where
    # the terrain box and the grid lines give the shape of the panel.
    crop = cv2.imread(str(DECODED / "overview_after_tap_8186_x1292_y110.png"))
    assert crop is not None
    image = np.full((1080, 2340, 3), (40, 30, 20), np.uint8)
    image[110 : 110 + crop.shape[0], 1292 : 1292 + crop.shape[1]] = crop

    seen = {found.element for detector in DETECTORS for found in detector.detect(image)}

    assert ModelElement.UNIT_DETAIL_PILOT_PANEL not in seen
