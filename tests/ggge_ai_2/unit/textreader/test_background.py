from __future__ import annotations

import threading
from contextvars import ContextVar

import numpy as np
import pytest

from ggge_ai_2.textreader.background import BackgroundTextReader
from ggge_ai_2.textreader.contract import TextKind

WAIT = 5.0
LOGO = ("機動戦士ガンダム",)


def image(key: int) -> np.ndarray:
    return np.full((4, 6, 3), key, np.uint8)


class FakeReader:
    """Give the first pixel as the text. A closed gate holds each read."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.gate.set()
        self.lock = threading.Lock()
        self.reads: list[tuple[int, TextKind]] = []
        self.converted: list[tuple[str, ...]] = []
        self.failures = 0
        self.running = 0
        self.most_running = 0
        self.both = threading.Event()

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        with self.lock:
            self.reads.append((int(image[0, 0, 0]), kind))
            self.running += 1
            self.most_running = max(self.most_running, self.running)
            if self.running == 2:
                self.both.set()
            failed = len(self.reads) <= self.failures
        assert self.gate.wait(WAIT)
        with self.lock:
            self.running -= 1
        if failed:
            return None
        return LOGO if kind is TextKind.LOGO else (str(image[0, 0, 0]),)

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        self.converted.append(lines)
        return "機動戰士鋼彈"


def test_read_ahead_does_not_wait_and_read_gives_its_answer() -> None:
    inner = FakeReader()
    inner.gate.clear()
    with BackgroundTextReader(inner, 1) as reader:
        reader.read_ahead(image(1), TextKind.NAME)
        reader.read_ahead(image(2), TextKind.NAME)
        inner.gate.set()

        assert reader.read(image(2), TextKind.NAME) == ("2",)
        assert reader.read(image(1), TextKind.NAME) == ("1",)

    assert len(inner.reads) == 2


def test_the_same_crop_is_read_once_for_each_kind() -> None:
    inner = FakeReader()
    with BackgroundTextReader(inner, 1) as reader:
        for kind in (TextKind.NAME, TextKind.NAME, TextKind.TEXT):
            reader.read_ahead(image(1), kind)
        for kind in (TextKind.NAME, TextKind.TEXT):
            assert reader.read(image(1), kind) == ("1",)

    assert sorted(inner.reads) == [(1, TextKind.NAME), (1, TextKind.TEXT)]


def test_a_crop_without_text_is_asked_again() -> None:
    inner = FakeReader()
    inner.failures = 1
    with BackgroundTextReader(inner, 1) as reader:
        reader.read_ahead(image(1), TextKind.NAME)

        assert reader.read(image(1), TextKind.NAME) is None
        assert reader.read(image(1), TextKind.NAME) == ("1",)

    assert len(inner.reads) == 2


@pytest.mark.parametrize("ahead", [True, False])
def test_a_logo_gets_its_chinese_name_once(ahead: bool) -> None:
    inner = FakeReader()
    with BackgroundTextReader(inner, 1) as reader:
        if ahead:
            reader.read_ahead(image(1), TextKind.LOGO)
        lines = reader.read(image(1), TextKind.LOGO)
        assert lines is not None and lines == LOGO
        assert reader.to_chinese(lines) == "機動戰士鋼彈"

    assert inner.converted == [LOGO]


@pytest.mark.parametrize("workers", [1, 2])
def test_the_number_of_workers_limits_the_reads(workers: int) -> None:
    inner = FakeReader()
    inner.gate.clear()
    with BackgroundTextReader(inner, workers) as reader:
        for key in range(4):
            reader.read_ahead(image(key), TextKind.NAME)
        if workers == 2:
            assert inner.both.wait(WAIT)
        inner.gate.set()
        for key in range(4):
            reader.read(image(key), TextKind.NAME)

    assert inner.most_running == workers


def test_an_error_of_a_worker_comes_out_at_the_read() -> None:
    class Broken(FakeReader):
        def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
            raise ValueError("broken")

    with BackgroundTextReader(Broken(), 1) as reader:
        reader.read_ahead(image(1), TextKind.NAME)
        with pytest.raises(ValueError, match="broken"):
            reader.read(image(1), TextKind.NAME)


def test_the_end_of_the_run_drops_the_reads_that_did_not_start() -> None:
    inner = FakeReader()
    inner.gate.clear()
    started = threading.Event()
    read = inner.read

    def first(image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        started.set()
        return read(image, kind)

    inner.read = first
    reader = BackgroundTextReader(inner, 1)
    for key in range(5):
        reader.read_ahead(image(key), TextKind.NAME)
    assert started.wait(WAIT)
    threading.Timer(0.05, inner.gate.set).start()
    reader.close()

    assert len(inner.reads) == 1


def test_a_worker_sees_the_context_of_the_caller() -> None:
    current: ContextVar[str] = ContextVar("current", default="none")
    seen: list[str] = []

    class Looks(FakeReader):
        def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
            seen.append(current.get())
            return ("1",)

    current.set("cycle 7")
    with BackgroundTextReader(Looks(), 1) as reader:
        reader.read(image(1), TextKind.NAME)

    assert seen == ["cycle 7"]
