"""Make the templates of the weapon and skill survey from the drafted cases.

Usage: uv run python scripts/extract_weapon_skill_templates.py data assets/templates

The title and the legend of '武裝詳情' are the HSV value channel of one drafted frame. Each
list header is the gray patch of the first frame that shows it whole. Each ruled weapon
value, skill level and SP cost gives the label of each glyph; the glyphs of each label are
averaged for each font. A value whose glyph count differs from its ruled text is skipped
and printed.
"""

import json
import sys
from pathlib import Path

from collections import defaultdict

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import value
from ggge_ai_2.interpreter.elements.weapon_info import LEGEND_BOX, TITLE_BOX
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.glyphs import crop, glyph_boxes, glyph_image, ink_mask, ink_score
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.weapon_list import (
    HEADER_BAR_X,
    HEADER_BOX,
    SP,
    SP_WHITE,
    TITLE,
    _table_columns,
)

Glyphs = dict[str, dict[str, list[np.ndarray]]]
NAMES = {"-": "dash", "%": "percent"}


def collect(
    glyphs: Glyphs,
    font: str,
    mask: np.ndarray | None,
    text: str,
    where: str,
    split: bool = True,
) -> None:
    labels = [NAMES.get(char, char) for char in text]
    boxes = [] if mask is None else glyph_boxes(mask, split)
    if len(boxes) != len(labels):
        print(f"skip {where}: {len(boxes)} glyphs for {text}")
        return
    for box, label in zip(boxes, labels, strict=True):
        glyphs[font][label].append(glyph_image(mask, box).astype(np.float32))


def list_glyphs(glyphs: Glyphs, image: np.ndarray, ruling: dict, where: str) -> None:
    dx = block_shifts(image, frozenset({ReadingBlock.MECH_PARAMETERS}))[0][
        ReadingBlock.MECH_PARAMETERS
    ]
    for card in ruling["weapons"]:
        columns = _table_columns(image, card["top"], card["bottom"], dx)
        if columns is None:
            print(f"skip {where} card {card['top']}: no table")
            continue
        for name in ("power", "en"):
            mask = ink_mask(ink_score(crop(image, columns[name])))
            collect(glyphs, "weapon", mask, str(card[name]), f"{where} {name}")
        mask = ink_mask(ink_score(crop(image, columns["range"])))
        collect(glyphs, "weapon", mask, card["range"].replace("-", ""), f"{where} range", False)
    for card in ruling["skills"]:
        if card["level"] is not None:
            left, up, right, down = TITLE
            box = (left + dx, card["top"] + up, right + dx, card["top"] + down)
            mask = ink_mask(ink_score(crop(image, box)))
            assert mask is not None, where
            text = f"LV{card['level']}"
            boxes = glyph_boxes(mask, split=False)[-len(text) :]
            for glyph, label in zip(boxes, text, strict=True):
                glyphs["skill"][label].append(glyph_image(mask, glyph).astype(np.float32))
        if card["sp"] is not None:
            left, up, right, down = SP
            area = crop(image, (left + dx, card["top"] + up, right + dx, card["top"] + down))
            mask = ((area.min(axis=2) >= SP_WHITE) * 255).astype(np.uint8)
            collect(glyphs, "sp", mask, f"SP{card['sp']}", f"{where} sp")


def header_patches(image: np.ndarray, ruling: dict, headers: dict[str, np.ndarray]) -> None:
    dx = block_shifts(image, frozenset({ReadingBlock.MECH_PARAMETERS}))[0][
        ReadingBlock.MECH_PARAMETERS
    ]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    left, up, right, down = HEADER_BOX
    x = HEADER_BAR_X + dx
    for header in ruling["headers"]:
        top = header["top"]
        headers.setdefault(header["section"], gray[top + up : top + down, x + left : x + right])

WEAPON_INFO_CASE = "v2tab20261126-info-w1"


def main(data: Path, out: Path) -> None:
    frames = {}
    rows = []
    for line in (data / "drafted" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            row = json.loads(line)
            frames[row["id"]] = data / row["frame"]
            rows.append(row)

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

    parser = out / "unitdetailparser"
    glyphs: Glyphs = defaultdict(lambda: defaultdict(list))
    headers: dict[str, np.ndarray] = {}
    for row in rows:
        if row.get("weapon_skill_list") is not None:
            image = load(row["id"])
            list_glyphs(glyphs, image, row["weapon_skill_list"], row["id"])
            header_patches(image, row["weapon_skill_list"], headers)
    for section, patch in headers.items():
        cv2.imwrite(str(parser / f"header_{section}.png"), patch)
    for font, labels in glyphs.items():
        for label, images in labels.items():
            mean = np.mean(images, axis=0).round().astype(np.uint8)
            cv2.imwrite(str(parser / f"{font}_{label}.png"), mean)
            print(f"{font}_{label}: {len(images)} samples")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
