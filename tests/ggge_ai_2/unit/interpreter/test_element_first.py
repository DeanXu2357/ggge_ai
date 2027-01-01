import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import numpy as np
import pytest

from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.interpreter.contract import (
    AutoMode,
    Phase,
    Screen,
    SeenCameraView,
    SeenCell,
    SeenCellPlace,
    SeenEdge,
    SeenMap,
    SeenMarker,
    SeenMechCondition,
    SeenMechPanel,
    SeenPanelIcon,
    SeenPilotPanel,
    SeenPilotState,
    SeenTapMark,
    SeenTerrain,
    SeenUiElement,
    SeenUnit,
    SeenUnitPanel,
    TransitionFrame,
    UnitList,
)
from ggge_ai_2.interpreter.element_first import ElementFirstInterpreter
from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.interpreter.elements.notice import BODY_INSET, notice_frame
from ggge_ai_2.textreader.contract import TextKind, TextReader
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from tests.ggge_ai_2.dataset import cases, load_image
from ggge_ai_2.mapparser.contract import (
    CameraView,
    CellPlace,
    CellReading,
    Edge,
    MapReading,
    MapScope,
    Marker,
    MechPanel,
    NameTemplate,
    PanelIcon,
    PilotPanel,
    PilotState,
    TapMarkReading,
    Terrain,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.screenmodel.contract import (
    MapRequest,
    ModelAutoMode,
    ModelElement,
    ModelPhase,
    ModelReadingBlock,
    ModelScreen,
    ModelUnitList,
    ScreenJudgment,
    SeenElement,
)
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import PilotState as DetailPilotState
from ggge_ai_2.unitdetailparser.contract import (
    MechCondition,
    PilotCondition,
    ReadingBlock,
    UnitDetailReading,
)

FRAME = Frame(np.zeros((1080, 2340, 3), np.uint8), captured_at=1.0, seq=7)
TURN = SeenElement(ModelElement.TURN_BOX, "3", (150, 5, 800, 112))
TITLE = SeenElement(ModelElement.TOP_LEFT_TITLE, "player_phase", (160, 30, 600, 60))
BAND = SeenElement(ModelElement.TITLE_BAND, "player", (160, 30, 600, 60))
OVERVIEW = ScreenJudgment(
    ModelScreen.PLAYER_PHASE_OVERVIEW,
    frozenset({ModelScreen.PLAYER_PHASE_OVERVIEW}),
    ModelPhase.NON_PLAYER,
    3,
    ModelAutoMode.SEMI,
    ModelUnitList.CLOSED,
    ((150, 5, 800, 112), (195, 960, 1240, 1020)),
    MapRequest(chevrons=True),
    frozenset(),
)
EMPTY_READING = MapReading(
    {}, frozenset(), (), {}, {}, None, None, CameraView((0.0, 0.0), 18.0, 18.0, 8.0)
)


@dataclass
class FakeDetector:
    found: tuple[SeenElement, ...]

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        return self.found


@dataclass
class MockScreenModel:
    judgment: ScreenJudgment
    given: list[list[SeenElement]] = field(default_factory=list[list[SeenElement]])

    def judge(self, elements: Sequence[SeenElement]) -> ScreenJudgment:
        self.given.append(list(elements))
        return self.judgment


@dataclass
class MockMapParser:
    reading: MapReading | None
    scopes: list[MapScope] = field(default_factory=list[MapScope])

    def parse(self, frame: Frame, scope: MapScope) -> MapReading | None:
        self.scopes.append(scope)
        return self.reading


@dataclass
class MockUnitDetailParser:
    reading: UnitDetailReading
    blocks: list[frozenset[ReadingBlock]] = field(default_factory=list[frozenset[ReadingBlock]])

    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        self.blocks.append(blocks)
        return self.reading


EMPTY_DETAIL = UnitDetailReading(None, None, None, None, None)


def _interpreter(
    model: MockScreenModel,
    parser: MockMapParser | None = None,
    detail: MockUnitDetailParser | None = None,
    text_reader: TextReader | None = None,
) -> ElementFirstInterpreter:
    return ElementFirstInterpreter(
        (FakeDetector((TURN, TITLE)), FakeDetector(()), FakeDetector((BAND,))),
        model,
        parser or MockMapParser(EMPTY_READING),
        detail or MockUnitDetailParser(EMPTY_DETAIL),
        text_reader,
    )


def test_hands_the_elements_of_every_detector_to_the_screen_model() -> None:
    model = MockScreenModel(OVERVIEW)

    _interpreter(model).interpret(FRAME, frozenset())

    assert model.given == [[TURN, TITLE, BAND]]


def test_gives_the_screen_and_what_the_screen_gives_in_the_judgment() -> None:
    situation = _interpreter(MockScreenModel(OVERVIEW)).interpret(FRAME, frozenset())

    assert situation is not None
    assert (
        situation.frame_seq,
        situation.screen,
        situation.phase,
        situation.turn,
        situation.auto,
        situation.unit_list,
    ) == (7, Screen.PLAYER_PHASE_OVERVIEW, Phase.NON_PLAYER, 3, AutoMode.SEMI, UnitList.CLOSED)


def test_gives_no_situation_and_reads_no_map_when_the_screen_model_judges_no_screen() -> None:
    parser = MockMapParser(EMPTY_READING)
    undecided = ScreenJudgment(
        None,
        frozenset({ModelScreen.BATTLE_PREP_ATTACK, ModelScreen.SELECT_WEAPON_IN_ATTACK_PREPARE}),
        None,
        None,
        None,
        None,
        (),
        None,
        frozenset(),
    )

    assert _interpreter(MockScreenModel(undecided), parser).interpret(FRAME, frozenset()) is None
    assert parser.scopes == []


def test_raises_on_a_transition_frame_and_reads_nothing() -> None:
    parser = MockMapParser(EMPTY_READING)
    transition = replace(OVERVIEW, screen=None, map=None, transition=True)

    with pytest.raises(TransitionFrame):
        _interpreter(MockScreenModel(transition), parser).interpret(FRAME, frozenset())
    assert parser.scopes == []


def test_raises_on_an_auto_unread_frame_and_reads_nothing() -> None:
    parser = MockMapParser(EMPTY_READING)
    unread = replace(OVERVIEW, auto=None, auto_unread=True)

    with pytest.raises(TransitionFrame) as raised:
        _interpreter(MockScreenModel(unread), parser).interpret(FRAME, frozenset())
    assert raised.value.frame_seq == 7
    assert parser.scopes == []


def test_raises_transition_frame_on_rec20261014_504_with_real_detectors() -> None:
    case = next(item for item in cases() if item.id == "rec20261014-504")
    parser = MockMapParser(EMPTY_READING)
    detail = MockUnitDetailParser(EMPTY_DETAIL)
    interpreter = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        parser,
        detail,
    )

    with pytest.raises(TransitionFrame) as raised:
        interpreter.interpret(Frame(load_image(case), captured_at=1.0, seq=504), frozenset())
    assert raised.value.frame_seq == 504
    assert parser.scopes == []
    assert detail.blocks == []


