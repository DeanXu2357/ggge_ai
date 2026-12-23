from __future__ import annotations

import itertools
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anthropic
import duckdb
import httpx2
import numpy as np
import pytest
import yaml

from ggge_ai_2.telemetry.otlp_file import OtlpJsonFileExporter
from ggge_ai_2.textreader.claude import ClaudeTextReader
from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.traced import TracedTextReader
from scripts.statistics.run_stats import (
    MetricError,
    load_definitions,
    main,
    parse_metric,
    parse_needs,
)
from tests.ggge_ai_2.spans import recorded_spans

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
# The names that the code of a version must hold to write each record of the statistics.
WRITES = (
    "survey result",
    "stage",
    "code_version",
    "app_version",
    "time",
    "act",
    "step",
    "gesture",
    "text read",
    "llm answer",
    "llm",
    "llm.caller",
    "llm.model",
    "gen_ai.provider.name",
    "text_read",
    "text.op",
    "text.kind",
    "plan input",
    "plan output",
    "newest",
    "device",
    "ended_at",
    "service",
    "build_revision",
    "environment",
    "device_service",
    "platform",
    "kind",
    "model",
    "android_version",
)
CYCLE = "ggge_ai_2.agent.loop.cycle"
START = 1_800_000_000.0
HAIKU = "claude-haiku-5-5"
SPAN_IDS = itertools.count(1)

PROBE = """-- commits: {commits}
-- needs: plan output.step
select run,
       bool_or(step like 'probe%') as triggered,
       bool_or(step = 'probe_failed') as failed
from events
where event = 'plan output'
group by run"""


def record(message: str, at: float, **fields: Any) -> dict[str, Any]:
    return {"time": START + at, "level": "INFO", "logger": "t", "message": message, **fields}


def cycle(monotonic: float) -> dict[str, Any]:
    return {"time": monotonic, "level": "INFO", "logger": CYCLE, "message": "#1 seen=x"}


def probe(at: float, failed: bool) -> list[dict[str, Any]]:
    return [record("plan output", at, step="probe_failed" if failed else "probe_ok")]


def span(name: str, seconds: float, **attributes: str | int) -> dict[str, Any]:
    return {
        "name": name,
        "spanId": f"{next(SPAN_IDS):016x}",
        "startTimeUnixNano": "1800000000000000000",
        "endTimeUnixNano": str(1_800_000_000_000_000_000 + round(seconds * 1e9)),
        "attributes": [
            {
                "key": key,
                "value": {"stringValue": value}
                if isinstance(value, str)
                else {"intValue": str(value)},
            }
            for key, value in attributes.items()
        ],
    }


def inside(*spans: dict[str, Any]) -> list[dict[str, Any]]:
    """Put each span in the span before it."""
    for outer, inner in itertools.pairwise(spans):
        inner["parentSpanId"] = outer["spanId"]
    return list(spans)


def call(
    seconds: float, tokens: tuple[int, int, int] = (0, 0, 0), kind: str | None = "name"
) -> list[dict[str, Any]]:
    """Give the spans of one call to the Claude API. Without a kind, the interpreter calls."""
    names = ("input_tokens", "cache_read.input_tokens", "output_tokens")
    usage = {f"gen_ai.usage.{name}": count for name, count in zip(names, tokens, strict=True)}
    caller, outer = "interpreter", span("interpret", seconds)
    if kind is not None:
        caller = "text_reader"
        outer = span("text_read", seconds, **{"text.op": "read", "text.kind": kind})
    return inside(
        outer,
        span("llm", seconds, **{"llm.caller": caller, "llm.model": HAIKU}),
        span(
            "anthropic.messages.create", seconds, **{"gen_ai.provider.name": "anthropic"}, **usage
        ),
    )


def local_call(seconds: float) -> list[dict[str, Any]]:
    attributes = {
        "llm.caller": "text_reader",
        "llm.model": "gemma4:31b",
        "gen_ai.provider.name": "ollama",
    }
    outer = span("text_read", seconds, **{"text.op": "read", "text.kind": "name"})
    return inside(outer, span("llm", seconds, **attributes))


