from __future__ import annotations

import numpy as np

from ggge_ai_2.mapparser.contract import Rect
from ggge_ai_2.mapparser.lattice import read_lattice
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.mapparser.rings import Ring, _matches_arc_template, find_rings, ring_image
from ggge_ai_2.mapparser.topview import CELL, TopView, outside, top_view
from ggge_ai_2.mapparser.units import HUD_MARGIN
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import cases, load_image
from tests.ggge_ai_2.unit.mapparser.readable_map import numbered_as_labeled
from tests.ggge_ai_2.unit.mapparser.scope import scope_of


def _case_by_id(case_id: str):
    return next(case for case in cases() if case.id == case_id)


def _blank_view(image: np.ndarray, visible: np.ndarray | None = None) -> TopView:
    shown = np.ones(image.shape[:2], bool) if visible is None else visible
    white = image.min(axis=2).astype(np.float32)
    return TopView(image, white, shown, first_column=0, first_row=0)


def test_rejects_flat_color_patch_without_arc_shape() -> None:
    image = np.zeros((3 * CELL, 3 * CELL, 3), np.uint8)
    # Fill the bottom of cell (1, 1) with solid blue ring color in a flat rectangle, not an arc.
    image[2 * CELL - 24 : 2 * CELL, CELL : 2 * CELL] = (230, 140, 20)
    view = _blank_view(image)

    assert not _matches_arc_template(view, Ring((1, 1), width=1, score=0.9, hidden_middle=False))


def test_rejects_arc_when_hud_hides_most_of_the_band() -> None:
    case = _case_by_id("map20261112-2")
    image = load_image(case)
    lattice = read_lattice(image)
    assert lattice is not None
    scope = scope_of(case)
    view = top_view(image, lattice, scope.occluded)
    rings = ring_image(image, outside(image, scope.occluded, HUD_MARGIN))
    found = find_rings(rings, lattice, view, lattice.cells())
    target = next(ring for ring in found if ring.width == 1 and not ring.hidden_middle)

    assert _matches_arc_template(view, target)

    # Mask the right two-thirds of the target cell in TopView to simulate HUD occlusion.
    occluded = view.visible.copy()
    ox, oy = view.origin(target.pos)
    occluded[oy : oy + CELL, ox + CELL // 3 : ox + CELL] = False
    masked_view = TopView(view.image, view.white, occluded, view.first_column, view.first_row)

    assert not _matches_arc_template(masked_view, target)


def test_recovers_the_two_damaged_units_in_rec20261014_672() -> None:
    case = _case_by_id("rec20261014-672")
    parsed = OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
    reading = numbered_as_labeled(parsed)
    assert reading is not None

    positions = {unit.pos for unit in reading.units if not unit.cropped}
    assert (10, 3) in positions
    assert (12, 3) in positions


def test_keeps_cut_wide_unit_when_only_its_upper_cell_is_under_hud() -> None:
    case = _case_by_id("map20261112-2")
    parsed = OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
    reading = numbered_as_labeled(parsed)
    assert reading is not None

    cropped = {(unit.pos, unit.size) for unit in reading.units if unit.cropped}
    assert ((7, 1), (2, 2)) in cropped


def test_rejects_candidate_when_hud_rectangle_covers_its_arc_row() -> None:
    case = _case_by_id("map20261112-2")
    image = load_image(case)
    lattice = read_lattice(image)
    assert lattice is not None
    scope = scope_of(case)
    base_view = top_view(image, lattice, scope.occluded)
    rings = ring_image(image, outside(image, scope.occluded, HUD_MARGIN))
    target = next(
        ring
        for ring in find_rings(rings, lattice, base_view, lattice.cells())
        if ring.width == 1 and not ring.hidden_middle
    )
    cx, cy = lattice.center(target.pos)
    extra_hud: Rect = (cx - 120, cy - 20, cx + 120, cy + 120)
    occluded = scope.occluded + (extra_hud,)
    hud_view = top_view(image, lattice, occluded)
    hud_rings = ring_image(image, outside(image, occluded, HUD_MARGIN))

    after = find_rings(hud_rings, lattice, hud_view, lattice.cells())
    assert all(ring.pos != target.pos for ring in after)
