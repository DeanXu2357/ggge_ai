"""Make the glyph templates of the unit detail pages from the user's rulings.

Usage: uv run python scripts/extract_unit_detail_templates.py data/labeled assets/templates/unitdetailparser

Each ruled number gives the label of each glyph: the mark of its kind ('raise' for ▲,
'plus' for +), then its digits. A card level starts with 'L' and 'V'. The glyphs of each
label are averaged for each font. A number whose glyph count differs from its ruled text
is skipped and printed. The label of each block is averaged over the frames that show the
block.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import PilotState, ReadingBlock
from ggge_ai_2.unitdetailparser.shown import LABELS
from ggge_ai_2.unitdetailparser.summary import MECH_POWER, MP, PILOT_POWER, damage_mask, state_mask
from ggge_ai_2.unitdetailparser.glyphs import (
    DIGITS_FROM,
    Box,
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    ink_score,
    white_score,
)
from ggge_ai_2.unitdetailparser.tabs import (
    MECH_LEVEL,
    MECH_ROWS,
    PILOT_LEVEL,
    PILOT_ROWS,
    TOTAL_POWER,
    row_box,
)

MARKS = {"raised_total": ["raise"], "bonus": ["plus"], "total": []}

Glyphs = dict[str, dict[str, list[np.ndarray]]]


def collect(
    glyphs: Glyphs,
    font: str,
    mask: np.ndarray | None,
    labels: list[str],
    where: str,
    split: bool = True,
) -> None:
    boxes = [] if mask is None else glyph_boxes(mask, split)
    if len(boxes) != len(labels):
        print(f"skip {where}: {len(boxes)} glyphs for {''.join(labels)}")
        return
    for box, label in zip(boxes, labels, strict=True):
        glyphs[font][label].append(glyph_image(mask, box).astype(np.float32))


def parameters(glyphs: Glyphs, image: np.ndarray, block: dict, rows: dict, where: str) -> None:
    for name in rows:
        ruled = block[name]
        labels = MARKS[ruled["kind"]] + list(str(ruled["value"]))
        mask = ink_mask(ink_score(crop(image, row_box(rows, name))))
        collect(glyphs, "column", mask, labels, f"{where} {name}")


def white(
    glyphs: Glyphs, font: str, image: np.ndarray, box: Box, labels: list[str], where: str
) -> None:
    collect(glyphs, font, ink_mask(white_score(crop(image, box))), labels, where)


def main(labeled: Path, out: Path) -> None:
    glyphs: Glyphs = defaultdict(lambda: defaultdict(list))
    states: dict[str, np.ndarray] = {}
    label_crops: dict[ReadingBlock, list[np.ndarray]] = defaultdict(list)
    for line in (labeled / "cases.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        shown = [block for block in ReadingBlock if row.get(block.value) is not None]
        if not shown:
            continue
        gray = cv2.imread(str(labeled / "frames" / row["file"]), cv2.IMREAD_GRAYSCALE)
        assert gray is not None, row["file"]
        for block in shown:
            label_crops[block].append(crop(gray, LABELS[block]).astype(np.float32))
    for line in (labeled / "cases.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        if row.get("mech_parameters") is None:
            continue
        image = cv2.imread(str(labeled / "frames" / row["file"]))
        where = row["id"]
        parameters(glyphs, image, row["mech_parameters"], MECH_ROWS, where)
        parameters(glyphs, image, row["pilot_parameters"], PILOT_ROWS, where)
        white(
            glyphs,
            "power",
            image,
            TOTAL_POWER,
            list(str(row["total_power"])),
            f"{where} total_power",
        )
        for block, box in (("mech_parameters", MECH_LEVEL), ("pilot_parameters", PILOT_LEVEL)):
            level = row[block]["level"]
            if level is not None:
                white(glyphs, "card", image, box, ["L", "V", *str(level)], f"{where} {block} level")
    for line in (labeled / "cases.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        if row.get("mech_condition") is None:
            continue
        image = cv2.imread(str(labeled / "frames" / row["file"]))
        where = row["id"]
        mech, pilot = row["mech_condition"], row["pilot_condition"]
        white(glyphs, "power", image, MECH_POWER, list(str(mech["power"])), f"{where} mech power")
        white(
            glyphs, "power", image, PILOT_POWER, list(str(pilot["power"])), f"{where} pilot power"
        )
        mp = [*str(pilot["mp"]), "slash", *str(pilot["mp_max"])]
        white(glyphs, "mp", image, MP, mp, f"{where} mp")
        damage = list("DAMAGE") + ["plus", *str(pilot["damage"]), "percent"]
        collect(glyphs, "damage", damage_mask(image), damage, f"{where} damage", split=False)
        state = PilotState(pilot["state"]).name.lower()
        if state not in states:
            states[state] = state_mask(image)
    out.mkdir(parents=True, exist_ok=True)
    for block, crops in label_crops.items():
        mean = np.mean(crops, axis=0).round().astype(np.uint8)
        cv2.imwrite(str(out / f"label_{block.value}.png"), mean)
    print("label", {block.value: len(crops) for block, crops in label_crops.items()})
    for state, mask in states.items():
        cv2.imwrite(str(out / f"state_{state}.png"), mask)
    for font, labels in sorted(glyphs.items()):
        for label, images in sorted(labels.items()):
            if font in DIGITS_FROM and label.isdigit():
                continue
            mean = np.mean(images, axis=0).round().astype(np.uint8)
            cv2.imwrite(str(out / f"{font}_{label}.png"), mean)
        print(font, {label: len(images) for label, images in sorted(labels.items())})


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
