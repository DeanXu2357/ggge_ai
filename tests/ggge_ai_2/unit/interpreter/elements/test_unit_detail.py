import pytest

from ggge_ai_2.interpreter.elements.unit_detail import (
    SELECT_FILL_REGION,
    TAB_CELL_REGIONS,
    TAB_LABEL_REGIONS,
    UnitDetailBottom,
    UnitDetailTab,
    blue_share,
    has_mech_panel,
    has_unit_detail_shape,
    has_unit_detail_title,
    mech_panel_score,
    unit_detail_bottom,
    unit_detail_shape_score,
    unit_detail_tab,
)
from tests.ggge_ai_2.dataset import Case, cases, load_image

CARDS = {"unit_detail_mech_card": "mech_card", "unit_detail_pilot_card": "pilot_card"}
RULED_CARDS = [
    (key, case) for key in CARDS for case in cases() if case.elements.get(key) is not None
]
RULED_TITLES = [case for case in cases() if case.elements.get("unit_detail_title") is not None]
RULED_TABS = [case for case in cases() if case.elements.get("unit_detail_tabs") is not None]
RULED_BOTTOMS = [case for case in cases() if case.elements.get("unit_detail_bottom") is not None]


@pytest.mark.parametrize(
    ("key", "case"), RULED_CARDS, ids=[f"{key}-{case.id}" for key, case in RULED_CARDS]
)
def test_card_matches_the_ruling(key: str, case: Case) -> None:
    image = load_image(case)

    assert has_unit_detail_shape(image, CARDS[key]) is (case.elements[key] == "present"), (
        unit_detail_shape_score(image, CARDS[key])
    )


@pytest.mark.parametrize("case", cases(), ids=[case.id for case in cases()])
def test_only_the_summary_page_has_the_mech_panel(case: Case) -> None:
    image = load_image(case)

    assert has_mech_panel(image) is (case.screen == "unit_detail_summary"), mech_panel_score(image)


@pytest.mark.parametrize("case", RULED_TITLES, ids=[case.id for case in RULED_TITLES])
def test_title_matches_the_ruling(case: Case) -> None:
    image = load_image(case)

    assert has_unit_detail_title(image) is (case.elements["unit_detail_title"] == "present")


@pytest.mark.parametrize("case", RULED_TABS, ids=[case.id for case in RULED_TABS])
def test_tab_matches_the_ruling(case: Case) -> None:
    image = load_image(case)
    shapes = ["tab_bar", *(f"tab_{tab}" for tab in TAB_LABEL_REGIONS)]

    assert unit_detail_tab(image) is UnitDetailTab(case.elements["unit_detail_tabs"]), (
        {name: unit_detail_shape_score(image, name) for name in shapes},
        {tab.value: blue_share(image, region) for tab, region in TAB_CELL_REGIONS.items()},
    )


@pytest.mark.parametrize("case", RULED_BOTTOMS, ids=[case.id for case in RULED_BOTTOMS])
def test_bottom_matches_the_ruling(case: Case) -> None:
    image = load_image(case)
    shapes = ["close_button", "roster_close", "roster_select"]

    assert unit_detail_bottom(image) is UnitDetailBottom(case.elements["unit_detail_bottom"]), (
        {name: unit_detail_shape_score(image, name) for name in shapes},
        blue_share(image, SELECT_FILL_REGION),
    )
