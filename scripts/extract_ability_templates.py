"""Make the templates of the ability and mech property survey from the labeled frames.

Usage: uv run python scripts/extract_ability_templates.py data assets/templates

Each section header is the gray patch of a labeled frame that shows it whole. Each chip kind
is the gray patch of the kind word. The title of '裝置一覽' is a gray patch of 'device_open'.
Only the PNG frames are used: the recording frames have false shadows.
"""

import sys
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.ability_list import CHIP_KIND, CHIP_ROWS
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.shown import LABELS, block_shifts
from ggge_ai_2.unitdetailparser.weapon_list import HEADER_BAR_X, HEADER_BOX

FRAMES = Path("labeled") / "frames"
# The section: the frame, the top row of the blue bar of the header.
HEADERS = {
    "mech_abilities": ("v2ab20261127_ability_0.png", 243),
    "pilot_abilities": ("v2ab20261127_ability_0.png", 837),
    "optional_parts": ("v2ab20261127_ability_6.png", 648),
}
# The chip kind: the frame, the top row of the description panel under the chip.
CHIPS = {
    "series": ("v2ab20261127_ability_3.png", 230),
    "tag": ("v2ab20261127_ability_4.png", 287),
}
DEVICE_OPEN = "v2ab20261127_device_open.png"


def gray_frame(data: Path, name: str) -> tuple[np.ndarray, int]:
    image = cv2.imread(str(data / FRAMES / name))
    assert image is not None, name
    shifts, _ = block_shifts(image, frozenset({ReadingBlock.WEAPON_SKILL_LIST}))
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), shifts.get(ReadingBlock.WEAPON_SKILL_LIST, 0)


def main(data: Path, out: Path) -> None:
    parser = out / "unitdetailparser"
    for section, (name, top) in HEADERS.items():
        gray, dx = gray_frame(data, name)
        left, up, right, down = HEADER_BOX
        x = HEADER_BAR_X + dx
        patch = gray[top + up : top + down, x + left : x + right]
        cv2.imwrite(str(parser / f"abilityheader_{section}.png"), patch)
    for kind, (name, panel_top) in CHIPS.items():
        gray, dx = gray_frame(data, name)
        left, right = CHIP_KIND
        up, down = CHIP_ROWS
        patch = gray[panel_top + up : panel_top + down, left + dx : right + dx]
        cv2.imwrite(str(parser / f"chip_{kind}.png"), patch)
    image = cv2.imread(str(data / FRAMES / DEVICE_OPEN))
    assert image is not None
    left, top, right, bottom = LABELS[ReadingBlock.MECH_PROPERTY_LIST]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    cv2.imwrite(str(parser / "label_mech_property_list.png"), gray[top:bottom, left:right])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
