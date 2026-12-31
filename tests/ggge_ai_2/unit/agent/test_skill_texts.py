from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.agent.stage_survey import UnitAbilities
from ggge_ai_2.agent.skill_texts import (
    SurveyTexts,
    unit_data,
    unit_abilities,
    unit_combinations,
    unit_lists,
    unit_names,
)
from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityChip,
    AbilityEntry,
    ChipKind,
    CombinationSeries,
    CombinationTag,
    DamageType,
    GridMark,
    MechPropertyRow,
    ModifierEffectState,
    ModifierEffects,
    RangeGrid,
    SkillCard,
    TextCrop,
    UnitDetailReading,
    UnitNames,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
)
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.contract import TextKind
from tests.ggge_ai_2.unit.planner.test_traced import FakeSync


class FakeReader:
    """Read the text that a test put into the first pixel row of each crop."""

    def __init__(self, texts: dict[int, tuple[str, ...] | None]) -> None:
        self.texts = texts
        self.kinds: list[TextKind] = []

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.kinds.append(kind)
        return self.texts[int(image[0, 0, 0])]

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return "".join(lines)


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
    pilot_skills=(SurveyedSkill(1920, SkillCard(672, 890, 1, 5, crop(6), crop(7), locked=True)),),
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

    found = unit_lists({WorldCell((3, 4)): SURVEYED}, reader, tmp_path, Path("crops"))

    lists = found[WorldCell((3, 4))]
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
    assert pilot[0].locked is True
    assert (pilot[0].level, pilot[0].sp, pilot[0].description) == (
        1,
        5,
        ("效果發動後的下次對戰時", "武裝最大射程提升1"),
    )
    assert reader.kinds.count(TextKind.NAME) == 3


def test_a_weapon_without_its_info_keeps_the_card_values_and_no_text(tmp_path: Path) -> None:
    found = unit_lists({WorldCell((3, 4)): SURVEYED}, FakeReader(TEXTS), tmp_path, Path("crops"))

    lists = found[WorldCell((3, 4))]
    assert lists is not None
    second = lists[0][1]
    assert (second.range, second.power, second.en) == ("3-5", 4800, 28)
    assert (second.name, second.level, second.effect, second.grid) == (None, None, None, None)
    assert second.crops == {}


def test_without_a_reader_the_crops_still_go_to_files(tmp_path: Path) -> None:
    found = unit_lists({WorldCell((3, 4)): SURVEYED}, None, tmp_path, Path("crops"))

    lists = found[WorldCell((3, 4))]
    assert lists is not None
    first = lists[0][0]
    assert first.name is None and len(first.crops) == 3


def test_a_unit_without_its_list_stays_without_lists(tmp_path: Path) -> None:
    assert unit_lists({WorldCell((3, 4)): None}, FakeReader(TEXTS), tmp_path, Path("crops")) == {
        (3, 4): None
    }


def test_a_section_that_shows_only_none_is_not_read(tmp_path: Path) -> None:
    none = TextCrop(np.full((30, 120, 3), 200, np.uint8), none=True)
    weapon = SurveyedWeapon(0, CARD, replace(info(1, 2, 3), limit=none))
    reader = FakeReader(TEXTS)

    found = unit_lists(
        {WorldCell((0, 0)): SurveyedList((weapon,), (), ())}, reader, tmp_path, Path("crops")
    )

    lists = found[WorldCell((0, 0))]
    assert lists is not None and lists[0][0].limit == ("無",)
    assert len(reader.kinds) == 2


ICON = np.full((40, 40, 3), 90, np.uint8)


def card(
    name: int, entries: tuple[AbilityEntry, ...], level: int | None, group: bool
) -> AbilityCard:
    return AbilityCard(None, 0, 100, level, group, crop(name), ICON, entries)


