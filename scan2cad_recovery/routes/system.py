from __future__ import annotations

from fastapi import APIRouter, Depends

from .context import ApiContext


def create_system_router(context: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/api/v1/manifest", dependencies=[Depends(context.auth)])
    @router.get("/manifest")
    def manifest_endpoint():
        from ..release_manifest import get_release_manifest

        return get_release_manifest()

    @router.get("/api/v1/about", dependencies=[Depends(context.auth)])
    @router.get("/about")
    def about_endpoint():
        from ..release_manifest import get_release_manifest, format_about_summary

        manifest = get_release_manifest()
        return {"manifest": manifest, "summary": format_about_summary(manifest)}

    @router.get("/api/v1/version", dependencies=[Depends(context.auth)])
    @router.get("/version")
    def version():
        from ..release_manifest import get_release_manifest

        manifest = get_release_manifest()
        return {
            "name": "scan2cad-recovery",
            "product_name": manifest["product_name"],
            "product_version": manifest["product_version"],
            "engine_version": manifest["engine_version"],
            "version": manifest["engine_version"],
            "schema_version": manifest["schema_version"],
            "build_sha": manifest["build_sha"],
            "channel": manifest["channel"],
            "product_status": manifest["product_status"],
            "metrology_status": manifest["metrology_status"],
            "release_manifest": manifest,
            "runtime": context.runtime_identity,
            "capabilities": {
                "multiscan_registration": True,
                "cad_reconstruction": context.cad_reconstruction_available,
                "smart_reconstruction": context.smart_reconstruction_available,
                "smart_gpu_reconstruction": context.smart_gpu_reconstruction_available,
            },
        }

    @router.get("/api/v1/mcp/status", dependencies=[Depends(context.auth)])
    async def mcp_status():
        from ..mcp_server import mcp

        tools = await mcp.list_tools()
        return {
            "status": "SERVER_TOOLS_AVAILABLE",
            "client_connection": "NOT_CHECKED",
            "mcp_server": "scan2cad",
            "tools_count": len(tools),
            "offline_mode": True,
        }

    return router
