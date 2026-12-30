from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import (
    EmptyMark,
    ListHeader,
    ReadingBlock,
    SkillCard,
    WeaponCard,
    WeaponSkillList,
)
from ggge_ai_2.unitdetailparser.glyphs import templates
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.weapon_list import (
    CARD,
    COLUMNS,
    DESCRIPTION,
    HEADER_BAR_X,
    HEADER_BOX,
    LIST_TOP,
    PANEL,
    SHADOW,
    read_weapon_skill_list,
    table_columns,
)
from tests.ggge_ai_2.dataset import Case, cases, load_image

RULED = [case for case in cases() if case.weapon_skill_list is not None]
# The card edges come from the shadow under each card, so a reading can differ by a few rows.
ROWS = 4


def _read(case: Case) -> tuple[WeaponSkillList, tuple[str, ...]]:
    frame = Frame(load_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.WEAPON_SKILL_LIST}))
    assert reading.weapon_skill_list is not None
    return reading.weapon_skill_list, reading.unmatched


def _ruling(case: Case, key: str) -> list[dict[str, Any]]:
    """Return the ruled items of 'key' that the frame shows whole."""
    assert case.weapon_skill_list is not None
    # The cases also rule the items that the list edge cuts, for a reader that is not built.
    return [item for item in case.weapon_skill_list[key] if "cut" not in item]


def _near(read: int, ruled: int) -> bool:
    return abs(read - ruled) <= ROWS


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_whole_headers(case: Case) -> None:
    listing, _ = _read(case)

    headers = [header for header in listing.headers if header.cut is None]
    ruled = _ruling(case, "headers")
    assert [header.section for header in headers] == [h["section"] for h in ruled]
    assert all(_near(header.top, h["top"]) for header, h in zip(headers, ruled, strict=True))


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_numbers_of_the_whole_weapon_cards(case: Case) -> None:
    listing, unmatched = _read(case)

    weapons = [card for card in listing.weapons if card.cut is None]
    ruled = _ruling(case, "weapons")
    assert [(card.range, card.power, card.en) for card in weapons] == [
        (w["range"], w["power"], w["en"]) for w in ruled
    ]
    assert all(
        _near(card.top, w["top"]) and _near(card.bottom, w["bottom"])
        for card, w in zip(weapons, ruled, strict=True)
    )
    assert unmatched == ()


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_level_and_sp_of_the_whole_skill_cards(case: Case) -> None:
    listing, unmatched = _read(case)

    skills = [card for card in listing.skills if card.cut is None]
    ruled = _ruling(case, "skills")
    assert [(card.level, card.sp) for card in skills] == [(s["level"], s["sp"]) for s in ruled]
    assert all(
        _near(card.top, s["top"]) and _near(card.bottom, s["bottom"])
        for card, s in zip(skills, ruled, strict=True)
    )
    assert unmatched == ()


ORDERED = [case for case in RULED if "order" in (case.weapon_skill_list or {})]
KINDS = {
    "headers": ListHeader,
    "weapons": WeaponCard,
    "skills": SkillCard,
    "empty": EmptyMark,
}


@pytest.mark.parametrize("case", ORDERED, ids=[case.id for case in ORDERED])
def test_reads_every_item_in_frame_order_with_its_cut(case: Case) -> None:
    listing, _ = _read(case)

    assert case.weapon_skill_list is not None
    ruled: list[tuple[str, dict[str, Any]]] = []
    for reference in case.weapon_skill_list["order"]:
        key, index = reference.removesuffix("]").split("[")
        ruled.append((key, case.weapon_skill_list[key][int(index)]))
    assert [type(item) for item in listing.items] == [KINDS[key] for key, _ in ruled]
    for item, (key, rule) in zip(listing.items, ruled, strict=True):
        assert _near(item.top, rule["top"]), (item, rule)
        if not isinstance(item, ListHeader):
            assert _near(item.bottom, rule["bottom"]), (item, rule)
        if not isinstance(item, EmptyMark):
            assert (None if item.cut is None else item.cut.value) == rule.get("cut"), (item, rule)
        if isinstance(item, ListHeader):
            assert (None if item.section is None else item.section.value) == rule["section"]


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_cuts_the_name_and_the_description_of_each_skill_card(case: Case) -> None:
    listing, _ = _read(case)

    for card in (card for card in listing.skills if card.cut is None):
        assert card.name.image.shape[0] >= 20 and card.name.image.shape[1] >= 40
        assert card.description.image.shape[0] >= 40
        assert card.description.image.shape[1] >= 600


