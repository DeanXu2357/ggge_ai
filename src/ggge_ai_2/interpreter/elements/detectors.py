from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from ggge_ai_2.interpreter.elements.auto_key import AUTO_RECT, detect_auto_key
from ggge_ai_2.interpreter.elements.battle_hud import (
    BACK_BOX,
    BACK_SEARCH,
    CHANGE_DEPLOY_BOX,
    CHANGE_DEPLOY_SEARCH,
    END_TURN_BOX,
    END_TURN_SEARCH,
    MENU_KEY_BOX,
    MENU_KEY_SEARCH,
    PROMPT_BOX,
    PROMPT_SEARCH,
    SKILL_BOX,
    SKILL_SEARCH,
    STANDBY_BOX,
    STANDBY_SEARCH,
    SWITCH_TARGET_BOX,
    SWITCH_TARGET_SEARCH,
    SWITCH_UNIT_BOX,
    SWITCH_UNIT_SCORE,
    SWITCH_UNIT_SEARCH,
    TEMPLATE_SCORE,
)
from ggge_ai_2.interpreter.elements.ad import (
    AD_BUTTON_BOXES,
    AD_FRAME_BOX,
    AD_FRAME_SCORE,
    AD_LABEL_BOXES,
)
from ggge_ai_2.interpreter.elements.choice_button import choice_buttons
from ggge_ai_2.interpreter.elements.contract import ElementDetector
from ggge_ai_2.interpreter.elements.description_panel import description_panel
from ggge_ai_2.interpreter.elements.fast_forward import has_fast_forward
from ggge_ai_2.interpreter.elements.mech_property_list import CORNER_BOX as MECH_PROPERTY_CORNER_BOX
from ggge_ai_2.interpreter.elements.mech_property_list import TITLE_BOX as MECH_PROPERTY_TITLE_BOX
from ggge_ai_2.interpreter.elements.notice import (
    BUTTON_SCORE,
    FRAME_SCORE,
    NoticeButton,
    NoticePlace,
    is_blue,
    notice_button,
    notice_error_code,
    notice_frame,
    notice_label,
    notice_message,
    outline,
)
from ggge_ai_2.interpreter.elements.overlay_frame import OVERLAY_FRAME_REGION, has_overlay_frame
from ggge_ai_2.interpreter.elements.pilot_row import pilot_row
from ggge_ai_2.interpreter.elements.region import Region, locate
from ggge_ai_2.interpreter.elements.round_button import ROUND_CENTER, ROUND_RADII, round_button
from ggge_ai_2.interpreter.elements.scroll_options import series_cards, stage_nodes
from ggge_ai_2.interpreter.elements.session import (
    BATTLE_MENU_GIVE_UP_BOX,
    BATTLE_MENU_RETRY_BOX,
    BATTLE_MENU_TITLE_BOX,
    DOWNLOAD_LABEL_BOX,
    DOWNLOAD_NOTE_BOX,
    GAME_TITLE_DATA_SYNC_BOX,
    GAME_TITLE_MENU_BOX,
)
from ggge_ai_2.interpreter.elements import stage_select
from ggge_ai_2.interpreter.elements.tap_to_next import TAP_TO_NEXT_REGION, has_tap_to_next
from ggge_ai_2.interpreter.elements.text import has_text
from ggge_ai_2.interpreter.elements.top_left_title import top_left_title_match
from ggge_ai_2.interpreter.elements.turn_box import TURN_BOX_REGION, turn_box_shift
from ggge_ai_2.interpreter.elements.unit_detail import (
    MECH_PANEL_REGION,
    BOTTOM_REGION,
    SHAPE_REGIONS,
    TAB_BAR_REGION,
    UnitDetailBottom,
    UnitDetailTab,
    has_mech_panel,
    has_unit_detail_shape,
    has_unit_detail_title,
    unit_detail_bottom,
    unit_detail_tab,
)
from ggge_ai_2.interpreter.elements.unit_card import unit_cards
from ggge_ai_2.interpreter.elements.unit_detail import TITLE_REGION as UNIT_DETAIL_TITLE_REGION
from ggge_ai_2.interpreter.elements.unit_detail_list import (
    ListCard,
    ListKind,
    list_cards,
    list_headers,
)
from ggge_ai_2.interpreter.elements.unit_list import UnitListButton, unit_list
from ggge_ai_2.interpreter.elements.unit_panel import left_unit_panel, right_unit_panel
from ggge_ai_2.interpreter.elements.weapon_info import LEGEND_BOX as WEAPON_INFO_LEGEND_BOX
from ggge_ai_2.interpreter.elements.weapon_info import SCORE as WEAPON_INFO_SCORE
from ggge_ai_2.interpreter.elements.weapon_info import TITLE_BOX as WEAPON_INFO_TITLE_BOX
from ggge_ai_2.interpreter.elements.weapon_info import element_box, search
from ggge_ai_2.interpreter.phase_cue import TITLE_BAND, phase
from ggge_ai_2.screenmodel.contract import ModelElement, Rect, SeenElement

