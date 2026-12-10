from __future__ import annotations

import ast
import re
from ast import literal_eval
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "docs" / "WORKFLOW_LIFECYCLE_MAP.md"
TEST_REFERENCE = re.compile(
    r"(?:(tests/[\w./]+\.py)::)?(test_[A-Za-z0-9_]+)"
)


def test_lifecycle_map_test_references_resolve() -> None:
    for line in MAP.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = line.strip("|").split("|")
        if len(cells) < 3:
            continue

        test_file = None
        for reference in TEST_REFERENCE.finditer(cells[2]):
            if reference.group(1):
                test_file = reference.group(1)
            assert test_file is not None, reference.group(2)
            source = ROOT / test_file
            assert source.is_file(), test_file
            assert re.search(
                rf"^\s*(?:async\s+)?def {re.escape(reference.group(2))}\s*\(",
                source.read_text(encoding="utf-8"),
                re.MULTILINE,
            ), f"{test_file}::{reference.group(2)}"


REFERENCE_PATTERN = re.compile(r"`(?:(tests/[A-Za-z0-9_]+\.py)::)?(test_[A-Za-z0-9_]+)`")


def test_workflow_lifecycle_map_references_resolve_to_top_level_tests() -> None:
    references: set[tuple[str, str]] = set()
    for row in MAP.read_text(encoding="utf-8").splitlines():
        if not row.startswith("|"):
            continue
        filename = ""
        for explicit_filename, test_name in REFERENCE_PATTERN.findall(row):
            filename = explicit_filename or filename
            assert filename, f"Test reference has no file in its row: {test_name}"
            references.add((filename, test_name))

    assert references, f"No test references found in {MAP}"
    missing: list[str] = []
    top_level_tests: dict[str, set[str]] = {}
    for filename, test_name in sorted(references):
        test_path = ROOT / filename
        if not test_path.is_file():
            missing.append(f"{filename}::{test_name} (file missing)")
            continue
        if filename not in top_level_tests:
            tree = ast.parse(test_path.read_text(encoding="utf-8"), filename=str(test_path))
            top_level_tests[filename] = {
                node.name
                for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
        if test_name not in top_level_tests[filename]:
            missing.append(f"{filename}::{test_name} (top-level test function missing)")

    assert not missing, "Unresolved lifecycle map test references:\n" + "\n".join(missing)


@pytest.mark.parametrize(
    ("test_name", "parameter_name"),
    (
        (
            "test_server_restart_interrupts_real_smart_worker_and_preserves_checkpoint_for_synthetic_500k_torus",
            "resume_surface",
        ),
    ),
)
def test_large_worker_map_lists_every_parametrized_surface(
    test_name: str, parameter_name: str
) -> None:
    map_text = MAP.read_text(encoding="utf-8")
    reference = f"`tests/test_large_reconstruction_cancel.py::{test_name}`"
    row = next(line for line in map_text.splitlines() if reference in line)
    surface_list = re.search(r"\(([^()]*)\)", row.split(reference, 1)[1])
    assert surface_list is not None, f"Lifecycle map must list {parameter_name} values"
    mapped_surfaces = set(re.findall(r"`([^`]+)`", surface_list.group(1)))

    test_path = ROOT / "tests" / "test_large_reconstruction_cancel.py"
    tree = ast.parse(test_path.read_text(encoding="utf-8"), filename=str(test_path))
    test = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == test_name
    )
    parametrized_surfaces = {
        value
        for decorator in test.decorator_list
        if isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr == "parametrize"
        and decorator.args
        and literal_eval(decorator.args[0]) == parameter_name
        for value in literal_eval(decorator.args[1])
    }

    assert mapped_surfaces == parametrized_surfaces
