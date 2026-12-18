from __future__ import annotations

from typing import Any

import pytest

from ggge_ai_2.screenmodel.contract import (
    MapRequest,
    ModelElement,
    ModelReadingBlock,
    ModelScreen,
    ScrollSection,
    ScrollStructure,
)
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition
from ggge_ai_2.screenmodel.screens import (
    SCREENS,
    InvalidScreens,
    blinking_blocks,
    check_screens,
    definitions_from_screens,
    load_definitions,
    scroll_structure,
)

OVERVIEW = ModelScreen.PLAYER_PHASE_OVERVIEW
PREVIEW = ModelScreen.BATTLE_INFO_PREVIEW
SUMMARY = ModelScreen.UNIT_DETAIL_SUMMARY


def _screen(screen: ModelScreen | str, **fields: Any) -> dict[str, Any]:
    name = screen.value if isinstance(screen, ModelScreen) else screen
    return {"screen": name, "needs": [{"element": "turn_box"}], **fields}


def _every_screen(*given: dict[str, Any]) -> dict[str, Any]:
    names = {raw["screen"] for raw in given}
    rest = [_screen(screen) for screen in ModelScreen if screen.value not in names]
    return {"screens": [*given, *rest]}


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


def test_a_screen_lists_the_reading_blocks_that_it_shows() -> None:
    raw = _screen(SUMMARY, reading_blocks=["mech_condition", "pilot_condition"])

    [definition] = definitions_from_screens({"screens": [raw]})

    assert definition.reading_blocks == {
        ModelReadingBlock.MECH_CONDITION,
        ModelReadingBlock.PILOT_CONDITION,
    }


def test_a_screen_lists_the_other_elements_that_it_allows() -> None:
    raw = _screen(SUMMARY, allows=["auto_key", "unit_detail_ability_card"])

    [definition] = definitions_from_screens({"screens": [raw]})
    [without] = definitions_from_screens({"screens": [_screen(SUMMARY)]})

    assert definition.allows == {ModelElement.AUTO_KEY, ModelElement.UNIT_DETAIL_ABILITY_CARD}
    assert without.allows is None


def test_check_rejects_allowed_elements_that_are_unknown_repeated_or_not_a_list() -> None:
    data = _every_screen(
        _screen(SUMMARY, allows=["auto_key", "auto_kye", "auto_key"]),
        _screen(PREVIEW, allows="auto_key"),
    )

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "unit_detail_summary: 'auto_kye' is not a ModelElement",
        "unit_detail_summary: 'auto_key' is in 'allows' more than one time",
        "battle_info_preview: 'allows' is not a list",
    )


def test_check_lists_names_that_the_model_does_not_define() -> None:
    data = _every_screen(
        _screen(OVERVIEW, needs=[{"element": "turn_bx"}]),
        _screen("game_title"),
    )

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "player_phase_overview: 'turn_bx' is not a ModelElement",
        "'game_title' is not a ModelScreen",
    )


def test_check_rejects_unknown_keys_and_values_of_the_wrong_type() -> None:
    data = _every_screen(
        _screen(
            OVERVIEW,
            needs=[{"element": "turn_box", "contents": "1"}, {"element": "prompt", "content": 1}],
            unit_lsit=True,
            auto="yes",
            map={"chevron": True},
        ),
        _screen(PREVIEW, needs=[]),
    )

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "player_phase_overview: unknown key 'unit_lsit'",
        "player_phase_overview: a need has the unknown key 'contents'",
        "player_phase_overview: the content of 'prompt' is not a string",
        "player_phase_overview: 'auto' is not true or false",
        "player_phase_overview: 'map' needs only 'chevrons', true or false",
        "battle_info_preview: has no needs",
    )


def test_check_rejects_reading_blocks_that_are_unknown_repeated_or_not_a_list() -> None:
    data = _every_screen(
        _screen(SUMMARY, reading_blocks=["mech_condition", "mech_status", "mech_condition"]),
        _screen(PREVIEW, reading_blocks="total_power"),
    )

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "unit_detail_summary: 'mech_status' is not a ModelReadingBlock",
        "unit_detail_summary: 'mech_condition' is in 'reading_blocks' more than one time",
        "battle_info_preview: 'reading_blocks' is not a list",
    )


