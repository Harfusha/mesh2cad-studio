"""Immutable intake records for real scans and their physical references.

This module archives operator-supplied evidence. It does not authenticate
certificates, reconstruct geometry, or issue CMM acceptance receipts.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from .importers import load_scan, stage_scan_file
from .path_policy import _is_symlink_or_junction


_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SUPPORTED_SCAN_SUFFIXES = {".asc", ".ply", ".stl", ".obj"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_id(value: str, code: str) -> str:
    if not isinstance(value, str) or not _ID_PATTERN.fullmatch(value):
        raise ValueError(code)
    return value


def _copy_evidence(source: Path | str, target: Path) -> dict[str, Any]:
    source_path = Path(source)
    size = stage_scan_file(source_path, target)
    return {
        "path": target.name,
        "bytes": size,
        "sha256": _sha256(target),
    }


def import_real_scan(
    source_scan: Path | str,
    dataset_dir: Path | str,
    *,
    scan_id: str,
    reference_length_mm: float,
    scan_reference_length_units: float,
    scale_uncertainty_mm: float,
    scale_reference_id: str,
    scale_reference_source: Path | str,
    cmm_protocol_source: Path | str | None = None,
    cmm_instrument_id: str | None = None,
    calibration_certificate_id: str | None = None,
    calibration_certificate_source: Path | str | None = None,
    cmm_measurements: dict[str, float] | None = None,
    dataset_class: str = "real-unmeasured",
) -> dict[str, str]:
    """Archive a scan and traceable scale reference without claiming acceptance.

    Optional CMM inputs are all-or-none. Supplied protocol/certificate files are
    preserved and hashed, but their contents and authenticity remain unverified.
    """
    if dataset_class == "synthetic":
        raise ValueError("SYNTHETIC_IMPORT_FORBIDDEN")
    if dataset_class != "real-unmeasured":
        raise ValueError("UNSUPPORTED_INTAKE_DATASET_CLASS")
    _validate_id(scan_id, "INVALID_SCAN_ID")
    _validate_id(scale_reference_id, "SCALE_REFERENCE_ID_REQUIRED")
    if (
        isinstance(reference_length_mm, bool)
        or not isinstance(reference_length_mm, (int, float))
        or not math.isfinite(reference_length_mm)
        or reference_length_mm <= 0
        or isinstance(scan_reference_length_units, bool)
        or not isinstance(scan_reference_length_units, (int, float))
        or not math.isfinite(scan_reference_length_units)
        or scan_reference_length_units <= 0
        or isinstance(scale_uncertainty_mm, bool)
        or not isinstance(scale_uncertainty_mm, (int, float))
        or not math.isfinite(scale_uncertainty_mm)
        or scale_uncertainty_mm < 0
    ):
        raise ValueError("INVALID_PHYSICAL_SCALE")

    cmm_values = (
        cmm_protocol_source,
        cmm_instrument_id,
        calibration_certificate_id,
        calibration_certificate_source,
        cmm_measurements,
    )
    if any(value is not None for value in cmm_values) and not all(
        value is not None for value in cmm_values
    ):
        raise ValueError("INCOMPLETE_CMM_PROVENANCE")
    if cmm_instrument_id is not None:
        _validate_id(cmm_instrument_id, "INVALID_CMM_INSTRUMENT_ID")
        _validate_id(
            calibration_certificate_id or "", "INVALID_CALIBRATION_CERTIFICATE_ID"
        )
        if not isinstance(cmm_measurements, dict) or not cmm_measurements:
            raise ValueError("CMM_MEASUREMENTS_REQUIRED")
        for key, value in cmm_measurements.items():
            _validate_id(key, "INVALID_CMM_MEASUREMENT_NAME")
            if not _is_valid_measurement(value):
                raise ValueError("INVALID_CMM_MEASUREMENT")

    source_path = Path(source_scan)
    if source_path.suffix.lower() not in _SUPPORTED_SCAN_SUFFIXES:
        raise ValueError("UNSUPPORTED_REAL_SCAN_FORMAT")

    root = Path(dataset_dir)
    root.mkdir(parents=True, exist_ok=True)
    record_dir = root / scan_id
    record_dir.mkdir(exist_ok=False)
    created: list[Path] = []
    try:
        scan_target = record_dir / f"scan{source_path.suffix.lower()}"
        scan_record = _copy_evidence(source_path, scan_target)
        created.append(scan_target)
        scan_points = load_scan(scan_target, source_path.suffix[1:].lower())
        scan_record["point_count"] = int(len(scan_points))
        scan_record["format"] = source_path.suffix[1:].lower()
        scale_source = Path(scale_reference_source)
        scale_target = record_dir / f"scale_reference{scale_source.suffix.lower()}"
        scale_record = _copy_evidence(scale_source, scale_target)
        created.append(scale_target)

        cmm_record: dict[str, Any] = {"status": "NOT_SUPPLIED"}
        files: dict[str, Any] = {"scan": scan_record, "scale_reference": scale_record}
        if cmm_protocol_source is not None:
            protocol_source = Path(cmm_protocol_source)
            protocol_target = (
                record_dir / f"cmm_protocol{protocol_source.suffix.lower()}"
            )
            protocol_record = _copy_evidence(protocol_source, protocol_target)
            created.append(protocol_target)
            certificate_source = Path(calibration_certificate_source or "")
            certificate_target = (
                record_dir
                / f"calibration_certificate{certificate_source.suffix.lower()}"
            )
            certificate_record = _copy_evidence(certificate_source, certificate_target)
            created.append(certificate_target)
            files.update(
                {
                    "cmm_protocol": protocol_record,
                    "calibration_certificate": certificate_record,
                }
            )
            cmm_record = {
                "status": "SUPPLIED_UNAUTHENTICATED",
                "instrument_id": cmm_instrument_id,
                "calibration_certificate_id": calibration_certificate_id,
                "measured_parameters_mm": cmm_measurements,
            }

        manifest = {
            "schema_version": 1,
            "dataset_id": scan_id,
            "dataset_class": "real-unmeasured",
            "files": files,
            "scale": {
                "mm_per_source_unit": reference_length_mm / scan_reference_length_units,
                "reference_length_mm": reference_length_mm,
                "scan_reference_length_units": scan_reference_length_units,
                "uncertainty_mm": scale_uncertainty_mm,
                "reference_id": scale_reference_id,
            },
            "cmm": cmm_record,
            "acceptance": {
                "status": "NOT_RUN",
                "passed": False,
                "reason": "Intake archives evidence; external CMM verification and geometry comparison remain required.",
            },
        }
        manifest_target = record_dir / "manifest.json"
        created.append(manifest_target)
        with manifest_target.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
        return {"scan_path": str(scan_target), "manifest_path": str(manifest_target)}
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        record_dir.rmdir()
        raise


def _is_valid_measurement(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value > 0
    )


def verify_real_scan_record(manifest_path: Path | str) -> dict[str, Any]:
    """Check archived file hashes; this does not authenticate source documents."""
    manifest_file = Path(manifest_path)
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("INVALID_REAL_SCAN_MANIFEST") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or manifest.get("dataset_class") != "real-unmeasured"
        or not isinstance(manifest.get("files"), dict)
    ):
        raise ValueError("INVALID_REAL_SCAN_MANIFEST")

    checks = []
    for kind, record in manifest["files"].items():
        if not isinstance(record, dict):
            raise ValueError("INVALID_REAL_SCAN_MANIFEST")
        relative_name = record.get("path")
        expected_hash = record.get("sha256")
        dataset_id = manifest.get("dataset_id")
        if (
            not isinstance(relative_name, str)
            or Path(relative_name).name != relative_name
            or not isinstance(dataset_id, str)
            or not _ID_PATTERN.fullmatch(dataset_id)
            or not isinstance(expected_hash, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected_hash)
        ):
            raise ValueError("INVALID_REAL_SCAN_MANIFEST")
        artifact = manifest_file.parent / relative_name
        actual_hash = (
            _sha256(artifact)
            if artifact.is_file() and not _is_symlink_or_junction(artifact)
            else None
        )
        checks.append(
            {
                "kind": kind,
                "status": (
                    "MATCH"
                    if actual_hash == expected_hash
                    and artifact.stat().st_size == record.get("bytes")
                    else "MISMATCH"
                ),
            }
        )
    integrity_ok = bool(checks) and all(item["status"] == "MATCH" for item in checks)
    return {
        "dataset_id": manifest.get("dataset_id"),
        "dataset_class": "real-unmeasured",
        "integrity_status": "MATCH" if integrity_ok else "BLOCKED_HASH_MISMATCH",
        "file_checks": checks,
        "cmm_authenticity": "UNVERIFIED",
        "acceptance": "NOT_RUN",
    }
