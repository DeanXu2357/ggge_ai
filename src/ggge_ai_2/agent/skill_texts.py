"""Turn the surveyed '武裝、技能' lists into stage data, with the text that the LLM reads.

The planner keeps the crops of the text, and this module reads them after the survey, so
a slow LLM does not stall the survey. Each crop is bound to its item from the start, so
nothing needs to relate an answer back to its unit.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

import cv2

from ggge_ai_2.agent.stage_survey import UnitLists
from ggge_ai_2.belief.contract import RangeGrid, SkillCard, TextCrop, WeaponInfo
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedSkill, SurveyedWeapon
from ggge_ai_2.stagedata import contract as stage
from ggge_ai_2.textreader.contract import TextKind, TextReader

log = logging.getLogger(__name__)

# The text of a section that shows only '無'. OpenCV gives it, so the LLM does not read it.
NONE = "無"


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

    def read(self, field: str, crop: TextCrop, kind: TextKind) -> tuple[str, ...] | None:
        if self.texts.run_dir is not None:
            path = Path(f"{self.texts.prefix}-{self.name}-{field}.png")
            cv2.imwrite(str(self.texts.run_dir / path), crop.image)
            self.crops[field] = str(path)
        if crop.none:
            return (NONE,)
        if self.texts.reader is None:
            return None
        lines = self.texts.reader.read(crop.image, kind)
        if lines is None:
            log.warning("text unread", extra={"item": self.name, "field": field})
        return lines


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
