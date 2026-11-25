from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ggge_ai_2.uisim.chart import (
    AutoButton,
    Gesture,
    Group,
    ScreenChart,
    Transition,
    UnitListButton,
)
from ggge_ai_2.uisim.contract import RatioRect, UiOperation, UiScreen
from ggge_ai_2.uisim.stages import (
    InvalidModel,
    InvalidStages,
    chart_from_stages,
    check_model,
    check_stages,
    load_chart,
)

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
RECT = [0.1, 0.2, 0.3, 0.4]
LOW_RECT = [0.1, 0.8, 0.3, 0.9]

PREP = UiScreen.BATTLE_PREP_ATTACK
DETAIL = UiScreen.BATTLE_PREP_DETAIL
INFO = UiScreen.BATTLE_INFO_PREVIEW
SCORE = UiScreen.BATTLE_SCORE_RESULT


def _button(name: str, **fields: Any) -> dict[str, Any]:
    return {"name": name, "zh": "", "description": "", "rect": RECT, "deadline": 5.0, **fields}


def _screen(name: str, *buttons: dict[str, Any], **fields: Any) -> dict[str, Any]:
    raw = {"name": name, "zh": "", "kind": "page", "control": "player", "description": ""}
    return {**raw, "buttons": list(buttons), **fields}


def _stages(*screens: dict[str, Any], groups: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"screens": list(screens), "caller_groups": groups or {}}


def test_to_group_targets_the_entry_screens_of_the_group() -> None:
    chart = chart_from_stages(
        _stages(
            _screen(PREP.value, _button("open", to_group="detail")),
            _screen(DETAIL.value),
            _screen(INFO.value),
            groups={"detail": {"zh": "", "entry": [DETAIL.value, INFO.value], "inside": []}},
        )
    )

    assert chart.screens[PREP].transitions == (
        Transition("open", RatioRect(*RECT), (DETAIL, INFO), 5.0),
    )


def test_a_pass_through_screen_is_replaced_by_the_screens_after_it() -> None:
    chart = chart_from_stages(
        _stages(
            _screen(
                PREP.value,
                _button("start", to=["battle_clear_view", INFO.value], gesture="long_press"),
                game_to=["battle_clear_view"],
            ),
            _screen("battle_clear_view", _button("tap", to=[SCORE.value]), kind="animation"),
            _screen(INFO.value),
            _screen(SCORE.value),
        )
    )

    assert chart.screens[PREP] == ScreenChart(
        transitions=(
            Transition("start", RatioRect(*RECT), (SCORE, INFO), 5.0, Gesture.LONG_PRESS),
        ),
        waits=(SCORE,),
    )


def test_auto_unit_list_and_forbidden_buttons_give_no_transition() -> None:
    chart = chart_from_stages(
        _stages(
            _screen(
                PREP.value,
                _button("prep__auto", to=[]),
                _button("prep__unit_list", to=[], closed_rect=LOW_RECT),
                _button("buy", to=[INFO.value], forbidden=True),
                _button("unknown", to=[]),
            ),
            _screen(INFO.value),
        )
    )

    assert chart.screens[PREP] == ScreenChart(
        auto=AutoButton("prep__auto", RatioRect(*RECT), 5.0),
        unit_list=UnitListButton("prep__unit_list", RatioRect(*RECT), RatioRect(*LOW_RECT), 5.0),
        danger=(RatioRect(*RECT),),
    )


def test_a_group_holds_its_entry_and_inside_screens_and_recalls_only_when_set() -> None:
    chart = chart_from_stages(
        _stages(
            _screen(DETAIL.value),
            _screen(INFO.value),
            _screen(SCORE.value),
            groups={
                "detail": {"zh": "", "entry": [DETAIL.value], "inside": [INFO.value]},
                "score": {"zh": "", "entry": [SCORE.value], "inside": [], "recall_entry": True},
            },
        )
    )

    assert chart.groups == (
        Group("detail", frozenset({DETAIL}), frozenset({DETAIL, INFO})),
        Group("score", frozenset({SCORE}), frozenset({SCORE}), recall_entry=True),
    )


def test_real_file_defines_every_ui_screen() -> None:
    assert set(load_chart(REAL_STAGES).screens) == set(UiScreen)


