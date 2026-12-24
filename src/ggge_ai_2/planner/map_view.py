"""Turn the map reading of one sense into a view for 'mapgeom'."""

from __future__ import annotations

from ggge_ai_2.belief.contract import MapReading, NameTemplate, PanelIcon, Sensed, UnitPanel
from ggge_ai_2.mapgeom.contract import (
    CellSeen,
    NameMask,
    PilotState,
    Side,
    TapMark,
    UnitBrief,
    UnitRole,
    View,
    ViewPhase,
    ViewUnit,
)
from ggge_ai_2.uisim.contract import UiScreen

ROLES = {
    PanelIcon.RED: UnitRole.ATTACK,
    PanelIcon.BLUE: UnitRole.ENDURANCE,
    PanelIcon.YELLOW: UnitRole.SUPPORT,
    PanelIcon.GRAY: UnitRole.NO_ROLE,
}


def _map(sensed: Sensed) -> MapReading:
    assert sensed.map is not None, "the survey keeps only senses with a map"
    return sensed.map


def view_of(record: Sensed, stage: str, tap: int | None = None) -> View:
    """Return the view of the record. 'tap' is the number of the tap that put the mark of
    the reading, or None when the mark is not from a numbered tap."""
    reading = _map(record)
    # In run 20261130-191119, the cells of a false large unit that the frame cut (frame 24) put
    # a view of a camera that did not move 14 columns away. So the cells of a cut large unit
    # are no evidence, also when the unit is real.
    cut = {
        (unit.pos[0] + dx, unit.pos[1] + dy)
        for unit in reading.units
        if unit.cropped and unit.size != (1, 1)
        for dx in range(unit.size[0])
        for dy in range(unit.size[1])
    }
    units: list[ViewUnit] = []
    # mapgeom joins whole units only. A cut unit shows whole in a view from another place.
    for unit in (unit for unit in reading.units if not unit.cropped):
        controllable, attackable, panel = unit.controllable, None, None
        # The red circle locks only an enemy, and the command menu opens only for a unit
        # that can act. So the screen shows the control state also when the chevron reader
        # misses it.
        if unit.enemy_selected:
            controllable, attackable, panel = False, True, reading.enemy_panel
        elif unit.selected and reading.panel is not None:
            attackable, panel = False, reading.panel
            if record.screen is UiScreen.SELECT_ACTION_IN_BATTLE:
                controllable = True
        units.append(
            ViewUnit(
                unit.pos,
                unit.size,
                controllable,
                attackable,
                None if panel is None else _brief(panel),
            )
        )
    return View(
        stage=stage,
        turn=record.turn,
        phase=None if record.phase is None else ViewPhase(record.phase.value),
        cells={
            cell: CellSeen.UNREADABLE if cell in cut else CellSeen(seen.value)
            for cell, seen in reading.cells.items()
        },
        borders=frozenset(Side(edge.value) for edge in reading.borders),
        units=tuple(units),
        tap_mark=None
        if tap is None or reading.tap_mark is None
        else TapMark(reading.tap_mark.cell, tap),
    )


def _brief(panel: UnitPanel) -> UnitBrief:
    mech, pilot = panel.mech, panel.pilot
    return UnitBrief(
        mech_role=_role(mech.icon),
        mech_name=_name(mech.name),
        hp=mech.hp,
        en=mech.en,
        pilot_role=_role(pilot.icon),
        pilot_name=_name(pilot.name),
        mp=pilot.mp,
        mp_max=pilot.mp_max,
        state=None if pilot.state is None else PilotState(pilot.state.value),
    )


def _role(icon: PanelIcon | None) -> UnitRole | None:
    return None if icon is None else ROLES[icon]


def _name(template: NameTemplate | None) -> NameMask | None:
    return None if template is None else NameMask(template.mask)
