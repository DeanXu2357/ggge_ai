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
from ggge_ai_2.stagedata.contract import (
    ModifierEffectState,
    StageModifierEffects,
    StageNames,
    StageSeries,
    StageTag,
    StageTextItem,
)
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


def test_each_logo_tag_and_name_shows_its_crop_also_when_it_is_read(
    script: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "crops").mkdir()
    for name in ("tag", "logo", "mech", "section"):
        cv2.imwrite(str(tmp_path / "crops" / f"{name}.png"), np.zeros((4, 4, 3), np.uint8))
    assert DETAIL.combination is not None
    combination = replace(
        DETAIL.combination,
        modifier_effects=StageModifierEffects(
            ModifierEffectState.PRESENT, {"section": "crops/section.png"}
        ),
        mech_tags=(StageTag(("試作機",), True, {"text": "crops/tag.png"}),),
        mech_series=(
            StageSeries(("ガンダム",), "機動戰士鋼彈", {"logo": "crops/logo.png"}),
            StageSeries(("Z",), None, {"logo": "crops/gone.png"}),
        ),
    )
    names = StageNames(("鋼彈",), ("阿姆羅・雷",), {"mech": "crops/mech.png"})
    ours = replace(OURS, detail=replace(DETAIL, combination=combination, names=names))

    _, _, unit = build(script, tmp_path, SurveyResult(STAGE, (ours,), (), ()))

    found = unit["detail"]["combination"]
    images = [
        found["modifier_effects"]["images"]["section"],
        found["mech_tags"][0]["images"]["text"],
        found["mech_series"][0]["images"]["logo"],
        unit["detail"]["names"]["images"]["mech"],
    ]
    assert all(image.startswith("data:image/png;base64,") for image in images)
    assert found["mech_series"][0]["chinese"] == "機動戰士鋼彈"
    # A crop that the run directory does not hold has no image.
    assert found["mech_series"][1]["images"] == {}


def test_a_unit_without_its_combination_tab_and_names_still_gets_a_row(
    script: ModuleType, tmp_path: Path
) -> None:
    ours = replace(OURS, detail=replace(DETAIL, combination=None, names=None))

    _, _, unit = build(script, tmp_path, SurveyResult(STAGE, (ours,), (), ()))

    assert (unit["detail"]["combination"], unit["detail"]["names"]) == (None, None)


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


def test_mech_types_separates_names_with_a_shared_suffix(script: ModuleType) -> None:
    rng = np.random.default_rng(0)
    base = (rng.random((31, 300)) > 0.65).astype(np.uint8) * 255
    shifted = np.pad(base, ((1, 0), (1, 0)), constant_values=0)
    assert script.mech_types([base, shifted]) == [0, 0]

    other_prefix = base.copy()
    other_prefix[:, :100] = (rng.random((31, 100)) > 0.65).astype(np.uint8) * 255
    assert script.mech_types([base, other_prefix]) == [0, 1]

    solid = np.full((4, 8), 255, np.uint8)
    blank = np.zeros((4, 8), np.uint8)
    assert script.mech_types([solid, solid.copy(), blank]) == [0, 0, 1]
