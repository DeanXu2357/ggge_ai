from __future__ import annotations

import pytest

from ggge_ai_2.interpreter.contract import Screen, Situation
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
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
pytestmark = pytest.mark.xdist_group("weapon_skill_pipeline")


def _interpret(case: DraftedCase) -> Situation | None:
    frame = Frame(load_drafted_image(case), captured_at=0.0, seq=0)
    return INTERPRETER.interpret(frame, frozenset())


def test_the_tab_gives_its_numbers_and_its_list() -> None:
    case = next(case for case in drafted_cases() if case.id.endswith("scroll0"))

    situation = _interpret(case)

    assert situation is not None and situation.screen is Screen.UNIT_DETAIL_ACTION
    assert situation.unit_detail is not None
    assert situation.unit_detail.mech_parameters is not None
    listing = situation.unit_detail.weapon_skill_list
    assert listing is not None and len(listing.weapons) == 2


def test_the_weapon_info_page_gives_its_reading() -> None:
    case = next(case for case in drafted_cases() if case.id.endswith("info-w4"))

    situation = _interpret(case)

    assert situation is not None and situation.screen is Screen.WEAPON_INFO_IN_UNIT_DETAIL
    assert situation.unit_detail is not None and situation.unit_detail.weapon_info is not None
    assert situation.unit_detail.weapon_info.power == 7200
