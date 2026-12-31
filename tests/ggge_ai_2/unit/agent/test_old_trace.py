from __future__ import annotations

import pytest

from ggge_ai_2.agent.old_trace import upgrade_belief, upgrade_record
from ggge_ai_2.agent.trace_json import decode_record, decode_seen, encode_record
from ggge_ai_2.belief.contract import CameraView, CellPlace, CellReading, MapReading, Sensed
from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.stream.contract import StillWindow

# A cell of 125 by 125 pixels with its bottom right corner at the middle of the screen.
PLACE = CellPlace((1107, 477), ((1045, 415), (1170, 415), (1170, 540), (1045, 540)))
RECORD = Sensed(
    StillWindow(1.0, 2.0, 7),
    map=MapReading(
        {ScreenCell((3, 2)): CellReading.EMPTY},
        frozenset(),
        (),
        {},
        {ScreenCell((3, 2)): PLACE},
        None,
        None,
        CameraView((1.75, 4.61), 19.2, 17.3, 8.9),
        covered_cells=frozenset({ScreenCell((0, 0))}),
        max_covered_cells=frozenset({ScreenCell((0, 0)), ScreenCell((2, 0))}),
    ),
)


def test_a_record_of_the_present_form_stays_the_same() -> None:
    data = encode_record(RECORD)

    assert upgrade_record(data) == data


def test_a_record_without_a_camera_gets_it_from_the_places_of_its_cells() -> None:
    data = encode_record(RECORD)
    del data["camera"]

    record = decode_record(upgrade_record(data))

    assert record.map is not None
    assert record.map.camera.centre == pytest.approx((4, 3))
    camera = record.map.camera
    assert (camera.top_columns, camera.bottom_columns) == pytest.approx((2340 / 125, 2340 / 125))
    assert camera.rows == pytest.approx(1080 / 125)


def test_a_record_without_covered_cells_gets_none() -> None:
    data = encode_record(RECORD)
    del data["covered_cells"], data["max_covered_cells"]

    record = decode_record(upgrade_record(data))

    assert record.map is not None
    assert record.map.covered_cells == record.map.max_covered_cells == frozenset()


def test_a_belief_without_the_seen_screens_gets_none() -> None:
    assert decode_seen(upgrade_belief({"screen": None})) == ()


@pytest.mark.parametrize("field", ["camera", "covered_cells", "max_covered_cells"])
def test_the_present_form_needs_each_field(field: str) -> None:
    data = encode_record(RECORD)
    del data[field]

    with pytest.raises(KeyError, match=field):
        decode_record(data)
