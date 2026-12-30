"""The options in the scroll areas, on labeled frames."""

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.scroll_options import LOGO_ROW, series_cards
from ggge_ai_2.screenmodel.scroll_order import Series
from tests.ggge_ai_2.dataset import cases, load_image

CASES = {case.id: case for case in cases()}
FIRST_SERIES = "cap20261230-series_s00"
LAST_SERIES = "cap20261230-series_s17"


def _image(case_id: str) -> np.ndarray:
    return load_image(CASES[case_id]).copy()


def test_every_series_has_a_row() -> None:
    assert set(LOGO_ROW) == set(Series)


def test_names_the_series_at_both_ends_of_the_list() -> None:
    first = {series for series, _ in series_cards(_image(FIRST_SERIES))}
    last = {series for series, _ in series_cards(_image(LAST_SERIES))}

    assert first == {Series.GUNDAM, Series.ZETA, Series.SEED}
    assert last == {Series.NARRATIVE, Series.F91, Series.VICTORY}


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


def test_the_logo_of_a_sequel_is_not_the_first_series() -> None:
    assert Series.SEED not in dict(series_cards(_image("cap20261230-vm_series_list")))