ABILITIES = SurveyedAbilities(
    mech_abilities=(
        card(10, (AbilityEntry((AbilityChip(ChipKind.SERIES, crop(11)),), crop(12)),), 3, False),
    ),
    pilot_abilities=(
        card(
            20,
            (
                AbilityEntry((), crop(21)),
                AbilityEntry((AbilityChip(ChipKind.TAG, crop(22)),), crop(23)),
                AbilityEntry((AbilityChip(None, crop(24)),), crop(25)),
            ),
            None,
            True,
        ),
    ),
    optional_parts=(card(30, (AbilityEntry((), crop(31)),), None, False),),
)
PROPERTIES = (MechPropertyRow(0, 80, ICON, crop(40), crop(41)),)
ABILITY_TEXTS: dict[int, tuple[str, ...] | None] = {
    10: ("新人類",),
    11: ("SERIES", "機動戰士V鋼彈"),
    12: ("命中率提升10%",),
    20: ("EX角色能力",),
    21: ("攻擊力提升",),
    22: ("TAG", "神聖軍事同盟"),
    23: ("防禦力提升",),
    24: ("TAG 地球聯邦軍(宇宙世紀)",),
    25: None,
    30: ("磁力覆膜",),
    31: ("機動性提升5",),
    40: ("I力場",),
    41: ("光束傷害減輕",),
}


def test_each_ability_part_and_property_gets_its_text_and_its_files(tmp_path: Path) -> None:
    reader = FakeReader(ABILITY_TEXTS)

    found = unit_abilities(
        {WorldCell((3, 4)): ABILITIES},
        {WorldCell((3, 4)): PROPERTIES},
        reader,
        tmp_path,
        Path("crops"),
    )

    unit = found[WorldCell((3, 4))]
    assert unit.mech_abilities is not None and unit.pilot_abilities is not None
    (mech,) = unit.mech_abilities
    assert (mech.name, mech.level, mech.group) == (("新人類",), 3, False)
    assert mech.entries == (
        stage.StageAbilityEntry(
            (stage.StageChip(stage.ChipKind.SERIES, "SERIES", "機動戰士V鋼彈"),), ("命中率提升10%",)
        ),
    )
    (group,) = unit.pilot_abilities
    assert (group.name, group.level, group.group) == (("EX角色能力",), None, True)
    assert group.entries == (
        stage.StageAbilityEntry((), ("攻擊力提升",)),
        stage.StageAbilityEntry(
            (stage.StageChip(stage.ChipKind.TAG, "TAG", "神聖軍事同盟"),), ("防禦力提升",)
        ),
        stage.StageAbilityEntry((stage.StageChip(None, None, None),), None),
    )
    assert unit.optional_parts is not None
    (part,) = unit.optional_parts
    assert (part.name, part.description) == (("磁力覆膜",), ("機動性提升5",))
    assert set(part.crops) == {"icon", "name", "entry0-lines"}
    assert unit.mech_properties is not None
    (prop,) = unit.mech_properties
    assert (prop.name, prop.description) == (("I力場",), ("光束傷害減輕",))
    assert set(group.crops) == {
        "icon",
        "name",
        "entry0-lines",
        "entry1-chip",
        "entry1-lines",
        "entry2-chip",
        "entry2-lines",
    }
    assert group.crops["entry1-chip"] == "crops/unit-3-4-pilotability0-entry1-chip.png"
    assert prop.crops["icon"] == "crops/unit-3-4-property0-icon.png"
    for item in (mech, group, part, prop):
        assert all((tmp_path / path).is_file() for path in item.crops.values())
    assert reader.kinds.count(TextKind.CHIP) == 3


def test_a_panel_with_two_chips_gets_the_text_and_the_file_of_each(tmp_path: Path) -> None:
    chips = (AbilityChip(ChipKind.TAG, crop(1)), AbilityChip(ChipKind.SERIES, crop(2)))
    whole = card(3, (AbilityEntry(chips, crop(4)),), 1, False)
    reader = FakeReader(
        {
            1: ("TAG", "主角"),
            2: ("SERIES", "機動戰士Gundam GQuuuuuuX"),
            3: ("額外行動增加",),
            4: ("「額外行動」+1次",),
        }
    )

    found = unit_abilities(
        {WorldCell((5, 13)): SurveyedAbilities((), (whole,), ())},
        {},
        reader,
        tmp_path,
        Path("crops"),
    )

    abilities = found[WorldCell((5, 13))].pilot_abilities
    assert abilities is not None
    assert abilities[0].entries == (
        stage.StageAbilityEntry(
            (
                stage.StageChip(stage.ChipKind.TAG, "TAG", "主角"),
                stage.StageChip(stage.ChipKind.SERIES, "SERIES", "機動戰士Gundam GQuuuuuuX"),
            ),
            ("「額外行動」+1次",),
        ),
    )
    assert {"entry0-chip", "entry0-chip1"} <= set(abilities[0].crops)


