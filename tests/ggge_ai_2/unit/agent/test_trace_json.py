from __future__ import annotations

import json

import pytest

from ggge_ai_2.actuator.contract import Key, Swipe, Tap
from ggge_ai_2.agent.map_reading import map_reading
from ggge_ai_2.agent.trace_json import decode_record, encode_gesture, encode_record
from ggge_ai_2.belief.contract import Phase, Sensed
from ggge_ai_2.interpreter.seen_map import seen_map
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.stream.contract import Frame, StillWindow
from tests.ggge_ai_2.dataset import cases, load_image
from tests.ggge_ai_2.unit.mapparser.scope import scope_of

# An enemy panel with name masks, a tap mark with terrain, and a map with neither.
CASES = ("map20261112-1", "map20261112-5", "rec20261014-672")


@pytest.mark.parametrize("case_id", CASES)
def test_a_record_reads_back_from_its_json_form(case_id: str):
    case = next(case for case in cases() if case.id == case_id)
    reading = OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
    assert reading is not None
    record = Sensed(
        StillWindow(1.5, 2.5, 9), phase=Phase.PLAYER, turn=3, map=map_reading(seen_map(reading))
    )

    data = json.loads(json.dumps(encode_record(record)))

    assert encode_record(decode_record(data)) == data
    back = decode_record(data).map
    assert back is not None and back.covered_cells == reading.covered_cells
    assert back.max_covered_cells == reading.max_covered_cells


def test_every_case_has_covered_cells_to_read_back():
    readings = [
        OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
        for case in cases()
        if case.id in CASES
    ]

    assert all(
        reading is not None and reading.covered_cells and reading.max_covered_cells
        for reading in readings
    )


def test_a_record_of_an_older_run_has_no_covered_cells():
    case = next(case for case in cases() if case.id == CASES[0])
    reading = OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
    assert reading is not None
    record = Sensed(StillWindow(1.5, 2.5, 9), map=map_reading(seen_map(reading)))
    data = encode_record(record)
    del data["covered_cells"], data["max_covered_cells"]

    back = decode_record(data).map

    assert back is not None and back.covered_cells == back.max_covered_cells == frozenset()


def test_each_gesture_has_a_json_form():
    gestures = (None, Tap((1, 2)), Swipe((1, 2), (3, 4), 0.5), Key("BACK"))

    assert [encode_gesture(gesture) for gesture in gestures] == [
        None,
        {"kind": "tap", "point": [1, 2]},
        {"kind": "swipe", "start": [1, 2], "end": [3, 4], "duration": 0.5},
        {"kind": "key", "code": "BACK"},
    ]
