"""Print the runs, the base metrics and the confidence of one change, as Markdown.

usage:
  uv run python scripts/statistics/run_stats.py --check [--issue NUMBER]
  uv run python scripts/statistics/run_stats.py --issue NUMBER
  uv run python scripts/statistics/run_stats.py --metric metric.sql [--runs data/runs]

--check tells, before a device run, if the current code writes the records that the statistics
need, and which runs have them. The metric is one SQL query, with a commit that divides the runs
into two groups. docs/how-to/run-statistics.md tells how to write it. The directory of a file is its category:

  inputs/      the records, the spans and the fields that a run must have
  sources/     the tables that hold the run logs and the spans
  metrics/     the base metrics, one row for each run
  content/     the phase that a run reached and what it read, one row for each run
  breakdowns/  the parts of a base metric, one row for each run and part
  confidence/  the probability that a failure is fixed or less frequent
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import yaml

from ggge_ai_2.agent.retention import RUN_NAME
from ggge_ai_2.agent.runmeta import META_FILE

DEFINITIONS = Path(__file__).resolve().parent
UNKNOWN = "unknown"
CONTAINS = re.compile(r"^--\s*contains:\s*(.+)$", re.MULTILINE)
NEEDS = re.compile(r"^--\s*(needs|spans|result):(.*(?:\n--(?!\s*\w+:).*)*)", re.MULTILINE)
# The record or the span, the field in it, and the mark of an optional need.
NEED = {
    "needs": re.compile(
        r"([a-z][a-z0-9 ]*)(?:\.([A-Za-z_]\w*(?:\[\])?(?:\.[A-Za-z_]\w*(?:\[\])?)*))?(\?)?"
    ),
    "spans": re.compile(r"([a-z][\w.]*)(?:\[([a-z][\w.]*)\])?(\?)?"),
    "result": re.compile(r"()([a-z_]\w*(?:\.[a-z_]\w*)*)(\?)?"),
}
OPTIONAL = re.compile(r"^--\s*optional:", re.MULTILINE)
ALL_RUNS = re.compile(r"^--\s*runs:\s*all$", re.MULTILINE)
SQL_BLOCK = re.compile(r"^```sql\s*\n(.*?)^```", re.MULTILINE | re.DOTALL)
SPAN_FILE = "spans.jsonl"
RESULT_FILE = "survey_result.json"
PRIORS = (0.5, 0.2)
METRIC_COLUMNS = ("triggered", "failed")
MISSING = {
    "left out": "the run is left out",
    "unknown": "shown as unknown",
    "ended": "counts as ended if there is no `run.json`",
    "phone": "counts as a phone",
    "no crash": "counts as no crash",
}
# The code that writes 'run.log', from the root of the repository.
WRITERS = (":/src", ":/scripts/run_loop_v2.py")
JSON_TYPES = {
    "number": ("BIGINT", "UBIGINT", "HUGEINT", "DOUBLE"),
    "string": ("VARCHAR",),
    "boolean": ("BOOLEAN",),
    "object": ("OBJECT",),
    "array": ("ARRAY",),
}


class MetricError(Exception):
    pass


@dataclass(frozen=True)
class Need:
    """What a calculation reads: a record of 'run.log', a span, or a field of one of them, or a
    field of the survey result.

    The calculation handles an optional need that a run did not record."""

    record: str
    path: str | None
    kind: str = "needs"
    optional: bool = False

    def __str__(self) -> str:
        if self.path is None or not self.record:
            return self.path or self.record
        return (
            f"{self.record}[{self.path}]" if self.kind == "spans" else f"{self.record}.{self.path}"
        )

    @property
    def names(self) -> tuple[str, ...]:
        if self.kind == "spans" and self.path is not None:
            return self.record, self.path
        fields = () if self.path is None else self.path.replace("[]", "").split(".")
        return tuple(name for name in (self.record, *fields) if name)


@dataclass(frozen=True)
class Inputs:
    """What the statistics read, from the files in 'inputs/'."""

    records: Mapping[str, Mapping[str, Any]]
    spans: Mapping[str, Mapping[str, Any]]
    result: Mapping[str, Mapping[str, Any]]

    def entry(self, need: Need) -> Mapping[str, Any]:
        return (self.spans if need.kind == "spans" else self.records).get(need.record, {})

    def always(self, record: str) -> bool:
        return record in self.records and self.records[record]["when"] == "always"

    def type_of(self, need: Need) -> str | None:
        if need.kind == "result":
            return self.result.get(str(need), {}).get("type")
        return self.entry(need).get("fields", {}).get(need.path)

    def option(self, need: Need) -> str | None:
        return self.entry(need).get("option")

    def describe(self, need: Need) -> str:
        notes = [self.type_of(need), "can be missing" if need.optional else None]
        found = ", ".join(note for note in notes if note)
        file = f" in `{RESULT_FILE}`" if need.kind == "result" else ""
        return f"`{need}`{file} ({found})" if found else f"`{need}`{file}"


@dataclass(frozen=True)
class Output:
    """Columns of the result that come from one SQL file or from the metric of the issue."""

    columns: tuple[str, ...]
    needs: tuple[Need, ...]

    def __str__(self) -> str:
        return ", ".join(self.columns)


@dataclass(frozen=True)
class Metric:
    commits: tuple[str, ...]
    needs: tuple[Need, ...]
    sql: str


@dataclass(frozen=True)
class Run:
    name: str
    log: Path
    version: str
    game_version: str
    path: str
    stage: str
    service_version: str
    platform: str
    model: str
    crash: str | None
    ended: bool
    missing: tuple[str, ...] = ()

    @property
    def environment(self) -> tuple[str, ...]:
        return self.game_version, self.path, self.stage, self.platform


def parse_needs(text: str) -> tuple[Need, ...]:
    needs: list[Need] = []
    for line in NEEDS.finditer(text):
        for item in line[2].replace("\n--", " ").split(","):
            if not (name := item.strip()):
                continue
            need = NEED[line[1]].fullmatch(name)
            if need is None:
                wanted = "a span or an attribute" if line[1] == "spans" else "a record or a field"
                raise MetricError(f"'{name}' in '-- {line[1]}:' is not {wanted}")
            needs.append(Need(need[1], need[2], line[1], need[3] is not None))
    return tuple(needs)


def parse_metric(text: str) -> Metric:
    found = CONTAINS.findall(text)
    if len(found) != 1:
        raise MetricError("the metric needs one line '-- contains: <commit>, <commit>'")
    commits = tuple(commit.strip() for commit in found[0].split(",") if commit.strip())
    needs = [*parse_needs(text)]
    for view, category in {"base_metrics": "metrics", "run_content": "content"}.items():
        if re.search(rf"\b{view}\b", text):
            for file in definitions(category):
                needs += parse_needs(file.read_text("utf-8"))
    if not needs:
        raise MetricError("the metric has no line '-- needs: <record>.<field>, <record>'")
    return Metric(commits, tuple(dict.fromkeys(needs)), text.strip().removesuffix(";"))


def issue_metric(number: int) -> Metric:
    done = subprocess.run(
        ["gh", "issue", "view", str(number), "--json", "body", "--jq", ".body"],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise MetricError(f"cannot read issue {number}: {done.stderr.strip()}")
    for block in SQL_BLOCK.findall(done.stdout.replace("\r\n", "\n")):
        if CONTAINS.search(block):
            return parse_metric(block)
    raise MetricError(f"issue {number} has no sql block with a line '-- contains:'")


def definitions(category: str) -> list[Path]:
    return sorted((DEFINITIONS / category).glob("*.sql"))


def load_identity() -> dict[str, dict[str, str]]:
    return yaml.safe_load((DEFINITIONS / "inputs" / "identity.yaml").read_text("utf-8"))


def read_run(log: Path, identity: Mapping[str, Mapping[str, str]]) -> Run:
    with log.open(encoding="utf-8") as lines:
        first = json.loads(lines.readline() or "{}")
    meta_file = log.parent / META_FILE
    meta = json.loads(meta_file.read_text("utf-8")) if meta_file.exists() else None
    files = {"run.log": {first.get("message"): first}, META_FILE: meta or {}}
    found: dict[str, str] = {}
    for name, entry in identity.items():
        value: Any = files[entry["file"]]
        for key in entry["field"].split("."):
            value = (value or {}).get(key)
        if value is not None:
            found[name] = value
    return Run(
        name=log.parent.name,
        log=log,
        version=found.get("version", UNKNOWN),
        game_version=found.get("game_version", UNKNOWN),
        path=found.get("path", UNKNOWN),
        stage=found.get("stage", UNKNOWN),
        service_version=found.get("service_version", UNKNOWN)[:8],
        platform=found.get("platform", "phone").removeprefix("PLATFORM_KIND_").lower(),
        model=f"{found.get('model', UNKNOWN)} (Android {found.get('android_version', UNKNOWN)})",
        crash=found.get("crash"),
        ended=meta is None or "ended_at" in found,
        missing=tuple(name for name in identity if name not in found),
    )


def is_ancestor(commit: str, version: str) -> bool | None:
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, version], capture_output=True
    )
    return {0: True, 1: False}.get(done.returncode)


def versions_with(commits: Sequence[str], versions: Iterable[str]) -> dict[str, bool]:
    """Tell for each version if it holds one of the commits."""
    for commit in commits:
        if is_ancestor(commit, commit) is None:
            raise MetricError(f"git does not know the commit {commit} of the metric")
    return {
        version: any(is_ancestor(commit, version) for commit in commits) for version in versions
    }


def load_definitions(con: duckdb.DuckDBPyConnection, category: str) -> list[str]:
    files = definitions(category)
    for file in files:
        con.execute(file.read_text("utf-8"))
    return [file.stem for file in files]


def load_inputs() -> Inputs:
    records, spans, result = (
        yaml.safe_load((DEFINITIONS / "inputs" / name).read_text("utf-8"))
        for name in ("run_log.yaml", "spans.yaml", "survey_result.yaml")
    )
    return Inputs(records, spans, result)


def git_grep(options: Sequence[str], pattern: str, tree: Sequence[str] = ()) -> bool:
    done = subprocess.run(
        ["git", "grep", "-qF", *options, pattern, *tree, "--", *WRITERS], capture_output=True
    )
    return done.returncode == 0


@functools.cache
def commit_names(name: str, version: str) -> bool:
    return git_grep((), f'"{name}"', (version,))


def code_names(name: str, version: str | None) -> bool:
    """Tell if the code of the version holds the name as a string. None is the working tree."""
    return (
        git_grep(("--untracked",), f'"{name}"') if version is None else commit_names(name, version)
    )


@functools.cache
def package_names(package: str, name: str) -> bool:
    """Tell if the installed package holds the name as a string."""
    spec = importlib.util.find_spec(package)
    if spec is None or not spec.submodule_search_locations:
        return False
    done = subprocess.run(
        ["grep", "-rqF", "--include=*.py", f'"{name}"', *spec.submodule_search_locations]
    )
    return done.returncode == 0


def not_in_code(need: Need, version: str | None) -> list[str]:
    # The name of a cycle record is not in its message.
    names = need.names[1:] if need.record == "cycle" else need.names
    return [name for name in names if not code_names(name, version)]


def not_in_current_code(need: Need, inputs: Inputs) -> list[str]:
    if need.kind == "result":
        # The fields of the file are the fields of a dataclass, so no string has their names.
        return [name for name in need.names if not git_grep(("--untracked", "-w"), name)]
    package = inputs.entry(need).get("package")
    if package is None:
        return not_in_code(need, None)
    return [name for name in need.names if not package_names(package, name)]


def span_file_gap(run: Run) -> str | None:
    """Give the reason when the run has no whole span file."""
    file = run.log.with_name(SPAN_FILE)
    if not file.exists():
        return f"no `{SPAN_FILE}`"
    with file.open("rb") as spans:
        size = spans.seek(0, os.SEEK_END)
        spans.seek(max(size - 1, 0))
        # The exporter ends each line, so a file without that was cut during a write.
        return None if spans.read(1) == b"\n" else f"the last line of `{SPAN_FILE}` is cut"


def find_span_gaps(
    con: duckdb.DuckDBPyConnection, need: Need, inputs: Inputs, runs: Iterable[Run]
) -> dict[str, str]:
    """Give the reason for each run that did not record the span attribute."""
    entry = inputs.entry(need)
    outer = entry.get("inside", need.record)
    value = "attributes[$path::varchar]"
    if inputs.type_of(need) == "number":
        value = f"try_cast({value} as double)"
    has = f"($path::varchar is null or {value} is not null)"
    found = {
        run: counts
        for run, *counts in con.execute(
            "select run, count(*) filter (name = $outer), count(*) filter (name = $name),"
            f" count(*) filter (name = $name and {has}) from spans group by run",
            {"outer": outer, "name": need.record, "path": need.path},
        ).fetchall()
    }
    gaps: dict[str, str] = {}
    for run in runs:
        calls, spans, recorded = found.get(run.name, (0, 0, 0))
        if reason := span_file_gap(run):
            gaps[run.name] = reason
        elif spans < calls:
            gaps[run.name] = f"a span `{outer}` without a span `{need.record}`"
        elif spans and not recorded:
            gaps[run.name] = f"no attribute {inputs.describe(need)}"
        elif not spans and "package" not in entry and (absent := not_in_code(need, run.version)):
            gaps[run.name] = f"the code does not write `{absent[0]}`"
    return gaps


def find_result_gaps(
    con: duckdb.DuckDBPyConnection, need: Need, inputs: Inputs, runs: Iterable[Run]
) -> dict[str, str]:
    """Give the reason for each run that has a result but did not write the field of it."""
    types = dict(
        con.execute(
            "select run, json_type(result, $path) from survey_results", {"path": f"$.{need.path}"}
        ).fetchall()
    )
    query = "select distinct run from events where event = 'survey result'"
    with_result = {row[0] for row in con.execute(query).fetchall()}
    wanted = JSON_TYPES[inputs.type_of(need) or "object"]
    return {
        run.name: f"no {inputs.describe(need)}" if run.name in types else f"no `{RESULT_FILE}`"
        for run in runs
        if run.name in with_result and types.get(run.name) not in wanted
    }


def find_gaps(
    con: duckdb.DuckDBPyConnection, need: Need, inputs: Inputs, runs: Iterable[Run]
) -> dict[str, str]:
    """Give the reason for each run that did not record the need."""
    if need.kind == "spans":
        return find_span_gaps(con, need, inputs, runs)
    if need.kind == "result":
        return find_result_gaps(con, need, inputs, runs)
    types = JSON_TYPES.get(inputs.type_of(need) or "")
    path = None if need.path is None else f"$.{need.path.replace('[]', '[*]')}"
    if path is None:
        has = "true"
    else:
        wanted = "t <> 'NULL'" if types is None else f"t in {(*types, '')}"
        kinds = f"json_type(record, '{path}')"
        listed = kinds if "[*]" in path else f"[{kinds}]"
        has = f"len(list_filter({listed}, lambda t: {wanted})) > 0"
    found = dict(
        con.execute(
            f"select run, bool_or({has}) from events where event = ? group by run", [need.record]
        ).fetchall()
    )
    gaps: dict[str, str] = {}
    for run in runs:
        if found.get(run.name):
            continue
        if run.name in found:
            gaps[run.name] = f"no field {inputs.describe(need)}"
        elif inputs.always(need.record):
            gaps[run.name] = f"no `{need.record}` record"
        elif absent := not_in_code(need, run.version):
            gaps[run.name] = f"the code does not write `{absent[0]}`"
    return gaps


def run_outputs(con: duckdb.DuckDBPyConnection, category: str) -> list[Output]:
    outputs: list[Output] = []
    for file in definitions(category):
        columns = [row[0] for row in con.execute(f"describe {file.stem}").fetchall()]
        needs = parse_needs(file.read_text("utf-8"))
        outputs.append(Output(tuple(name for name in columns if name != "run"), needs))
    return outputs


def breakdown_outputs() -> list[Output]:
    return [
        Output((file.stem,), parse_needs(file.read_text("utf-8")))
        for file in definitions("breakdowns")
    ]


def output_gaps(
    con: duckdb.DuckDBPyConnection, outputs: Iterable[Output], runs: Iterable[Run]
) -> dict[Output, dict[str, list[str]]]:
    """Give the runs that did not record each output, by the first reason of each run."""
    inputs, runs = load_inputs(), list(runs)
    found: dict[Output, dict[str, list[str]]] = {}
    for output in outputs:
        first: dict[str, str] = {}
        for need in (need for need in output.needs if not need.optional):
            first = find_gaps(con, need, inputs, runs) | first
        reasons = found.setdefault(output, {})
        for run, reason in sorted(first.items()):
            reasons.setdefault(reason, []).append(run)
    return found


def unrecorded(reasons: Mapping[str, Sequence[str]]) -> list[str]:
    return sorted({run for runs in reasons.values() for run in runs})


def not_recorded(gaps: Mapping[Output, Mapping[str, Sequence[str]]]) -> list[str]:
    lines = [
        f"- {output}: {reason} in {', '.join(runs)}"
        for output, reasons in gaps.items()
        for reason, runs in reasons.items()
    ]
    return ["## Not recorded", "", *lines, ""] if lines else []


def load_runs(con: duckdb.DuckDBPyConnection, runs: Mapping[Run, bool | None]) -> None:
    logs = [str(run.log) for run in runs] or [os.devnull]
    con.execute("set variable logs = ?", [logs])
    spans = [str(run.log.with_name(SPAN_FILE)) for run in runs if span_file_gap(run) is None]
    con.execute("set variable span_files = ?", [spans or [os.devnull]])
    results = [str(file) for run in runs if (file := run.log.with_name(RESULT_FILE)).exists()]
    con.execute("set variable result_files = ?", [results or [os.devnull]])
    load_definitions(con, "sources")
    con.execute(
        "create table runs (run varchar, version varchar, has_change boolean,"
        " game_version varchar, path varchar, stage varchar, platform varchar,"
        " service_version varchar, model varchar, crash varchar)"
    )
    for r, has in runs.items():
        con.execute(
            "insert into runs values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [r.name, r.version, has, *r.environment, r.service_version, r.model, r.crash],
        )
    for view, category in {"base_metrics": "metrics", "run_content": "content"}.items():
        names = load_definitions(con, category)
        joins = " ".join(f"join {name} using (run)" for name in names)
        con.execute(f"create table {view} as select * from (select run from runs) {joins}")
    load_definitions(con, "breakdowns")
    load_definitions(con, "confidence")


def sample_needs(metric: Metric) -> tuple[Need, ...]:
    """Give the records that a run must have to be a sample."""
    texts = [file.read_text("utf-8") for file in definitions("metrics")]
    needs = [need for text in texts if not OPTIONAL.search(text) for need in parse_needs(text)]
    return tuple(dict.fromkeys([*needs, *metric.needs]))


def keep_samples(con: duckdb.DuckDBPyConnection, samples: Iterable[Run]) -> None:
    names = [run.name for run in samples]
    for name in ("runs", "base_metrics", "run_content", "events", "spans", "survey_results"):
        con.execute(f"delete from {name} where not list_contains(?, run)", [names])


def load_metric(con: duckdb.DuckDBPyConnection, metric: Metric) -> list[str]:
    """Load the metric and give the runs for which it has an empty value."""
    # The query comes from an issue, so it must not read or write a file.
    con.execute("set enable_external_access = false")
    con.execute("set lock_configuration = true")
    try:
        con.execute(f"create table metric as {metric.sql}")
        columns = {row[0] for row in con.execute("describe metric").fetchall()}
    except duckdb.Error as error:
        raise MetricError(f"the metric does not run: {error}") from error
    missing = {"run", "triggered", "failed"} - columns
    if missing:
        raise MetricError(f"the metric does not give {', '.join(sorted(missing))}")
    for reason, query in {
        "more than one row for": "select run from metric group by run having count(*) > 1",
        "a failure in a run that did not trigger:": "select run from metric"
        " where failed and not coalesce(triggered, false)",
    }.items():
        wrong = [row[0] for row in con.execute(f"{query} order by run").fetchall()]
        if wrong:
            raise MetricError(f"the metric gives {reason} {', '.join(wrong)}")
    con.execute(
        "create table results as select * from runs join base_metrics using (run)"
        " join run_content using (run) left join"
        " (select run, triggered, failed from metric) using (run)"
    )
    con.execute(
        "update results set triggered = false, failed = false"
        " where run not in (select run from metric)"
    )
    empty = "select run from metric where triggered is null or failed is null order by run"
    return [row[0] for row in con.execute(empty).fetchall()]


def clear_unrecorded(
    con: duckdb.DuckDBPyConnection, gaps: Mapping[Output, Mapping[str, Sequence[str]]]
) -> None:
    for output, reasons in gaps.items():
        cleared = ", ".join(f"{column} = null" for column in output.columns)
        con.execute(
            f"update results set {cleared} where list_contains(?, run)", [unrecorded(reasons)]
        )


def cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def table(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    return [
        f"| {' | '.join(header)} |",
        f"|{'---|' * len(header)}",
        *(f"| {' | '.join(cell(value) for value in row)} |" for row in rows),
        "",
    ]


def median_cell(column: str, kind: str, only: str = "") -> str:
    pattern = "{:.2f}" if kind == "DOUBLE" else "{:.10g}"
    return f"format('{pattern}', median({column}){only})"


def summaries(con: duckdb.DuckDBPyConnection, view: str) -> dict[str, str]:
    """Give the SQL that puts the runs of a group into one cell, for each column of the view
    that is not a text."""
    found: dict[str, str] = {}
    columns = [
        column for column in con.execute(f"describe {view}").fetchall() if column[1] != "VARCHAR"
    ]
    for name, kind, *_ in sorted(columns, key=lambda column: column[1] != "BOOLEAN"):
        if kind == "BOOLEAN":
            found[name] = (
                f"format('{{}} ({{:.0f}}%)', count(*) filter ({name}), 100 * avg({name}::int))"
            )
        else:
            found[name] = median_cell(name, kind, " filter (completed)")
    return found


def probability(value: float) -> str:
    return ">0.999" if value > 0.9995 else f"{value:.3f}"


def confidence(con: duckdb.DuckDBPyConnection, where: str, environment: Sequence[str]) -> list[str]:
    """Give the lines that tell if the failure is fixed, and if it is less frequent."""
    *counts, recorded_without, recorded_with, samples, stopped_without, stopped_with = con.execute(
        "select count(*) filter (failed and not has_change),"
        " count(*) filter (triggered and not has_change),"
        " count(*) filter (failed and has_change), count(*) filter (triggered and has_change),"
        " count(triggered) filter (not has_change), count(triggered) filter (has_change),"
        " count(*) filter (not has_change),"
        " count(*) filter (triggered and not failed and not completed and not has_change),"
        " count(*) filter (triggered and not failed and not completed and has_change)"
        f" from results where {where}",
        environment,
    ).fetchall()[0]

    def calculate(macro: str, *values: float) -> float:
        marks = ", ".join("?" * len(values))
        return con.execute(f"select {macro}({marks})", values).fetchall()[0][0]

    unknown = None
    if recorded_with == 0:
        unknown = "unknown, the metric gives no value for a sample with the change"
    elif counts[3] == 0:
        unknown = "unknown, the target never triggered"
    limit = unknown or f"at most {calculate('rate_limit', *counts[2:]):.1%} (95% limit)"
    if samples == 0:
        unknown = unknown or "unknown, no sample without the change"
    elif recorded_without == 0:
        unknown = unknown or "unknown, the metric gives no value for a sample without the change"
    elif counts[1] == 0:
        unknown = unknown or "unknown, no run without the change triggered"
    elif counts[0] == 0:
        unknown = unknown or "unknown, no run without the change failed"
    lower = unknown or (
        f"{probability(calculate('p_lower', *counts))}"
        f" (prior {probability(calculate('p_lower', *counts[:2], 0, 0))})"
    )
    fixed = unknown or ", ".join(
        f"{probability(calculate('p_fixed', prior, *counts))} (prior {prior})" for prior in PRIORS
    )
    lines = [
        f"- confidence that the failure is fixed: {fixed}",
        f"- confidence that the failure rate is lower: {lower}",
        f"- failure rate with the change: {limit}",
    ]
    if stopped_without or stopped_with:
        lines.append(
            "- stopped early, but counted as a run without the failure:"
            f" {stopped_without} without the change, {stopped_with} with the change"
        )
    return lines


def breakdown_table(
    con: duckdb.DuckDBPyConnection,
    name: str,
    without: Sequence[str],
    where: str,
    environment: Sequence[str],
) -> list[str]:
    """Give the medians of the runs that have each part, without the runs in 'without'."""
    sql = (DEFINITIONS / "breakdowns" / f"{name}.sql").read_text("utf-8")
    counted = "" if ALL_RUNS.search(sql) else " and completed"
    columns = [
        (column, kind)
        for column, kind, *_ in con.execute(f"describe {name}").fetchall()
        if column != "run"
    ]
    keys = [column for column, kind in columns if kind == "VARCHAR"]
    values = {column: median_cell(column, kind) for column, kind in columns if column not in keys}
    rows = con.execute(
        "with counted as (select run, has_change, count(*) over (partition by has_change) as total"
        f" from results where {where}{counted} and not list_contains(?, run))"
        f" select {', '.join(keys)}, has_change, format('{{}} of {{}}', count(*), any_value(total)),"
        f" {', '.join(values.values())} from {name} join counted using (run)"
        f" group by {', '.join(keys)}, has_change order by {', '.join(keys)}, has_change",
        [*environment, without],
    ).fetchall()
    if not rows:
        return []
    return [f"### {name}", "", *table((*keys, "change", "runs", *values), rows)]


def environment_report(
    con: duckdb.DuckDBPyConnection,
    environment: Sequence[str],
    breakdowns: Mapping[str, Sequence[str]],
) -> list[str]:
    where = "game_version = ? and path = ? and stage = ? and platform = ?"

    def distinct(column: str) -> str:
        query = f"select distinct {column} from results where {where} order by 1"
        return ", ".join(row[0] for row in con.execute(query, environment).fetchall())

    def comparison(parts: Mapping[str, str]) -> list[str]:
        groups = {
            has: values
            for has, *values in con.execute(
                f"select has_change, {', '.join(parts.values())} from results"
                f" where {where} group by has_change",
                environment,
            ).fetchall()
        }
        empty = [None] * len(parts)
        rows = zip(parts, groups.get(False, empty), groups.get(True, empty), strict=True)
        return table(("metric", "without the change", "with the change"), rows)

    parts = {
        "runs": "count(*)::varchar",
        **summaries(con, "base_metrics"),
        "triggered": "count(*) filter (triggered)::varchar",
        "failed": "count(*) filter (failed)::varchar",
    }
    versions = con.execute(
        f"select version, has_change, {', '.join(parts.values())} from results"
        f" where {where} group by version, has_change order by min(run)",
        environment,
    ).fetchall()
    runs = con.execute(
        "select run, version, completed, triggered, failed from results"
        f" where {where} and has_change order by run",
        environment,
    ).fetchall()
    kinds = [row[:2] for row in con.execute("describe run_content").fetchall() if row[0] != "run"]
    content = [name for name, kind in sorted(kinds, key=lambda item: item[1] != "VARCHAR")]
    content = [name for name in content if (name, "BOOLEAN") not in kinds]
    contents = con.execute(
        f"select run, {', '.join(content)} from results where {where} and has_change order by run",
        environment,
    ).fetchall()
    return [
        f"## game {', '.join(environment)}",
        "",
        f"- device service: {distinct('service_version')}",
        f"- platform: {distinct('model')}",
        *confidence(con, where, environment),
        "",
        *comparison(parts),
        "### content",
        "",
        *comparison(summaries(con, "run_content")),
        *(
            line
            for name, without in breakdowns.items()
            for line in breakdown_table(con, name, without, where, environment)
        ),
        *table(("version", "change", *parts), versions),
        *table(("run with the change", "version", "completed", "triggered", "failed"), runs),
        *table(("content of the run", *content), contents),
    ]


def definitions_version() -> str:
    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args, "--", "."], capture_output=True, text=True, cwd=DEFINITIONS
        )
        return done.stdout.strip()

    commit = git("log", "-1", "--format=%h") or "not committed"
    return f"{commit}-dirty" if git("status", "--porcelain") else commit


def left_out(reasons: dict[Run, str]) -> list[str]:
    names: dict[str, list[str]] = {}
    for run, reason in reasons.items():
        names.setdefault(reason, []).append(run.name)
    if not names:
        return []
    return [
        "## Runs left out",
        "",
        *(f"- {reason}: {', '.join(found)}" for reason, found in names.items()),
    ]


def describe_field(entry: Mapping[str, str]) -> str:
    return f"`{entry['field']}` in `{entry['file']}`"


def clean_runs(root: Path) -> tuple[list[Run], dict[Run, str]]:
    """Give the runs whose code is known, and the reason for each other run."""
    logs = sorted(root.glob("*/run.log"))
    identity = load_identity()
    runs = [read_run(log, identity) for log in logs if RUN_NAME.fullmatch(log.parent.name)]
    needed = [name for name, entry in identity.items() if entry["missing"] == "left out"]
    reasons: dict[Run, str] = {}
    for run in runs:
        if missing := [name for name in needed if name in run.missing]:
            reasons[run] = f"no {describe_field(identity[missing[0]])}"
        elif not run.ended:
            reasons[run] = "not ended"
        elif run.version.endswith("-dirty"):
            reasons[run] = "uncommitted changes"
        elif is_ancestor(run.version, run.version) is None:
            reasons[run] = "unknown commit"
    return [run for run in runs if run not in reasons], reasons


def sample_table(
    groups: Mapping[Run, bool], samples: Sequence[Run], wrong: Mapping[str, str]
) -> list[str]:
    """Tell how many runs of each group are samples, and why the others are not."""
    rows: list[tuple[str | int, ...]] = []
    for group, has in {"without the change": False, "with the change": True}.items():
        runs = [run for run in groups if groups[run] is has]
        kept = sum(run in samples for run in runs)
        lacking = sum(run.name in wrong for run in runs)
        rows.append((group, len(runs), kept, lacking, len(runs) - kept - lacking))
    header = ("group", "runs of a known version", "samples", "wrong records", "other environment")
    return table(header, rows)


def report(root: Path, metric: Metric) -> list[str]:
    runs, reasons = clean_runs(root)
    held = versions_with(metric.commits, sorted({run.version for run in runs}))
    groups = {run: held[run.version] for run in runs}
    lines = [f"- statistics: {definitions_version()}", ""]
    with duckdb.connect() as con:
        load_runs(con, groups)
        [wrong] = output_gaps(con, [Output(("sample",), sample_needs(metric))], runs).values()
        wrong = {name: reason for reason, names in wrong.items() for name in names}
        environments = sorted(
            {run.environment for run in runs if groups[run] and run.name not in wrong}
        )
        for run in runs:
            if run.name in wrong:
                group = "with" if groups[run] else "without"
                reasons[run] = f"{group} the change, {wrong[run.name]}"
            elif run.environment not in environments:
                reasons[run] = "no sample with the change in this environment"
        samples = [run for run in runs if run not in reasons]
        lines += sample_table(groups, samples, wrong)
        if not samples:
            return [*lines, "No sample has the change.", "", *left_out(reasons)]
        keep_samples(con, samples)
        custom = Output(METRIC_COLUMNS, metric.needs)
        outputs = [*run_outputs(con, "metrics"), *run_outputs(con, "content")]
        gaps = output_gaps(con, outputs, samples)
        if empty := load_metric(con, metric):
            gaps[custom] = {"the metric gives an empty value": empty}
        clear_unrecorded(con, gaps)
        parts = output_gaps(con, breakdown_outputs(), samples)
        breakdowns = {str(output): unrecorded(found) for output, found in parts.items()}
        for environment in environments:
            lines += environment_report(con, environment, breakdowns)
    return [*lines, *not_recorded(gaps | parts), *left_out(reasons)]


def check(root: Path, metric: Metric | None) -> tuple[list[str], bool]:
    """Tell what each output needs, and if the current code and each run record it."""
    inputs = load_inputs()
    runs, reasons = clean_runs(root)
    with duckdb.connect() as con:
        load_runs(con, dict.fromkeys(runs))
        outputs = [
            *run_outputs(con, "metrics"),
            *run_outputs(con, "content"),
            *breakdown_outputs(),
        ]
        if metric is not None:
            outputs.append(Output(METRIC_COLUMNS, metric.needs))
        gaps = output_gaps(con, outputs, runs)
    identity = load_identity()
    current = [
        f"- {name}: the current code does not write {describe_field(entry)}"
        for name, entry in identity.items()
        if not all(git_grep(("--untracked", "-w"), part) for part in entry["field"].split("."))
    ]
    current += [
        f"- {output}: the current code does not write {', '.join(f'`{name}`' for name in absent)}"
        for output in outputs
        if (
            absent := list(
                dict.fromkeys(
                    name for need in output.needs for name in not_in_current_code(need, inputs)
                )
            )
        )
    ]
    versions: dict[str, list[str]] = {}
    for run in runs:
        versions.setdefault(run.version, []).append(run.name)
    missing = {output: set(unrecorded(gaps[output])) for output in outputs}
    lines = [
        *table(
            ("output", "needs", "start option"),
            [
                (
                    str(output),
                    ", ".join(map(inputs.describe, output.needs)),
                    ", ".join(
                        dict.fromkeys(
                            f"`{option}`"
                            for need in output.needs
                            if (option := inputs.option(need))
                        )
                    )
                    or None,
                )
                for output in outputs
            ],
        ),
        *table(
            ("identity of a run", "needs", "when missing"),
            [
                (name, describe_field(entry), MISSING[entry["missing"]])
                for name, entry in identity.items()
            ],
        ),
        "## Current code",
        "",
        *(current or ["The current code names each record and each field."]),
        "",
        "## Runs that recorded each output",
        "",
        *table(
            ("version", "runs", *map(str, outputs)),
            [
                (version, len(names), *(len(set(names) - missing[output]) for output in outputs))
                for version, names in versions.items()
            ],
        ),
        *not_recorded(gaps),
        *left_out(reasons),
    ]
    return lines, not current


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the statistics of one change.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--issue", type=int, help="read the metric from this GitHub issue")
    source.add_argument("--metric", type=Path, help="read the metric from this SQL file")
    parser.add_argument(
        "--check",
        action="store_true",
        help="tell only if the current code and the runs record what the statistics need;"
        " the exit code is 1 when the current code does not",
    )
    parser.add_argument("--runs", type=Path, default=Path("data/runs"))
    args = parser.parse_args(argv)
    metric, title, ready = None, "Base metrics", True
    try:
        if args.issue is not None:
            metric, title = issue_metric(args.issue), f"Issue {args.issue}"
        elif args.metric is not None:
            metric, title = parse_metric(args.metric.read_text("utf-8")), args.metric.name
        if metric is not None:
            title = f"{title}: {', '.join(metric.commits)}"
        if args.check:
            lines, ready = check(args.runs, metric)
        elif metric is not None:
            lines = report(args.runs, metric)
        else:
            parser.error("give --issue or --metric, or use --check")
    except MetricError as error:
        print(error, file=sys.stderr)
        return 2
    print("\n".join([f"# {title}", "", *lines]))
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
