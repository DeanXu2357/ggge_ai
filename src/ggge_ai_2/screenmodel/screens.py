from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any, cast

from ggge_ai_2.screenmodel.contract import (
    MapRequest,
    ModelElement,
    ModelReadingBlock,
    ModelScreen,
    ScrollSection,
    ScrollStructure,
)
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition

SCREENS = Path(__file__).resolve().parents[3] / "assets" / "screen_model" / "screens.json"
FLAGS = ("phase", "auto", "unit_list")
SCREEN_KEYS = frozenset(
    {"screen", "needs", *FLAGS, "map", "reading_blocks", "scroll", "allows", "note"}
)
NEED_KEYS = frozenset({"element", "content"})
MAP_KEYS = frozenset({"chevrons"})
SCROLL_KEYS = frozenset({"sections", "required"})
SECTION_KEYS = frozenset({"name", "item"})

Raw = Mapping[str, Any]


class InvalidScreens(Exception):
    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = tuple(problems)


def load_definitions(path: Path) -> tuple[ScreenDefinition, ...]:
    data = json.loads(path.read_text(encoding="utf-8"))
    check_screens(data)
    return definitions_from_screens(data)


def check_screens(data: Raw) -> None:
    screens = {screen.value for screen in ModelScreen}
    elements = {element.value for element in ModelElement}
    reading_blocks = {block.value for block in ModelReadingBlock}
    names: list[str] = []
    problems: list[str] = []
    for raw in data["screens"]:
        name = raw.get("screen")
        names.append(name)
        if name not in screens:
            problems.append(f"'{name}' is not a ModelScreen")
        problems += [f"{name}: unknown key '{key}'" for key in sorted(raw.keys() - SCREEN_KEYS)]
        for need in raw.get("needs", ()):
            problems += [
                f"{name}: a need has the unknown key '{key}'"
                for key in sorted(need.keys() - NEED_KEYS)
            ]
            if need.get("element") not in elements:
                problems.append(f"{name}: '{need.get('element')}' is not a ModelElement")
            if "content" in need and not isinstance(need["content"], str):
                problems.append(f"{name}: the content of '{need.get('element')}' is not a string")
        if not raw.get("needs"):
            problems.append(f"{name}: has no needs")
        problems += [
            f"{name}: '{flag}' is not true or false"
            for flag in FLAGS
            if not isinstance(raw.get(flag, False), bool)
        ]
        if "map" in raw and (
            raw["map"].keys() != MAP_KEYS or not isinstance(raw["map"]["chevrons"], bool)
        ):
            problems.append(f"{name}: 'map' needs only 'chevrons', true or false")
        blocks = raw.get("reading_blocks", [])
        # isinstance on 'blocks' would narrow it to a list of unknown items, which pyright
        # strict rejects. The check reads the key again so that 'blocks' stays Any.
        if not isinstance(raw.get("reading_blocks", []), list):
            problems.append(f"{name}: 'reading_blocks' is not a list")
        else:
            problems += [
                f"{name}: '{block}' is not a ModelReadingBlock"
                for block in blocks
                if block not in reading_blocks
            ]
            problems += [
                f"{name}: '{block}' is in 'reading_blocks' more than one time"
                for block in sorted(set(blocks))
                if blocks.count(block) > 1
            ]
        problems += _check_allows(str(name), raw, elements)
        if "scroll" in raw:
            if not isinstance(raw["scroll"], Mapping):
                problems.append(f"{name}: 'scroll' is not an object")
            else:
                problems += _check_scroll(str(name), raw["scroll"])
    problems += [
        f"'{name}' has more than one definition"
        for name in sorted(screens)
        if names.count(name) > 1
    ]
    problems += [f"'{name}' has no definition" for name in sorted(screens - set(names))]
    problems += _check_blinking(data)
    if problems:
        raise InvalidScreens(problems)


def _check_allows(name: str, raw: Raw, elements: set[str]) -> list[str]:
    if "allows" not in raw:
        return []
    allows: Any = raw["allows"]
    if not isinstance(raw["allows"], list):
        return [f"{name}: 'allows' is not a list"]
    return [
        *(
            f"{name}: '{element}' is not a ModelElement"
            for element in allows
            if element not in elements
        ),
        *(
            f"{name}: '{element}' is in 'allows' more than one time"
            for element in sorted(set(allows))
            if allows.count(element) > 1
        ),
    ]


