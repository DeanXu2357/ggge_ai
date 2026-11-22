from __future__ import annotations

from collections.abc import Sequence

from ggge_ai_2.uisim.chart import Group
from ggge_ai_2.uisim.contract import ScreenHistory, UiScreen


def recalled_targets(
    screen: UiScreen,
    targets: tuple[UiScreen, ...],
    history: ScreenHistory,
    groups: Sequence[Group],
) -> tuple[UiScreen, ...]:
    caller = _caller((*history, screen), groups)
    if caller is not None and caller in targets:
        return (caller,)
    # The game opens a group on the page that was open last.
    if len(targets) > 1 and any(
        all(target in group.members for target in targets) for group in groups
    ):
        latest = next((past for past in reversed(history) if past in targets), None)
        if latest is not None:
            return (latest,)
    return targets


def _caller(screens: tuple[UiScreen, ...], groups: Sequence[Group]) -> UiScreen | None:
    current = screens[-1]
    holding = [group for group in groups if current in group.members]
    for index in range(len(screens) - 2, -1, -1):
        before, after = screens[index], screens[index + 1]
        if any(after in group.entry and before not in group.members for group in holding):
            return before
    return None
