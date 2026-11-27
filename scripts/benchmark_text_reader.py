"""Compare local vision models on the text crops of the weapon and skill cases.

Usage: uv run python scripts/benchmark_text_reader.py data OUT_DIR MODEL [MODEL ...]

The script cuts the crops with the OpenCV parser, so a crop is the crop of a live survey.
Each crop goes to each model once after one warm-up call. The script writes the crops, the
answers and a summary to OUT_DIR. A strict match compares the lines as they are; a loose
match first folds full-width forms to ASCII (NFKC) and drops the spaces.
"""

import json
import sys
import time
import unicodedata
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.ollama import OllamaTextReader
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser

BASE_URL = "http://localhost:11434"
# The crops that show only '無': the survey gives them by OpenCV, so no model reads them.
NONE_CROPS: set[str] = set()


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


def crops(data: Path) -> dict[str, np.ndarray]:
    found: dict[str, np.ndarray] = {}
    parser = OpenCvUnitDetailParser()
    for row, path in reading_rows(data):
        image = cv2.imread(str(path))
        frame = Frame(image, captured_at=0.0, seq=0)
        if row.get("weapon_info") is not None:
            info = parser.parse(frame, frozenset({ReadingBlock.WEAPON_INFO})).weapon_info
            assert info is not None
            found[f"{row['id']}/name"] = info.name.image
            found[f"{row['id']}/effect"] = info.effect.image
            if info.effect.none:
                NONE_CROPS.add(f"{row['id']}/effect")
            if info.limit is not None:
                found[f"{row['id']}/limit"] = info.limit.image
                if info.limit.none:
                    NONE_CROPS.add(f"{row['id']}/limit")
        if row.get("weapon_skill_list") is not None:
            listing = parser.parse(frame, frozenset({ReadingBlock.WEAPON_SKILL_LIST}))
            assert listing.weapon_skill_list is not None
            for index, card in enumerate(listing.weapon_skill_list.skills):
                found[f"{row['id']}/skill{index}/name"] = card.name.image
                found[f"{row['id']}/skill{index}/description"] = card.description.image
    return found


def loose(lines: list[str]) -> list[str]:
    return [unicodedata.normalize("NFKC", line).replace(" ", "") for line in lines]


def main(data: Path, out: Path, models: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    truth = [
        json.loads(line)
        for line in (data / "labeled" / "texts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    images = crops(data)
    for row in truth:
        cv2.imwrite(str(out / (row["crop"].replace("/", "__") + ".png")), images[row["crop"]])
    summary: list[str] = [
        "| model | strict | loose | no answer | mean s | max s |",
        "|---|---|---|---|---|---|",
    ]
    answers: dict[str, dict[str, list[str] | None]] = {}
    for model in models:
        reader = OllamaTextReader(BASE_URL, model, 300.0, 8192)
        reader.read(images[truth[0]["crop"]], TextKind.NAME)
        strict = matched = missing = 0
        seconds: list[float] = []
        answers[model] = {}
        for row in truth:
            start = time.monotonic()
            got = (
                ("無",)
                if row["crop"] in NONE_CROPS
                else reader.read(images[row["crop"]], TextKind(row["kind"]))
            )
            seconds.append(time.monotonic() - start)
            answers[model][row["crop"]] = None if got is None else list(got)
            if got is None:
                missing += 1
                continue
            strict += list(got) == row["lines"]
            matched += loose(list(got)) == loose(row["lines"])
        total = len(truth)
        summary.append(
            f"| {model} | {strict}/{total} | {matched}/{total} | {missing} | "
            f"{np.mean(seconds):.2f} | {max(seconds):.2f} |"
        )
        print(summary[-1], flush=True)
    (out / "answers.json").write_text(
        json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
