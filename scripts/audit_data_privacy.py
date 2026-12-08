"""Flag suspicious names, oversized tracked files, and known credential formats."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Literal, TypedDict

ROOT = Path(__file__).resolve().parents[1]

DISALLOWED_PATTERNS = [
    ".env", "id_rsa", ".pem", ".key", "credentials", "secret", "password",
    "windows_install_acceptance.sig", "acceptance_report.sig"
]


class LargeFileFinding(TypedDict):
    path: str
    size_bytes: int


class PrivacyCompliance(TypedDict):
    no_raw_user_scans_in_git: bool
    no_detected_credentials: bool
    gitignore_comprehensive: bool


class PrivacyAuditReport(TypedDict):
    status: Literal["PASS", "FAIL"]
    tracked_files_count: int
    violations: list[str]
    credential_content_findings: list[str]
    missing_gitignore_rules: list[str]
    large_files_detected: list[LargeFileFinding]
    privacy_compliance: PrivacyCompliance


class PrivacyAuditError(TypedDict):
    status: Literal["ERROR"]
    reason: str


def audit_git_tracked_files(
    repo_root: Path,
) -> PrivacyAuditReport | PrivacyAuditError:
    """Inspect all tracked git files for security, data privacy, and size violations."""
    try:
        res = subprocess.run(
            ["git", "ls-files"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        tracked_files = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception as exc:
        return {"status": "ERROR", "reason": f"Git command failed: {exc}"}

    credential_patterns = [
        r"-----BEGIN ([A-Z0-9]+ )?PRIVATE KEY-----",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})\b",
        r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b",
        r"\bsk_live_[A-Za-z0-9]{20,}\b",
    ]
    credential_scan = subprocess.run(
        [
            "git", "grep", "--null", "--files-with-matches", "--extended-regexp",
            *[part for pattern in credential_patterns for part in ("-e", pattern)], "--",
        ],
        cwd=repo_root,
        capture_output=True,
    )
    if credential_scan.returncode not in (0, 1):
        return {"status": "ERROR", "reason": "Git credential-content scan failed."}
    credential_content_findings = [
        path.decode("utf-8", errors="replace")
        for path in credential_scan.stdout.split(b"\0")
        if path
    ]

    violations: list[str] = []
    large_files: list[LargeFileFinding] = []

    for rel_path in tracked_files:
        path = repo_root / rel_path
        filename = path.name.lower()

        # 1. Credential / secret pattern check
        for pattern in DISALLOWED_PATTERNS:
            if pattern in filename and not (rel_path.startswith("tests/") or rel_path.startswith("docs/")):
                violations.append(f"Suspicious credential/secret pattern '{pattern}': {rel_path}")

        # 2. File size check: no tracked raw user scans > 10 MB outside fixtures/
        try:
            if path.is_file() and not rel_path.startswith("fixtures/"):
                size = path.stat().st_size
                if size > 10 * 1024 * 1024:
                    large_files.append({"path": rel_path, "size_bytes": size})
        except OSError:
            pass

    # 3. Check that Git actually ignores representative sensitive paths.
    required_ignores = {
        ".env": ".env",
        "*.log": "privacy-audit-probe.log",
        "reports/": "reports/privacy-audit-probe.bin",
        "dist/": "dist/privacy-audit-probe.bin",
        "target/": "target/privacy-audit-probe.bin",
        "*.s2cbak": "privacy-audit-probe.s2cbak",
    }
    missing_ignores: list[str] = []
    root_gitignore = (repo_root / ".gitignore").resolve()
    for rule, probe_path in required_ignores.items():
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "--verbose", "--", probe_path],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            missing_ignores.append(rule)
            continue
        source_path = result.stdout.split("\t", 1)[0].rsplit(":", 2)[0]
        source = Path(source_path)
        if not source.is_absolute():
            source = repo_root / source
        if source.resolve() != root_gitignore:
            missing_ignores.append(rule)

    passed = (
        len(violations) == 0
        and not credential_content_findings
        and len(large_files) == 0
        and len(missing_ignores) == 0
    )

    report: PrivacyAuditReport = {
        "status": "PASS" if passed else "FAIL",
        "tracked_files_count": len(tracked_files),
        "violations": violations,
        "credential_content_findings": credential_content_findings,
        "missing_gitignore_rules": missing_ignores,
        "large_files_detected": large_files,
        "privacy_compliance": {
            "no_raw_user_scans_in_git": len(large_files) == 0,
            "no_detected_credentials": len(violations) == 0 and not credential_content_findings,
            "gitignore_comprehensive": len(missing_ignores) == 0,
        },
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan2CAD Data Privacy and Backup Audit")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "data_privacy_audit_report.json")
    args = parser.parse_args(argv)

    print("Auditing repository for data privacy, uncommitted scans, and secret protection...")
    report = audit_git_tracked_files(ROOT)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Privacy audit report written to: {args.output}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
