from __future__ import annotations

import copy
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from random import Random

from ggge_ai_2.agent.camera_room import camera_room
from ggge_ai_2.agent.contract import Plan, Step, UnreachableGoal
from ggge_ai_2.agent.generic_plans import (
    AutoOffPlan,
    PassingWaitPlan,
    PowerSaveLockPlan,
    TapToContinuePlan,
)
from ggge_ai_2.agent.map_sync_plan import MapSyncPlan
from ggge_ai_2.agent.return_to_stage_plan import ReturnToStagePlan
from ggge_ai_2.agent.skill_texts import SurveyTexts, unit_data
from ggge_ai_2.agent.stage_survey import sortie_units, stage_data
from ggge_ai_2.agent.stage_terrain import cell_terrain, check_factions
from ggge_ai_2.agent.survey_check import missing_data, tag_spellings
from ggge_ai_2.agent.survey_result import SurveyResult, write_result
from ggge_ai_2.agent.ui_steps import any_operation, notice_button_allowed, notice_operation_step
from ggge_ai_2.belief.contract import Belief, UiSource, screen_history
from ggge_ai_2.belief.decisions import DecisionHistory
from ggge_ai_2.mapgeom.contract import MapGeometry
from ggge_ai_2.planner.find_stage import FindStagePlanner, StageTarget
from ggge_ai_2.planner.map_sync import MapSyncFactory, MapSyncPlanner
from ggge_ai_2.stagedata.contract import StageStore
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.contract import TextReader
from ggge_ai_2.uisim.contract import Operation, UiAutoMode, UiScreen, UiSim

log = logging.getLogger(__name__)

# The text and icon crops of the unit lists, under the run directory.
CROPS = Path("crops")

GREEDY_BUTTONS: Mapping[UiScreen, str] = {
    UiScreen.BATTLE_INFO_PREVIEW: "battle_info_preview__tap_next",
    UiScreen.PLAYER_PHASE_OVERVIEW: "player_phase_overview__unit_card",
    UiScreen.SELECT_ACTION_IN_BATTLE: "select_action_in_battle__select_weapon",
    UiScreen.SELECT_WEAPON_IN_BATTLE: "select_weapon_in_battle__attack",
    UiScreen.BATTLE_PREP_ATTACK: "battle_prep_attack__start_battle",
    UiScreen.BATTLE_PREP_RESPONSE_ATTACK: "battle_prep_response_attack__start_battle",
    UiScreen.NON_PLAYER_PHASE_BATTLE_VIEW: "non_player_phase_battle_view__wait",
    UiScreen.CHALLENGE_BATTLE_CHECK: "challenge_battle_check__challenge",
    UiScreen.BATTLE_MAIN_SETTING: "battle_main_setting__close",
}
FALLBACK_WEAPON_BUTTON = "select_weapon_in_battle__wait"
# The limit stops a run that leaves its stage again and again (user ruling, 2026-12-30).
MAX_RETURNS = 2


class StageEntry(StrEnum):
    AUTO_CHECK = "auto_check"
    SURVEY_CHECK = "survey_check"
    PASSED = "passed"


ENTRY_HOLDS: Mapping[StageEntry, frozenset[UiScreen]] = {
    StageEntry.AUTO_CHECK: frozenset(
        {UiScreen.BATTLE_INFO_PREVIEW, UiScreen.PLAYER_PHASE_OVERVIEW}
    ),
    StageEntry.SURVEY_CHECK: frozenset({UiScreen.PLAYER_PHASE_OVERVIEW}),
    StageEntry.PASSED: frozenset(),
}


# A route from these screens to the end of a battle goes through any series and any stage, so the
# run could play another stage.
OUTSIDE_STAGE = frozenset(
    {
        UiScreen.DAY_CHANGE_NOTIFY,
        UiScreen.LOGIN_PAGE,
        UiScreen.EVENT_LOGIN_PAGE,
        UiScreen.GAME_NEWS_ALL,
        UiScreen.AD_WINDOW,
        UiScreen.ERROR_300_NOTIFY,
        UiScreen.GAME_TITLE,
        UiScreen.DOWNLOAD_CHECK,
        UiScreen.DOWNLOAD_PROGRESS,
        UiScreen.RESUME_BATTLE_CHECK,
        UiScreen.HALL_PAGE,
        UiScreen.STAGE_CHOSEN,
        UiScreen.SERIES_LIST,
        UiScreen.SERIES_STAGE_INFO,
    }
)


