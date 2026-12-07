"""Unified Release Manifest and Release Channel Policy (S2C-421, S2C-430).

Unifies product_version (1.0.0), engine_version (0.6.0), schema_version (1),
build_sha, channel (alpha/beta/stable), metrology_status, and installer_sha
across About UI, REST API, CLI, MCP Server, and Release Gate.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from collections.abc import Mapping
from typing import Literal, TypedDict

SCHEMA_VERSION = 1
PRODUCT_NAME = "Scan2CAD Studio"
PRODUCT_VERSION = "1.0.0"
ENGINE_VERSION = "0.6.0"

ReleaseChannel = Literal["alpha", "beta", "stable"]
ProductStatus = Literal[
    "SOURCE_PREVIEW_NOT_RELEASED", "BETA_NON_CERTIFIED", "METROLOGY_CERTIFIED"
]


def get_cargo_target_dir(repo_root: Path | None = None) -> Path:
    repo_root = (repo_root or Path(__file__).resolve().parents[1]).resolve()
    target_dir = None if getattr(sys, "frozen", False) else os.environ.get("CARGO_TARGET_DIR")
    target = Path(target_dir) if target_dir else repo_root / "src-tauri" / "target"
    if not target.is_absolute():
        target = repo_root / target
    return target.resolve()


def get_installer_bundle_dir(repo_root: Path | None = None) -> Path:
    return get_cargo_target_dir(repo_root) / "release" / "bundle" / "nsis"
MetrologyStatus = Literal[
    "UNVERIFIED",
    "HASH_LINKED",
    "INDEPENDENT_PHYSICAL_VALIDATION_PASSED",
    "METROLOGY_CERTIFIED",
]
TreeIdentityStatus = Literal[
    "VERIFIED_CLEAN_COMMIT", "SOURCE_REF_UNATTESTED", "UNVERIFIED"
]


class WorkingTreeIdentity(TypedDict):
    clean: bool
    status: TreeIdentityStatus
    working_tree_manifest_sha256: str | None


def get_build_sha(repo_root: Path | None = None) -> str | None:
    """Resolve active build Git commit SHA or fallback."""
    env_sha = os.environ.get("SCAN2CAD_BUILD_SHA")
    if env_sha and re.fullmatch(r"[0-9a-fA-F]{40}", env_sha.strip()):
        return env_sha.strip().lower()
    from .runtime_identity import _build_metadata

    bundled_sha = _build_metadata().get("build_sha")
    if isinstance(bundled_sha, str) and re.fullmatch(r"[0-9a-fA-F]{40}", bundled_sha):
        return bundled_sha.lower()
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[1]
    head_file = repo_root / ".git" / "HEAD"
    if head_file.is_file():
        try:
            content = head_file.read_text(encoding="utf-8").strip()
            if content.startswith("ref: "):
                ref_name = content[5:].strip()
                ref_path = repo_root / ".git" / ref_name
                if ref_path.is_file():
                    resolved = ref_path.read_text(encoding="utf-8").strip()
                    if re.fullmatch(r"[0-9a-fA-F]{40}", resolved):
                        return resolved.lower()
                packed_file = repo_root / ".git" / "packed-refs"
                if packed_file.is_file():
                    for line in packed_file.read_text(encoding="utf-8").splitlines():
                        parts = line.strip().split()
                        if len(parts) == 2 and parts[1] == ref_name:
                            if re.fullmatch(r"[0-9a-fA-F]{40}", parts[0]):
                                return parts[0].lower()
            elif re.fullmatch(r"[0-9a-fA-F]{40}", content):
                return content.lower()
        except OSError:
            pass
    try:
        import subprocess

        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        sha = proc.stdout.strip()
        if re.fullmatch(r"[0-9a-fA-F]{40}", sha):
            return sha.lower()
    except Exception:
        pass
    # Never label an unidentifiable frozen build with an invented commit.
    return None


def get_installer_sha256(repo_root: Path | None = None) -> str | None:
    """Return the digest of the manifest-bound NSIS installer, if present."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[1]
    bundle = get_installer_bundle_dir(repo_root)
    try:
        manifest = json.loads(
            (bundle / "installer-release-manifest.json").read_text(encoding="utf-8")
        )
        entry = manifest["installer"]
        name, size, expected = entry["file"], entry["size_bytes"], entry["sha256"]
        if (
            manifest.get("schema_version") != 1
            or not isinstance(name, str)
            or Path(name).name != name
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size <= 0
            or not isinstance(expected, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected)
        ):
            return None
        installer = bundle / name
        if not installer.is_file() or installer.stat().st_size != size:
            return None
        digest = hashlib.sha256()
        with installer.open("rb") as artifact:
            for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                digest.update(chunk)
        digest_hex = digest.hexdigest()
        return digest_hex if digest_hex == expected else None
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return None


