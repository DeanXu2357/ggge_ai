from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.belief.contract import (
    Belief,
    ElementReading,
    Passing,
    ScreenLock,
    Sensed,
    UiBasis,
    UiSource,
    screen_changes,
    screen_history,
)
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import UiScreen, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain

LIST = UiState(UiScreen.STORY_STAGE_LIST)
PREP = UiState(UiScreen.SORTIE_PREP)
ON_MAP = UiState(UiScreen.PLAYER_PHASE_OVERVIEW)


def window(seq: int) -> StillWindow:
    return StillWindow(seq - 0.5, float(seq), seq)


def sensed(seq: int, observed: UiState | None = None) -> Sensed:
    if observed is None:
        return Sensed(window(seq))
    return Sensed(window(seq), observed.screen, auto=observed.auto, unit_list=observed.unit_list)


def start(ui: UiState = UiState(UiScreen.STAGE_CHOSEN)) -> Belief:
    return Belief(ui, UiBasis(UiSource.ASSUMED), FakeDomain())


def test_recognized_frame_syncs_the_ui_and_marks_it_seen():
    belief = start().update(sensed(1, UiState(UiScreen.STORY_STAGE_LIST)))

    assert belief.ui == LIST
    assert belief.ui_basis == UiBasis(UiSource.SEEN, 1)
    assert belief.current_still == window(1)


def test_unreadable_frame_has_no_ui():
    after = start(ON_MAP).update(sensed(5))

    assert after.ui is None
    assert after.ui_basis == UiBasis(UiSource.LOST, 5)
    assert after.current_still == window(5)


def test_locked_frame_has_the_lock_and_no_ui():
    seen = start().update(sensed(1, UiState(UiScreen.STORY_STAGE_LIST)))
    lock = Sensed(window(2), screen_lock=ScreenLock.ICON)
    locked = seen.update(lock)

    assert locked == replace(
        seen,
        ui=None,
        ui_basis=UiBasis(UiSource.LOST, 2),
        screen_lock=ScreenLock.ICON,
        history=(*seen.history, lock),
    )


def test_readable_frame_after_a_lock_clears_the_lock():
    locked = replace(start(), screen_lock=ScreenLock.DIM)
    after = locked.update(sensed(3, UiState(UiScreen.STORY_STAGE_LIST)))

    assert after.screen_lock is None


def test_passing_frame_has_the_passing_and_no_ui():
    seen = start().update(sensed(1, UiState(UiScreen.STORY_STAGE_LIST)))
    loading = Sensed(window(2), passing=Passing.WAIT)
    passing = seen.update(loading)

    assert passing == replace(
        seen,
        ui=None,
        ui_basis=UiBasis(UiSource.LOST, 2),
        passing=Passing.WAIT,
        history=(*seen.history, loading),
    )


def test_passing_frame_after_a_lock_clears_the_lock():
    locked = replace(start(), screen_lock=ScreenLock.ICON)
    after = locked.update(Sensed(window(2), passing=Passing.WAIT))

    assert after.screen_lock is None


def test_readable_frame_after_a_passing_frame_clears_the_passing():
    passing = replace(start(), passing=Passing.TAP_TO_CONTINUE)
    after = passing.update(sensed(3, UiState(UiScreen.STORY_STAGE_LIST)))

    assert after.passing is None
    assert after.ui == LIST


def test_every_sense_goes_into_the_history_in_time_order():
    senses = (
        sensed(1, LIST),
        Sensed(window(2), screen_lock=ScreenLock.ICON),
        Sensed(window(3), passing=Passing.WAIT),
        sensed(4),
    )
    belief = start()
    for item in senses:
        belief = belief.update(item)

    assert belief.history == senses


def test_screen_history_leaves_out_the_seen_screen_that_is_the_current_screen():
    history = (
        Sensed(window(1), UiScreen.STAGE_CHOSEN),
        Sensed(window(2), LIST.screen),
    )

    assert screen_history(replace(start(LIST), history=history)) == (UiScreen.STAGE_CHOSEN,)
    assert screen_history(replace(start(PREP), history=history)) == (
        UiScreen.STAGE_CHOSEN,
        LIST.screen,
    )


def test_screen_changes_keep_the_first_sense_of_each_screen_in_a_row():
    senses = (
        Sensed(window(1), LIST.screen),
        Sensed(window(2), LIST.screen),
        Sensed(window(3), PREP.screen),
        Sensed(window(4)),
        Sensed(window(5), LIST.screen),
    )

    assert screen_changes(replace(start(LIST), history=senses)) == (senses[0], senses[2], senses[4])


def test_current_elements_returns_latest_sensed_elements() -> None:
    assert start().current_elements == ()

    first = (ElementReading("notice_frame", None, (640, 162, 1720, 914)),)
    second = (ElementReading("notice_center_button", "go_home", (994, 784, 1372, 916)),)
    after_first = start().update(Sensed(window(1), UiScreen.DAY_CHANGE_NOTIFY, elements=first))
    after_second = after_first.update(
        Sensed(window(2), UiScreen.DAY_CHANGE_NOTIFY, elements=second)
    )

    assert after_first.current_elements == first
    assert after_second.current_elements == second
