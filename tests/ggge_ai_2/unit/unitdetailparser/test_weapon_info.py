from __future__ import annotations

from typing import Any

import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import GridMark, ReadingBlock, WeaponInfoReading
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import (
    ReadingCase,
    cases,
    reading_cases,
    load_reading_image,
    load_image,
)

RULED = [case for case in reading_cases() if case.weapon_info is not None]
NUMBERS = ("level", "ex", "range", "power", "en", "hit", "critical", "ammo", "target")


def _read(case: ReadingCase) -> tuple[WeaponInfoReading, tuple[str, ...]]:
    frame = Frame(load_reading_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.WEAPON_INFO}))
    assert reading.weapon_info is not None
    return reading.weapon_info, reading.unmatched


def _ruling(case: ReadingCase) -> dict[str, Any]:
    assert case.weapon_info is not None
    return case.weapon_info


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_ruled_values(case: ReadingCase) -> None:
    info, unmatched = _read(case)

    ruled = _ruling(case)
    assert {name: getattr(info, name) for name in NUMBERS} == {
        name: ruled[name] for name in NUMBERS
    }
    assert unmatched == ()


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_damage_types_and_the_categories(case: ReadingCase) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)
    assert info.damage_types is not None and info.categories is not None
    assert sorted(kind.value for kind in info.damage_types) == sorted(ruled["damage_types"])
    assert sorted(kind.value for kind in info.categories) == sorted(ruled["categories"])


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_cuts_a_crop_for_each_text_section_that_the_page_shows(case: ReadingCase) -> None:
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
def test_reads_the_marks_of_each_grid_cell(case: ReadingCase) -> None:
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
def test_marks_a_section_that_shows_only_none(case: ReadingCase) -> None:
    info, _ = _read(case)

    ruled = _ruling(case)
    assert info.effect.none == (ruled["effect"] == ["無"])
    assert info.limit is not None and info.limit.none == (ruled["limit"] == ["無"])
