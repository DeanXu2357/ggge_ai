from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.screenmodel.contract import (
    MapRequest,
    ModelElement,
    ModelReadingBlock,
    ModelScreen,
    ScrollStructure,
    SeenElement,
)


@dataclass(frozen=True)
class Need:
    element: ModelElement
    # None matches any content.
    content: str | None = None

    def met_by(self, seen: SeenElement) -> bool:
        return seen.element is self.element and (
            self.content is None or seen.content == self.content
        )


@dataclass(frozen=True)
class ScreenDefinition:
    screen: ModelScreen
    needs: tuple[Need, ...]
    # Other screens can show a blue or red area where the title band is, for example the
    # game title. So only the screens with the band give the phase.
    phase: bool = False
    auto: bool = False
    unit_list: bool = False
    map: MapRequest | None = None
    reading_blocks: frozenset[ModelReadingBlock] = frozenset()
    scroll: ScrollStructure | None = None
    # The elements other than the needs that the screen can show. None takes any element. With
    # a set, the frame is between this screen and another when it shows an element outside the
    # set, or when one needed element is absent.
    allows: frozenset[ModelElement] | None = None

    def matches(self, elements: Sequence[SeenElement]) -> bool:
        return all(any(need.met_by(seen) for seen in elements) for need in self.needs)

    def shows_only_allowed(self, elements: Sequence[SeenElement]) -> bool:
        if self.allows is None:
            return True
        known = self.allows | {need.element for need in self.needs}
        return all(seen.element in known for seen in elements)

    def in_transition(self, elements: Sequence[SeenElement]) -> bool:
        """Tell whether the frame is between this screen and another.

        A needed element with other content tells another screen, not a transition: for
        example the state tab against the ability tab.
        """
        if self.allows is None:
            return False
        if self.matches(elements):
            return not self.shows_only_allowed(elements)
        unmet = [need for need in self.needs if not any(need.met_by(seen) for seen in elements)]
        shown = {seen.element for seen in elements}
        return len(unmet) == 1 and unmet[0].element not in shown