@dataclass(frozen=True)
class StageSurvey:
    store: StageStore
    stage: str
    app_version: str
    code_version: str
    # The name of the run directory. The store keeps the data of each run.
    run_id: str
    resurvey: bool
    geometry: MapGeometry
    rng: Random
    # Warning: only for a run that starts on the overview of a stage in progress. The
    # caller checked by hand that AUTO is off and that no unit moved.
    auto_checked: bool = False
    # The reader of the weapon and skill text. None leaves the texts None. Only a
    # 'BackgroundTextReader' reads during the survey; another reader starts after it.
    text_reader: TextReader | None = None
    # The run directory that keeps the text crops. None keeps no crop.
    run_dir: Path | None = None
    map_sync: MapSyncFactory = MapSyncPlanner
    # The run of '--survey-stage': it always surveys, and it reaches its goal when the survey
    # ends, also when the data is incomplete.
    survey_stage: bool = False
    decisions: DecisionHistory | None = None


@dataclass(frozen=True)
class StagePlan:
    goal: UiScreen
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]
    auto_off: AutoOffPlan
    tap_to_continue: TapToContinuePlan
    fallback: bool = False
    power_save: PowerSaveLockPlan = PowerSaveLockPlan()
    passing_wait: PassingWaitPlan = PassingWaitPlan()
    entry: StageEntry = StageEntry.PASSED
    survey: MapSyncPlan | None = None
    to_stage: ReturnToStagePlan | None = None
    returns: int = 0
    # The run belongs to one stage, so the plan must not enter another one.
    one_stage: bool = False

    def still_valid(self, belief: Belief) -> bool:
        if self._generic(belief) is not None:
            return True
        if self.auto_off.awaiting_confirmation(belief):
            return False
        if self.survey is not None:
            return self.survey.still_valid(belief)
        if self.to_stage is not None:
            return self.to_stage.still_valid(belief)
        if belief.ui is None or belief.ui.screen in ENTRY_HOLDS[self.entry]:
            return False
        if self.one_stage and belief.ui.screen in OUTSIDE_STAGE:
            return False
        return self._operation(belief) is not None

    def next(self, belief: Belief) -> Step:
        generic = self._generic(belief)
        if generic is not None:
            return generic.next(belief)
        if self.survey is not None:
            return self.survey.next(belief)
        if self.to_stage is not None:
            return self.to_stage.next(belief)
        operation = self._operation(belief)
        assert operation is not None, "the main loop takes a step only from a valid plan"
        return notice_operation_step(operation, belief, self.uisim, self.screen)

    def _generic(self, belief: Belief) -> Plan | None:
        order: tuple[Plan, ...] = (
            self.power_save,
            self.passing_wait,
            self.tap_to_continue,
            self.auto_off,
        )
        return next((plan for plan in order if plan.still_valid(belief)), None)

    def _operation(self, belief: Belief) -> Operation | None:
        if belief.ui is None or not notice_button_allowed(belief):
            return None
        screen = belief.ui.screen
        if self.fallback and screen is not UiScreen.SELECT_WEAPON_IN_BATTLE:
            return None
        if screen in GREEDY_BUTTONS:
            operations = {
                operation.name: operation
                for operation in self.uisim.successors(belief.ui, screen_history(belief))
            }
            if self.fallback:
                return operations.get(FALLBACK_WEAPON_BUTTON)
            return operations.get(GREEDY_BUTTONS[screen])
        match self.search.first_move(belief.ui, screen_history(belief), self.goal, any_operation):
            case UiMove(operation):
                return operation
            case AlreadyAtGoal():
                return None
            case Unreachable():
                raise UnreachableGoal(belief, self.goal)


