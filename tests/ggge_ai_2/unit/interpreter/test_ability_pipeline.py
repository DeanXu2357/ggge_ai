from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from ggge_ai_2.belief.ability_cards import ability_cards

from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief.contract import AbilityList, AbilitySection, UnitDetailReading
from ggge_ai_2.interpreter.contract import Screen
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.planner.weapon_skill_survey import list_shift
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import DraftedCase, drafted_cases, load_drafted_image

INTERPRETER = ElementFirstInterpreter(
    DETECTORS,
    DefinitionScreenModel(load_definitions(SCREENS)),
    OpenCvMapParser(),
    OpenCvUnitDetailParser(),
)
pytestmark = pytest.mark.xdist_group("ability_pipeline")
SHIFT_ROWS = 3
FRAMES = 7


def _belief(case: DraftedCase) -> UnitDetailReading:
    frame = Frame(load_drafted_image(case), captured_at=0.0, seq=0)
    situation = INTERPRETER.interpret(frame, frozenset())
    assert situation is not None and situation.screen is Screen(case.screen)
    assert situation.unit_detail is not None
    return unit_detail_reading(situation.unit_detail)


@pytest.mark.parametrize(
    "case",
    [case for case in drafted_cases() if case.ability_list is not None],
    ids=lambda case: case.id,
)
def test_an_ability_frame_gives_the_drafted_elements(case: DraftedCase) -> None:
    assert case.ability_list is not None

    listing = _belief(case).ability_list

    assert listing is not None
    assert [(header.section.value, header.top) for header in listing.headers] == [
        (header["section"], header["top"]) for header in case.ability_list["headers"]
    ]
    assert (len(listing.titles), len(listing.panels), len(listing.icons)) == (
        len(case.ability_list["titles"]),
        len(case.ability_list["panels"]),
        len(case.ability_list["icons"]),
    )


def test_the_mech_property_window_gives_its_rows() -> None:
    case = next(case for case in drafted_cases() if case.id.endswith("device_open"))
    assert case.mech_property_list is not None

    listing = _belief(case).mech_property_list

    assert listing is not None
    assert [(row.top, row.bottom) for row in listing.rows] == [
        (row["top"], row["bottom"]) for row in case.mech_property_list["rows"]
    ]


def test_the_summary_gives_the_mech_property_slot() -> None:
    case = next(case for case in drafted_cases() if case.id.endswith("summary_0"))

    assert _belief(case).mech_property_slot is True


def _case(name: str) -> DraftedCase:
    return next(case for case in drafted_cases() if case.id.endswith(name))


def _merged(elements: list[tuple[int, Any]]) -> list[Any]:
    """Keep one element of each list top. The planner step writes the real merge."""
    kept: list[tuple[int, Any]] = []
    for top, element in sorted(elements, key=lambda item: item[0]):
        if not kept or top - kept[-1][0] > SHIFT_ROWS:
            kept.append((top, element))
    return [element for _, element in kept]


def _shifted(element: Any, offset: int) -> Any:
    if hasattr(element, "bottom"):
        return replace(element, top=element.top + offset, bottom=element.bottom + offset)
    return replace(element, top=element.top + offset)


def test_the_elements_of_all_frames_give_the_whole_list() -> None:
    listings: list[AbilityList] = []
    for index in range(FRAMES):
        listing = _belief(_case(f"ability_{index}")).ability_list
        assert listing is not None
        listings.append(listing)
    offsets = [0]
    for previous, current in zip(listings, listings[1:]):
        shift = list_shift(previous.view, current.view)
        assert shift is not None
        offsets.append(offsets[-1] + shift)

    def gather(kind: str) -> list[Any]:
        return _merged(
            [
                (element.top + offset, _shifted(element, offset))
                for listing, offset in zip(listings, offsets, strict=True)
                for element in getattr(listing, kind)
            ]
        )

    cards = ability_cards(
        gather("headers"), [], gather("titles"), gather("panels"), gather("icons")
    )

    def summary(section: AbilitySection) -> list[tuple[int | None, bool, list[str | None]]]:
        return [
            (
                card.level,
                card.group,
                [e.chip and e.chip.kind and e.chip.kind.value for e in card.entries],
            )
            for card in cards[section]
        ]

    assert set(cards) == set(AbilitySection)
    assert summary(AbilitySection.MECH_ABILITIES) == [
        (3, False, [None]),
        (3, False, [None]),
        (2, False, [None]),
    ]
    assert summary(AbilitySection.PILOT_ABILITIES) == [
        (4, False, [None]),
        (5, False, ["series"]),
        (None, True, [None, "tag", "tag"]),
        (1, False, [None]),
    ]
    assert summary(AbilitySection.OPTIONAL_PARTS) == [(None, False, [None])]
    assert [card.icon is not None for found in cards.values() for card in found] == [True] * 8
