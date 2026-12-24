from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.screenmodel.contract import (
    ModelAutoMode,
    ModelElement,
    ModelPhase,
    ModelUnitList,
    ScreenJudgment,
    SeenElement,
)
from ggge_ai_2.screenmodel.definition import ScreenDefinition


@dataclass(frozen=True)
class DefinitionScreenModel:
    definitions: tuple[ScreenDefinition, ...]

    def judge(self, elements: Sequence[SeenElement]) -> ScreenJudgment:
        matched = [definition for definition in self.definitions if definition.matches(elements)]
        allowed = [definition for definition in matched if definition.shows_only_allowed(elements)]
        found = allowed[0] if len(allowed) == 1 else None
        transition = not allowed and any(
            definition.in_transition(elements) for definition in self.definitions
        )
        auto = _auto(elements) if found is not None and found.auto else None
        auto_unread = found is not None and found.auto and auto is None
        return ScreenJudgment(
            screen=None if found is None else found.screen,
            matched=frozenset(definition.screen for definition in matched),
            phase=_phase(elements) if found is not None and found.phase else None,
            turn=None if found is None else _turn(elements),
            auto=auto,
            unit_list=_unit_list(elements) if found is not None and found.unit_list else None,
            occlusion=tuple(seen.box for seen in elements),
            map=None if found is None else found.map,
            reading_blocks=frozenset() if found is None else found.reading_blocks,
            scroll=None if found is None else found.scroll,
            transition=transition,
            auto_unread=auto_unread,
        )


def _content(elements: Sequence[SeenElement], element: ModelElement) -> str | None:
    return next(
        (seen.content for seen in elements if seen.element is element and seen.content is not None),
        None,
    )


def _phase(elements: Sequence[SeenElement]) -> ModelPhase | None:
    content = _content(elements, ModelElement.TITLE_BAND)
    return None if content is None else ModelPhase(content)


def _auto(elements: Sequence[SeenElement]) -> ModelAutoMode | None:
    content = _content(elements, ModelElement.AUTO_KEY)
    return None if content is None else ModelAutoMode(content)


def _unit_list(elements: Sequence[SeenElement]) -> ModelUnitList | None:
    content = _content(elements, ModelElement.UNIT_LIST_BUTTON)
    return None if content is None else ModelUnitList(content)


def _turn(elements: Sequence[SeenElement]) -> int | None:
    content = _content(elements, ModelElement.TURN_BOX)
    return None if content is None else int(content)
