from __future__ import annotations

import subprocess

import cv2
import numpy as np
import pytest

from ggge_ai_2.stream import adb

PNG = cv2.imencode(".png", np.full((4, 6, 3), 90, np.uint8))[1].tobytes()


class FakeRun:
    def __init__(self, timeouts: int) -> None:
        self.timeouts = timeouts
        self.calls: list[list[str]] = []

    def __call__(
        self, argv: list[str], timeout: float, **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(argv)
        if len(self.calls) <= self.timeouts:
            raise subprocess.TimeoutExpired(argv, timeout)
        return subprocess.CompletedProcess(argv, 0, stdout=PNG)


def test_a_capture_that_times_out_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun(timeouts=2)
    monkeypatch.setattr(adb.subprocess, "run", run)

    assert adb.screencap("serial").shape == (4, 6, 3)
    assert len(run.calls) == 3


def test_the_last_timeout_is_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeRun(timeouts=adb.SCREENCAP_TRIES)
    monkeypatch.setattr(adb.subprocess, "run", run)

    with pytest.raises(subprocess.TimeoutExpired):
        adb.screencap("serial")
    assert len(run.calls) == adb.SCREENCAP_TRIES


def test_a_failed_capture_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def fail(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        nonlocal calls
        calls += 1
        raise subprocess.CalledProcessError(1, argv)

    monkeypatch.setattr(adb.subprocess, "run", fail)

    with pytest.raises(subprocess.CalledProcessError):
        adb.screencap("serial")
    assert calls == 1
