"""Go back into a stage from a screen outside it."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.agent.contract import Step, UnreachableGoal
from ggge_ai_2.agent.trace import traced
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import Belief, screen_history
from ggge_ai_2.planner.find_stage import (
    SEARCH_SCREENS,
    FindFailed,
    FindStagePlanner,
    StageReady,
)
from ggge_ai_2.planner.map_moves import UiAction, Wait
from ggge_ai_2.uisearch.contract import UiPath, UiSearch
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim

log = logging.getLogger(__name__)

WAIT = Step("return_to_stage_wait", None, (), 0.0, ())
PREVIEW = UiScreen.BATTLE_INFO_PREVIEW

# Warning: other buttons can use a skip ticket, a recovery item or a turn. Add a button only
# when it uses nothing.
RETURN_BUTTONS = frozenset(
    {
        "error_300_notify__return_to_title",
        "game_title__start",
        "download_check__download",
        "resume_battle_check__sortie_again",
        "ad_window__close",
        "hall_page__nav_stage",
        "stage_chosen__main_stage",
        "eternal_stage_list__back",
        "training_stage_list__back",
    }
)


def returns(operation: Operation) -> bool:
    return operation.gesture is None or operation.name in RETURN_BUTTONS


@dataclass
class ReturnToStagePlan:
    """Resume the battle when the game offers it. If not, find the stage and start it again."""

    # The screens that open after the start of the stage.
    ARRIVED: ClassVar[frozenset[UiScreen]] = frozenset({PREVIEW, UiScreen.PLAYER_PHASE_OVERVIEW})

    planner: FindStagePlanner
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]
    _sortie_deadline: float | None = field(default=None, init=False)

    def arrived(self, belief: Belief) -> bool:
        return belief.ui is not None and belief.ui.screen in self.ARRIVED

    def still_valid(self, belief: Belief) -> bool:
        return not self.arrived(belief)

    @traced
    def next(self, belief: Belief) -> Step:
        if belief.ui is None:
            return WAIT
        if belief.ui.screen not in SEARCH_SCREENS:
            return self._operation_step(self._route(belief), belief)
        match self.planner.decide(belief):
            case Wait():
                return WAIT
            case UiAction(operation, point, reverse):
                return operation_step(operation, belief, self.uisim, self.screen, point, reverse)
            case StageReady():
                return self._sortie(belief)
            case FindFailed(reason):
                log.error("the stage was not found", extra={"reason": reason})
                raise UnreachableGoal(belief, UiScreen.SORTIE_PREP)

    def _sortie(self, belief: Belief) -> Step:
        still = belief.current_still
        assert still is not None and belief.ui is not None
        if self._sortie_deadline is not None:
            # Each sortie uses AP, so the plan never presses the button a second time.
            if still.since <= self._sortie_deadline:
                return WAIT
            log.error("the sortie did not start")
            raise UnreachableGoal(belief, PREVIEW)
        operation = next(
            operation
            for operation in self.uisim.successors(belief.ui, screen_history(belief))
            if operation.name == UiOperation.SORTIE_PREP_SORTIE
        )
        self._sortie_deadline = still.until + operation.deadline
        return self._operation_step(operation, belief)

    def _route(self, belief: Belief) -> Operation:
        assert belief.ui is not None
        history = screen_history(belief)
        paths = [
            path
            for goal in (PREVIEW, UiScreen.SERIES_LIST)
            if isinstance(
                path := self.search.shortest_moves(belief.ui, history, goal, returns), UiPath
            )
        ]
        if not paths or self._sortie_deadline is not None:
            raise UnreachableGoal(belief, PREVIEW)
        return min(paths, key=lambda path: len(path.moves)).moves[0].operation

    def _operation_step(self, operation: Operation, belief: Belief) -> Step:
        return operation_step(operation, belief, self.uisim, self.screen)
