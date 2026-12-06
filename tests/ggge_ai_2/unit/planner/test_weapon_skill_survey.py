from __future__ import annotations

import numpy as np

from ggge_ai_2.belief.contract import (
    Cut,
    DamageType,
    EmptyMark,
    ListHeader,
    ListSection,
    SkillCard,
    TextCrop,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
    WeaponSkillList,
)
from ggge_ai_2.planner.list_scroll import ListDone, ListScroll, Scroll, ScrollUp, list_shift
from ggge_ai_2.planner.weapon_skill_survey import ListSurvey, TapCard
from ggge_ai_2.screenmodel.contract import ScrollSection, ScrollStructure

HEIGHT = 688
RNG = np.random.default_rng(7)
CONTENT = (RNG.random((2400, 300)) * 255).astype(np.uint8)
TOP = 222


def view(offset: int) -> np.ndarray:
    return CONTENT[offset : offset + HEIGHT].copy()


def crop() -> TextCrop:
    return TextCrop(np.zeros((30, 300, 3), np.uint8))


def skill(top: int, level: int | None = 1, sp: int | None = 5) -> SkillCard:
    return SkillCard(top, top + 217, level, sp, crop(), crop())


def info(power: int, en: int, rng: str = "1-2") -> WeaponInfo:
    return WeaponInfo(
        level=5,
        ex=False,
        categories=frozenset({WeaponCategory.MELEE}),
        range=rng,
        power=power,
        en=en,
        hit=100,
        critical=5,
        ammo=None,
        damage_types=frozenset({DamageType.BEAM}),
        target=None,
        grid=None,
        name=crop(),
        effect=crop(),
        core=None,
        limit=None,
    )


def listing(
    offset: int,
    headers: tuple[ListHeader, ...] = (),
    weapons: tuple[WeaponCard, ...] = (),
    skills: tuple[SkillCard, ...] = (),
    empty: tuple[EmptyMark, ...] = (),
) -> WeaponSkillList:
    items = sorted((*headers, *weapons, *skills, *empty), key=lambda item: item.top)
    return WeaponSkillList(tuple(items), view(offset))


def test_the_shift_of_two_views_is_the_scroll_between_them() -> None:
    assert list_shift(view(0), view(293)) == 293
    assert list_shift(view(293), view(293)) == 0


def test_two_views_of_different_lists_give_no_shift() -> None:
    other = (RNG.random((HEIGHT, 300)) * 255).astype(np.uint8)

    assert list_shift(view(0), other) is None