@dataclass
class StagePlanController:
    goal: UiScreen
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]
    stage_survey: StageSurvey | None = None
    _survey_ended: bool = field(default=False, init=False)

    def goal_reached(self, belief: Belief) -> bool:
        if self.stage_survey is not None and self.stage_survey.survey_stage:
            return self._survey_ended
        return (
            belief.ui_basis.source is UiSource.SEEN
            and belief.ui is not None
            and belief.ui.screen is self.goal
            and belief.passing is None
        )

    def think(self, belief: Belief, history: Sequence[object]) -> StagePlan | None:
        previous = history[-1] if history and isinstance(history[-1], StagePlan) else None
        if previous is not None and _left_stage(previous, belief):
            return self._return_to_stage(previous, belief)
        if previous is not None and previous.to_stage is not None:
            if not previous.to_stage.arrived(belief):
                return replace(previous, auto_off=previous.auto_off.confirmed(belief))
            # The units and AUTO can differ from the last visit, so nothing of it stays valid.
            previous = replace(
                previous,
                auto_off=AutoOffPlan(self.uisim, self.screen),
                entry=StageEntry.AUTO_CHECK,
                to_stage=None,
            )
        if previous is None and (first := self._start(belief)) is not None:
            return first
        if previous is None:
            auto_off = AutoOffPlan(self.uisim, self.screen)
        else:
            auto_off = previous.auto_off.confirmed(belief)
        # The loop thinks again on a valid plan only after MISMATCH_LIMIT mismatches.
        # So a valid greedy plan on this screen means that '攻擊' did not change the
        # screen: no target is in range.
        fallback = (
            belief.ui is not None
            and belief.ui.screen is UiScreen.SELECT_WEAPON_IN_BATTLE
            and previous is not None
            and not previous.fallback
            and previous.still_valid(belief)
        )
        entry, survey = self._entry(previous, belief)
        if self._survey_ended:
            return None
        # TODO: after CONFIRMED, think keeps the greedy plan. The strategy after AUTO is
        #     not decided.
        plan = StagePlan(
            self.goal,
            self.uisim,
            self.search,
            self.screen,
            auto_off,
            TapToContinuePlan(self.screen),
            fallback,
            entry=entry,
            survey=survey,
            returns=0 if previous is None else previous.returns,
            one_stage=self.stage_survey is not None,
        )
        if plan.still_valid(belief):
            return plan
        return self._return_to_stage(plan, belief) if _left_stage(plan, belief) else None

    def _start(self, belief: Belief) -> StagePlan | None:
        """Return the plan that enters the stage of the run from any screen, or None when the run
        starts in the stage."""
        setup = self.stage_survey
        if setup is None or setup.auto_checked:
            return None
        target = StageTarget.parse(setup.stage)
        if target is None:
            raise ValueError(f"the stage {setup.stage!r} has no place in the lists")
        return self._entering(self._new_plan(), target, fresh=True)

    def _new_plan(self) -> StagePlan:
        return StagePlan(
            self.goal,
            self.uisim,
            self.search,
            self.screen,
            AutoOffPlan(self.uisim, self.screen),
            TapToContinuePlan(self.screen),
        )

    def _entering(self, plan: StagePlan, target: StageTarget, *, fresh: bool) -> StagePlan:
        finder = FindStagePlanner(target, self.uisim)
        return replace(
            plan,
            auto_off=AutoOffPlan(self.uisim, self.screen),
            survey=None,
            to_stage=ReturnToStagePlan(finder, self.uisim, self.search, self.screen, fresh),
        )

    def _return_to_stage(self, previous: StagePlan, belief: Belief) -> StagePlan | None:
        assert self.stage_survey is not None and belief.ui is not None
        stage = self.stage_survey.stage
        details = {"stage": stage, "screen": belief.ui.screen.value, "returns": previous.returns}
        target = StageTarget.parse(stage)
        if target is None or previous.returns >= MAX_RETURNS:
            log.error("the run left the stage and cannot return", extra=details)
            return None
        log.warning("the run left the stage", extra=details)
        plan = replace(previous, returns=previous.returns + 1)
        return self._entering(plan, target, fresh=False)

    def review(self, plan: StagePlan, belief: Belief) -> object:
        return replace(plan, auto_off=copy.copy(plan.auto_off))

    def _entry(
        self, previous: StagePlan | None, belief: Belief
    ) -> tuple[StageEntry, MapSyncPlan | None]:
        setup = self.stage_survey
        if setup is None:
            return StageEntry.PASSED, None
        if previous is None:
            first = StageEntry.SURVEY_CHECK if setup.auto_checked else StageEntry.AUTO_CHECK
            entry, survey = first, None
        else:
            entry, survey = previous.entry, previous.survey
        if survey is not None:
            if not survey.finished():
                return entry, survey
            self._settle(setup, self._surveyed(setup, survey))
            self._survey_ended = setup.survey_stage
            return entry, None
        if belief.ui is None:
            return entry, None
        screen = belief.ui.screen
        # A unit does not move while AUTO is off on the battle info preview. On the map
        # AUTO can move a unit before the plan turns AUTO off.
        if entry is StageEntry.AUTO_CHECK and screen is UiScreen.BATTLE_INFO_PREVIEW:
            if belief.ui.auto is UiAutoMode.MANUAL:
                return StageEntry.SURVEY_CHECK, None
            return entry, None
        if entry is StageEntry.SURVEY_CHECK and screen is UiScreen.PLAYER_PHASE_OVERVIEW:
            stored = setup.store.load(setup.stage, setup.app_version)
            if stored is not None and not (setup.resurvey or setup.survey_stage):
                return StageEntry.PASSED, None
            current = belief.current_still
            start = 0 if current is None else current.frame_seq
            sync = setup.map_sync(
                setup.stage,
                start,
                setup.geometry,
                self.uisim,
                self.search,
                setup.rng,
                camera_room,
                setup.decisions,
            )
            reader = setup.text_reader
            texts = (
                SurveyTexts(reader, setup.run_dir, CROPS)
                if isinstance(reader, BackgroundTextReader)
                else None
            )
            return StageEntry.PASSED, MapSyncPlan(sync, self.uisim, self.screen, texts)
        return entry, None

    def _surveyed(self, setup: StageSurvey, survey: MapSyncPlan) -> SurveyResult:
        judgment = survey.judgment
        assert judgment is not None, "a finished survey has a judgment"
        check_factions(judgment, survey.details)
        terrain = cell_terrain(judgment, survey.terrain_boxes, survey.unit_terrain)
        log.info(
            "terrain survey",
            extra={
                "cells": len(judgment.cells),
                "read": len(terrain),
                "unread": [
                    [*cell, reason] for cell, reason in sorted(survey.terrain_unread.items())
                ],
            },
        )
        units = unit_data(survey.planner, setup.text_reader, setup.run_dir, CROPS)
        data = stage_data(
            judgment, setup.stage, setup.app_version, setup.code_version, units, terrain
        )
        data = replace(data, run_id=setup.run_id, surveyed_at=datetime.now(UTC))
        sortie = sortie_units(judgment, units, survey.panels)
        details = {unit.pos: unit.detail for unit in data.units}
        return SurveyResult(
            stage=data,
            sortie=sortie,
            missing=missing_data(
                details,
                sortie,
                survey.gaps,
                data.terrain,
                data.columns,
                data.rows,
                survey.terrain_unread,
            ),
            tag_spellings=tag_spellings([*details.values(), *(unit.detail for unit in sortie)]),
        )

    def _settle(self, setup: StageSurvey, result: SurveyResult) -> None:
        # The file comes first, so that a failure of the store does not lose the survey.
        path = None if setup.run_dir is None else write_result(result, setup.run_dir)
        log.info(
            "survey result",
            extra={
                "path": None if path is None else str(path),
                "complete": result.complete,
                "units": len(result.stage.units),
                "sortie": len(result.sortie),
                "missing": len(result.missing),
                "tag_spellings": result.tag_spellings,
            },
        )
        if not result.complete:
            log.error(
                "survey data incomplete",
                extra={
                    "stage": setup.stage,
                    "missing": [asdict(missing) for missing in result.missing],
                },
            )
            return
        setup.store.save(result.stage)
        log.info("stage data saved", extra={"stage": setup.stage, "run_id": setup.run_id})


def _left_stage(plan: StagePlan, belief: Belief) -> bool:
    if plan.to_stage is not None:
        return False
    survey = plan.survey
    if survey is None:
        return plan.one_stage and belief.ui is not None and belief.ui.screen in OUTSIDE_STAGE
    return not survey.finished() and not survey.still_valid(belief)
