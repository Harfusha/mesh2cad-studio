"""Local, self-hosted Ollama / VLM client for Layer 5 decision making (§6 A-23)."""
from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from typing import Any
import cv2
import numpy as np

logger = logging.getLogger(__name__)

OLLAMA_ENDPOINT = "http://127.0.0.1:11434/api/generate"
OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"


def check_ollama_available(timeout_s: float = 0.5) -> bool:
    """Check if local Ollama daemon is reachable on loopback without blocking."""
    try:
        req = urllib.request.Request(OLLAMA_TAGS, headers={"User-Agent": "Scan2Cad/1.0"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status == 200
    except Exception:
        return False


def query_local_vision(
    image_bgr: np.ndarray,
    prompt: str,
    model: str = "qwen3-vl:4b",
    timeout_s: float = 3.0,
) -> dict[str, Any] | None:
    """Send image and prompt to local vision model (e.g. qwen3-vl:4b) via Ollama loopback."""
    try:
        # Downscale image to max 512x512 for fast local inference
        h, w = image_bgr.shape[:2]
        max_dim = max(h, w)
        if max_dim > 512:
            scale = 512.0 / max_dim
            proc_img = cv2.resize(image_bgr, (int(w * scale), int(h * scale)))
        else:
            proc_img = image_bgr

        _, buf = cv2.imencode(".jpg", proc_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        img_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

        payload = {
            "model": model,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1, "num_predict": 128},
        }

        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            OLLAMA_ENDPOINT,
            data=data_bytes,
            headers={"Content-Type": "application/json", "User-Agent": "Scan2Cad/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                response_text = body.get("response", "").strip()
                return json.loads(response_text)
    except Exception as e:
        logger.debug("Local vision query failed (falling back to offline rules): %s", e)
    return None


def query_local_reasoning(
    prompt: str,
    model: str = "qwen2.5-coder:3b-instruct-q4_K_M",
    timeout_s: float = 2.0,
) -> dict[str, Any] | None:
    """Send structured prompt to fast local text model via Ollama loopback."""
    try:
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1, "num_predict": 128},
        }
        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            OLLAMA_ENDPOINT,
            data=data_bytes,
            headers={"Content-Type": "application/json", "User-Agent": "Scan2Cad/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                response_text = body.get("response", "").strip()
                return json.loads(response_text)
    except Exception as e:
        logger.debug("Local reasoning query failed (falling back to offline rules): %s", e)
    return None
