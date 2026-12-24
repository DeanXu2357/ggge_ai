"""Compare vision models on the text crops of the labeled cases.

Usage: uv run python scripts/benchmark_text_reader.py data OUT_DIR MODEL [MODEL ...]

A model with a name that starts with 'claude-' goes to the Anthropic API, and the client
reads ANTHROPIC_API_KEY from the environment. Each other model goes to the local Ollama.

The script cuts the crops with the OpenCV parser, so a crop is the crop of a live survey.
Each crop goes to each model once after one warm-up call. The script writes the crops, the
answers and a summary for each set and each kind to OUT_DIR. A strict match compares the lines as they are; a loose
match first folds full-width forms to ASCII (NFKC) and drops the spaces.
"""

import json
import sys
import time
import unicodedata
from pathlib import Path

import anthropic
import cv2
import numpy as np

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.textreader.claude import ClaudeTextReader
from ggge_ai_2.textreader.contract import TextKind, TextReader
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
    return found


def ability_crops(data: Path) -> dict[str, np.ndarray]:
    """Cut the crops of the '能力、OP' tab and of '裝置一覽' from the labeled frames."""
    found: dict[str, np.ndarray] = {}
    parser = OpenCvUnitDetailParser()
    for line in (data / "labeled" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("ability_list") is None and row.get("mech_property_list") is None:
            continue
        image = cv2.imread(str(data / "labeled" / "frames" / row["file"]))
        assert image is not None
        frame = Frame(image, captured_at=0.0, seq=0)
        if row.get("ability_list") is not None:
            listing = parser.parse(frame, frozenset({ReadingBlock.ABILITY_LIST})).ability_list
            assert listing is not None
            for index, title in enumerate(listing.titles):
                found[f"{row['id']}/title{index}"] = title.name.image
            for index, panel in enumerate(listing.panels):
                found[f"{row['id']}/panel{index}"] = panel.lines.image
                for number, chip in enumerate(panel.chips):
                    found[f"{row['id']}/panel{index}/chip{number or ''}"] = chip.image.image
        if row.get("mech_property_list") is not None:
            properties = parser.parse(
                frame, frozenset({ReadingBlock.MECH_PROPERTY_LIST})
            ).mech_property_list
            assert properties is not None
            for index, item in enumerate(properties.rows):
                found[f"{row['id']}/row{index}/name"] = item.name.image
                found[f"{row['id']}/row{index}/description"] = item.description.image
    return found


def labeled_crops(data: Path) -> dict[str, np.ndarray]:
    found: dict[str, np.ndarray] = {}
    parser = OpenCvUnitDetailParser()
    for row, path in reading_rows(data):
        image = cv2.imread(str(path))
        assert image is not None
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


def text_reader(model: str) -> TextReader:
    if model.startswith("claude-"):
        return ClaudeTextReader(anthropic.Anthropic(timeout=60.0), model)
    return OllamaTextReader(BASE_URL, model, 300.0, 8192)


def texts(data: Path, name: str) -> list[dict]:
    path = data / name / "texts.jsonl"
    return [
        {**json.loads(line), "set": name} for line in path.read_text(encoding="utf-8").splitlines()
    ]


def main(data: Path, out: Path, models: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    truth = texts(data, "labeled")
    images = labeled_crops(data) | ability_crops(data)
    for row in truth:
        cv2.imwrite(str(out / (row["crop"].replace("/", "__") + ".png")), images[row["crop"]])
    summary: list[str] = [
        "| model | set | kind | strict | loose | no answer | mean s | max s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    answers: dict[str, dict[str, list[str] | None]] = {}
    for model in models:
        reader = text_reader(model)
        reader.read(images[truth[0]["crop"]], TextKind.NAME)
        seconds: dict[str, float] = {}
        answers[model] = {}
        for row in truth:
            start = time.monotonic()
            got = (
                ("無",)
                if row["crop"] in NONE_CROPS
                else reader.read(images[row["crop"]], TextKind(row["kind"]))
            )
            seconds[row["crop"]] = time.monotonic() - start
            answers[model][row["crop"]] = None if got is None else list(got)
        groups = [("labeled", kind) for kind in TextKind] + [("labeled", None)]
        for name, kind in groups:
            rows = [r for r in truth if r["set"] == name and kind in (None, r["kind"])]
            if not rows:
                continue
            got_lines = [answers[model][r["crop"]] for r in rows]
            strict = sum(g == r["lines"] for g, r in zip(got_lines, rows, strict=True))
            matched = sum(
                g is not None and loose(g) == loose(r["lines"])
                for g, r in zip(got_lines, rows, strict=True)
            )
            missing = sum(g is None for g in got_lines)
            times = [seconds[r["crop"]] for r in rows]
            total = len(rows)
            summary.append(
                f"| {model} | {name} | {kind or 'all'} | {strict}/{total} | {matched}/{total} | "
                f"{missing} | {np.mean(times):.2f} | {max(times):.2f} |"
            )
            print(summary[-1], flush=True)
    (out / "answers.json").write_text(
        json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
