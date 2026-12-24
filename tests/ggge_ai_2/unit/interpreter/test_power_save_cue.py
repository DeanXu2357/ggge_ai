from dataclasses import dataclass, field

import numpy as np
import pytest

from ggge_ai_2.interpreter.contract import Screen, Situation
from ggge_ai_2.interpreter.power_save_cue import (
    PowerSaveCueInterpreter,
    dim_metrics,
    lock_icon_score,
    power_save_screen,
)
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import Case, cases, load_image

POWER_SAVE_SCREENS = {"lock": Screen.POWER_SAVE_LOCK, "dim": Screen.POWER_SAVE_DIM, None: None}


@dataclass
class _FakeInner:
    situation: Situation | None
    calls: list[int] = field(default_factory=list[int])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.calls.append(frame.seq)
        return self.situation


def _frame(case: Case) -> Frame:
    return Frame(load_image(case), captured_at=1.0, seq=case.index)


@pytest.mark.parametrize("case", cases(), ids=[case.id for case in cases()])
def test_power_save_screen_reads_the_labeled_power_save(case: Case) -> None:
    image = load_image(case)

    metrics = dim_metrics(image)
    assert power_save_screen(image) is POWER_SAVE_SCREENS[case.power_save], (
        f"mean={metrics.mean:.1f} highlight={metrics.highlight} span={metrics.span}"
        f" macro_std={metrics.macro_std:.2f} edge_share={metrics.edge_share:.4f}"
        f" lock_icon_score={lock_icon_score(image):.3f}"
    )


def test_dark_frame_with_bright_text_is_not_dim() -> None:
    image = np.zeros((1080, 2340, 3), np.uint8)
    image[500:560, 1000:1220] = 255

    assert power_save_screen(image) is None


@pytest.mark.parametrize("level", (0, 12))
def test_pure_black_and_flat_dark_frames_are_not_dim(level: int) -> None:
    image = np.full((1080, 2340, 3), level, np.uint8)

    assert power_save_screen(image) is None


def test_noisy_dark_frame_without_layout_is_not_dim() -> None:
    rng = np.random.default_rng(0)
    image = np.clip(rng.normal(10, 2.0, (1080, 2340, 3)), 0, 255).astype(np.uint8)

    assert power_save_screen(image) is None


def test_smooth_dark_gradient_without_edges_is_not_dim() -> None:
    gradient = np.broadcast_to(np.linspace(0, 22, 2340, dtype=np.uint8), (1080, 2340))
    image = np.stack([gradient] * 3, axis=-1)

    assert power_save_screen(image) is None


@pytest.mark.parametrize(
    "case_id",
    ("rec20261014-468", "rec20261014-1585", "rec20261014-1745", "rec20261014-6"),
)
@pytest.mark.parametrize("scale", (0.10, 0.05))
def test_dimmed_real_screens_read_as_power_save_dim(case_id: str, scale: float) -> None:
    case = next(item for item in cases() if item.id == case_id)
    dimmed = np.round(load_image(case).astype(np.float32) * scale).astype(np.uint8)

    assert power_save_screen(dimmed) is Screen.POWER_SAVE_DIM


def test_power_save_frame_reads_without_the_inner() -> None:
    case = next(case for case in cases() if case.power_save == "lock")
    inner = _FakeInner(Situation(case.index, Screen.SERIES_LIST))

    situation = PowerSaveCueInterpreter(inner).interpret(_frame(case), frozenset())

    assert situation == Situation(case.index, Screen.POWER_SAVE_LOCK, None)
    assert inner.calls == []


def test_other_frame_goes_to_the_inner() -> None:
    case = next(case for case in cases() if case.power_save is None)
    inner = _FakeInner(Situation(case.index, Screen.SERIES_LIST))

    situation = PowerSaveCueInterpreter(inner).interpret(_frame(case), frozenset())

    assert situation == Situation(case.index, Screen.SERIES_LIST)
    assert inner.calls == [case.index]
