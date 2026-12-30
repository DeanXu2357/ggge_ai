from __future__ import annotations

from collections.abc import Sequence

from ggge_ai_2.interpreter.contract import SeenOption
from ggge_ai_2.interpreter.elements.scroll_options import StageState
from ggge_ai_2.screenmodel.contract import ModelElement, SeenElement


def seen_options(elements: Sequence[SeenElement]) -> tuple[SeenOption, ...]:
    """Return the series or the stages in the scroll area of a list."""
    # The state and the selection of a stage have the box of their stage.
    marks = {(element.element, element.content, element.box) for element in elements}
    return tuple(
        SeenOption(
            option.content,
            option.box,
            selected=(ModelElement.SELECTED_STAGE, option.content, option.box) in marks,
            locked=(ModelElement.STAGE_STATE, StageState.LOCKED.value, option.box) in marks,
        )
        for option in elements
        if option.element in (ModelElement.SERIES_CARD, ModelElement.STAGE_NODE)
        and option.content is not None
    )
