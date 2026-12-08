"""Screen avoiding repeated provenance updates while ingesting dense voxels."""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path
from typing import TypeAlias, cast

import numpy as np
import trimesh

from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


JSONValue: TypeAlias = (
    None
    | bool
    | int
    | float
    | str
    | tuple["JSONValue", ...]
    | list["JSONValue"]
    | dict[str, "JSONValue"]
)


def signature(value: object) -> JSONValue:
    if isinstance(value, np.ndarray):
        return {
            "dtype": value.dtype.str,
            "shape": value.shape,
            "bytes": value.tobytes().hex(),
        }
    if dataclasses.is_dataclass(value):
        return {
            field.name: signature(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, dict):
        return {str(key): signature(item) for key, item in value.items()}
    if isinstance(value, set):
        return sorted((signature(item) for item in value), key=str)
    if isinstance(value, (tuple, list)):
        return [signature(item) for item in value]
    if isinstance(value, np.generic):
        return cast(JSONValue, value.item())
    if hasattr(value, "value"):
        return cast(JSONValue, getattr(value, "value"))
    return cast(JSONValue, value)


def main() -> None:
    original = EvidenceMap.add_observation
    source = textwrap.dedent(inspect.getsource(original))
    old = """        voxel.evidence_kinds.add(obs.evidence_kind)
        voxel.observation_ids.add(obs.id)
        voxel.source_observation_ids[obs.id] = obs.evidence_kind.value
"""
    new = """        if obs.id not in voxel.observation_ids:
            voxel.evidence_kinds.add(obs.evidence_kind)
            voxel.observation_ids.add(obs.id)
            voxel.source_observation_ids[obs.id] = obs.evidence_kind.value
"""
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    exec(source.replace(old, new), namespace)
    candidate = namespace["add_observation"]
    fixture = Path("fixtures/real_scans/fandisk.ply")
    mesh = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    results = {}
    for scale in (1, 100):
        points = np.asarray(mesh.vertices * scale, dtype=np.float32)
        samples: dict[str, list[float]] = {"original": [], "candidate": []}
        signatures = {}
        for i in range(5):
            order = (("original", original), ("candidate", candidate))
            for label, func in order if i % 2 == 0 else reversed(order):
                evidence = EvidenceMap(voxel_size_mm=2.0)
                obs = Observation(
                    id="fixture",
                    asset_hash="fixture",
                    source_kind="FERRET_SCAN",
                    samples=points,
                )
                start = time.perf_counter()
                func(evidence, obs, carve_free_space=False)
                samples[label].append((time.perf_counter() - start) * 1000)
                content = signature(
                    {
                        "voxels": evidence.voxels,
                        "regions": evidence.regions,
                        "obs_to_regions": evidence.obs_to_regions,
                        "conflicts": evidence.conflicts,
                        "revision": evidence.revision,
                    }
                )
                signatures[label] = hashlib.sha256(
                    json.dumps(content, sort_keys=True).encode()
                ).hexdigest()
                if len(signatures) == 2:
                    assert signatures["original"] == signatures["candidate"]
        results[str(scale)] = {
            "milliseconds": samples,
            "median_ms": {
                key: statistics.median(values) for key, values in samples.items()
            },
            "signature_sha256": signatures["original"],
        }
    report = {
        "source_sha256": hashlib.sha256(
            Path(inspect.getfile(original)).read_bytes()
        ).hexdigest(),
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "results": results,
        "limits": "one observation, measured fixture, no carving; existing or inconsistent voxel provenance not covered",
    }
    Path(
        "docs/superpowers/evidence/evidence-voxel-membership-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
