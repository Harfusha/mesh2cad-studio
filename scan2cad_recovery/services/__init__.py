"""Modular application service layer (S2C-424).

Shared bounded context services for REST API, MCP Server, and Desktop GUI:
- ProjectService: project lifecycle, revisions, event sourcing
- ScanService: scan intake, format validation, units, scale
- CadService: candidate building, CAD IR compilation, STEP validation
- MetrologyService: ISO 2768 metrology certificates, CMM comparison, residuals
"""

from __future__ import annotations

from .project_service import ProjectService, ProjectModel, ProjectEventModel
from .scan_service import ScanService, ScanIntakeModel
from .cad_service import CadService, CadCandidateModel
from .metrology_service import MetrologyService, MetrologyReportModel

__all__ = [
    "ProjectService",
    "ProjectModel",
    "ProjectEventModel",
    "ScanService",
    "ScanIntakeModel",
    "CadService",
    "CadCandidateModel",
    "MetrologyService",
    "MetrologyReportModel",
]
