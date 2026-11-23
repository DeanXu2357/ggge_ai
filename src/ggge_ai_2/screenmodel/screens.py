from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ggge_ai_2.screenmodel.contract import MapRequest, ModelElement, ModelScreen
from ggge_ai_2.screenmodel.definition import Need, ScreenDefinition

SCREENS = Path(__file__).resolve().parents[3] / "assets" / "screen_model" / "screens.json"

Raw = Mapping[str, Any]


def load_definitions(path: Path) -> tuple[ScreenDefinition, ...]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return definitions_from_screens(data)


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
    )
