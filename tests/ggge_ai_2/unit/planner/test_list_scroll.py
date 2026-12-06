from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

import numpy as np

from ggge_ai_2.belief.contract import SectionSlice
from ggge_ai_2.planner.list_scroll import (
    ListDone,
    ListScroll,
    Scroll,
    SectionedScroll,
    list_shift,
)
from ggge_ai_2.screenmodel.contract import ScrollSection, ScrollStructure

HEIGHT = 688
CONTENT = (np.random.default_rng(7).random((1500, 300)) * 255).astype(np.uint8)


class _Section(StrEnum):
    FIRST = "first"
    SECOND = "second"
    THIRD = "third"


@dataclass(frozen=True)
class _Item:
    top: int
    column: int
    value: int | None


def test_a_list_that_still_moves_at_the_scroll_limit_is_not_done() -> None:
    scroll = ListScroll()
    scroll.observe(CONTENT[:HEIGHT], True, 0)

    for index in range(1, ListScroll.MAX_SCROLLS + 1):
        assert scroll.next() == Scroll()
        scroll.observe(CONTENT[index * 10 : index * 10 + HEIGHT], False, index)

    assert scroll.next() == ListDone()
    assert not scroll.done
    assert scroll.failure == "the list end does not show"


def test_a_list_that_stops_at_the_last_scroll_is_done() -> None:
    scroll = ListScroll()
    scroll.observe(CONTENT[:HEIGHT], True, 0)

    for index in range(1, ListScroll.MAX_SCROLLS + 1):
        assert scroll.next() == Scroll()
        row = min(index, ListScroll.MAX_SCROLLS - 1) * 10
        scroll.observe(CONTENT[row : row + HEIGHT], False, index)

    assert scroll.next() == ListDone()
    assert scroll.done and scroll.failure is None


def test_list_shift_does_not_alias_repeated_identical_sections_222_rows_apart() -> None:
    # Mimic unit (2, 2): two identical series cards spaced 222 rows apart with light noise,
    # shifted by a non-multiple-of-4 scroll (273 rows) so 4x4 coarse search used to alias.
    rng = np.random.default_rng(19)
    canvas = np.full((1400, 320), 210, dtype=np.uint8)
    card = rng.integers(30, 190, (160, 260), dtype=np.uint8)
    canvas[200:360, 30:290] = card
    canvas[422:582, 30:290] = card
    canvas[644:804, 30:290] = rng.integers(40, 200, (160, 260), dtype=np.uint8)
    canvas[866:1026, 30:290] = rng.integers(40, 200, (160, 260), dtype=np.uint8)
    previous = canvas[0:HEIGHT].copy()
    current = canvas[273 : 273 + HEIGHT].copy()

    assert list_shift(previous, current) == 273


def test_list_shift_prefers_larger_overlap_on_exact_periodic_tie() -> None:
    rng = np.random.default_rng(23)
    period = rng.integers(20, 220, (222, 300), dtype=np.uint8)
    canvas = np.tile(period, (6, 1))
    previous = canvas[0:HEIGHT].copy()
    current = canvas[111 : 111 + HEIGHT].copy()

    assert list_shift(previous, current) == 111


def test_list_shift_uses_header_anchor_even_when_periodic_pattern_would_tie_closer_to_zero() -> (
    None
):
    rng = np.random.default_rng(29)
    period = rng.integers(20, 220, (222, 300), dtype=np.uint8)
    canvas = np.tile(period, (6, 1))
    previous = canvas[0:HEIGHT].copy()
    current = canvas[222 : 222 + HEIGHT].copy()

    assert list_shift(previous, current, anchor=222) == 222


def test_sectioned_scroll_uses_header_anchor_and_assigns_headless_slices_to_prior_section() -> None:
    rng = np.random.default_rng(31)
    period = rng.integers(20, 220, (222, 300), dtype=np.uint8)
    canvas = np.tile(period, (6, 1))
    structure = ScrollStructure(
        sections=tuple(ScrollSection(name, "item") for name in ("first", "second", "third")),
        required=("first", "second", "third"),
    )
    scroll: SectionedScroll[_Section, _Item] = SectionedScroll(structure, _Section)

    def observe(offset: int, slices: tuple[SectionSlice[_Section, _Item], ...], seq: int) -> bool:
        return scroll.observe(
            slices,
            canvas[offset : offset + HEIGHT].copy(),
            seq,
            top_of=lambda item: item.top,
            key_of=lambda item: item.column,
            shift_by=lambda item, shift: replace(item, top=item.top + shift),
            resolve=lambda a, b: a if b.value is None or a.value == b.value else None,
        )

    # Frame 0: FIRST@100, SECOND@322. Frame 1 scrolls +222 so SECOND moves to 100 and THIRD@322.
    # Without UI header anchoring, the periodic canvas would alias to shift 0 instead of +222.
    assert observe(
        0,
        (
            SectionSlice(_Section.FIRST, 100, (_Item(150, 0, 1),)),
            SectionSlice(_Section.SECOND, 322, (_Item(372, 0, 2),)),
        ),
        1,
    )
    assert scroll.next() == Scroll()
    assert observe(
        222,
        (
            SectionSlice(None, None, (_Item(50, 0, 1),)),
            SectionSlice(_Section.SECOND, 100, (_Item(150, 0, 2),)),
            SectionSlice(_Section.THIRD, 322, (_Item(372, 0, 3),)),
        ),
        2,
    )
    assert scroll.offset == 222
    assert scroll.next() == Scroll()
    assert observe(
        222,
        (
            SectionSlice(_Section.SECOND, 100, (_Item(150, 0, 2),)),
            SectionSlice(_Section.THIRD, 322, (_Item(372, 0, 3),)),
        ),
        3,
    )
    assert scroll.next() == ListDone()
    assert scroll.done
    assert scroll.header_order_error() is None
    assert scroll.missing_required_header() is None
    assert scroll.items_in(_Section.FIRST) == (_Item(150, 0, 1), _Item(272, 0, 1))
    assert scroll.items_in(_Section.SECOND) == (_Item(372, 0, 2),)
    assert scroll.items_in(_Section.THIRD) == (_Item(594, 0, 3),)
