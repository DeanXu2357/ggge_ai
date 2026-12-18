from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.unitdetailparser.contract import Parameter, ParameterKind
from ggge_ai_2.unitdetailparser.tabs import read_parameter

DECODED = Path(__file__).resolve().parents[3] / "fixtures/decoded"


def _row(name: str) -> np.ndarray:
    image = cv2.imread(str(DECODED / f"parameter_{name}.png"))
    assert image is not None
    return image


# Rows of frames that the device service stream gave in run 20261217-195401 of #130. The four
# complete adb rounds of the 1207 test read the same rows as 2767 and 855.
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("attack_bonus_2767", Parameter(2767, ParameterKind.BONUS)),
        ("ranged_raised_855", Parameter(855, ParameterKind.RAISED_TOTAL)),
    ],
)
def test_reads_a_parameter_row_of_a_decoded_frame(name: str, expected: Parameter) -> None:
    row = _row(name)
    unmatched: list[str] = []

    parameter = read_parameter(row, (0, 0, row.shape[1], row.shape[0]), name, unmatched)

    assert parameter == expected
    assert unmatched == []
