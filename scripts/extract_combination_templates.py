"""Make the section header templates of the '組合資訊' tab from the labeled frames.

Usage: uv run python scripts/extract_combination_templates.py data/labeled assets/templates

Each template is the gray patch of a frame that shows the header whole.
"""

import sys
from pathlib import Path

import cv2

from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.weapon_list import HEADER_BAR_X, HEADER_BOX

# The section: the frame, the top row of the blue bar of the header.
HEADERS = {
    "modifier_effects": ("00526_00726.38.jpg", 246),
    "mech_tags": ("00526_00726.38.jpg", 391),
    "pilot_tags": ("00526_00726.38.jpg", 606),
    "mech_series": ("00526_00726.38.jpg", 822),
    "pilot_series": ("00528_00728.41.jpg", 565),
    "mech_properties": ("00528_00728.41.jpg", 785),
}


def main(labeled: Path, out: Path) -> None:
    left, up, right, down = HEADER_BOX
    for section, (name, top) in HEADERS.items():
        image = cv2.imread(str(labeled / "frames" / name))
        assert image is not None, name
        shifts, missing = block_shifts(image, frozenset({ReadingBlock.COMBINATION_INFO}))
        assert not missing, name
        x = HEADER_BAR_X + shifts[ReadingBlock.COMBINATION_INFO]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        patch = gray[top + up : top + down, x + left : x + right]
        path = out / "unitdetailparser" / f"combinationheader_{section}.png"
        assert cv2.imwrite(str(path), patch), path


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
