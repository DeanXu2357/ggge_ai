from ggge_ai_2.stagedata.contract import ChipKind, StageChip
from ggge_ai_2.stagedata.store import (
    _chips,  # pyright: ignore[reportPrivateUsage]
)

TAG = {"kind": "TAG", "label": "TAG", "text": "主角"}
SERIES = {"kind": "SERIES", "label": "SERIES", "text": "機動戰士Gundam GQuuuuuuX"}


def test_an_entry_loads_each_chip() -> None:
    assert _chips({"chips": [TAG, SERIES], "lines": None}) == (
        StageChip(ChipKind.TAG, "TAG", "主角"),
        StageChip(ChipKind.SERIES, "SERIES", "機動戰士Gundam GQuuuuuuX"),
    )


def test_an_entry_from_before_two_chips_loads_its_one_chip() -> None:
    assert _chips({"chip": TAG, "lines": None}) == (StageChip(ChipKind.TAG, "TAG", "主角"),)
    assert _chips({"chip": None, "lines": None}) == ()
