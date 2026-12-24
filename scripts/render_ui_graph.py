from __future__ import annotations

import argparse
import html
import json
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ggge_ai_2.uisim.contract import UiScreen

STAGES = Path("assets/ui_stages/stages.json")
PASS_THROUGH_KINDS = frozenset({"animation", "loading"})
SCOPE = frozenset(screen.value for screen in UiScreen)
GAME = "遊戲決定"


@dataclass(frozen=True)
class Edge:
    source: str
    button: str
    label: str
    target: str
    to_group: bool


@dataclass(frozen=True)
class Group:
    name: str
    zh: str
    entry: tuple[str, ...]
    inside: tuple[str, ...]
    recall_entry: bool

    @property
    def members(self) -> tuple[str, ...]:
        return (*self.entry, *self.inside)


@dataclass(frozen=True)
class Graph:
    zh: Mapping[str, str]
    edges: tuple[Edge, ...]
    groups: Mapping[str, Group]
    targets: Mapping[str, tuple[str, ...]]


def parse(data: Mapping[str, Any]) -> Graph:
    screens: dict[str, Any] = {raw["name"]: raw for raw in data["screens"]}
    groups = {
        name: Group(
            name,
            raw["zh"],
            tuple(raw["entry"]),
            tuple(raw["inside"]),
            bool(raw.get("recall_entry", False)),
        )
        for name, raw in data["caller_groups"].items()
    }
    edges: list[Edge] = []
    targets: dict[str, tuple[str, ...]] = {}
    for name, raw in screens.items():
        if name not in SCOPE:
            continue
        for button in raw["buttons"]:
            if "to_group" in button:
                found = [(str(button["to_group"]), True)]
            else:
                found = _expand(button["to"], screens, set())
            targets[button["name"]] = tuple(_describe(target, group) for target, group in found)
            edges += [Edge(name, button["name"], button["zh"], t, g) for t, g in found]
        for target, group in _expand(raw.get("game_to", []), screens, set()):
            edges.append(Edge(name, f"{name}(game_to)", GAME, target, group))
    return Graph({name: raw["zh"] for name, raw in screens.items()}, tuple(edges), groups, targets)


def _expand(
    names: Iterable[str], screens: Mapping[str, Any], seen: set[str]
) -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        if "@" in name:
            found.append((name.split("@", 1)[0], True))
            continue
        raw = screens.get(name)
        if raw is not None and raw["kind"] in PASS_THROUGH_KINDS:
            after = [target for button in raw["buttons"] for target in button["to"]]
            found += _expand([*after, *raw.get("game_to", [])], screens, seen)
            continue
        found.append((name, False))
    return found


def _describe(target: str, group: bool) -> str:
    return f"群組 {target}" if group else target


def _node(graph: Graph, name: str, entry: bool) -> str:
    zh = graph.zh.get(name, "")
    if name not in SCOPE:
        return f'{name}["{zh}<br/>{name}<br/>模型外"]:::outside'
    return f'{name}["{zh}<br/>{name}"]' + (":::entry" if entry else "")


def mermaid(
    graph: Graph, edges: Sequence[Edge], groups: Sequence[Group], changed: set[Edge]
) -> str:
    nodes = {edge.source for edge in edges} | {e.target for e in edges if not e.to_group}
    nodes |= {member for group in groups for member in group.members}
    lines = ['%%{init: {"flowchart": {"useMaxWidth": false}}}%%', "flowchart LR"]
    placed: set[str] = set()
    for group in groups:
        title = f"{group.zh}<br/>{group.name}" + ("<br/>recall_entry" if group.recall_entry else "")
        lines += [f'  subgraph g_{group.name}["{title}"]', "    direction TB"]
        for member in group.members:
            lines.append("    " + _node(graph, member, member in group.entry))
            placed.add(member)
        lines.append("  end")
    lines += ["  " + _node(graph, name, False) for name in sorted(nodes - placed)]
    for edge in edges:
        target = f"g_{edge.target}" if edge.to_group else edge.target
        arrow = "-.->" if edge.label == GAME else "-->"
        lines.append(f'  {edge.source} {arrow}|"{edge.label}"| {target}')
    highlighted = [str(index) for index, edge in enumerate(edges) if edge in changed]
    if highlighted:
        lines.append(f"  linkStyle {','.join(highlighted)} stroke:#2f7ef5,stroke-width:3px")
    lines += [
        "  classDef entry stroke-width:3px",
        "  classDef outside stroke:#e5484d,stroke-width:2px,stroke-dasharray:5 4",
    ]
    return "\n".join(lines)