def determine_metrology_status(repo_root: Path | None = None) -> MetrologyStatus:
    """Fail-closed metrology gate check based on independent physical scan reports."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[1]
    try:
        from .release_gate import _verified_independent_acceptance_count

        acc_report_file = repo_root / "reports" / "acceptance_report.json"
        accepted_count = _verified_independent_acceptance_count(
            repo_root, acc_report_file
        )
        if accepted_count >= 15:
            # Independent physical acceptance is not formal/accredited certification.
            return "INDEPENDENT_PHYSICAL_VALIDATION_PASSED"
        elif accepted_count > 0:
            return "HASH_LINKED"
    except Exception:
        pass
    return "UNVERIFIED"


def determine_product_status(
    channel: ReleaseChannel,
    metrology_status: MetrologyStatus,
    repo_root: Path | None = None,
) -> ProductStatus:
    """Determine product status honoring beta vs metrology certification (S2C-430)."""
    if metrology_status == "METROLOGY_CERTIFIED":
        return "METROLOGY_CERTIFIED"
    if channel in ("alpha", "beta"):
        return "BETA_NON_CERTIFIED"
    return "SOURCE_PREVIEW_NOT_RELEASED"


def get_working_tree_identity(repo_root: Path) -> WorkingTreeIdentity:
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain=v1"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        status_lines = [
            line.strip() for line in proc.stdout.splitlines() if line.strip()
        ]
        if not status_lines:
            return {
                "clean": True,
                "status": "VERIFIED_CLEAN_COMMIT",
                "working_tree_manifest_sha256": None,
            }
        h = hashlib.sha256()
        for line in sorted(status_lines):
            h.update(line.encode("utf-8"))
            parts = line.split(maxsplit=1)
            if len(parts) == 2:
                file_path = repo_root / parts[1].strip('"')
                if file_path.is_file():
                    try:
                        h.update(hashlib.sha256(file_path.read_bytes()).digest())
                    except OSError:
                        pass
        return {
            "clean": False,
            "status": "SOURCE_REF_UNATTESTED",
            "working_tree_manifest_sha256": h.hexdigest(),
        }
    except Exception:
        return {
            "clean": False,
            "status": "UNVERIFIED",
            "working_tree_manifest_sha256": None,
        }


def get_release_manifest(
    repo_root: Path | None = None,
    channel_override: ReleaseChannel | None = None,
) -> dict[str, object]:
    """Assemble unified release manifest dictionary (S2C-421)."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[1]
    channel_str = (
        channel_override or os.environ.get("SCAN2CAD_RELEASE_CHANNEL", "beta").lower()
    )
    channel: ReleaseChannel = "beta"
    if channel_str in ("alpha", "beta", "stable"):
        channel = channel_str  # type: ignore

    from .runtime_identity import _build_metadata

    build_metadata = _build_metadata()
    tree_identity: WorkingTreeIdentity
    if build_metadata:
        source_dirty = build_metadata.get("source_dirty")
        tree_identity = {
            "clean": source_dirty is False,
            "status": (
                "VERIFIED_CLEAN_COMMIT"
                if source_dirty is False
                else "SOURCE_REF_UNATTESTED"
                if source_dirty is True
                else "UNVERIFIED"
            ),
            "working_tree_manifest_sha256": build_metadata.get(
                "working_tree_manifest_sha256"
            ),
        }
    else:
        tree_identity = get_working_tree_identity(repo_root)
    build_sha = get_build_sha(repo_root)
    build_identity = build_sha
    if (
        not tree_identity["clean"]
        and tree_identity["working_tree_manifest_sha256"]
        and build_sha
    ):
        build_identity = (
            f"{build_sha}+manifest.{tree_identity['working_tree_manifest_sha256'][:16]}"
        )
    installer_sha = get_installer_sha256(repo_root)
    metrology_status = determine_metrology_status(repo_root)
    product_status = determine_product_status(channel, metrology_status, repo_root)

    return {
        "schema_version": SCHEMA_VERSION,
        "product_name": PRODUCT_NAME,
        "product_version": PRODUCT_VERSION,
        "engine_version": ENGINE_VERSION,
        "build_sha": build_sha,
        "build_identity": build_identity,
        "build_identity_status": tree_identity["status"] if build_sha else "UNVERIFIED",
        "working_tree_manifest_sha256": tree_identity["working_tree_manifest_sha256"],
        "geometry_core_sha256": build_metadata.get("geometry_core_sha256"),
        "adaptive_pipeline_sha256": build_metadata.get("adaptive_pipeline_sha256"),
        "channel": channel,
        "product_status": product_status,
        "metrology_status": metrology_status,
        "installer_sha256": installer_sha,
        "release_channel_policy": {
            "channel": channel,
            "certified": metrology_status == "METROLOGY_CERTIFIED",
            "stable_requires_metrology_certified": True,
            "is_beta_non_certified": product_status == "BETA_NON_CERTIFIED",
        },
    }