def test_reads_the_map_in_the_scope_that_the_screen_model_gives() -> None:
    parser = MockMapParser(EMPTY_READING)

    situation = _interpreter(MockScreenModel(OVERVIEW), parser).interpret(FRAME, frozenset())

    assert parser.scopes == [MapScope(((150, 5, 800, 112), (195, 960, 1240, 1020)), True)]
    assert situation is not None and situation.map is not None


def test_reads_no_map_when_the_screen_model_asks_for_none() -> None:
    parser = MockMapParser(EMPTY_READING)
    prep = ScreenJudgment(
        ModelScreen.BATTLE_PREP_ATTACK,
        frozenset({ModelScreen.BATTLE_PREP_ATTACK}),
        ModelPhase.PLAYER,
        3,
        ModelAutoMode.MANUAL,
        None,
        (),
        None,
        frozenset(),
    )

    situation = _interpreter(MockScreenModel(prep), parser).interpret(FRAME, frozenset())

    assert parser.scopes == []
    assert situation is not None and situation.map is None


def test_converts_every_field_of_the_map_reading() -> None:
    corners = ((660, 370), (742, 370), (746, 432), (655, 432))
    mech = MechPanel(PanelIcon.RED, None, 20000, 20, -1500, None, "KILL")
    pilot = PilotPanel(PanelIcon.BLUE, None, 0, 12, PilotState.STRONG, 300, 1)
    enemy_mech = MechPanel(PanelIcon.YELLOW, None, 9000, None, None, None, None)
    enemy_pilot = PilotPanel(PanelIcon.GRAY, None, None, None, None, None, None)
    reading = MapReading(
        cells={
            ScreenCell((0, 0)): CellReading.OCCUPIED,
            ScreenCell((1, 0)): CellReading.UNREADABLE,
        },
        borders=frozenset({Edge.TOP}),
        units=(UnitReading(ScreenCell((0, 0)), (1, 1), True, False, True, cropped=True),),
        markers={ScreenCell((1, 0)): frozenset({Marker.ENEMY_MOVE_RANGE})},
        places={ScreenCell((0, 0)): CellPlace((700, 400), corners)},
        panel=UnitPanel(mech, pilot),
        enemy_panel=UnitPanel(enemy_mech, enemy_pilot),
        camera=CameraView((1.75, 4.61), 19.2, 17.3, 8.9),
        tap_mark=TapMarkReading(ScreenCell((1, 0)), (Terrain.ATMOSPHERIC, Terrain.SPACE)),
    )

    situation = _interpreter(MockScreenModel(OVERVIEW), MockMapParser(reading)).interpret(
        FRAME, frozenset()
    )

    assert situation is not None
    assert situation.map == SeenMap(
        cells={ScreenCell((0, 0)): SeenCell.OCCUPIED, ScreenCell((1, 0)): SeenCell.UNREADABLE},
        borders=frozenset({SeenEdge.TOP}),
        units=(SeenUnit(ScreenCell((0, 0)), (1, 1), True, False, True, True),),
        markers={ScreenCell((1, 0)): frozenset({SeenMarker.ENEMY_MOVE_RANGE})},
        places={ScreenCell((0, 0)): SeenCellPlace((700, 400), corners)},
        panel=SeenUnitPanel(
            SeenMechPanel(SeenPanelIcon.RED, None, 20000, 20, -1500, None, "KILL"),
            SeenPilotPanel(SeenPanelIcon.BLUE, None, 0, 12, SeenPilotState.STRONG, 300, 1),
        ),
        enemy_panel=SeenUnitPanel(
            SeenMechPanel(SeenPanelIcon.YELLOW, None, 9000, None, None, None, None),
            SeenPilotPanel(SeenPanelIcon.GRAY, None, None, None, None, None, None),
        ),
        camera=SeenCameraView((1.75, 4.61), 19.2, 17.3, 8.9),
        tap_mark=SeenTapMark(ScreenCell((1, 0)), (SeenTerrain.ATMOSPHERIC, SeenTerrain.SPACE)),
    )


