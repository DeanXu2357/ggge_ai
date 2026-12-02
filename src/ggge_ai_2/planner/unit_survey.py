from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    MechParameters,
    MechPropertyRow,
    ParameterKind,
    PilotParameters,
    ScreenPoint,
    Sensed,
    UnitDetailReading,
    UnitPanel,
)
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.ability_survey import AbilitySurvey, SurveyedAbilities
from ggge_ai_2.planner.combination_survey import CombinationSurvey, SurveyedCombination
from ggge_ai_2.planner.list_scroll import ListDone, Scroll, ScrollUp
from ggge_ai_2.planner.map_moves import (
    ABILITY_TAB,
    COMBINATION_TAB,
    DETAIL_TAB,
    MECH_PROPERTY,
    MENU,
    OVERVIEW,
    SUMMARY,
    WEAPON_INFO,
)
from ggge_ai_2.planner.unit_gaps import (
    Gap,
    Part,
    SurveyedUnit,
    panel_gaps,
    unit_gaps,
    weapon_gaps,
)
from ggge_ai_2.planner.weapon_skill_survey import (
    ListSurvey,
    SurveyedList,
    TapCard,
)
from ggge_ai_2.uisim.contract import UiOperation, UiScreen

log = logging.getLogger(__name__)

MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
RAISED_AND_BONUS = frozenset({ParameterKind.RAISED_TOTAL, ParameterKind.BONUS})


@dataclass(frozen=True)
class WaitIntent:
    pass


@dataclass(frozen=True)
class GoToScreens:
    screens: tuple[UiScreen, ...]


@dataclass(frozen=True)
class PageAction:
    operation: UiOperation
    point: ScreenPoint | None = None
    reverse: bool = False


UnitIntent = WaitIntent | GoToScreens | PageAction


