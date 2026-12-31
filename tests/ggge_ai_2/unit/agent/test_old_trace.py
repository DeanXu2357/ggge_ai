from __future__ import annotations

import pytest

from ggge_ai_2.agent.old_trace import upgrade_belief, upgrade_record
from ggge_ai_2.agent.trace_json import decode_record, decode_seen, encode_record
from ggge_ai_2.belief.contract import MapReading, Sensed
from ggge_ai_2.stream.contract import StillWindow

RECORD = Sensed(
    StillWindow(1.0, 2.0, 7),
    map=MapReading(
        {},
        frozenset(),
        (),
        {},
        {},
        None,
        None,
        covered_cells=frozenset({(-1, 0)}),
        max_covered_cells=frozenset({(-1, 0), (2, 0)}),
    ),
)


def test_a_record_of_the_present_form_stays_the_same() -> None:
    data = encode_record(RECORD)

    assert upgrade_record(data) == data


def test_a_record_without_covered_cells_gets_none() -> None:
    data = encode_record(RECORD)
    del data["covered_cells"], data["max_covered_cells"]

    record = decode_record(upgrade_record(data))

    assert record.map is not None
    assert record.map.covered_cells == record.map.max_covered_cells == frozenset()


def test_a_belief_without_the_seen_screens_gets_none() -> None:
    assert decode_seen(upgrade_belief({"screen": None})) == ()


@pytest.mark.parametrize("field", ["covered_cells", "max_covered_cells"])
def test_the_present_form_needs_each_field(field: str) -> None:
    data = encode_record(RECORD)
    del data[field]

    with pytest.raises(KeyError, match=field):
        decode_record(data)
