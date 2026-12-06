from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiPath, Unreachable
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    ScreenHistory,
    UiAutoMode,
    UiScreen,
    UiState,
    UiTap,
)

CHOSEN = UiScreen.STAGE_CHOSEN
LIST = UiScreen.STORY_STAGE_LIST
SKIP = UiScreen.SKIP_STAGE_OVERLAY
PREP = UiScreen.SORTIE_PREP


@dataclass
class MockUiSim:
    operations: Mapping[UiState, tuple[Operation, ...]]
    asked: list[tuple[UiState, ScreenHistory]] = field(default_factory=list)

    def successors(self, state: UiState, history: ScreenHistory) -> tuple[Operation, ...]:
        self.asked.append((state, history))
        return self.operations.get(state, ())

    def danger_band(self, state: UiState) -> DangerBand:
        return DangerBand()


def _operation(name: str, before: UiState, *afters: UiState) -> Operation:
    outcomes = tuple(Outcome(after.screen.value, after) for after in afters)
    return Operation(name, before, UiTap((0.5, 0.5)), outcomes, 2.0, 1.0)


def _every(operation: Operation) -> bool:
    return True


TO_SKIP = _operation("skip", UiState(LIST), UiState(SKIP))
SKIP_TO_PREP = _operation("prep", UiState(SKIP), UiState(PREP))
DIRECT = _operation("direct", UiState(LIST), UiState(CHOSEN), UiState(PREP))


def _two_ways() -> MockUiSim:
    return MockUiSim({UiState(LIST): (TO_SKIP, DIRECT), UiState(SKIP): (SKIP_TO_PREP,)})


def test_shortest_moves_takes_the_outcome_that_reaches_the_goal_in_fewest_moves() -> None:
    path = BfsUiSearch(_two_ways()).shortest_moves(UiState(LIST), (), PREP, _every)

    assert path == UiPath((UiMove(DIRECT, DIRECT.outcomes[1]),))


def test_shortest_moves_leaves_out_the_operations_that_are_not_allowed() -> None:
    search = BfsUiSearch(_two_ways())

    path = search.shortest_moves(UiState(LIST), (), PREP, lambda op: op is not DIRECT)

    assert path == UiPath(
        (UiMove(TO_SKIP, TO_SKIP.outcomes[0]), UiMove(SKIP_TO_PREP, SKIP_TO_PREP.outcomes[0]))
    )


def test_first_move_is_the_first_move_of_the_shortest_moves() -> None:
    search = BfsUiSearch(_two_ways())

    move = search.first_move(UiState(LIST), (), PREP, lambda op: op is not DIRECT)

    assert move == UiMove(TO_SKIP, TO_SKIP.outcomes[0])


def test_a_state_on_the_goal_screen_is_already_at_the_goal() -> None:
    search = BfsUiSearch(_two_ways())

    assert search.shortest_moves(UiState(PREP), (), PREP, _every) == AlreadyAtGoal(PREP)
    assert search.first_move(UiState(PREP), (), PREP, _every) == AlreadyAtGoal(PREP)


def test_a_goal_without_a_path_is_unreachable() -> None:
    search = BfsUiSearch(_two_ways())

    assert search.shortest_moves(UiState(SKIP), (), CHOSEN, _every) == Unreachable(CHOSEN)
    assert search.first_move(UiState(SKIP), (), CHOSEN, _every) == Unreachable(CHOSEN)


def test_each_state_on_a_path_gets_the_screens_seen_before_it() -> None:
    semi = UiState(LIST, UiAutoMode.SEMI)
    toggle = _operation("toggle", UiState(LIST, UiAutoMode.FULL), semi)
    uisim = MockUiSim(
        {
            UiState(LIST, UiAutoMode.FULL): (toggle,),
            semi: (_operation("skip", semi, UiState(SKIP)),),
            UiState(SKIP): (SKIP_TO_PREP,),
        }
    )

    BfsUiSearch(uisim).shortest_moves(UiState(LIST, UiAutoMode.FULL), (CHOSEN,), PREP, _every)

    assert uisim.asked == [
        (UiState(LIST, UiAutoMode.FULL), (CHOSEN,)),
        (semi, (CHOSEN,)),
        (UiState(SKIP), (CHOSEN, LIST)),
    ]
