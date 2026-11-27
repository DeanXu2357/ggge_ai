from __future__ import annotations

from ggge_ai_2.screenmodel.contract import Rect

# The template boxes, in pixels of the labeled frame v2tab20261126-info-w1. The title is the
# text '武裝詳情'. The legend is the four entries under the range grid.
TITLE_BOX: Rect = (1078, 70, 1250, 116)
LEGEND_BOX: Rect = (1402, 802, 1895, 901)
# Display cutout insets shift centered modals horizontally between landscape orientations.
SHIFT = 48
MARGIN = 8
SCORE = 0.8


def search(box: Rect) -> Rect:
    left, top, right, bottom = box
    return (left - SHIFT, top - MARGIN, right + SHIFT, bottom + MARGIN)


def element_box(box: Rect) -> Rect:
    """The element box as offsets from the top left of the template match."""
    left, top, right, bottom = box
    return (0, 0, right - left, bottom - top)
