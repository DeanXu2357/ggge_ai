from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ggge_ai_2.cells import ScreenCell


@dataclass(frozen=True)
class TapEmptyIntent:
    cell: ScreenCell
    for_terrain: bool = False


@dataclass(frozen=True)
class TapEnemyIntent:
    cell: ScreenCell


@dataclass(frozen=True)
class TapAllyIntent:
    cell: ScreenCell


@dataclass(frozen=True)
class MoveCameraIntent:
    move: tuple[float, float]


DecisionIntent = TapEmptyIntent | TapEnemyIntent | TapAllyIntent | MoveCameraIntent


@dataclass(frozen=True)
class DecisionRecord:
    frame_seq: int
    step: str
    intent: DecisionIntent | None = None
    excluded_frames: frozenset[int] = frozenset()


class DecisionHistory(Protocol):
    @property
    def records(self) -> tuple[DecisionRecord, ...]: ...


@dataclass
class DecisionLog:
    path: Path | None = None
    _records: list[DecisionRecord] = field(default_factory=lambda: list[DecisionRecord](), init=False)

    @property
    def records(self) -> tuple[DecisionRecord, ...]:
        return tuple(self._records)

    def record(self, entry: DecisionRecord) -> None:
        self._records.append(entry)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(encode_decision(entry), ensure_ascii=False) + "\n")

    @classmethod
    def load(cls, path: Path) -> DecisionLog:
        log = cls(path=path)
        if not path.is_file():
            return log
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                log._records.append(decode_decision(json.loads(line)))
        return log


def encode_decision(entry: DecisionRecord) -> dict[str, Any]:
    return {
        "frame_seq": entry.frame_seq,
        "step": entry.step,
        "intent": _encode_intent(entry.intent),
        "excluded_frames": sorted(entry.excluded_frames),
    }


def decode_decision(data: dict[str, Any]) -> DecisionRecord:
    raw_excluded = data.get("excluded_frames", ())
    return DecisionRecord(
        frame_seq=int(data["frame_seq"]),
        step=str(data["step"]),
        intent=_decode_intent(data.get("intent")),
        excluded_frames=frozenset(int(seq) for seq in raw_excluded),
    )


def _encode_intent(intent: DecisionIntent | None) -> dict[str, Any] | None:
    match intent:
        case None:
            return None
        case TapEmptyIntent(cell, for_terrain):
            return {"kind": "tap_empty", "cell": [cell[0], cell[1]], "for_terrain": for_terrain}
        case TapEnemyIntent(cell):
            return {"kind": "tap_enemy", "cell": [cell[0], cell[1]]}
        case TapAllyIntent(cell):
            return {"kind": "tap_ally", "cell": [cell[0], cell[1]]}
        case MoveCameraIntent(move):
            return {"kind": "move_camera", "move": [move[0], move[1]]}


def _decode_intent(data: dict[str, Any] | None) -> DecisionIntent | None:
    if data is None:
        return None
    kind = data["kind"]
    match kind:
        case "tap_empty":
            x, y = data["cell"]
            return TapEmptyIntent(ScreenCell((int(x), int(y))), bool(data.get("for_terrain", False)))
        case "tap_enemy":
            x, y = data["cell"]
            return TapEnemyIntent(ScreenCell((int(x), int(y))))
        case "tap_ally":
            x, y = data["cell"]
            return TapAllyIntent(ScreenCell((int(x), int(y))))
        case "move_camera":
            dx, dy = data["move"]
            return MoveCameraIntent((float(dx), float(dy)))
        case _:
            raise ValueError(f"unknown decision intent kind: {kind!r}")
