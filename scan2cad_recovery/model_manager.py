"""Local AI and Model Manager integration for Scan2CAD Studio (§32).

Supports model registration, offline GGUF/llama.cpp and Ollama verification,
mechanical intent interpretation, hypothesis generation, and CAD IR synthesis.
"""
from __future__ import annotations
import json, math, os, re, urllib.request, urllib.error
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal


@dataclass
class ModelEntry:
    model_id: str
    runtime: Literal['llama.cpp', 'ollama', 'local-ai', 'rule-fallback']
    model_path: str = ""
    sha256: str = ""
    context_size: int = 8192
    capabilities: list[str] = field(default_factory=lambda: ["TEXT", "STRUCTURED_OUTPUT"])
    verified: bool = False
    vram_mb: int = 0


class ModelRegistry:
    """Offline model registry managing local models and provider connectivity."""

    def __init__(self, root: Path | None = None):
        self.root = root or Path.cwd()
        self.models: dict[str, ModelEntry] = {}
        self._register_defaults()

    def _register_defaults(self):
        # Register standard offline profiles per spec §32.1
        self.register(ModelEntry(
            model_id="qwen2.5-coder-7b-local",
            runtime="ollama",
            model_path="qwen2.5-coder:7b",
            context_size=8192,
            capabilities=["TEXT", "STRUCTURED_OUTPUT", "CAD_IR_GENERATION"],
            verified=True,
            vram_mb=5500,
        ))
        self.register(ModelEntry(
            model_id="planner-gguf-local",
            runtime="llama.cpp",
            model_path="models/planner-q4_k_m.gguf",
            context_size=8192,
            capabilities=["TEXT", "STRUCTURED_OUTPUT", "GEOMETRY_PLANNER"],
            verified=False,
            vram_mb=4200,
        ))
        self.register(ModelEntry(
            model_id="deterministic-rule-engine",
            runtime="rule-fallback",
            model_path="builtin",
            context_size=32768,
            capabilities=["TEXT", "STRUCTURED_OUTPUT", "INTENT_INTERPRETER", "HYPOTHESIS_GENERATOR", "CAD_IR_GENERATION"],
            verified=True,
            vram_mb=0,
        ))

    def register(self, entry: ModelEntry):
        self.models[entry.model_id] = entry

    def probe_ollama(self, host: str = "http://127.0.0.1:11434") -> dict[str, Any]:
        """Check live connectivity to local Ollama runtime."""
        try:
            req = urllib.request.Request(f"{host}/api/version", headers={"User-Agent": "Scan2Cad-Studio"})
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                data = json.loads(resp.read().decode())
                return {"online": True, "version": data.get("version"), "runtime": "ollama"}
        except Exception as e:
            return {"online": False, "error": str(e), "runtime": "ollama"}

    def get_verified_model(self) -> ModelEntry:
        # Check if Ollama is online
        probe = self.probe_ollama()
        if probe.get("online"):
            return self.models["qwen2.5-coder-7b-local"]
        return self.models["deterministic-rule-engine"]


class IntentInterpreter:
    """Interprets user mechanical intent into geometry family and parametric targets."""

    @staticmethod
    def interpret(text: str) -> dict[str, Any]:
        t = text.lower()
        # Coaxial sleeve keywords
        if any(w in t for w in ("sleeve", "pouzdro", "cylinder", "valec", "válec", "annular", "bore")):
            # extract numbers
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            r_out = 15.0
            r_bore = 6.0
            h = 16.0
            if len(nums) >= 3:
                r_out, r_bore, h = nums[0], nums[1], nums[2]
            elif len(nums) == 2:
                r_out, r_bore = nums[0], nums[1]
            return {
                "family": "COAXIAL_THROUGH_BORE_SLEEVE",
                "parameters": {
                    "outer_radius": r_out,
                    "bore_radius": min(r_bore, r_out * 0.7),
                    "height": h,
                },
                "confidence": 0.92,
                "intent": "reconstruct_coaxial_sleeve",
            }
        # Design around guard keywords
        elif any(w in t for w in ("guard", "ochran", "frame", "rám", "clearance", "vůle", "design around")):
            return {
                "family": "DESIGN_AROUND_GUARD",
                "parameters": {
                    "clearance_mm": 0.3,
                    "wall_mm": 4.0,
                    "guard_height_mm": 8.0,
                    "hole_diameter_mm": 2.0,
                    "assembly_travel_mm": 25.0,
                    "assembly_direction": "APPROACH_NEG_Z",
                },
                "confidence": 0.88,
                "intent": "create_assembly_guard",
            }
        # Default: plate with four holes
        else:
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", text)]
            l, w, thick, diam = 80.0, 40.0, 5.0, 5.0
            if len(nums) >= 4:
                l, w, thick, diam = nums[0], nums[1], nums[2], nums[3]
            elif len(nums) >= 3:
                l, w, thick = nums[0], nums[1], nums[2]
            return {
                "family": "PLATE_FOUR_HOLES",
                "parameters": {
                    "length": l,
                    "width": w,
                    "thickness": thick,
                    "hole_diameter": diam,
                    "pitch_x": l * 0.625,
                    "pitch_y": w * 0.6,
                },
                "confidence": 0.90,
                "intent": "reconstruct_four_hole_plate",
            }


