"""Turn the surveyed '武裝、技能', '能力、OP' and '裝置一覽' lists into stage data, with the text that the LLM reads.

The planner keeps the crops of the text, and this module reads them after the survey, so
a slow LLM does not stall the survey. Each crop is bound to its item from the start, so
nothing needs to relate an answer back to its unit.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.agent.stage_survey import UnitAbilities, UnitLists
from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityChip,
    MechPropertyRow,
    RangeGrid,
    SkillCard,
    TextCrop,
    WeaponInfo,
)
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.textreader.contract import TextKind, TextReader

log = logging.getLogger(__name__)

# The text of a section that shows only '無'. OpenCV gives it, so the LLM does not read it.
NONE = "無"
# The reads of one crop before its text stays unread. A new visit would give the same text.
TEXT_READS = 3


def unit_lists(
    lists: Mapping[MapCell, SurveyedList | None],
    reader: TextReader | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[MapCell, UnitLists | None]:
    """Read the text of each crop and save each crop to 'run_dir / crops'.

    'reader' None leaves every text None; the saved crops let a later read fill them.
    'run_dir' None keeps no crop.
    """
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[MapCell, UnitLists | None] = {}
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
    abilities: Mapping[MapCell, SurveyedAbilities | None],
    properties: Mapping[MapCell, tuple[MechPropertyRow, ...] | None],
    reader: TextReader | None,
    run_dir: Path | None,
    crops: Path,
) -> dict[MapCell, UnitAbilities]:
    """Read the '能力' lists and the mech properties as 'unit_lists' reads its lists."""
    if run_dir is not None:
        (run_dir / crops).mkdir(parents=True, exist_ok=True)
    found: dict[MapCell, UnitAbilities] = {}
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


class _Texts:
    def __init__(self, reader: TextReader | None, run_dir: Path | None, prefix: Path) -> None:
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
        if self.texts.run_dir is None or image is None:
            return
        path = Path(f"{self.texts.prefix}-{self.name}-{field}.png")
        cv2.imwrite(str(self.texts.run_dir / path), image)
        self.crops[field] = str(path)

    def read(self, field: str, crop: TextCrop, kind: TextKind) -> tuple[str, ...] | None:
        self.save(field, crop.image)
        if crop.none:
            return (NONE,)
        if self.texts.reader is None:
            return None
        for _ in range(TEXT_READS):
            lines = self.texts.reader.read(crop.image, kind)
            if lines is not None:
                return lines
        log.warning("text unread", extra={"item": self.name, "field": field})
        return None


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
    )


def _ability(card: AbilityCard, texts: _ItemTexts) -> stage.StageAbility:
    texts.save("icon", card.icon)
    return stage.StageAbility(
        name=texts.read("name", card.name, TextKind.NAME),
        level=card.level,
        group=card.group,
        entries=tuple(
            stage.StageAbilityEntry(
                chip=_chip(entry.chip, texts, f"entry{index}-chip"),
                lines=texts.read(f"entry{index}-lines", entry.lines, TextKind.TEXT),
            )
            for index, entry in enumerate(card.entries)
        ),
        crops=texts.crops,
    )


def _chip(chip: AbilityChip | None, texts: _ItemTexts, field: str) -> stage.StageChip | None:
    if chip is None:
        return None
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
