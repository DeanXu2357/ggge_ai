"""The survey page shows what the result file of a run holds."""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import cv2
import numpy as np
import pytest

from ggge_ai_2.agent.survey_check import Missing
from ggge_ai_2.agent.survey_result import SurveyResult, write_result
from ggge_ai_2.stagedata.contract import StageTextItem
from tests.ggge_ai_2.unit.agent.test_survey_check import DETAIL, OURS
from tests.ggge_ai_2.unit.agent.test_survey_result import STAGE

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / ".claude"
    / "skills"
    / "survey-map"
    / "build_survey_page.py"
)


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_survey_page", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def build(script: ModuleType, run_dir: Path, result: SurveyResult) -> list[dict[str, Any]]:
    write_result(result, run_dir)
    page = script.build_page(run_dir)
    assert "{{STAGE}}" not in page.read_text(encoding="utf-8")
    return json.loads((page.parent / "survey.json").read_text(encoding="utf-8"))


def test_the_page_has_a_row_for_the_map_and_for_each_unit_of_both_sides(
    script: ModuleType, tmp_path: Path
) -> None:
    board, enemy, ours = build(script, tmp_path, SurveyResult(STAGE, (OURS,), (), ()))

    assert (board["kind"], board["run"], board["columns"], board["rows"]) == (
        "map",
        "20261202-080000",
        2,
        1,
    )
    assert board["terrain"] == [{"pos": [1, 0], "terrains": ["ground", "space"], "source": "box"}]
    assert (enemy["kind"], enemy["pos"], enemy["type"]) == ("enemy", [1, 0], 0)
    assert enemy["mech"]["src"].startswith("data:image/png;base64,")
    assert (ours["kind"], ours["pos"], ours["label"]) == ("player", [4, 2], "我軍")
    # Both sides have the same detail.
    assert ours["detail"].keys() == enemy["detail"].keys()
    assert ours["detail"]["weapons"][0]["name"] == ["光束步槍"]


def test_an_unread_text_shows_its_crop_on_both_sides(script: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "crops").mkdir()
    cv2.imwrite(str(tmp_path / "crops" / "d.png"), np.zeros((4, 4, 3), np.uint8))
    item = StageTextItem(("推進器",), None, {"description": "crops/d.png"})
    ours = replace(OURS, detail=replace(DETAIL, mech_properties=(item,)))

    _, _, unit = build(script, tmp_path, SurveyResult(STAGE, (ours,), (), ()))

    (found,) = unit["detail"]["mech_properties"]
    assert found["unread"]["description"].startswith("data:image/png;base64,")
    assert "crops" not in found


def test_the_map_row_holds_the_check(script: ModuleType, tmp_path: Path) -> None:
    missing = (Missing((4, 2), "names.pilot", "the text reader gave no text", 41),)
    spellings = (("宇宙世紀系列", "宇宙世記系列"),)

    board, *_ = build(script, tmp_path, SurveyResult(STAGE, (OURS,), missing, spellings))

    assert board["complete"] is False
    assert board["missing"][0]["unit"] == [4, 2]
    assert board["tag_spellings"] == [["宇宙世紀系列", "宇宙世記系列"]]


def test_a_run_without_a_result_gives_no_page(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert script.main([str(tmp_path)]) == 2
    assert "survey_result.json" in capsys.readouterr().err
