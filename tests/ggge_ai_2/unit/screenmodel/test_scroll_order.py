"""Where a target lies from the options that show in a scroll area."""

import json
from pathlib import Path

import pytest

from ggge_ai_2.screenmodel.scroll_order import (
    Difficulty,
    Place,
    Series,
    Side,
    Stage,
    place_of_series,
    place_of_stage,
    stands_still,
)

CATALOG = Path(__file__).resolve().parents[4] / "assets/catalog/story/_series_index.json"
NORMAL, HARD = Difficulty.NORMAL, Difficulty.HARD


@pytest.mark.parametrize(
    ("target", "place"),
    [
        (Series.ZETA, Place(Side.LEFT, 2)),
        (Series.SEED_DESTINY, Place(Side.VISIBLE)),
        (Series.ZZ, Place(Side.COVERED)),
        (Series.VICTORY, Place(Side.RIGHT, 13)),
        (Series.G_RECONGUISTA, Place(Side.RIGHT, 14)),
    ],
)
def test_places_a_series_by_the_order_of_the_list(target: Series, place: Place) -> None:
    visible = [Series.WING, Series.SEED_RECOLLECTION, Series.SEED_DESTINY]
    assert place_of_series(target, visible) == place


@pytest.mark.parametrize(
    ("target", "place"),
    [
        (Stage(NORMAL, 3), Place(Side.LEFT, 6)),
        (Stage(NORMAL, 10), Place(Side.VISIBLE)),
        (Stage(HARD, 4), Place(Side.RIGHT, 3)),
    ],
)
def test_places_a_stage_by_its_difficulty_and_number(target: Stage, place: Place) -> None:
    visible = [Stage(NORMAL, 9), Stage(NORMAL, 10), Stage(HARD, 1)]
    assert place_of_stage(target, visible) == place


def test_a_stage_of_the_other_difficulty_has_a_side_but_no_count() -> None:
    assert place_of_stage(Stage(HARD, 1), [Stage(NORMAL, 1)]) == Place(Side.RIGHT)
    assert place_of_stage(Stage(NORMAL, 9), [Stage(HARD, 2)]) == Place(Side.LEFT)


def test_a_series_left_of_the_last_one_has_a_side_when_only_the_last_one_shows() -> None:
    assert place_of_series(Series.UNICORN, [Series.G_RECONGUISTA]) == Place(Side.LEFT, 6)


def test_no_visible_option_gives_no_place() -> None:
    assert place_of_series(Series.X, []) == Place(Side.UNKNOWN)
    assert place_of_stage(Stage(NORMAL, 1), []) == Place(Side.UNKNOWN)


def test_a_stage_keeps_its_value_through_the_content_of_an_element() -> None:
    assert Stage.parse(str(Stage(HARD, 12))) == Stage(HARD, 12)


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
