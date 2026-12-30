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
from ggge_ai_2.planner.map_moves import UiAction, Wait, way_back
from ggge_ai_2.uisearch.contract import UiPath, UiSearch
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim

log = logging.getLogger(__name__)

WAIT = Step("return_to_stage_wait", None, (), 0.0, ())
PREVIEW = UiScreen.BATTLE_INFO_PREVIEW
RESUME = "resume_battle_check__sortie_again"
DOWNLOAD = "download_check__download"
SORTIE_WITH_VACANCY = "unit_vacancy_check__sortie"

# Warning: other buttons can use a skip ticket, a recovery item or a turn. Add a button only
# when it uses nothing.
RETURN_BUTTONS = frozenset(
    {
        "error_300_notify__return_to_title",
        "game_title__start",
        DOWNLOAD,
        "ad_window__close",
        "unit_vacancy_check__cancel",
        "hall_page__nav_stage",
        "stage_chosen__main_stage",
        "eternal_stage_list__back",
        "training_stage_list__back",
    }
)


# The way out of the battle that is open at the start of a run. The run gives it up, also when it
# is the battle of the target stage (user ruling, 2026-12-30). This costs no AP.
LEAVE_BUTTONS = frozenset(
    {
        "player_phase_overview__battle_menu",
        "battle_info_preview__tap_next",
        "battle_main_setting__give_up",
        "give_up_battle_check__give_up",
        "resume_battle_check__leave",
        "battle_score_result__next",
        "exp_reward_result__next",
        "drop_reward_result__select_stage",
    }
)


@dataclass
class ReturnToStagePlan:
    """Find the stage and start it.

    With 'fresh', give up a battle that is open. Without it, resume the battle when the game
    offers it, because the battle is the one that the run was in.
    """

    # The screens that open after the start of the stage.
    ARRIVED: ClassVar[frozenset[UiScreen]] = frozenset({PREVIEW, UiScreen.PLAYER_PHASE_OVERVIEW})

    planner: FindStagePlanner
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]
    fresh: bool = False
    _started: bool = field(default=False, init=False)
    _sortie_deadline: float | None = field(default=None, init=False)
    _pressed: tuple[UiScreen, str] | None = field(default=None, init=False)
    _wait_until: float = field(default=0.0, init=False)

    def arrived(self, belief: Belief) -> bool:
        return self._started and belief.ui is not None and belief.ui.screen in self.ARRIVED

    def still_valid(self, belief: Belief) -> bool:
        return not self.arrived(belief)

    @traced
    def next(self, belief: Belief) -> Step:
        if belief.ui is None or belief.ui.screen is UiScreen.DOWNLOAD_PROGRESS:
            return WAIT
        if belief.ui.screen not in SEARCH_SCREENS:
            return self._leave(belief)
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

    def _leave(self, belief: Belief) -> Step:
        still = belief.current_still
        assert still is not None and belief.ui is not None
        operation = self._route(belief)
        # A second tap can hit a button of the next screen.
        if self._pressed == (belief.ui.screen, operation.name) and still.since <= self._wait_until:
            return WAIT
        self._started = self._started or operation.name == RESUME
        self._pressed = (belief.ui.screen, operation.name)
        self._wait_until = still.until + operation.deadline
        if self._sortie_deadline is not None:
            self._sortie_deadline = self._wait_until
        return self._operation_step(operation, belief)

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
        self._started = True
        return self._operation_step(operation, belief)

    def _route(self, belief: Belief) -> Operation:
        assert belief.ui is not None
        history = screen_history(belief)
        if self._sortie_deadline is not None:
            for operation in self.uisim.successors(belief.ui, history):
                if operation.name in (SORTIE_WITH_VACANCY, DOWNLOAD):
                    return operation
            raise UnreachableGoal(belief, PREVIEW)
        paths = [
            path
            for goal in self._goals()
            if isinstance(
                path := self.search.shortest_moves(belief.ui, history, goal, self._allowed), UiPath
            )
        ]
        if not paths:
            raise UnreachableGoal(belief, PREVIEW)
        return min(paths, key=lambda path: len(path.moves)).moves[0].operation

    def _goals(self) -> tuple[UiScreen, ...]:
        if self.fresh:
            return UiScreen.SERIES_LIST, UiScreen.STORY_STAGE_LIST
        return UiScreen.SERIES_LIST, PREVIEW

    def _allowed(self, operation: Operation) -> bool:
        if operation.gesture is None or operation.name in RETURN_BUTTONS:
            return True
        if self.fresh:
            return operation.name in LEAVE_BUTTONS or way_back(operation)
        return operation.name == RESUME

    def _operation_step(self, operation: Operation, belief: Belief) -> Step:
        return operation_step(operation, belief, self.uisim, self.screen)
