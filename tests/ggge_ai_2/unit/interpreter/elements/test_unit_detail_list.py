from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.unit_detail_list import (
    ListCard,
    ListKind,
    list_cards,
    list_headers,
)

FIXTURES = Path(__file__).parents[4] / "fixtures" / "decoded" / "unit_detail_list"


def _frame(seq: int) -> np.ndarray:
    """Paste the label crop and the list crop of a stream frame at their frame places."""
    frame = np.full((1080, 2340, 3), (40, 30, 20), np.uint8)
    for name, x, y in (("label", 430, 232), ("list", 770, 210)):
        crop = cv2.imread(str(FIXTURES / f"{seq}_{name}_x{x}_y{y}.png"))
        assert crop is not None
        frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return frame


@pytest.mark.parametrize(
    ("seq", "kinds"),
    [
        # Run 20261218-032444: the ability tab is still lit, and the list shows the weapons.
        (323294, {ListCard.WEAPON}),
        (323280, {ListCard.ABILITY}),
        # Run 20261218-004550: the skill cards of the action tab.
        (114367, {ListCard.SKILL}),
        # Run 20261218-004550: the action tab is still lit, and the list shows the abilities.
        (171003, {ListCard.ABILITY}),
        # Run 20261218-004550: the white area of the middle weapon card ends left of its bar.
        (157794, {ListCard.WEAPON}),
    ],
)
def test_tells_the_kind_of_each_whole_card(seq: int, kinds: set[ListCard]) -> None:
    found = list_cards(_frame(seq))

    assert found
    assert {kind for kind, _ in found} == kinds


@pytest.mark.parametrize(
    ("seq", "kinds"),
    [
        (323294, {ListKind.ACTION}),
        (323280, {ListKind.ABILITY}),
        (171003, {ListKind.ABILITY}),
    ],
)
def test_tells_the_list_of_each_section_header(seq: int, kinds: set[ListKind]) -> None:
    assert {kind for kind, _ in list_headers(_frame(seq))} == kinds


def test_a_header_that_the_list_top_cuts_tells_no_list() -> None:
    # Run 20261218-004550: the ability tab, with the line of a cut header at the list top.
    assert ListKind.ACTION not in {kind for kind, _ in list_headers(_frame(113469))}


def test_a_locked_skill_with_a_padlock_on_its_icon_is_a_skill_card() -> None:
    # Run 20261224-022207, frame 144501: the action tab with an open and a locked skill.
    crop = cv2.imread(str(FIXTURES.parent / "skill_list_locked_x430_y210.png"))
    assert crop is not None
    frame = np.full((1080, 2340, 3), (40, 30, 20), np.uint8)
    frame[210 : 210 + crop.shape[0], 430 : 430 + crop.shape[1]] = crop

    assert [kind for kind, _ in list_cards(frame)] == [ListCard.SKILL, ListCard.SKILL]
