from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.auto_cue import AUTO_SCREENS, AutoCueInterpreter
from ggge_ai_2.interpreter.contract import AutoMode, Screen, Situation
from ggge_ai_2.interpreter.elements.auto_key import (
    AUTO_BG_STD_MAX,
    AUTO_INTERIOR_IOU,
    AUTO_RECT,
    auto_bg_color_std,
    auto_blue_fraction,
    auto_interior_iou,
    auto_mode,
    auto_red_fraction,
    auto_shape_score,
    has_auto_key,
)
from ggge_ai_2.interpreter.elements.detectors import AutoKeyDetector
from ggge_ai_2.interpreter.elements.region import crop
from ggge_ai_2.screenmodel.contract import ModelElement
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import Case, cases, load_image

AUTO_CASES = [case for case in cases() if case.auto is not None]
SCREEN_VALUES = {screen.value for screen in Screen}
AUTO_SCREEN_VALUES = {screen.value for screen in AUTO_SCREENS}
AUTO_SCREEN_CASES = [case for case in cases() if case.screen in AUTO_SCREEN_VALUES]
AUTO_ABSENT_SCREENS = (
    "unit_detail_action",
    "unit_detail_ability",
    "unit_detail_summary",
    "loading",
    "story_stage_list",
    "sortie_prep",
)
AUTO_ABSENT_CASES = [
    next(case for case in cases() if case.screen == screen) for screen in AUTO_ABSENT_SCREENS
]

BRIGHT_MAP = (
    Path(__file__).resolve().parents[3] / "fixtures/decoded/auto_key_bright_map_x1700_y0.png"
)


@dataclass
class _FakeInner:
    situation: Situation | None

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        return self.situation


def _frame(case: Case) -> Frame:
    return Frame(load_image(case), captured_at=1.0, seq=case.index)


@pytest.mark.parametrize("case", AUTO_SCREEN_CASES, ids=[case.id for case in AUTO_SCREEN_CASES])
def test_auto_mode_reads_the_labeled_mode(case: Case) -> None:
    image = load_image(case)

    assert auto_mode(image) is case.auto, (
        f"shape={auto_shape_score(image):.3f}"
        f" iou={auto_interior_iou(image):.3f}"
        f" bg_std={auto_bg_color_std(image):.1f}"
        f" blue={auto_blue_fraction(image):.3f}"
        f" red={auto_red_fraction(image):.3f}"
    )


@pytest.mark.parametrize("case", AUTO_SCREEN_CASES, ids=[case.id for case in AUTO_SCREEN_CASES])
def test_auto_key_is_present_on_every_auto_screen_case(case: Case) -> None:
    image = load_image(case)

    assert has_auto_key(image) is True, f"shape={auto_shape_score(image):.3f}"


def test_auto_key_detector_keeps_the_box_with_none_content_when_obscured() -> None:
    obscured = next(case for case in cases() if case.id == "rec20261014-504")

    found = AutoKeyDetector().detect(load_image(obscured))

    assert len(found) == 1
    assert found[0].element is ModelElement.AUTO_KEY
    assert found[0].content is None
    left, top, right, bottom = found[0].box
    assert right > left and bottom > top


@pytest.mark.parametrize("case", AUTO_ABSENT_CASES, ids=[case.id for case in AUTO_ABSENT_CASES])
def test_auto_key_is_absent_on_screens_without_the_button(case: Case) -> None:
    image = load_image(case)

    assert has_auto_key(image) is False, f"shape={auto_shape_score(image):.3f}"
    assert auto_mode(image) is None
    assert AutoKeyDetector().detect(image) == ()