WIDTH, HEIGHT = 2340, 1080
# The ring of the round button has its radius in heights of the frame.
ROUND_BOX: Region = (
    ROUND_CENTER[0] - ROUND_RADII[1] * HEIGHT / WIDTH,
    ROUND_CENTER[1] - ROUND_RADII[1],
    ROUND_CENTER[0] + ROUND_RADII[1] * HEIGHT / WIDTH,
    ROUND_CENTER[1] + ROUND_RADII[1],
)
TITLE_BAND_REGION: Region = (
    TITLE_BAND[0] / WIDTH,
    TITLE_BAND[1] / HEIGHT,
    TITLE_BAND[2] / WIDTH,
    TITLE_BAND[3] / HEIGHT,
)
# The panel of the title. It also holds the band, the TURN box and the count of the
# destroyed enemies.
TITLE_PANEL: Region = (150 / WIDTH, 5 / HEIGHT, 800 / WIDTH, 112 / HEIGHT)
# The box takes in the white outline of the capsule. The shape check samples the middle of
# that outline.
FAST_FORWARD_CAPSULE: Region = (1934 / WIDTH, 16 / HEIGHT, 2105 / WIDTH, 89 / HEIGHT)
# The whole button. The button moves down by 235 px when the card row closes.
UNIT_LIST_BOXES: dict[UnitListButton, Region] = {
    UnitListButton.OPEN: (1798 / WIDTH, 728 / HEIGHT, 2170 / WIDTH, 802 / HEIGHT),
    UnitListButton.CLOSED: (1798 / WIDTH, 963 / HEIGHT, 2170 / WIDTH, 1037 / HEIGHT),
}


def pixel_box(image: np.ndarray, region: Region) -> Rect:
    height, width = image.shape[:2]
    left, top, right, bottom = region
    return int(left * width), int(top * height), int(right * width), int(bottom * height)


@dataclass(frozen=True)
class ShapeDetector:
    element: ModelElement
    region: Region
    present: Callable[[np.ndarray], bool]

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        if not self.present(image):
            return ()
        return (SeenElement(self.element, None, pixel_box(image, self.region)),)


@dataclass(frozen=True)
class GatedDetector:
    """Detect the 'parts' only in a frame where 'gate' finds its element."""

    gate: ElementDetector
    parts: tuple[ElementDetector, ...]

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        found = self.gate.detect(image)
        if not found:
            return ()
        return (*found, *(seen for part in self.parts for seen in part.detect(image)))


@dataclass(frozen=True)
class ContentDetector:
    element: ModelElement
    region: Region
    read: Callable[[np.ndarray], str | None]

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        content = self.read(image)
        if content is None:
            return ()
        return (SeenElement(self.element, content, pixel_box(image, self.region)),)


@dataclass(frozen=True)
class TemplateDetector:
    element: ModelElement
    template: str
    search: Rect
    threshold: float
    # The box of the element, as offsets from the top left of the match.
    box: Rect

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        score, (x, y) = locate(image, self.search, self.template)
        if score < self.threshold:
            return ()
        left, top, right, bottom = self.box
        return (SeenElement(self.element, None, (x + left, y + top, x + right, y + bottom)),)


