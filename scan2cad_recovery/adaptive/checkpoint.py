"""Safe, complete snapshots for resuming adaptive reconstruction steps."""

from __future__ import annotations

from dataclasses import fields
import math
from pathlib import Path
import tempfile
from typing import Any

import numpy as np
import trimesh

from .contracts import (
    Candidate,
    CandidateRepresentation,
    EvidenceKind,
    Observation,
    Region,
)
from .evidence_map import EvidenceMap


def _json_value(value: Any, arrays: dict[str, np.ndarray]) -> Any:
    if isinstance(value, np.ndarray):
        return _json_value(value.tolist(), arrays)
    if isinstance(value, np.generic):
        return _json_value(value.item(), arrays)
    if hasattr(value, "value") and isinstance(value.value, str):
        return value.value
    if isinstance(value, (bytes, bytearray)):
        key = f"checkpoint_blob_{len(arrays):06d}"
        arrays[key] = np.frombuffer(value, dtype=np.uint8).copy()
        return {"$bytes_array": key}
    if isinstance(value, float) and not math.isfinite(value):
        return {
            "$float": "nan" if math.isnan(value) else "inf" if value > 0 else "-inf"
        }
    if isinstance(value, dict):
        return {str(key): _json_value(item, arrays) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item, arrays) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("ADAPTIVE_CHECKPOINT_VALUE_UNSUPPORTED")


def _from_json(value: Any, arrays: dict[str, np.ndarray]) -> Any:
    if isinstance(value, list):
        return [_from_json(item, arrays) for item in value]
    if isinstance(value, dict):
        if set(value) == {"$bytes_array"}:
            return arrays[value["$bytes_array"]].tobytes()
        if set(value) == {"$float"}:
            return {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}[
                value["$float"]
            ]
        return {key: _from_json(item, arrays) for key, item in value.items()}
    return value


def _save_geometry(
    name: str, geometry: Any, arrays: dict[str, np.ndarray]
) -> dict[str, str]:
    if geometry is None:
        return {"kind": "none"}
    if isinstance(geometry, np.ndarray):
        arrays[name] = geometry
        return {"kind": "array", "name": name}
    if isinstance(geometry, trimesh.Trimesh):
        arrays[name + "_vertices"] = np.asarray(geometry.vertices)
        arrays[name + "_faces"] = np.asarray(geometry.faces)
        return {"kind": "trimesh", "name": name}
    if isinstance(geometry, dict):
        return {"kind": "dict", "value": _json_value(geometry, arrays)}
    if hasattr(geometry, "exportStep"):
        import cadquery as cq

        with tempfile.TemporaryDirectory(prefix="scan2cad-checkpoint-") as temp_dir:
            path = Path(temp_dir) / "candidate.step"
            cq.exporters.export(geometry, str(path), "STEP")
            arrays[name + "_step"] = np.frombuffer(path.read_bytes(), dtype=np.uint8)
        return {"kind": "step", "name": name}
    raise ValueError("ADAPTIVE_CHECKPOINT_GEOMETRY_UNSUPPORTED")


def _load_geometry(spec: dict[str, str], arrays: dict[str, np.ndarray]) -> Any:
    kind = spec["kind"]
    if kind == "none":
        return None
    if kind == "array":
        return arrays[spec["name"]].copy()
    if kind == "trimesh":
        return trimesh.Trimesh(
            vertices=arrays[spec["name"] + "_vertices"].copy(),
            faces=arrays[spec["name"] + "_faces"].copy(),
            process=False,
        )
    if kind == "dict":
        return _from_json(spec["value"], arrays)
    if kind == "step":
        import cadquery as cq

        with tempfile.TemporaryDirectory(prefix="scan2cad-checkpoint-") as temp_dir:
            path = Path(temp_dir) / "candidate.step"
            path.write_bytes(arrays[spec["name"] + "_step"].tobytes())
            return cq.importers.importStep(str(path)).val()
    raise ValueError("ADAPTIVE_CHECKPOINT_GEOMETRY_INVALID")


