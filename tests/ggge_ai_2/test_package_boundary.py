import ast
from pathlib import Path

NEW_ROOT = Path(__file__).resolve().parents[2] / "src" / "ggge_ai_2"
PLANNER_ALLOWED = frozenset(
    {"belief", "cells", "mapgeom", "planner", "screenmodel", "uisearch", "uisim"}
)
BELIEF_FORBIDDEN = frozenset(
    {"actuator", "agent", "interpreter", "mapparser", "planner", "unitdetailparser"}
)
PARSERS = frozenset({"mapparser", "unitdetailparser"})
PARSER_CALLERS = frozenset({"interpreter"}) | PARSERS


def _imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.append(node.module or "")
    return names


def _internal_package(name: str) -> str | None:
    parts = name.split(".")
    return parts[1] if len(parts) >= 2 and parts[0] == "ggge_ai_2" else None


def test_ggge_ai_2_does_not_import_the_old_package():
    assert (NEW_ROOT / "agent" / "loop.py").is_file()
    offenders = [
        f"{path.relative_to(NEW_ROOT)} -> {name}"
        for path in sorted(NEW_ROOT.rglob("*.py"))
        for name in _imports(path)
        if name.split(".")[0] == "ggge_ai"
    ]

    assert offenders == []


def test_belief_does_not_import_agent_planner_actuator_interpreter_or_parsers():
    offenders = [
        f"{path.relative_to(NEW_ROOT)} -> {name}"
        for path in sorted((NEW_ROOT / "belief").rglob("*.py"))
        for name in _imports(path)
        if _internal_package(name) in BELIEF_FORBIDDEN
    ]

    assert offenders == []


def test_planner_depends_only_on_belief_and_model_packages():
    offenders = [
        f"{path.relative_to(NEW_ROOT)} -> {name}"
        for path in sorted((NEW_ROOT / "planner").rglob("*.py"))
        for name in _imports(path)
        if (pkg := _internal_package(name)) is not None and pkg not in PLANNER_ALLOWED
    ]

    assert offenders == []


def test_parsers_are_only_imported_by_interpreter():
    offenders = [
        f"{path.relative_to(NEW_ROOT)} -> {name}"
        for path in sorted(NEW_ROOT.rglob("*.py"))
        if path.relative_to(NEW_ROOT).parts[0] not in PARSER_CALLERS
        for name in _imports(path)
        if _internal_package(name) in PARSERS
    ]

    assert offenders == []
