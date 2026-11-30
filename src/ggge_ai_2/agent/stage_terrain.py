"""Turn the terrain readings of the survey into stage data, and check the faction labels."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence

from ggge_ai_2.belief import contract as read
from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.planner.map_moves import unit_anchors
from ggge_ai_2.stagedata.contract import CellTerrain, Terrain, TerrainSource

log = logging.getLogger(__name__)


def unit_frames(
    details: Mapping[geo.MapCell, Sequence[read.UnitDetailReading]],
    controlled: Mapping[geo.MapCell, read.UnitDetailReading | None],
) -> dict[geo.MapCell, read.Terrain]:
    """Return the last terrain in the blue frame of each unit, by the anchor of the unit."""
    pages: dict[geo.MapCell, Sequence[read.UnitDetailReading]] = dict(details)
    pages.update((anchor, (page,)) for anchor, page in controlled.items() if page is not None)
    found: dict[geo.MapCell, read.Terrain] = {}
    for anchor, readings in pages.items():
        for reading in readings:
            panel = reading.terrain_adaptability
            if panel is not None and panel.current is not None:
                found[anchor] = panel.current
    return found


def cell_terrain(
    judgment: geo.MapJudgment,
    boxes: Mapping[geo.MapCell, frozenset[read.Terrain]],
    frames: Mapping[geo.MapCell, read.Terrain],
) -> dict[geo.MapCell, CellTerrain]:
    anchors = unit_anchors(judgment)
    # Warning: experimental, see 'TerrainSource.UNIT'.
    found = {
        cell: CellTerrain(_terrains([frames[anchors[unit_id]]]), TerrainSource.UNIT)
        for cell, unit_id in judgment.unit_cells.items()
        if anchors[unit_id] in frames
    }
    found.update(
        (cell, CellTerrain(_terrains(terrains), TerrainSource.BOX))
        for cell, terrains in boxes.items()
        if cell not in judgment.unit_cells
    )
    return found


def _terrains(terrains: Iterable[read.Terrain]) -> frozenset[Terrain]:
    return frozenset(Terrain(terrain.value) for terrain in terrains)


# Warning: only '我軍' and '敵軍' have a template. Another label reads as None. A unit that the
# player controls without '我軍' is not classified, so a controllable NPC ally is not stored.
# Extend this when a case shows another label.
def check_factions(
    judgment: geo.MapJudgment,
    details: Mapping[geo.MapCell, Sequence[read.UnitDetailReading]],
    controlled: Mapping[geo.MapCell, read.UnitDetailReading | None],
) -> None:
    """Log each unit whose faction label does not agree with the classification.

    The label changes no classification. The log gives the anchor, so that the frame of the
    visit can be found in the run directory.
    """
    anchors = unit_anchors(judgment)
    for unit_id, unit in judgment.units.items():
        anchor = anchors[unit_id]
        if unit.controllable:
            page = controlled.get(anchor)
            label = None if page is None else page.faction_label
            if label is not read.FactionLabel.PLAYER:
                log.error(
                    "controlled unit not classified",
                    extra={"anchor": anchor, "label": None if label is None else label.value},
                )
            continue
        labels = {
            reading.faction_label
            for reading in details.get(anchor, ())
            if reading.faction_label is not None
        }
        enemy = unit.faction is geo.Faction.ENEMY
        if labels != {read.FactionLabel.ENEMY} or not enemy:
            log.warning(
                "faction label differs",
                extra={
                    "anchor": anchor,
                    "labels": sorted(label.value for label in labels),
                    "enemy": enemy,
                },
            )
