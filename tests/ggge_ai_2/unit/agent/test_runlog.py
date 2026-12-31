from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.agent.runlog import RunLog, StepRecord
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.stream.files import FrameFiles


def entry(frame_seq: int) -> StepRecord:
    return StepRecord(
        frame_seq=frame_seq,
        time=12.5,
        interpreted="sortie_prep",
        believed="story_stage_list",
        auto="semi",
        passing=None,
        expected=("sortie_prep", "ap_recovery_overlay"),
        matched=False,
        outside_candidates=True,
        step="open_info",
        gesture="tap 0.432,0.504",
        frame=f"{frame_seq:06d}.png",
        trace_id="0" * 32,
    )


def shot(seq: int) -> Frame:
    return Frame(np.random.default_rng(seq).integers(0, 255, (108, 234, 3), np.uint8), 12.5, seq)


def test_record_appends_one_json_line_per_entry(tmp_path: Path):
    runlog = RunLog(tmp_path / "run", FrameFiles(tmp_path / "run"))

    runlog.record(entry(1), shot(1))
    runlog.record(entry(2), shot(2))

    lines = (tmp_path / "run" / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [
        {
            **asdict(entry(seq)),
            "expected": ["sortie_prep", "ap_recovery_overlay"],
        }
        for seq in (1, 2)
    ]
    assert json.loads(lines[0])["time"] == 12.5
    assert json.loads(lines[0])["gesture"] == "tap 0.432,0.504"
    assert json.loads(lines[0])["frame"] == "000001.png"


def test_record_saves_the_frame_of_every_entry_without_loss(tmp_path: Path):
    with FrameFiles(tmp_path) as files:
        runlog = RunLog(tmp_path, files)
        runlog.record(entry(1), shot(1))
        runlog.record(entry(2), shot(2))

    frames = tmp_path / "frames"
    assert sorted(path.name for path in frames.iterdir()) == ["000001.png", "000002.png"]
    saved = cv2.imread(str(frames / "000001.png"))
    assert saved is not None
    assert np.array_equal(saved, shot(1).image)
