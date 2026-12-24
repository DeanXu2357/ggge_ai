from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ggge_ai_2.uisearch.contract import Allowed, AlreadyAtGoal, UiMove, UiPath, Unreachable
from ggge_ai_2.uisim.contract import ScreenHistory, UiScreen, UiSim, UiState


@dataclass(frozen=True)
class BfsUiSearch:
    uisim: UiSim

    def shortest_moves(
        self, state: UiState, history: ScreenHistory, goal: UiScreen, allowed: Allowed
    ) -> UiPath | AlreadyAtGoal | Unreachable:
        if state.screen is goal:
            return AlreadyAtGoal(goal)
        paths: dict[UiState, tuple[UiMove, ...]] = {state: ()}
        frontier = deque([(state, history)])
        while frontier:
            current, past = frontier.popleft()
            for operation in self.uisim.successors(current, past):
                if not allowed(operation):
                    continue
                for outcome in operation.outcomes:
                    then = outcome.then
                    if then in paths:
                        continue
                    path = (*paths[current], UiMove(operation, outcome))
                    if then.screen is goal:
                        return UiPath(path)
                    paths[then] = path
                    moved = then.screen is not current.screen
                    frontier.append((then, (*past, current.screen) if moved else past))
        return Unreachable(goal)

    def first_move(
        self, state: UiState, history: ScreenHistory, goal: UiScreen, allowed: Allowed
    ) -> UiMove | AlreadyAtGoal | Unreachable:
        match self.shortest_moves(state, history, goal, allowed):
            case UiPath(moves):
                return moves[0]
            case AlreadyAtGoal() | Unreachable() as failure:
                return failure
