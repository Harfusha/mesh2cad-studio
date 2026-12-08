"""Build a static, regenerable inventory of Scan2CAD runtime and tooling code."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXPENSIVE = re.compile(
    r"query_ball|\.query\b|cdist|cuda|torch\.|\.to\(|meshgrid|voxel|ransac|spline|cadquery|open\w*cascade|\.triangles|\.vertices|setpositions",
    re.IGNORECASE,
)
LOOP_TYPES = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


class FunctionMetrics(ast.NodeVisitor):
    def __init__(self, root: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.root = root
        self.loops = 0
        self.calls: set[str] = set()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if node is self.root:
            self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        if node is self.root:
            self.generic_visit(node)

    def visit_ClassDef(self, _node: ast.ClassDef) -> None:
        return

    def visit(self, node: ast.AST) -> None:
        if isinstance(node, LOOP_TYPES):
            self.loops += 1
        if isinstance(node, ast.Call):
            call = ast.unparse(node.func)
            if EXPENSIVE.search(call):
                self.calls.add(call)
        super().visit(node)


def python_functions(
    paths: list[Path], test_names: Counter[str]
) -> list[dict[str, Any]]:
    records = []

    def walk(node: ast.AST, path: Path, scope: tuple[str, ...]) -> None:
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                walk(child, path, (*scope, node.name))
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            metrics = FunctionMetrics(node)
            metrics.visit(node)
            end = getattr(node, "end_lineno", node.lineno)
            records.append(
                {
                    "language": "python",
                    "path": path.as_posix(),
                    "symbol": ".".join((*scope, node.name)),
                    "line": node.lineno,
                    "end_line": end,
                    "loc": end - node.lineno + 1,
                    "loop_nodes": metrics.loops,
                    "expensive_calls": sorted(metrics.calls),
                    "test_token_occurrences": test_names[node.name],
                }
            )
            for child in node.body:
                walk(child, path, (*scope, node.name))

    for path in paths:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in tree.body:
            walk(node, path.relative_to(ROOT), ())
    return records


def identifier_counts(paths: list[Path]) -> Counter[str]:
    names: Counter[str] = Counter()
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        names.update(re.findall(r"\b[A-Za-z_]\w*\b", text))
    return names


def python_call_sites(paths: list[Path]) -> dict[str, list[str]]:
    sites: dict[str, list[str]] = {}
    for path in paths:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            target = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", None)
            if target:
                sites.setdefault(target, []).append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    return {name: sorted(set(locations)) for name, locations in sites.items()}


def csharp_inventory(paths: list[Path]) -> list[dict[str, Any]]:
    classes = re.compile(r"\bclass\s+(\w+)")
    noncode = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|@"(?:[^"]|"")*"|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
    declaration = re.compile(
        r"^\s*(?:(?:public|private|protected|internal|static|async|override|virtual|sealed|new|partial|extern)\s+)*(?:[\w<>,\[\].?]+\s+)+(?P<name>\w+)\s*\(",
    )
    records = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()
        code = noncode.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), text)
        stack = []
        brace_ends = {}
        for index, character in enumerate(code):
            if character == "{":
                stack.append(index)
            elif character == "}" and stack:
                brace_ends[stack.pop()] = index
        class_ranges = []
        for match in classes.finditer(code):
            opening = code.find("{", match.end())
            if opening in brace_ends:
                class_ranges.append((opening, brace_ends[opening], match.group(1)))
        offset = 0
        for i, line in enumerate(lines):
            method = declaration.match(line)
            if method:
                line_no = i + 1
                class_name = next((name for start, end, name in reversed(class_ranges)
                                   if start < offset < end), "")
                name = method.group("name")
                opening = offset + method.end() - 1
                depth = 0
                closing = opening
                for closing in range(opening, len(text)):
                    if text[closing] == "(":
                        depth += 1
                    elif text[closing] == ")":
                        depth -= 1
                        if depth == 0:
                            break
                body_start = closing + 1
                while body_start < len(text) and text[body_start].isspace():
                    body_start += 1
                if text.startswith("=>", body_start):
                    body = text[body_start : text.find(";", body_start) + 1]
                elif body_start < len(text) and text[body_start] == "{":
                    brace_depth = 0
                    body_end = body_start
                    for body_end in range(body_start, len(text)):
                        if text[body_end] == "{":
                            brace_depth += 1
                        elif text[body_end] == "}":
                            brace_depth -= 1
                            if brace_depth == 0:
                                break
                    body = text[body_start : body_end + 1]
                else:
                    body = ""
                records.append(
                    {
                        "language": "csharp",
                        "path": path.relative_to(ROOT).as_posix(),
                        "symbol": f"{class_name}.{name}" if class_name else name,
                        "line": line_no,
                        "frame_callback": name in {"Update", "FixedUpdate", "LateUpdate", "OnGUI"},
                        "lifecycle": name in {"Awake", "Start", "OnEnable", "OnDisable", "OnDestroy"},
                        "allocation_or_query_markers": sorted(
                            set(re.findall(r"\b(?:new\s+\w+(?:<[^>]+>)?\s*(?:\[|\()|GetComponent\w*|SetPosition\w*|Instantiate|ToList)\b", body))
                        ),
                        "loop_nodes": len(re.findall(r"\b(?:for|foreach|while)\s*\(", body)),
                    }
                )
            offset += len(line) + 1
    return records


def regex_inventory(
    paths: list[Path], language: str, patterns: list[re.Pattern[str]]
) -> list[dict[str, Any]]:
    records = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            for match in pattern.finditer(text):
                name = match.group(1)
                records.append(
                    {
                        "language": language,
                        "path": path.relative_to(ROOT).as_posix(),
                        "symbol": name,
                        "line": text.count("\n", 0, match.start()) + 1,
                    }
                )
    return records


def git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def build(output: Path) -> dict[str, Any]:
    python_paths = [
        *ROOT.joinpath("scan2cad_recovery").rglob("*.py"),
        *ROOT.joinpath("scripts").rglob("*.py"),
        *ROOT.glob("*.py"),
    ]
    test_paths = list(ROOT.joinpath("tests").rglob("*.py"))
    test_names = identifier_counts(test_paths)
    py = python_functions(python_paths, test_names)
    production_call_sites = python_call_sites(python_paths)
    test_call_sites = python_call_sites(test_paths)
    for record in py:
        name = record["symbol"].rsplit(".", 1)[-1]
        record["python_caller_site_count"] = len(production_call_sites.get(name, []))
        record["python_caller_sites"] = production_call_sites.get(name, [])[:25]
        record["python_test_call_site_count"] = len(test_call_sites.get(name, []))
        record["python_test_call_sites"] = test_call_sites.get(name, [])[:25]
    rust_paths = [
        p
        for base in (ROOT.joinpath("crates"), ROOT.joinpath("src-tauri/src"))
        for p in base.rglob("*.rs")
        if "target" not in p.parts
    ]
    rust = regex_inventory(rust_paths, "rust", [re.compile(r"\b(?:pub\s+)?(?:unsafe\s+)?(?:extern\s+\"C\"\s+)?fn\s+(\w+)")])
    cs_paths = [*ROOT.joinpath("pcvr/Assets/Scan2CAD").rglob("*.cs")]
    cs = csharp_inventory(cs_paths)
    web_paths = [p for p in ROOT.joinpath("web").rglob("*") if p.suffix in {".js", ".mjs", ".ts", ".tsx"}]
    web = regex_inventory(
        web_paths,
        "web",
        [
            re.compile(r"\b(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\("),
            re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"),
        ],
    )
    shader_paths = [p for p in ROOT.joinpath("pcvr/Assets/Scan2CAD").rglob("*") if p.suffix in {".shader", ".compute"}]
    shaders = regex_inventory(
        shader_paths,
        "shader",
        [re.compile(r"#pragma\s+(?:kernel|vertex|fragment)\s+(\w+)")],
    )
    files = {
        "python_production_and_tools": len(python_paths),
        "python_tests": len(test_paths),
        "rust": len(rust_paths),
        "pcvr_csharp": len(cs_paths),
        "web": len(web_paths),
        "shader": len(shader_paths),
    }
    result: dict[str, Any] = {
        "head": git_head(),
        "working_tree_note": "Inventory reflects the working tree; many files were already modified before this task.",
        "files": files,
        "counts": {
            "python_functions": len(py),
            "python_functions_with_test_call_sites": sum(bool(x["python_test_call_site_count"]) for x in py),
            "rust_functions": len(rust),
            "pcvr_csharp_methods_approx": len(cs),
            "pcvr_frame_callbacks": sum(x["frame_callback"] for x in cs),
            "web_functions_approx": len(web),
            "shader_kernels": len(shaders),
        },
        "python_functions": py,
        "rust_functions": rust,
        "pcvr_csharp_methods_approx": cs,
        "web_functions_approx": web,
        "shader_kernels": shaders,
        "method": "Python AST; C#/web entry declarations by bounded lexical patterns; shader #pragma kernels.",
        "limitations": [
            "Python caller sites match the final called identifier, not overload or dynamic dispatch identity; they are not a complete call graph.",
            "Static inventory is not a complete dynamic call graph or runtime profile.",
            "C# and web symbol extraction is approximate; overloads and generated/runtime reflection can be missed.",
            "test_token_occurrences is lexical evidence, not proof a test executes the function.",
        ],
    }
    assert result["counts"]["python_functions"] > 0
    assert result["counts"]["pcvr_csharp_methods_approx"] > 0
    assert result["counts"]["pcvr_frame_callbacks"] > 0
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/scan2cad-runtime-inventory-2026-11-29.json",
    )
    args = parser.parse_args()
    result = build(args.output)
    print(json.dumps({"head": result["head"], "files": result["files"], "counts": result["counts"], "output": str(args.output)}))


if __name__ == "__main__":
    main()
