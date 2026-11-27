"""Make the templates of '裝置一覽' from the labeled cases.

Usage: uv run python scripts/extract_mech_property_templates.py data assets/templates

The title and the frame corner are the HSV value channel of one labeled frame.
"""

import json
import sys
from pathlib import Path

import cv2

from ggge_ai_2.interpreter.elements.mech_property_list import CORNER_BOX, TITLE_BOX
from ggge_ai_2.interpreter.elements.region import value

MECH_PROPERTY_CASE = "v2ab20261127-device_open"


def main(data: Path, out: Path) -> None:
    rows = [
        json.loads(line)
        for line in (data / "labeled" / "cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    frame = next(row["file"] for row in rows if row["id"] == MECH_PROPERTY_CASE)
    image = cv2.imread(str(data / "labeled" / "frames" / frame))
    assert image is not None, frame
    for name, (left, top, right, bottom) in {
        "mech_property_list_title": TITLE_BOX,
        "mech_property_list_corner": CORNER_BOX,
    }.items():
        cv2.imwrite(str(out / "interpreter" / f"{name}.png"), value(image[top:bottom, left:right]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
