"""Bring the plan trace of an older run to the present form of 'trace_json'.

Only the tools that read a run log again use this module. Each function adds the fields that the
older run did not log, and changes no other field.
"""

from __future__ import annotations

import math
from typing import Any

from ggge_ai_2.agent.trace_json import Json

# Warning: a run without the field 'camera' does not log the size of its screen. This is the
# screen of all these runs.
SCREEN = (2340, 1080)


def upgrade_record(data: Json) -> Json:
    added: Json = {"covered_cells": [], "max_covered_cells": []}
    if "camera" not in data:
        added["camera"] = _camera(data["places"])
    return added | data


def upgrade_belief(data: Json) -> Json:
    added: Json = {"seen": []}
    return added | data


def _camera(places: list[Any]) -> Json:
    if not places:
        return {"centre": [0.0, 0.0], "extent": [0.0, 0.0]}
    width, height = SCREEN
    # Warning: the cell (0, 0) of these runs is the first readable cell, and not the top left cell
    # of the screen. So the extent counts from another cell than in the present form.
    left, top = _view_point(places, (0, 0))
    right, _ = _view_point(places, (width, 0))
    _, bottom = _view_point(places, (0, height))
    return {
        "centre": list(_view_point(places, (width / 2, height / 2))),
        "extent": [(right - left) / 2, (bottom - top) / 2],
    }


def _view_point(places: list[Any], point: tuple[float, float]) -> tuple[float, float]:
    """Return the view coordinates of a screen point, from the cell place nearest to it."""
    x, y = point
    column, row, _, corners = min(places, key=lambda place: math.dist(place[2], point))
    top_left, top_right, bottom_right, bottom_left = corners
    top = (top_left[1] + top_right[1]) / 2
    bottom = (bottom_left[1] + bottom_right[1]) / 2
    down = (y - top) / (bottom - top)
    left = top_left[0] + (bottom_left[0] - top_left[0]) * down
    right = top_right[0] + (bottom_right[0] - top_right[0]) * down
    return column + (x - left) / (right - left), row + down
