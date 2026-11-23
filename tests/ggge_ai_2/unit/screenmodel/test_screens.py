from __future__ import annotations

from typing import Any

from ggge_ai_2.screenmodel.contract import MapRequest, ModelElement, ModelScreen
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition
from ggge_ai_2.screenmodel.screens import (
    SCREENS,
    definitions_from_screens,
    load_definitions,
)

OVERVIEW = ModelScreen.PLAYER_PHASE_OVERVIEW
PREVIEW = ModelScreen.BATTLE_INFO_PREVIEW


def _screen(screen: ModelScreen | str, **fields: Any) -> dict[str, Any]:
    name = screen.value if isinstance(screen, ModelScreen) else screen
    return {"screen": name, "needs": [{"element": "turn_box"}], **fields}


def test_a_screen_becomes_a_definition_with_its_needs_and_flags() -> None:
    raw = _screen(
        OVERVIEW,
        needs=[{"element": "turn_box"}, {"element": "top_left_title", "content": "player_phase"}],
        phase=True,
        unit_list=True,
        map={"chevrons": True},
        note="ignored",
    )

    assert definitions_from_screens({"screens": [raw, _screen(PREVIEW)]}) == (
        ScreenDefinition(
            OVERVIEW,
            (Need(ModelElement.TURN_BOX), Need(ModelElement.TOP_LEFT_TITLE, "player_phase")),
            phase=True,
            unit_list=True,
            map=MapRequest(chevrons=True),
        ),
        ScreenDefinition(PREVIEW, (Need(ModelElement.TURN_BOX),)),
    )


def test_real_file_defines_every_model_screen() -> None:
    definitions = load_definitions(SCREENS)

    assert {definition.screen for definition in definitions} == set(ModelScreen)
