from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    Belief,
    MechParameters,
    MechPropertyRow,
    ParameterKind,
    PilotParameters,
    Sensed,
    UnitDetailReading,
    screen_history,
)
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.ability_survey import AbilitySurvey, SurveyedAbilities
from ggge_ai_2.planner.combination_survey import CombinationSurvey, SurveyedCombination
from ggge_ai_2.planner.list_scroll import ScrollUp
from ggge_ai_2.planner.map_moves import (
    ABILITY_TAB,
    COMBINATION_TAB,
    DETAIL_TAB,
    MECH_PROPERTY,
    OVERVIEW,
    SUMMARY,
    WEAPON_INFO,
    UiAction,
    Wait,
    in_detail,
    way_back,
)
from ggge_ai_2.planner.unit_gaps import Gap, Part, SurveyedUnit, unit_gaps, weapon_gaps
from ggge_ai_2.planner.weapon_skill_survey import (
    ListDone,
    ListSurvey,
    Scroll,
    SurveyedList,
    TapCard,
)
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim

log = logging.getLogger(__name__)


MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
RAISED_AND_BONUS = frozenset({ParameterKind.RAISED_TOTAL, ParameterKind.BONUS})


@dataclass
class UnitVisit:
    """Read each page of the unit detail of one unit, then go back to the overview."""

    # The tabs show a number with a bonus in turn as the total and as the bonus, about 3 s
    # each in recording 20261014 (#515 to #532). A glyph without a template keeps a number
    # unread, so the planner stops waiting after this time. This value is a hypothesis.
    TAB_WAIT: ClassVar[float] = 10.0
    # The column of a weapon card tap. The cards span x 790 to 2010 on the test phone.
    CARD_TAP_X: ClassVar[int] = 1400

    # The anchor cell of the unit on the finished map.
    anchor: MapCell
    uisim: UiSim
    search: UiSearch
    # The frame number when the long press was chosen. The visit keeps only detail readings
    # of later frames.
    start: int
    # The long press missed when no unit detail page shows by this time.
    deadline: float
    opened: bool = False
    readings: list[Sensed] = field(default_factory=lambda: list[Sensed]())
    survey: ListSurvey = field(default_factory=ListSurvey)
    abilities: AbilitySurvey = field(default_factory=AbilitySurvey)
    combination: CombinationSurvey = field(default_factory=CombinationSurvey)
    # None when the list is unread.
    properties: tuple[MechPropertyRow, ...] | None = None
    properties_read: bool = False
    # The visit reads only these parts. An earlier visit read the other parts.
    needs: frozenset[Part] = frozenset(Part) - {Part.PANEL}
    earlier: UnitVisit | None = None

    def again(self, start: int, deadline: float) -> UnitVisit:
        """Return a visit that reads only the parts with a gap and keeps the other parts."""
        needs = frozenset(gap.part for gap in self.gaps() if gap.can_read_again)
        visit = UnitVisit(
            self.anchor, self.uisim, self.search, start, deadline, needs=needs, earlier=self
        )
        if Part.WEAPONS not in needs:
            visit.survey = self.survey
        if Part.ABILITIES not in needs:
            visit.abilities = self.abilities
        if Part.COMBINATION not in needs:
            visit.combination = self.combination
        if Part.PROPERTIES not in needs:
            visit.properties, visit.properties_read = self.properties, self.properties_read
        return visit

    def gaps(self) -> tuple[Gap, ...]:
        reasons = {
            part: failure
            for part, failure in (
                (Part.WEAPONS, self.survey.failure),
                (Part.ABILITIES, self.abilities.failure),
                (Part.COMBINATION, self.combination.failure),
            )
            if failure is not None
        }
        records = self._records()
        return unit_gaps(
            SurveyedUnit(
                self.details(),
                self.surveyed_list(),
                self.surveyed_abilities(),
                self.surveyed_combination(),
                self.surveyed_properties(),
                reasons,
                records[-1].still.frame_seq if records else None,
            )
        )

    def _records(self) -> list[Sensed]:
        """Return the readings of the earlier visits, then those of this visit."""
        earlier = [] if self.earlier is None else self.earlier._records()
        return [*earlier, *self.readings]

    def details(self) -> tuple[UnitDetailReading, ...]:
        return tuple(_detail(record) for record in self._records())

    def surveyed_list(self) -> SurveyedList | None:
        """Return the list of this visit or of an earlier visit, the one with fewer gaps."""
        found = self.survey.result() if self.survey.finished else None
        known = None if self.earlier is None else self.earlier.surveyed_list()
        if found is None or known is None:
            return known if found is None else found
        return known if weapon_gaps(known) < weapon_gaps(found) else found

    def surveyed_abilities(self) -> SurveyedAbilities | None:
        found = self.abilities.result() if self.abilities.finished else None
        if found is None and self.earlier is not None:
            return self.earlier.surveyed_abilities()
        return found

    def surveyed_combination(self) -> SurveyedCombination | None:
        found = self.combination.result()
        if found is None and self.earlier is not None:
            return self.earlier.surveyed_combination()
        return found

    def surveyed_properties(self) -> tuple[MechPropertyRow, ...] | None:
        found = self.properties if self.properties_read else None
        if found is None and self.earlier is not None:
            return self.earlier.surveyed_properties()
        return found

    def log(self) -> None:
        _log_list(self, self.surveyed_list())
        _log_abilities(self, self.surveyed_abilities())
        _log_combination(self, self.surveyed_combination())
        _log_properties(self, self.surveyed_properties())

    def next(self, belief: Belief) -> UiAction | Wait | Unreachable:
        """Return the next action on a page of the unit detail."""
        assert belief.ui is not None
        still = belief.current_still
        records = self.readings
        if still is None or not records or records[-1].still != still:
            return Wait()
        screen = belief.ui.screen
        latest = _detail(records[-1])
        if screen is MECH_PROPERTY:
            listing = latest.mech_property_list
            if listing is None:
                return Wait()
            self.properties = None if listing.cut else listing.rows
            self.properties_read = True
            return self._move(belief, SUMMARY)
        if screen is WEAPON_INFO:
            if latest.weapon_info is None:
                return Wait()
            self.survey.observe_info(latest.weapon_info)
            return self._move(belief, DETAIL_TAB)
        if screen is DETAIL_TAB and latest.weapon_skill_list is not None:
            self.survey.observe(latest.weapon_skill_list, records[-1].still.frame_seq)
            match self.survey.next():
                case TapCard(row):
                    card = self._operation(belief, UiOperation.UNIT_DETAIL_ACTION_WEAPON_CARD)
                    if card is not None:
                        return UiAction(card, (self.CARD_TAP_X, row))
                case Scroll():
                    scroll = self._operation(belief, UiOperation.UNIT_DETAIL_ACTION_SCROLL)
                    if scroll is not None:
                        return UiAction(scroll)
                case ListDone():
                    pass
        if screen is ABILITY_TAB and latest.ability_list is not None:
            self.abilities.observe(latest.ability_list, records[-1].still.frame_seq)
            action = self.abilities.next()
            if not isinstance(action, ListDone):
                scroll = self._operation(belief, UiOperation.UNIT_DETAIL_ABILITY_SCROLL)
                if scroll is not None:
                    return UiAction(scroll, reverse=isinstance(action, ScrollUp))
        if screen is COMBINATION_TAB and latest.combination_info is not None:
            self.combination.observe(latest.combination_info, records[-1].still.frame_seq)
            action = self.combination.next()
            if not isinstance(action, ListDone):
                scroll = self._operation(belief, UiOperation.UNIT_DETAIL_STATE_SCROLL)
                if scroll is not None:
                    return UiAction(scroll, reverse=isinstance(action, ScrollUp))
        summaries = [
            reading
            for record in records
            if (reading := _detail(record)).mech_condition is not None
            and reading.pilot_condition is not None
        ]
        summary_read = bool(summaries) or not self.needs & {Part.SUMMARY, Part.PROPERTIES}
        tabs = [
            record
            for record in records
            if (reading := _detail(record)).mech_parameters is not None
            and reading.pilot_parameters is not None
        ]
        tab_read = Part.PARAMETERS not in self.needs or (
            bool(tabs)
            and (
                _tab_complete([_detail(record) for record in tabs])
                or still.since - tabs[0].still.since >= self.TAB_WAIT
            )
        )
        weapons_read = tab_read and self.survey.finished
        abilities_read = self.abilities.finished
        if screen is SUMMARY and summary_read and not self.properties_read:
            slot = next(
                (
                    item.mech_property_slot
                    for item in reversed(summaries)
                    if item.mech_property_slot is not None
                ),
                None,
            )
            tap = None
            if slot:
                tap = self._operation(belief, UiOperation.UNIT_DETAIL_SUMMARY_MECH_PROPERTY)
            if tap is not None:
                return UiAction(tap)
            self.properties = () if slot is False else None
            self.properties_read = True
        tabs_read = weapons_read and abilities_read and self.combination.finished
        complete = summary_read and self.properties_read and tabs_read
        if complete:
            match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, way_back):
                case UiMove(operation):
                    return UiAction(operation)
                case Unreachable() | AlreadyAtGoal():
                    return Unreachable(OVERVIEW)
        if not weapons_read:
            tab_goal = DETAIL_TAB
        else:
            tab_goal = COMBINATION_TAB if abilities_read else ABILITY_TAB
        if screen is SUMMARY and summary_read:
            return self._move(belief, tab_goal)
        if screen is not SUMMARY and tabs_read:
            return self._move(belief, SUMMARY)
        if screen is not tab_goal and screen is not SUMMARY:
            return self._move(belief, tab_goal)
        return Wait()

    def _move(self, belief: Belief, goal: UiScreen) -> UiAction | Unreachable:
        assert belief.ui is not None
        match self.search.first_move(belief.ui, screen_history(belief), goal, in_detail):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() | AlreadyAtGoal():
                return Unreachable(goal)

    def _operation(self, belief: Belief, name: UiOperation) -> Operation | None:
        assert belief.ui is not None
        return next(
            (
                operation
                for operation in self.uisim.successors(belief.ui, screen_history(belief))
                if operation.name == name
            ),
            None,
        )


