from __future__ import annotations

from pathlib import Path

from ggge_ai_2.belief.decisions import (
    DecisionLog,
    DecisionRecord,
    MoveCameraIntent,
    TapAllyIntent,
    TapEmptyIntent,
    TapEnemyIntent,
)
from ggge_ai_2.cells import ScreenCell


def test_decision_log_persists_and_reloads_all_intents_and_exclusions(tmp_path: Path) -> None:
    path = tmp_path / "run" / "decisions.jsonl"
    log = DecisionLog(path=path)
    entries = (
        DecisionRecord(1, "map_sync_wait"),
        DecisionRecord(
            2,
            "map_sync_tap_empty",
            TapEmptyIntent(ScreenCell((3, 4)), for_terrain=True),
        ),
        DecisionRecord(3, "map_sync_tap_enemy", TapEnemyIntent(ScreenCell((5, 6)))),
        DecisionRecord(4, "map_sync_tap_ally", TapAllyIntent(ScreenCell((7, 8)))),
        DecisionRecord(
            5,
            "map_sync_swipe",
            MoveCameraIntent((1.5, -2.0)),
            excluded_frames=frozenset({2, 4}),
        ),
    )
    for entry in entries:
        log.record(entry)

    assert log.records == entries

    reloaded = DecisionLog.load(path)
    assert reloaded.records == entries


def test_decision_log_load_returns_empty_log_when_file_missing(tmp_path: Path) -> None:
    log = DecisionLog.load(tmp_path / "missing.jsonl")

    assert log.records == ()