def test_an_unread_list_stays_none_and_an_empty_list_stays_empty(tmp_path: Path) -> None:
    found = unit_abilities(
        {WorldCell((3, 4)): None, WorldCell((5, 6)): SurveyedAbilities((), (), ())},
        {WorldCell((5, 6)): None},
        FakeReader(ABILITY_TEXTS),
        tmp_path,
        Path("crops"),
    )

    assert found[WorldCell((3, 4))] == UnitAbilities(None, None, None, None)
    assert found[WorldCell((5, 6))] == UnitAbilities((), (), (), None)


class FailingReader(FakeReader):
    """Give no text for the first reads, then one line."""

    def __init__(self, failures: int) -> None:
        super().__init__({})
        self.failures = failures
        self.images: list[np.ndarray] = []

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.images.append(image)
        return None if len(self.images) <= self.failures else ("盾牌防禦",)


def property_name(
    reader: FailingReader, caplog: pytest.LogCaptureFixture
) -> tuple[tuple[str, ...] | None, list[str]]:
    """Read one mech property whose description shows only '無'."""
    name, icon = crop(1), np.zeros((4, 4, 3), np.uint8)
    row = MechPropertyRow(0, 100, icon, name, TextCrop(name.image, none=True))
    with caplog.at_level("WARNING"):
        found = unit_abilities({}, {WorldCell((1, 2)): (row,)}, reader, None, Path("crops"))
    assert all(image is name.image for image in reader.images)
    properties = found[WorldCell((1, 2))].mech_properties
    assert properties is not None
    return properties[0].name, [record.getMessage() for record in caplog.records]


def test_an_unread_text_is_read_again_from_the_same_crop(caplog: pytest.LogCaptureFixture) -> None:
    reader = FailingReader(failures=2)

    assert property_name(reader, caplog) == (("盾牌防禦",), [])
    assert len(reader.images) == 3


def test_a_text_stays_unread_after_three_reads(caplog: pytest.LogCaptureFixture) -> None:
    reader = FailingReader(failures=9)

    assert property_name(reader, caplog) == (None, ["text unread"])
    assert len(reader.images) == 3


class SeriesReader(FakeReader):
    """Give no Chinese name for the first conversions, then one name."""

    def __init__(self, texts: dict[int, tuple[str, ...] | None], failures: int = 0) -> None:
        super().__init__(texts)
        self.failures = failures
        self.converted: list[tuple[str, ...]] = []

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        self.converted.append(lines)
        return None if len(self.converted) <= self.failures else "機動戰士鋼彈0083"


LOGO = ("機動戦士ガンダム", "0083")
SECTION = np.full((100, 1200, 3), 190, np.uint8)
COMBINATION = SurveyedCombination(
    ModifierEffects(ModifierEffectState.PRESENT, SECTION),
    (CombinationTag(441, 0, crop(1), True), CombinationTag(441, 1, crop(2), None)),
    (CombinationTag(656, 0, crop(3), False),),
    (CombinationSeries(867, 0, crop(4)),),
    (),
)


def test_each_tag_and_logo_gets_its_text_its_mark_and_its_file(tmp_path: Path) -> None:
    reader = SeriesReader({1: ("試作機",), 2: None, 3: ("軍人",), 4: LOGO})

    found = unit_combinations({WorldCell((3, 4)): COMBINATION}, reader, tmp_path, Path("crops"))[
        WorldCell((3, 4))
    ]

    assert found is not None
    assert [(tag.text, tag.applied_bonus) for tag in found.mech_tags] == [
        (("試作機",), True),
        (None, None),
    ]
    assert [(tag.text, tag.applied_bonus) for tag in found.pilot_tags] == [(("軍人",), False)]
    (series,) = found.mech_series
    assert (series.logo, series.chinese) == (LOGO, "機動戰士鋼彈0083")
    assert found.pilot_series == ()
    assert found.modifier_effects.state is stage.ModifierEffectState.PRESENT
    assert (reader.kinds.count(TextKind.LOGO), reader.converted) == (1, [LOGO])
    crops = [
        *found.modifier_effects.crops.values(),
        *(path for tag in (*found.mech_tags, *found.pilot_tags) for path in tag.crops.values()),
        *series.crops.values(),
    ]
    assert len(set(crops)) == 5
    assert all((tmp_path / path).is_file() for path in crops)


