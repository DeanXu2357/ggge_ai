"""Turn the surveyed lists, tabs and names of the units into stage data, with the text that
the LLM reads.

The planner keeps the crops of the text. With 'ReadAhead' this module only starts the reads
of a unit, so a slow LLM does not stall the survey. After the survey it collects the texts.
Each crop is bound to its item from the start, so nothing needs to relate an answer back to
its unit.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.agent.stage_survey import UnitAbilities, UnitData, UnitLists
from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityChip,
    CombinationSeries,
    CombinationTag,
    MechPropertyRow,
    RangeGrid,
    SkillCard,
    TextCrop,
    UnitDetailReading,
    WeaponInfo,
)
from ggge_ai_2.cells import WorldCell
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_sync import MapSync
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.contract import TextKind, TextReader

log = logging.getLogger(__name__)

# The text of a section that shows only '無'. OpenCV gives it, so the LLM does not read it.
NONE = "無"
# The reads of one crop before its text stays unread. A new visit would give the same text.
TEXT_READS = 3


@dataclass(frozen=True)
class ReadAhead:
    """Start each read and leave its text None. A later pass with the reader gets the text."""

    reader: BackgroundTextReader


def unit_data(
    survey: MapSync,
    reader: TextReader | ReadAhead | None,
    run_dir: Path | None,
    crops: Path,
    only: WorldCell | None = None,
) -> UnitData:
    """Read the texts of all units, or of the unit 'only', as 'unit_lists' reads its lists."""

    def chosen[T](units: Mapping[WorldCell, T]) -> Mapping[WorldCell, T]:
        return {anchor: unit for anchor, unit in units.items() if only in (None, anchor)}

    details = chosen(survey.details)
    return UnitData(
        details=details,
        lists=unit_lists(chosen(survey.lists), reader, run_dir, crops),
        abilities=unit_abilities(
            chosen(survey.abilities), chosen(survey.mech_properties), reader, run_dir, crops
        ),
        combinations=unit_combinations(chosen(survey.combinations), reader, run_dir, crops),
        names=unit_names(details, reader, run_dir, crops),
    )


class SurveyTexts:
    """Start to read the texts of each unit when its visit ends."""

    def __init__(self, reader: BackgroundTextReader, run_dir: Path | None, crops: Path) -> None:
        self._ahead = ReadAhead(reader)
        self._run_dir = run_dir
        self._crops = crops
        self._visits: dict[WorldCell, int] = {}

    def read_ahead(self, survey: MapSync) -> None:
        for anchor, visits in survey.visits.items():
            if self._visits.get(anchor) != visits:
                self._visits[anchor] = visits
                unit_data(survey, self._ahead, self._run_dir, self._crops, only=anchor)


def unit_lists(
    lists: Mapping[WorldCell, SurveyedList | None],
    reader: TextReader | ReadAhead | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[WorldCell, UnitLists | None]:
    """Read the text of each crop and save each crop to 'run_dir / crops'.

    'reader' None leaves every text None; the saved crops let a later read fill them.
    'run_dir' None keeps no crop.
    """
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[WorldCell, UnitLists | None] = {}
    for anchor, surveyed in sorted(lists.items()):
        if surveyed is None:
            found[anchor] = None
            continue
        texts = _Texts(reader, run_dir, crops / f"unit-{anchor[0]}-{anchor[1]}")
        found[anchor] = (
            tuple(
                _weapon(item, texts.item(f"weapon{index}"))
                for index, item in enumerate(surveyed.weapons)
            ),
            tuple(
                _skill(item, texts.item(f"mech{index}"))
                for index, item in enumerate(surveyed.mech_skills)
            ),
            tuple(
                _skill(item, texts.item(f"pilot{index}"))
                for index, item in enumerate(surveyed.pilot_skills)
            ),
        )
    return found


def unit_abilities(
    abilities: Mapping[WorldCell, SurveyedAbilities | None],
    properties: Mapping[WorldCell, tuple[MechPropertyRow, ...] | None],
    reader: TextReader | ReadAhead | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[WorldCell, UnitAbilities]:
    """Read the '能力' lists and the mech properties as 'unit_lists' reads its lists."""
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[WorldCell, UnitAbilities] = {}
    for anchor in sorted(abilities.keys() | properties.keys()):
        texts = _Texts(reader, run_dir, crops / f"unit-{anchor[0]}-{anchor[1]}")
        surveyed = abilities.get(anchor)
        rows = properties.get(anchor)
        found[anchor] = UnitAbilities(
            mech_abilities=None
            if surveyed is None
            else tuple(
                _ability(card, texts.item(f"mechability{index}"))
                for index, card in enumerate(surveyed.mech_abilities)
            ),
            pilot_abilities=None
            if surveyed is None
            else tuple(
                _ability(card, texts.item(f"pilotability{index}"))
                for index, card in enumerate(surveyed.pilot_abilities)
            ),
            optional_parts=None
            if surveyed is None
            else tuple(
                _part(card, texts.item(f"part{index}"))
                for index, card in enumerate(surveyed.optional_parts)
            ),
            mech_properties=None
            if rows is None
            else tuple(
                _property(row, texts.item(f"property{index}")) for index, row in enumerate(rows)
            ),
        )
    return found


def unit_combinations(
    combinations: Mapping[WorldCell, SurveyedCombination | None],
    reader: TextReader | ReadAhead | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[WorldCell, stage.StageCombination | None]:
    """Read the '組合資訊' tabs as 'unit_lists' reads its lists."""
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[WorldCell, stage.StageCombination | None] = {}
    for anchor, surveyed in sorted(combinations.items()):
        if surveyed is None:
            found[anchor] = None
            continue
        texts = _Texts(reader, run_dir, crops / f"unit-{anchor[0]}-{anchor[1]}")
        effects = texts.item("modifiereffects")
        effects.save("section", surveyed.modifier_effects.image)
        found[anchor] = stage.StageCombination(
            modifier_effects=stage.StageModifierEffects(
                stage.ModifierEffectState(surveyed.modifier_effects.state.value), effects.crops
            ),
            mech_tags=tuple(
                _tag(tag, texts.item(f"mechtag{index}"))
                for index, tag in enumerate(surveyed.mech_tags)
            ),
            pilot_tags=tuple(
                _tag(tag, texts.item(f"pilottag{index}"))
                for index, tag in enumerate(surveyed.pilot_tags)
            ),
            mech_series=tuple(
                _series(item, texts.item(f"mechseries{index}"))
                for index, item in enumerate(surveyed.mech_series)
            ),
            pilot_series=tuple(
                _series(item, texts.item(f"pilotseries{index}"))
                for index, item in enumerate(surveyed.pilot_series)
            ),
        )
    return found


def unit_names(
    details: Mapping[WorldCell, Sequence[UnitDetailReading]],
    reader: TextReader | ReadAhead | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[WorldCell, stage.StageNames | None]:
    """Read the full names of each unit from its last summary page."""
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[WorldCell, stage.StageNames | None] = {}
    for anchor, pages in sorted(details.items()):
        names = next((page.unit_names for page in reversed(pages) if page.unit_names), None)
        if names is None:
            found[anchor] = None
            continue
        texts = _Texts(reader, run_dir, crops / f"unit-{anchor[0]}-{anchor[1]}").item("name")
        found[anchor] = stage.StageNames(
            mech=texts.read("mech", names.mech, TextKind.NAME),
            pilot=texts.read("pilot", names.pilot, TextKind.NAME),
            crops=texts.crops,
        )
    return found


class _Texts:
    def __init__(
        self, reader: TextReader | ReadAhead | None, run_dir: Path | None, prefix: Path
    ) -> None:
        self.reader = reader
        self.run_dir = run_dir
        self.prefix = prefix

    def item(self, name: str) -> _ItemTexts:
        return _ItemTexts(self, name)


class _ItemTexts:
    def __init__(self, texts: _Texts, name: str) -> None:
        self.texts = texts
        self.name = name
        self.crops: dict[str, str] = {}

    def save(self, field: str, image: np.ndarray | None) -> None:
        if image is None:
            return
        if image.size == 0:
            if not isinstance(self.texts.reader, ReadAhead):
                log.warning("empty crop", extra={"item": self.name, "field": field})
            return
        if self.texts.run_dir is None:
            return
        path = Path(f"{self.texts.prefix}-{self.name}-{field}.png")
        cv2.imwrite(str(self.texts.run_dir / path), image)
        self.crops[field] = str(path)

    def read(self, field: str, crop: TextCrop, kind: TextKind) -> tuple[str, ...] | None:
        self.save(field, crop.image)
        if crop.none:
            return (NONE,)
        reader = self.texts.reader
        if crop.image.size == 0 or reader is None:
            return None
        if isinstance(reader, ReadAhead):
            reader.reader.read_ahead(crop.image, kind)
            return None
        for _ in range(TEXT_READS):
            lines = reader.read(crop.image, kind)
            if lines is not None:
                return lines
        log.warning("text unread", extra={"item": self.name, "field": field})
        return None

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        reader = self.texts.reader
        if reader is None or isinstance(reader, ReadAhead):
            return None
        for _ in range(TEXT_READS):
            name = reader.to_chinese(lines)
            if name is not None:
                return name
        log.warning("chinese name unread", extra={"item": self.name, "lines": lines})
        return None


def _tag(tag: CombinationTag, texts: _ItemTexts) -> stage.StageTag:
    return stage.StageTag(
        text=texts.read("text", tag.text, TextKind.NAME),
        applied_bonus=tag.applied_bonus,
        crops=texts.crops,
    )


def _series(item: CombinationSeries, texts: _ItemTexts) -> stage.StageSeries:
    logo = texts.read("logo", item.logo, TextKind.LOGO)
    return stage.StageSeries(
        logo=logo,
        chinese=None if logo is None else texts.to_chinese(logo),
        crops=texts.crops,
    )


def _weapon(item: SurveyedWeapon, texts: _ItemTexts) -> stage.StageWeapon:
    info = item.info
    if info is None:
        card = item.card
        return stage.StageWeapon(
            name=None,
            level=None,
            ex=None,
            categories=None,
            range=card.range,
            power=card.power,
            en=card.en,
            hit=None,
            critical=None,
            ammo=None,
            damage_types=None,
            target=None,
            grid=None,
            effect=None,
            core=None,
            limit=None,
            crops={},
        )
    return stage.StageWeapon(
        name=texts.read("name", info.name, TextKind.NAME),
        level=info.level,
        ex=info.ex,
        categories=None
        if info.categories is None
        else frozenset(stage.WeaponCategory(kind.value) for kind in info.categories),
        range=info.range,
        power=info.power,
        en=info.en,
        hit=info.hit,
        critical=info.critical,
        ammo=info.ammo,
        damage_types=None
        if info.damage_types is None
        else frozenset(stage.DamageType(kind.value) for kind in info.damage_types),
        target=info.target,
        grid=_grid(info.grid),
        effect=texts.read("effect", info.effect, TextKind.TEXT),
        core=_section(texts, "core", info),
        limit=_section(texts, "limit", info),
        crops=texts.crops,
    )


def _section(texts: _ItemTexts, field: str, info: WeaponInfo) -> tuple[str, ...] | None:
    crop: TextCrop | None = getattr(info, field)
    if crop is None:
        return ()
    return texts.read(field, crop, TextKind.TEXT)


def _grid(grid: RangeGrid | None) -> stage.RangeGrid | None:
    if grid is None:
        return None
    return stage.RangeGrid(
        grid.size,
        {
            cell: frozenset(stage.GridMark(mark.value) for mark in marks)
            for cell, marks in grid.cells.items()
        },
        grid.origin,
    )


def _skill(item: SurveyedSkill, texts: _ItemTexts) -> stage.StageSkill:
    card: SkillCard = item.card
    return stage.StageSkill(
        name=texts.read("name", card.name, TextKind.NAME),
        level=card.level,
        sp=card.sp,
        description=texts.read("description", card.description, TextKind.TEXT),
        crops=texts.crops,
        locked=card.locked,
    )


def _ability(card: AbilityCard, texts: _ItemTexts) -> stage.StageAbility:
    texts.save("icon", card.icon)
    return stage.StageAbility(
        name=texts.read("name", card.name, TextKind.NAME),
        level=card.level,
        group=card.group,
        entries=tuple(
            stage.StageAbilityEntry(
                chips=tuple(
                    _chip(chip, texts, f"entry{index}-chip{place or ''}")
                    for place, chip in enumerate(entry.chips)
                ),
                lines=texts.read(f"entry{index}-lines", entry.lines, TextKind.TEXT),
            )
            for index, entry in enumerate(card.entries)
        ),
        crops=texts.crops,
    )


def _chip(chip: AbilityChip, texts: _ItemTexts, field: str) -> stage.StageChip:
    lines = texts.read(field, chip.image, TextKind.CHIP)
    label, text = lines if lines is not None and len(lines) == 2 else (None, None)
    if lines is not None and label is None:
        log.warning("chip answer out of shape", extra={"item": texts.name, "lines": lines})
    kind = None if chip.kind is None else stage.ChipKind[chip.kind.name]
    return stage.StageChip(kind=kind, label=label, text=text)


def _part(card: AbilityCard, texts: _ItemTexts) -> stage.StageTextItem:
    texts.save("icon", card.icon)
    name = texts.read("name", card.name, TextKind.NAME)
    lines = [
        texts.read(f"entry{index}-lines", entry.lines, TextKind.TEXT)
        for index, entry in enumerate(card.entries)
    ]
    return stage.StageTextItem(
        name=name, description=lines[0] if len(lines) == 1 else None, crops=texts.crops
    )


def _property(row: MechPropertyRow, texts: _ItemTexts) -> stage.StageTextItem:
    texts.save("icon", row.icon)
    return stage.StageTextItem(
        name=texts.read("name", row.name, TextKind.NAME),
        description=texts.read("description", row.description, TextKind.TEXT),
        crops=texts.crops,
    )
