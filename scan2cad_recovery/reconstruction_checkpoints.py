"""Atomic, input-bound checkpoints for resumable scan reconstruction."""

from __future__ import annotations

from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import zipfile
from typing import Mapping

import numpy as np


_MAGIC = b"S2CCP1\n"
_MAX_HEADER_BYTES = 1_000_000
_STAGE_ORDER = (
    "scan_loaded",
    "point_cloud_analyzed",
    "primitives_segmented",
    "design_intent_inferred",
    "mesh_prepared",
    "solid_exported",
    "metrology_complete",
    "cpu_features_analyzed",
)
_STAGES = frozenset(_STAGE_ORDER)
_ADAPTIVE_STAGE = re.compile(r"adaptive_step_(\d{6})\Z")
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")


def _canonical_json(value: object) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("CHECKPOINT_STATE_INVALID") from exc


class ReconstructionCheckpointStore:
    """Persist numeric arrays and JSON state without pickle or partial writes."""

    def __init__(
        self,
        directory: Path,
        *,
        source_sha256: str,
        parameters: dict[str, object],
    ) -> None:
        if not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
            raise ValueError("CHECKPOINT_SOURCE_HASH_INVALID")
        self.directory = Path(directory)
        if self.directory.is_symlink():
            raise ValueError("CHECKPOINT_DIRECTORY_UNSAFE")
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.directory.is_symlink():
            raise ValueError("CHECKPOINT_DIRECTORY_UNSAFE")
        self.context = {
            "schema_version": 1,
            "engine_version": 1,
            "source_sha256": source_sha256,
            "parameters": parameters,
        }
        _canonical_json(self.context)

    def _path(self, stage: str) -> Path:
        if stage not in _STAGES and not _ADAPTIVE_STAGE.fullmatch(stage):
            raise ValueError("CHECKPOINT_STAGE_INVALID")
        return self.directory / f"{stage}.s2ccp"

    def save(
        self,
        stage: str,
        arrays: Mapping[str, np.ndarray],
        state: dict[str, object],
    ) -> None:
        path = self._path(stage)
        if path.is_symlink():
            raise ValueError("CHECKPOINT_FILE_UNSAFE")
        if not isinstance(state, dict):
            raise ValueError("CHECKPOINT_STATE_INVALID")
        state_bytes = _canonical_json(state)
        clean_arrays: dict[str, np.ndarray] = {}
        for name, value in arrays.items():
            if not isinstance(name, str) or not _KEY.fullmatch(name):
                raise ValueError("CHECKPOINT_ARRAY_INVALID")
            array = np.asarray(value)
            if array.dtype.hasobject or array.dtype.kind not in "biuf":
                raise ValueError("CHECKPOINT_ARRAY_INVALID")
            clean_arrays[name] = array

        header_template = {
            **self.context,
            "stage": stage,
            "state": None,
            "payload_sha256": "0" * 64,
        }
        if (
            len(_canonical_json(header_template)) - len(b"null") + len(state_bytes)
            > _MAX_HEADER_BYTES
        ):
            raise ValueError("CHECKPOINT_STATE_TOO_LARGE")

        payload = BytesIO()
        with zipfile.ZipFile(
            payload,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=1,
            allowZip64=True,
        ) as archive:
            for name, array in clean_arrays.items():
                with archive.open(name + ".npy", "w", force_zip64=True) as entry:
                    np.lib.format.write_array(entry, array, allow_pickle=False)
        payload_bytes = payload.getvalue()
        header = {
            **self.context,
            "stage": stage,
            "state": state,
            "payload_sha256": hashlib.sha256(payload_bytes).hexdigest(),
        }
        header_bytes = _canonical_json(header)
        if len(header_bytes) > _MAX_HEADER_BYTES:
            raise ValueError("CHECKPOINT_STATE_TOO_LARGE")
        document = (
            _MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes + payload_bytes
        )
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{stage}-", suffix=".tmp", dir=self.directory
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(document)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def load(
        self, stage: str
    ) -> tuple[dict[str, np.ndarray], dict[str, object]] | None:
        path = self._path(stage)
        if not path.exists():
            return None
        if path.is_symlink():
            raise ValueError("CHECKPOINT_FILE_UNSAFE")
        try:
            document = path.read_bytes()
            if not document.startswith(_MAGIC) or len(document) < len(_MAGIC) + 4:
                raise ValueError
            header_size = struct.unpack(">I", document[len(_MAGIC) : len(_MAGIC) + 4])[
                0
            ]
            if header_size == 0 or header_size > _MAX_HEADER_BYTES:
                raise ValueError
            start = len(_MAGIC) + 4
            header = json.loads(document[start : start + header_size])
            payload = document[start + header_size :]
            if header.get("payload_sha256") != hashlib.sha256(payload).hexdigest():
                raise ValueError
            if header.get("stage") != stage or any(
                header.get(key) != value for key, value in self.context.items()
            ):
                raise ValueError("CHECKPOINT_CONTEXT_MISMATCH")
            with np.load(BytesIO(payload), allow_pickle=False) as archive:
                arrays = {name: archive[name].copy() for name in archive.files}
            state = header.get("state")
            if not isinstance(state, dict):
                raise ValueError
            return arrays, state
        except ValueError as exc:
            if str(exc) == "CHECKPOINT_CONTEXT_MISMATCH":
                raise
            raise ValueError("CHECKPOINT_INVALID") from exc
        except Exception as exc:
            raise ValueError("CHECKPOINT_INVALID") from exc

    def load_latest(self) -> tuple[str, dict[str, np.ndarray], dict[str, object]] | None:
        adaptive_steps = [
            int(match.group(1))
            for path in self.directory.glob("adaptive_step_*.s2ccp")
            if (match := _ADAPTIVE_STAGE.fullmatch(path.stem))
        ]
        if adaptive_steps:
            return self._load_adaptive_step(max(adaptive_steps))
        for stage in reversed(_STAGE_ORDER):
            loaded = self.load(stage)
            if loaded is not None:
                arrays, state = loaded
                return stage, arrays, state
        return None

    def load_chain(
        self,
    ) -> dict[str, tuple[dict[str, np.ndarray], dict[str, object]]]:
        latest = self.load_latest()
        if latest is None:
            return {}
        latest_stage = latest[0]
        if _ADAPTIVE_STAGE.fullmatch(latest_stage):
            latest_index = int(latest_stage.rsplit("_", 1)[1])
            chain = {}
            for step in range(1, latest_index + 1):
                stage = f"adaptive_step_{step:06d}"
                loaded = self.load(stage)
                if loaded is None:
                    raise ValueError("CHECKPOINT_CHAIN_INCOMPLETE")
                chain[stage] = loaded
            return chain
        if latest_stage == "cpu_features_analyzed":
            chain = {}
            for stage in ("mesh_prepared", "cpu_features_analyzed"):
                loaded = self.load(stage)
                if loaded is None:
                    raise ValueError("CHECKPOINT_CHAIN_INCOMPLETE")
                chain[stage] = loaded
            return chain
        chain = {}
        for stage in _STAGE_ORDER[: _STAGE_ORDER.index(latest_stage) + 1]:
            loaded = self.load(stage)
            if loaded is None:
                raise ValueError("CHECKPOINT_CHAIN_INCOMPLETE")
            chain[stage] = loaded
        return chain

    def _load_adaptive_step(
        self, step: int
    ) -> tuple[str, dict[str, np.ndarray], dict[str, object]]:
        stage = f"adaptive_step_{step:06d}"
        loaded = self.load(stage)
        if loaded is None:
            raise ValueError("CHECKPOINT_CHAIN_INCOMPLETE")
        return stage, loaded[0], loaded[1]