NOTICE_BUTTONS = {
    NoticePlace.LEFT: ModelElement.NOTICE_LEFT_BUTTON,
    NoticePlace.RIGHT: ModelElement.NOTICE_RIGHT_BUTTON,
    NoticePlace.CENTER: ModelElement.NOTICE_CENTER_BUTTON,
}


@dataclass(frozen=True)
class NoticeDetector:
    """Detect the notice window, then its buttons, then the text that tells equal buttons apart."""

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        frame = notice_frame(image)
        if frame.score < FRAME_SCORE:
            return ()
        found = [SeenElement(ModelElement.NOTICE_FRAME, None, frame.box)]
        labels: set[NoticeButton] = set()
        for place in NoticePlace:
            shape = notice_button(image, place)
            if shape.score < BUTTON_SCORE:
                continue
            if place is NoticePlace.RIGHT and not is_blue(image, shape.box):
                continue
            label = notice_label(image, place)
            if label is not None:
                labels.add(label)
            content = None if label is None else label.value
            found.append(SeenElement(NOTICE_BUTTONS[place], content, shape.box))
        if NoticeButton.RETURN_TO_TITLE in labels:
            read = notice_error_code(image)
            if read is not None:
                code, box = read
                found.append(SeenElement(ModelElement.NOTICE_ERROR_CODE, code.value, box))
        if NoticeButton.SORTIE in labels:
            read = notice_message(image)
            if read is not None:
                message, box = read
                found.append(SeenElement(ModelElement.NOTICE_MESSAGE, message.value, box))
        return found


@dataclass(frozen=True)
class AdDetector:
    """Detect the frame of an advertisement, then its buttons with their text."""

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        frame = outline(image, AD_FRAME_BOX, "ad_frame")
        if frame.score < AD_FRAME_SCORE:
            return ()
        found = [SeenElement(ModelElement.AD_FRAME, None, frame.box)]
        for button, box in AD_BUTTON_BOXES.items():
            shape = outline(image, box, f"ad_button_{button.value}")
            if shape.score >= BUTTON_SCORE and has_text(
                image, AD_LABEL_BOXES[button], f"ad_label_{button.value}"
            ):
                found.append(SeenElement(ModelElement.AD_BUTTON, button.value, shape.box))
        return found


@dataclass(frozen=True)
class StageSelectDetector:
    """Detect the bar and the title of a page, then only the parts that this page can have."""

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        found: list[SeenElement] = []
        titled = stage_select.page_title(image)
        title = None if titled is None else titled[0]
        if titled is not None:
            found.append(SeenElement(ModelElement.PAGE_TITLE, titled[0].value, titled[1]))
        if title is stage_select.PageTitle.SORTIE_PREP:
            return (*found, *_sortie_prep_parts(image))
        bar = stage_select.shape_box(image, stage_select.NAV_BAR_BOX, "nav_bar")
        if bar is None:
            return found
        tab = stage_select.nav_tab(image)
        found.append(_seen(ModelElement.NAV_BAR, tab, bar))
        found += [
            _seen(ModelElement.NAV_BUTTON, button, box)
            for button, box in stage_select.nav_buttons(image)
        ]
        if tab is stage_select.NavTab.HOME:
            found += _hall_parts(image)
        elif title is stage_select.PageTitle.STAGES:
            found += [
                _seen(ModelElement.ENTRANCE_CARD, entrance, box)
                for entrance, box in stage_select.entrances(image)
            ]
            found += [
                _seen(ModelElement.ENTRANCE_LOCK, entrance, box)
                for entrance, box in stage_select.locked_entrances(image)
            ]
        elif title is stage_select.PageTitle.MAIN_STAGES:
            found += [*_series_parts(image), *_page_button(image)]
        elif title is stage_select.PageTitle.SELECT_STAGE:
            found += [*_stage_list_parts(image), *_page_button(image)]
        return found


def _seen(element: ModelElement, content: StrEnum | None, box: Rect) -> SeenElement:
    return SeenElement(element, None if content is None else content.value, box)


