from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.uisim.contract import Operation, Outcome, ScreenHistory, UiScreen, UiState

Allowed = Callable[[Operation], bool]


@dataclass(frozen=True)
class UiMove:
    operation: Operation
    outcome: Outcome


@dataclass(frozen=True)
class UiPath:
    moves: tuple[UiMove, ...]


@dataclass(frozen=True)
class AlreadyAtGoal:
    goal: UiScreen


@dataclass(frozen=True)
class Unreachable:
    goal: UiScreen


class UiSearch(Protocol):
    def shortest_moves(
        self, state: UiState, history: ScreenHistory, goal: UiScreen, allowed: Allowed
    ) -> UiPath | AlreadyAtGoal | Unreachable: ...

    def first_move(
        self, state: UiState, history: ScreenHistory, goal: UiScreen, allowed: Allowed
    ) -> UiMove | AlreadyAtGoal | Unreachable: ...