def test_the_view_of_two_frames_gives_the_scroll_between_them() -> None:
    first, _ = _read(next(case for case in RULED if case.id.endswith("scroll3")))
    second, _ = _read(next(case for case in RULED if case.id.endswith("scroll4")))

    assert first.view.shape == second.view.shape
    assert first.view.ndim == 2


def _synthetic_list_frame() -> np.ndarray:
    image = np.full((1080, 2340, 3), PANEL, dtype=np.uint8)
    return image


def _draw_skill_card(image: np.ndarray, top: int, bottom: int) -> None:
    top_clip = max(LIST_TOP, top)
    image[top_clip : bottom + 1, 788:2025] = CARD
    desc_top = max(LIST_TOP, top + DESCRIPTION[1])
    if desc_top < bottom + DESCRIPTION[3]:
        image[desc_top : bottom + DESCRIPTION[3], DESCRIPTION[0] : DESCRIPTION[2]] = PANEL
    image[bottom + 1 : bottom + 6, 788:2025] = SHADOW


def test_a_cut_skill_card_at_the_list_top_is_not_read_as_a_whole_card() -> None:
    image = _synthetic_list_frame()
    _draw_skill_card(image, top=81, bottom=428)
    _draw_skill_card(image, top=500, bottom=718)

    listing = read_weapon_skill_list(image, [])

    whole = [card for card in listing.skills if card.cut is None]
    assert [(card.top, card.bottom) for card in whole] == [(500, 718)]
    assert whole[0].description.image.shape[0] > 0


def test_a_narrow_bright_tail_below_a_card_does_not_extend_its_bottom() -> None:
    image = _synthetic_list_frame()
    _draw_skill_card(image, top=372, bottom=528)
    image[529:542, 1428:1444] = CARD

    listing = read_weapon_skill_list(image, [])

    assert [(card.top, card.bottom) for card in listing.skills] == [(372, 528)]


def test_white_pixels_from_the_weapon_icon_do_not_shift_table_columns() -> None:
    image = _synthetic_list_frame()
    top, bottom = 300, 600
    image[top : bottom + 1, 788:2025] = CARD
    band_top, band_bottom = 370, 405
    # Dark table header bar starts at 945; white badge on the left weapon icon extends to 926.
    image[band_top:band_bottom, 945:1997] = (80, 80, 80)
    image[band_top - 10 : band_bottom + 10, 810:926] = (90, 90, 90)
    image[band_top + 4 : band_bottom - 4, 900:926] = (245, 245, 245)
    for center in (1028, 1198, 1385, 1555, 1709, 1896):
        image[band_top + 8 : band_bottom - 8, center - 15 : center + 15] = (245, 245, 245)

    found = table_columns(image, top, bottom, dx=0)

    assert found is not None
    assert tuple(found.keys()) == COLUMNS
    assert found["level"][0] == 945
    assert found["critical"][2] == 1997


def test_a_card_with_a_weapon_table_and_no_blue_bar_is_a_weapon_card() -> None:
    image = _synthetic_list_frame()
    top, bottom = 300, 600
    image[top : bottom + 1, 788:2025] = CARD
    image[bottom + 1 : bottom + 6, 788:2025] = SHADOW
    band_top, band_bottom = 370, 405
    image[band_top:band_bottom, 945:1997] = (80, 80, 80)
    for center in (1028, 1198, 1385, 1555, 1709, 1896):
        image[band_top + 8 : band_bottom - 8, center - 15 : center + 15] = (245, 245, 245)

    listing = read_weapon_skill_list(image, [])

    assert [(card.top, card.bottom) for card in listing.weapons] == [(300, 600)]
    assert listing.skills == ()


def _draw_header(image: np.ndarray, section: str, top: int, line: bool) -> None:
    """Draw the title of a header in gray, without the blue of its bar, and the line under it."""
    left, up, right, down = HEADER_BOX
    title = templates("header")[section]
    image[top + up : top + down, HEADER_BAR_X + left : HEADER_BAR_X + right] = title[..., None]
    if line:
        image[top + 37 : top + 39, 787:2030] = (200, 184, 177)


