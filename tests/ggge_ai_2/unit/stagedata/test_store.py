"""The stage store writes and reads one app version of a stage.

The suite needs a database. Set GGGE_DATABASE_URL to run it.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Mapping
from dataclasses import fields, is_dataclass, replace
from datetime import UTC, datetime

import numpy as np
import psycopg
import pytest

from ggge_ai_2.cells import WorldCell
from ggge_ai_2.gamedata.store import database_url
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    ChipKind,
    DamageType,
    Faction,
    GridMark,
    MechCondition,
    MechParameters,
    ModifierEffectState,
    NameMask,
    Parameter,
    PilotCondition,
    PilotParameters,
    PilotState,
    RangeGrid,
    StageAbility,
    StageAbilityEntry,
    StageChip,
    StageCombination,
    StageData,
    StageModifierEffects,
    StageNames,
    StageSeries,
    StageSkill,
    StageTag,
    StageTextItem,
    StageUnit,
    StageWeapon,
    Terrain,
    TerrainAdaptability,
    TerrainSource,
    UnitBrief,
    UnitDetail,
    UnitRole,
    WeaponCategory,
)
from ggge_ai_2.stagedata.store import PostgresStageStore

pytestmark = pytest.mark.skipif(
    "GGGE_DATABASE_URL" not in os.environ, reason="GGGE_DATABASE_URL is unset"
)


def mask(seed: int) -> NameMask:
    return NameMask(np.random.default_rng(seed).integers(0, 2, (14, 60), np.uint8) * 255)


def enemy(pos: WorldCell, seed: int) -> StageUnit:
    brief = UnitBrief(
        mech_role=UnitRole.ATTACK,
        mech_name=mask(seed),
        hp=5000 + seed,
        en=120,
        pilot_role=UnitRole.NO_ROLE,
        pilot_name=mask(seed + 100),
        mp=10,
        mp_max=40,
        state=PilotState.STRONG,
    )
    return StageUnit(pos, (1, 1), Faction.ENEMY, False, brief, detail(seed))


WEAPON = StageWeapon(
    name=("MEGA光束加農",),
    level=5,
    ex=False,
    categories=frozenset({WeaponCategory.RANGED}),
    range="MAP",
    power=4200,
    en=54,
    hit=100,
    critical=0,
    ammo=1,
    damage_types=frozenset({DamageType.BEAM}),
    target="敵方",
    grid=RangeGrid(9, {(4, 7): frozenset({GridMark.USE, GridMark.RANGE})}, (4, 7)),
    effect=("絕對命中",),
    core=(),
    limit=("僅限於移動前使用", "對水下敵人的傷害減半"),
    crops={"name": "crops/u0-w0-name.png"},
)
# A weapon whose '武裝詳情' page the survey did not read: only the card values.
CARD_ONLY = StageWeapon(
    None,
    None,
    None,
    None,
    "3-5",
    4800,
    28,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    {},
)
MECH_SKILL = StageSkill(("單位技能【V2突擊暴風鋼彈 (EX)】",), None, None, ("(每場戰鬥1次)",), {})
PILOT_SKILL = StageSkill(("射程增幅",), 1, 5, None, {"name": "crops/u0-p0-name.png"}, True)


def lists(
    seed: int,
) -> tuple[
    tuple[StageWeapon, ...] | None, tuple[StageSkill, ...] | None, tuple[StageSkill, ...] | None
]:
    """Unit 1 has its lists, unit 2 has no list read, and unit 3 has empty lists."""
    if seed == 1:
        return (WEAPON, CARD_ONLY), (MECH_SKILL,), (PILOT_SKILL,)
    if seed == 3:
        return (), (), ()
    return None, None, None


ABILITY = StageAbility(
    name=("新人類",),
    level=3,
    group=False,
    entries=(
        StageAbilityEntry((StageChip(ChipKind.SERIES, "SERIES", "逆襲的夏亞"),), ("命中率+10%",)),
    ),
    crops={"name": "crops/u0-a0-name.png", "icon": "crops/u0-a0-icon.png"},
)
# 'kind' and 'label' disagree on purpose: both stay as read.
GROUP = StageAbility(
    name=("EX角色能力",),
    level=None,
    group=True,
    entries=(
        StageAbilityEntry(
            (StageChip(ChipKind.TAG, "SERIES", None),), ("攻擊力+20%", "（剩餘1/1次）")
        ),
        StageAbilityEntry((StageChip(None, None, None),) * 2, None),
        StageAbilityEntry((), ()),
    ),
    crops={},
)
OPTIONAL_PART = StageTextItem(("推進器",), None, {"icon": "crops/u0-o0-icon.png"})
MECH_PROPERTY = StageTextItem(("變形",), ("可以變形",), {"name": "crops/u0-m0-name.png"})


def abilities(
    seed: int,
) -> tuple[
    tuple[StageAbility, ...] | None,
    tuple[StageAbility, ...] | None,
    tuple[StageTextItem, ...] | None,
    tuple[StageTextItem, ...] | None,
]:
    """Unit 1 has its four lists, unit 2 has no list read, and unit 3 has empty lists."""
    if seed == 1:
        return (ABILITY,), (GROUP,), (OPTIONAL_PART,), (MECH_PROPERTY,)
    if seed == 3:
        return (), (), (), ()
    return None, None, None, None


COMBINATION = StageCombination(
    modifier_effects=StageModifierEffects(
        ModifierEffectState.PRESENT, {"section": "crops/u0-modifier-section.png"}
    ),
    mech_tags=(
        StageTag(("試作機",), True, {"text": "crops/u0-mechtag0-text.png"}),
        StageTag(None, None, {}),
    ),
    pilot_tags=(StageTag(("軍人",), False, {}),),
    mech_series=(
        StageSeries(("機動戦士ガンダム", "0083"), "機動戰士鋼彈0083", {"logo": "crops/u0-s0.png"}),
    ),
    # The reader copied no text, so there is no Chinese name.
    pilot_series=(StageSeries(None, None, {}),),
)
NAMES = StageNames(("諾耶・吉爾 (EX)",), None, {"mech": "crops/u0-name-mech.png"})


def detail(seed: int) -> UnitDetail:
    parameter = Parameter(1000 + seed, None if seed == 2 else seed)
    weapons, mech_skills, pilot_skills = lists(seed)
    mech_abilities, pilot_abilities, optional_parts, mech_properties = abilities(seed)
    return UnitDetail(
        total_power=None if seed == 3 else 90000 + seed,
        mech_condition=MechCondition(None, 5000 + seed, 120, 5, 40000),
        pilot_condition=PilotCondition(
            None, 80, 10, 40, None if seed == 3 else PilotState.STRONG, 0, 30000, 2, 1, seed
        ),
        mech_parameters=MechParameters(
            10, parameter, parameter, parameter, parameter, parameter, parameter
        ),
        pilot_parameters=PilotParameters(
            seed, parameter, parameter, parameter, parameter, parameter, parameter
        ),
        weapons=weapons,
        mech_skills=mech_skills,
        pilot_skills=pilot_skills,
        mech_abilities=mech_abilities,
        pilot_abilities=pilot_abilities,
        optional_parts=optional_parts,
        mech_properties=mech_properties,
        combination=COMBINATION if seed == 1 else None,
        names=NAMES if seed == 1 else None,
        terrain_adaptability=(
            TerrainAdaptability() if seed == 3 else TerrainAdaptability(3, 2, 1, None, seed)
        ),
    )


FIRST = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)


def stage_data(stage: str, app_version: str = "1.4.0", code_version: str = "9416000a") -> StageData:
    return StageData(
        stage=stage,
        app_version=app_version,
        code_version=code_version,
        columns=24,
        rows=14,
        terrain={
            WorldCell((0, 0)): CellTerrain(frozenset({Terrain.SPACE}), TerrainSource.UNIT),
            WorldCell((3, 2)): CellTerrain(frozenset(Terrain), TerrainSource.BOX),
        },
        deploy_cells=(WorldCell((5, 7)), WorldCell((4, 7))),
        units=(
            enemy(WorldCell((10, 3)), 1),
            enemy(WorldCell((12, 5)), 2),
            enemy(WorldCell((0, 13)), 3),
        ),
        victory=(),
        events=(),
        run_id="20261201-154626",
        surveyed_at=FIRST,
    )


def plain(value: object) -> object:
    if isinstance(value, NameMask):
        return (value.mask.dtype.str, value.mask.shape, value.mask.tobytes())
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: plain(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(plain(item) for item in value)
    return value


@pytest.fixture
def stage() -> str:
    return f"test-story-1-1-hard-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def store(stage: str):
    with PostgresStageStore() as opened:
        yield opened
    with psycopg.connect(database_url(), autocommit=True) as connection:
        connection.execute("DELETE FROM stage WHERE id = %s", (stage,))


def test_a_saved_stage_loads_back_whole(store, stage):
    data = stage_data(stage)

    store.save(data)

    loaded = store.load(stage, "1.4.0")
    assert loaded is not None
    assert plain(loaded) == plain(data)


def test_a_stage_without_data_of_the_app_version_loads_none(store, stage):
    store.save(stage_data(stage, "1.4.0"))

    assert store.load(stage, "1.5.0") is None


def test_two_app_versions_of_one_stage_live_side_by_side(store, stage):
    store.save(stage_data(stage, "1.4.0", "aaaaaaaa"))
    store.save(stage_data(stage, "1.5.0", "bbbbbbbb"))

    old, new = store.load(stage, "1.4.0"), store.load(stage, "1.5.0")
    assert old is not None and new is not None
    assert (old.code_version, new.code_version) == ("aaaaaaaa", "bbbbbbbb")


def test_a_save_does_not_replace_the_data_of_the_same_run(store, stage):
    store.save(stage_data(stage, "1.4.0", "aaaaaaaa"))

    with pytest.raises(psycopg.errors.UniqueViolation):
        store.save(stage_data(stage, "1.4.0", "bbbbbbbb"))
    loaded = store.load(stage, "1.4.0")
    assert loaded is not None
    assert loaded.code_version == "aaaaaaaa"


def test_the_runs_of_one_stage_live_side_by_side_and_the_newest_loads_first(store, stage):
    later = replace(stage_data(stage), run_id="later", surveyed_at=LATER, units=())
    # The order of the saves does not decide which run is the newest.
    store.save(later)
    store.save(stage_data(stage))

    newest = store.load(stage, "1.4.0")
    first = store.load(stage, "1.4.0", "20261201-154626")

    assert newest is not None and first is not None
    assert plain(newest) == plain(later)
    assert plain(first) == plain(stage_data(stage))
    assert store.load(stage, "1.4.0", "unknown") is None


def test_the_legacy_data_is_older_than_each_run(store, stage):
    with psycopg.connect(database_url(), autocommit=True) as connection:
        connection.execute(
            "INSERT INTO stage (id, app_version, run_id, code_version, column_count, row_count)"
            " VALUES (%s, '1.4.0', 'legacy', 'cccccccc', 3, 2)",
            (stage,),
        )
    legacy = store.load(stage, "1.4.0")
    store.save(stage_data(stage))
    newest = store.load(stage, "1.4.0")

    assert legacy is not None and newest is not None
    assert (legacy.run_id, legacy.surveyed_at) == ("legacy", None)
    assert newest.run_id == "20261201-154626"


def test_data_without_the_time_of_its_survey_is_not_saved(store, stage):
    with pytest.raises(ValueError, match="surveyed_at"):
        store.save(replace(stage_data(stage), surveyed_at=None))

    assert store.load(stage, "1.4.0") is None
