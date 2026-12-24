"""Build the page that shows the map, the terrain and the units that one survey read.

usage: uv run python .claude/skills/survey-map/build_survey_page.py RUN_DIR

SKILL.md gives the needs and the steps. The script reads only 'survey_result.json' and the
crops of the run. It writes page.html and survey.json to RUN_DIR/survey_page.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ggge_ai_2.agent.survey_result import RESULT_FILE

TEMPLATE = Path(__file__).with_name("template.html")
OUT = "survey_page"
LISTS = (
    "weapons",
    "mech_skills",
    "pilot_skills",
    "mech_abilities",
    "pilot_abilities",
    "optional_parts",
    "mech_properties",
)
CHECK = ("complete", "missing", "tag_spellings")
NAME_SLACK = (4, 3)
NAME_WINDOW = 32
NAME_STRIDE = 8
SAME_NAME = 0.65

Row = dict[str, Any]


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the page of a finished survey.")
    parser.add_argument("run_dir", type=Path)
    run_dir: Path = parser.parse_args(arguments).run_dir
    if not (run_dir / RESULT_FILE).is_file():
        print(f"build_survey_page: {run_dir} has no {RESULT_FILE}", file=sys.stderr)
        return 2
    print(f"survey page: {build_page(run_dir)}")
    return 0


def build_page(run_dir: Path) -> Path:
    """Write the page and its data, and return the path of the page."""
    result: Row = json.loads((run_dir / RESULT_FILE).read_text(encoding="utf-8"))
    out = run_dir / OUT
    out.mkdir(exist_ok=True)
    lines = ",\n".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        for row in page_rows(result, run_dir)
    )
    (out / "survey.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    page = out / "page.html"
    stage = html.escape(result["stage"]["stage"])
    page.write_text(template.replace("{{STAGE}}", stage), encoding="utf-8")
    return page


def page_rows(result: Row, run_dir: Path) -> list[Row]:
    """Return one row for the map and one for each unit."""
    stage: Row = result["stage"]
    units: list[Row] = stage["units"]
    masks = [decode(unit["brief"]["mech_name"]["png"]) for unit in units]
    board = {key: value for key, value in stage.items() if key not in ("units", "terrain")}
    terrain = [{"pos": cell, **found} for cell, found in stage["terrain"]]
    check = {key: result[key] for key in CHECK}
    rows: list[Row] = [
        {"kind": "map", "run": stage["run_id"], **board, "terrain": terrain, **check}
    ]
    for unit, mask, kind in zip(units, masks, mech_types(masks), strict=True):
        brief: Row = unit["brief"]
        add_crops(unit["detail"], run_dir)
        names = {
            "mech": name_image(mask),
            "pilot": name_image(decode(brief["pilot_name"]["png"])),
        }
        numbers = {key: value for key, value in brief.items() if not key.endswith("_name")}
        rows.append({**unit, **names, "brief": numbers, "kind": unit["faction"], "type": kind})
    for unit in result["sortie"]:
        add_crops(unit["detail"], run_dir)
        rows.append({**unit, "kind": "player"})
    return rows


def _window_score(a: np.ndarray, b: np.ndarray) -> float:
    a_var = float(a.std())
    b_var = float(b.std())
    if a_var < 1e-3 and b_var < 1e-3:
        return 1.0 if bool(a[0, 0] > 0) == bool(b[0, 0] > 0) else 0.0
    if a_var < 1e-3 or b_var < 1e-3:
        return 0.0
    _, best, _, _ = cv2.minMaxLoc(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED))
    return float(best)


def _same_name(a: np.ndarray, b: np.ndarray) -> bool:
    slack_x, slack_y = NAME_SLACK
    if abs(b.shape[1] - a.shape[1]) > slack_x or abs(b.shape[0] - a.shape[0]) > slack_y:
        return False
    a_bin = (a > 0).astype(np.float32)
    b_bin = (b > 0).astype(np.float32)
    if a_bin.sum() == 0 or b_bin.sum() == 0:
        return bool(a_bin.sum() == 0 and b_bin.sum() == 0)
    padded = cv2.copyMakeBorder(
        a_bin,
        slack_y,
        slack_y + max(0, b.shape[0] - a.shape[0]),
        slack_x,
        slack_x + max(0, b.shape[1] - a.shape[1]),
        cv2.BORDER_CONSTANT,
        value=0.0,
    )
    scores = cv2.matchTemplate(padded, b_bin, cv2.TM_CCORR_NORMED)
    _, _, _, (dx, dy) = cv2.minMaxLoc(scores)
    aligned = padded[dy : dy + b.shape[0], dx : dx + b.shape[1]]
    if b.shape[1] <= NAME_WINDOW:
        return _window_score(aligned, b_bin) >= SAME_NAME
    width = b.shape[1]
    starts = list(range(0, width - NAME_WINDOW + 1, NAME_STRIDE))
    if starts[-1] != width - NAME_WINDOW:
        starts.append(width - NAME_WINDOW)
    for x in starts:
        wa = aligned[:, x : x + NAME_WINDOW]
        wb = b_bin[:, x : x + NAME_WINDOW]
        if wa.sum() == 0 and wb.sum() == 0:
            continue
        if _window_score(wa, wb) < SAME_NAME:
            return False
    return True


def mech_types(masks: list[np.ndarray]) -> list[int]:
    """Number the mech names in the order of the units."""
    firsts: list[np.ndarray] = []
    found: list[int] = []
    for mask in masks:
        index = next((i for i, first in enumerate(firsts) if _same_name(first, mask)), len(firsts))
        if index == len(firsts):
            firsts.append(mask)
        found.append(index)
    return found


def add_crops(detail: Row, run_dir: Path) -> None:
    """Put the images of the crops that the page shows into the detail of a unit."""
    for name in LISTS:
        for item in detail[name] or ():
            add_unread_crops(item, run_dir)
    # The user checks each of these texts against its crop, so the page shows every crop.
    shown: list[Row] = [detail["names"]] if detail["names"] is not None else []
    combination: Row | None = detail["combination"]
    if combination is not None:
        shown.append(combination["modifier_effects"])
        for name in ("mech_tags", "pilot_tags", "mech_series", "pilot_series"):
            shown.extend(combination[name])
    for item in shown:
        images = {name: crop_image(run_dir / path) for name, path in item.pop("crops").items()}
        item["images"] = {name: image for name, image in images.items() if image is not None}


def add_unread_crops(item: Row, run_dir: Path) -> None:
    """Replace the crop paths of a list item with the images of its unread texts."""
    crops: Row = item.pop("crops")
    texts = {name: (item, name, name) for name in crops if name in item}
    if "description" in item and "description" not in crops:
        texts["entry0-lines"] = (item, "description", "description")
    for index, entry in enumerate(item.get("entries", ())):
        texts[f"entry{index}-lines"] = (entry, "lines", "lines")
        # A run from before a panel could hold two chips has one 'chip'.
        entry.setdefault("chips", [chip] if (chip := entry.pop("chip", None)) else [])
        for number, chip in enumerate(entry["chips"]):
            texts[f"entry{index}-chip{number or ''}"] = (chip, "text", "text")
    for name, path in crops.items():
        owner, field, label = texts.get(name, (None, "", ""))
        if owner is None or owner[field] is not None:
            continue
        image = crop_image(run_dir / path)
        if image is not None:
            owner.setdefault("unread", {})[label] = image


def crop_image(path: Path) -> str | None:
    if not path.is_file():
        return None
    return f"data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}"


def decode(png: str) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(base64.b64decode(png), np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError("the name mask is not a PNG image")
    return image


def name_image(mask: np.ndarray) -> Row:
    """Return the mask as the alpha of an image, so that the page can color the name."""
    image = np.zeros((*mask.shape, 4), np.uint8)
    image[..., 3] = mask
    done, png = cv2.imencode(".png", image)
    if not done:
        raise ValueError("PNG encoding failed")
    source = f"data:image/png;base64,{base64.b64encode(png.tobytes()).decode()}"
    return {"src": source, "w": mask.shape[1], "h": mask.shape[0]}


if __name__ == "__main__":
    sys.exit(main())
