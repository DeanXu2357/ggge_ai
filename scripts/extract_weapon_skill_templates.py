"""Make the templates of the weapon and skill survey from the labeled and drafted cases.

Usage: uv run python scripts/extract_weapon_skill_templates.py data assets/templates

The title and the legend of '武裝詳情' are the HSV value channel of one labeled frame. Each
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
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.glyphs import (
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    ink_score,
    templates,
)
from ggge_ai_2.unitdetailparser.shown import LABELS, block_shifts
from ggge_ai_2.unitdetailparser.weapon_info import (
    DAMAGE,
    GRID,
    HEADERS,
    ICON_DARK,
    ICON_SIZE,
    CELL_INSET,
    LEVEL,
    LEVEL_WHITE,
    TABLE_BAND_ROWS,
    TABLE_NAMES,
    TARGET_LABEL,
    TARGET_VALUE,
    VALUE_ROWS,
    grid_size,
    text_ink,
)
from ggge_ai_2.unitdetailparser.weapon_list import column_centers as clusters
from ggge_ai_2.unitdetailparser.weapon_list import (
    HEADER_BAR_X,
    HEADER_BOX,
    SP,
    SP_WHITE,
    TITLE,
    table_columns,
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
        columns = table_columns(image, card["top"], card["bottom"], dx)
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
# The sections that show only '無'.
NONE_CASES = (("v2tab20261126-info-w3", "effect"), ("v2tab20261126-info-w4", "limit"))
# The section headers: the case of the frame, the top row of the header text.
SECTION_CASES = {
    "effect": ("v2tab20261126-info-w1", 449),
    "limit": ("v2tab20261126-info-w1", 585),
}
# The labeled frame of the enhance page is the only frame with a 改裝核心 section.
CORE_FRAME = "labeled/frames/00208_00306.75.jpg"
CORE_TOP = 586
DAMAGE_WORDS = {
    "光束": "v2tab20261126-info-w1",
    "特殊": "v2tab20261126-info-w2",
    "物理": "run20261126-171545-107",
}
# Each grid icon: the case of the frame and its cell (column, row).
GRID_ICONS = {
    "use_chevron": ("v2tab20261126-info-w1", (4, 7)),
    "use_triangle": ("v2tab20261126-info-w3", (4, 4)),
    "select": ("v2tab20261126-info-w3", (4, 2)),
}


def reading_rows(data: Path) -> list[tuple[dict, Path]]:
    """Return each row that rules the '武裝、技能' tab or '武裝詳情', with its frame."""
    found: list[tuple[dict, Path]] = []
    for line in (data / "labeled" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("weapon_skill_list") is not None or row.get("weapon_info") is not None:
            found.append((row, data / "labeled" / "frames" / row["file"]))
    for line in (data / "drafted" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            row = json.loads(line)
            found.append((row, data / row["frame"]))
    return found


def ink_bbox(mask: np.ndarray) -> np.ndarray:
    rows, columns = np.nonzero(mask)
    return mask[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]


def info_glyphs(glyphs: Glyphs, image: np.ndarray, ruling: dict, where: str) -> None:
    left, right = TABLE_NAMES
    centers = clusters(
        image[TABLE_BAND_ROWS[0] : TABLE_BAND_ROWS[1], left:right].min(axis=2) > 225, left
    )
    keys = ["range", "power", "en", "hit", "critical", "ammo"][: len(centers)]
    edges = [left, *((a + b) // 2 for a, b in zip(centers, centers[1:])), right]
    for index, key in enumerate(keys):
        mask = ink_mask(
            ink_score(crop(image, (edges[index], VALUE_ROWS[0], edges[index + 1], VALUE_ROWS[1])))
        )
        text = str(ruling[key])
        if key == "range":
            collect(glyphs, "weapon", mask, text.replace("-", ""), f"{where} {key}", False)
        elif key in ("hit", "critical"):
            collect(glyphs, "weapon", mask, f"{text}%", f"{where} {key}", False)
        else:
            collect(glyphs, "weapon", mask, text, f"{where} {key}")
    area = crop(image, LEVEL)
    mask = ((area.min(axis=2) >= LEVEL_WHITE) * 255).astype(np.uint8)
    collect(glyphs, "info", mask, f"LV{ruling['level']}", f"{where} level", False)


def grid_icon(image: np.ndarray, cell: tuple[int, int]) -> np.ndarray:
    left, top, right, bottom = GRID
    area = image[top:bottom, left:right]
    size = grid_size(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY).astype(np.float32))
    side = area.shape[1] / size
    column, row = cell
    inset = CELL_INSET * side
    patch = area[
        round(row * side + inset) : round((row + 1) * side - inset),
        round(column * side + inset) : round((column + 1) * side - inset),
    ]
    dark = ((patch.max(axis=2) < ICON_DARK) * 255).astype(np.uint8)
    return cv2.resize(dark, (ICON_SIZE, ICON_SIZE), interpolation=cv2.INTER_AREA)


def main(data: Path, out: Path) -> None:
    frames = {}
    rows = []
    for row, path in reading_rows(data):
        frames[row["id"]] = path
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

    left, top, right, bottom = LABELS[ReadingBlock.WEAPON_INFO]
    gray = cv2.cvtColor(info, cv2.COLOR_BGR2GRAY)
    cv2.imwrite(str(parser / "label_weapon_info.png"), gray[top:bottom, left:right])
    templates.cache_clear()
    for row in rows:
        if row.get("weapon_info") is not None:
            info_glyphs(glyphs, load(row["id"]), row["weapon_info"], row["id"])
    for word, case in DAMAGE_WORDS.items():
        mask = ink_mask(ink_score(crop(load(case), DAMAGE)))
        assert mask is not None, case
        boxes = glyph_boxes(mask, split=False)
        inner = mask[:, boxes[1][0] : boxes[-2][2]]
        cv2.imwrite(str(parser / f"dmgword_{word}.png"), ink_bbox(inner))
    for name, box, font in (
        ("目標", TARGET_LABEL, "targetlabel"),
        ("敵方", TARGET_VALUE, "target"),
    ):
        mask = ink_mask(ink_score(crop(info, box)))
        assert mask is not None, name
        cv2.imwrite(str(parser / f"{font}_{name}.png"), ink_bbox(mask))
    for name, (case, text_top) in SECTION_CASES.items():
        left, _, right, _ = HEADERS
        mask = ink_mask(ink_score(crop(load(case), (left, text_top - 4, right, text_top + 34))))
        assert mask is not None, name
        cv2.imwrite(str(parser / f"section_{name}.png"), ink_bbox(mask))
    core = cv2.imread(str(data / CORE_FRAME))
    dx = block_shifts(core, frozenset({ReadingBlock.WEAPON_INFO}))[0][ReadingBlock.WEAPON_INFO]
    left, _, right, _ = HEADERS
    mask = ink_mask(ink_score(crop(core, (left + dx, CORE_TOP - 4, right + dx, CORE_TOP + 34))))
    assert mask is not None
    cv2.imwrite(str(parser / "section_core.png"), ink_bbox(mask))
    words = []
    for case, section in NONE_CASES:
        info = (
            OpenCvUnitDetailParser()
            .parse(Frame(load(case), captured_at=0.0, seq=0), frozenset({ReadingBlock.WEAPON_INFO}))
            .weapon_info
        )
        assert info is not None
        word = text_ink(getattr(info, section).image)
        assert word is not None, case
        words.append(word.astype(np.float32))
    height, width = words[0].shape
    mean = np.mean([cv2.resize(word, (width, height)) for word in words], axis=0)
    cv2.imwrite(str(parser / "none_無.png"), mean.round().astype(np.uint8))
    for name, (case, cell) in GRID_ICONS.items():
        cv2.imwrite(str(parser / f"grid_{name}.png"), grid_icon(load(case), cell))
    for font, labels in glyphs.items():
        for label, images in labels.items():
            mean = np.mean(images, axis=0).round().astype(np.uint8)
            cv2.imwrite(str(parser / f"{font}_{label}.png"), mean)
            print(f"{font}_{label}: {len(images)} samples")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
