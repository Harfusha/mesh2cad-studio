"""Smart GPU-Accelerated Scan-to-CAD Reverse Engineering Engine."""

from __future__ import annotations
import json
import logging
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, cast
import numpy as np
import torch

from .importers import file_sha256, load_scan
from .gpu_pointcloud import GPUPointCloud, get_torch_device
from .gpu_ransac import GPUMultiPrimitiveRANSAC
from .gpu_implicit import repair_and_remesh_gpu
from .gpu_metrology import GPUMetrologyInspector
from .vision_assistant import VisionDesignAssistant
from .result_quality import classify_reconstruction_result
from .reconstruction_checkpoints import ReconstructionCheckpointStore
from .path_policy import _is_symlink_or_junction
from .upload_guard import UploadRejected, preflight_ply_face_count

_LOG = logging.getLogger(__name__)
_SOLID_STAGE_NAME = re.compile(r"\.smart-solid-[a-z0-9_]{8}")
_SOLID_STAGE_FILES = {
    "mesh.npz", "request.json", "result.json", "error.json", "model.step", "model.stl"
}

OPEN_SURFACE_PREFLIGHT_BYTES = 32 * 1024 * 1024
RECONSTRUCTION_STAGES = (
    "scan_loaded",
    "point_cloud_analyzed",
    "primitives_segmented",
    "design_intent_inferred",
    "mesh_prepared",
    "solid_exported",
    "metrology_complete",
)


def _checkpoint_pack(
    value: Any, arrays: dict[str, np.ndarray], prefix: str
) -> Any:
    is_tensor = isinstance(value, torch.Tensor)
    if is_tensor:
        value = value.detach().cpu().numpy()
    if isinstance(value, np.ndarray):
        key = f"{prefix}_{len(arrays)}"
        arrays[key] = value
        return {"__array__": key, "__tensor__": is_tensor}
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {
            str(key): _checkpoint_pack(item, arrays, prefix)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_checkpoint_pack(item, arrays, prefix) for item in value]
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise ValueError("CHECKPOINT_STATE_INVALID")


def _checkpoint_unpack(value: Any, arrays: dict[str, np.ndarray]) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__array__", "__tensor__"}:
            array = arrays[value["__array__"]]
            return torch.as_tensor(array) if value["__tensor__"] else array
        return {key: _checkpoint_unpack(item, arrays) for key, item in value.items()}
    if isinstance(value, list):
        return [_checkpoint_unpack(item, arrays) for item in value]
    return value


try:
    import cadquery as cq
    from OCP.BRepBuilderAPI import (  # type: ignore[import-untyped]
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Sewing,
        BRepBuilderAPI_MakeSolid,
    )
    from OCP.BRepCheck import BRepCheck_Analyzer  # type: ignore[import-untyped]
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # type: ignore[import-untyped]
    from OCP.IFSelect import IFSelect_RetDone  # type: ignore[import-untyped]
    from OCP.StlAPI import StlAPI_Writer  # type: ignore[import-untyped]

    HAS_OCP = True
except ImportError:
    HAS_OCP = False


def sample_analysis_points(
    points: np.ndarray, max_points: int, seed: int
) -> np.ndarray:
    """Select a deterministic bounded subset for primitive analysis only."""
    if max_points < 1:
        raise ValueError("max_points must be positive")
    if len(points) <= max_points:
        return points
    rng = np.random.default_rng(seed)
    return points[rng.choice(len(points), max_points, replace=False)]