@dataclass
class UnitSurvey:
    """Knowledge and reading intents for one unit across its visits.

    This object holds what the survey has read for the unit and decides what page or
    page-local action is needed next, without performing UI navigation itself.
    """

    # The tabs show a number with a bonus in turn as the total and as the bonus, about 3 s
    # each in recording 20261014 (#515 to #532). A glyph without a template keeps a number
    # unread, so the survey stops waiting after this time. This value is a hypothesis.
    TAB_WAIT: ClassVar[float] = 10.0
    # The time to wait for a whole panel in the command menu. This value is a hypothesis.
    PANEL_WAIT: ClassVar[float] = 3.0
    # The time to wait on the summary page for the blue frame and faction label. This value
    # is a hypothesis.
    SUMMARY_WAIT: ClassVar[float] = 3.0
    # The column of a weapon card tap. The cards span x 790 to 2010 on the test phone.
    CARD_TAP_X: ClassVar[int] = 1400

    anchor: MapCell
    controllable: bool
    # The first whole panel, or the last panel when no panel was whole.
    panel: UnitPanel | None = None
    visited: bool = False
    revisits: int = 0

    _readings: list[Sensed] = field(default_factory=lambda: list[Sensed](), init=False)
    _weapons: ListSurvey = field(default_factory=ListSurvey, init=False)
    _kept_weapons: SurveyedList | None = field(default=None, init=False)
    _abilities: AbilitySurvey = field(default_factory=AbilitySurvey, init=False)
    _kept_abilities: SurveyedAbilities | None = field(default=None, init=False)
    _combination: CombinationSurvey = field(default_factory=CombinationSurvey, init=False)
    _kept_combination: SurveyedCombination | None = field(default=None, init=False)
    _properties: tuple[MechPropertyRow, ...] | None = field(default=None, init=False)
    _kept_properties: tuple[MechPropertyRow, ...] | None = field(default=None, init=False)
    _properties_read: bool = field(default=False, init=False)

    _needs: frozenset[Part] = field(init=False)
    _visit_start: int = field(default=0, init=False)
    _visit_readings: list[Sensed] = field(default_factory=lambda: list[Sensed](), init=False)
    _opened_detail: bool = field(default=False, init=False)
    _menu_since: float | None = field(default=None, init=False)
    _summary_since: float | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self._needs = self._all_parts()

    @property
    def opened_detail(self) -> bool:
        return self._opened_detail

    @property
    def needs_detail(self) -> bool:
        return bool(self._needs - {Part.PANEL})

    def begin_visit(self, start: int) -> None:
        """Prepare a visit that reads only the parts still needed."""
        if self.visited:
            needs = frozenset(gap.part for gap in self.gaps() if gap.can_read_again)
            if Part.WEAPONS in needs:
                self._kept_weapons = self.surveyed_list()
                self._weapons = ListSurvey()
            if Part.ABILITIES in needs:
                self._kept_abilities = self.surveyed_abilities()
                self._abilities = AbilitySurvey()
            if Part.COMBINATION in needs:
                self._kept_combination = self.surveyed_combination()
                self._combination = CombinationSurvey()
            if Part.PROPERTIES in needs:
                self._kept_properties = self.surveyed_properties()
                self._properties = None
                self._properties_read = False
            self._needs = needs
        else:
            self._needs = self._all_parts()
        self._visit_start = start
        self._visit_readings = []
        self._opened_detail = False
        self._menu_since = None
        self._summary_since = None

    def observe(self, sensed: Sensed) -> None:
        if sensed.still.frame_seq <= self._visit_start:
            return
        if sensed.detail is not None:
            self._readings.append(sensed)
            self._visit_readings.append(sensed)
        if sensed.screen is MENU and sensed.map is not None and sensed.map.panel is not None:
            if self.panel is None or not _whole_panel(self.panel):
                self.panel = sensed.map.panel

    def finish_visit(self, left_overview: bool) -> None:
        """Record the outcome of the active visit once back on the overview."""
        completed = self._opened_detail or (not self.needs_detail and left_overview)
        if completed:
            if self.visited:
                self.revisits += 1
            self.visited = True
            self._kept_weapons = self.surveyed_list()
            self._kept_abilities = self.surveyed_abilities()
            self._kept_combination = self.surveyed_combination()
            self._kept_properties = self.surveyed_properties()
            self.log()
        elif self.visited:
            self.revisits += 1

    def needs_revisit(self, max_revisits: int) -> bool:
        return (
            self.visited
            and self.revisits < max_revisits
            and any(gap.can_read_again for gap in self.gaps())
        )

    def gaps(self) -> tuple[Gap, ...]:
        if not self.visited:
            return (Gap(Part.SUMMARY, "unit_detail", "the unit detail did not open", None),)
        reasons = {
            part: failure
            for part, failure in (
                (Part.WEAPONS, self._weapons.failure),
                (Part.ABILITIES, self._abilities.failure),
                (Part.COMBINATION, self._combination.failure),
            )
            if failure is not None
        }
        last_frame = self._readings[-1].still.frame_seq if self._readings else None
        found = unit_gaps(
            SurveyedUnit(
                self.details(),
                self.surveyed_list(),
                self.surveyed_abilities(),
                self.surveyed_combination(),
                self.surveyed_properties(),
                reasons,
                last_frame,
            )
        )
        if self.controllable:
            found += panel_gaps(self.panel, last_frame)
        return found

    def details(self) -> tuple[UnitDetailReading, ...]:
        return tuple(_detail(record) for record in self._readings)

    def surveyed_list(self) -> SurveyedList | None:
        """Return the list of this visit or of an earlier visit, the one with fewer gaps."""
        found = self._weapons.result() if self._weapons.finished else None
        known = self._kept_weapons
        if found is None or known is None:
            return known if found is None else found
        return known if weapon_gaps(known) < weapon_gaps(found) else found

    def surveyed_abilities(self) -> SurveyedAbilities | None:
        found = self._abilities.result() if self._abilities.finished else None
        return self._kept_abilities if found is None else found

    def surveyed_combination(self) -> SurveyedCombination | None:
        found = self._combination.result()
        return self._kept_combination if found is None else found

    def surveyed_properties(self) -> tuple[MechPropertyRow, ...] | None:
        found = self._properties if self._properties_read else None
        return self._kept_properties if found is None else found

    def next_intent(self, screen: UiScreen, since: float, frame_seq: int) -> UnitIntent:
        """Return the next reading intent on the command menu or on a unit detail page."""
        if screen is MENU:
            return self._menu_intent(since)
        self._opened_detail = True
        records = self._visit_readings
        if not records or records[-1].still.frame_seq != frame_seq:
            return WaitIntent()
        latest = _detail(records[-1])
        if screen is MECH_PROPERTY:
            listing = latest.mech_property_list
            if listing is None:
                return WaitIntent()
            self._properties = None if listing.cut else listing.rows
            self._properties_read = True
        if screen is WEAPON_INFO:
            if latest.weapon_info is None:
                return WaitIntent()
            self._weapons.observe_info(latest.weapon_info)
            return GoToScreens((DETAIL_TAB,))
        if screen is DETAIL_TAB and latest.weapon_skill_list is not None:
            self._weapons.observe(latest.weapon_skill_list, frame_seq)
            match self._weapons.next():
                case TapCard(row):
                    return PageAction(
                        UiOperation.UNIT_DETAIL_ACTION_WEAPON_CARD, (self.CARD_TAP_X, row)
                    )
                case Scroll():
                    return PageAction(UiOperation.UNIT_DETAIL_ACTION_SCROLL)
                case ScrollUp():
                    return PageAction(UiOperation.UNIT_DETAIL_ACTION_SCROLL, reverse=True)
                case ListDone():
                    pass
        if screen is ABILITY_TAB and latest.ability_list is not None:
            self._abilities.observe(latest.ability_list, frame_seq)
            action = self._abilities.next()
            if not isinstance(action, ListDone):
                return PageAction(
                    UiOperation.UNIT_DETAIL_ABILITY_SCROLL,
                    reverse=isinstance(action, ScrollUp),
                )
        if screen is COMBINATION_TAB and latest.combination_info is not None:
            self._combination.observe(latest.combination_info, frame_seq)
            action = self._combination.next()
            if not isinstance(action, ListDone):
                return PageAction(
                    UiOperation.UNIT_DETAIL_STATE_SCROLL,
                    reverse=isinstance(action, ScrollUp),
                )
        if screen is SUMMARY and self._summary_since is None:
            self._summary_since = since
        summary_waited = (
            self._summary_since is not None and since - self._summary_since >= self.SUMMARY_WAIT
        )
        summaries = [
            reading
            for record in records
            if (reading := _detail(record)).mech_condition is not None
            and reading.pilot_condition is not None
        ]
        summary_read = self._summary_read(summaries, summary_waited)
        tabs = [
            record
            for record in records
            if (reading := _detail(record)).mech_parameters is not None
            and reading.pilot_parameters is not None
        ]
        tab_read = Part.PARAMETERS not in self._needs or (
            bool(tabs)
            and (
                _tab_complete([_detail(record) for record in tabs])
                or since - tabs[0].still.since >= self.TAB_WAIT
            )
        )
        weapons_read = Part.WEAPONS not in self._needs or self._weapons.finished
        abilities_read = Part.ABILITIES not in self._needs or self._abilities.finished
        combination_read = Part.COMBINATION not in self._needs or self._combination.finished
        properties_read = Part.PROPERTIES not in self._needs or self._properties_read
        slot = next(
            (
                item.mech_property_slot
                for item in reversed(self.details())
                if item.mech_property_slot is not None
            ),
            None,
        )
        if screen is SUMMARY and summary_read and not properties_read and not slot:
            self._properties = () if slot is False else None
            self._properties_read = True
            properties_read = True
        targets = self._needed_screens(
            summary_read=summary_read,
            properties_read=properties_read,
            property_slot=slot,
            weapons_read=weapons_read,
            abilities_read=abilities_read,
            combination_read=combination_read,
            tab_read=tab_read,
        )
        if not targets:
            return GoToScreens((OVERVIEW,))
        if screen in targets:
            return WaitIntent()
        return GoToScreens(targets)

    def log(self) -> None:
        _log_list(self.anchor, self.surveyed_list(), self._weapons.failure)
        _log_abilities(self.anchor, self.surveyed_abilities(), self._abilities.failure)
        _log_combination(self.anchor, self.surveyed_combination(), self._combination.failure)
        _log_properties(self.anchor, self.surveyed_properties())

    def _all_parts(self) -> frozenset[Part]:
        return frozenset(Part) if self.controllable else frozenset(Part) - {Part.PANEL}

    def _menu_intent(self, since: float) -> UnitIntent:
        if Part.PANEL in self._needs:
            if self._menu_since is None:
                self._menu_since = since
            waited = since - self._menu_since >= self.PANEL_WAIT
            if (self.panel is None or not _whole_panel(self.panel)) and not waited:
                return WaitIntent()
        if not self.needs_detail:
            return GoToScreens((OVERVIEW,))
        return GoToScreens(self.detail_targets())

    def detail_targets(self) -> tuple[UiScreen, ...]:
        """Return the detail pages still needed before entering the detail group."""
        slot = next(
            (
                item.mech_property_slot
                for item in reversed(self.details())
                if item.mech_property_slot is not None
            ),
            None,
        )
        return self._needed_screens(
            summary_read=Part.SUMMARY not in self._needs,
            properties_read=Part.PROPERTIES not in self._needs or self._properties_read,
            property_slot=slot,
            weapons_read=Part.WEAPONS not in self._needs or self._weapons.finished,
            abilities_read=Part.ABILITIES not in self._needs or self._abilities.finished,
            combination_read=Part.COMBINATION not in self._needs or self._combination.finished,
            tab_read=Part.PARAMETERS not in self._needs,
        )

    def _needed_screens(
        self,
        *,
        summary_read: bool,
        properties_read: bool,
        property_slot: bool | None,
        weapons_read: bool,
        abilities_read: bool,
        combination_read: bool,
        tab_read: bool,
    ) -> tuple[UiScreen, ...]:
        # Order breaks ties when 'uisearch' finds equal shortest paths: stay on 'SUMMARY'
        # for its leaf 'MECH_PROPERTY', and finish the three-tab clique before returning to
        # 'SUMMARY'.
        targets: list[UiScreen] = []
        if summary_read and not properties_read and property_slot:
            targets.append(MECH_PROPERTY)
        if not weapons_read:
            targets.append(DETAIL_TAB)
        if not abilities_read:
            targets.append(ABILITY_TAB)
        if not combination_read:
            targets.append(COMBINATION_TAB)
        if not tab_read and not any(
            tab in targets for tab in (DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB)
        ):
            targets.extend((DETAIL_TAB, ABILITY_TAB, COMBINATION_TAB))
        if not summary_read or (not properties_read and not property_slot):
            targets.append(SUMMARY)
        return tuple(targets)

    def _summary_read(self, summaries: Sequence[UnitDetailReading], waited: bool) -> bool:
        need_summary = Part.SUMMARY in self._needs
        need_properties = Part.PROPERTIES in self._needs
        if not need_summary and not need_properties:
            return True
        if not need_summary:
            return bool(summaries)
        all_details = self.details()
        has_frame = any(
            page.terrain_adaptability is not None and page.terrain_adaptability.current is not None
            for page in all_details
        )
        has_faction = any(page.faction_label is not None for page in all_details)
        if summaries and has_frame and has_faction:
            return True
        return waited


