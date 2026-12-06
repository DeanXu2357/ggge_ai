"""Make the terrain icon templates from the user's rulings of the tap mark.

Usage: uv run python scripts/extract_terrain_templates.py data/labeled assets/templates/mapparser/terrain

Each ruled terrain box gives one crop for each icon, at the icon slots of 'tap_mark.py'
from the tip that the parser finds. A crop keeps only the pixels that are bright enough for
an icon. The icon is a few pixels off its slot in some frames, so each crop moves by up to
ICON_SEARCH pixels to fit one reference crop of its terrain. The reference is the crop whose
place is nearest to the median place, so one crop that is off its slot does not move the
template.
The template of a terrain is white where more than half of its crops are bright.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.mapparser.border import read_border
from ggge_ai_2.mapparser.lattice import read_lattice
from ggge_ai_2.mapparser.region import read_region
from ggge_ai_2.mapparser.tap_mark import (
    ICON_CENTER_Y,
    ICON_PITCH,
    ICON_SEARCH,
    ICON_SIZE,
    find_tip,
    icon_overlap,
    icon_pixels,
)
from ggge_ai_2.mapparser.topview import top_view
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions


def main(labeled: Path, out: Path) -> None:
    crops: dict[str, list[np.ndarray]] = defaultdict(list)
    for line in (labeled / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        mark = row.get("tap_mark")
        if not mark or mark["terrain"] is None:
            continue
        read = cv2.imread(str(labeled / "frames" / row["file"]))
        assert read is not None, row["id"]
        image = np.asarray(read)
        lattice = read_lattice(image)
        assert lattice is not None, row["id"]
        found = [element for detector in DETECTORS for element in detector.detect(image)]
        rects = DefinitionScreenModel(load_definitions(SCREENS)).judge(found).occlusion
        region = read_region(lattice, rects, read_border(top_view(image, lattice, rects)))
        tip = find_tip(image, lattice, region)
        if tip is None:
            print(f"{row['id']}: no tip, skipped")
            continue
        count = len(mark["terrain"])
        width, height = ICON_SIZE
        for slot, terrain in enumerate(mark["terrain"]):
            x = tip[0] + (slot - (count - 1) / 2) * ICON_PITCH
            y = tip[1] + ICON_CENTER_Y
            left = int(round(x - width / 2)) - ICON_SEARCH
            top = int(round(y - height / 2)) - ICON_SEARCH
            right, bottom = left + width + 2 * ICON_SEARCH, top + height + 2 * ICON_SEARCH
            crops[terrain].append(icon_pixels(image[top:bottom, left:right]))
    out.mkdir(parents=True, exist_ok=True)
    for terrain, items in sorted(crops.items()):
        places = np.array([_place(item, _middle(items[0])) for item in items])
        distance = np.abs(places - np.median(places, axis=0)).sum(axis=1)
        reference = _middle(items[int(distance.argmin())])
        width, height = ICON_SIZE
        fitted: list[np.ndarray] = []
        for item in items:
            x, y = _place(item, reference)
            fitted.append(item[y : y + height, x : x + width])
        template = np.mean(fitted, axis=0) > 0.5
        cv2.imwrite(str(out / f"{terrain}.png"), template.astype(np.uint8) * 255)
        print(f"{terrain}: {len(items)} crops")


def _middle(item: np.ndarray) -> np.ndarray:
    width, height = ICON_SIZE
    return item[ICON_SEARCH : ICON_SEARCH + height, ICON_SEARCH : ICON_SEARCH + width]


def _place(item: np.ndarray, reference: np.ndarray) -> tuple[int, int]:
    """Return the top left pixel where the crop fits the reference best."""
    x, y = cv2.minMaxLoc(icon_overlap(item, reference))[3]
    return x, y


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