def focus(graph: Graph, names: Sequence[str]) -> tuple[list[Edge], list[Group]]:
    groups = [graph.groups[name] for name in names]
    members = {member for group in groups for member in group.members}
    edges = [
        edge
        for edge in graph.edges
        if edge.source in members
        or (edge.to_group and edge.target in names)
        or (not edge.to_group and edge.target in members)
    ]
    return edges, groups


STATE_CLASS = {"新增": "added", "改動": "changed", "刪除": "removed", "不變": "same"}


def _pill(state: str) -> str:
    return f"<span class='pill {STATE_CLASS[state]}'>{state}</span>"


def _cells(values: Iterable[str]) -> str:
    return "<br>".join(f"<code>{html.escape(value)}</code>" for value in values) or "—"


def button_rows(base: Graph, graph: Graph) -> str:
    rows: list[str] = []
    for name in sorted(base.targets.keys() | graph.targets.keys()):
        before = base.targets.get(name)
        after = graph.targets.get(name)
        if before == after:
            continue
        state = "新增" if before is None else "刪除" if after is None else "改動"
        rows.append(
            f"<tr><td>{_pill(state)}</td><td><code>{html.escape(name)}</code></td>"
            f"<td>{_cells(before or ())}</td><td>{_cells(after or ())}</td></tr>"
        )
    return "\n".join(rows)


def group_rows(base: Graph, graph: Graph) -> str:
    rows: list[str] = []
    for name in [*graph.groups, *(n for n in base.groups if n not in graph.groups)]:
        before = base.groups.get(name)
        after = graph.groups.get(name)
        state = (
            "新增"
            if before is None
            else "刪除"
            if after is None
            else "改動"
            if before != after
            else "不變"
        )
        shown = after or before
        assert shown is not None
        rows.append(
            f"<tr><td>{_pill(state)}</td>"
            f"<td><code>{html.escape(name)}</code><br>{html.escape(shown.zh)}</td>"
            f"<td>{_cells(shown.entry)}</td><td>{_cells(shown.inside)}</td>"
            f"<td>{'true' if shown.recall_entry else 'false'}</td></tr>"
        )
    return "\n".join(rows)


def outside_rows(graph: Graph) -> str:
    rows = [
        f"<li><code>{html.escape(edge.button)}</code> → <code>{html.escape(edge.target)}</code></li>"
        for edge in graph.edges
        if not edge.to_group and edge.target not in SCOPE
    ]
    return "\n".join(rows) or "<li>沒有</li>"


def page(base_ref: str, base: Graph, graph: Graph) -> str:
    changed = set(graph.edges) - set(base.edges)
    detail_edges, detail_groups = focus(graph, ("unit_detail", "unit_detail_roster", "battle_menu"))
    prep_edges, prep_groups = focus(graph, ("battle_prep_action", "battle_prep_detail"))
    diagrams = [
        ("單位設置詳情與部隊清單", mermaid(graph, detail_edges, detail_groups, changed)),
        ("戰鬥準備的兩個群組", mermaid(graph, prep_edges, prep_groups, changed)),
        ("模型範圍全圖", mermaid(graph, graph.edges, list(graph.groups.values()), changed)),
    ]
    sections = "\n".join(
        f"<section><h2>{html.escape(title)}</h2><div class='diagram'><pre class='mermaid'>"
        f"{html.escape(text)}</pre></div></section>"
        for title, text in diagrams
    )
    template = (Path(__file__).with_name("ui_graph_template.html")).read_text(encoding="utf-8")
    return (
        template.replace("{{BASE}}", html.escape(base_ref))
        .replace("{{CHANGED}}", str(len(changed)))
        .replace("{{BUTTON_ROWS}}", button_rows(base, graph))
        .replace("{{GROUP_ROWS}}", group_rows(base, graph))
        .replace("{{OUTSIDE_ROWS}}", outside_rows(graph))
        .replace("{{DIAGRAMS}}", sections)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the screen graph of stages.json as HTML.")
    parser.add_argument("--base", default="HEAD", help="git ref of the stages.json to compare with")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    shown = subprocess.run(
        ["git", "show", f"{args.base}:{STAGES}"], check=True, capture_output=True, text=True
    ).stdout
    base = parse(json.loads(shown))
    graph = parse(json.loads(STAGES.read_text(encoding="utf-8")))
    args.out.write_text(page(args.base, base, graph), encoding="utf-8")


if __name__ == "__main__":
    main()
