from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.stream.files import FrameFiles

FRAME = Frame(np.random.default_rng(1).integers(0, 255, (8, 12, 3), np.uint8), 10.0, 7)
NAME = "000007.png"


def assert_whole(path: Path) -> None:
    image = cv2.imread(str(path))
    assert image is not None
    assert np.array_equal(image, FRAME.image)


@pytest.mark.parametrize(("deleted", "left"), [("stream", "frames"), ("frames", "stream")])
def test_a_frame_in_both_directories_is_one_file_and_survives_in_the_other(
    tmp_path: Path, deleted: str, left: str
) -> None:
    with FrameFiles(tmp_path) as files:
        files.keep_read(FRAME)
        files.save_frame(FRAME)
        files.save_frame(FRAME)

    assert (tmp_path / "stream" / NAME).samefile(tmp_path / "frames" / NAME)
    shutil.rmtree(tmp_path / deleted)
    assert_whole(tmp_path / left / NAME)


def test_a_saved_frame_that_the_interpreter_did_not_read_is_written(tmp_path: Path) -> None:
    with FrameFiles(tmp_path) as files:
        files.save_frame(FRAME)

    assert_whole(tmp_path / "frames" / NAME)
    assert not (tmp_path / "stream").exists()


def test_a_frame_that_cannot_be_linked_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(source: Path, target: Path) -> None:
        raise OSError("no hard links here")

    monkeypatch.setattr("ggge_ai_2.stream.files.os.link", refuse)

    with FrameFiles(tmp_path) as files:
        files.keep_read(FRAME)
        files.save_frame(FRAME)

    assert_whole(tmp_path / "frames" / NAME)
