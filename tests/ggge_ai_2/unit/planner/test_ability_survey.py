from __future__ import annotations

import numpy as np
import pytest

from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief.contract import (
    AbilityHeader,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
    TextCrop,
    slice_by_headers,
)
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.planner.ability_survey import AbilitySurvey
from ggge_ai_2.planner.list_scroll import ListDone, Scroll, ScrollUp
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import cases, load_image

HEIGHT = 688
CONTENT = (np.random.default_rng(11).random((2400, 300)) * 255).astype(np.uint8)
MECH = AbilityHeader(AbilitySection.MECH_ABILITIES, 10)


def view(offset: int) -> np.ndarray:
    return CONTENT[offset : offset + HEIGHT].copy()


def crop() -> TextCrop:
    return TextCrop(np.zeros((30, 300, 3), np.uint8))


def title(top: int, level: int | None = 3) -> AbilityTitle:
    return AbilityTitle(top, top + 60, level, False, crop())


def listing(
    offset: int,
    headers: tuple[AbilityHeader, ...] = (),
    titles: tuple[AbilityTitle, ...] = (),
) -> AbilityList:
    panels = tuple(
        AbilityPanel(item.bottom + 5, item.bottom + 120, None, crop()) for item in titles
    )
    icons = tuple(AbilityIcon(item.top + 5, item.top + 100, np.zeros((4, 4))) for item in titles)
    slices = slice_by_headers(
        tuple((header.section, header.top) for header in headers),
        (*titles, *panels, *icons),
        lambda element: element.top,
    )
    return AbilityList(slices, (), view(offset))


def test_a_first_frame_without_the_mech_header_scrolls_up_to_the_list_top() -> None:
    survey = AbilitySurvey()

    survey.observe(listing(600, titles=(title(100),)), 1)
    assert survey.next() == ScrollUp()
    survey.observe(listing(300, titles=(title(400),)), 2)
    assert survey.next() == ScrollUp()
    survey.observe(listing(0, (MECH,), (title(60),)), 3)
    assert survey.next() == ScrollUp()
    survey.observe(listing(0, (MECH,), (title(60),)), 4)
    assert survey.next() == Scroll()
    survey.observe(listing(300, titles=(title(100),)), 5)
    assert survey.next() == Scroll()
    survey.observe(listing(300, titles=(title(100),)), 6)

    assert survey.next() == ListDone()
    result = survey.result()
    assert result is not None
    assert [card.top for card in result.mech_abilities] == [60, 400]


def test_a_level_that_two_frames_read_in_two_ways_leaves_the_list_unread() -> None:
    survey = AbilitySurvey()
    survey.observe(listing(0, (MECH,), (title(400),)), 1)
    survey.next()

    survey.observe(listing(300, titles=(title(100, level=4),)), 2)

    assert survey.next() == ListDone()
    assert survey.result() is None
    assert survey.failure == "one element reads in two ways"


def test_a_level_that_one_frame_leaves_unread_takes_the_level_of_the_other_frame() -> None:
    survey = AbilitySurvey()
    survey.observe(listing(0, (MECH,), (title(400, level=None),)), 1)
    survey.next()
    survey.observe(listing(300, titles=(title(100, level=4),)), 2)
    survey.next()
    survey.observe(listing(300), 3)

    assert survey.next() == ListDone()
    result = survey.result()
    assert result is not None
    assert [card.level for card in result.mech_abilities] == [4]


def test_a_frame_that_does_not_register_leaves_the_list_unread() -> None:
    survey = AbilitySurvey()
    survey.observe(listing(0, (MECH,)), 1)
    survey.next()

    survey.observe(AbilityList((), (), np.zeros((HEIGHT, 300), np.uint8)), 2)

    assert survey.result() is None
    assert survey.failure == "a frame does not register with the frame before"


def test_a_card_without_a_header_above_it_leaves_the_list_unread() -> None:
    survey = AbilitySurvey()
    survey.observe(
        listing(0, (AbilityHeader(AbilitySection.MECH_ABILITIES, 300),), (title(50),)), 1
    )
    survey.next()
    survey.observe(listing(0), 2)

    assert survey.next() == ListDone()
    assert survey.result() is None
    assert survey.failure == "a card shows no header above it"


def test_one_frame_is_observed_once() -> None:
    survey = AbilitySurvey()
    survey.observe(listing(0, (MECH,)), 1)
    survey.next()

    survey.observe(listing(0, (MECH,)), 1)

    assert survey.next() == Scroll()


@pytest.mark.xdist_group("ability_pipeline")
def test_the_labeled_frames_give_the_whole_v2_list() -> None:
    interpreter = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        OpenCvMapParser(),
        OpenCvUnitDetailParser(),
    )

    def frame(name: str) -> AbilityList:
        case = next(case for case in cases() if case.id.endswith(name))
        situation = interpreter.interpret(Frame(load_image(case), 0.0, 0), frozenset())
        assert situation is not None and situation.unit_detail is not None
        found = unit_detail_reading(situation.unit_detail).ability_list
        assert found is not None
        return found

    survey = AbilitySurvey()
    frames = [frame(f"ability_{index}") for index in range(7)]
    for seq, found in enumerate(frames):
        survey.observe(found, seq)
        assert survey.next() == Scroll()
    survey.observe(frames[-1], len(frames))

    assert survey.next() == ListDone()
    result = survey.result()
    assert result is not None
    expected: dict[str, dict[str, int | None]] = {}
    for listing in (case.ability_list for case in cases() if case.ability_list is not None):
        for title in sorted(listing["titles"], key=lambda title: title["top"]):
            expected.setdefault(title["section"], {}).setdefault(title["name"][0], title["level"])
    assert [card.level for card in result.mech_abilities] == list(
        expected["mech_abilities"].values()
    )
    assert [card.level for card in result.pilot_abilities] == list(
        expected["pilot_abilities"].values()
    )
    assert [card.level for card in result.optional_parts] == list(
        expected["optional_parts"].values()
    )
