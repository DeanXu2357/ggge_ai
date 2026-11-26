"""Make the templates of the weapon and skill survey from the drafted cases.

Usage: uv run python scripts/extract_weapon_skill_templates.py data assets/templates

The title and the legend of '武裝詳情' are the HSV value channel of one drafted frame.
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import value
from ggge_ai_2.interpreter.elements.weapon_info import LEGEND_BOX, TITLE_BOX

WEAPON_INFO_CASE = "v2tab20261126-info-w1"


def main(data: Path, out: Path) -> None:
    frames = {}
    for line in (data / "drafted" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            row = json.loads(line)
            frames[row["id"]] = data / row["frame"]

    def load(case: str) -> np.ndarray:
        image = cv2.imread(str(frames[case]))
        assert image is not None, case
        return image

    interpreter = out / "interpreter"
    info = load(WEAPON_INFO_CASE)
    for name, (left, top, right, bottom) in {
        "weapon_info_title": TITLE_BOX,
        "weapon_info_legend": LEGEND_BOX,
    }.items():
        cv2.imwrite(str(interpreter / f"{name}.png"), value(info[top:bottom, left:right]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