def _whole_panel(panel: UnitPanel) -> bool:
    mech, pilot = panel.mech, panel.pilot
    values = (
        mech.icon,
        mech.name,
        mech.hp,
        mech.en,
        pilot.icon,
        pilot.name,
        pilot.mp,
        pilot.mp_max,
        pilot.state,
    )
    return all(value is not None for value in values)


def _log_list(anchor: MapCell, surveyed: SurveyedList | None, failure: str | None) -> None:
    if surveyed is None:
        reason = failure or "the visit closed before the list end"
        log.warning("weapon skill list unread", extra={"anchor": anchor, "reason": reason})
        return
    log.info(
        "weapon skill list",
        extra={
            "anchor": anchor,
            "weapons": len(surveyed.weapons),
            "weapon_infos": sum(item.info is not None for item in surveyed.weapons),
            "mech_skills": len(surveyed.mech_skills),
            "pilot_skills": len(surveyed.pilot_skills),
        },
    )


def _log_abilities(
    anchor: MapCell, surveyed: SurveyedAbilities | None, failure: str | None
) -> None:
    if surveyed is None:
        reason = failure or "the visit closed before the list end"
        log.warning("ability list unread", extra={"anchor": anchor, "reason": reason})
        return
    log.info(
        "ability list",
        extra={
            "anchor": anchor,
            "mech_abilities": len(surveyed.mech_abilities),
            "pilot_abilities": len(surveyed.pilot_abilities),
            "optional_parts": len(surveyed.optional_parts),
        },
    )


def _log_combination(
    anchor: MapCell, surveyed: SurveyedCombination | None, failure: str | None
) -> None:
    if surveyed is None:
        reason = failure or "the visit closed before the list end"
        log.warning("combination info unread", extra={"anchor": anchor, "reason": reason})
        return
    log.info(
        "combination info",
        extra={
            "anchor": anchor,
            "modifier_effects": surveyed.modifier_effects.state.value,
            "mech_tags": len(surveyed.mech_tags),
            "pilot_tags": len(surveyed.pilot_tags),
            "mech_series": len(surveyed.mech_series),
            "pilot_series": len(surveyed.pilot_series),
        },
    )


def _log_properties(anchor: MapCell, rows: tuple[MechPropertyRow, ...] | None) -> None:
    if rows is None:
        log.warning("mech property list unread", extra={"anchor": anchor})
        return
    log.info("mech property list", extra={"anchor": anchor, "rows": len(rows)})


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
    assert sensed.detail is not None, "a unit survey keeps only senses with a unit detail reading"
    return sensed.detail