def test_keeps_the_mask_of_each_name_on_the_panels() -> None:
    mech_name, pilot_name = np.ones((14, 60), np.uint8), np.zeros((14, 40), np.uint8)
    panel = UnitPanel(
        MechPanel(None, NameTemplate(mech_name), None, None, None, None, None),
        PilotPanel(None, NameTemplate(pilot_name), None, None, None, None, None),
    )
    reading = MapReading(
        {}, frozenset(), (), {}, {}, None, panel, CameraView((0.0, 0.0), 18.0, 18.0, 8.0)
    )

    situation = _interpreter(MockScreenModel(OVERVIEW), MockMapParser(reading)).interpret(
        FRAME, frozenset()
    )

    assert situation is not None and situation.map is not None
    enemy = situation.map.enemy_panel
    assert enemy is not None and enemy.mech.name is not None and enemy.pilot.name is not None
    assert enemy.mech.name.mask is mech_name
    assert enemy.pilot.name.mask is pilot_name


def test_reads_the_unit_detail_blocks_that_the_screen_model_gives() -> None:
    summary = ScreenJudgment(
        ModelScreen.UNIT_DETAIL_SUMMARY,
        frozenset({ModelScreen.UNIT_DETAIL_SUMMARY}),
        None,
        None,
        None,
        None,
        (),
        None,
        frozenset({ModelReadingBlock.MECH_CONDITION, ModelReadingBlock.PILOT_CONDITION}),
    )
    detail = MockUnitDetailParser(
        UnitDetailReading(
            None,
            MechCondition(None, 60595, 1786, 4, 14422),
            PilotCondition(None, 15, 0, 12, DetailPilotState.NORMAL, 0, 2842, 1, 0, 1),
            None,
            None,
        )
    )

    situation = _interpreter(MockScreenModel(summary), detail=detail).interpret(FRAME, frozenset())

    assert detail.blocks == [frozenset({ReadingBlock.MECH_CONDITION, ReadingBlock.PILOT_CONDITION})]
    assert situation is not None and situation.unit_detail is not None
    assert situation.unit_detail.mech_condition == SeenMechCondition(None, 60595, 1786, 4, 14422)
    assert situation.unit_detail.pilot_condition is not None
    assert situation.unit_detail.pilot_condition.state is SeenPilotState.NORMAL


def test_reads_no_unit_detail_when_the_screen_model_gives_no_block() -> None:
    detail = MockUnitDetailParser(EMPTY_DETAIL)

    situation = _interpreter(MockScreenModel(OVERVIEW), detail=detail).interpret(FRAME, frozenset())

    assert detail.blocks == []
    assert situation is not None and situation.unit_detail is None


@dataclass
class FakeNoticeReader:
    reply: tuple[str, ...] | None
    calls: list[tuple[np.ndarray, TextKind]] = field(
        default_factory=list[tuple[np.ndarray, TextKind]]
    )

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        self.calls.append((image, kind))
        return self.reply

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        return None


def test_keeps_all_detected_elements_on_situation() -> None:
    situation = _interpreter(MockScreenModel(OVERVIEW)).interpret(FRAME, frozenset())

    assert situation is not None
    assert situation.elements == (
        SeenUiElement(TURN.element.value, TURN.content, TURN.box),
        SeenUiElement(TITLE.element.value, TITLE.content, TITLE.box),
        SeenUiElement(BAND.element.value, BAND.content, BAND.box),
    )