def _hall_parts(image: np.ndarray) -> Iterator[SeenElement]:
    side = stage_select.shape_box(image, stage_select.HALL_SIDE_BAR_BOX, "hall_side_bar")
    if side is not None:
        yield SeenElement(ModelElement.HALL_SIDE_BAR, None, side)
        for button, box in stage_select.side_buttons(image):
            yield _seen(ModelElement.HALL_SIDE_BUTTON, button, box)
    sortie = stage_select.shape_box(image, stage_select.HALL_SORTIE_BOX, "hall_sortie")
    if sortie is not None:
        read = has_text(image, stage_select.HALL_SORTIE_TEXT_BOX, "text_hall_sortie")
        yield SeenElement(ModelElement.HALL_SORTIE_BUTTON, "sortie" if read else None, sortie)


def _series_parts(image: np.ndarray) -> Iterator[SeenElement]:
    cards = list(series_cards(image))
    if cards:
        yield SeenElement(ModelElement.SERIES_STRIP, None, stage_select.SERIES_STRIP_BOX)
    for series, box in cards:
        yield _seen(ModelElement.SERIES_CARD, series, box)
    for element, box, name in (
        (ModelElement.SERIES_CHALLENGE_BUTTON, stage_select.CHALLENGE_BOX, "challenge"),
        (ModelElement.SERIES_HISTORY_STAGE_BUTTON, stage_select.HISTORY_STAGE_BOX, "history_stage"),
        (ModelElement.SERIES_ROADMAP_BUTTON, stage_select.ROADMAP_BOX, "roadmap"),
    ):
        if has_text(image, box, f"text_series_{name}"):
            yield SeenElement(element, None, box)


def _stage_list_parts(image: np.ndarray) -> Iterator[SeenElement]:
    if stage_select.has_stage_nodes(image):
        yield SeenElement(ModelElement.STAGE_STRIP, None, stage_select.STAGE_STRIP_BOX)
        for node in stage_nodes(image):
            yield SeenElement(ModelElement.STAGE_NODE, str(node.stage), node.box)
            if node.selected:
                yield SeenElement(ModelElement.SELECTED_STAGE, str(node.stage), node.box)
            # Both have the box of their stage, which tells the stage that they belong to.
            if node.state is not None:
                yield SeenElement(ModelElement.STAGE_STATE, node.state.value, node.box)
            if node.stars is not None:
                yield SeenElement(ModelElement.STAGE_STARS, str(node.stars), node.box)
    info = stage_select.shape_box(image, stage_select.STAGE_INFO_BOX, "stage_info")
    if info is not None:
        yield SeenElement(ModelElement.STAGE_INFO_PANEL, None, info)
    skip = stage_select.shape_box(image, stage_select.SKIP_BUTTON_BOX, "skip_button")
    if skip is not None:
        yield _seen(ModelElement.STAGE_SKIP_BUTTON, stage_select.skip_button_text(image), skip)


def _page_button(image: np.ndarray) -> Iterator[SeenElement]:
    box = stage_select.page_button(image)
    if box is None:
        return
    button = stage_select.page_button_text(image)
    yield _seen(ModelElement.PAGE_BUTTON, button, box)
    if button is not None and stage_select.is_locked(image, button):
        yield _seen(ModelElement.PAGE_BUTTON_LOCK, button, box)