def write_spans(run_dir: Path, spans: Sequence[dict[str, Any]]) -> None:
    request = {"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]}
    (run_dir / "spans.jsonl").write_text(json.dumps(request) + "\n", "utf-8")


def write_run(
    root: Path,
    name: str,
    version: str,
    records: Sequence[dict[str, Any]] = (),
    game: str = "2.9.0",
    completed: bool = True,
    ended: bool = True,
    traced: bool = True,
    platform: dict[str, str] | None = None,
    spans: Sequence[dict[str, Any]] = (),
) -> Path:
    run_dir = root / name
    run_dir.mkdir(parents=True)
    first = record(
        "stage", 0.0, stage="s1", app_version=game, code_version=version, device="service"
    )
    if traced:
        records = [*records, record("plan output", 50.0, step="other")]
    last = [record("survey result", 60.0)] if completed else [record("sense", 60.0)]
    lines = [first, *records, *last]
    (run_dir / "run.log").write_text("".join(json.dumps(line) + "\n" for line in lines), "utf-8")
    meta = {
        "ended_at": "2026-12-23T10:00:00+08:00" if ended else None,
        "service": {"build_revision": "a978c3ab022acdb9"},
    }
    if platform is not None:
        meta["environment"] = {"script": {}, "device_service": {"platform": platform}}
    (run_dir / "run.json").write_text(json.dumps(meta), "utf-8")
    write_spans(run_dir, [span("cycle", 1.0), *spans])
    return run_dir


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run(
        ["git", *identity, *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "commit", "--allow-empty", "--no-verify", "-m", message)
    return git(repo, "rev-parse", "HEAD")[:8]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write_code(root, WRITES)
    monkeypatch.chdir(root)
    return root


def write_code(root: Path, names: Sequence[str]) -> None:
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "log.py").write_text("".join(f'"{name}"\n' for name in names), "utf-8")
    git(root, "add", "src")


def report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], metric: str, code: int = 0
) -> list[str]:
    path = tmp_path / "metric.sql"
    path.write_text(metric, "utf-8")
    assert main(["--metric", str(path), "--runs", str(tmp_path / "runs")]) == code
    out = capsys.readouterr()
    return (out.out if code == 0 else out.err).splitlines()


def p_works(prior: float, old: tuple[int, int], new: tuple[int, int]) -> float | None:
    con = duckdb.connect()
    load_definitions(con, "confidence")
    row = con.execute("select p_works(?, ?, ?, ?, ?)", [prior, *old, *new]).fetchall()
    return row[0][0]