def serialize_pipeline_state(
    evidence_map: EvidenceMap,
    candidates: list[Candidate],
    *,
    step: int,
    action_trace: list[str],
    ranker: Any,
    execution_receipts: list[Any] | None = None,
    validation_receipts: list[Any] | None = None,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    arrays: dict[str, np.ndarray] = {}
    observations = []
    for index, obs in enumerate(evidence_map.observations.values()):
        prefix = f"obs_{index:06d}"
        record: dict[str, Any] = {}
        metadata = dict(obs.metadata)
        photo_refs = {}
        for name in ("image_bgr", "foreground_mask"):
            value = metadata.get(name)
            if (
                isinstance(value, np.ndarray)
                and value.dtype.kind in "biuf"
                and not value.dtype.hasobject
                and value.ndim in (2, 3)
            ):
                key = f"checkpoint_photo_{index:06d}_{name}"
                arrays[key] = value.copy()
                photo_refs[name] = key
                del metadata[name]
        for key in ("samples", "normals", "colors", "covariance"):
            value = getattr(obs, key)
            if value is not None:
                arrays[prefix + "_" + key] = np.asarray(value)
                record[key] = prefix + "_" + key
        record.update(
            {
                field.name: _json_value(
                    metadata if field.name == "metadata" else getattr(obs, field.name),
                    arrays,
                )
                for field in fields(Observation)
                if field.name not in {"samples", "normals", "colors", "covariance"}
            }
        )
        record["evidence_kind"] = obs.evidence_kind.value
        record["photo_array_refs"] = photo_refs
        observations.append(record)

    candidate_records = []
    for index, candidate in enumerate(candidates):
        record = {
            field.name: _json_value(getattr(candidate, field.name), arrays)
            for field in fields(Candidate)
            if field.name != "geometry_ref"
        }
        record["representation"] = candidate.representation.value
        record["geometry"] = _save_geometry(
            f"candidate_{index:06d}", candidate.geometry_ref, arrays
        )
        candidate_records.append(record)

    residuals = {}
    for index, (region_id, values) in enumerate(
        evidence_map.residual_distributions.items()
    ):
        key = f"residual_{index:06d}"
        arrays[key] = np.asarray(values)
        residuals[region_id] = key
    predictor = ranker.loss_predictor
    state = {
        "schema_version": 3,
        "step": step,
        "observations": observations,
        "candidates": candidate_records,
        "action_trace": action_trace,
        "evidence_map": {
            "voxel_size_mm": evidence_map.voxel_size_mm,
            "max_voxels": evidence_map.max_voxels,
            "max_coord_mm": evidence_map.max_coord_mm,
            "revision": evidence_map.revision,
            "regions": [
                {
                    field.name: _json_value(getattr(region, field.name), arrays)
                    for field in fields(Region)
                }
                for region in evidence_map.regions.values()
            ],
            "obs_to_regions": {
                obs_id: sorted(region_ids)
                for obs_id, region_ids in evidence_map.obs_to_regions.items()
            },
            "voxel_region_ids": [
                [list(voxel.coord), voxel.region_id]
                for voxel in evidence_map.voxels.values()
                if voxel.region_id is not None
            ],
            "dirty_regions": sorted(evidence_map.dirty_regions),
            "residual_distributions": residuals,
            "conflicts": _json_value(evidence_map.conflicts, arrays),
            "dropped_new_voxels": evidence_map.dropped_new_voxels,
        },
        "ranker": {
            "evidence_revision": ranker.evidence_revision,
            "executed_action_hashes": sorted(ranker.executed_action_hashes),
            "action_failure_counts": ranker.action_failure_counts,
            "consecutive_stagnant_iterations": ranker.consecutive_stagnant_iterations,
            "last_loss": _json_value(ranker.last_loss, arrays),
            "loss_predictor": {
                "weights": _json_value(predictor.weights, arrays),
                "model_version": predictor.model_version,
                "is_trained": predictor.is_trained,
                "train_record_count": predictor.train_record_count,
            },
        },
        "execution_receipts": [
            _json_value(vars(r), arrays) for r in execution_receipts or []
        ],
        "validation_receipts": [
            _json_value(vars(r), arrays) for r in validation_receipts or []
        ],
    }
    return arrays, state


def restore_pipeline_state(
    arrays: dict[str, np.ndarray], state: dict[str, Any]
) -> tuple[EvidenceMap, list[Candidate], dict[str, Any]]:
    version = state.get("schema_version")
    if version not in (2, 3):
        raise ValueError("ADAPTIVE_CHECKPOINT_VERSION_UNSUPPORTED")
    map_state = state["evidence_map"]
    evidence_map = EvidenceMap(
        voxel_size_mm=map_state["voxel_size_mm"],
        max_voxels=map_state["max_voxels"],
        max_coord_mm=map_state["max_coord_mm"],
    )
    used_photo_refs = set()
    for index, record in enumerate(state["observations"]):
        values = {
            key: _from_json(value, arrays)
            for key, value in record.items()
            if key
            not in {
                "samples",
                "normals",
                "colors",
                "covariance",
                "evidence_kind",
                "photo_array_refs",
            }
        }
        if version == 3:
            refs = record.get("photo_array_refs")
            if not isinstance(refs, dict) or set(refs) - {
                "image_bgr",
                "foreground_mask",
            }:
                raise ValueError("PHOTO_ARRAY_REFS_INVALID")
            for name, key in refs.items():
                if (
                    key != f"checkpoint_photo_{index:06d}_{name}"
                    or key not in arrays
                    or key in used_photo_refs
                    or name in values["metadata"]
                ):
                    raise ValueError("PHOTO_ARRAY_REFS_INVALID")
                array = arrays[key]
                if (
                    array.dtype.kind not in "biuf"
                    or array.dtype.hasobject
                    or array.ndim not in (2, 3)
                ):
                    raise ValueError("PHOTO_ARRAY_REFS_INVALID")
                values["metadata"][name] = array.copy()
                used_photo_refs.add(key)
        for key in ("samples", "normals", "colors", "covariance"):
            array_key = record.get(key)
            values[key] = arrays[array_key].copy() if array_key else None
        values["evidence_kind"] = EvidenceKind(record["evidence_kind"])
        obs = Observation(**values)
        evidence_map.add_observation(
            obs, carve_free_space=obs.source_kind != "QUEST_STEREO"
        )
    if version == 3 and used_photo_refs != {
        key for key in arrays if key.startswith("checkpoint_photo_")
    }:
        raise ValueError("PHOTO_ARRAY_REFS_INVALID")
    evidence_map.regions = {}
    for record in map_state["regions"]:
        values = {key: _from_json(value, arrays) for key, value in record.items()}
        values["flags"] = set(values["flags"])
        region = Region(**values)
        evidence_map.regions[region.id] = region
    evidence_map.obs_to_regions = {
        obs_id: set(region_ids)
        for obs_id, region_ids in map_state["obs_to_regions"].items()
    }
    for coord, region_id in map_state["voxel_region_ids"]:
        voxel = evidence_map.voxels.get(tuple(coord))
        if voxel is not None:
            voxel.region_id = region_id
    evidence_map.revision = map_state["revision"]
    candidates = []
    for record in state["candidates"]:
        values = {
            key: _from_json(value, arrays)
            for key, value in record.items()
            if key != "geometry"
        }
        values["representation"] = CandidateRepresentation(record["representation"])
        values["correlation_groups"] = set(values["correlation_groups"])
        values["geometry_ref"] = _load_geometry(record["geometry"], arrays)
        candidate = Candidate(**values)
        candidates.append(candidate)
        evidence_map.register_candidate(candidate)
    evidence_map.dirty_regions = set(map_state["dirty_regions"])
    evidence_map.residual_distributions = {
        region_id: arrays[key].copy()
        for region_id, key in map_state["residual_distributions"].items()
    }
    evidence_map.conflicts = _from_json(map_state["conflicts"], arrays)
    evidence_map.dropped_new_voxels = map_state["dropped_new_voxels"]
    restored = dict(state)
    restored["ranker"] = _from_json(state["ranker"], arrays)
    restored["execution_receipts"] = _from_json(state["execution_receipts"], arrays)
    restored["validation_receipts"] = _from_json(state["validation_receipts"], arrays)
    return evidence_map, candidates, restored
