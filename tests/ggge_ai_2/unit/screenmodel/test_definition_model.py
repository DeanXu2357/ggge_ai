from ggge_ai_2.screenmodel.contract import ModelElement, ModelReadingBlock, ModelScreen, SeenElement
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel


def test_judges_no_screen_but_lists_every_screen_when_several_match() -> None:
    model = DefinitionScreenModel(
        (
            ScreenDefinition(ModelScreen.BATTLE_INFO_PREVIEW, (Need(ModelElement.FAST_FORWARD),)),
            ScreenDefinition(ModelScreen.UNIT_DETAIL_SUMMARY, (Need(ModelElement.TAP_TO_NEXT),)),
        )
    )

    judgment = model.judge(
        [
            SeenElement(ModelElement.FAST_FORWARD, None, (0, 0, 10, 10)),
            SeenElement(ModelElement.TAP_TO_NEXT, None, (0, 20, 10, 30)),
        ]
    )

    assert judgment.screen is None
    assert judgment.matched == {ModelScreen.BATTLE_INFO_PREVIEW, ModelScreen.UNIT_DETAIL_SUMMARY}
    assert judgment.reading_blocks == frozenset()


def test_gives_the_reading_blocks_of_the_judged_screen() -> None:
    blocks = frozenset({ModelReadingBlock.MECH_CONDITION, ModelReadingBlock.PILOT_CONDITION})
    model = DefinitionScreenModel(
        (
            ScreenDefinition(
                ModelScreen.UNIT_DETAIL_SUMMARY,
                (Need(ModelElement.UNIT_DETAIL_TITLE),),
                reading_blocks=blocks,
            ),
        )
    )

    judgment = model.judge([SeenElement(ModelElement.UNIT_DETAIL_TITLE, None, (0, 0, 10, 10))])

    assert judgment.reading_blocks == blocks


def _seen(element: ModelElement, content: str | None = None) -> SeenElement:
    return SeenElement(element, content, (0, 0, 10, 10))


ABILITY_TAB = ScreenDefinition(
    ModelScreen.UNIT_DETAIL_ABILITY,
    (Need(ModelElement.UNIT_DETAIL_TITLE), Need(ModelElement.UNIT_DETAIL_TABS, "ability")),
    reading_blocks=frozenset({ModelReadingBlock.ABILITY_LIST}),
    allows=frozenset({ModelElement.UNIT_DETAIL_ABILITY_CARD}),
)


def test_judges_the_screen_when_it_allows_every_other_element() -> None:
    judgment = DefinitionScreenModel((ABILITY_TAB,)).judge(
        [
            _seen(ModelElement.UNIT_DETAIL_TITLE),
            _seen(ModelElement.UNIT_DETAIL_TABS, "ability"),
            _seen(ModelElement.UNIT_DETAIL_ABILITY_CARD),
        ]
    )

    assert judgment.screen is ModelScreen.UNIT_DETAIL_ABILITY
    assert not judgment.transition


def test_judges_a_transition_when_an_element_is_not_allowed() -> None:
    judgment = DefinitionScreenModel((ABILITY_TAB,)).judge(
        [
            _seen(ModelElement.UNIT_DETAIL_TITLE),
            _seen(ModelElement.UNIT_DETAIL_TABS, "ability"),
            _seen(ModelElement.UNIT_DETAIL_WEAPON_CARD),
        ]
    )

    assert judgment.screen is None
    assert judgment.transition
    assert judgment.reading_blocks == frozenset()


def test_judges_a_transition_when_one_needed_element_is_absent() -> None:
    judgment = DefinitionScreenModel((ABILITY_TAB,)).judge([_seen(ModelElement.UNIT_DETAIL_TITLE)])

    assert judgment.screen is None
    assert judgment.transition


def test_judges_no_transition_when_a_needed_element_shows_other_content() -> None:
    judgment = DefinitionScreenModel((ABILITY_TAB,)).judge(
        [_seen(ModelElement.UNIT_DETAIL_TITLE), _seen(ModelElement.UNIT_DETAIL_TABS, "state")]
    )

    assert judgment.screen is None
    assert not judgment.transition


def test_a_screen_without_allowed_elements_takes_any_other_element() -> None:
    state_tab = ScreenDefinition(
        ModelScreen.UNIT_DETAIL_STATE,
        (Need(ModelElement.UNIT_DETAIL_TITLE), Need(ModelElement.UNIT_DETAIL_TABS, "state")),
    )

    judgment = DefinitionScreenModel((ABILITY_TAB, state_tab)).judge(
        [
            _seen(ModelElement.UNIT_DETAIL_TITLE),
            _seen(ModelElement.UNIT_DETAIL_TABS, "state"),
            _seen(ModelElement.UNIT_DETAIL_WEAPON_CARD),
        ]
    )

    assert judgment.screen is ModelScreen.UNIT_DETAIL_STATE
    assert not judgment.transition


def test_marks_auto_unread_when_an_auto_screen_reads_no_auto_mode() -> None:
    preview = ScreenDefinition(
        ModelScreen.BATTLE_INFO_PREVIEW,
        (Need(ModelElement.FAST_FORWARD),),
        auto=True,
    )
    model = DefinitionScreenModel((preview,))

    obscured = model.judge([_seen(ModelElement.FAST_FORWARD), _seen(ModelElement.AUTO_KEY, None)])
    missing = model.judge([_seen(ModelElement.FAST_FORWARD)])

    for judgment in (obscured, missing):
        assert judgment.screen is ModelScreen.BATTLE_INFO_PREVIEW
        assert judgment.auto is None
        assert not judgment.transition
        assert judgment.auto_unread


def test_marks_no_auto_unread_when_auto_is_read_or_not_declared() -> None:
    preview = ScreenDefinition(
        ModelScreen.BATTLE_INFO_PREVIEW,
        (Need(ModelElement.FAST_FORWARD),),
        auto=True,
    )
    summary = ScreenDefinition(
        ModelScreen.UNIT_DETAIL_SUMMARY,
        (Need(ModelElement.UNIT_DETAIL_TITLE),),
    )

    read = DefinitionScreenModel((preview,)).judge(
        [_seen(ModelElement.FAST_FORWARD), _seen(ModelElement.AUTO_KEY, "manual")]
    )
    no_auto_screen = DefinitionScreenModel((summary,)).judge(
        [_seen(ModelElement.UNIT_DETAIL_TITLE)]
    )

    assert not read.auto_unread
    assert not no_auto_screen.auto_unread