def validate_channel_policy(manifest: Mapping[str, object]) -> tuple[bool, str]:
    """Verify release channel policy constraints (S2C-430)."""
    channel = manifest.get("channel", "beta")
    metrology = manifest.get("metrology_status", "UNVERIFIED")
    product_status = manifest.get("product_status")

    if channel == "stable" and metrology != "METROLOGY_CERTIFIED":
        return False, "STABLE_REQUIRES_METROLOGY_CERTIFICATION"
    if metrology != "METROLOGY_CERTIFIED" and product_status == "METROLOGY_CERTIFIED":
        return False, "UNAUTHORIZED_METROLOGY_CLAIM"
    return True, "POLICY_COMPLIANT"


def format_about_summary(manifest: Mapping[str, object]) -> str:
    """Format Czech-localized summary string for About UI."""
    channel_map = {
        "alpha": "Alpha (vývojový náhled)",
        "beta": "Beta (funkční vydání bez certifikace)",
        "stable": "Stabilní (produkční vydání)",
    }
    channel_value = manifest.get("channel", "beta")
    channel_cz = channel_map.get(
        channel_value if isinstance(channel_value, str) else "beta", "Beta"
    )
    metro_cz = (
        "Ověřeno nezávislou metrologií (15 fyzických skenů)"
        if manifest.get("metrology_status") == "METROLOGY_CERTIFIED"
        else "Bez metrologické certifikace (inženýrský náhled)"
    )
    return (
        f"{manifest.get('product_name', PRODUCT_NAME)} v{manifest.get('product_version', PRODUCT_VERSION)} "
        f"(Jádro {manifest.get('engine_version', ENGINE_VERSION)})\n"
        f"Kanál: {channel_cz} [{manifest.get('product_status', 'BETA_NON_CERTIFIED')}]\n"
        f"Metrologický stav: {metro_cz}\n"
        f"Build commit: {str(manifest.get('build_sha', ''))[:12]}"
    )


def redact_sensitive_tokens(text: str) -> str:
    """Redact bearer tokens, session keys and hashes from logs (S2C-420, S2C-431)."""
    # Redact Bearer tokens
    text = re.sub(r"(Bearer\s+)[A-Za-z0-9_\-\.]{16,}", r"\1[redacted]", text)
    # Redact session tokens
    text = re.sub(r"(--token\s+)[A-Za-z0-9_\-\.]{16,}", r"\1[redacted]", text)
    text = re.sub(r"(token=)[A-Za-z0-9_\-\.]{16,}", r"\1[redacted]", text)
    text = re.sub(r'("session_token":\s*")[^"]+(")', r"\1[redacted]\2", text)
    return text
