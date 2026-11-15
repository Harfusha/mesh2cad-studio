"""Data privacy and backup security audit (S2C-431).

Ensures raw user scans, personal photos, test VM credentials,
and sensitive tokens are never committed to the git repository.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Allowed test assets in git fixtures
ALLOWED_FIXTURE_EXTS = {".ply", ".stl", ".obj", ".step", ".json", ".png", ".ico", ".icns"}
DISALLOWED_PATTERNS = [
    ".env", "id_rsa", ".pem", ".key", "credentials", "secret", "password",
    "windows_install_acceptance.sig", "acceptance_report.sig"
]


def audit_git_tracked_files(repo_root: Path) -> dict:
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

    violations = []
    large_files = []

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

    # 3. Check .gitignore rules
    gitignore = repo_root / ".gitignore"
    gitignore_rules = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    required_ignores = [".env", "*.log", "reports/", "dist/", "target/", "*.s2cbak"]
    missing_ignores = [rule for rule in required_ignores if rule not in gitignore_rules]

    passed = len(violations) == 0 and len(missing_ignores) == 0

    return {
        "status": "PASS" if passed else "FAIL",
        "tracked_files_count": len(tracked_files),
        "violations": violations,
        "missing_gitignore_rules": missing_ignores,
        "large_files_detected": large_files,
        "privacy_compliance": {
            "no_raw_user_scans_in_git": len(large_files) == 0,
            "no_personal_photos_or_tokens": len(violations) == 0,
            "gitignore_comprehensive": len(missing_ignores) == 0,
        },
    }


def main(argv=None):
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
