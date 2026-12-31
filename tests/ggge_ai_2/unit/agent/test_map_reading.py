import numpy as np

from ggge_ai_2.agent.map_reading import map_reading
from ggge_ai_2.belief import contract as belief
from ggge_ai_2.interpreter.seen_map import seen_map
from ggge_ai_2.mapparser import contract as parsed


def test_a_map_reading_comes_back_whole_from_the_map_of_the_interpreter() -> None:
    reading = parsed.MapReading(
        cells={(0, 0): parsed.CellReading.OCCUPIED, (1, 0): parsed.CellReading.UNREADABLE},
        borders=frozenset({parsed.Edge.TOP, parsed.Edge.LEFT}),
        units=(parsed.UnitReading((0, 0), (2, 1), None, True, False, cropped=True),),
        markers={(1, 0): frozenset({parsed.Marker.MOVE_RANGE, parsed.Marker.THREAT})},
        places={
            (0, 0): parsed.CellPlace((700, 400), ((660, 370), (742, 370), (746, 432), (655, 432)))
        },
        panel=parsed.UnitPanel(
            parsed.MechPanel(parsed.PanelIcon.BLUE, None, 20000, 20, None, -5, None),
            parsed.PilotPanel(parsed.PanelIcon.BLUE, None, 3, 12, parsed.PilotState.SUPER_STRIKE, None, 2),
        ),
        enemy_panel=parsed.UnitPanel(
            parsed.MechPanel(parsed.PanelIcon.RED, None, 9000, 30, -1500, None, "KILL"),
            parsed.PilotPanel(parsed.PanelIcon.RED, None, 0, 10, parsed.PilotState.NORMAL, 300, None),
        ),
        camera=parsed.CameraView((1.75, 4.61), (9.6, 4.7)),
        tap_mark=parsed.TapMarkReading((1, 0), (parsed.Terrain.GROUND, parsed.Terrain.UNDERWATER)),
        covered_cells=frozenset({(-1, 0), (2, 0)}),
        max_covered_cells=frozenset({(-1, 0), (0, 0), (2, 0)}),
    )
    expected = belief.MapReading(
        cells={(0, 0): belief.CellReading.OCCUPIED, (1, 0): belief.CellReading.UNREADABLE},
        borders=frozenset({belief.Edge.TOP, belief.Edge.LEFT}),
        units=(belief.UnitReading((0, 0), (2, 1), None, True, False, cropped=True),),
        markers={(1, 0): frozenset({belief.Marker.MOVE_RANGE, belief.Marker.THREAT})},
        places={
            (0, 0): belief.CellPlace((700, 400), ((660, 370), (742, 370), (746, 432), (655, 432)))
        },
        panel=belief.UnitPanel(
            belief.MechPanel(belief.PanelIcon.BLUE, None, 20000, 20, None, -5, None),
            belief.PilotPanel(belief.PanelIcon.BLUE, None, 3, 12, belief.PilotState.SUPER_STRIKE, None, 2),
        ),
        enemy_panel=belief.UnitPanel(
            belief.MechPanel(belief.PanelIcon.RED, None, 9000, 30, -1500, None, "KILL"),
            belief.PilotPanel(belief.PanelIcon.RED, None, 0, 10, belief.PilotState.NORMAL, 300, None),
        ),
        camera=belief.CameraView((1.75, 4.61), (9.6, 4.7)),
        tap_mark=belief.TapMarkReading((1, 0), (belief.Terrain.GROUND, belief.Terrain.UNDERWATER)),
        covered_cells=frozenset({(-1, 0), (2, 0)}),
        max_covered_cells=frozenset({(-1, 0), (0, 0), (2, 0)}),
    )

    assert map_reading(seen_map(reading)) == expected


def test_the_masks_of_the_names_come_back_unchanged() -> None:
    mech_name, pilot_name = np.ones((14, 60), np.uint8), np.zeros((14, 40), np.uint8)
    panel = parsed.UnitPanel(
        parsed.MechPanel(None, parsed.NameTemplate(mech_name), None, None, None, None, None),
        parsed.PilotPanel(None, parsed.NameTemplate(pilot_name), None, None, None, None, None),
    )

    camera = parsed.CameraView((0.0, 0.0), (9.0, 4.0))
    reading = parsed.MapReading({}, frozenset(), (), {}, {}, panel, None, camera)

    back = map_reading(seen_map(reading)).panel

    assert back is not None and back.mech.name is not None and back.pilot.name is not None
    assert back.mech.name.mask is mech_name
    assert back.pilot.name.mask is pilot_name
