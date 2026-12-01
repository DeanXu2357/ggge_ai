"""Build the page that shows the map, the terrain and the units that one survey read.

usage: uv run python .claude/skills/survey-map/build_survey_page.py RUN_DIR

SKILL.md gives the needs and the steps. The script writes page.html and survey.json to
RUN_DIR/survey_page.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import logging
import sys
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from functools import cache
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from ggge_ai_2.agent.loop import PASSING_SCREENS
from ggge_ai_2.agent.map_reading import map_reading
from ggge_ai_2.agent.map_sync_plan import MapSyncPlan
from ggge_ai_2.agent.skill_texts import unit_abilities, unit_lists
from ggge_ai_2.agent.stage_survey import UnitData, stage_data
from ggge_ai_2.agent.stage_terrain import cell_terrain
from ggge_ai_2.agent.trace_json import decode_ui, encode_gesture
from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief.contract import Belief, Phase, Sensed, UiBasis, UiSource
from ggge_ai_2.interpreter.contract import Screen
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry, same_name
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.planner.map_moves import unit_anchors
from ggge_ai_2.planner.map_sync import MapSyncPlanner
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stagedata.contract import NameMask
from ggge_ai_2.stream.contract import Frame, StillWindow
from ggge_ai_2.textreader.config import load_text_reader
from ggge_ai_2.textreader.contract import TextKind, TextReader
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiAutoMode, UiScreen, UiUnitList
from ggge_ai_2.uisim.stages import load_chart
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser

ROOT = Path(__file__).resolve().parents[3]
STAGES = ROOT / "assets" / "ui_stages" / "stages.json"
TEXT_READER = ROOT / "config" / "text_reader.yaml"
SCREEN = (2340, 1080)
WORKERS = 8
TEXT_CALLS = 6
TEMPLATE = Path(__file__).with_name("template.html")
CROPS = Path("crops")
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

Row = dict[str, Any]


class NotTheRun(Exception):
    """The run directory cannot give the data that the survey read."""


@dataclass(frozen=True)
class NullDomain:
    def absorb(self, intent: object, outcome: object) -> NullDomain:
        return self


@dataclass
class CropReader:
    """Keep each crop in the order of the run, and give no text."""

    crops: list[tuple[np.ndarray, TextKind]] = field(
        default_factory=lambda: list[tuple[np.ndarray, TextKind]]()
    )

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.crops.append((image, kind))
        return None

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return None


@dataclass
class AnswerReader:
    """Give the answers in the order of the crops."""

    answers: list[tuple[str, ...] | None]
    used: int = 0

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.used += 1
        return self.answers[self.used - 1]

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the page of a finished survey.")
    parser.add_argument("run_dir", type=Path)
    run_dir: Path = parser.parse_args().run_dir
    # These modules log the events of the run again. The warnings of the text reader stay.
    for name in ("ggge_ai_2.planner", "ggge_ai_2.agent.skill_texts"):
        logging.getLogger(name).setLevel(logging.ERROR)
    try:
        survey = read_survey(run_dir, load_text_reader(TEXT_READER))
    except NotTheRun as error:
        print(f"build_survey_page: {error}", file=sys.stderr)
        return 2
    out = run_dir / OUT
    out.mkdir(exist_ok=True)
    lines = ",\n".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        for row in page_rows(survey, run_dir)
    )
    (out / "survey.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    page = template.replace("{{STAGE}}", html.escape(survey["stage"]))
    (out / "page.html").write_text(page, encoding="utf-8")
    print(f"survey page: {out / 'page.html'}")
    return 0


def read_survey(run_dir: Path, reader: TextReader) -> Row:
    rows = json_lines(run_dir / "run.log")
    header = next((row for row in rows if row["message"] == "stage"), None)
    if header is None or not any(row["message"] == "plan input" for row in rows):
        raise NotTheRun(f"{run_dir} has no plan trace; run with --trace-plans")
    screens = {row["frame_seq"]: row["interpreted"] for row in json_lines(run_dir / "steps.jsonl")}
    jobs = [
        (
            run_dir / "stream" / f"{row['frame_seq']:06d}.png",
            StillWindow(row["still_since"], row["still_until"], row["frame_seq"]),
            screens.get(row["frame_seq"]),
        )
        for row in rows
        if row["message"] == "sense"
    ]
    if not all(path.is_file() for path, _, _ in jobs):
        raise NotTheRun(f"{run_dir} has not all frames; run with --keep-frames")
    with ProcessPoolExecutor(WORKERS) as pool:
        senses = list(pool.map(read_sense, jobs, chunksize=4))
    plan = replay(rows, header, senses)
    judgment = plan.judgment
    if judgment is None or not plan.finished():
        raise NotTheRun(f"the survey of {run_dir} did not finish")

    crops = CropReader()
    lists_of(plan, crops)
    answers = read_texts(reader, crops.crops, unread_texts(rows, len(crops.crops)))
    read = sum(answer is not None for answer in answers)
    print(f"texts: {read} of {len(answers)} read again")
    lists, abilities = lists_of(plan, AnswerReader(answers))
    data = stage_data(
        judgment,
        header["stage"],
        header["app_version"],
        header["code_version"],
        UnitData(details=plan.details, lists=lists, abilities=abilities),
        cell_terrain(judgment, plan.terrain_boxes, plan.unit_terrain),
    )
    survey = plain(data)
    assert isinstance(survey, dict)
    survey["terrain"] = [
        {"pos": list(cell), **plain_row(found)} for cell, found in sorted(data.terrain.items())
    ]
    survey["terrain_unread"] = [
        {"pos": list(cell), "reason": reason}
        for cell, reason in sorted(plan.terrain_unread.items())
    ]
    survey["controlled"] = controlled_units(plan, judgment)
    return survey


def json_lines(path: Path) -> list[Row]:
    if not path.is_file():
        raise NotTheRun(f"{path} is missing")
    # A run that stops can leave a part of a line at the end.
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]


@cache
def interpreter() -> ElementFirstInterpreter:
    cv2.setNumThreads(1)
    return ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        OpenCvMapParser(),
        OpenCvUnitDetailParser(),
    )


def read_sense(job: tuple[Path, StillWindow, str | None]) -> Sensed:
    """Read a kept frame as 'Agent.sense' does."""
    path, still, logged = job
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"{path} is not an image")
    found = interpreter().interpret(Frame(image, still.until, still.frame_seq), frozenset())
    if found is None:
        # The fallback LLM named this screen. It reads no map and no unit detail.
        known = logged in {screen.value for screen in UiScreen}
        return Sensed(still, screen=UiScreen(logged) if known else None)
    locked = found.screen in (Screen.POWER_SAVE_LOCK, Screen.POWER_SAVE_DIM)
    if locked or found.screen in PASSING_SCREENS:
        return Sensed(still)
    return Sensed(
        still,
        screen=UiScreen(found.screen.value),
        auto=None if found.auto is None else UiAutoMode(found.auto.value),
        unit_list=None if found.unit_list is None else UiUnitList(found.unit_list.value),
        phase=None if found.phase is None else Phase(found.phase.value),
        turn=found.turn,
        map=None if found.map is None else map_reading(found.map),
        detail=None if found.unit_detail is None else unit_detail_reading(found.unit_detail),
    )


def replay(rows: list[Row], header: Row, senses: list[Sensed]) -> MapSyncPlan:
    uisim = ChartUiSim(load_chart(STAGES))
    plan: MapSyncPlan | None = None
    given: Row | None = None
    for row in rows:
        if row["message"] == "plan input" and row["plan"] == MapSyncPlan.__name__:
            given = row
            continue
        if row["message"] != "plan output" or given is None:
            continue
        ui, as_of = decode_ui(given["belief"])
        given = None
        assert as_of is not None, "the main loop plans only on a sensed belief"
        if plan is None:
            planner = MapSyncPlanner(
                header["stage"],
                as_of.frame_seq,
                StitchMapGeometry(),
                uisim,
                BfsUiSearch(uisim),
                Random(header["seed"]),
            )
            plan = MapSyncPlan(planner, uisim, SCREEN)
        history = tuple(sensed for sensed in senses if sensed.still.frame_seq <= as_of.frame_seq)
        basis = UiBasis(UiSource.SEEN, as_of.frame_seq)
        step = plan.next(Belief(ui, basis, NullDomain(), history=history))
        if (step.name, encode_gesture(step.gesture)) != (row["step"], row["gesture"]):
            raise NotTheRun(
                f"frame {as_of.frame_seq} gives the step {step.name}, but the run did "
                f"{row['step']}; use the code version of the run, {header['code_version']}"
            )
    if plan is None:
        raise NotTheRun("the run has no survey")
    return plan


def lists_of(plan: MapSyncPlan, reader: TextReader) -> tuple[Any, Any]:
    """Read the texts in the order of 'StagePlanController'.

    The crop files get the names of the crop files of the run, and the page uses those files.
    """
    with TemporaryDirectory() as name:
        folder = Path(name)
        lists = unit_lists(plan.lists, reader, folder, CROPS)
        abilities = unit_abilities(plan.abilities, plan.mech_properties, reader, folder, CROPS)
    return lists, abilities


def unread_texts(rows: list[Row], count: int) -> set[int]:
    """Return the indexes of the crops that the text reader of the run did not read."""
    outcomes = [row["message"] for row in rows if row["message"] in ("text read", "text unread")]
    if len(outcomes) != count:
        raise NotTheRun(f"the run read {len(outcomes)} texts, but the survey has {count}")
    return {index for index, outcome in enumerate(outcomes) if outcome == "text unread"}


def read_texts(
    reader: TextReader, crops: list[tuple[np.ndarray, TextKind]], unread: set[int]
) -> list[tuple[str, ...] | None]:
    def read(index: int) -> tuple[str, ...] | None:
        if index in unread:
            return None
        return reader.read(*crops[index]) or reader.read(*crops[index])

    with ThreadPoolExecutor(TEXT_CALLS) as pool:
        return list(pool.map(read, range(len(crops))))


def controlled_units(plan: MapSyncPlan, judgment: geo.MapJudgment) -> list[Row]:
    found: list[Row] = []
    anchors = unit_anchors(judgment)
    for unit_id, anchor in sorted(anchors.items(), key=lambda item: (item[1][1], item[1][0])):
        if not judgment.units[unit_id].controllable:
            continue
        cells = [cell for cell, other in judgment.unit_cells.items() if other == unit_id]
        page = plan.controlled.get(anchor)
        summary = None
        if page is not None:
            summary = {
                name: plain(getattr(page, name))
                for name in (
                    "faction_label",
                    "mech_condition",
                    "pilot_condition",
                    "terrain_adaptability",
                )
            }
        size = [len({x for x, _ in cells}), len({y for _, y in cells})]
        found.append({"pos": list(anchor), "size": size, "summary": summary})
    return found


def plain(value: Any) -> Any:
    """Return the value in JSON types. A map with cells as its keys becomes a list of pairs."""
    if isinstance(value, NameMask):
        return {"png": encode(value.mask)}
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return plain_row(value)
    if isinstance(value, frozenset):
        return sorted(plain(item) for item in value)
    if isinstance(value, tuple):
        return [plain(item) for item in value]
    if isinstance(value, Mapping):
        if any(isinstance(key, tuple) for key in value):
            return [[plain(key), plain(item)] for key, item in value.items()]
        return {plain(key): plain(item) for key, item in value.items()}
    return value


def plain_row(value: Any) -> Row:
    return {item.name: plain(getattr(value, item.name)) for item in fields(value)}


def page_rows(survey: Row, run_dir: Path) -> list[Row]:
    """Return one row for the map and one for each unit."""
    units = survey["units"]
    masks = [decode(unit["brief"]["mech_name"]["png"]) for unit in units]
    rows: list[Row] = [
        {
            "kind": "map",
            "run": run_dir.name,
            **{key: value for key, value in survey.items() if key not in ("units", "controlled")},
        }
    ]
    for unit, mask, kind in zip(units, masks, mech_types(masks), strict=True):
        brief = unit["brief"]
        detail = unit["detail"]
        for name in LISTS:
            for item in detail[name] or ():
                add_unread_crops(item, run_dir)
        names = {
            "mech": name_image(mask),
            "pilot": name_image(decode(brief["pilot_name"]["png"])),
        }
        rows.append({**unit, **names, "kind": unit["faction"], "type": kind, "detail": detail})
        rows[-1]["brief"] = {k: v for k, v in brief.items() if not k.endswith("_name")}
    rows.extend({**unit, "kind": "player"} for unit in survey["controlled"])
    return rows


def mech_types(masks: list[np.ndarray]) -> list[int]:
    """Number the mech names in the order of the units."""
    firsts: list[NameMask] = []
    found: list[int] = []
    for mask in map(NameMask, masks):
        index = next((i for i, first in enumerate(firsts) if same_name(first, mask)), len(firsts))
        if index == len(firsts):
            firsts.append(mask)
        found.append(index)
    return found


def add_unread_crops(item: Row, run_dir: Path) -> None:
    """Replace the crop paths of a list item with the images of its unread texts."""
    crops: Row = item.pop("crops")
    texts = {name: (item, name, name) for name in crops if name in item}
    if "description" in item:
        texts["entry0-lines"] = (item, "description", "description")
    for index, entry in enumerate(item.get("entries", ())):
        texts[f"entry{index}-lines"] = (entry, "lines", "lines")
        if entry["chip"] is not None:
            texts[f"entry{index}-chip"] = (entry["chip"], "text", "text")
    for name, path in crops.items():
        owner, field, label = texts.get(name, (None, "", ""))
        if owner is None or owner[field] is not None or not (run_dir / path).is_file():
            continue
        png = base64.b64encode((run_dir / path).read_bytes()).decode()
        owner.setdefault("unread", {})[label] = f"data:image/png;base64,{png}"


def encode(image: np.ndarray) -> str:
    done, png = cv2.imencode(".png", image)
    if not done:
        raise ValueError("PNG encoding failed")
    return base64.b64encode(png.tobytes()).decode()


def decode(png: str) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(base64.b64decode(png), np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError("the name mask is not a PNG image")
    return image


def name_image(mask: np.ndarray) -> Row:
    """Return the mask as the alpha of an image, so that the page can color the name."""
    image = np.zeros((*mask.shape, 4), np.uint8)
    image[..., 3] = mask
    return {"src": f"data:image/png;base64,{encode(image)}", "w": mask.shape[1], "h": mask.shape[0]}


if __name__ == "__main__":
    sys.exit(main())
