from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import (
    DamageType,
    GridMark,
    ReadingBlock,
    WeaponCategory,
    WeaponInfoReading,
)
from ggge_ai_2.unitdetailparser.glyphs import templates
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.weapon_info import (
    CATEGORY_LABEL,
    DAMAGE,
    GRID,
    TARGET_VALUE,
    read_grid,
    read_weapon_info,
)
from ggge_ai_2.unitdetailparser.weapon_list import read_table_value, table_int
from tests.ggge_ai_2.dataset import Case, cases, load_image

RULED = [case for case in cases() if case.weapon_info is not None]
NUMBERS = ("level", "ex", "range", "power", "en", "hit", "critical", "ammo", "target")


def _read(case: Case) -> tuple[WeaponInfoReading, tuple[str, ...]]:
    frame = Frame(load_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.WEAPON_INFO}))
    assert reading.weapon_info is not None
    return reading.weapon_info, reading.unmatched


def _ruling(case: Case) -> dict[str, Any]:
    assert case.weapon_info is not None
    return case.weapon_info


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_ruled_values(case: Case) -> None:
    info, unmatched = _read(case)

    ruled = _ruling(case)
    assert {name: getattr(info, name) for name in NUMBERS} == {
        name: ruled[name] for name in NUMBERS
    }
    assert unmatched == ()


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_damage_types_and_the_categories(case: Case) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)
    assert info.damage_types is not None and info.categories is not None
    assert sorted(kind.value for kind in info.damage_types) == sorted(ruled["damage_types"])
    assert sorted(kind.value for kind in info.categories) == sorted(ruled["categories"])


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_cuts_a_crop_for_each_text_section_that_the_page_shows(case: Case) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)
    assert info.name.image.shape[0] >= 25
    assert info.effect.image.shape[0] >= 25
    assert info.limit is not None and info.limit.image.shape[0] >= 25
    assert (info.core is not None) == (ruled["core"] is not None)


MARKS = {
    "U": GridMark.USE,
    "S": GridMark.SELECT,
    "R": GridMark.RANGE,
    "E": GridMark.EFFECT,
    "M": GridMark.MOVE,
}


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_marks_of_each_grid_cell(case: Case) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)["grid"]
    assert info.grid is not None
    assert info.grid.size == ruled["size"]
    expected = {
        (column, row): frozenset(MARKS[mark] for mark in token)
        for row, line in enumerate(ruled["rows"])
        for column, token in enumerate(line.split())
        if token != "."
    }
    assert dict(info.grid.cells) == expected
    assert info.grid.origin == tuple(ruled["origin"])


def test_finds_the_core_section_on_the_page_of_an_ssp_weapon() -> None:
    case = next(case for case in cases() if case.id == "rec20261014-208")
    frame = Frame(load_image(case), captured_at=0.0, seq=0)

    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.WEAPON_INFO}))

    assert reading.weapon_info is not None
    assert reading.weapon_info.core is not None
    assert reading.weapon_info.limit is not None


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_marks_a_section_that_shows_only_none(case: Case) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)
    assert info.effect.none == (ruled["effect"] == ["無"])
    assert info.limit is not None and info.limit.none == (ruled["limit"] == ["無"])


def _paint_template(image: np.ndarray, box: tuple[int, int, int, int], mask: np.ndarray) -> None:
    left, top, right, bottom = box
    image[top:bottom, left:right] = (215, 200, 194)
    y0 = top + (bottom - top - mask.shape[0]) // 2
    x0 = left + (right - left - mask.shape[1]) // 2
    patch = image[y0 : y0 + mask.shape[0], x0 : x0 + mask.shape[1]]
    patch[mask > 127] = (60, 50, 45)


def test_reads_a_supply_map_weapon_without_attack_fields() -> None:
    base = next(case for case in cases() if case.id == "v2tab20261126-info-w1")
    image = load_image(base).copy()

    # Replace 武器類型 with 補給類型, clear DAMAGE (leaving a 1 px bottom rule), replace 敵方
    # with 己方, and draw a single horizontal '-' in the POWER cell.
    _paint_template(image, CATEGORY_LABEL, templates("categorylabel")["補給類型"])
    left, top, right, bottom = DAMAGE
    image[top:bottom, left:right] = (215, 200, 194)
    image[bottom - 1 : bottom, left + 20 : right - 20] = (140, 130, 125)
    _paint_template(image, TARGET_VALUE, templates("target")["己方"])
    image[306:356, 610:745] = (215, 200, 194)
    image[332:335, 680:687] = (60, 50, 45)

    unmatched: list[str] = []
    info = read_weapon_info(image, unmatched)

    assert unmatched == []
    assert info.categories == frozenset()
    assert info.damage_types == frozenset()
    assert info.power == 0
    assert info.target == "己方"