def _sortie_prep_parts(image: np.ndarray) -> Iterator[SeenElement]:
    for squad, box in stage_select.squads(image):
        yield _seen(ModelElement.SQUAD_BUTTON, squad, box)
    for number, box in stage_select.unit_blocks(image):
        yield SeenElement(ModelElement.UNIT_BLOCK, str(number), box)
        # The state has the box of its block, which tells the block that it belongs to.
        state = stage_select.unit_block_state(image, number)
        if state is not None:
            yield SeenElement(ModelElement.UNIT_BLOCK_STATE, state.value, box)
        if state is stage_select.UnitBlockState.FILLED:
            pilot = stage_select.pilot_block(box)
            yield SeenElement(ModelElement.PILOT_BLOCK, str(number), pilot)
    for element, found in (
        (
            ModelElement.SUPPORT_PICTURE,
            stage_select.shape_box(image, stage_select.SUPPORT_PICTURE_BOX, "support_picture"),
        ),
        (ModelElement.SUPPORT_INFO, stage_select.support_info(image)),
    ):
        if found is not None:
            yield SeenElement(element, None, found)
    for button, box in stage_select.formation_buttons(image):
        yield _seen(ModelElement.FORMATION_BUTTON, button, box)
        if button is not None and stage_select.is_locked(image, button):
            yield _seen(ModelElement.FORMATION_BUTTON_LOCK, button, box)
    sortie = stage_select.shape_box(image, stage_select.SORTIE_BUTTON_BOX, "sortie_button")
    if sortie is not None:
        content = "sortie" if stage_select.has_sortie_text(image) else None
        yield SeenElement(ModelElement.SORTIE_BUTTON, content, sortie)
        cost = stage_select.sortie_cost(image)
        if cost is not None:
            yield SeenElement(ModelElement.SORTIE_COST, str(cost), stage_select.SORTIE_COST_BOX)


@dataclass(frozen=True)
class PlaceDetector:
    element: ModelElement
    places: Callable[[np.ndarray], tuple[Rect, ...]]

    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        return tuple(SeenElement(self.element, None, box) for box in self.places(image))


LIST_CARDS = {
    ListCard.WEAPON: ModelElement.UNIT_DETAIL_WEAPON_CARD,
    ListCard.SKILL: ModelElement.UNIT_DETAIL_SKILL_CARD,
    ListCard.ABILITY: ModelElement.UNIT_DETAIL_ABILITY_CARD,
}
LIST_HEADERS = {
    ListKind.ACTION: ModelElement.UNIT_DETAIL_ACTION_HEADER,
    ListKind.ABILITY: ModelElement.UNIT_DETAIL_ABILITY_HEADER,
}


@dataclass(frozen=True)
class UnitDetailListDetector:
    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        return (
            *(SeenElement(LIST_CARDS[kind], None, box) for kind, box in list_cards(image)),
            *(SeenElement(LIST_HEADERS[kind], None, box) for kind, box in list_headers(image)),
        )


@dataclass(frozen=True)
class AutoKeyDetector:
    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        present, mode = detect_auto_key(image)
        if not present:
            return ()
        return (
            SeenElement(
                ModelElement.AUTO_KEY,
                None if mode is None else mode.value,
                pixel_box(image, AUTO_RECT),
            ),
        )


@dataclass(frozen=True)
class UnitListDetector:
    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        state = unit_list(image)
        if state is UnitListButton.ABSENT:
            return ()
        box = pixel_box(image, UNIT_LIST_BOXES[state])
        return (SeenElement(ModelElement.UNIT_LIST_BUTTON, state.value, box),)


def _shifted_box(image: np.ndarray, region: Region, dx: int) -> Rect:
    left, top, right, bottom = pixel_box(image, region)
    width = image.shape[1]
    return max(0, left + dx), top, min(width, right + dx), bottom


@dataclass(frozen=True)
class TurnBoxDetector:
    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        dx = turn_box_shift(image)
        if dx is None:
            return ()
        return (SeenElement(ModelElement.TURN_BOX, None, _shifted_box(image, TURN_BOX_REGION, dx)),)


@dataclass(frozen=True)
class TopLeftTitleDetector:
    def detect(self, image: np.ndarray) -> Sequence[SeenElement]:
        found = top_left_title_match(image)
        if found is None:
            return ()
        title, dx = found
        return (
            SeenElement(
                ModelElement.TOP_LEFT_TITLE,
                title.value,
                _shifted_box(image, TITLE_PANEL, dx),
            ),
        )


def _phase(image: np.ndarray) -> str | None:
    read = phase(image)
    return None if read is None else read.value


def _round(image: np.ndarray) -> str | None:
    kind = round_button(image)
    return None if kind is None else kind.value


def _unit_detail_shape(name: str) -> Callable[[np.ndarray], bool]:
    return lambda image: has_unit_detail_shape(image, name)


def _unit_detail_tab(image: np.ndarray) -> str | None:
    tab = unit_detail_tab(image)
    return None if tab is UnitDetailTab.ABSENT else tab.value


