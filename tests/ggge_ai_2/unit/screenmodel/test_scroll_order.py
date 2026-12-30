"""Where a target lies from the options that show in a scroll area."""

import json
from pathlib import Path

import pytest

from ggge_ai_2.screenmodel.scroll_order import (
    Place,
    Series,
    Side,
    place_of_series,
    stands_still,
)

CATALOG = Path(__file__).resolve().parents[4] / "assets/catalog/story/_series_index.json"


@pytest.mark.parametrize(
    ("target", "place"),
    [
        (Series.ZETA, Place(Side.LEFT, 2)),
        (Series.SEED_DESTINY, Place(Side.VISIBLE)),
        (Series.ZZ, Place(Side.COVERED)),
        (Series.VICTORY, Place(Side.RIGHT, 13)),
    ],
)
def test_places_a_series_by_the_order_of_the_list(target: Series, place: Place) -> None:
    visible = [Series.WING, Series.SEED_RECOLLECTION, Series.SEED_DESTINY]
    assert place_of_series(target, visible) == place


def test_no_visible_option_gives_no_place() -> None:
    assert place_of_series(Series.X, []) == Place(Side.UNKNOWN)


def test_the_strip_stands_still_only_when_each_option_keeps_its_place() -> None:
    before = {"normal_9": (24, 634, 274, 922), "normal_10": (213, 574, 463, 862)}
    moved = {"normal_9": (4, 634, 254, 922), "normal_10": (193, 574, 443, 862)}

    assert stands_still(before, dict(before))
    assert not stands_still(before, moved)
    assert not stands_still(before, {"normal_9": before["normal_9"]})
    assert not stands_still({}, {})


def test_the_catalog_lists_as_many_series_as_the_order() -> None:
    order = json.loads(CATALOG.read_text(encoding="utf-8"))["order"]
    assert [entry["index"] for entry in order] == list(range(1, len(Series) + 1))