def test_reads_a_dash_table_value_as_zero() -> None:
    image = np.full((40, 140, 3), (215, 200, 194), np.uint8)
    image[20:23, 66:73] = (60, 50, 45)
    unmatched: list[str] = []

    text = read_table_value(image, (0, 0, 140, 40), "weapon_info.power", unmatched)

    assert text == "-"
    assert table_int(text) == 0
    assert unmatched == []


def test_reads_a_19x19_grid_with_a_white_use_icon_on_an_effect_cell() -> None:
    image = np.full((1080, 2400, 3), (215, 200, 194), np.uint8)
    left, top, right, bottom = GRID
    area = image[top:bottom, left:right]
    area[:] = (235, 220, 211)
    size = 19
    width = area.shape[1]
    side = width / size
    for index in range(1, size):
        pos = round(index * width / size)
        area[pos - 1 : pos + 1, :] = (165, 155, 150)
        area[:, pos - 1 : pos + 1] = (165, 155, 150)
    # Fill (9, 9) with cyan EFFECT and paint a white use_triangle on it.
    x0, x1 = round(9 * side) + 2, round(10 * side) - 2
    y0, y1 = round(9 * side) + 2, round(10 * side) - 2
    area[y0:y1, x0:x1] = (251, 240, 123)
    icon = cv2.resize(
        templates("grid")["use_triangle"],
        (x1 - x0 - 6, y1 - y0 - 6),
        interpolation=cv2.INTER_AREA,
    )
    area[y0 + 3 : y1 - 3, x0 + 3 : x1 - 3][icon > 127] = (255, 255, 255)

    grid = read_grid(image, 0)

    assert grid is not None
    assert grid.size == 19
    assert grid.origin == (9, 9)
    assert grid.cells[(9, 9)] == frozenset({GridMark.EFFECT, GridMark.USE})


# A crop of a frame that the device service stream gave at 8 Mbit/s, pair
# weapon_info_in_unit_detail/000 of #130. The lossless screencap of the same moment reads the
# category 射擊 and shows the 限制 header.
DECODED_CARD = Path(__file__).resolve().parents[3] / "fixtures/decoded/weapon_info_x290_y130.png"
DECODED_DX = 17


def _decoded_card() -> np.ndarray:
    crop = cv2.imread(str(DECODED_CARD))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[130 : 130 + crop.shape[0], 290 : 290 + crop.shape[1]] = crop
    return image


def test_reads_the_category_on_a_decoded_frame() -> None:
    info = read_weapon_info(_decoded_card(), [], DECODED_DX)

    assert info.categories == frozenset({WeaponCategory.RANGED})


def test_finds_the_limit_header_on_a_decoded_frame() -> None:
    info = read_weapon_info(_decoded_card(), [], DECODED_DX)

    assert info.limit is not None


# A crop of an emulator frame, run 20261224-022207, frame 76576. The page is one pixel off
# the phone layout, so the EN cell holds the line to the next column.
EDGE_CARD = DECODED_CARD.with_name("weapon_info_r022207_x290_y130.png")
EDGE_DX = 19
# Run 20261224-041940, frame 347993: a map weapon.
MAP_CARD = DECODED_CARD.with_name("weapon_info_r041940_x290_y130.png")


def _emulator_page(path: Path) -> np.ndarray:
    crop = cv2.imread(str(path))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[130 : 130 + crop.shape[0], 290 : 290 + crop.shape[1]] = crop
    return image


def test_reads_the_values_when_a_cell_holds_the_column_line() -> None:
    image = _emulator_page(EDGE_CARD)
    unmatched: list[str] = []

    info = read_weapon_info(image, unmatched, EDGE_DX)

    assert (info.range, info.power, info.en, info.hit, info.critical) == ("1-2", 3100, 21, 100, 5)
    assert info.damage_types == frozenset({DamageType.BEAM})
    assert unmatched == []


def test_reads_the_target_when_the_label_box_is_lighter_than_its_text_edges() -> None:
    unmatched: list[str] = []

    info = read_weapon_info(_emulator_page(MAP_CARD), unmatched, EDGE_DX)

    assert (info.range, info.power, info.ammo, info.target) == ("MAP", 3400, 1, "敵方")
    assert unmatched == []
