from __future__ import annotations

import numpy as np
import pytest

from ggge_ai_2.interpreter.elements import stage_select
from ggge_ai_2.interpreter.elements.stage_select import UnitBlockState
from tests.ggge_ai_2.dataset import cases, load_image

FILLED, EMPTY, LOCKED = UnitBlockState.FILLED, UnitBlockState.EMPTY, UnitBlockState.LOCKED
CASES = {case.id: case for case in cases()}


def _image(case_id: str) -> np.ndarray:
    return load_image(CASES[case_id])


@pytest.mark.parametrize(
    ("case_id", "states"),
    [
        ("rec20261014-441", [FILLED] * 5),
        ("cap20261230-vm_sortie_prep_locked_slots", [FILLED, FILLED, LOCKED, LOCKED, LOCKED]),
        ("cap20261230-vm_sortie_prep_empty_slots", [FILLED, FILLED, EMPTY, EMPTY, EMPTY]),
    ],
)
def test_the_layout_has_five_blocks_in_each_state(
    case_id: str, states: list[UnitBlockState]
) -> None:
    image = _image(case_id)
    numbers = [number for number, _ in stage_select.unit_blocks(image)]

    assert numbers == [1, 2, 3, 4, 5]
    assert [stage_select.unit_block_state(image, number) for number in numbers] == states


def test_a_locked_formation_button_keeps_its_name() -> None:
    image = _image("cap20261230-vm_sortie_prep_locked_slots")
    buttons = [button for button, _ in stage_select.formation_buttons(image)]

    assert buttons == list(stage_select.FormationButton)
    assert [button for button in buttons if button and stage_select.is_locked(image, button)] == [
        stage_select.FormationButton.EQUIP_OP
    ]


def test_no_formation_button_is_locked_on_a_full_account() -> None:
    image = _image("rec20261014-441")

    assert not any(stage_select.is_locked(image, button) for button in stage_select.FormationButton)


@pytest.mark.parametrize(
    ("case_id", "locked"),
    [
        ("cap20261230-vm_series_stage_info_locked", True),
        ("vid20261230-143541-1109", False),
    ],
)
def test_the_select_button_keeps_its_name_when_it_is_locked(case_id: str, locked: bool) -> None:
    image = _image(case_id)

    assert stage_select.page_button(image) is not None
    assert stage_select.page_button_text(image) is stage_select.PageButton.SELECT
    assert stage_select.is_locked(image, stage_select.PageButton.SELECT) is locked