def _log_list(visit: UnitVisit, surveyed: SurveyedList | None) -> None:
    if surveyed is None:
        reason = visit.survey.failure or "the visit closed before the list end"
        log.warning("weapon skill list unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "weapon skill list",
        extra={
            "anchor": visit.anchor,
            "weapons": len(surveyed.weapons),
            "weapon_infos": sum(item.info is not None for item in surveyed.weapons),
            "mech_skills": len(surveyed.mech_skills),
            "pilot_skills": len(surveyed.pilot_skills),
        },
    )


def _log_abilities(visit: UnitVisit, surveyed: SurveyedAbilities | None) -> None:
    if surveyed is None:
        reason = visit.abilities.failure or "the visit closed before the list end"
        log.warning("ability list unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "ability list",
        extra={
            "anchor": visit.anchor,
            "mech_abilities": len(surveyed.mech_abilities),
            "pilot_abilities": len(surveyed.pilot_abilities),
            "optional_parts": len(surveyed.optional_parts),
        },
    )


def _log_combination(visit: UnitVisit, surveyed: SurveyedCombination | None) -> None:
    if surveyed is None:
        reason = visit.combination.failure or "the visit closed before the list end"
        log.warning("combination info unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "combination info",
        extra={
            "anchor": visit.anchor,
            "modifier_effects": surveyed.modifier_effects.state.value,
            "mech_tags": len(surveyed.mech_tags),
            "pilot_tags": len(surveyed.pilot_tags),
            "mech_series": len(surveyed.mech_series),
            "pilot_series": len(surveyed.pilot_series),
        },
    )


def _log_properties(visit: UnitVisit, rows: tuple[MechPropertyRow, ...] | None) -> None:
    if rows is None:
        log.warning("mech property list unread", extra={"anchor": visit.anchor})
        return
    log.info("mech property list", extra={"anchor": visit.anchor, "rows": len(rows)})


def _tab_complete(tabs: Sequence[UnitDetailReading]) -> bool:
    if all(reading.total_power is None for reading in tabs):
        return False
    blocks = (
        ("mech_parameters", MECH_PARAMETERS),
        ("pilot_parameters", PILOT_PARAMETERS),
    )
    for block, names in blocks:
        for name in names:
            kinds = {
                parameter.kind
                for reading in tabs
                if (parameter := getattr(getattr(reading, block), name)) is not None
            }
            if ParameterKind.TOTAL not in kinds and not RAISED_AND_BONUS <= kinds:
                return False
    return True


def _detail(sensed: Sensed) -> UnitDetailReading:
    assert sensed.detail is not None, "a visit keeps only senses with a unit detail reading"
    return sensed.detail
