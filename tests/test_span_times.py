from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.telemetry.setup import tracer_provider
from scripts.span_times import main, span_totals

SECOND = 1_000_000_000


def write_run(root: Path, name: str, spans: list[tuple[str, float, float]]) -> Path:
    run_dir = root / name
    run_dir.mkdir()
    provider = tracer_provider(run_dir / "spans.jsonl", name, "f82f4cba", "stage-1")
    tracer = provider.get_tracer("t")
    for span_name, start, end in spans:
        span = tracer.start_span(span_name, start_time=int(start * SECOND))
        span.end(end_time=int(end * SECOND))
    provider.shutdown()
    return run_dir


def test_span_totals_add_the_seconds_of_each_name(tmp_path: Path):
    run_dir = write_run(
        tmp_path, "a", [("cycle", 10.0, 12.0), ("cycle", 12.0, 13.5), ("llm", 10.5, 11.25)]
    )

    assert span_totals(run_dir / "spans.jsonl") == {"cycle": 3.5, "llm": 0.75}


def test_main_prints_one_block_for_each_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    first = write_run(tmp_path, "20261218-120000", [("cycle", 0.0, 2.0), ("llm", 0.5, 1.0)])
    second = write_run(tmp_path, "20261218-130000", [("cycle", 0.0, 4.0)])

    assert main([str(first), str(second)]) == 0

    out = capsys.readouterr().out
    assert out.splitlines() == [
        "20261218-120000: 1 cycles",
        "  cycle      2.000 s",
        "  llm        0.500 s",
        "  LLM total  0.500 s",
        "20261218-130000: 1 cycles",
        "  cycle      4.000 s",
        "  LLM total  0.000 s",
    ]


def test_a_run_without_spans_is_reported_and_the_others_still_print(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    old = tmp_path / "20261201-090000"
    old.mkdir()
    new = write_run(tmp_path, "20261218-120000", [("cycle", 0.0, 2.0)])

    assert main([str(old), str(new)]) == 1

    captured = capsys.readouterr()
    assert "20261201-090000: no spans.jsonl" in captured.err
    assert "20261218-120000: 1 cycles" in captured.out


def test_a_cut_line_is_skipped_with_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    run_dir = write_run(tmp_path, "20261218-120000", [("cycle", 0.0, 2.0)])
    with (run_dir / "spans.jsonl").open("a", encoding="utf-8") as out:
        out.write('{"resourceSpans": [')

    assert main([str(run_dir)]) == 0

    captured = capsys.readouterr()
    assert "20261218-120000: 1 cycles" in captured.out
    assert "20261218-120000: skipped line 2 of spans.jsonl" in captured.err


def test_the_columns_stay_aligned_past_999_seconds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    run_dir = write_run(tmp_path, "20261218-120000", [("cycle", 0.0, 4321.5), ("llm", 1.0, 1.5)])

    main([str(run_dir)])

    rows = capsys.readouterr().out.splitlines()[1:]
    assert rows == [
        "  cycle    4321.500 s",
        "  llm         0.500 s",
        "  LLM total   0.500 s",
    ]