def test_a_header_is_its_title_and_the_line_under_it_without_the_blue_bar() -> None:
    image = _synthetic_list_frame()
    _draw_header(image, "weapons", top=245, line=True)

    listing = read_weapon_skill_list(image, [])

    assert [(header.section, header.top) for header in listing.headers] == [("weapons", 245)]


def test_a_title_without_the_line_under_it_is_no_header() -> None:
    image = _synthetic_list_frame()
    _draw_header(image, "weapons", top=245, line=False)

    listing = read_weapon_skill_list(image, [])

    assert listing.headers == ()


def _paste_glyph(image: np.ndarray, glyph: np.ndarray, x: int, y: int, w: int, h: int) -> None:
    cols = np.nonzero(glyph.any(axis=0))[0]
    rows = np.nonzero(glyph.any(axis=1))[0]
    tight = glyph[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]
    scaled = cv2.resize(tight, (w, h), interpolation=cv2.INTER_NEAREST)
    image[y : y + h, x : x + w][scaled > 127] = (250, 250, 250)


def test_reads_two_digit_sp_cost_on_a_shifted_skill_icon() -> None:
    image = _synthetic_list_frame()
    top, bottom = 500, 718
    _draw_skill_card(image, top, bottom)
    # Shift the round skill icon, with the plate under its disc, so SP follows the icon.
    icon_x, icon_y = 808, top + 56
    cv2.circle(image, (icon_x + 60, icon_y + 60), 60, (40, 40, 40), -1)
    image[icon_y + 90 : icon_y + 131, icon_x + 20 : icon_x + 100] = (40, 40, 40)
    font = templates("sp")
    _paste_glyph(image, font["S"], icon_x + 35, icon_y + 103, 10, 21)
    _paste_glyph(image, font["P"], icon_x + 50, icon_y + 103, 11, 21)
    _paste_glyph(image, font["1"], icon_x + 66, icon_y + 100, 7, 26)
    _paste_glyph(image, font["0"], icon_x + 78, icon_y + 100, 14, 26)

    unmatched: list[str] = []
    listing = read_weapon_skill_list(image, unmatched)

    assert [card.sp for card in listing.skills] == [10]
    assert unmatched == []


# A crop of an emulator frame, run 20261224-022207, frame 103946. The range cell and the EN
# cell of the second card hold the line to the next column.
EDGE_LIST = (
    Path(__file__).resolve().parents[3] / "fixtures/decoded/weapon_list_r022207_x780_y230.png"
)


def test_reads_the_values_when_a_cell_holds_the_column_line() -> None:
    crop = cv2.imread(str(EDGE_LIST))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[230 : 230 + crop.shape[0], 780 : 780 + crop.shape[1]] = crop
    unmatched: list[str] = []

    items = read_weapon_skill_list(image, unmatched, 2).items

    cards = [item for item in items if isinstance(item, WeaponCard)]
    assert [(card.range, card.power, card.en) for card in cards] == [
        ("1-1", 3300, 24),
        ("1-3", 3200, 24),
    ]
    assert unmatched == []


LOCKED_LIST = (
    Path(__file__).resolve().parents[3] / "fixtures/decoded/skill_list_locked_x430_y210.png"
)


def test_reads_the_lock_of_a_skill_from_its_icon() -> None:
    crop = cv2.imread(str(LOCKED_LIST))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[210 : 210 + crop.shape[0], 430 : 430 + crop.shape[1]] = crop
    unmatched: list[str] = []

    skills = [
        item
        for item in read_weapon_skill_list(image, unmatched, 2).items
        if isinstance(item, SkillCard) and item.cut is None
    ]

    assert [(skill.level, skill.sp, skill.locked) for skill in skills] == [
        (4, 5, False),
        (4, None, True),
    ]
    assert unmatched == []


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_no_lock_on_the_skills_of_the_labeled_frames(case: Case) -> None:
    listing, _ = _read(case)

    skills = [skill for skill in listing.skills if skill.cut is None]
    assert {skill.locked for skill in skills} <= {False}
