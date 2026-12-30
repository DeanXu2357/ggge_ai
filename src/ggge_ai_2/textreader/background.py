from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from hashlib import sha256
from types import TracebackType
from typing import Self

import numpy as np

from ggge_ai_2.textreader.contract import TextKind, TextReader

# The text of a crop, and the Chinese name when the crop is a logo.
_Answer = tuple[tuple[str, ...] | None, str | None]
_Key = tuple[TextKind, tuple[int, ...], bytes]


class BackgroundTextReader:
    """Read crops in worker threads, so that the survey goes on while the LLM reads.

    A worker only returns its answer. Call the methods from one thread: that thread owns the
    state of this object and all files and records that the texts go into.
    """

    def __init__(self, inner: TextReader, workers: int) -> None:
        self._inner = inner
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="text")
        self._answers: dict[_Key, Future[_Answer]] = {}
        self._chinese: dict[tuple[str, ...], str] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Wait for the reads in progress, and drop the reads that did not start."""
        self._pool.shutdown(wait=True, cancel_futures=True)

    def read_ahead(self, image: np.ndarray, kind: TextKind) -> None:
        """Start to read the crop. A later 'read' of an equal crop gives the answer."""
        self._answer(image, kind)

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        lines, chinese = self._answer(image, kind).result()
        if lines is None:
            # The caller decides how many times it asks again.
            del self._answers[_key(image, kind)]
        elif chinese is not None:
            self._chinese[lines] = chinese
        return lines

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        known = self._chinese.get(lines)
        if known is not None:
            return known
        return self._pool.submit(copy_context().run, self._inner.to_chinese, lines).result()

    def _answer(self, image: np.ndarray, kind: TextKind) -> Future[_Answer]:
        key = _key(image, kind)
        if key not in self._answers:
            self._answers[key] = self._pool.submit(copy_context().run, self._ask, image, kind)
        return self._answers[key]

    def _ask(self, image: np.ndarray, kind: TextKind) -> _Answer:
        lines = self._inner.read(image, kind)
        if lines is None or kind is not TextKind.LOGO:
            return lines, None
        return lines, self._inner.to_chinese(lines)


def _key(image: np.ndarray, kind: TextKind) -> _Key:
    return kind, image.shape, sha256(image.tobytes()).digest()
