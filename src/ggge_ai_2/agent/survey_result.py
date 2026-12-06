"""Write what one survey read to the run directory."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, cast

import cv2

from ggge_ai_2.agent.survey_check import Missing
from ggge_ai_2.stagedata.contract import NameMask, SortieUnit, StageData

RESULT_FILE = "survey_result.json"


@dataclass(frozen=True)
class SurveyResult:
    # The data that the stage store gets when the result is complete.
    stage: StageData
    # Our units of this run. The stage store does not hold them.
    sortie: tuple[SortieUnit, ...]
    missing: tuple[Missing, ...]
    # The pairs of tags that can be two spellings of one tag.
    tag_spellings: tuple[tuple[str, str], ...]

    @property
    def complete(self) -> bool:
        return not self.missing


def write_result(result: SurveyResult, run_dir: Path) -> Path:
    """Write the result file and return its path. The crop paths in the file are relative to
    the run directory."""
    path = run_dir / RESULT_FILE
    data = {"complete": result.complete, **_fields(result)}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def _fields(value: object) -> dict[str, object]:
    assert is_dataclass(value)
    return {item.name: _plain(getattr(value, item.name)) for item in fields(value)}


def _plain(value: object) -> object:
    """Return the value in JSON types. A mapping with cells as its keys becomes a list of
    pairs in the order of the cells, and a name mask becomes a PNG image."""
    if isinstance(value, NameMask):
        encoded, png = cv2.imencode(".png", value.mask)
        assert encoded, "PNG encodes every 8-bit gray mask"
        return {"png": base64.b64encode(png.tobytes()).decode()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, frozenset):
        return sorted(str(_plain(item)) for item in cast(frozenset[object], value))
    if isinstance(value, tuple):
        return [_plain(item) for item in cast(tuple[object, ...], value)]
    if isinstance(value, Mapping):
        items = cast(Mapping[Any, object], value)
        if all(isinstance(key, str) for key in items):
            return {key: _plain(item) for key, item in items.items()}
        return [[_plain(key), _plain(items[key])] for key in sorted(items)]
    return _fields(value) if is_dataclass(value) else value
