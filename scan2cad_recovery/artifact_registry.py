"""Single source for project artifact paths and storage limits."""

from __future__ import annotations

from dataclasses import dataclass
import re

RAW_SCAN_MAX_BYTES = 128 * 1024 * 1024
STEP_MAX_BYTES = 256 * 1024 * 1024
CAD_MAX_BYTES = 100_000_000
PHOTO_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_BYTES = 10_000_000


@dataclass(frozen=True)
class ArtifactType:
    name: str
    pattern: re.Pattern[str]
    max_bytes: int
    content_type: str
    provenance: str
    backup: bool
    retention: str


ARTIFACT_TYPES = (
    ArtifactType(
        "raw_scan",
        re.compile(r"raw/asset-[a-f0-9]{24}\.(?:ply|obj|stl)\Z"),
        RAW_SCAN_MAX_BYTES,
        "application/octet-stream",
        "user_import",
        True,
        "project_lifetime",
    ),
    ArtifactType(
        "reference_photo",
        re.compile(r"reference_photos/photo-[a-f0-9]{24}\.(?:jpg|jpeg|png|webp)\Z"),
        PHOTO_MAX_BYTES,
        "image/*",
        "user_import",
        True,
        "project_lifetime",
    ),
    # Provisional stereo points are NEVER original scans or certified CAD.
    ArtifactType(
        "quest_review_points",
        re.compile(r"quest/quest-[a-f0-9]{24}/observed_points\.ply\Z"),
        12_000_000,
        "application/octet-stream",
        "stereo_review_only",
        True,
        "immutable_history",
    ),
    ArtifactType(
        "quest_symmetry_review",
        re.compile(r"config/quest-symmetry-(?:asset|cad)-[a-f0-9]{24}-(?:manual|suggested-[0-7])\.json\Z"),
        4096,
        "application/json",
        "user_inspection_settings",
        True,
        "project_lifetime",
    ),
    ArtifactType(
        "registration",
        re.compile(r"registrations/reg-[a-f0-9]{24}\.json\Z"),
        DEFAULT_MAX_BYTES,
        "application/json",
        "derived_from_scans",
        True,
        "project_lifetime",
    ),
    ArtifactType(
        "proposal",
        re.compile(r"proposals/proposal-[a-f0-9]{24}\.json\Z"),
        DEFAULT_MAX_BYTES,
        "application/json",
        "derived_from_scan",
        True,
        "project_lifetime",
    ),
    ArtifactType(
        "design_proposal",
        re.compile(r"design_proposals/dprop-[a-f0-9]{24}\.json\Z"),
        DEFAULT_MAX_BYTES,
        "application/json",
        "derived_from_scan",
        True,
        "project_lifetime",
    ),
    ArtifactType(
        "design_candidate",
        re.compile(
            r"designs/design-[a-f0-9]{24}/(?:guard\.step|guard\.stl|guard\.py|design\.cad\.json|collision_report\.json|design\.lineage\.json)\Z"
        ),
        CAD_MAX_BYTES,
        "application/octet-stream",
        "derived_candidate",
        True,
        "immutable_history",
    ),
    ArtifactType(
        "cad_step",
        re.compile(r"cad/cad-[a-f0-9]{24}/model\.step\Z"),
        STEP_MAX_BYTES,
        "model/step",
        "derived_candidate",
        True,
        "immutable_history",
    ),
    ArtifactType(
        "cad_mesh",
        re.compile(
            r"cad/cad-[a-f0-9]{24}/(?:model\.stl|deviation_heatmap\.ply|review_only_best_effort\.ply)\Z"
        ),
        CAD_MAX_BYTES,
        "application/octet-stream",
        "derived_candidate",
        True,
        "immutable_history",
    ),
    ArtifactType(
        "cad_document",
        re.compile(
            r"cad/cad-[a-f0-9]{24}/(?:model\.cad\.json|model\.mesh\.py|model\.py|validation\.json|lineage\.json|deviation_report\.json|model\.dxf|candidate\.zip|metrology-report\.html)\Z"
        ),
        CAD_MAX_BYTES,
        "application/octet-stream",
        "derived_candidate",
        True,
        "immutable_history",
    ),
)

ALLOWED_RELATIVE_PATH = re.compile(
    "(?:" + "|".join(item.pattern.pattern[:-2] for item in ARTIFACT_TYPES) + ")\\Z"
)


def artifact_type_for_path(relative: str) -> ArtifactType | None:
    for artifact_type in ARTIFACT_TYPES:
        if artifact_type.pattern.fullmatch(relative):
            return artifact_type
    return None


def max_bytes_for_path(relative: str) -> int:
    artifact_type = artifact_type_for_path(relative)
    return artifact_type.max_bytes if artifact_type else DEFAULT_MAX_BYTES
