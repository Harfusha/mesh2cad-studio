"""Trainable tabular regression model for Layer 2 Next Best Action expected loss prediction (F-028, F-063)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import tempfile
from pathlib import Path
from typing import Any
import numpy as np

from .learning import ReconstructionStepRecord

logger = logging.getLogger(__name__)

FEATURE_NAMES = [
    "observability",
    "criticality",
    "residuals_rms_mm",
    "point_density",
    "curvature",
    "has_flat",
    "has_high_curvature",
    "candidate_count",
    "is_solid_present",
]

MODEL_SCHEMA_VERSION = 2

DEFAULT_PRIORS: dict[str, dict[str, float]] = {
    "RUN_BACKEND": {
        "observability": 1.2,
        "criticality": 2.0,
        "residuals_rms_mm": 0.5,
        "point_density": 0.8,
        "curvature": 1.0,
        "has_flat": 1.5,
        "has_high_curvature": 1.5,
        "candidate_count": -0.2,
        "is_solid_present": -0.5,
        "bias": 1.5,
    },
    "GENERATE_HYPOTHESES": {
        "observability": -2.0,
        "criticality": 2.5,
        "residuals_rms_mm": 1.0,
        "point_density": -0.5,
        "curvature": 0.5,
        "has_flat": 0.5,
        "has_high_curvature": 1.0,
        "candidate_count": -0.8,
        "is_solid_present": -1.0,
        "bias": 2.2,
    },
    "REQUEST_PHOTO": {
        "observability": -3.0,
        "criticality": 3.0,
        "residuals_rms_mm": 1.5,
        "point_density": -1.0,
        "curvature": 1.0,
        "has_flat": 0.2,
        "has_high_curvature": 1.8,
        "candidate_count": -0.5,
        "is_solid_present": -0.8,
        "bias": 2.8,
    },
    "REQUEST_QUEST_VIEW": {
        "observability": -2.8,
        "criticality": 2.8,
        "residuals_rms_mm": 1.2,
        "point_density": -0.8,
        "curvature": 1.2,
        "has_flat": 0.5,
        "has_high_curvature": 1.5,
        "candidate_count": -0.4,
        "is_solid_present": -0.7,
        "bias": 2.5,
    },
    "VALIDATE": {
        "observability": 1.5,
        "criticality": 1.0,
        "residuals_rms_mm": 0.2,
        "point_density": 1.0,
        "curvature": 0.2,
        "has_flat": 0.5,
        "has_high_curvature": 0.5,
        "candidate_count": 1.5,
        "is_solid_present": 2.0,
        "bias": 1.0,
    },
}


class TabularLossPredictor:
    """Offline regularized Ridge predictor with strict train/serve feature parity and model versioning."""

    def __init__(
        self,
        model_weights: dict[str, dict[str, float]] | None = None,
        model_version: str = "cold_start_priors_v2",
        is_trained: bool = False,
        train_record_count: int = 0,
    ) -> None:
        self.weights = (
            model_weights
            if model_weights is not None
            else {k: dict(v) for k, v in DEFAULT_PRIORS.items()}
        )
        self.model_version = model_version
        self.is_trained = is_trained
        self.train_record_count = train_record_count

    @property
    def model_digest(self) -> str:
        payload = json.dumps(
            self.weights, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def extract_features(
        self,
        features: dict[str, Any] | None,
        candidate_count: int | None = None,
        is_solid_present: bool | None = None,
    ) -> dict[str, float]:
        """Single schema-validated feature vector shared between fit() and predict() (F-028)."""
        f = features or {}
        flags = f.get("flags", [])
        if isinstance(flags, (list, set, tuple)):
            has_flat_flag = "FLAT" in flags
            has_high_curv_flag = "HIGH_CURVATURE" in flags
        else:
            has_flat_flag = False
            has_high_curv_flag = False

        cand_cnt = (
            candidate_count
            if candidate_count is not None
            else int(f.get("candidate_count", 0))
        )
        solid_pres = (
            is_solid_present
            if is_solid_present is not None
            else bool(f.get("is_solid_present", False))
        )

        return {
            "observability": float(f.get("observability", 0.5)),
            "criticality": float(f.get("criticality", 0.5)),
            "residuals_rms_mm": float(f.get("residuals_rms_mm", 0.1)),
            "point_density": float(f.get("point_density", 0.5)),
            "curvature": float(f.get("curvature", 0.1)),
            "has_flat": 1.0 if f.get("has_flat") or has_flat_flag else 0.0,
            "has_high_curvature": 1.0
            if f.get("has_high_curvature") or has_high_curv_flag
            else 0.0,
            "candidate_count": float(cand_cnt),
            "is_solid_present": 1.0 if solid_pres else 0.0,
        }

    def predict(self, features: dict[str, Any], action_name: str) -> float:
        """Predict expected loss reduction preserving exact train/serve feature parity (F-028)."""
        w = self.weights.get(action_name)
        if w is None:
            w = self.weights.get("RUN_BACKEND", DEFAULT_PRIORS["RUN_BACKEND"])

        norm_f = self.extract_features(features)
        val = float(w.get("bias", 1.0))
        for feat_name in FEATURE_NAMES:
            val += float(w.get(feat_name, 0.0)) * norm_f.get(feat_name, 0.0)
        return float(np.clip(val, -25.0, 25.0))

    def fit(
        self, records: list[ReconstructionStepRecord], l2_reg: float = 1.0
    ) -> dict[str, Any]:
        """Fit per-action Ridge models with holdout validation metric receipt (F-063)."""
        if not records:
            return {"trained": False, "reason": "NO_RECORDS"}

        action_groups: dict[str, list[ReconstructionStepRecord]] = {}
        for r in records:
            action_groups.setdefault(r.chosen_action, []).append(r)

        fitted_actions: list[str] = []
        holdout_maes: dict[str, float] = {}
        for action_name, group in action_groups.items():
            if len(group) < 3:
                continue

            # Keep entire projects together. Steps of one object are correlated,
            # so a within-project split is not independent generalization evidence.
            project_ids = sorted({r.project_id for r in group})
            holdout_ids = set(project_ids[-max(1, len(project_ids) // 5):]) if len(project_ids) >= 2 else set()
            train_grp = [r for r in group if r.project_id not in holdout_ids]
            val_grp = [r for r in group if r.project_id in holdout_ids]
            if len(train_grp) < 3:
                train_grp, val_grp = group, []

            X_list: list[list[float]] = []
            y_list: list[float] = []
            for rec in train_grp:
                norm_f = self.extract_features(
                    rec.state_features,
                    candidate_count=rec.candidate_count,
                    is_solid_present=bool(rec.metadata.get("is_solid_present", False)),
                )
                X_list.append([1.0] + [norm_f[name] for name in FEATURE_NAMES])
                y_list.append(float(rec.loss_reduction))

            X = np.array(X_list, dtype=np.float64)
            y = np.array(y_list, dtype=np.float64)
            reg_matrix = l2_reg * np.eye(X.shape[1])
            reg_matrix[0, 0] = 0.0

            try:
                w_vec = np.linalg.solve(X.T @ X + reg_matrix, X.T @ y)
                new_w: dict[str, float] = {"bias": float(w_vec[0])}
                for idx, feat_name in enumerate(FEATURE_NAMES):
                    new_w[feat_name] = float(w_vec[idx + 1])
                self.weights[action_name] = new_w
                fitted_actions.append(action_name)
                if val_grp:
                    errs = []
                    for vr in val_grp:
                        vf = self.extract_features(
                            vr.state_features,
                            candidate_count=vr.candidate_count,
                            is_solid_present=bool(
                                vr.metadata.get("is_solid_present", False)
                            ),
                        )
                        pred_y = new_w["bias"] + sum(
                            new_w[fn] * vf[fn] for fn in FEATURE_NAMES
                        )
                        errs.append(
                            abs(
                                float(np.clip(pred_y, -25.0, 25.0))
                                - float(vr.loss_reduction)
                            )
                        )
                    holdout_maes[action_name] = float(np.mean(errs))
            except Exception as exc:
                logger.warning(
                    "Ridge regression fit failed for %s: %s", action_name, exc
                )

        self.is_trained = bool(fitted_actions)
        self.train_record_count = len(records)
        if fitted_actions:
            self.model_version = f"ridge_v2_n{len(records)}_{self.model_digest[:8]}"
        return {
            "trained": self.is_trained,
            "fitted_actions": fitted_actions,
            "holdout_mae": holdout_maes,
            "model_version": self.model_version,
            "model_digest": self.model_digest,
        }

    def save(self, file_path: Path | str) -> None:
        """Serialize predictor weights and provenance manifest to JSON."""
        p = Path(file_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": MODEL_SCHEMA_VERSION,
            "feature_names": FEATURE_NAMES,
            "model_version": self.model_version,
            "model_digest": self.model_digest,
            "is_trained": self.is_trained,
            "train_record_count": self.train_record_count,
            "weights": self.weights,
        }
        fd, temporary = tempfile.mkstemp(prefix=".s2c-predictor-", dir=p.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, p)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @classmethod
    def load(cls, file_path: Path | str) -> TabularLossPredictor:
        """Deserialize predictor verifying schema compatibility and digest."""
        raw = json.loads(Path(file_path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or type(raw.get("schema_version")) is not int or raw["schema_version"] != MODEL_SCHEMA_VERSION:
            raise ValueError("PREDICTOR_SCHEMA_VERSION_UNSUPPORTED")
        if raw.get("feature_names") != FEATURE_NAMES:
            raise ValueError("PREDICTOR_FEATURE_SCHEMA_MISMATCH")
        weights = raw.get("weights")
        if not isinstance(weights, dict) or not weights:
            raise ValueError("PREDICTOR_INVALID_WEIGHTS")
        expected_features = set(FEATURE_NAMES) | {"bias"}
        for action, coefficients in weights.items():
            if not isinstance(action, str) or not action or not isinstance(coefficients, dict) or set(coefficients) != expected_features:
                raise ValueError("PREDICTOR_INVALID_WEIGHTS")
            if any(type(value) not in (int, float) or not math.isfinite(value) for value in coefficients.values()):
                raise ValueError("PREDICTOR_NONFINITE_WEIGHTS")
        model_version = raw.get("model_version")
        trained = raw.get("is_trained")
        count = raw.get("train_record_count")
        if not isinstance(model_version, str) or not model_version or type(trained) is not bool or type(count) is not int or count < 0:
            raise ValueError("PREDICTOR_INVALID_METADATA")
        expected_digest = raw.get("model_digest")
        inst = cls(
            model_weights=weights, model_version=model_version,
            is_trained=trained, train_record_count=count,
        )
        if not isinstance(expected_digest, str) or inst.model_digest != expected_digest:
            raise ValueError("PREDICTOR_DIGEST_MISMATCH")
        return inst
