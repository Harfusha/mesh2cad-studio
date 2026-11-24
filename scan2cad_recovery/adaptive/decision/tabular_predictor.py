"""Trainable tabular regression model for Layer 2 Next Best Action expected loss prediction (§6.2, §6.3)."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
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

# Baseline prior weights for cold-start (before telemetry fitting)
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
    """Fast, offline regularized ridge regression predictor for Layer 2 loss reduction."""

    def __init__(self, model_weights: dict[str, dict[str, float]] | None = None) -> None:
        self.weights = model_weights if model_weights is not None else {k: dict(v) for k, v in DEFAULT_PRIORS.items()}

    def extract_features(
        self,
        features: dict[str, float] | None,
        candidate_count: int = 0,
        is_solid_present: bool = False,
    ) -> dict[str, float]:
        """Normalize and assemble feature dictionary."""
        f = features or {}
        flags = f.get("flags", [])
        if isinstance(flags, (list, set)):
            has_flat_flag = "FLAT" in flags
            has_high_curv_flag = "HIGH_CURVATURE" in flags
        else:
            has_flat_flag = False
            has_high_curv_flag = False

        return {
            "observability": float(f.get("observability", 0.5)),
            "criticality": float(f.get("criticality", 0.5)),
            "residuals_rms_mm": float(f.get("residuals_rms_mm", 0.1)),
            "point_density": float(f.get("point_density", 0.5)),
            "curvature": float(f.get("curvature", 0.1)),
            "has_flat": 1.0 if f.get("has_flat") or has_flat_flag else 0.0,
            "has_high_curvature": 1.0 if f.get("has_high_curvature") or has_high_curv_flag else 0.0,
            "candidate_count": float(candidate_count),
            "is_solid_present": 1.0 if is_solid_present else 0.0,
        }

    def predict(self, features: dict[str, float], action_name: str) -> float:
        """Predict expected loss reduction E[Delta loss] >= 0.0."""
        # Find matching action weights
        w = self.weights.get(action_name)
        if w is None:
            # Fallback to general RUN_BACKEND
            w = self.weights.get("RUN_BACKEND", DEFAULT_PRIORS["RUN_BACKEND"])

        norm_f = self.extract_features(features)
        val = w.get("bias", 1.0)
        for feat_name in FEATURE_NAMES:
            val += w.get(feat_name, 0.0) * norm_f.get(feat_name, 0.0)

        # Non-negative bounded prediction
        return float(np.clip(val, 0.0, 25.0))

    def fit(self, records: list[ReconstructionStepRecord], l2_reg: float = 1.0) -> None:
        """Fit model weights per action using Ridge Regression over telemetry records."""
        if not records:
            return

        # Group records by action
        action_groups: dict[str, list[ReconstructionStepRecord]] = {}
        for r in records:
            action_groups.setdefault(r.chosen_action, []).append(r)

        for action_name, group in action_groups.items():
            if len(group) < 3:
                continue

            X_list: list[list[float]] = []
            y_list: list[float] = []

            for rec in group:
                norm_f = self.extract_features(
                    rec.state_features,
                    candidate_count=rec.candidate_count,
                    is_solid_present=rec.metadata.get("is_solid_present", False),
                )
                row = [1.0] + [norm_f[name] for name in FEATURE_NAMES]
                X_list.append(row)
                y_list.append(rec.loss_reduction)

            X = np.array(X_list, dtype=np.float64)
            y = np.array(y_list, dtype=np.float64)

            # Ridge regression: w = (X^T X + lambda I)^(-1) X^T y
            n_features = X.shape[1]
            reg_matrix = l2_reg * np.eye(n_features)
            reg_matrix[0, 0] = 0.0  # Do not regularize bias

            try:
                w_vec = np.linalg.solve(X.T @ X + reg_matrix, X.T @ y)
                new_w: dict[str, float] = {"bias": float(w_vec[0])}
                for idx, feat_name in enumerate(FEATURE_NAMES):
                    new_w[feat_name] = float(w_vec[idx + 1])
                self.weights[action_name] = new_w
            except Exception as e:
                logger.warning("Ridge regression fit failed for %s: %s", action_name, e)

    def save(self, file_path: Path | str) -> None:
        """Serialize predictor weights to JSON."""
        p = Path(file_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.weights, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, file_path: Path | str) -> TabularLossPredictor:
        """Deserialize predictor weights from JSON."""
        data = json.loads(Path(file_path).read_text(encoding="utf-8"))
        return cls(model_weights=data)
