"""Compare checkpoint store save/load with default versus level-one NPZ."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import tempfile
import textwrap
import time
import zipfile
from pathlib import Path

import numpy as np

from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore


def level_one(file, **arrays):
    with zipfile.ZipFile(
        file, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True
    ) as output:
        for key, array in arrays.items():
            with output.open(key + ".npy", "w", force_zip64=True) as entry:
                np.lib.format.write_array(entry, array, allow_pickle=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compressible", action="store_true")
    parser.add_argument("--fixture", choices=("bunny", "fandisk"))
    options = parser.parse_args()
    rng = np.random.default_rng(42)
    arrays = {
        "points": rng.uniform(-5, 5, (300_000, 3)).astype(np.float32),
        "image": rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8),
        "mask": (rng.random((720, 1280)) > 0.5).astype(np.uint8) * 255,
    }
    if options.compressible:
        arrays = {key: np.zeros_like(value) for key, value in arrays.items()}
    fixture_sha = None
    if options.fixture:
        import trimesh

        source = (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "real_scans"
            / f"{options.fixture}.ply"
        )
        fixture_sha = hashlib.sha256(source.read_bytes()).hexdigest()
        mesh = trimesh.load(source, file_type="ply", force="mesh", process=True)
        arrays = {
            "vertices": np.asarray(mesh.vertices),
            "faces": np.asarray(mesh.faces),
        }
    current = ReconstructionCheckpointStore.save
    source_code = textwrap.dedent(inspect.getsource(current))
    start = source_code.index("    with zipfile.ZipFile(")
    end = source_code.index("    payload_bytes = payload.getvalue()", start)
    namespace = dict(current.__globals__)
    exec(
        source_code[:start]
        + "    np.savez_compressed(payload, **clean_arrays)\n"
        + source_code[end:],
        namespace,
    )
    previous = namespace["save"]
    samples = {"default": [], "level_one": []}
    with tempfile.TemporaryDirectory(
        prefix="scan2cad-checkpoint-compress-"
    ) as temp_dir:
        store = ReconstructionCheckpointStore(
            Path(temp_dir), source_sha256="a" * 64, parameters={}
        )
        for i in range(3):
            order = (("default", previous), ("level_one", current))
            for label, func in order if i % 2 == 0 else reversed(order):
                start = time.perf_counter()
                func(store, "mesh_prepared", arrays, {"step": 1})
                elapsed = (time.perf_counter() - start) * 1000
                path = Path(temp_dir) / "mesh_prepared.s2ccp"
                size = path.stat().st_size
                loaded, state = store.load("mesh_prepared")
                assert state == {"step": 1}
                for key in arrays:
                    assert loaded[key].dtype == arrays[key].dtype
                    assert loaded[key].tobytes() == arrays[key].tobytes()
                samples[label].append({"save_ms": elapsed, "file_bytes": size})
    result = {
        "workload": f"{options.fixture} mesh vertices and faces"
        if options.fixture
        else "synthetic all-zero arrays"
        if options.compressible
        else "synthetic float32 cloud, random photo and binary mask",
        "samples": samples,
        "median_save_ms": {
            key: statistics.median(x["save_ms"] for x in group)
            for key, group in samples.items()
        },
        "note": "actual store, fsync and load parity",
        "fixture": options.fixture,
        "fixture_sha256": fixture_sha,
        "array_shapes": {key: value.shape for key, value in arrays.items()},
    }
    output = (
        "checkpoint-compression-store-zero-2026-12-01.json"
        if options.compressible
        else "checkpoint-compression-store-screen-2026-12-01.json"
    )
    if options.fixture:
        output = f"checkpoint-compression-store-{options.fixture}-2026-12-01.json"
    Path("docs/superpowers/evidence", output).write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