def _unit_detail_bottom(image: np.ndarray) -> str | None:
    bottom = unit_detail_bottom(image)
    return None if bottom is UnitDetailBottom.ABSENT else bottom.value


def _text(element: ModelElement, name: str, box: Rect) -> ShapeDetector:
    return ShapeDetector(element, _region(box), lambda image: has_text(image, box, name))


def _region(box: Rect) -> Region:
    left, top, right, bottom = box
    return left / WIDTH, top / HEIGHT, right / WIDTH, bottom / HEIGHT


UNIT_DETAIL_PARTS: dict[str, ModelElement] = {
    "detail_button": ModelElement.UNIT_DETAIL_DETAIL_BUTTON,
    "pilot_panel": ModelElement.UNIT_DETAIL_PILOT_PANEL,
    "box_weapons": ModelElement.UNIT_DETAIL_BOX_WEAPONS,
    "box_abilities": ModelElement.UNIT_DETAIL_BOX_ABILITIES,
    "box_parts": ModelElement.UNIT_DETAIL_BOX_PARTS,
    "box_pilot_skills": ModelElement.UNIT_DETAIL_BOX_PILOT_SKILLS,
    "box_pilot_abilities": ModelElement.UNIT_DETAIL_BOX_PILOT_ABILITIES,
    "mech_card": ModelElement.UNIT_DETAIL_MECH_CARD,
    "pilot_card": ModelElement.UNIT_DETAIL_PILOT_CARD,
}