@pytest.mark.parametrize(
    ("case_id", "screen", "button_label"),
    [
        ("cap20270101-data_update_notify", Screen.ERROR_300_NOTIFY, "return_to_title"),
        ("vid20261230-131219-4778", Screen.ERROR_300_NOTIFY, "return_to_title"),
        ("cap20261219-day_change_notify", Screen.DAY_CHANGE_NOTIFY, "go_home"),
    ],
)
def test_logs_notice_body_and_keeps_elements_for_single_button_return_notices(
    caplog: pytest.LogCaptureFixture, case_id: str, screen: Screen, button_label: str
) -> None:
    case = next(item for item in cases() if item.id == case_id)
    image = load_image(case)
    frame_match = notice_frame(image)
    pad_left, body_top, pad_right, body_bottom = BODY_INSET
    reader = FakeNoticeReader(("第一行", "第二行"))
    interpreter = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        MockMapParser(EMPTY_READING),
        MockUnitDetailParser(EMPTY_DETAIL),
        reader,
    )
    caplog.set_level(logging.INFO, logger="ggge_ai_2.interpreter.element_first")

    situation = interpreter.interpret(Frame(image, captured_at=1.0, seq=42), frozenset())

    assert situation is not None and situation.screen is screen
    assert any(
        item.element == "notice_center_button" and item.content == button_label
        for item in situation.elements
    )
    assert len(reader.calls) == 1
    crop, kind = reader.calls[0]
    assert kind is TextKind.TEXT
    assert crop.shape[:2] == (
        body_bottom - body_top,
        (frame_match.box[2] - frame_match.box[0]) - pad_left - pad_right,
    )
    notices = [record for record in caplog.records if record.getMessage() == "notice message"]
    assert len(notices) == 1
    assert getattr(notices[0], "screen") == screen.value
    assert getattr(notices[0], "frame_seq") == 42
    assert getattr(notices[0], "lines") == ["第一行", "第二行"]


def test_warns_and_returns_situation_when_notice_body_is_unread(
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = next(item for item in cases() if item.id == "cap20270101-data_update_notify")
    reader = FakeNoticeReader(None)
    interpreter = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        MockMapParser(EMPTY_READING),
        MockUnitDetailParser(EMPTY_DETAIL),
        reader,
    )
    caplog.set_level(logging.WARNING, logger="ggge_ai_2.interpreter.element_first")

    situation = interpreter.interpret(Frame(load_image(case), captured_at=1.0, seq=9), frozenset())

    assert situation is not None and situation.screen is Screen.ERROR_300_NOTIFY
    assert len(reader.calls) == 1
    warnings = [
        record for record in caplog.records if record.getMessage() == "notice message unread"
    ]
    assert len(warnings) == 1
    assert getattr(warnings[0], "screen") == Screen.ERROR_300_NOTIFY.value
    assert getattr(warnings[0], "frame_seq") == 9


def test_skips_notice_reader_for_multi_button_non_notice_or_missing_reader() -> None:
    notice_judgment = ScreenJudgment(
        ModelScreen.ERROR_300_NOTIFY,
        frozenset({ModelScreen.ERROR_300_NOTIFY}),
        None,
        None,
        None,
        None,
        (),
        None,
        frozenset(),
    )
    multi = (
        SeenElement(ModelElement.NOTICE_FRAME, None, (640, 162, 1720, 914)),
        SeenElement(ModelElement.NOTICE_LEFT_BUTTON, "cancel", (806, 784, 1176, 916)),
        SeenElement(ModelElement.NOTICE_CENTER_BUTTON, "return_to_title", (994, 784, 1372, 916)),
    )
    reader = FakeNoticeReader(("不該讀",))
    ElementFirstInterpreter(
        (FakeDetector(multi),),
        MockScreenModel(notice_judgment),
        MockMapParser(EMPTY_READING),
        MockUnitDetailParser(EMPTY_DETAIL),
        reader,
    ).interpret(FRAME, frozenset())
    assert reader.calls == []

    _interpreter(MockScreenModel(OVERVIEW), text_reader=reader).interpret(FRAME, frozenset())
    assert reader.calls == []

    case = next(item for item in cases() if item.id == "cap20270101-data_update_notify")
    situation = ElementFirstInterpreter(
        DETECTORS,
        DefinitionScreenModel(load_definitions(SCREENS)),
        MockMapParser(EMPTY_READING),
        MockUnitDetailParser(EMPTY_DETAIL),
    ).interpret(Frame(load_image(case), captured_at=1.0, seq=10), frozenset())
    assert situation is not None and situation.screen is Screen.ERROR_300_NOTIFY
