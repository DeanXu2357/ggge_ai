from __future__ import annotations

import pytest

from ggge_ai_2.planner.find_stage import (
    FindFailed,
    FindStagePlanner,
    StageReady,
    StageTarget,
)
from ggge_ai_2.planner.map_moves import UiAction
from ggge_ai_2.screenmodel.scroll_order import Difficulty, Series, Stage
from ggge_ai_2.uisim.contract import UiScreen
from tests.ggge_ai_2.fakes.stage_lists import TILE, UISIM, StageLists

NORMAL, HARD = Difficulty.NORMAL, Difficulty.HARD


def search(
    game: StageLists, series: Series, stage: Stage, limit: int = 400
) -> StageReady | FindFailed:
    planner = FindStagePlanner(StageTarget(series, stage), UISIM)
    for _ in range(limit):
        match planner.decide(game.sense()):
            case UiAction() as action:
                game.act(action)
            case StageReady() | FindFailed() as end:
                return end
            case _:
                pass
    raise AssertionError(f"no end after {limit} senses: {game.log[-12:]}")


@pytest.mark.parametrize("series", Series)
@pytest.mark.parametrize("offset", [0, 1700, 3960])
@pytest.mark.parametrize("fling", [0, 250])
def test_opens_each_series_from_each_place_of_the_list(
    series: Series, offset: int, fling: int
) -> None:
    game = StageLists(offset=offset, fling=fling)

    assert search(game, series, Stage(HARD, 3)) == StageReady()
    assert game.series is series


def test_swipes_back_when_only_the_last_series_shows() -> None:
    game = StageLists(offset=(len(Series) - 1) * TILE)
    assert [option.name for option in game.options()] == [Series.G_RECONGUISTA]
    planner = FindStagePlanner(StageTarget(Series.UNICORN, Stage(HARD, 1)), UISIM)

    action = planner.decide(game.sense())

    assert isinstance(action, UiAction)
    assert (action.operation.name, action.reverse) == ("series_list__series_strip", True)


@pytest.mark.parametrize("stage", [Stage(NORMAL, 1), Stage(NORMAL, 9), Stage(HARD, 1)])
def test_selects_the_stage_before_the_sortie_preparation(stage: Stage) -> None:
    game = StageLists()

    assert search(game, Series.GUNDAM, stage) == StageReady()
    assert game.selected == stage
    assert game.log[-1] == "sortie_prepare"


def test_an_open_stage_list_of_an_unknown_series_is_left_first() -> None:
    game = StageLists(screen=UiScreen.STORY_STAGE_LIST)

    assert search(game, Series.ZETA, Stage(HARD, 3)) == StageReady()
    assert game.log[0] == "back"
    assert game.series is Series.ZETA


def test_an_open_sortie_preparation_of_an_unknown_stage_is_left_first() -> None:
    game = StageLists(screen=UiScreen.SORTIE_PREP)
    planner = FindStagePlanner(StageTarget(Series.ZETA, Stage(HARD, 3)), UISIM)

    action = planner.decide(game.sense())

    assert isinstance(action, UiAction)
    assert action.operation.name == "sortie_prep__back"


def test_a_locked_stage_stops_the_search() -> None:
    game = StageLists(selected=Stage(NORMAL, 1), locked=frozenset({Stage(HARD, 2)}))

    end = search(game, Series.GUNDAM, Stage(HARD, 2))

    assert end == FindFailed("the stage hard_2 is locked")
    assert "sortie_prepare" not in game.log


def test_a_locked_series_stops_the_search_without_a_press() -> None:
    game = StageLists(locked_series=frozenset({Series.WING}))

    assert search(game, Series.WING, Stage(NORMAL, 1)) == FindFailed("the series wing is locked")
    assert game.log[-1] == "series"


def test_a_stage_that_does_not_exist_stops_at_the_end_of_the_list() -> None:
    end = search(StageLists(), Series.GUNDAM, Stage(HARD, 9))

    assert isinstance(end, FindFailed)
    assert "not in the list" in end.reason


def test_a_tap_that_does_nothing_stops_the_search() -> None:
    game = StageLists(dead_taps=True)

    assert isinstance(search(game, Series.GUNDAM, Stage(HARD, 3)), FindFailed)
    assert game.log.count("series") == FindStagePlanner.MAX_TAPS


@pytest.mark.parametrize(
    ("stage_id", "target"),
    [
        ("story-1-1-hard", StageTarget(Series.GUNDAM, Stage(HARD, 1))),
        ("story-20-12-normal", StageTarget(Series.VICTORY, Stage(NORMAL, 12))),
        ("story-21-1-hard", StageTarget(Series.G_RECONGUISTA, Stage(HARD, 1))),
        ("story-22-1-hard", None),
        ("story-0-1-hard", None),
        ("event-1-1-hard", None),
        ("story-1-1-extra", None),
    ],
)
def test_reads_the_target_from_the_stage_id(stage_id: str, target: StageTarget | None) -> None:
    assert StageTarget.parse(stage_id) == target