def test_uneven_color_inside_the_pill_returns_none() -> None:
    clean = next(case for case in cases() if case.id == "map20261026-51")
    tinted = load_image(clean).copy()
    patch = crop(tinted, AUTO_RECT)
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    left_bg = np.zeros(gray.shape, bool)
    left_bg[:, : gray.shape[1] // 2] = gray[:, : gray.shape[1] // 2] < 140
    # Shift B and R with matching grayscale luminance (0.114*120 ~= 0.299*46) so Otsu IoU holds.
    shifted = patch.astype(np.int16)
    shifted[left_bg, 0] += 120
    shifted[left_bg, 2] -= 46
    patch[:] = np.clip(shifted, 0, 255).astype(np.uint8)

    assert has_auto_key(tinted) is True
    assert auto_interior_iou(tinted) >= AUTO_INTERIOR_IOU
    assert auto_bg_color_std(tinted) > AUTO_BG_STD_MAX
    assert auto_mode(tinted) is None


def test_reads_manual_when_the_map_shows_through_the_pill() -> None:
    clean = next(case for case in cases() if case.id == "map20261026-51")
    over_map = load_image(clean).copy()
    patch = crop(over_map, AUTO_RECT)
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    left_bg = np.zeros(gray.shape, bool)
    left_bg[:, : gray.shape[1] // 2] = gray[:, : gray.shape[1] // 2] < 140
    # The green ground of the stage 'gundam-hard-1' (run 20261224-014501, frame 11321).
    shifted = patch.astype(np.int16)
    shifted[left_bg] += np.array((10, 78, 45), np.int16)
    patch[:] = np.clip(shifted, 0, 255).astype(np.uint8)

    assert auto_interior_iou(over_map) >= AUTO_INTERIOR_IOU
    assert auto_bg_color_std(over_map) > AUTO_BG_STD_MAX
    assert auto_mode(over_map) is AutoMode.MANUAL


def test_reads_manual_when_a_bright_part_of_the_map_is_behind_the_letters() -> None:
    # Run 20261224-031623, frame 271765: the automatic threshold takes the map for letters.
    corner = cv2.imread(str(BRIGHT_MAP))
    assert corner is not None
    image = np.zeros((1080, 2340, 3), np.uint8)
    image[0 : corner.shape[0], 1700 : 1700 + corner.shape[1]] = corner

    assert auto_interior_iou(image) < AUTO_INTERIOR_IOU
    assert auto_mode(image) is AutoMode.MANUAL


@pytest.mark.parametrize("case", cases(), ids=[case.id for case in cases()])
def test_dataset_labels_auto_only_on_auto_screens(case: Case) -> None:
    if case.auto is not None:
        assert case.screen in AUTO_SCREEN_VALUES, (
            f"dataset error: screen {case.screen} has auto {case.auto}"
            " but AUTO_SCREENS does not hold it"
        )


SCREEN_CASES = [case for case in cases() if case.screen in SCREEN_VALUES]


@pytest.mark.parametrize("case", SCREEN_CASES, ids=[case.id for case in SCREEN_CASES])
def test_sets_the_labeled_auto_mode_on_the_inner_screen(case: Case) -> None:
    screen = Screen(case.screen)
    if case.auto is not None:
        assert screen in AUTO_SCREENS, f"dataset error: screen {case.screen} has auto {case.auto}"
    inner = _FakeInner(Situation(case.index, screen))

    situation = AutoCueInterpreter(inner).interpret(_frame(case), frozenset())

    assert situation == Situation(case.index, screen, auto=case.auto)


def test_sets_none_outside_auto_screens() -> None:
    case = next(case for case in AUTO_CASES if case.auto is AutoMode.FULL)
    inner = _FakeInner(Situation(case.index, Screen.NON_PLAYER_PHASE_BATTLE_VIEW, AutoMode.FULL))

    situation = AutoCueInterpreter(inner).interpret(_frame(case), frozenset())

    assert situation == Situation(case.index, Screen.NON_PLAYER_PHASE_BATTLE_VIEW, auto=None)


def test_passes_none_through() -> None:
    frame = _frame(AUTO_CASES[0])

    assert AutoCueInterpreter(_FakeInner(None)).interpret(frame, frozenset()) is None