DETECTORS: tuple[ElementDetector, ...] = (
    TurnBoxDetector(),
    TopLeftTitleDetector(),
    ContentDetector(ModelElement.TITLE_BAND, TITLE_BAND_REGION, _phase),
    ContentDetector(ModelElement.ROUND_BUTTON, ROUND_BOX, _round),
    ShapeDetector(ModelElement.FAST_FORWARD, FAST_FORWARD_CAPSULE, has_fast_forward),
    ShapeDetector(ModelElement.TAP_TO_NEXT, TAP_TO_NEXT_REGION, has_tap_to_next),
    AutoKeyDetector(),
    UnitListDetector(),
    ShapeDetector(ModelElement.OVERLAY_FRAME, OVERLAY_FRAME_REGION, has_overlay_frame),
    # A part of the unit detail page counts only with the title of the page. On a decoded video
    # frame of the map, the terrain box and the grid lines can give the shape of the pilot
    # panel, and the box of a false panel hides the map cells under it.
    GatedDetector(
        ShapeDetector(
            ModelElement.UNIT_DETAIL_TITLE, UNIT_DETAIL_TITLE_REGION, has_unit_detail_title
        ),
        (
            ShapeDetector(ModelElement.UNIT_DETAIL_MECH_PANEL, MECH_PANEL_REGION, has_mech_panel),
            *(
                ShapeDetector(element, SHAPE_REGIONS[name], _unit_detail_shape(name))
                for name, element in UNIT_DETAIL_PARTS.items()
            ),
            ContentDetector(ModelElement.UNIT_DETAIL_TABS, TAB_BAR_REGION, _unit_detail_tab),
            ContentDetector(ModelElement.UNIT_DETAIL_BOTTOM, BOTTOM_REGION, _unit_detail_bottom),
            UnitDetailListDetector(),
        ),
    ),
    # The windows over the unit detail page hide its title, and their screens need the close
    # button.
    ShapeDetector(
        ModelElement.UNIT_DETAIL_CLOSE_BUTTON,
        SHAPE_REGIONS["close_button"],
        _unit_detail_shape("close_button"),
    ),
    TemplateDetector(
        ModelElement.MENU_KEY, "key_menu", MENU_KEY_SEARCH, TEMPLATE_SCORE, MENU_KEY_BOX
    ),
    TemplateDetector(
        ModelElement.END_TURN_BUTTON, "end_turn", END_TURN_SEARCH, TEMPLATE_SCORE, END_TURN_BOX
    ),
    TemplateDetector(
        ModelElement.CHANGE_DEPLOY_BUTTON,
        "change_deploy",
        CHANGE_DEPLOY_SEARCH,
        TEMPLATE_SCORE,
        CHANGE_DEPLOY_BOX,
    ),
    TemplateDetector(ModelElement.PROMPT, "prompt", PROMPT_SEARCH, TEMPLATE_SCORE, PROMPT_BOX),
    TemplateDetector(ModelElement.BACK_BUTTON, "back", BACK_SEARCH, TEMPLATE_SCORE, BACK_BOX),
    TemplateDetector(
        ModelElement.STANDBY_BUTTON, "standby", STANDBY_SEARCH, TEMPLATE_SCORE, STANDBY_BOX
    ),
    TemplateDetector(
        ModelElement.SKILL_BUTTON, "arc_skill", SKILL_SEARCH, TEMPLATE_SCORE, SKILL_BOX
    ),
    TemplateDetector(
        ModelElement.SWITCH_TARGET_BUTTON,
        "arc_switch_target",
        SWITCH_TARGET_SEARCH,
        TEMPLATE_SCORE,
        SWITCH_TARGET_BOX,
    ),
    TemplateDetector(
        ModelElement.SWITCH_UNIT_ARROWS,
        "switch_unit",
        SWITCH_UNIT_SEARCH,
        SWITCH_UNIT_SCORE,
        SWITCH_UNIT_BOX,
    ),
    PlaceDetector(ModelElement.UNIT_CARD, unit_cards),
    PlaceDetector(ModelElement.CHOICE_BUTTON, choice_buttons),
    PlaceDetector(ModelElement.PILOT_ROW, pilot_row),
    PlaceDetector(ModelElement.LEFT_UNIT_PANEL, left_unit_panel),
    PlaceDetector(ModelElement.RIGHT_UNIT_PANEL, right_unit_panel),
    PlaceDetector(ModelElement.DESCRIPTION_PANEL, description_panel),
    TemplateDetector(
        ModelElement.WEAPON_INFO_TITLE,
        "weapon_info_title",
        search(WEAPON_INFO_TITLE_BOX),
        WEAPON_INFO_SCORE,
        element_box(WEAPON_INFO_TITLE_BOX),
    ),
    TemplateDetector(
        ModelElement.WEAPON_INFO_LEGEND,
        "weapon_info_legend",
        search(WEAPON_INFO_LEGEND_BOX),
        WEAPON_INFO_SCORE,
        element_box(WEAPON_INFO_LEGEND_BOX),
    ),
    TemplateDetector(
        ModelElement.MECH_PROPERTY_LIST_CORNER,
        "mech_property_list_corner",
        search(MECH_PROPERTY_CORNER_BOX),
        WEAPON_INFO_SCORE,
        element_box(MECH_PROPERTY_CORNER_BOX),
    ),
    TemplateDetector(
        ModelElement.MECH_PROPERTY_LIST_TITLE,
        "mech_property_list_title",
        search(MECH_PROPERTY_TITLE_BOX),
        WEAPON_INFO_SCORE,
        element_box(MECH_PROPERTY_TITLE_BOX),
    ),
    NoticeDetector(),
    AdDetector(),
    _text(ModelElement.BATTLE_MENU_TITLE, "battle_menu_title", BATTLE_MENU_TITLE_BOX),
    _text(ModelElement.BATTLE_MENU_GIVE_UP_BUTTON, "battle_menu_give_up", BATTLE_MENU_GIVE_UP_BOX),
    _text(ModelElement.BATTLE_MENU_RETRY_BUTTON, "battle_menu_retry", BATTLE_MENU_RETRY_BOX),
    _text(ModelElement.GAME_TITLE_MENU_BUTTON, "game_title_menu", GAME_TITLE_MENU_BOX),
    _text(
        ModelElement.GAME_TITLE_DATA_SYNC_BUTTON,
        "game_title_data_sync",
        GAME_TITLE_DATA_SYNC_BOX,
    ),
    _text(ModelElement.DOWNLOAD_LABEL, "download_label", DOWNLOAD_LABEL_BOX),
    _text(ModelElement.DOWNLOAD_NOTE, "download_note", DOWNLOAD_NOTE_BOX),
    StageSelectDetector(),
)
