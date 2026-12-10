from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, TypedDict, cast

import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute, WebSocketRoute

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[1]


class HttpRouteContract(TypedDict):
    path: str
    methods: list[str]
    name: str


class ApiRouteContract(TypedDict):
    http_routes: list[HttpRouteContract]
    websocket_paths: list[str]


class _RouterWithRoutes(Protocol):
    routes: Sequence[BaseRoute]


class _IncludeContext(Protocol):
    prefix: str


class _IncludedRouter(Protocol):
    original_router: _RouterWithRoutes
    include_context: _IncludeContext


def test_create_app_preserves_public_route_contract(tmp_path: Path) -> None:
    from scan2cad_recovery.api import create_app

    app = create_app(tmp_path / "data", "route-contract-token-0123456789abcdef")
    http_routes, websocket_routes = _flatten_routes(app.routes)
    actual: ApiRouteContract = {
        "http_routes": sorted(
            [
                {
                    "path": path,
                    "methods": sorted(set(route.methods or ()) - {"HEAD", "OPTIONS"}),
                    "name": route.name,
                }
                for path, route in http_routes
            ],
            key=lambda item: (item["path"], item["methods"], item["name"]),
        ),
        "websocket_paths": sorted(websocket_routes),
    }
    expected = cast(
        ApiRouteContract,
        json.loads(
            (ROOT / "tests" / "fixtures" / "api_route_contract.json").read_text(
                encoding="utf-8"
            )
        ),
    )

    route_tuples = [
        (route["path"], tuple(route["methods"]), route["name"])
        for route in actual["http_routes"]
    ]
    assert len(route_tuples) == len(set(route_tuples)), "duplicate HTTP route contract entries"
    path_methods = [(route["path"], tuple(route["methods"])) for route in actual["http_routes"]]
    assert len(path_methods) == len(set(path_methods)), "duplicate HTTP path/method registrations"
    assert actual == expected
    project_routes = [route for path, route in http_routes if path.startswith("/api/v1/projects")]
    assert project_routes
    assert all(_has_auth_dependency(route.dependant) for route in project_routes)
    photo_routes = [route for path, route in http_routes if "/reference-photos" in path]
    assert photo_routes
    assert all(route.endpoint.__module__ == "scan2cad_recovery.routes.photos" for route in photo_routes)
    assert _route_by_name(http_routes, "ai_models").endpoint.__module__ == "scan2cad_recovery.routes.ai"
    assert _route_by_name(http_routes, "mcp_status").endpoint.__module__ == "scan2cad_recovery.routes.system"
    assert _route_by_name(http_routes, "events").endpoint.__module__ == "scan2cad_recovery.routes.events"
    assert _route_by_name(http_routes, "stream_project_events").endpoint.__module__ == "scan2cad_recovery.routes.events"
    assert _route_by_name(http_routes, "list_workflows").endpoint.__module__ == "scan2cad_recovery.routes.workflows"
    assert _route_by_name(http_routes, "create_workflow").endpoint.__module__ == "scan2cad_recovery.routes.workflows"


def _flatten_routes(
    routes: Sequence[BaseRoute], prefix: str = ""
) -> tuple[list[tuple[str, APIRoute]], list[str]]:
    http_routes: list[tuple[str, APIRoute]] = []
    websocket_routes: list[str] = []
    for route in routes:
        if isinstance(route, APIRoute):
            http_routes.append((prefix + route.path, route))
        elif isinstance(route, WebSocketRoute):
            websocket_routes.append(prefix + route.path)
        elif hasattr(route, "original_router"):
            included_router = cast(_IncludedRouter, route)
            nested_prefix = prefix + included_router.include_context.prefix
            nested_http, nested_websockets = _flatten_routes(
                included_router.original_router.routes, nested_prefix
            )
            http_routes.extend(nested_http)
            websocket_routes.extend(nested_websockets)
    return http_routes, websocket_routes


def _has_auth_dependency(dependant: Dependant) -> bool:
    if getattr(getattr(dependant, "call", None), "__name__", None) == "auth":
        return True
    return any(_has_auth_dependency(child) for child in dependant.dependencies)


def _route_by_name(http_routes: list[tuple[str, APIRoute]], name: str) -> APIRoute:
    matches = [route for _, route in http_routes if route.name == name]
    assert len(matches) == 1, f"expected one route named {name}, found {len(matches)}"
    return matches[0]
