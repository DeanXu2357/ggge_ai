"""The entrances of the stage page, on an account with locked ones and on one without."""

import pytest

from ggge_ai_2.interpreter.elements.stage_select import Entrance, entrances, locked_entrances
from tests.ggge_ai_2.dataset import cases, load_image

LOCKED_CASE = "cap20261230-vm_stage_page"
PAGES = [case for case in cases() if case.screen == "stage_chosen"]


@pytest.mark.parametrize("case", PAGES, ids=lambda case: case.id)
def test_only_the_locked_entrances_have_a_lock(case) -> None:
    locked = {entrance for entrance, _ in locked_entrances(load_image(case))}
    expected = {Entrance.DOMINATION_BATTLE, Entrance.MASTER_LEAGUE}

    assert locked == (expected if case.id == LOCKED_CASE else set())


def test_a_locked_entrance_is_not_a_card_to_press() -> None:
    image = load_image(next(case for case in PAGES if case.id == LOCKED_CASE))
    cards = {entrance for entrance, _ in entrances(image)}

    assert cards.isdisjoint({Entrance.DOMINATION_BATTLE, Entrance.MASTER_LEAGUE})
