from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ggge_ai_2.agent.survey_check import Missing
from ggge_ai_2.agent.survey_result import SurveyResult, write_result
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    GridMark,
    NameMask,
    PilotState,
    RangeGrid,
    StageData,
    StageUnit,
    Terrain,
    TerrainSource,
    UnitBrief,
    UnitRole,
)
from ggge_ai_2.stagedata.contract import Faction
from tests.ggge_ai_2.unit.agent.test_survey_check import DETAIL, OURS, WEAPON

MASK = np.eye(6, dtype=np.uint8) * 255
BRIEF = UnitBrief(
    UnitRole.ATTACK,
    NameMask(MASK),
    1,
    1,
    UnitRole.SUPPORT,
    NameMask(MASK),
    0,
    12,
    PilotState.NORMAL,
)
GRID = RangeGrid(3, {(1, 2): frozenset({GridMark.USE, GridMark.RANGE})}, (1, 2))
ENEMY_DETAIL = replace(DETAIL, weapons=(replace(WEAPON, grid=GRID),))
STAGE = StageData(
    stage="uc-hard-1",
    app_version="2.8.1",
    code_version="469884e0",
    columns=2,
    rows=1,
    terrain={
        WorldCell((1, 0)): CellTerrain(
            frozenset({Terrain.SPACE, Terrain.GROUND}), TerrainSource.BOX
        )
    },
    deploy_cells=(),
    units=(StageUnit(WorldCell((1, 0)), (1, 1), Faction.ENEMY, False, BRIEF, ENEMY_DETAIL),),
    victory=(),
    events=(),
    run_id="20261202-080000",
    surveyed_at=datetime(2026, 12, 2, 8, 0, tzinfo=UTC),
)
MISSING = (Missing(WorldCell((4, 2)), "names.pilot", "the text reader gave no text", 41),)


def written(tmp_path: Path, missing: tuple[Missing, ...] = MISSING) -> dict[str, Any]:
    result = SurveyResult(STAGE, (OURS,), missing, (("宇宙世紀系列", "宇宙世記系列"),))
    path = write_result(result, tmp_path)
    assert path == tmp_path / "survey_result.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_file_holds_the_stage_the_sortie_and_the_check(tmp_path: Path) -> None:
    data = written(tmp_path)

    assert data["complete"] is False
    assert data["missing"] == [
        {
            "unit": [4, 2],
            "field": "names.pilot",
            "reason": "the text reader gave no text",
            "frame_seq": 41,
        }
    ]
    assert data["tag_spellings"] == [["宇宙世紀系列", "宇宙世記系列"]]
    stage, (ours,) = data["stage"], data["sortie"]
    assert (stage["run_id"], stage["surveyed_at"]) == (
        "20261202-080000",
        "2026-12-02T08:00:00+00:00",
    )
    assert (ours["pos"], ours["label"], ours["faction"]) == ([4, 2], "我軍", "ally")
    assert ours["detail"]["combination"]["mech_tags"] == [
        {"text": ["試作機"], "applied_bonus": True, "crops": {}}
    ]
    assert ours["detail"]["combination"]["mech_series"][0] == {
        "logo": ["ガンダム"],
        "chinese": "機動戰士鋼彈",
        "crops": {},
    }


def test_the_cells_and_the_name_masks_come_back_from_the_file(tmp_path: Path) -> None:
    stage = written(tmp_path)["stage"]

    assert stage["terrain"] == [[[1, 0], {"terrains": ["ground", "space"], "source": "box"}]]
    (unit,) = stage["units"]
    assert unit["detail"]["weapons"][0]["grid"]["cells"] == [[[1, 2], ["range", "use"]]]
    png = base64.b64decode(unit["brief"]["mech_name"]["png"])
    mask = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    assert mask is not None and np.array_equal(mask, MASK)


def test_a_result_without_missing_data_is_complete(tmp_path: Path) -> None:
    assert written(tmp_path, missing=())["complete"] is True
