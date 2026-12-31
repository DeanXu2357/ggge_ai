"""The options in the scroll areas, on labeled frames."""

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.scroll_options import LOGO_ROW, series_cards, stage_nodes
from ggge_ai_2.screenmodel.scroll_order import Series
from tests.ggge_ai_2.dataset import cases, load_image

CASES = {case.id: case for case in cases()}
FIRST_SERIES = "cap20261230-series_s00"
BEFORE_LAST_SERIES = "cap20261230-series_s17"
LAST_SERIES = "run20261231-112946-3349530"
STAGES = "cap20261230-tap_g1_N13"


def _image(case_id: str) -> np.ndarray:
    return load_image(CASES[case_id]).copy()


def test_every_series_has_a_row() -> None:
    assert set(LOGO_ROW) == set(Series)


def test_names_the_series_at_both_ends_of_the_list() -> None:
    first = {series for series, _ in series_cards(_image(FIRST_SERIES))}
    last = {series for series, _ in series_cards(_image(LAST_SERIES))}

    assert first == {Series.GUNDAM, Series.ZETA, Series.SEED}
    assert last == {Series.VICTORY, Series.G_RECONGUISTA}


def test_the_new_last_series_is_only_on_its_own_card() -> None:
    others = [
        case.id for case in cases() if case.screen == "series_list" and case.id != LAST_SERIES
    ]

    assert BEFORE_LAST_SERIES in others
    for case_id in others:
        assert Series.G_RECONGUISTA not in dict(series_cards(_image(case_id))), case_id
    assert {series for series, _ in series_cards(_image(BEFORE_LAST_SERIES))} == {
        Series.NARRATIVE,
        Series.F91,
        Series.VICTORY,
    }


def test_a_covered_logo_is_no_option() -> None:
    image = _image(FIRST_SERIES)
    left, top, right, bottom = dict(series_cards(image))[Series.ZETA]
    cv2.rectangle(image, (left, top), (right, bottom), (60, 40, 30), -1)

    assert Series.ZETA not in dict(series_cards(image))


def test_a_moved_logo_keeps_its_name() -> None:
    image = _image(FIRST_SERIES)
    before = dict(series_cards(image))
    after = dict(series_cards(np.roll(image, 90, axis=1)))

    assert after.keys() == before.keys()
    assert all(abs(after[s][0] - before[s][0] - 90) <= 3 for s in before)


def test_reads_each_stage_and_the_selected_one() -> None:
    nodes = stage_nodes(_image(STAGES))

    assert [str(node.stage) for node in nodes] == [
        "normal_12",
        "normal_13",
        "normal_14",
        "hard_1",
        "hard_2",
        "hard_3",
    ]
    assert [str(node.stage) for node in nodes if node.selected] == ["normal_13"]


def _states(case_id: str) -> dict[str, tuple[str | None, int | None]]:
    return {str(node.stage): (node.state, node.stars) for node in stage_nodes(_image(case_id))}


def test_reads_the_state_and_the_stars_of_a_stage_that_is_not_complete() -> None:
    states = _states("cap20261230-vm_gundam_clear")

    assert states["normal_11"] == ("clear", 2)
    assert states["normal_10"] == states["normal_12"] == ("complete", 3)


def test_reads_a_locked_stage_and_the_open_one_before_it() -> None:
    states = _states("cap20261230-vm_gundam_locked")

    assert states["hard_1"] == ("open", 0)
    assert states["hard_2"] == states["hard_3"] == ("locked", 0)
    assert "normal_3" not in states


def test_a_stage_that_the_edge_cuts_has_no_state() -> None:
    image = np.roll(_image("cap20261230-vm_gundam_clear"), 25, axis=1)
    node = next(node for node in stage_nodes(image) if str(node.stage) == "normal_7")

    assert (node.state, node.stars) == (None, None)


def test_a_line_of_the_background_is_no_stage() -> None:
    nodes = stage_nodes(_image("cap20261230-vm_stage_list_n6_n12"))

    assert [str(node.stage) for node in nodes] == [f"normal_{n}" for n in range(6, 13)]


def test_a_number_that_the_edge_cuts_is_no_stage() -> None:
    image = _image("cap20261230-vm_gundam_clear")
    assert "normal_12" in {str(node.stage) for node in stage_nodes(image)}

    cut = {str(node.stage) for node in stage_nodes(np.roll(image, 325, axis=1))}

    assert "normal_1" not in cut


def test_the_logo_of_a_sequel_is_not_the_first_series() -> None:
    assert Series.SEED not in dict(series_cards(_image("cap20261230-vm_series_list")))