def _every_ui_screen(
    *screens: dict[str, Any],
    omit_screens: frozenset[UiScreen] = frozenset(),
    omit_operations: frozenset[UiOperation] = frozenset(),
) -> list[dict[str, Any]]:
    given = {screen["name"] for screen in screens}
    ops = [_button(op.value, to=[]) for op in UiOperation if op not in omit_operations]
    rest = [
        _screen(s.value, *(ops if s is UiScreen.PLAYER_PHASE_OVERVIEW else ()))
        for s in UiScreen
        if s.value not in given and s not in omit_screens
    ]
    return [*screens, *rest]


def test_check_stages_lists_every_name_that_the_file_does_not_define() -> None:
    stages = _stages(
        _screen(
            PREP.value,
            _button("go", to=["nowhere"]),
            _button("open", to_group="no_group"),
            game_to=["elsewhere"],
        ),
        groups={"detail": {"zh": "", "entry": ["missing"], "inside": []}},
    )

    with pytest.raises(InvalidStages) as raised:
        check_stages(stages)

    assert raised.value.problems == (
        "go: 'to' names the unknown screen 'nowhere'",
        "open: 'to_group' names the unknown group 'no_group'",
        "battle_prep_attack: 'game_to' names the unknown screen 'elsewhere'",
        "group 'detail' names the unknown screen 'missing'",
    )


def test_check_stages_needs_exactly_one_of_to_and_to_group() -> None:
    both = _button("both", to=[], to_group="detail")
    neither = _button("neither")
    stages = _stages(
        _screen(PREP.value, both, neither),
        _screen(DETAIL.value),
        groups={"detail": {"zh": "", "entry": [DETAIL.value], "inside": []}},
    )

    with pytest.raises(InvalidStages) as raised:
        check_stages(stages)

    assert raised.value.problems == (
        "both: needs exactly one of 'to' and 'to_group'",
        "neither: needs exactly one of 'to' and 'to_group'",
    )


def test_check_stages_rejects_an_unknown_gesture_and_a_screen_in_two_groups() -> None:
    stages = _stages(
        _screen(PREP.value, _button("pinch", to=[], gesture="pinch")),
        _screen(DETAIL.value),
        groups={
            "one": {"zh": "", "entry": [DETAIL.value], "inside": []},
            "two": {"zh": "", "entry": [PREP.value], "inside": [DETAIL.value]},
        },
    )

    with pytest.raises(InvalidStages) as raised:
        check_stages(stages)

    assert raised.value.problems == (
        "pinch: unknown gesture 'pinch'",
        "'battle_prep_detail' is in more than one group: one, two",
    )


def test_check_model_rejects_a_move_that_leaves_the_ui_screens() -> None:
    stages = _stages(
        *_every_ui_screen(
            _screen(PREP.value, _button("start", to=["battle_clear_view"])),
            _screen(INFO.value, game_to=["mech_enhance"]),
        ),
        _screen("battle_clear_view", _button("tap", to=["home"]), kind="animation"),
        _screen("home"),
        _screen("mech_enhance"),
        groups={"detail": {"zh": "", "entry": [DETAIL.value], "inside": ["home"]}},
    )

    with pytest.raises(InvalidModel) as raised:
        check_model(stages)

    assert raised.value.problems == (
        "battle_info_preview: the game leads to 'mech_enhance', which is not a UiScreen",
        "start: leads to 'home', which is not a UiScreen",
        "group 'detail' holds 'home', which is not a UiScreen",
    )


def test_check_model_rejects_a_ui_screen_that_the_file_does_not_define() -> None:
    stages = _stages(*_every_ui_screen(omit_screens=frozenset({SCORE})))

    with pytest.raises(InvalidModel) as raised:
        check_model(stages)

    assert raised.value.problems == (
        "'battle_score_result' is a UiScreen without a screen in the file",
    )


def test_check_model_rejects_a_ui_operation_that_the_file_does_not_define() -> None:
    missing = UiOperation.OVERVIEW_ENEMY_PANEL_LONG_PRESS
    stages = _stages(*_every_ui_screen(omit_operations=frozenset({missing})))

    with pytest.raises(InvalidModel) as raised:
        check_model(stages)

    assert raised.value.problems == (
        f"'{missing.value}' is a UiOperation without a button in the file",
    )