def _prepare_with_adaptive_detail(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    prepare: Callable[..., dict[str, Any]],
    before_quadric: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Increase detail, then try one topology-aware CPU reduction when clustering fails."""
    from .mesh_quality_budget import FaceBudgetExhausted, prepare_with_adaptive_face_budget
    from .reconstruction.errors import GeneralReconstructionError

    initial_faces = 25_000
    topology_guards = {"BOUNDARY_GEOMETRY_CHANGED", "MESH_TOPOLOGY_CHANGED"}
    try:
        return prepare_with_adaptive_face_budget(
            prepare,
            vertices,
            faces,
            initial_faces=initial_faces,
            maximum_faces=80_000,
        )
    except FaceBudgetExhausted as clustered:
        if clustered.rejection_reason not in topology_guards:
            raise
        if before_quadric:
            before_quadric()
        try:
            reduced = prepare_with_adaptive_face_budget(
                prepare,
                vertices,
                faces,
                initial_faces=initial_faces,
                maximum_faces=initial_faces,
                prefer_gpu_cluster=False,
            )
        except ValueError as exc:
            if (
                isinstance(exc, (FaceBudgetExhausted, GeneralReconstructionError))
                or str(exc) in topology_guards
            ):
                raise clustered from exc
            raise
        reduced["fallback_reason"] = clustered.rejection_reason
        return reduced


def _count_unique_faces(shape: Any) -> int:
    from OCP.TopAbs import TopAbs_FACE  # type: ignore[import-untyped]
    from OCP.TopExp import TopExp  # type: ignore[import-untyped]
    from OCP.TopTools import TopTools_IndexedMapOfShape  # type: ignore[import-untyped]

    faces = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape.wrapped, TopAbs_FACE, faces)
    return int(faces.Extent())


def validate_step_roundtrip(path: Path) -> bool:
    """Reopen STEP and validate every closed solid represented in the shape."""
    if not HAS_OCP or not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        shape = cast(Any, cq.importers.importStep(str(path)).val())
        solids = shape.Solids()
        if not shape.isValid() or not solids:
            return False
        volumes = [float(solid.Volume()) for solid in solids]
        represented_faces = sum(_count_unique_faces(solid) for solid in solids)
        return (
            all(solid.isValid() for solid in solids)
            and _count_unique_faces(shape) == represented_faces
            and all(math.isfinite(volume) and volume > 0 for volume in volumes)
        )
    except Exception:
        return False


def _closed_solid_compound(
    sewed_shape: Any, expected_count: int
) -> tuple[Any, int] | None:
    """Convert every checked closed shell to a solid without dropping siblings."""
    if not HAS_OCP or expected_count < 1:
        return None
    from OCP.BRep import BRep_Builder  # type: ignore[import-untyped]
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Compound  # type: ignore[import-untyped]

    explorer = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
    solids = []
    while explorer.More():
        maker = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(explorer.Current()))
        if not maker.IsDone():
            return None
        candidate = maker.Solid()
        checked = cq.Shape(candidate)
        if not checked.isValid() or len(checked.Solids()) != 1:
            return None
        solids.append(candidate)
        explorer.Next()
    if len(solids) != expected_count:
        return None
    if len(solids) == 1:
        return cq.Shape(solids[0]), 1

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    for solid in solids:
        builder.Add(compound, solid)
    shape = cq.Shape(compound)
    if not shape.isValid() or len(shape.Solids()) != expected_count:
        return None
    return shape, expected_count


def _wait_for_smart_worker(
    process: subprocess.Popen[bytes],
    control_callback: Callable[[], None] | None,
) -> int:
    if control_callback is None:
        return process.wait()
    while True:
        try:
            return process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            control_callback()


def _smart_solid_file_status(path: Path) -> bool:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise RuntimeError(f"SMART_SOLID_PUBLISH_RECOVERY_UNSAFE_PATH:{path}")
    return True


def _write_smart_solid_publish_journal(
    path: Path, journal: dict[str, Any]
) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(journal, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_smart_solid_publish_journal(
    path: Path, step_path: Path, stl_path: Path
) -> dict[str, Any]:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("journal is not a regular file")
        journal = json.loads(path.read_text(encoding="utf-8"))
        if type(journal) is not dict or set(journal) != {
            "version",
            "transaction",
            "state",
            "targets",
        }:
            raise ValueError("journal fields are invalid")
        transaction = journal["transaction"]
        if (
            type(transaction) is not str
            or len(transaction) != 32
            or uuid.UUID(hex=transaction).hex != transaction
            or path.name != f".{step_path.name}.smart-solid-publish-{transaction}.json"
            or type(journal.get("version")) is not int
            or journal.get("version") != 1
            or journal.get("state") not in ("prepared", "publishing", "recovering", "committed")
        ):
            raise ValueError("journal identity or state is invalid")
        targets = journal["targets"]
        if (
            type(targets) is not list
            or len(targets) != 2
            or any(type(item) is not dict for item in targets)
            or any(set(item) != {"name", "existed"} for item in targets)
            or [item.get("name") for item in targets]
            != [step_path.name, stl_path.name]
            or any(type(item.get("existed")) is not bool for item in targets)
        ):
            raise ValueError("journal targets are invalid")
        return journal
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"SMART_SOLID_PUBLISH_JOURNAL_INVALID:{path}") from exc


def _recover_smart_solid_publication(
    journal_path: Path, step_path: Path, stl_path: Path
) -> None:
    journal = _read_smart_solid_publish_journal(journal_path, step_path, stl_path)
    transaction = journal["transaction"]
    targets = (step_path, stl_path)
    backups = tuple(
        target.with_name(f".{target.name}.rollback-{transaction}")
        for target in targets
    )

    if journal["state"] == "committed":
        if not all(_smart_solid_file_status(target) for target in targets):
            raise RuntimeError(f"SMART_SOLID_PUBLISH_RECOVERY_INCOMPLETE:{journal_path}")
        cleanup_errors = []
        for target, backup, entry in zip(targets, backups, journal["targets"]):
            if not entry["existed"] and _smart_solid_file_status(backup):
                cleanup_errors.append(str(backup))
                continue
            if _smart_solid_file_status(backup):
                try:
                    backup.unlink()
                except OSError:
                    cleanup_errors.append(str(backup))
        if cleanup_errors:
            raise RuntimeError(
                "SMART_SOLID_BACKUP_CLEANUP_FAILED:" + ",".join(cleanup_errors)
            )
        journal_path.unlink()
        return

    if journal["state"] != "recovering":
        journal["state"] = "recovering"
        _write_smart_solid_publish_journal(journal_path, journal)

    actions: list[tuple[Path | None, Path]] = []
    for target, backup, entry in zip(targets, backups, journal["targets"]):
        backup_exists = _smart_solid_file_status(backup)
        target_exists = _smart_solid_file_status(target)
        if entry["existed"]:
            if backup_exists:
                actions.append((backup, target))
            elif not target_exists:
                raise RuntimeError(
                    f"SMART_SOLID_PUBLISH_RECOVERY_FAILED:{backup}"
                )
        elif backup_exists:
            raise RuntimeError(f"SMART_SOLID_PUBLISH_RECOVERY_FAILED:{backup}")
        elif target_exists:
            actions.append((None, target))

    recovery_errors = []
    for backup_path, target in actions:
        try:
            if backup_path is None:
                target.unlink(missing_ok=True)
            else:
                os.replace(backup_path, target)
        except OSError:
            recovery_errors.append(str(backup_path or target))

    if recovery_errors:
        raise RuntimeError(
            "SMART_SOLID_PUBLISH_RECOVERY_FAILED:" + ",".join(recovery_errors)
        )
    journal_path.unlink()


def _recover_pending_smart_solid_publications(
    step_path: Path, stl_path: Path
) -> None:
    journals = sorted(
        step_path.parent.glob(f".{step_path.name}.smart-solid-publish-*.json")
    )
    for journal_path in journals:
        _recover_smart_solid_publication(journal_path, step_path, stl_path)
    for target in (step_path, stl_path):
        orphaned = list(target.parent.glob(f".{target.name}.rollback-*"))
        if orphaned:
            raise RuntimeError(
                "SMART_SOLID_PUBLISH_ORPHAN_BACKUP:" + ",".join(map(str, orphaned))
            )


def recover_interrupted_smart_solid_staging(output_dir: Path) -> None:
    """Reclaim worker scratch in an exclusively owned interrupted Windows job."""
    if _is_symlink_or_junction(output_dir) or not output_dir.is_dir():
        return
    for stage in output_dir.iterdir():
        if (
            not _SOLID_STAGE_NAME.fullmatch(stage.name)
            or _is_symlink_or_junction(stage)
            or not stage.is_dir()
        ):
            continue
        try:
            files = list(stage.iterdir())
            if any(
                path.name not in _SOLID_STAGE_FILES
                or _is_symlink_or_junction(path)
                or not path.is_file()
                for path in files
            ):
                continue
            for path in files:
                path.unlink()
            stage.rmdir()
        except OSError:
            _LOG.warning("Could not clean interrupted SMART stage %s", stage.name, exc_info=True)


def _run_smart_solid_worker(
    vertices: np.ndarray,
    faces: np.ndarray,
    topology: dict[str, Any],
    step_path: Path,
    stl_path: Path,
    *,
    control_callback: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Build and export the OCP solid outside the request-serving process."""
    from .job_objects import JobObjectGuard

    step_path = Path(step_path).absolute()
    stl_path = Path(stl_path).absolute()
    step_path.parent.mkdir(parents=True, exist_ok=True)
    _recover_pending_smart_solid_publications(step_path, stl_path)
    with tempfile.TemporaryDirectory(
        prefix=".smart-solid-", dir=step_path.parent
    ) as temporary:
        staging = Path(temporary)
        input_path = staging / "mesh.npz"
        request_path = staging / "request.json"
        result_path = staging / "result.json"
        np.savez(
            input_path,
            vertices=np.asarray(vertices, dtype=np.float64),
            faces=np.asarray(faces, dtype=np.int64),
        )
        request_path.write_text(json.dumps({"topology": topology}), encoding="utf-8")
        command = [sys.executable]
        if getattr(sys, "frozen", False):
            command.append("--internal-smart-solid-worker")
        else:
            command.append(str(Path(__file__).with_name("smart_solid_worker.py")))
        command.extend([
            "--build-solid",
            "--input",
            str(input_path),
            "--request",
            str(request_path),
            "--output",
            str(staging),
        ])
        guard = JobObjectGuard(memory_budget_mb=0)
        process = None
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if not guard.assign_process(process):
                process.kill()
                process.wait()
                raise RuntimeError("SMART_SOLID_WORKER_PROCESS_GUARD_FAILED")
            if process.stdin is None:
                raise RuntimeError("SMART_SOLID_WORKER_STDIN_UNAVAILABLE")
            process.stdin.write(b"GO\n")
            process.stdin.flush()
            process.stdin.close()
            return_code = _wait_for_smart_worker(process, control_callback)
            if return_code != 0:
                try:
                    error = json.loads(
                        (staging / "error.json").read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    error = {}
                raise RuntimeError(
                    f"SMART_SOLID_WORKER_FAILED:{return_code}:{error.get('error', '')}"
                )
            metadata = json.loads(result_path.read_text(encoding="utf-8"))
            status = metadata.get("solid_status")
            count = metadata.get("solid_count")
            volume = metadata.get("volume_mm3")
            if (
                status not in ("SOLID_WATERTIGHT", "OPEN_SURFACE", "INVALID_GEOMETRY")
                or type(count) is not int
                or count < 0
                or type(volume) not in (int, float)
                or not math.isfinite(volume)
                or not (staging / "model.step").is_file()
                or (staging / "model.step").stat().st_size == 0
                or not (staging / "model.stl").is_file()
                or (staging / "model.stl").stat().st_size == 0
            ):
                raise RuntimeError("SMART_SOLID_WORKER_RESULT_INVALID")
            targets = (
                (staging / "model.step", step_path),
                (staging / "model.stl", stl_path),
            )
            transaction = uuid.uuid4().hex
            journal_path = step_path.parent / f".{step_path.name}.smart-solid-publish-{transaction}.json"
            journal: dict[str, Any] = {
                "version": 1,
                "transaction": transaction,
                "state": "prepared",
                "targets": [
                    {"name": target.name, "existed": _smart_solid_file_status(target)}
                    for _, target in targets
                ],
            }
            for target in (step_path, stl_path):
                backup = target.with_name(f".{target.name}.rollback-{transaction}")
                if _smart_solid_file_status(backup):
                    raise RuntimeError(f"SMART_SOLID_PUBLISH_BACKUP_COLLISION:{backup}")
            _write_smart_solid_publish_journal(journal_path, journal)
            try:
                for (_, target), entry in zip(targets, journal["targets"]):
                    if entry["existed"]:
                        backup = target.with_name(f".{target.name}.rollback-{transaction}")
                        os.replace(target, backup)
                journal["state"] = "publishing"
                _write_smart_solid_publish_journal(journal_path, journal)
                for source, target in targets:
                    os.replace(source, target)
            except OSError as publish_error:
                try:
                    _recover_smart_solid_publication(
                        journal_path, step_path, stl_path
                    )
                except (OSError, RuntimeError) as recovery_error:
                    detail = str(recovery_error).partition(":")[2]
                    raise RuntimeError(
                        "SMART_SOLID_PUBLISH_ROLLBACK_FAILED:"
                        + (detail or str(recovery_error))
                    ) from publish_error
                raise
            journal["state"] = "committed"
            _write_smart_solid_publish_journal(journal_path, journal)
            _recover_smart_solid_publication(journal_path, step_path, stl_path)
            return {
                "topology": topology,
                "solid_status": status,
                "solid_count": count,
                "volume_mm3": float(volume),
            }
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
            guard.close()


def _run_isolated_step_validation(
    path: Path,
    *,
    control_callback: Callable[[], None] | None = None,
) -> bool:
    """Freshly validate the current STEP artifact outside the API process."""
    if not HAS_OCP:
        return False
    callback_failure = None

    def invoke_control_callback() -> None:
        nonlocal callback_failure
        try:
            if control_callback is None:
                raise RuntimeError("SMART_STEP_VALIDATION_CONTROL_UNAVAILABLE")
            control_callback()
        except Exception as exc:
            callback_failure = (exc, exc.__traceback__)
            raise

    try:
        step_path = Path(path).resolve(strict=True)
        if not step_path.is_file() or step_path.stat().st_size == 0:
            return False
        from .job_objects import JobObjectGuard

        with tempfile.TemporaryDirectory(
            prefix=".smart-step-validation-", dir=step_path.parent
        ) as temporary:
            result_path = Path(temporary) / "result.json"
            command = [sys.executable]
            if getattr(sys, "frozen", False):
                command.append("--internal-smart-solid-worker")
            else:
                command.append(str(Path(__file__).with_name("smart_solid_worker.py")))
            command.extend(
                ["--validate-step", str(step_path), "--result", str(result_path)]
            )
            guard = JobObjectGuard(memory_budget_mb=0)
            process = None
            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if not guard.assign_process(process):
                    process.kill()
                    process.wait()
                    return False
                if process.stdin is None:
                    raise RuntimeError("SMART_STEP_VALIDATION_WORKER_STDIN_UNAVAILABLE")
                process.stdin.write(b"GO\n")
                process.stdin.flush()
                process.stdin.close()
                callback = (
                    invoke_control_callback if control_callback is not None else None
                )
                if _wait_for_smart_worker(process, callback) != 0:
                    return False
                result = json.loads(result_path.read_text(encoding="utf-8"))
                valid = result.get("valid")
                return valid if type(valid) is bool else False
            finally:
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait()
                guard.close()
    except Exception:
        if callback_failure is not None:
            error, traceback = callback_failure
            raise error.with_traceback(traceback)
        return False


def _validated_volume_mm3(
    volume_mm3: float, solid_status: str, step_roundtrip: bool, solid_count: int
) -> Optional[float]:
    """Only report volume when the exported STEP contains a validated closed solid."""
    if solid_status != "SOLID_WATERTIGHT" or not step_roundtrip or solid_count < 1:
        return None
    if not math.isfinite(volume_mm3) or volume_mm3 <= 0:
        return None
    return float(volume_mm3)


def mesh_surface_topology(
    vertices: np.ndarray, faces: np.ndarray
) -> dict[str, Any]:
    """Identify open or non-manifold boundaries before making a solid."""
    import trimesh

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    if len(mesh.faces) == 0:
        return {
            "boundary_edges": 0,
            "nonmanifold_edges": 0,
            "can_form_solid": False,
            "component_count": 0,
            "closed_component_count": 0,
            "all_components_watertight": False,
            "boundary_preview_mm": [],
        }
    counts = np.bincount(mesh.edges_unique_inverse)
    boundary_edges = int((counts == 1).sum())
    nonmanifold_edges = int((counts > 2).sum())
    open_edges = mesh.edges_unique[counts == 1]
    if len(open_edges) > 256:
        open_edges = open_edges[np.linspace(0, len(open_edges) - 1, 256, dtype=int)]
    preview = np.asarray(mesh.vertices)[open_edges].mean(axis=1).tolist()
    if (
        (boundary_edges or nonmanifold_edges)
        and np.min(mesh.faces) >= 0
        and np.max(mesh.faces) < len(mesh.vertices)
        and np.isfinite(mesh.vertices).all()
    ):
        components = trimesh.graph.connected_components(
            edges=mesh.face_adjacency, nodes=np.arange(len(mesh.faces)), min_len=1
        )
    else:
        components = mesh.split(only_watertight=False)
    closed_component_count = 0
    if boundary_edges == 0 and nonmanifold_edges == 0:
        closed_component_count = sum(
            bool(component.is_watertight and component.is_winding_consistent)
            for component in components
        )
    all_components_watertight = bool(
        components and closed_component_count == len(components)
    )
    return {
        "boundary_edges": boundary_edges,
        "nonmanifold_edges": nonmanifold_edges,
        "boundary_preview_mm": preview,
        "component_count": len(components),
        "closed_component_count": closed_component_count,
        "all_components_watertight": all_components_watertight,
        "can_form_solid": bool(all_components_watertight and len(components) == 1),
    }


class SmartGPUEngine:
    def __init__(self, device: Optional[torch.device] = None):
        self.device = device or get_torch_device()
        self.ransac = GPUMultiPrimitiveRANSAC(device=self.device)
        self.metrology = GPUMetrologyInspector(device=self.device)
        self.vision = VisionDesignAssistant()

    def process_and_reconstruct(
        self,
        input_path: Path,
        output_dir: Path,
        scale_mm: float = 1.0,
        enable_design_intent: bool = True,
        dist_thresh_mm: float = 0.4,
        *,
        checkpoint_store: ReconstructionCheckpointStore | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        control_callback: Callable[[], None] | None = None,
    ) -> Dict[str, Any]:
        """Execute the full Smart GPU-accelerated Reverse Engineering Pipeline."""
        start_time = time.perf_counter()
        output_dir.mkdir(parents=True, exist_ok=True)
        checkpoint_chain = checkpoint_store.load_chain() if checkpoint_store else {}
        latest_stage = next(reversed(checkpoint_chain), None)

        def report(stage: str, status: str) -> None:
            if progress_callback:
                progress_callback(
                    {
                        "type": f"STAGE_{status}",
                        "stage": stage,
                        "completed_stages": RECONSTRUCTION_STAGES.index(stage)
                        + (status == "COMPLETED"),
                        "total_stages": len(RECONSTRUCTION_STAGES),
                    }
                )

        def save_checkpoint(
            stage: str, arrays: dict[str, np.ndarray], state: dict[str, object]
        ) -> None:
            if checkpoint_store:
                checkpoint_store.save(stage, arrays, state)
            report(stage, "COMPLETED")

        def load_stage(
            stage: str,
        ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
            checkpoint = checkpoint_chain.get(stage)
            if checkpoint is None:
                raise ValueError("CHECKPOINT_CHAIN_INCOMPLETE")
            return checkpoint

        def reached(stage: str) -> bool:
            return latest_stage is not None and RECONSTRUCTION_STAGES.index(
                latest_stage
            ) >= RECONSTRUCTION_STAGES.index(stage)

        if latest_stage:
            report(latest_stage, "RESUMED")
        if latest_stage == "metrology_complete":
            arrays, state = load_stage("metrology_complete")
            report("metrology_complete", "COMPLETED")
            result = _checkpoint_unpack(state["result"], arrays)
            if not isinstance(result, dict):
                raise ValueError("CHECKPOINT_STATE_INVALID")
            return result

        # 1. Load scan points (and faces if mesh)
        suffix = input_path.suffix.lower().lstrip(".")
        kind = "ply" if "ply" in suffix else ("obj" if "obj" in suffix else "stl")
        if latest_stage is None:
            report("scan_loaded", "STARTED")

        # Dense triangle soups are expensive to merge and fit as analytic primitives.
        # Large inputs get a direct topology check. Smaller inputs use the loaded
        # mesh topology too; byte size must not decide whether open geometry survives.
        topology_probe = None
        needs_open_surface_preflight = False
        large_point_cloud = False
        if latest_stage is None and kind in ("stl", "obj", "ply"):
            needs_open_surface_preflight = (
                input_path.stat().st_size >= OPEN_SURFACE_PREFLIGHT_BYTES
            )
            if needs_open_surface_preflight and kind == "ply":
                try:
                    large_point_cloud = preflight_ply_face_count(input_path) == 0
                except UploadRejected:
                    pass
                if large_point_cloud:
                    needs_open_surface_preflight = False
            if not needs_open_surface_preflight and not large_point_cloud:
                try:
                    import trimesh

                    topology_probe = trimesh.load(
                        str(input_path), file_type=kind, process=True
                    )
                    if isinstance(topology_probe, trimesh.Trimesh):
                        needs_open_surface_preflight = bool(
                            len(topology_probe.faces) > 0
                            and not topology_probe.is_watertight
                        )
                except Exception:
                    topology_probe = None
        if needs_open_surface_preflight:
            from .general_reconstruction import prepare_open_surface_draft
            from .reconstruction.errors import GeneralReconstructionError

            try:
                draft = prepare_open_surface_draft(
                    input_path.read_bytes(), kind, scale_mm, output_dir
                )
            except GeneralReconstructionError as exc:
                if str(exc) != "SOURCE_NOT_OPEN_SURFACE":
                    status = (
                        "SURFACE_TOPOLOGY_REQUIRED"
                        if str(exc) == "TOPOLOGY_REQUIRED"
                        else "INVALID_GEOMETRY"
                    )
                    reason_code = str(exc)
                    surface_topology = getattr(exc, "details", {})
                    if reason_code == "NONMANIFOLD_MESH":
                        message = "Některé hrany spojují tři nebo více trojúhelníků. Opravu proto zastavuji."
                        next_step = "Dodejte čistší sken těchto míst nebo opravte zdrojovou síť."
                    else:
                        message = reason_code
                        next_step = "Zkontrolujte síť nebo dodejte sken s jednoznačnějším povrchem."
                    return {
                        "status": status,
                        "reason_code": reason_code,
                        "surface_topology": surface_topology,
                        "question": next_step,
                        "message": message,
                        "next_step": next_step,
                    }
            else:
                preprocessing = draft.get("mesh_preprocessing") or {}
                accelerated_stages = [
                    stage
                    for stage, backend in preprocessing.items()
                    if str(backend).lower() == "cuda"
                ]
                execution_device = "CUDA+CPU" if accelerated_stages else "CPU"
                elapsed = round(time.perf_counter() - start_time, 3)
                return {
                    "status": "OPEN_SURFACE_DRAFT",
                    "metrology": {},
                    "unknown_regions": draft["unknown_regions"],
                    "observed_open_boundaries": draft.get(
                        "observed_open_boundaries", []
                    ),
                    "simplification_deviation": draft["simplification_deviation"],
                    "simplification_face_budget": draft.get(
                        "simplification_face_budget"
                    ),
                    "planar_patch_aggregation": draft.get("planar_patch_aggregation"),
                    "mesh_preprocessing": draft.get("mesh_preprocessing"),
                    "stage_timings_seconds": draft.get("stage_timings_seconds") or {},
                    "execution": {
                        "mode": "OPEN_SURFACE_PREFLIGHT",
                        "device": execution_device,
                        "accelerated_stages": accelerated_stages,
                        "reason": "OPEN_SURFACE_REQUIRES_REVIEW",
                        "reconstruction_seconds": elapsed,
                    },
                    "reconstruction_seconds": elapsed,
                }

        if latest_stage and RECONSTRUCTION_STAGES.index(latest_stage) >= 0:
            arrays, state = load_stage("scan_loaded")
            kind = state["kind"]
            raw_pts = arrays["raw_pts"]
            mesh_vertices = arrays.get("mesh_vertices")
            faces_to_sew = arrays.get("faces_to_sew")
            clean_pts = raw_pts
        else:
            raw_pts = load_scan(input_path, kind) * scale_mm
            clean_pts = raw_pts

            mesh_vertices = None
            faces_to_sew = None
            if kind in ("stl", "obj", "ply") and not large_point_cloud:
                try:
                    import trimesh

                    tm = (
                        topology_probe
                        if topology_probe is not None
                        else trimesh.load(str(input_path), file_type=kind, process=True)
                    )
                    if isinstance(tm, trimesh.Trimesh) and len(tm.faces) > 0:
                        mesh_vertices = (
                            np.asarray(tm.vertices, dtype=np.float64) * scale_mm
                        )
                        faces_to_sew = np.asarray(tm.faces, dtype=np.int64)
                except Exception as exc:
                    if kind in ("stl", "obj"):
                        raise ValueError(
                            "Unable to preserve input mesh topology; reconstruction stopped"
                        ) from exc

            if faces_to_sew is None or len(faces_to_sew) == 0:
                from .general_reconstruction import reconstruct_arbitrary_scan
                from .reconstruction.errors import GeneralReconstructionError

                try:
                    point_cloud_candidate = reconstruct_arbitrary_scan(
                        input_path, output_dir, scale_mm=scale_mm
                    )
                except GeneralReconstructionError as exc:
                    reason_code = str(exc)
                    point_cloud_failure = reason_code.startswith(
                        "POINT_CLOUD_TOPOLOGY_REQUIRED:"
                    )
                    message = (
                        "Z bodů nelze bezpečně určit souvislou plochu. Návrh jsem zastavil, abych nevytvořil falešnou geometrii."
                        if point_cloud_failure
                        else reason_code
                    )
                    question = (
                        "Můžete přidat další sken stejného dílu z jiné strany, aby šlo ověřit zachycené plochy?"
                        if point_cloud_failure
                        else "Můžete dodat sken s vytvořenou povrchovou sítí ve formátu STL, OBJ nebo PLY?"
                    )
                    return {
                        "status": "SURFACE_TOPOLOGY_REQUIRED"
                        if point_cloud_failure
                        else "INVALID_GEOMETRY",
                        "reason_code": reason_code,
                        "surface_topology": getattr(exc, "details", {}),
                        "question": question,
                        "message": message,
                        "next_step": question,
                    }
                return {
                    **point_cloud_candidate,
                    "execution": {
                        "mode": "CPU_POINT_CLOUD_SURFACE_RECONSTRUCTION",
                        "device": "CPU",
                        "fallback_reason": "POINT_CLOUD_REQUIRES_LOCAL_SURFACE_TRIANGULATION",
                    },
                }
            save_checkpoint(
                "scan_loaded",
                {
                    "raw_pts": raw_pts,
                    **(
                        {"mesh_vertices": mesh_vertices}
                        if mesh_vertices is not None
                        else {}
                    ),
                    **(
                        {"faces_to_sew": faces_to_sew}
                        if faces_to_sew is not None
                        else {}
                    ),
                },
                {"kind": kind},
            )

        # 2. Bounded point processing. Keep the complete sampled surface for
        # reconstruction; use a deterministic analysis subset for quadratic k-NN/RANSAC.
        if reached("point_cloud_analyzed"):
            arrays, state = load_stage("point_cloud_analyzed")
            analysis_points = arrays["analysis_points"]
            gpu_pc = GPUPointCloud(analysis_points, device=self.device)
            gpu_pc.normals = torch.as_tensor(arrays["normals"], device=self.device)
            gpu_pc.curvatures = torch.as_tensor(
                arrays["curvatures"], device=self.device
            )
            gpu_pc.normal_orientation = state["normal_orientation"]
            gpu_pc.normal_orientation_uncertainty = state[
                "normal_orientation_uncertainty"
            ]
            if "normal_orientation_confidence" in arrays:
                gpu_pc.normal_orientation_confidence = torch.as_tensor(
                    arrays["normal_orientation_confidence"], device=self.device
                )
        else:
            report("point_cloud_analyzed", "STARTED")
            analysis_points = sample_analysis_points(
                clean_pts,
                max_points=4_096,
                seed=int.from_bytes(file_sha256(input_path)[:8], "big"),
            )
            gpu_pc = GPUPointCloud(analysis_points, device=self.device)
            normals, curvatures = gpu_pc.estimate_normals(k_neighbors=25)
            if gpu_pc.normals is None or gpu_pc.curvatures is None:
                raise RuntimeError("SMART_NORMAL_ESTIMATION_INCOMPLETE")
            save_checkpoint(
                "point_cloud_analyzed",
                {
                    "analysis_points": analysis_points,
                    "normals": gpu_pc.normals.detach().cpu().numpy(),
                    "curvatures": gpu_pc.curvatures.detach().cpu().numpy(),
                    **(
                        {
                            "normal_orientation_confidence": gpu_pc.normal_orientation_confidence.detach()
                            .cpu()
                            .numpy()
                        }
                        if gpu_pc.normal_orientation_confidence is not None
                        else {}
                    ),
                },
                {
                    "normal_orientation": gpu_pc.normal_orientation,
                    "normal_orientation_uncertainty": gpu_pc.normal_orientation_uncertainty,
                },
            )

        if reached("primitives_segmented"):
            arrays, state = load_stage("primitives_segmented")
            raw_primitives = _checkpoint_unpack(state["primitives"], arrays)
        else:
            report("primitives_segmented", "STARTED")
            raw_primitives = self.ransac.segment_all_primitives(
                gpu_pc.points,
                normals=gpu_pc.normals,
                min_inliers=max(30, int(len(analysis_points) * 0.02)),
                max_primitives=6,
                num_candidates=1_024,
                dist_thresh=dist_thresh_mm,
            )
            raw_primitives = gpu_pc.to_world_primitives(raw_primitives)
            arrays = {}
            packed = _checkpoint_pack(raw_primitives, arrays, "primitive")
            save_checkpoint("primitives_segmented", arrays, {"primitives": packed})

        # 4. Local Vision-LLM Assistant: Design Intent & Nominal Snapping
        if reached("design_intent_inferred"):
            arrays, state = load_stage("design_intent_inferred")
            refined_primitives = _checkpoint_unpack(state["primitives"], arrays)
        else:
            report("design_intent_inferred", "STARTED")
            refined_primitives = self.vision.infer_design_intent(
                raw_primitives,
                enable_nominal_snapping=enable_design_intent,
            )
            # Render multi-view projection depth maps.
            self.vision.render_orthographic_depth_maps(
                clean_pts, output_dir=output_dir / "projections"
            )
            arrays = {}
            packed = _checkpoint_pack(refined_primitives, arrays, "refined")
            save_checkpoint("design_intent_inferred", arrays, {"primitives": packed})

        # 5. CAD Solid Construction (Analytic B-Rep or Watertight Manifold Sewing)
        solid_status = "UNKNOWN"
        solid_count = 0
        volume_mm3 = 0.0
        step_path = output_dir / "model.step"
        stl_path = output_dir / "model.stl"

        from .mesh_quality_budget import FaceBudgetExhausted
        from .scan_cleaning import prepare_reviewed_mesh

        if reached("mesh_prepared"):
            arrays, state = load_stage("mesh_prepared")
            clean_vertices = arrays["clean_vertices"]
            clean_faces = arrays["clean_faces"]
            mesh_simplification = state["mesh_simplification"]
        else:
            report("mesh_prepared", "STARTED")
            if mesh_vertices is None or faces_to_sew is None:
                raise ValueError("CHECKPOINT_MESH_TOPOLOGY_MISSING")
            try:
                prepared_mesh = _prepare_with_adaptive_detail(
                    mesh_vertices,
                    faces_to_sew,
                    prepare=prepare_reviewed_mesh,
                    before_quadric=lambda: report("mesh_prepared", "STARTED"),
                )
            except FaceBudgetExhausted as exc:
                report("mesh_prepared", "STARTED")
                return {
                    "status": "REVIEW_REQUIRED",
                    "reason_code": exc.code,
                    "validation_reason": exc.rejection_reason,
                    "question": "Můžete dodat ověřenou síť s menším počtem ploch a zachovanými důležitými detaily?",
                    "message": str(exc),
                    "maximum_faces": exc.maximum_faces,
                }
            mesh_vertices = prepared_mesh["vertices"]
            faces_to_sew = prepared_mesh["faces"]
            mesh_simplification = {
                "deviation": prepared_mesh["deviation"],
                "face_budget": prepared_mesh["face_budget"],
                "reduction_backend": prepared_mesh["reduction_backend"],
            }
            if "fallback_reason" in prepared_mesh:
                mesh_simplification["fallback_reason"] = prepared_mesh["fallback_reason"]
            clean_vertices, clean_faces = repair_and_remesh_gpu(
                mesh_vertices, faces_to_sew, fill_holes=False
            )
            save_checkpoint(
                "mesh_prepared",
                {
                    "clean_vertices": clean_vertices,
                    "clean_faces": clean_faces,
                },
                {"mesh_simplification": mesh_simplification},
            )

        if reached("solid_exported"):
            _, state = load_stage("solid_exported")
            topology = state["topology"]
            solid_status = state["solid_status"]
            solid_count = state["solid_count"]
            volume_mm3 = state["volume_mm3"]
        else:
            report("solid_exported", "STARTED")
            topology = mesh_surface_topology(clean_vertices, clean_faces)
            if HAS_OCP:
                solid_result = _run_smart_solid_worker(
                    clean_vertices,
                    clean_faces,
                    topology,
                    step_path,
                    stl_path,
                    control_callback=control_callback,
                )
                topology = solid_result["topology"]
                solid_status = solid_result["solid_status"]
                solid_count = solid_result["solid_count"]
                volume_mm3 = solid_result["volume_mm3"]
            save_checkpoint(
                "solid_exported",
                {},
                {
                    "topology": topology,
                    "solid_status": solid_status,
                    "solid_count": solid_count,
                    "volume_mm3": volume_mm3,
                },
            )

        normal_confidence = gpu_pc.normal_orientation_confidence
        if normal_confidence is None:
            raise RuntimeError("SMART_NORMAL_ORIENTATION_CONFIDENCE_UNAVAILABLE")

        # 6. GPU Real-time CMM Metrology Deviation Inspection.
        report("metrology_complete", "STARTED")
        metrology_report = self.metrology.compute_deviation(
            scan_points=clean_pts,
            cad_vertices=clean_vertices,
            cad_faces=clean_faces,
        )

        heatmap_ply = output_dir / "deviation_heatmap.ply"
        self.metrology.export_colored_deviation_ply(
            points=clean_pts,
            colors_rgb=metrology_report["colors_rgb"],
            output_path=heatmap_ply,
        )

        # Save metadata and reports
        dev_report_path = output_dir / "deviation_report.json"
        serializable_metrology = {
            k: v
            for k, v in metrology_report.items()
            if not isinstance(v, np.ndarray) and not isinstance(v, torch.Tensor)
        }
        dev_report_path.write_text(
            json.dumps(serializable_metrology, indent=2), encoding="utf-8"
        )

        # CAD IR & Validation output
        b_min = clean_pts.min(axis=0).tolist()
        b_max = clean_pts.max(axis=0).tolist()
        extents = (np.array(b_max) - np.array(b_min)).tolist()

        cad_ir = {
            "schema_version": 1,
            "engine": "SMART_GPU_SCAN2CAD_V1",
            "device": str(self.device),
            "units": "mm",
            "frame_id": "PART_LOCAL",
            "coordinate_precision": {
                "world_transform_dtype": "float64",
                "gpu_coordinate_dtype": "float32",
                "gpu_origin_mm": gpu_pc.world_transform.origin_mm.tolist(),
                "maximum_quantization_bound_mm": gpu_pc.max_coordinate_precision_loss_mm,
            },
            "normal_orientation": {
                "method": gpu_pc.normal_orientation,
                "uncertainty": gpu_pc.normal_orientation_uncertainty,
                "minimum_alignment_confidence": float(
                    normal_confidence.min().item()
                ),
                "mean_alignment_confidence": float(
                    normal_confidence.mean().item()
                ),
            },
            "family": "GENERAL_ARBITRARY",
            "parameters": {
                "bbox_x": {
                    "value": round(extents[0], 3),
                    "source": "GPU_INSPECTED",
                    "locked": True,
                },
                "bbox_y": {
                    "value": round(extents[1], 3),
                    "source": "GPU_INSPECTED",
                    "locked": True,
                },
                "bbox_z": {
                    "value": round(extents[2], 3),
                    "source": "GPU_INSPECTED",
                    "locked": True,
                },
                "point_count": {
                    "value": float(len(clean_pts)),
                    "source": "GPU_INSPECTED",
                    "locked": True,
                },
            },
            "mesh_simplification": mesh_simplification,
            "primitives_detected": [
                {k: v for k, v in p.items() if not isinstance(v, torch.Tensor)}
                for p in refined_primitives
            ],
            "metrology": serializable_metrology,
        }
        (output_dir / "model.cad.json").write_text(
            json.dumps(cad_ir, indent=2), encoding="utf-8"
        )

        step_roundtrip = _run_isolated_step_validation(
            step_path, control_callback=control_callback
        )
        if not step_roundtrip and solid_status != "OPEN_SURFACE":
            solid_status = "INVALID_GEOMETRY"
        result_quality = classify_reconstruction_result(
            solid_status,
            step_roundtrip,
            solid_count=solid_count,
            volume_mm3=volume_mm3,
        )
        reported_volume_mm3 = _validated_volume_mm3(
            volume_mm3, solid_status, step_roundtrip, solid_count
        )
        if result_quality["status"] != "SUCCESS":
            reported_volume_mm3 = None
        simplification_evidence = {
            "mesh_simplification": mesh_simplification,
            "simplification_deviation": mesh_simplification["deviation"],
            "simplification_face_budget": mesh_simplification["face_budget"],
        }
        val_report = {
            "status": result_quality["validation_status"],
            "reason": result_quality["reason"],
            "solid_status": solid_status,
            "solid_count": solid_count,
            "surface_topology": topology,
            **simplification_evidence,
            "volume_mm3": round(reported_volume_mm3, 4)
            if reported_volume_mm3 is not None
            else None,
            "step_roundtrip_valid": step_roundtrip,
            "primitives_count": len(refined_primitives),
            "metrological_grade": serializable_metrology["metrological_grade"],
            "metrology_status": serializable_metrology["status"],
            "coordinate_precision": cad_ir["coordinate_precision"],
            "metrology_calibrated": serializable_metrology["calibrated"],
            "metrology_certified": serializable_metrology["certified"],
            "rms_deviation_mm": serializable_metrology["rms_deviation_mm"],
            "execution_time_seconds": round(time.perf_counter() - start_time, 3),
        }
        (output_dir / "validation.json").write_text(
            json.dumps(val_report, indent=2), encoding="utf-8"
        )

        (output_dir / "model.py").write_text(
            f"# Smart GPU Scan-to-CAD Reconstructed Model\n"
            f"# Detected {len(refined_primitives)} geometric primitives on {self.device}\n"
            f"# Bounding box extents: {extents} mm\n"
            f"import cadquery as cq\n"
            f"model = cq.importers.importStep({str(step_path.name)!r})\n",
            encoding="utf-8",
        )

        result = {
            "status": result_quality["status"],
            "validation_status": result_quality["validation_status"],
            "validation_reason": result_quality["reason"],
            "solid_status": solid_status,
            "solid_count": solid_count,
            "volume_mm3": reported_volume_mm3,
            "primitives": refined_primitives,
            "metrology": serializable_metrology,
            **simplification_evidence,
            "coordinate_precision": cad_ir["coordinate_precision"],
            "artifacts": {
                "step": str(step_path),
                "stl": str(stl_path),
                "cad_ir": str(output_dir / "model.cad.json"),
                "validation": str(output_dir / "validation.json"),
                "deviation_report": str(dev_report_path),
                "deviation_heatmap": str(heatmap_ply),
            },
            "execution_time_seconds": round(time.perf_counter() - start_time, 3),
        }
        arrays = {}
        packed_result = _checkpoint_pack(result, arrays, "result")
        save_checkpoint("metrology_complete", arrays, {"result": packed_result})
        return result
