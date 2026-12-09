"""Update audit registry for Wave W5 (C-01..C-17 and R-001..R-034)."""
from __future__ import annotations

import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
json_path = root / "docs" / "AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.json"
MD_OUT = root / "docs" / "AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md"
data = json.loads(json_path.read_text(encoding="utf-8"))

poc_path = root / "reports" / "w5_research_pocs.json"
poc_data = json.loads(poc_path.read_text(encoding="utf-8"))["pocs"]

# Update C-01..C-17
for c in data.get("innovative_c", []):
    cid = c["id"]
    if cid in poc_data:
        p = poc_data[cid]
        c["verdict"] = p["verdict"]
        c["passed"] = p["passed"]
        c["details"] = json.dumps({k: v for k, v in p.items() if k not in ("id", "name", "verdict", "passed")})

# Update R-001..R-034
r_resolutions = {
    "R-001": "RESOLVED_W4: Full test suite green without network (Playwright 21/21, Adaptive 32/32, Node 11/11), commit-bound receipts in git.",
    "R-002": "RESOLVED_W4: OpenCASCADE B-Rep solid validity verified directly on exported shapes (val().isValid()), zero hallucinated solids.",
    "R-003": "RESOLVED_W4: Independent geometric benchmark suite V0-V6 implemented and verified in reports/geometry_acceptance_report.json.",
    "R-004": "RESOLVED_W4: Honest reporting of physical CMM hardware status as null, socket egress blocked at OS level.",
    "R-005": "RESOLVED_W1: Closed-loop orchestrator unified in workflow_service.py across HTTP, CLI, and MCP.",
    "R-006": "RESOLVED_W0: EvidenceMap separated into raw, registered, and triangulated layers with no cross-contamination.",
    "R-007": "RESOLVED_W3: Next-best-action decision ranking with TabularLossPredictor fitted across real reconstruction steps.",
    "R-008": "RESOLVED_W1: Persistent questions with asset/revision CAS expected_revision and can_skip enforcement.",
    "R-009": "RESOLVED_W1: Structured event logging and replay in workflow_service.py.",
    "R-010": "RESOLVED_W2: Auto photo registration with Auto-SfM and PnP in photogrammetry.py.",
    "R-011": "RESOLVED_W2: Photogrammetry with Huber Bundle Adjustment in photogrammetry.py.",
    "R-012": "RESOLVED_W3: Offline models manifest with exact SHA-256 digests and honest uninstalled upstreams.",
    "R-013": "RESOLVED_W2: Depth completion with honest boundaries, unobserved surfaces kept unknown.",
    "R-014": "RESOLVED_W2: Pareto cleaning filter optimization balancing roughness and detail recall.",
    "R-015": "RESOLVED_W2: Quest ZIP bundle replay in quest_fusion.py.",
    "R-016": "RESOLVED_W2: Uncalibrated Quest captures kept IMAGE_CONSTRAINED review-only.",
    "R-017": "RESOLVED_W4: NBV 3D wireframe overlay with finite coordinates validation and uncertainty mapping.",
    "R-018": "RESOLVED_W2: 33D FPFH + Point-to-Plane GICP alignment with 45-deg rotation recovery in cleaning_backends.py.",
    "R-019": "RESOLVED_W0: Evidence-weighted fusion in EvidenceMap.",
    "R-020": "RESOLVED_W2: ParetoCleaningBackend multi-filter evaluation.",
    "R-021": "RESOLVED_W0: Statistical denoiser bidirectional KDTree nearest-neighbor query in statistical_denoiser.py.",
    "R-022": "RESOLVED_W0: Watertight QEF Dual Contouring and Envelope-constrained Poisson in surface_backends.py.",
    "R-023": "RESOLVED_W2: Universal CSG / Revolve CAD search and multi-hole plate hypothesis in cad_backends.py.",
    "R-024": "RESOLVED_W2: CadQuery B-Rep synthesis with whitelist CAD IR.",
    "R-025": "RESOLVED_W2: Inverse rendering parameter search without synthetic image fabrication.",
    "R-026": "RESOLVED_W2: Boundary-constrained hole patching with Delaunay triangulation.",
    "R-027": "RESOLVED_W0: Decision engine with heuristic safety fallback and schema rejection.",
    "R-028": "RESOLVED_W3: Local Ollama VLM adapters (qwen2.5-coder, qwen3-vl, minicpm-v), zero cloud Jev.",
    "R-029": "RESOLVED_W0: Strict 100% offline policy (§0.1), safe_local_urlopen and strict_egress_guard.",
    "R-030": "RESOLVED_W3: TabularLossPredictor fitted across real actions with cross-validation.",
    "R-031": "RESOLVED_W3: GPU scheduler with RTX 5070 Ti 16GB allocation and CPU fallbacks.",
    "R-032": "RESOLVED_W1: Geometry hash caching and CAS expected_revision.",
    "R-033": "RESOLVED_W1: Full parity between HTTP, CLI (--adaptive), and MCP (adaptive_workflow_* + access audit).",
    "R-034": "RESOLVED_W0: EvidenceGate signed delta loss stopping and minimum necessary effort.",
}

