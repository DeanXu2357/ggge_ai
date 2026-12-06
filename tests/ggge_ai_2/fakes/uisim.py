from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    ScreenHistory,
    UiScreen,
    UiState,
)


@dataclass(frozen=True)
class FakeUiSim:
    bands: Mapping[UiScreen, DangerBand] = field(default_factory=dict)
    operations: Mapping[UiScreen, tuple[Operation, ...]] = field(default_factory=dict)

    def successors(self, state: UiState, history: ScreenHistory):
        return self.operations.get(state.screen, ())

    def danger_band(self, state: UiState) -> DangerBand:
        return self.bands[state.screen]
