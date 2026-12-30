from __future__ import annotations

from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.interpreter.seen_options import seen_options
from tests.ggge_ai_2.dataset import cases, load_image

CASES = {case.id: case for case in cases()}


def _options(case_id: str) -> dict[str, tuple[bool, bool]]:
    image = load_image(CASES[case_id])
    elements = [found for detector in DETECTORS for found in detector.detect(image)]
    return {option.name: (option.selected, option.locked) for option in seen_options(elements)}


def test_the_series_list_gives_its_series() -> None:
    assert set(_options("cap20261230-series_s00")) == {"gundam", "zeta", "seed"}


def test_a_stage_list_gives_the_selected_stage() -> None:
    options = _options("cap20261230-tap_g1_N13")

    assert [name for name, (selected, _) in options.items() if selected] == ["normal_13"]


def test_a_stage_list_gives_the_locked_stages() -> None:
    options = _options("cap20261230-vm_gundam_locked")

    assert [name for name, (_, locked) in options.items() if locked] == ["hard_2", "hard_3"]


def test_another_screen_gives_no_option() -> None:
    assert _options("cap20261230-vm_stage_page") == {}
