from __future__ import annotations

from dataclasses import dataclass, replace

from ggge_ai_2.belief.contract import CameraView
from ggge_ai_2.cells import ScreenCell, WorldCell, WorldPoint


def on_screen(view: CameraView, cell: ScreenCell) -> bool:
    """Return True when the whole cell is between the screen edges, also under the HUD or beyond a
    border of the map."""
    return all(
        at - extent <= start and start + 1 <= at + extent
        for start, at, extent in zip(cell, view.centre, view.extent, strict=True)
    )


@dataclass(frozen=True)
class WorldCamera:
    """The camera of one frame in the world. It converts between screen cells and world cells.

    It does not tell what the frame reads. The HUD covers some cells in the range, and only the map
    reading of the frame knows them.
    """

    # The world cell of the screen cell (0, 0).
    origin: WorldCell
    view: CameraView

    @property
    def centre(self) -> WorldPoint:
        """The middle of the screen."""
        x, y = self.view.centre
        return WorldPoint((x + self.origin[0], y + self.origin[1]))

    def to_world(self, cell: ScreenCell) -> WorldCell:
        return WorldCell((cell[0] + self.origin[0], cell[1] + self.origin[1]))

    def to_screen(self, cell: WorldCell) -> ScreenCell:
        return ScreenCell((cell[0] - self.origin[0], cell[1] - self.origin[1]))

    def after(self, move: tuple[int, int]) -> WorldCamera:
        """Return the camera after it moves by 'move' cells."""
        return replace(self, origin=self.to_world(ScreenCell(move)))

    def in_range(self, cell: WorldCell) -> bool:
        """Return True when the whole cell is between the screen edges, also under the HUD."""
        return on_screen(self.view, self.to_screen(cell))
