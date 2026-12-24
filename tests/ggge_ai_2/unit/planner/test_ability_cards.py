import numpy as np

from ggge_ai_2.planner.ability_cards import ability_cards
from ggge_ai_2.belief.contract import (
    AbilityHeader,
    AbilityIcon,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
    TextCrop,
)


def _crop() -> TextCrop:
    return TextCrop(np.zeros((1, 1, 3)))


def test_the_panels_and_the_icon_join_the_title_above_them() -> None:
    icon = np.zeros((100, 100, 3))
    headers = (
        AbilityHeader(AbilitySection.MECH_ABILITIES, 100),
        AbilityHeader(AbilitySection.PILOT_ABILITIES, 700),
    )
    titles = (
        AbilityTitle(150, 200, 2, False, _crop()),
        AbilityTitle(400, 450, None, True, _crop()),
        AbilityTitle(750, 800, 1, False, _crop()),
    )
    panels = (
        AbilityPanel(210, 300, None, _crop()),
        AbilityPanel(460, 550, None, _crop()),
        AbilityPanel(560, 650, None, _crop()),
    )

    cards = ability_cards(
        headers, (AbilitySection.OPTIONAL_PARTS,), titles, panels, (AbilityIcon(160, 260, icon),)
    )

    mech = cards[AbilitySection.MECH_ABILITIES]
    assert [(card.top, card.bottom, len(card.entries)) for card in mech] == [
        (150, 300, 1),
        (400, 650, 2),
    ]
    assert mech[0].icon is icon and mech[1].icon is None
    assert [card.top for card in cards[AbilitySection.PILOT_ABILITIES]] == [750]
    assert cards[AbilitySection.OPTIONAL_PARTS] == ()
