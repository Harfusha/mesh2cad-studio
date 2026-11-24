from __future__ import annotations

from dataclasses import dataclass
from threading import Thread
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from ..services.project_service import ProjectService
    from ..store import Store


@dataclass(frozen=True)
class ApiContext:
    """Explicit dependencies shared by route factories."""

    store: Store
    project_service: ProjectService
    auth: Callable[..., None]
    reconstruction_threads: dict[str, Thread]
    runtime_identity: dict[str, Any]
    cad_reconstruction_available: bool
    smart_reconstruction_available: bool
    smart_gpu_reconstruction_available: bool
