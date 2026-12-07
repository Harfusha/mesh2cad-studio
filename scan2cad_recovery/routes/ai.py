from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .context import ApiContext


def create_ai_router(context: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/ai/models", dependencies=[Depends(context.auth)])
    def ai_models() -> dict[str, Any]:
        from ..model_manager import ModelRegistry, VramBudget

        reg = ModelRegistry()
        budget = VramBudget.query_hardware()
        models_list = [
            {
                "model_id": model.model_id,
                "runtime": model.runtime,
                "model_path": model.model_path,
                "capabilities": model.capabilities,
                "verified": model.verified,
                "vram_mb": model.vram_mb,
            }
            for model in reg.models.values()
        ]
        active = reg.get_verified_model()
        probe = reg.probe_ollama()
        return {
            "models": models_list,
            "active_model": active.model_id,
            "ollama_probe": probe,
            "vram_budget": {
                "device_name": budget.device_name,
                "total_vram_mb": budget.total_vram_mb,
                "gui_reserve_mb": budget.gui_reserve_mb,
                "usable_budget_mb": budget.usable_budget_mb,
            },
        }

    return router
