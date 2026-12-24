from __future__ import annotations

from collections.abc import Sequence

from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityEntry,
    AbilityHeader,
    AbilityIcon,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
)


def ability_cards(
    headers: Sequence[AbilityHeader],
    none: Sequence[AbilitySection],
    titles: Sequence[AbilityTitle],
    panels: Sequence[AbilityPanel],
    icons: Sequence[AbilityIcon],
) -> dict[AbilitySection | None, tuple[AbilityCard, ...]]:
    """Assemble the cards from elements in one row system.

    Each title starts a card. The panels after a title and before the next title or header
    belong to it. An icon belongs to the card whose rows hold the top of the icon. The
    section of a card is the last header above it, or None.
    """
    cards: dict[AbilitySection | None, list[AbilityCard]] = {section: [] for section in none}
    stops = sorted([title.top for title in titles] + [header.top for header in headers])
    for title in sorted(titles, key=lambda title: title.top):
        stop = next((row for row in stops if row > title.top), None)
        own = [
            panel
            for panel in sorted(panels, key=lambda panel: panel.top)
            if panel.top > title.top and (stop is None or panel.top < stop)
        ]
        bottom = max([title.bottom, *(panel.bottom for panel in own)])
        icon = next((icon.image for icon in icons if title.top <= icon.top <= bottom), None)
        above = [header for header in headers if header.top < title.top]
        section = max(above, key=lambda header: header.top).section if above else None
        cards.setdefault(section, []).append(
            AbilityCard(
                section=section,
                top=title.top,
                bottom=bottom,
                level=title.level,
                group=title.group,
                name=title.name,
                icon=icon,
                entries=tuple(AbilityEntry(panel.chips, panel.lines) for panel in own),
            )
        )
    return {section: tuple(found) for section, found in cards.items()}
