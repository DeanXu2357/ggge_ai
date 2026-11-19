from __future__ import annotations

from ggge_ai_2.screenmodel.contract import ModelElement, ModelScreen
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition

DEFINITION = ScreenDefinition(
    ModelScreen.UNIT_DETAIL_ACTION,
    (
        Need(ModelElement.OVERLAY_FRAME),
        Need(ModelElement.UNIT_DETAIL_TITLE),
        Need(ModelElement.UNIT_DETAIL_MECH_CARD),
        Need(ModelElement.UNIT_DETAIL_PILOT_CARD),
        Need(ModelElement.UNIT_DETAIL_TABS, "action"),
        Need(ModelElement.UNIT_DETAIL_BOTTOM, "close"),
    ),
)