def test_check_rejects_blinking_blocks_that_are_unknown_repeated_or_shown_by_no_screen() -> None:
    data = _every_screen(_screen(SUMMARY, reading_blocks=["mech_parameters"]))
    data["blinking_blocks"] = ["mech_parameters", "mech_status", "mech_parameters", "unit_names"]

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "'mech_status' in 'blinking_blocks' is not a ModelReadingBlock",
        "'mech_parameters' is in 'blinking_blocks' more than one time",
        "'unit_names' in 'blinking_blocks' is in the 'reading_blocks' of no screen",
    )


def test_check_rejects_blinking_blocks_that_are_not_a_list() -> None:
    data = _every_screen()
    data["blinking_blocks"] = "mech_parameters"

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == ("'blinking_blocks' is not a list",)


def test_check_needs_exactly_one_definition_of_each_model_screen() -> None:
    data = _every_screen(_screen(OVERVIEW), _screen(OVERVIEW))
    data["screens"] = [raw for raw in data["screens"] if raw["screen"] != PREVIEW.value]

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "'player_phase_overview' has more than one definition",
        "'battle_info_preview' has no definition",
    )


def test_real_file_defines_every_model_screen() -> None:
    definitions = load_definitions(SCREENS)

    assert {definition.screen for definition in definitions} == set(ModelScreen)


def test_real_file_declares_scroll_structures_for_the_three_unit_detail_tabs() -> None:
    assert scroll_structure(ModelScreen.UNIT_DETAIL_ACTION) == ScrollStructure(
        sections=(
            ScrollSection("weapons", "weapon"),
            ScrollSection("mech_skills", "skill"),
            ScrollSection("pilot_skills", "skill"),
        ),
    )
    assert scroll_structure(ModelScreen.UNIT_DETAIL_ABILITY) == ScrollStructure(
        sections=(
            ScrollSection("mech_abilities", "ability"),
            ScrollSection("pilot_abilities", "ability"),
            ScrollSection("optional_parts", "part"),
        ),
    )
    assert scroll_structure(ModelScreen.UNIT_DETAIL_STATE) == ScrollStructure(
        sections=(
            ScrollSection("modifier_effects", "modifier_effects"),
            ScrollSection("mech_tags", "tag"),
            ScrollSection("pilot_tags", "tag"),
            ScrollSection("mech_series", "series"),
            ScrollSection("pilot_series", "series"),
            ScrollSection("mech_properties", "property"),
        ),
        required=(
            "modifier_effects",
            "mech_tags",
            "pilot_tags",
            "mech_series",
            "pilot_series",
        ),
    )


def test_check_rejects_malformed_scroll_declarations() -> None:
    data = _every_screen(
        _screen(
            ModelScreen.UNIT_DETAIL_ACTION,
            scroll={
                "sections": [
                    {"name": "weapons", "item": "weapon"},
                    {"name": "weapons", "item": "weapon"},
                ],
                "required": ["missing"],
                "extra": 1,
            },
        ),
        _screen(ModelScreen.UNIT_DETAIL_ABILITY, scroll={"sections": ["mech_abilities"]}),
        _screen(ModelScreen.UNIT_DETAIL_STATE, scroll="bad"),
    )

    with pytest.raises(InvalidScreens) as raised:
        check_screens(data)

    assert raised.value.problems == (
        "unit_detail_action: 'scroll' has unknown key 'extra'",
        "unit_detail_action: 'scroll.sections' has duplicate sections",
        "unit_detail_action: 'scroll.required' contains unknown section 'missing'",
        "unit_detail_ability: 'scroll.sections' must be a non-empty list of objects with"
        " a 'name' and an 'item'",
        "unit_detail_state: 'scroll' is not an object",
    )


def test_real_file_marks_the_parameter_blocks_as_blinking() -> None:
    assert blinking_blocks() == {
        ModelReadingBlock.MECH_PARAMETERS,
        ModelReadingBlock.PILOT_PARAMETERS,
    }