def test_a_failed_conversion_is_tried_again_and_keeps_the_logo_text() -> None:
    texts = {1: ("試作機",), 2: ("單眼",), 3: ("軍人",), 4: LOGO}
    second, never = SeriesReader(texts, failures=1), SeriesReader(texts, failures=9)

    results = [
        unit_combinations({WorldCell((3, 4)): COMBINATION}, reader, None, Path("crops"))[
            WorldCell((3, 4))
        ]
        for reader in (second, never)
    ]

    series = [found.mech_series[0] for found in results if found is not None]
    assert [(one.logo, one.chinese) for one in series] == [(LOGO, "機動戰士鋼彈0083"), (LOGO, None)]
    assert (len(second.converted), len(never.converted)) == (2, 3)


def test_a_logo_without_text_is_not_converted() -> None:
    reader = SeriesReader({1: None, 2: None, 3: None, 4: None})

    found = unit_combinations({WorldCell((3, 4)): COMBINATION}, reader, None, Path("crops"))[
        WorldCell((3, 4))
    ]

    assert found is not None
    assert (found.mech_series[0].logo, found.mech_series[0].chinese) == (None, None)
    assert reader.converted == []


def test_an_unread_combination_tab_stays_none() -> None:
    assert unit_combinations({WorldCell((3, 4)): None}, None, None, Path("crops")) == {(3, 4): None}


def test_the_names_come_from_the_last_summary_page(tmp_path: Path) -> None:
    def page(names: UnitNames | None) -> UnitDetailReading:
        return UnitDetailReading(None, None, None, None, None, unit_names=names)

    details = {
        WorldCell((3, 4)): (
            page(UnitNames(crop(8), crop(9))),
            page(UnitNames(crop(1), crop(2))),
            page(None),
        ),
        WorldCell((5, 6)): (page(None),),
    }
    reader = FakeReader({1: ("諾耶・吉爾 (EX)",), 2: ("阿納貝爾・卡多",)})

    found = unit_names(details, reader, tmp_path, Path("crops"))

    names = found[WorldCell((3, 4))]
    assert names is not None
    assert (names.mech, names.pilot) == (("諾耶・吉爾 (EX)",), ("阿納貝爾・卡多",))
    assert all((tmp_path / path).is_file() for path in names.crops.values())
    assert len(names.crops) == 2
    assert found[WorldCell((5, 6))] is None


def test_an_empty_crop_stays_unread_and_does_not_raise(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    empty = TextCrop(np.zeros((0, 1070, 3), np.uint8))
    skill = SurveyedSkill(420, SkillCard(420, 429, None, None, crop(4), empty))
    reader = FakeReader({4: ("單位技能",)})

    with caplog.at_level("WARNING"):
        found = unit_lists(
            {WorldCell((15, 10)): SurveyedList((), (skill,), ())}, reader, tmp_path, Path("crops")
        )

    lists = found[WorldCell((15, 10))]
    assert lists is not None
    (mech,) = lists[1]
    assert mech.name == ("單位技能",)
    assert mech.description is None
    assert set(mech.crops) == {"name"}
    assert reader.kinds == [TextKind.NAME]
    assert any(record.message == "empty crop" for record in caplog.records)


def test_a_new_visit_reads_only_the_changed_crops_and_its_text_wins(tmp_path: Path) -> None:
    def skills(description: int) -> SurveyedList:
        skill = SurveyedSkill(0, SkillCard(0, 90, None, None, crop(4), crop(description)))
        return SurveyedList((), (skill,), ())

    inner = FakeReader({4: ("單位技能",), 5: ("舊",), 6: ("新",)})
    anchor = WorldCell((3, 4))
    with BackgroundTextReader(inner, 1) as reader:
        texts = SurveyTexts(reader, tmp_path, Path("crops"))
        sync = FakeSync(lists={anchor: skills(5)}, visits={anchor: 1})
        texts.read_ahead(sync)
        texts.read_ahead(sync)
        sync.lists, sync.visits = {anchor: skills(6)}, {anchor: 2}
        texts.read_ahead(sync)
        lists = unit_data(sync, reader, tmp_path, Path("crops")).lists[anchor]

    assert lists is not None
    (skill,) = lists[1]
    assert (skill.name, skill.description) == (("單位技能",), ("新",))
    assert len(inner.kinds) == 3
    saved = cv2.imread(str(tmp_path / skill.crops["description"]))
    assert saved is not None and saved[0, 0, 0] == 6