def _check_blinking(data: Raw) -> list[str]:
    blinking: Any = data.get("blinking_blocks", [])
    if not isinstance(data.get("blinking_blocks", []), list):
        return ["'blinking_blocks' is not a list"]
    known = {block.value for block in ModelReadingBlock}
    shown = {block for raw in data["screens"] for block in raw.get("reading_blocks", ())}
    return [
        *(
            f"'{block}' in 'blinking_blocks' is not a ModelReadingBlock"
            for block in blinking
            if block not in known
        ),
        *(
            f"'{block}' is in 'blinking_blocks' more than one time"
            for block in sorted(set(blinking))
            if blinking.count(block) > 1
        ),
        *(
            f"'{block}' in 'blinking_blocks' is in the 'reading_blocks' of no screen"
            for block in blinking
            if block in known and block not in shown
        ),
    ]


def definitions_from_screens(data: Raw) -> tuple[ScreenDefinition, ...]:
    return tuple(_definition(raw) for raw in data["screens"])


def _definition(raw: Raw) -> ScreenDefinition:
    needs = tuple(Need(ModelElement(need["element"]), need.get("content")) for need in raw["needs"])
    return ScreenDefinition(
        ModelScreen(raw["screen"]),
        needs,
        phase=raw.get("phase", False),
        auto=raw.get("auto", False),
        unit_list=raw.get("unit_list", False),
        map=None if "map" not in raw else MapRequest(chevrons=raw["map"]["chevrons"]),
        reading_blocks=frozenset(
            ModelReadingBlock(block) for block in raw.get("reading_blocks", ())
        ),
        scroll=_scroll(raw["scroll"]) if "scroll" in raw else None,
        allows=(
            None
            if "allows" not in raw
            else frozenset(ModelElement(element) for element in raw["allows"])
        ),
    )


def _check_scroll(name: str, scroll: Raw) -> list[str]:
    problems = [
        f"{name}: 'scroll' has unknown key '{key}'" for key in sorted(scroll.keys() - SCROLL_KEYS)
    ]
    raw_sections: Any = scroll.get("sections")
    entries = cast(list[Any], raw_sections) if isinstance(raw_sections, list) else []
    if not entries or not all(
        isinstance(section, Mapping)
        and frozenset(cast(Raw, section)) == SECTION_KEYS
        and all(isinstance(cast(Raw, section)[key], str) for key in SECTION_KEYS)
        for section in entries
    ):
        return [
            *problems,
            f"{name}: 'scroll.sections' must be a non-empty list of objects with"
            " a 'name' and an 'item'",
        ]
    sections: list[str] = [cast(Raw, section)["name"] for section in entries]
    if len(set(sections)) != len(sections):
        problems.append(f"{name}: 'scroll.sections' has duplicate sections")
    if "required" in scroll:
        required: Any = scroll["required"]
        if not isinstance(scroll["required"], list) or not all(
            isinstance(item, str) for item in required
        ):
            problems.append(f"{name}: 'scroll.required' must be a list of strings")
        else:
            problems += [
                f"{name}: 'scroll.required' contains unknown section '{item}'"
                for item in required
                if item not in sections
            ]
    return problems


def _scroll(raw: Raw) -> ScrollStructure:
    return ScrollStructure(
        sections=tuple(
            ScrollSection(section["name"], section["item"]) for section in raw["sections"]
        ),
        required=tuple(raw.get("required", ())),
    )


@cache
def scroll_structures(path: Path = SCREENS) -> Mapping[ModelScreen, ScrollStructure]:
    """Return the declared scroll structure of each scrollable screen in 'path'."""
    return {
        definition.screen: definition.scroll
        for definition in load_definitions(path)
        if definition.scroll is not None
    }


def scroll_structure(screen: ModelScreen, path: Path = SCREENS) -> ScrollStructure:
    """Return the declared scroll structure of 'screen'."""
    return scroll_structures(path)[screen]


@cache
def blinking_blocks(path: Path = SCREENS) -> frozenset[ModelReadingBlock]:
    """Return the reading blocks whose values blink, so that one frame can show a dim value."""
    data = json.loads(path.read_text(encoding="utf-8"))
    check_screens(data)
    return frozenset(ModelReadingBlock(block) for block in data.get("blinking_blocks", ()))