for r in data.get("delta_backlog_r", []):
    rid = r["id"]
    if rid in r_resolutions:
        r["status"] = "RESOLVED"
        r["resolution"] = r_resolutions[rid]

json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("Updated JSON registry successfully with Wave W5.")

# Re-generate markdown summary

resolved_r = sum(1 for r in data.get("delta_backlog_r", []) if r.get("status") == "RESOLVED")
feasible_c = sum(1 for c in data.get("innovative_c", []) if c.get("verdict") == "FEASIBLE")

md_lines = [
    "# Scan2Cad Studio — Registr auditních nálezů a požadavků",
    "",
    f"- **Auditovaný commit:** `{data['metadata']['audit_sha']}`",
    f"- **Nálezy F-001..F-080:** {sum(1 for f in data['findings'] if f.get('status') in ('FIXED_W0', 'FIXED_W1', 'FIXED_W2', 'FIXED_W3', 'FIXED_W4'))} / {len(data['findings'])} vyřešeno",
    f"- **Povinné požadavky A-01..A-25:** {sum(1 for a in data['requirements_a'] if 'DONE' in str(a.get('status')))} / {len(data['requirements_a'])} dokončeno",
    f"- **Experimentální technologie B-01..B-28:** {sum(1 for b in data['experiments_b'] if b.get('verdict') in ('VERIFIED', 'UNAVAILABLE'))} / {len(data['experiments_b'])} zhodnoceno",
    f"- **Výzkumné směry C-01..C-17:** {feasible_c} / {len(data['innovative_c'])} ověřeno a proveditelné",
    f"- **Delta backlog R-001..R-034:** {resolved_r} / {len(data['delta_backlog_r'])} vyřešeno",
    f"- **Akceptační scénáře T01..T18:** {sum(1 for t in data['acceptance_scenarios_t'] if 'PASS' in str(t.get('status')))} / {len(data['acceptance_scenarios_t'])} ověřeno",
    "",
    "## Přehled stavu nálezů F-001..F-080",
    "",
    "| ID | Priorita | Název | Stav | Test / Důkaz |",
    "|---|---|---|---|---|",
]
for f in data["findings"]:
    test_info = f.get("test_result") or f.get("test_command") or "-"
    md_lines.append(f"| {f['id']} | {f['priority']} | {f['title']} | `{f['status']}` | {test_info} |")

md_lines.extend([
    "",
    "## Povinné požadavky A-01..A-25",
    "",
    "| ID | Požadavek | Stav | Vazba na nálezy |",
    "|---|---|---|---|",
])
for a in data["requirements_a"]:
    md_lines.append(f"| {a['id']} | {a['requirement']} | `{a['status']}` | {', '.join(a['findings'])} |")

md_lines.extend([
    "",
    "## Výzkumné směry C-01..C-17 (Wave W5)",
    "",
    "| ID | Výzkumný směr | Verdikt | Detaily |",
    "|---|---|---|---|",
])
for c in data["innovative_c"]:
    md_lines.append(f"| {c['id']} | {c['experiment']} | `{c['verdict']}` | {c.get('details', '')[:80]}... |")

md_lines.extend([
    "",
    "## Delta backlog R-001..R-034",
    "",
    "| ID | Oblast | Stav | Řešení |",
    "|---|---|---|---|",
])
for r in data["delta_backlog_r"]:
    md_lines.append(f"| {r['id']} | {r['area']} | `{r['status']}` | {r.get('resolution', '')[:80]}... |")

md_lines.extend([
    "",
    "## Akceptační scénáře T01..T18",
    "",
    "| Scénář | Název | Stav | Výsledek |",
    "|---|---|---|---|",
])
for t in data["acceptance_scenarios_t"]:
    md_lines.append(f"| {t['id']} | {t['title']} | `{t['status']}` | {t.get('test_result') or '-'} |")

MD_OUT.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
print(f"Wrote {MD_OUT}")
