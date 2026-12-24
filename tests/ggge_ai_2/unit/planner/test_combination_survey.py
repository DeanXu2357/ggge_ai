from __future__ import annotations

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    ModifierEffects,
    ModifierEffectState,
    TextCrop,
    slice_by_headers,
)
from ggge_ai_2.planner.combination_survey import CombinationSurvey, SurveyedCombination
from ggge_ai_2.planner.list_scroll import ListDone, Scroll, ScrollUp

HEIGHT = 688
TOP = 222
CONTENT = (np.random.default_rng(5).random((2400, 300)) * 255).astype(np.uint8)
NO_EFFECT = ModifierEffects(ModifierEffectState.NONE, np.zeros((4, 4, 3), np.uint8))
HEADERS = {
    CombinationSection.MODIFIER_EFFECTS: 246,
    CombinationSection.MECH_TAGS: 391,
    CombinationSection.PILOT_TAGS: 606,
    CombinationSection.MECH_SERIES: 822,
    CombinationSection.PILOT_SERIES: 1045,
}
# The list row and the column of each element of the whole list.
TAGS = ((441, 0), (441, 1), (441, 2), (494, 0), (656, 0), (656, 1))
SERIES = ((867, 0), (867, 1), (1090, 0))


def crop() -> TextCrop:
    return TextCrop(np.zeros((30, 300, 3), np.uint8))


def frame(
    offset: int,
    headers: dict[CombinationSection, int] = HEADERS,
    tags: tuple[tuple[int, int], ...] = TAGS,
    series: tuple[tuple[int, int], ...] = SERIES,
    mark: bool | None = False,
    effects: ModifierEffects | None = NO_EFFECT,
    low_confidence: bool = False,
) -> CombinationInfo:
    """Return what a frame shows of the whole list at this scroll."""

    def shown(top: int, rows: int) -> bool:
        return TOP <= top - offset and top - offset + rows <= TOP + HEIGHT

    items: tuple[CombinationTag | CombinationSeries, ...] = (
        *(CombinationTag(t - offset, c, crop(), mark) for t, c in tags if shown(t, 37)),
        *(CombinationSeries(t - offset, c, crop()) for t, c in series if shown(t, 158)),
    )
    return CombinationInfo(
        slice_by_headers(
            tuple((s, top - offset) for s, top in headers.items() if shown(top, 33)),
            items,
            lambda item: item.top,
        ),
        effects if offset == 0 else None,
        CONTENT[offset : offset + HEIGHT].copy(),
        low_confidence,
    )


def run(*frames: CombinationInfo) -> CombinationSurvey:
    survey = CombinationSurvey()
    for seq, info in enumerate((*frames, frames[-1])):
        survey.observe(info, seq)
        survey.next()
    return survey


def whole() -> CombinationSurvey:
    return run(frame(0), frame(290), frame(400))


def result(survey: CombinationSurvey) -> SurveyedCombination:
    found = survey.result()
    assert found is not None, survey.failure
    return found


def test_the_frames_give_the_elements_of_each_section_once() -> None:
    found = result(whole())

    assert [(tag.top, tag.column) for tag in found.mech_tags] == list(TAGS[:4])
    assert [(tag.top, tag.column) for tag in found.pilot_tags] == list(TAGS[4:])
    assert [(item.top, item.column) for item in found.mech_series] == list(SERIES[:2])
    assert [(item.top, item.column) for item in found.pilot_series] == list(SERIES[2:])
    assert found.modifier_effects is NO_EFFECT


def test_a_first_frame_without_the_top_header_scrolls_up_first() -> None:
    survey = CombinationSurvey()

    survey.observe(frame(290), 1)
    assert survey.next() == ScrollUp()
    survey.observe(frame(0), 2)
    assert survey.next() == ScrollUp()
    survey.observe(frame(0), 3)

    assert survey.next() == Scroll()


def test_the_survey_is_done_when_the_list_stops() -> None:
    survey = whole()

    assert survey.finished and survey.next() == ListDone()


def test_an_unread_mark_takes_the_mark_of_another_frame() -> None:
    survey = run(
        frame(0, mark=None), frame(200, mark=True), frame(290, mark=None), frame(400, mark=True)
    )

    marks = {(tag.top, tag.column): tag.applied_bonus for tag in result(survey).mech_tags}
    assert marks[(441, 0)] is True


def test_a_mark_that_two_frames_read_in_two_ways_leaves_the_tab_unread() -> None:
    survey = run(frame(0, mark=False), frame(200, mark=True))

    assert survey.result() is None
    assert survey.failure == "one tag reads in two ways"


# The list top needs the first header, so a list without it never starts.
@pytest.mark.parametrize("section", list(HEADERS)[1:])
def test_a_section_without_its_header_leaves_the_tab_unread(section: CombinationSection) -> None:
    headers = {name: top for name, top in HEADERS.items() if name is not section}
    frames = [frame(offset, headers=headers) for offset in (0, 290, 400)]

    survey = run(*frames)

    assert survey.result() is None
    assert survey.failure == f"no header of {section.value}"


def test_a_gap_in_a_row_of_tags_leaves_the_tab_unread() -> None:
    tags = tuple(tag for tag in TAGS if tag != (441, 1))

    survey = run(*(frame(offset, tags=tags) for offset in (0, 290, 400)))

    assert survey.result() is None
    assert survey.failure == "mech_tags misses an item"


def test_a_short_row_above_another_row_leaves_the_tab_unread() -> None:
    tags = tuple(tag for tag in TAGS if tag != (441, 2))

    survey = run(*(frame(offset, tags=tags) for offset in (0, 290, 400)))

    assert survey.result() is None
    assert survey.failure == "mech_tags misses an item"


def test_a_confident_empty_section_returns_empty_tuple() -> None:
    survey = run(*(frame(offset, tags=TAGS[:4]) for offset in (0, 290, 400)))

    found = result(survey)
    assert found.pilot_tags == ()
    assert [(tag.top, tag.column) for tag in found.mech_tags] == list(TAGS[:4])


def test_a_low_confidence_frame_is_ignored_and_collection_continues() -> None:
    # Frame at offset 290 has low_confidence and a conflicting mark; it must not be adopted.
    survey = run(
        frame(0),
        frame(290, mark=True, low_confidence=True),
        frame(290),
        frame(400),
    )

    found = result(survey)
    assert [(tag.top, tag.column) for tag in found.mech_tags] == list(TAGS[:4])
    assert all(tag.applied_bonus is False for tag in found.mech_tags)


def test_repeated_low_confidence_frames_end_the_survey_unread() -> None:
    survey = CombinationSurvey()
    for seq in range(1, CombinationSurvey.MAX_LOW_CONFIDENCE):
        survey.observe(frame(0, low_confidence=True), seq)
        assert not survey.finished
        assert survey.next() == Scroll()

    survey.observe(frame(0, low_confidence=True), CombinationSurvey.MAX_LOW_CONFIDENCE)
    assert survey.finished
    assert survey.next() == ListDone()
    assert survey.result() is None
    assert survey.failure == "low confidence combination info"


def test_an_unread_modifier_effect_section_leaves_the_tab_unread() -> None:
    survey = run(*(frame(offset, effects=None) for offset in (0, 290, 400)))

    assert survey.result() is None
    assert survey.failure == "modifier_effects is unread"