def test_the_base_metrics_of_a_run(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    acts = [
        record("act", 1.0, step="a", gesture="Tap(point=(1, 2))"),
        record("act", 2.0, step="b", gesture="Swipe(start=(1, 2), end=(3, 4))"),
        record("act", 3.0, step="c", gesture="Swipe(start=(1, 2), end=(3, 4))"),
    ]
    cycles = [cycle(500.0), cycle(502.0), cycle(505.0), cycle(509.0)]
    write_run(tmp_path / "runs", "20261202-000000", new, [*acts, *cycles])
    write_run(tmp_path / "runs", "20261202-010000", old, [*acts[:1], *cycles[:2]])

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| runs | 1 | 1 |" in lines
    assert "| completed | 1 (100%) | 1 (100%) |" in lines
    assert "| run_minutes | 1.00 | 1.00 |" in lines
    assert "| steps | 1 | 3 |" in lines
    assert "| swipes | 0 | 2 |" in lines
    assert "| cycles | 2 | 4 |" in lines
    assert "| cycle_median_s | 2.00 | 3.00 |" in lines
    assert "| cycle_p95_s | 2.00 | 3.90 |" in lines


def test_the_llm_metrics_of_a_run(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    answers = [record("text read", 4.0), record("llm answer", 5.0), record("text read", 6.0)]
    calls = [
        *call(1.0, (400, 0, 20)),
        *call(2.0, (400, 0, 20)),
        *call(6.0, (400, 0, 20)),
        *call(3.0, (1_234_567, 6000, 100), kind=None),
    ]
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new, answers, spans=calls)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| llm_calls | 0 | 4 |" in lines
    assert "| llm_unusable | 0 | 1 |" in lines
    assert "| llm_minutes | 0.00 | 0.20 |" in lines
    assert "| llm_input_tokens | 0 | 1235767 |" in lines
    assert "| llm_cached_tokens | 0 | 6000 |" in lines
    assert "| llm_output_tokens | 0 | 160 |" in lines


def test_the_calls_are_apart_by_purpose_provider_and_model(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    names = [*call(1.0, (400, 0, 20)), *call(2.0, (400, 0, 20)), *call(6.0, (400, 0, 20))]
    screen = [*call(3.0, (7000, 6000, 100), kind=None), *call(3.0, (7000, 6000, 100), kind=None)]
    logo = call(4.0, (440, 0, 300), kind="logo")
    chinese = call(5.0, (300, 0, 10))
    chinese[0]["attributes"] = span("", 0, **{"text.op": "to_chinese"})["attributes"]
    runs = tmp_path / "runs"
    write_run(runs, "20261201-000000", old, spans=[*names, *screen])
    write_run(runs, "20261201-010000", old, spans=names)
    write_run(runs, "20261202-000000", new, spans=[*names, *logo, *chinese, *local_call(9.0)])
    write_run(runs, "20261202-010000", new, spans=names * 5, completed=False)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    head = lines.index(
        "| purpose | provider | model | change | runs | calls | minutes | median_s | p95_s"
        " | input_tokens | cached_tokens | output_tokens |"
    )
    assert lines[head - 2 : head] == ["### llm_requests", ""]
    haiku = f"anthropic | {HAIKU}"
    assert lines[head + 2 : head + 9] == [
        f"| interpreter | {haiku} | no | 1 of 2 | 2 | 0.10 | 3.00 | 3.00 | 14000 | 12000 | 200 |",
        f"| read logo | {haiku} | yes | 1 of 1 | 1 | 0.07 | 4.00 | 4.00 | 440 | 0 | 300 |",
        f"| read name | {haiku} | no | 2 of 2 | 3 | 0.15 | 2.00 | 5.60 | 1200 | 0 | 60 |",
        f"| read name | {haiku} | yes | 1 of 1 | 3 | 0.15 | 2.00 | 5.60 | 1200 | 0 | 60 |",
        "| read name | ollama | gemma4:31b | yes | 1 of 1 | 1 | 0.15 | 9.00 | 9.00 | - | - | - |",
        f"| to_chinese | {haiku} | yes | 1 of 1 | 1 | 0.08 | 5.00 | 5.00 | 300 | 0 | 10 |",
        "",
    ]


def test_a_call_that_does_not_tell_its_provider_has_an_unknown_provider(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    new = commit(repo, "fix")
    bare = span("llm", 1.0, **{"llm.caller": "text_reader", "llm.model": "gemma4:31b"})
    write_run(tmp_path / "runs", "20261202-000000", new, spans=[bare])

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    row = (
        "| text_reader | unknown | gemma4:31b | yes | 1 of 1 | 1 | 0.02 | 1.00 | 1.00 | - | - | - |"
    )
    assert row in lines


def test_the_spans_of_the_sdk_give_the_llm_metrics(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": '{"lines": ["光之翼"]}'}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": 963,
            "cache_read_input_tokens": 6136,
            "cache_creation_input_tokens": 0,
            "output_tokens": 22,
        },
    }
    exporter = recorded_spans()
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json=message))
    client = anthropic.Anthropic(api_key="test", http_client=httpx2.Client(transport=transport))
    image = np.full((40, 200, 3), 220, np.uint8)
    reader = TracedTextReader(ClaudeTextReader(client, HAIKU))
    assert reader.read(image, TextKind.NAME) == ("光之翼",)
    new = commit(repo, "fix")
    run_dir = write_run(tmp_path / "runs", "20261202-000000", new, [record("text read", 1.0)])
    (run_dir / "spans.jsonl").unlink()
    OtlpJsonFileExporter(run_dir / "spans.jsonl").export(exporter.get_finished_spans())

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| llm_calls | - | 1 |" in lines
    assert "| llm_unusable | - | 0 |" in lines
    assert "| llm_input_tokens | - | 7099 |" in lines
    assert "| llm_cached_tokens | - | 6136 |" in lines
    assert "| llm_output_tokens | - | 22 |" in lines
    assert not [line for line in lines if line.startswith("- llm_")]
    [row] = [line for line in lines if line.startswith("| read name |")]
    assert row.startswith(f"| read name | anthropic | {HAIKU} | yes | 1 of 1 | 1 |")
    assert row.endswith("| 7099 | 6136 | 22 |")


