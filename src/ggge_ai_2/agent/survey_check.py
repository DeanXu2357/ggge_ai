"""Find the required data of docs/spec/battle-input-data.md that a survey did not read."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations

from ggge_ai_2.cells import WorldCell
from ggge_ai_2.planner.unit_gaps import Gap
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    SortieUnit,
    StageAbility,
    StageCombination,
    UnitDetail,
)

UNREAD_TEXT = "the text reader gave no text"
UNREAD_MARK = "the mark is unread"
UNREAD_NAME = "the text reader gave no chinese name"
# Two short tags that differ in one character can be two tags, such as '主角' and '配角'.
SIMILAR_LENGTH = 4
SIMILAR_RATIO = 0.8


@dataclass(frozen=True)
class Missing:
    # The anchor cell of the unit, or None for the map.
    unit: WorldCell | None
    field: str
    reason: str
    # The last frame of the visit of the unit, or None when no frame belongs to the field.
    frame_seq: int | None = None


def missing_data(
    units: Mapping[WorldCell, UnitDetail],
    sortie: Sequence[SortieUnit],
    gaps: Mapping[WorldCell, Sequence[Gap]],
    terrain: Mapping[WorldCell, CellTerrain],
    columns: int,
    rows: int,
    terrain_unread: Mapping[WorldCell, str],
) -> tuple[Missing, ...]:
    """Return each required value that is missing. The data is complete when it is empty.

    'units' holds the units of the stage, and 'gaps' what the visits did not read from the
    screen. 'gaps' reports an unread list, so this function checks only the text in the lists
    that the survey read.
    """
    return tuple(_missing(units, sortie, gaps, terrain, columns, rows, terrain_unread))


def _missing(
    units: Mapping[WorldCell, UnitDetail],
    sortie: Sequence[SortieUnit],
    gaps: Mapping[WorldCell, Sequence[Gap]],
    terrain: Mapping[WorldCell, CellTerrain],
    columns: int,
    rows: int,
    terrain_unread: Mapping[WorldCell, str],
) -> Iterator[Missing]:
    for row in range(rows):
        for column in range(columns):
            cell = WorldCell((column, row))
            if cell not in terrain:
                reason = terrain_unread.get(cell, "the survey has no terrain")
                yield Missing(None, f"terrain ({column}, {row})", reason)
    for anchor, found in sorted(gaps.items()):
        yield from (Missing(anchor, gap.field, gap.reason, gap.frame_seq) for gap in found)
    for unit in sortie:
        if unit.faction is None:
            yield Missing(unit.pos, "faction", f"the faction label is {unit.label}")
    details = [*units.items(), *((unit.pos, unit.detail) for unit in sortie)]
    for anchor, detail in details:
        yield from (Missing(anchor, name, reason) for name, reason in _texts(detail))


def _texts(detail: UnitDetail) -> Iterator[tuple[str, str]]:
    """Return each unread text. An empty text is a section that the page does not show."""
    for index, weapon in enumerate(detail.weapons or ()):
        for name in ("name", "effect", "core", "limit"):
            # 'ex' is None only without the '武裝詳情' page. The visit reports that page.
            if getattr(weapon, name) is None and weapon.ex is not None:
                yield f"weapons[{index}].{name}", UNREAD_TEXT
    for block in ("mech_skills", "pilot_skills", "optional_parts", "mech_properties"):
        for index, item in enumerate(getattr(detail, block) or ()):
            for name in ("name", "description"):
                if getattr(item, name) is None:
                    yield f"{block}[{index}].{name}", UNREAD_TEXT
    for block in ("mech_abilities", "pilot_abilities"):
        for index, ability in enumerate(getattr(detail, block) or ()):
            yield from _ability(f"{block}[{index}]", ability)
    if detail.names is not None:
        for name in ("mech", "pilot"):
            if getattr(detail.names, name) is None:
                yield f"names.{name}", UNREAD_TEXT
    if detail.combination is not None:
        yield from _combination(detail.combination)


def _ability(place: str, ability: StageAbility) -> Iterator[tuple[str, str]]:
    if ability.name is None:
        yield f"{place}.name", UNREAD_TEXT
    for index, entry in enumerate(ability.entries):
        if entry.lines is None:
            yield f"{place}.entries[{index}].lines", UNREAD_TEXT
        for number, chip in enumerate(entry.chips):
            if chip.text is None:
                yield f"{place}.entries[{index}].chips[{number}].text", UNREAD_TEXT


def _combination(combination: StageCombination) -> Iterator[tuple[str, str]]:
    for block in ("mech_tags", "pilot_tags"):
        for index, tag in enumerate(getattr(combination, block)):
            if tag.text is None:
                yield f"{block}[{index}].text", UNREAD_TEXT
            if tag.applied_bonus is None:
                yield f"{block}[{index}].applied_bonus", UNREAD_MARK
    for block in ("mech_series", "pilot_series"):
        for index, series in enumerate(getattr(combination, block)):
            if series.logo is None:
                yield f"{block}[{index}].logo", UNREAD_TEXT
            elif series.chinese is None:
                yield f"{block}[{index}].chinese", UNREAD_NAME


def tag_spellings(details: Iterable[UnitDetail]) -> tuple[tuple[str, str], ...]:
    """Return each pair of tags that can be two spellings of one tag, for the user to check."""
    texts: dict[str, None] = {}
    for detail in details:
        if detail.combination is None:
            continue
        for tag in (*detail.combination.mech_tags, *detail.combination.pilot_tags):
            if tag.text is not None:
                texts["".join(tag.text)] = None
    long = [text for text in texts if len(text) >= SIMILAR_LENGTH]
    return tuple(
        (first, second)
        for first, second in combinations(long, 2)
        if SequenceMatcher(None, first, second).ratio() >= SIMILAR_RATIO
    )