def test_the_survey_taps_each_whole_weapon_card_once_then_scrolls() -> None:
    survey = ListSurvey()
    first = listing(
        0,
        headers=(ListHeader(ListSection.WEAPONS, 243),),
        weapons=(WeaponCard(293, 518, "MAP", 4200, 54), WeaponCard(531, 756, "MAP", 4560, 54)),
    )

    survey.observe(first, 1)
    assert survey.next() == TapCard((293 + 518) // 2)
    survey.observe_info(info(4200, 54, "MAP"))
    survey.observe(first, 2)
    assert survey.next() == TapCard((531 + 756) // 2)
    survey.observe_info(info(4560, 54, "MAP"))
    survey.observe(first, 3)
    assert survey.next() == Scroll()


def test_a_scroll_that_moves_nothing_ends_the_list() -> None:
    survey = ListSurvey()
    headers = (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.PILOT_SKILLS, 300))
    end = listing(0, headers=headers, skills=(skill(340),))

    survey.observe(end, 1)
    assert survey.next() == Scroll()
    survey.observe(end, 2)

    assert survey.next() == ListDone()
    result = survey.result()
    assert result is not None and len(result.pilot_skills) == 1


def test_a_list_that_still_moves_at_the_scroll_limit_stays_unread() -> None:
    survey = ListSurvey()
    survey.observe(listing(0, headers=(ListHeader(ListSection.WEAPONS, 243),)), 0)

    for index in range(1, ListScroll.MAX_SCROLLS + 1):
        assert survey.next() == Scroll()
        survey.observe(listing(index * 10), index)

    assert survey.next() == ListDone()
    assert survey.result() is None
    assert survey.failure == "the list end does not show"


def test_the_same_card_in_two_frames_is_one_item_and_two_cards_of_one_name_stay_two() -> None:
    survey = ListSurvey()
    weapons = ListHeader(ListSection.WEAPONS, 243)
    survey.observe(listing(0, (weapons,), (WeaponCard(293, 518, "MAP", 4200, 54),)), 1)
    survey.next()
    survey.observe_info(info(4200, 54, "MAP"))
    survey.observe(listing(0, (weapons,), (WeaponCard(293, 518, "MAP", 4200, 54),)), 2)
    assert survey.next() == Scroll()
    # The list moved up by 293 rows: the first card is gone, a card of the same name shows.
    survey.observe(listing(293, (), (WeaponCard(400, 625, "3-5", 4800, 28),)), 3)
    assert survey.next() == TapCard((400 + 625) // 2)
    survey.observe_info(info(4800, 28, "3-5"))
    survey.observe(listing(293, (), (WeaponCard(400, 625, "3-5", 4800, 28),)), 4)
    survey.next()
    survey.observe(listing(293, (), (WeaponCard(400, 625, "3-5", 4800, 28),)), 5)

    result = survey.result()
    assert result is not None
    assert [(item.card.range, item.card.power) for item in result.weapons] == [
        ("MAP", 4200),
        ("3-5", 4800),
    ]
    assert [item.position for item in result.weapons] == [293, 693]
    assert all(item.info is not None for item in result.weapons)


def test_skills_take_the_section_of_the_header_above_them() -> None:
    survey = ListSurvey()
    survey.observe(
        listing(
            0,
            (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.MECH_SKILLS, 600)),
            (),
            (skill(650, None, None),),
        ),
        1,
    )
    survey.next()
    survey.observe(listing(293, (ListHeader(ListSection.PILOT_SKILLS, 500),), (), (skill(540),)), 2)
    survey.next()
    survey.observe(listing(293, (), (), (skill(540),)), 3)

    result = survey.result()
    assert result is not None
    assert [item.position for item in result.mech_skills] == [650]
    assert [item.position for item in result.pilot_skills] == [833]


def test_an_info_that_differs_from_its_card_is_dropped() -> None:
    survey = ListSurvey()
    weapons = ListHeader(ListSection.WEAPONS, 243)
    card = WeaponCard(293, 518, "MAP", 4200, 54)
    survey.observe(listing(0, (weapons,), (card,)), 1)
    survey.next()
    survey.observe_info(info(4560, 54, "MAP"))
    survey.observe(listing(0, (weapons,), (card,)), 2)
    survey.next()
    survey.observe(listing(0, (weapons,), (card,)), 3)

    result = survey.result()
    assert result is not None and result.weapons[0].info is None


def test_a_tap_that_opens_no_info_is_not_tapped_again() -> None:
    survey = ListSurvey()
    weapons = ListHeader(ListSection.WEAPONS, 243)
    card = WeaponCard(293, 518, "MAP", 4200, 54)
    survey.observe(listing(0, (weapons,), (card,)), 1)
    assert isinstance(survey.next(), TapCard)

    survey.observe(listing(0, (weapons,), (card,)), 2)

    assert survey.next() == Scroll()


def test_a_first_frame_without_the_weapons_header_scrolls_up_to_the_top() -> None:
    survey = ListSurvey()
    weapons = ListHeader(ListSection.WEAPONS, 243)
    card = WeaponCard(293, 518, "MAP", 4200, 54)

    survey.observe(listing(293, (), (WeaponCard(400, 625, "3-5", 4800, 28),)), 1)
    assert survey.next() == ScrollUp()
    survey.observe(listing(0, (weapons,), (card,)), 2)
    assert survey.next() == ScrollUp()
    survey.observe(listing(0, (weapons,), (card,)), 3)

    assert survey.next() == TapCard((293 + 518) // 2)
    survey.observe_info(info(4200, 54, "MAP"))
    survey.observe(listing(0, (weapons,), (card,)), 4)
    assert survey.next() == Scroll()
    survey.observe(listing(0, (weapons,), (card,)), 5)
    assert survey.next() == ListDone()
    result = survey.result()
    assert result is not None
    assert [item.card.range for item in result.weapons] == ["MAP"]


def test_a_frame_that_registers_with_no_shift_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    survey.observe(listing(0, (ListHeader(ListSection.WEAPONS, 243),)), 1)
    survey.next()
    other = WeaponSkillList((), (RNG.random((HEIGHT, 300)) * 255).astype(np.uint8))

    survey.observe(other, 2)

    assert survey.next() == ListDone()
    assert survey.result() is None


def test_a_card_that_two_frames_read_in_two_ways_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    headers = (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.PILOT_SKILLS, 270))
    survey.observe(listing(0, headers, (), (skill(293, 1, 5),)), 1)
    survey.next()

    survey.observe(listing(0, headers, (), (skill(293, 4, 5),)), 2)

    assert survey.next() == ListDone()
    assert survey.result() is None


def test_one_frame_is_observed_once() -> None:
    survey = ListSurvey()
    headers = (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.PILOT_SKILLS, 270))
    first = listing(0, headers, (), (skill(300),))

    survey.observe(first, 1)
    survey.observe(first, 1)

    assert survey.next() == Scroll()
    survey.observe(first, 2)
    assert survey.next() == ListDone()


def test_a_card_with_an_unread_value_takes_the_value_of_another_frame() -> None:
    survey = ListSurvey()
    weapons = ListHeader(ListSection.WEAPONS, 243)
    survey.observe(listing(0, (weapons,), (WeaponCard(293, 518, "MAP", 4200, None),)), 1)
    survey.next()
    survey.observe_info(info(4200, 54, "MAP"))

    survey.observe(listing(0, (weapons,), (WeaponCard(293, 518, "MAP", 4200, 54),)), 2)

    result = survey.result()
    assert result is not None
    assert result.weapons[0].card.en == 54
    assert result.weapons[0].info is not None