def test_a_run_without_whole_spans_has_no_llm_metrics(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    calls = call(1.0)
    absent = write_run(tmp_path / "runs", "20261201-000000", old, spans=calls)
    (absent / "spans.jsonl").unlink()
    cut = write_run(tmp_path / "runs", "20261202-000000", new, spans=calls)
    with (cut / "spans.jsonl").open("a", encoding="utf-8") as file:
        file.write('{"resourceSpans": [')

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| llm_calls | - | - |" in lines
    assert not [line for line in lines if line.startswith("| read name |")]
    assert "- llm_requests: no `spans.jsonl` in 20261201-000000" in lines
    assert "| completed | 1 (100%) | 1 (100%) |" in lines
    assert (
        "- llm_input_tokens, llm_cached_tokens, llm_output_tokens: no `spans.jsonl` in 20261201-000000"
        in lines
    )
    assert (
        "- llm_input_tokens, llm_cached_tokens, llm_output_tokens: the last line of `spans.jsonl` is cut in 20261202-000000"
        in lines
    )


def test_a_call_without_a_span_of_the_sdk_has_no_tokens(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old, spans=call(1.0, (9, 0, 1)))
    # The interpreter used the API and the text reader used a local model.
    mixed = [*local_call(1.0), *call(1.0, (9, 0, 1), kind=None)]
    write_run(tmp_path / "runs", "20261202-000000", new, spans=mixed)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| llm_calls | 1 | 2 |" in lines
    assert "| llm_input_tokens | 9 | - |" in lines
    assert (
        "- llm_input_tokens, llm_cached_tokens, llm_output_tokens: a span `llm` without a span"
        " `anthropic.messages.create` in 20261202-000000" in lines
    )


def test_a_metric_can_read_the_spans(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old, spans=call(9.0, kind=None))
    write_run(tmp_path / "runs", "20261202-000000", new, spans=call(1.0, kind=None))
    metric = (
        f"-- commits: {new}\n-- spans: llm[llm.caller]\n"
        "select run, true as triggered, bool_or(seconds > 5) as failed from spans"
        " where name = 'llm' and attributes['llm.caller'] = 'interpreter' group by run"
    )

    lines = report(tmp_path, capsys, metric)

    assert "| failed | 1 | 0 |" in lines


def test_the_medians_leave_out_a_run_that_is_not_complete(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    one_act = [record("act", 1.0, gesture="Tap(point=(1, 2))")]
    write_run(tmp_path / "runs", "20261201-000000", old, one_act * 2)
    write_run(tmp_path / "runs", "20261202-000000", new, one_act)
    write_run(tmp_path / "runs", "20261202-010000", new, one_act * 9, completed=False)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| completed | 1 (100%) | 1 (50%) |" in lines
    assert "| steps | 2 | 1 |" in lines


def test_a_later_version_and_a_repeated_change_are_runs_with_the_change(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, fix = commit(repo, "old"), commit(repo, "fix")
    later = commit(repo, "another change")
    git(repo, "checkout", "-q", "-b", "again", old)
    again = commit(repo, "fix again")
    for day, version in enumerate([old, fix, later, again], start=1):
        write_run(tmp_path / "runs", f"2026120{day}-000000", version)

    lines = report(tmp_path, capsys, PROBE.format(commits=f"{fix}, {again}"))

    assert "| runs | 1 | 3 |" in lines
    for name, version in [("20261202", fix), ("20261203", later), ("20261204", again)]:
        assert f"| {name}-000000 | {version} | yes | no | no |" in lines


def test_each_version_has_its_own_metrics(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, fix = commit(repo, "old"), commit(repo, "fix")
    later = commit(repo, "fewer calls")
    calls = call(1.0, kind=None) * 5
    write_run(tmp_path / "runs", "20261201-000000", old, spans=calls)
    write_run(tmp_path / "runs", "20261202-000000", fix, spans=calls)
    write_run(tmp_path / "runs", "20261203-000000", later)

    lines = report(tmp_path, capsys, PROBE.format(commits=fix))

    head = next(line for line in lines if line.startswith("| version |"))
    names = [cell.strip() for cell in head.strip("|").split("|")]
    assert names[:4] == ["version", "change", "runs", "completed"]
    rows = {
        cells[0]: dict(zip(names, cells, strict=True))
        for line in lines
        if (cells := [cell.strip() for cell in line.strip("|").split("|")])[0] in (old, fix, later)
        and len(cells) == len(names)
    }
    assert [rows[v]["change"] for v in (old, fix, later)] == ["no", "yes", "yes"]
    assert [rows[v]["llm_calls"] for v in (old, fix, later)] == ["5", "5", "0"]


def test_the_report_tells_when_no_run_has_the_change(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "No run has the change." in lines


def test_the_report_names_each_run_that_it_leaves_out_with_the_reason(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new)
    write_run(tmp_path / "runs", "20261203-000000", f"{new}-dirty")
    write_run(tmp_path / "runs", "20261204-000000", new, ended=False)
    write_run(tmp_path / "runs", "20261205-000000", "0badc0de")
    write_run(tmp_path / "runs", "20261206-000000", old, game="2.8.1")
    (tmp_path / "runs" / "verify-1").mkdir()

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| runs | 1 | 1 |" in lines
    assert "- uncommitted changes: 20261203-000000" in lines
    assert "- not ended: 20261204-000000" in lines
    assert "- unknown commit: 20261205-000000" in lines
    assert "- no run with the change in this environment: 20261206-000000" in lines


def test_runs_of_different_game_versions_are_not_one_rate(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    for hour, game in enumerate(["2.8.1", "2.9.0"]):
        write_run(tmp_path / "runs", f"20261201-0{hour}0000", old, game=game)
        write_run(tmp_path / "runs", f"20261202-0{hour}0000", new, game=game)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert [line for line in lines if line.startswith("## game")] == [
        "## game 2.8.1, service, s1, phone",
        "## game 2.9.0, service, s1, phone",
    ]
    assert lines.count("| runs | 1 | 1 |") == 2
    assert lines.count("- device service: a978c3ab") == 2
    assert lines.count("- platform: unknown (Android unknown)") == 2


PHONE = {"kind": "PLATFORM_KIND_PHONE", "model": "SM-G9900", "android_version": "12"}
EMULATOR = {"kind": "PLATFORM_KIND_EMULATOR", "model": "sdk_gphone64", "android_version": "15"}


def test_a_run_on_an_emulator_is_not_in_the_rate_of_the_phone(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new, platform=PHONE)
    write_run(tmp_path / "runs", "20261202-010000", new, platform=EMULATOR)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert [line for line in lines if line.startswith("## game")] == [
        "## game 2.9.0, service, s1, emulator",
        "## game 2.9.0, service, s1, phone",
    ]
    assert "- platform: sdk_gphone64 (Android 15)" in lines
    # A run from before the field counts as a run on the phone, and its model stays unknown.
    assert "- platform: SM-G9900 (Android 12), unknown (Android unknown)" in lines
    assert "| runs | 1 | 1 |" in lines


def test_the_custom_metric_gives_the_trigger_the_failures_and_the_confidence(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    for hour in range(3):
        write_run(tmp_path / "runs", f"20261201-0{hour}0000", old, probe(5.0, hour < 2))
        write_run(tmp_path / "runs", f"20261202-0{hour}0000", new, probe(5.0, False))
    write_run(tmp_path / "runs", "20261202-090000", new)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| triggered | 3 | 3 |" in lines
    assert "| failed | 2 | 0 |" in lines
    # Beta(3, 2) against no failure in 3 runs: B(3, 2) / B(3, 5) = 8.75.
    assert "- confidence that the change works: 0.897 (prior 0.5), 0.686 (prior 0.2)" in lines
    assert f"| 20261202-000000 | {new} | yes | yes | no |" in lines
    assert f"| 20261202-090000 | {new} | yes | no | no |" in lines


def test_a_change_that_never_triggered_has_no_confidence(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old, probe(5.0, True))
    write_run(tmp_path / "runs", "20261202-000000", new)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "- confidence that the change works: unknown, the target never triggered" in lines


def test_a_change_without_a_baseline_has_no_confidence(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new, probe(5.0, False))

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert (
        "- confidence that the change works: unknown, no run without the change triggered" in lines
    )


def test_the_confidence_has_the_values_of_issue_140() -> None:
    assert p_works(0.5, (8, 21), (0, 9)) == pytest.approx(0.976, abs=0.0005)
    assert p_works(0.2, (8, 21), (0, 9)) == pytest.approx(0.910, abs=0.0005)


def test_one_new_failure_shows_that_the_change_does_not_work() -> None:
    assert p_works(0.5, (8, 21), (1, 9)) == 0


@pytest.mark.parametrize(
    ("select", "reason"),
    [
        ("select run, true as triggered from runs", "does not give failed"),
        ("select run, true as triggered, false as failed from runs, range(2)", "more than one row"),
        ("select run, false as triggered, true as failed from runs", "did not trigger"),
        ("select run, true as triggered, false as failed from no_view", "no_view"),
        (
            "select filename as run, true as triggered, false as failed from read_text('*')",
            "disabled",
        ),
    ],
)
def test_a_bad_metric_gives_the_reason(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], select: str, reason: str
) -> None:
    new = commit(repo, "fix")
    write_run(tmp_path / "runs", "20261202-000000", new)

    lines = report(
        tmp_path, capsys, f"-- commits: {new}\n-- needs: plan output.step\n{select}", code=2
    )

    assert reason in "\n".join(lines)


def test_a_metric_names_its_commits_and_its_needs() -> None:
    head = "-- commits: 1a2b3c4, 5d6e7f8\n-- needs: act, plan input.newest.units[].size,\n"
    metric = parse_metric(f"{head}--        text read.seconds\nselect 1")

    assert metric.commits == ("1a2b3c4", "5d6e7f8")
    assert [str(need) for need in metric.needs] == [
        "act",
        "plan input.newest.units[].size",
        "text read.seconds",
    ]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("-- needs: act\nselect 1", "commits"),
        ("-- commits: 1a2b3c4\nselect run from events", "needs"),
        ("-- commits: 1a2b3c4\n-- needs: act.a'b\nselect 1", "act.a'b"),
    ],
)
def test_a_metric_without_its_head_gives_the_reason(text: str, reason: str) -> None:
    with pytest.raises(MetricError, match=reason):
        parse_metric(text)


def test_a_run_that_did_not_record_the_metric_is_not_a_run_without_a_trigger(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old, probe(5.0, True))
    write_run(tmp_path / "runs", "20261202-000000", new, probe(5.0, False))
    write_run(tmp_path / "runs", "20261202-010000", new, traced=False)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| triggered | 1 | 1 |" in lines
    assert f"| 20261202-010000 | {new} | yes | - | - |" in lines
    assert "- triggered, failed: no `plan output` record in 20261202-010000" in lines


def test_a_metric_that_the_old_runs_did_not_record_has_no_confidence(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = commit(repo, "old")
    write_code(repo, [*WRITES, "camera_room"])
    new = commit(repo, "fix")
    reading = record("plan input", 5.0, newest={"units": []})
    write_run(tmp_path / "runs", "20261201-000000", old, [reading])
    room = record("plan input", 5.0, newest={"units": [], "camera_room": {"right": 0}})
    write_run(tmp_path / "runs", "20261202-000000", new, [room])
    metric = (
        f"-- commits: {new}\n-- needs: plan input.newest.camera_room\n"
        "select run, true as triggered, false as failed from runs"
    )

    lines = report(tmp_path, capsys, metric)

    assert "| triggered | 0 | 1 |" in lines
    assert (
        "- confidence that the change works: unknown, no run without the change records the metric"
        in lines
    )
    assert (
        "- triggered, failed: no field `plan input.newest.camera_room` in 20261201-000000" in lines
    )


def test_no_record_is_zero_only_when_the_code_of_the_version_writes_the_record(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_code(repo, [name for name in WRITES if name != "llm answer"])
    old = commit(repo, "old")
    write_code(repo, WRITES)
    new = commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new)

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| llm_calls | - | 0 |" in lines
    assert (
        "- llm_calls, llm_unusable, llm_minutes: the code does not write `llm answer` in"
        " 20261201-000000" in lines
    )


def test_a_field_of_a_different_type_is_not_recorded(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old, [record("act", 1.0, gesture="Tap()")])
    act = record("act", 1.0, gesture={"kind": "tap"})
    write_run(tmp_path / "runs", "20261202-000000", new, [act])

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "| steps | 1 | - |" in lines
    assert "- steps, swipes: no field `act.gesture` (string) in 20261202-000000" in lines


def test_a_need_can_be_a_whole_span_or_an_attribute_that_can_be_missing() -> None:
    needs = parse_needs("-- spans: llm, text_read[text.kind]?\nselect 1")

    assert [(str(need), need.optional) for need in needs] == [
        ("llm", False),
        ("text_read[text.kind]", True),
    ]


def test_a_metric_that_reads_the_base_metrics_has_their_needs() -> None:
    metric = parse_metric("-- commits: 1a2b3c4\nselect run from base_metrics")

    needs = {str(need) for need in metric.needs}
    assert {"act.gesture", "cycle.time", "survey result", "llm"} <= needs


def test_an_empty_value_of_the_metric_is_not_a_run_without_a_failure(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new)
    metric = (
        f"-- commits: {new}\n-- needs: stage\n"
        "select run, true as triggered, if(has_change, null, true) as failed from runs"
    )

    lines = report(tmp_path, capsys, metric)

    assert "| triggered | 1 | 0 |" in lines
    assert "- triggered, failed: the metric gives an empty value in 20261202-000000" in lines


def test_a_run_that_does_not_tell_its_version_is_left_out_with_the_reason(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    new = commit(repo, "fix")
    write_run(tmp_path / "runs", "20261202-000000", new)
    log = write_run(tmp_path / "runs", "20261202-010000", new) / "run.log"
    log.write_text(log.read_text("utf-8").replace('"code_version"', '"revision"'), "utf-8")
    (tmp_path / "runs" / "20261202-020000").mkdir()
    (tmp_path / "runs" / "20261202-020000" / "run.log").write_text("", "utf-8")

    lines = report(tmp_path, capsys, PROBE.format(commits=new))

    assert "- no `stage.code_version` in `run.log`: 20261202-010000, 20261202-020000" in lines


def test_the_inputs_hold_exactly_what_the_calculations_read() -> None:
    inputs = SCRIPTS / "statistics" / "inputs"
    records = yaml.safe_load((inputs / "run_log.yaml").read_text("utf-8"))
    identity = yaml.safe_load((inputs / "identity.yaml").read_text("utf-8"))
    declared = {
        need
        for name, entry in records.items()
        if "option" not in entry
        for need in ([f"{name}.{field}" for field in entry["fields"]] or [name])
    }
    spans = yaml.safe_load((inputs / "spans.yaml").read_text("utf-8"))
    declared |= {f"{name}[{field}]" for name, entry in spans.items() for field in entry["fields"]}
    source = (SCRIPTS / "statistics" / "sources" / "events.sql").read_text("utf-8")
    needed = {entry["field"] for entry in identity.values() if entry["file"] == "run.log"}
    files = [*(SCRIPTS / "statistics").glob("metrics/*.sql")]
    for file in [*files, *(SCRIPTS / "statistics").glob("breakdowns/*.sql")]:
        sql = file.read_text("utf-8")
        needs = parse_needs(sql)
        whole_spans = {need.record for need in needs if need.span and need.path is None}
        assert whole_spans <= set(spans), file.name
        needed |= {str(need) for need in needs} - whole_spans
        read = {
            name
            for part in re.findall(r"(?:event|name) (?:=|in) (\(.*?\)|'.*?')", sql)
            for name in re.findall(r"'(.*?)'", part)
        }
        assert read <= {need.record for need in needs}, file.name
        code = re.sub(r"^--.*$", "", sql, flags=re.MULTILINE) + source
        for need in needs:
            assert need.names[-1] in code, file.name

    assert needed == declared


def check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], metric: str | None = None
) -> tuple[int, list[str]]:
    args = ["--check", "--runs", str(tmp_path / "runs")]
    if metric is not None:
        path = tmp_path / "metric.sql"
        path.write_text(metric, "utf-8")
        args += ["--metric", str(path)]
    code = main(args)
    return code, capsys.readouterr().out.splitlines()


def test_the_check_tells_what_each_output_needs(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit(repo, "new")

    code, lines = check(tmp_path, capsys)

    assert code == 0
    assert "| completed | `survey result` | - |" in lines
    assert "| steps, swipes | `act.gesture` (string) | - |" in lines
    assert "| cycles, cycle_median_s, cycle_p95_s | `cycle.time` (number) | - |" in lines
    assert "| version | `stage.code_version` in `run.log` | the run is left out |" in lines


def test_the_check_names_the_start_option_that_a_need_depends_on(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = check(tmp_path, capsys, PROBE.format(commits=commit(repo, "new")))[1]

    [row] = [line for line in lines if line.startswith("| triggered, failed | `plan ")]
    assert row.endswith("| `--trace-plans` |")


def test_the_check_tells_before_a_run_that_the_current_code_does_not_write_a_need(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = commit(repo, "old")
    write_run(tmp_path / "runs", "20261201-000000", old, probe(5.0, True))
    new = commit(repo, "fix")
    metric = f"-- commits: {new}\n-- needs: plan input.newest.camera_room\nselect 1"

    code, lines = check(tmp_path, capsys, metric)

    assert code == 1
    assert "- triggered, failed: the current code does not write `camera_room`" in lines
    # An edit that is not committed counts, because the check comes before the device run.
    write_code(repo, [*WRITES, "camera_room"])
    assert check(tmp_path, capsys, metric)[0] == 0


def test_the_check_tells_that_the_sdk_does_not_write_an_attribute(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    metric = (
        f"-- commits: {commit(repo, 'fix')}\n"
        "-- spans: anthropic.messages.create[gen_ai.usage.output_tokens],\n"
        "--   anthropic.messages.create[gen_ai.usage.old_name]\nselect 1"
    )

    code, lines = check(tmp_path, capsys, metric)

    assert code == 1
    assert "- triggered, failed: the current code does not write `gen_ai.usage.old_name`" in lines


def test_the_check_counts_the_runs_of_each_version_that_record_each_output(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = commit(repo, "old")
    act, cycles = record("act", 1.0, gesture="Tap()"), [cycle(1.0), cycle(2.0)]
    write_run(tmp_path / "runs", "20261201-000000", old, [act, *cycles])
    write_run(tmp_path / "runs", "20261201-010000", old, [act, *cycles], traced=False)

    code, lines = check(tmp_path, capsys, PROBE.format(commits=old))

    assert code == 0
    head = next(line for line in lines if line.startswith("| version | runs |"))
    row = next(line for line in lines if line.startswith(f"| {old} |"))
    cells = dict(
        zip(
            [cell.strip() for cell in head.strip("|").split("|")],
            [cell.strip() for cell in row.strip("|").split("|")],
            strict=True,
        )
    )
    assert (cells["runs"], cells["steps, swipes"], cells["triggered, failed"]) == ("2", "2", "1")


def test_the_code_of_this_repository_writes_each_need_of_the_base_metrics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(ROOT)

    code, lines = check(tmp_path, capsys, PROBE.format(commits="HEAD"))

    assert code == 0, "\n".join(lines)


def test_an_issue_gives_its_metric(
    repo: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old, new = commit(repo, "old"), commit(repo, "fix")
    write_run(tmp_path / "runs", "20261201-000000", old)
    write_run(tmp_path / "runs", "20261202-000000", new)
    body = tmp_path / "body.md"
    metric = PROBE.format(commits=new)
    body.write_text(f"## Repro\n\n```sql\nselect 1\n```\n\n```sql\n{metric}\n```\n", "utf-8")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "gh").write_text(
        f'#!/bin/sh\n[ "$1 $2 $3" = "issue view 7" ] && cat "{body}"\n', "utf-8"
    )
    (tools / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")

    assert main(["--issue", "7", "--runs", str(tmp_path / "runs")]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"# Issue 7: {new}"
    assert "| runs | 1 | 1 |" in lines


def test_the_directory_does_not_hide_the_statistics_module() -> None:
    done = subprocess.run(
        [sys.executable, "-c", "import statistics; print(statistics.median([1, 2, 9]))"],
        cwd=SCRIPTS,
        capture_output=True,
        text=True,
    )
    assert done.stdout.strip() == "2", done.stderr
