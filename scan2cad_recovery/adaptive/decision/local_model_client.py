"""Local, self-hosted model runtime client routed exclusively via ModelRegistry & NetworkPolicy (F-058)."""

from __future__ import annotations

import json
import logging
from typing import Any
import numpy as np

from ...model_manager import ModelRegistry
from ...network_policy import NetworkPolicyViolation, assert_local_url

logger = logging.getLogger(__name__)

_MAX_RESPONSE_BYTES = 1_000_000  # 1 MB response cap (F-058)
_OLLAMA_DEFAULT_HOST = "http://127.0.0.1:11434"


def check_ollama_available(
    timeout_s: float = 0.5, host: str = _OLLAMA_DEFAULT_HOST
) -> bool:
    """Verify local Ollama loopback connectivity via ModelRegistry + network_policy."""
    try:
        assert_local_url(host, allow_lan=False)
        reg = ModelRegistry()
        probe = reg.probe_ollama(host=host, timeout=timeout_s)
        return bool(probe.get("online"))
    except NetworkPolicyViolation:
        raise
    except Exception:
        return False


def query_local_vision(
    image_bgr: np.ndarray,
    prompt: str,
    model: str = "qwen3-vl:4b",
    timeout_s: float = 3.0,
) -> dict[str, Any] | None:
    """Query an explicitly registered local Ollama vision model via ModelRegistry with metadata receipt."""
    try:
        assert_local_url(_OLLAMA_DEFAULT_HOST, allow_lan=False)
        import cv2

        h, w = image_bgr.shape[:2]
        max_dim = max(h, w)
        if max_dim > 512:
            scale = 512.0 / max_dim
            proc_img = cv2.resize(image_bgr, (int(w * scale), int(h * scale)))
        else:
            proc_img = image_bgr
        ok, buf = cv2.imencode(".jpg", proc_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return None

        reg = ModelRegistry()
        res = reg.query_vision_with_metadata(
            image=buf.tobytes(),
            prompt=prompt,
            model_id=model,
            timeout=timeout_s,
            num_predict=128,
        )
        raw_text = str(res.get("response", ""))
        if not raw_text or len(raw_text.encode("utf-8")) > _MAX_RESPONSE_BYTES:
            return None
        parsed = json.loads(raw_text.strip())
        if not isinstance(parsed, dict):
            return None
        parsed["_model_receipt"] = {
            "provider": res.get("provider"),
            "model_id": res.get("model_id"),
            "model_digest": res.get("model_digest"),
        }
        return parsed
    except NetworkPolicyViolation:
        raise
    except Exception as exc:
        logger.debug("Local vision query via ModelRegistry failed cleanly: %s", exc)
        return None


def query_local_reasoning(
    prompt: str,
    model: str = "qwen2.5-coder:3b-instruct-q4_K_M",
    timeout_s: float = 2.0,
) -> dict[str, Any] | None:
    """Query local text/reasoning model strictly via ModelRegistry (fails closed on mismatch/offline)."""
    try:
        assert_local_url(_OLLAMA_DEFAULT_HOST, allow_lan=False)
        reg = ModelRegistry()
        res = reg.query_llm_with_metadata(
            prompt=prompt,
            model_id=model,
            timeout=timeout_s,
            num_predict=128,
            allow_fallback=False,
        )
        raw_text = str(res.get("response", ""))
        if not raw_text or len(raw_text.encode("utf-8")) > _MAX_RESPONSE_BYTES:
            return None
        parsed = json.loads(raw_text.strip())
        if not isinstance(parsed, dict):
            return None
        parsed["_model_receipt"] = {
            "provider": res.get("provider"),
            "model_id": res.get("model_id"),
            "model_digest": res.get("model_digest"),
        }
        return parsed
    except NetworkPolicyViolation:
        raise
    except Exception as exc:
        logger.debug("Local reasoning query via ModelRegistry failed cleanly: %s", exc)
        return None
