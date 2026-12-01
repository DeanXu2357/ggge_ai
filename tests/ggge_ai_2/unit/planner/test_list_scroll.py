from __future__ import annotations

import numpy as np

from ggge_ai_2.planner.list_scroll import ListScroll
from ggge_ai_2.planner.weapon_skill_survey import ListDone, Scroll

HEIGHT = 688
CONTENT = (np.random.default_rng(7).random((1500, 300)) * 255).astype(np.uint8)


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
