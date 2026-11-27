from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.agent.skill_texts import unit_lists
from ggge_ai_2.belief.contract import (
    DamageType,
    GridMark,
    RangeGrid,
    SkillCard,
    TextCrop,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
)
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.textreader.contract import TextKind


class FakeReader:
    """Read the text that a test put into the first pixel row of each crop."""

    def __init__(self, texts: dict[int, tuple[str, ...] | None]) -> None:
        self.texts = texts
        self.kinds: list[TextKind] = []

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.kinds.append(kind)
        return self.texts[int(image[0, 0, 0])]


def crop(key: int) -> TextCrop:
    image = np.full((30, 120, 3), 200, np.uint8)
    image[0, 0, 0] = key
    return TextCrop(image)


def info(name: int, effect: int, limit: int, core: int | None = None) -> WeaponInfo:
    return WeaponInfo(
        level=5,
        ex=True,
        categories=frozenset({WeaponCategory.RANGED, WeaponCategory.AWAKEN}),
        range="1-4",
        power=7200,
        en=50,
        hit=100,
        critical=0,
        ammo=None,
        damage_types=frozenset({DamageType.BEAM, DamageType.SPECIAL}),
        target=None,
        grid=RangeGrid(11, {(5, 5): frozenset({GridMark.USE})}, (5, 5)),
        name=crop(name),
        effect=crop(effect),
        core=None if core is None else crop(core),
        limit=crop(limit),
    )


CARD = WeaponCard(500, 808, "1-4", 7200, 50)
SURVEYED = SurveyedList(
    weapons=(
        SurveyedWeapon(793, CARD, info(1, 2, 3)),
        SurveyedWeapon(1100, WeaponCard(400, 625, "3-5", 4800, 28), None),
    ),
    mech_skills=(SurveyedSkill(1500, SkillCard(252, 600, None, None, crop(4), crop(5))),),
    pilot_skills=(SurveyedSkill(1920, SkillCard(672, 890, 1, 5, crop(6), crop(7))),),
)
TEXTS: dict[int, tuple[str, ...] | None] = {
    1: ("齊射 EX",),
    2: ("絕對命中",),
    3: ("無",),
    4: ("單位技能【V2突擊暴風鋼彈 (EX)】",),
    5: None,
    6: ("射程增幅",),
    7: ("效果發動後的下次對戰時", "武裝最大射程提升1"),
}


def test_each_crop_gets_its_text_and_its_file(tmp_path: Path) -> None:
    reader = FakeReader(TEXTS)

    found = unit_lists({(3, 4): SURVEYED}, reader, tmp_path, Path("crops"))

    lists = found[(3, 4)]
    assert lists is not None
    weapons, mech, pilot = lists
    first = weapons[0]
    assert (first.name, first.effect, first.core, first.limit) == (
        ("齊射 EX",),
        ("絕對命中",),
        (),
        ("無",),
    )
    assert (first.range, first.power, first.ex, first.target) == ("1-4", 7200, True, None)
    assert first.damage_types == frozenset({stage.DamageType.BEAM, stage.DamageType.SPECIAL})
    assert first.grid == stage.RangeGrid(11, {(5, 5): frozenset({stage.GridMark.USE})}, (5, 5))
    assert set(first.crops) == {"name", "effect", "limit"}
    for path in first.crops.values():
        saved = cv2.imread(str(tmp_path / path))
        assert saved is not None and saved.shape == (30, 120, 3)
    assert mech[0].name == ("單位技能【V2突擊暴風鋼彈 (EX)】",) and mech[0].description is None
    assert (pilot[0].level, pilot[0].sp, pilot[0].description) == (
        1,
        5,
        ("效果發動後的下次對戰時", "武裝最大射程提升1"),
    )
    assert reader.kinds.count(TextKind.NAME) == 3


def test_a_weapon_without_its_info_keeps_the_card_values_and_no_text(tmp_path: Path) -> None:
    found = unit_lists({(3, 4): SURVEYED}, FakeReader(TEXTS), tmp_path, Path("crops"))

    lists = found[(3, 4)]
    assert lists is not None
    second = lists[0][1]
    assert (second.range, second.power, second.en) == ("3-5", 4800, 28)
    assert (second.name, second.level, second.effect, second.grid) == (None, None, None, None)
    assert second.crops == {}


def test_without_a_reader_the_crops_still_go_to_files(tmp_path: Path) -> None:
    found = unit_lists({(3, 4): SURVEYED}, None, tmp_path, Path("crops"))

    lists = found[(3, 4)]
    assert lists is not None
    first = lists[0][0]
    assert first.name is None and len(first.crops) == 3


def test_a_unit_without_its_list_stays_without_lists(tmp_path: Path) -> None:
    assert unit_lists({(3, 4): None}, FakeReader(TEXTS), tmp_path, Path("crops")) == {(3, 4): None}


def test_a_section_that_shows_only_none_is_not_read(tmp_path: Path) -> None:
    none = TextCrop(np.full((30, 120, 3), 200, np.uint8), none=True)
    weapon = SurveyedWeapon(0, CARD, replace(info(1, 2, 3), limit=none))
    reader = FakeReader(TEXTS)

    found = unit_lists({(0, 0): SurveyedList((weapon,), (), ())}, reader, tmp_path, Path("crops"))

    lists = found[(0, 0)]
    assert lists is not None and lists[0][0].limit == ("無",)
    assert len(reader.kinds) == 2