def test_an_unread_list_tells_why() -> None:
    no_shift = ListSurvey()
    no_shift.observe(listing(0, (ListHeader(ListSection.WEAPONS, 243),)), 1)
    no_shift.next()
    no_shift.observe(WeaponSkillList((), (RNG.random((HEIGHT, 300)) * 255).astype(np.uint8)), 2)
    conflict = ListSurvey()
    headers = (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.PILOT_SKILLS, 270))
    conflict.observe(listing(0, headers, (), (skill(293, 1, 5),)), 1)
    conflict.next()
    conflict.observe(listing(0, headers, (), (skill(293, 4, 5),)), 2)

    assert no_shift.failure == "a frame does not register with the frame before"
    assert conflict.failure == "one card reads in two ways"
    assert ListSurvey().failure is None


def _finish(survey: ListSurvey, frame: WeaponSkillList) -> None:
    survey.observe(frame, 1)
    while isinstance(survey.next(), TapCard):
        survey.observe(frame, 2)
    survey.observe(frame, 3)
    assert survey.next() == ListDone()


def test_out_of_order_section_headers_leave_the_list_unread() -> None:
    survey = ListSurvey()
    headers = (
        ListHeader(ListSection.WEAPONS, 243),
        ListHeader(ListSection.PILOT_SKILLS, 300),
        ListHeader(ListSection.MECH_SKILLS, 400),
    )

    _finish(survey, listing(0, headers))

    assert survey.failure == "section headers are out of order"
    assert survey.result() is None


def test_a_card_above_all_headers_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    frame = listing(
        0,
        (ListHeader(ListSection.WEAPONS, 400),),
        (),
        (skill(230),),
    )

    _finish(survey, frame)

    assert survey.failure == "a card shows no header above it"
    assert survey.result() is None


def test_a_weapon_card_outside_the_weapons_section_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    headers = (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.MECH_SKILLS, 300))
    frame = listing(0, headers, (WeaponCard(340, 560, "1-2", 4000, 20),))

    _finish(survey, frame)

    assert survey.failure == "a weapon card is in the mech_skills section"
    assert survey.result() is None


def test_a_skill_card_in_the_weapons_section_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    frame = listing(0, (ListHeader(ListSection.WEAPONS, 243),), (), (skill(300),))

    _finish(survey, frame)

    assert survey.failure == "a skill card is in the weapons section"
    assert survey.result() is None


def test_the_screen_model_tells_which_kind_of_card_each_section_holds() -> None:
    sections = (("weapons", "skill"), ("mech_skills", "skill"), ("pilot_skills", "skill"))
    survey = ListSurvey(ScrollStructure(tuple(ScrollSection(*pair) for pair in sections)))
    frame = listing(0, (ListHeader(ListSection.WEAPONS, 243),), (), (skill(300),))

    _finish(survey, frame)

    assert survey.failure is None


def test_a_section_that_shows_none_and_a_card_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    headers = (
        ListHeader(ListSection.WEAPONS, 243),
        ListHeader(ListSection.MECH_SKILLS, 300),
        ListHeader(ListSection.PILOT_SKILLS, 700),
    )
    frame = listing(0, headers, (), (skill(450),), (EmptyMark(383, 412),))

    _finish(survey, frame)

    assert survey.failure == "a section shows '無' and a card"
    assert survey.result() is None


def test_a_cut_weapon_card_is_neither_tapped_nor_kept() -> None:
    survey = ListSurvey()
    cards = (
        WeaponCard(293, 518, "MAP", 4200, 54),
        WeaponCard(531, 908, None, None, None, Cut.BOTTOM),
    )
    first = listing(0, (ListHeader(ListSection.WEAPONS, 243),), cards)

    survey.observe(first, 1)
    assert survey.next() == TapCard((293 + 518) // 2)
    survey.observe_info(info(4200, 54, "MAP"))
    survey.observe(first, 2)
    assert survey.next() == Scroll()
    survey.observe(first, 3)
    survey.next()

    result = survey.result()
    assert result is not None
    assert [item.position for item in result.weapons] == [293]


def test_one_header_read_in_two_ways_leaves_the_list_unread() -> None:
    survey = ListSurvey()
    first = listing(
        0, (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.MECH_SKILLS, 350))
    )
    second = listing(
        0, (ListHeader(ListSection.WEAPONS, 243), ListHeader(ListSection.PILOT_SKILLS, 350))
    )

    survey.observe(first, 1)
    survey.next()
    survey.observe(second, 2)

    assert survey.next() == ListDone()
    assert survey.failure == "one header reads in two ways"
    assert survey.result() is None
