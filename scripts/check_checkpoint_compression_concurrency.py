"""Exercise alternate NPZ writer with concurrent checkpoint saves and failures."""

from __future__ import annotations

import inspect
import json
import tempfile
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore
from scripts.screen_checkpoint_compression_store import level_one


def main() -> None:
    current = ReconstructionCheckpointStore.save
    source = textwrap.dedent(inspect.getsource(current))
    start = source.index("    with zipfile.ZipFile(")
    end = source.index("    payload_bytes = payload.getvalue()", start)
    namespace = dict(current.__globals__)
    namespace["candidate_writer"] = level_one
    exec(
        source[:start]
        + "    candidate_writer(payload, **clean_arrays)\n"
        + source[end:],
        namespace,
    )
    candidate = namespace["save"]
    old_namespace = dict(current.__globals__)
    exec(
        source[:start]
        + "    np.savez_compressed(payload, **clean_arrays)\n"
        + source[end:],
        old_namespace,
    )
    original = old_namespace["save"]
    with tempfile.TemporaryDirectory(prefix="scan2cad-npz-concurrent-") as temp_dir:
        root = Path(temp_dir)
        observations = {}
        for label, func in (("original", original), ("candidate", candidate)):
            directory = root / label
            store = ReconstructionCheckpointStore(
                directory, source_sha256="a" * 64, parameters={}
            )
            store.save("mesh_prepared", {"points": np.zeros((10, 3))}, {"writer": -1})

            def write(index: int) -> str:
                data = np.full((1000, 3), index, dtype=np.int32)
                try:
                    func(store, "mesh_prepared", {"points": data}, {"writer": index})
                except OSError as exc:
                    return type(exc).__name__
                return "success"

            with ThreadPoolExecutor(max_workers=4) as executor:
                outcomes = list(executor.map(write, range(16)))
            loaded = store.load("mesh_prepared")
            assert loaded is not None
            arrays, state = loaded
            writer = state.get("writer")
            assert isinstance(writer, int) and writer in range(-1, 16)
            assert (
                np.all(arrays["points"] == writer)
                if writer >= 0
                else np.all(arrays["points"] == 0)
            )
            assert not list(directory.glob("*.tmp"))
            observations[label] = {
                "successes": outcomes.count("success"),
                "errors": sorted(x for x in outcomes if x != "success"),
                "final_writer": state["writer"],
            }
        before = (directory / "mesh_prepared.s2ccp").read_bytes()

        def fail(*args: object, **kwargs: object) -> None:
            raise OSError("controlled write failure")

        namespace["candidate_writer"] = fail
        try:
            candidate(store, "mesh_prepared", {"points": np.ones((3, 3))}, {})
        except OSError as exc:
            assert str(exc) == "controlled write failure"
        else:
            raise AssertionError("expected failure")
        assert (directory / "mesh_prepared.s2ccp").read_bytes() == before
        assert not list(directory.glob("*.tmp"))
    result = {
        "concurrent_writes_per_mode": 16,
        "workers": 4,
        "outcomes": observations,
        "failure": "prior checkpoint retained after injected archive-writer error",
        "limits": "single run; threads in one process; no crash or power failure",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-compression-concurrency-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
