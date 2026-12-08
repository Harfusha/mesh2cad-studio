"""Run the existing QEF parity benchmark against the freshly built Rust DLL."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-native-source-20261201/release/scan2cad_geometry_core.dll"
    expected = "043d6baa415ccc315bd3e1f5480b52b5a485db14cc5228c830c02250f9288c5f"
    assert hashlib.sha256(dll.read_bytes()).hexdigest() == expected
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    native = rust_geometry._get_rust_lib()
    assert native is not None
    for symbol in (
        "s2c_rust_qef_edge_cell_groups",
        "s2c_rust_solve_grouped_cell_qef",
        "s2c_rust_qef_dual_contouring_faces",
    ):
        assert hasattr(native, symbol), symbol
    counters: dict[str, dict[str, int]] = {}
    originals: dict[str, Callable[..., Any]] = {}
    for name in (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    ):
        original = getattr(surface_backends, name)
        originals[name] = original
        counters[name] = {"success": 0, "fallback": 0}

        def observed(
            *args: Any,
            _func: Callable[..., Any] = original,
            _name: str = name,
            **kwargs: Any,
        ) -> Any:
            value = _func(*args, **kwargs)
            counters[_name]["fallback" if value is None else "success"] += 1
            return value

        setattr(surface_backends, name, observed)
    script = root / "scripts/benchmark_qef_edge_grouping_e2e.py"
    source = script.read_text(encoding="utf-8")
    old = "qef-topology-rust-benchmark-2026-11-29.json"
    new = "qef-topology-current-dll-2026-12-01.json"
    assert source.count(old) == 1
    namespace = {"__name__": "__main__", "__file__": str(script)}
    try:
        exec(compile(source.replace(old, new), str(script), "exec"), namespace)
    finally:
        for name, func in originals.items():
            setattr(surface_backends, name, func)
    assert all(
        value["success"] > 0 and value["fallback"] == 0 for value in counters.values()
    )
    evidence_path = root / "docs/superpowers/evidence" / new
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["dll_sha256"] = expected
    evidence["native_dispatch"] = counters
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"dll_sha256": expected, "native_dispatch": counters}, indent=2))


if __name__ == "__main__":
    main()