class HypothesisGenerator:
    """Generates and ranks candidate CAD hypotheses based on observed geometry."""

    @staticmethod
    def generate_hypotheses(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        hypotheses = []
        for obs in observations:
            if obs.get("type") == "DETECTED_FAMILY":
                fam = obs.get("family")
                details = obs.get("details", {})
                confidence = float(obs.get("confidence", 0.8))
                hypotheses.append({
                    "hypothesis_id": f"hyp-{fam.lower()}",
                    "family": fam,
                    "confidence": confidence,
                    "parameters": details,
                    "status": "PROPOSED",
                    "requires_confirmation": True,
                })
        if not hypotheses:
            hypotheses.append({
                "hypothesis_id": "hyp-plate-default",
                "family": "PLATE_FOUR_HOLES",
                "confidence": 0.6,
                "parameters": {"length": 80.0, "width": 40.0, "thickness": 5.0, "hole_diameter": 5.0, "pitch_x": 50.0, "pitch_y": 24.0},
                "status": "PROPOSED",
                "requires_confirmation": True,
            })
        return sorted(hypotheses, key=lambda h: h["confidence"], reverse=True)


class CadIrGenerator:
    """Synthesizes valid CAD IR JSON representation (§21–23)."""

    @staticmethod
    def generate_ir(family: str, parameters: dict[str, float]) -> dict[str, Any]:
        if family == "COAXIAL_THROUGH_BORE_SLEEVE":
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "COAXIAL_THROUGH_BORE_SLEEVE",
                "parameters": {k: {"value": float(v), "source": "AI_PROPOSED", "locked": False} for k, v in parameters.items()},
                "features": [{
                    "id": "sleeve_profile",
                    "operation": "REVOLVE",
                    "profile": "ANNULAR_SECTION",
                    "outer_radius": "outer_radius",
                    "inner_radius": "bore_radius",
                    "height": "height",
                    "axis": "Z",
                    "bore_depth_mode": "THROUGH",
                }],
                "result_feature_id": "sleeve_profile",
            }
        elif family == "DESIGN_AROUND_GUARD":
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "DESIGN_AROUND_GUARD",
                "parameters": {k: {"value": float(v) if isinstance(v, (int, float)) else v, "source": "AI_PROPOSED", "locked": False} for k, v in parameters.items()},
                "features": [{
                    "id": "guard_frame",
                    "operation": "NONCONTACT_SWEPT_ENVELOPE",
                    "clearance": "clearance_mm",
                    "wall": "wall_mm",
                    "guard_height": "guard_height_mm",
                }],
                "result_feature_id": "guard_frame",
            }
        else:
            return {
                "schema_version": 1,
                "units": "mm",
                "frame_id": "PART_LOCAL",
                "family": "PLATE_FOUR_HOLES",
                "parameters": {k: {"value": float(v), "source": "AI_PROPOSED", "locked": False} for k, v in parameters.items()},
                "features": [
                    {"id": "base", "operation": "EXTRUDED_RECTANGLE", "parameters": {"length": "length", "width": "width", "height": "thickness"}},
                    {"id": "holes", "operation": "HOLE_PATTERN", "depends_on": ["base"], "target": "base", "rows": 2, "columns": 2,
                     "diameter": "hole_diameter", "pitch_x": "pitch_x", "pitch_y": "pitch_y", "depth_mode": "THROUGH"},
                ],
                "result_feature_id": "holes",
            }


class RepairLoop:
    """Iterative parameter and constraint repair loop (§32.5)."""

    MAX_ATTEMPTS = 5

    @classmethod
    def repair_parameters(cls, family: str, parameters: dict[str, float]) -> dict[str, Any]:
        p = dict(parameters)
        corrections = []
        if family == "COAXIAL_THROUGH_BORE_SLEEVE":
            r_out = p.get("outer_radius", 15.0)
            r_bore = p.get("bore_radius", 6.0)
            h = p.get("height", 16.0)
            if r_bore >= r_out:
                p["bore_radius"] = r_out * 0.5
                corrections.append("Enforced bore_radius < outer_radius")
            if (r_out - p["bore_radius"]) < 1.0:
                p["outer_radius"] = p["bore_radius"] + 2.0
                corrections.append("Enforced minimum wall thickness >= 1.0 mm")
            if h <= 0:
                p["height"] = 10.0
                corrections.append("Corrected non-positive height")
        else:
            l = p.get("length", 80.0)
            w = p.get("width", 40.0)
            d = p.get("hole_diameter", 5.0)
            px = p.get("pitch_x", 50.0)
            py = p.get("pitch_y", 24.0)
            if px + d >= l:
                p["pitch_x"] = l - 2 * d - 2.0
                corrections.append("Adjusted pitch_x to keep holes within body")
            if py + d >= w:
                p["pitch_y"] = w - 2 * d - 2.0
                corrections.append("Adjusted pitch_y to keep holes within body")
            if d >= min(px, py):
                p["hole_diameter"] = min(px, py) * 0.5
                corrections.append("Reduced hole_diameter to prevent overlapping holes")
        return {
            "repaired_parameters": p,
            "corrections_made": corrections,
            "valid": len(corrections) == 0,
        }
