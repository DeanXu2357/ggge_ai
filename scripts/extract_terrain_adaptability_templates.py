"""Make the templates of '地形適性' and of the faction label from the user's rulings.

Usage: uv run python scripts/extract_terrain_adaptability_templates.py data/labeled OUT_DIR

OUT_DIR is 'assets/templates/unitdetailparser'. The template of a symbol is the mean of the
gray crops of its slots. The template of a label is the gray crop of the first ruled frame
without the cutout shift.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import FactionLabel, ReadingBlock
from ggge_ai_2.unitdetailparser.glyphs import crop
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.terrain import GRADES, SLOTS, SYMBOL, slot_box

# The label box of each kind, in pixels of a frame without the cutout shift.
LABEL_BOXES = {
    FactionLabel.PLAYER: (1124, 402, 1278, 428),
    FactionLabel.ENEMY: (1124, 334, 1278, 360),
}


def main(labeled: Path, out: Path) -> None:
    symbols: dict[str, list[np.ndarray]] = defaultdict(list)
    labels: dict[FactionLabel, np.ndarray] = {}
    names = {grade: name for name, grade in GRADES.items()}
    for line in (labeled / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("terrain_adaptability") is None:
            continue
        image = cv2.imread(str(labeled / "frames" / row["file"]))
        assert image is not None, row["file"]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        shifts, missing = block_shifts(image, frozenset({ReadingBlock.TERRAIN_ADAPTABILITY}))
        assert not missing, row["id"]
        dx = shifts[ReadingBlock.TERRAIN_ADAPTABILITY]
        for slot, terrain in enumerate(SLOTS):
            name = names[row["terrain_adaptability"]["grades"][terrain.value]]
            symbols[name].append(crop(gray, slot_box(SYMBOL, slot, dx)).astype(np.float32))
        label = FactionLabel(row["faction_label"])
        if label not in labels and dx == 0:
            labels[label] = crop(gray, LABEL_BOXES[label])
    for name, crops in sorted(symbols.items()):
        mean = np.rint(np.mean(crops, axis=0)).astype(np.uint8)
        cv2.imwrite(str(out / f"adaptability_{name}.png"), mean)
        print(f"{name}: {len(crops)} crops")
    for label, image in labels.items():
        cv2.imwrite(str(out / f"faction_{label.name.lower()}.png"), image)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
