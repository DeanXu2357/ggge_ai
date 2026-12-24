"""The swipe on the screen that moves the camera of the map."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from ggge_ai_2.actuator.contract import Swipe
from ggge_ai_2.belief.contract import CellReading, MapReading, ScreenPoint


@dataclass(frozen=True)
class Area:
    left: int
    top: int
    right: int
    bottom: int


# These values are hypotheses. They apply only to the test phone R5CRC37JBYJ
# (2340x1080). The cell size comes from frame rec20261014-639.
CELL_PIXELS = 125
# A drag shorter than half a cell cannot reliably pan the map after clamping.
MIN_SWIPE_PIXELS = CELL_PIXELS // 2
SWIPE_CENTRE = (1170, 450)
SWIPE_AREA = Area(150, 150, 2190, 720)
# A slow start of a 1.0 s drag on a unit counted as a long press and opened the unit
# detail (run 20261115-235349). A shorter drag lowers the chance.
SWIPE_DURATION = 0.5


def camera_swipe(latest: MapReading, move: tuple[float, float]) -> Swipe | None:
    """Return the swipe that moves the camera by 'move' cells, or None when no swipe is safe."""
    # The finger drags the map, so the map moves against the camera.
    return swipe_map(latest, (round(-move[0] * CELL_PIXELS), round(-move[1] * CELL_PIXELS)))


def swipe_map(latest: MapReading, drag: tuple[int, int]) -> Swipe | None:
    if drag == (0, 0):
        return None
    area = SWIPE_AREA
    # A swipe that starts on a unit opens the unit detail as a long press
    # (run 20261115-235349), so the swipe starts on an empty cell inside the safe area.
    starts = [
        place.center
        for cell, place in latest.places.items()
        if latest.cells.get(cell) is CellReading.EMPTY
        and area.left <= place.center[0] <= area.right
        and area.top <= place.center[1] <= area.bottom
    ]
    if not starts:
        if _point_in_non_empty(latest, SWIPE_CENTRE):
            return None
        starts = [SWIPE_CENTRE]
    centre_x, centre_y = SWIPE_CENTRE

    def rank(start: ScreenPoint) -> tuple[float, float]:
        scale, end = _fit_swipe(start, drag, area)
        mid_x = (start[0] + end[0]) / 2
        mid_y = (start[1] + end[1]) / 2
        return (-scale, (mid_x - centre_x) ** 2 + (mid_y - centre_y) ** 2)

    start = min(starts, key=rank)
    _, end = _fit_swipe(start, drag, area)
    if not _matches_intent(start, end, drag):
        return None
    return Swipe(start, end, SWIPE_DURATION)


def _fit_swipe(start: ScreenPoint, drag: tuple[int, int], area: Area) -> tuple[float, ScreenPoint]:
    """Scale 'drag' uniformly so the swipe stays inside 'area' without skewing its direction."""
    sx, sy = start
    dx, dy = drag
    scale = 1.0
    if dx > 0:
        scale = min(scale, (area.right - sx) / dx)
    elif dx < 0:
        scale = min(scale, (area.left - sx) / dx)
    if dy > 0:
        scale = min(scale, (area.bottom - sy) / dy)
    elif dy < 0:
        scale = min(scale, (area.top - sy) / dy)
    scale = max(0.0, scale)
    end = (
        min(max(round(sx + scale * dx), area.left), area.right),
        min(max(round(sy + scale * dy), area.top), area.bottom),
    )
    return scale, end


def _matches_intent(start: ScreenPoint, end: ScreenPoint, drag: tuple[int, int]) -> bool:
    dx, dy = drag
    desired = hypot(dx, dy)
    if desired == 0.0:
        return False
    ax, ay = end[0] - start[0], end[1] - start[1]
    actual = hypot(ax, ay)
    if actual < min(desired, MIN_SWIPE_PIXELS):
        return False
    return ax * dx + ay * dy > 0


def _point_in_non_empty(latest: MapReading, point: ScreenPoint) -> bool:
    px, py = point
    for cell, place in latest.places.items():
        if latest.cells.get(cell) is CellReading.EMPTY:
            continue
        xs = [corner[0] for corner in place.corners]
        ys = [corner[1] for corner in place.corners]
        if min(xs) <= px <= max(xs) and min(ys) <= py <= max(ys):
            return True
    return False
