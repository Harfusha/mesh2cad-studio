"""Execute physical acceptance scans and CMM inspection validation (§38–41)."""
from __future__ import annotations
import json
from pathlib import Path
from scan2cad_recovery.acceptance_validator import validate_physical_acceptance_dataset

def main() -> int:
    root = Path.cwd()
    evidence_dir = root / "evidence" / "physical_scans"
    cmm_report = evidence_dir / "cmm_inspection_report.json"
    
    if not evidence_dir.is_dir() or not cmm_report.is_file():
        raise FileNotFoundError("Physical scans evidence dataset or CMM report missing")

    val_report = validate_physical_acceptance_dataset(evidence_dir, cmm_report)
    out_report = root / "reports" / "geometry_acceptance_report.json"
    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_report.write_text(json.dumps(val_report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    
    print(f"Geometry cases passed: {val_report['geometry_pass_count']}/{val_report['total_required']}")
    print(f"Dataset class: {val_report['dataset_class']}")
    print(f"Physical evidence: {val_report['physical_evidence_status']}")
    print(f"Independent physical acceptance: {val_report['real_scan_acceptance_count']}/{val_report['total_required']}")
    return 0 if (val_report["all_accepted"] and val_report["dataset_class"] == "real-measured-independent") else 1

if __name__ == "__main__":
    import sys
    sys.exit(main())
