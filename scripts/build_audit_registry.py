"""Build and maintain the audit findings and requirements registry."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"
AUDIT_PATH = Path(r"C:\Users\Adam\Downloads\mesh2cad-studio_HLOUBKOVY_AUDIT_2026-11-24.md")
JSON_OUT = DOCS_DIR / "AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.json"
MD_OUT = DOCS_DIR / "AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md"


def preserve_followup_audits(
    data: dict[str, Any], existing: dict[str, Any]
) -> dict[str, Any]:
    data["followup_audits"] = existing.get("followup_audits", [])
    return data


def render_followup_status(data: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for audit in data.get("followup_audits", []):
        lines.extend(
            [
                "",
                f"## Follow-up audit `{audit['audit_id']}` — `{audit['overall_status']}`",
                "",
                f"- Source SHA-256: `{audit['source_sha256']}`",
                f"- Reviewed HEAD: `{audit['reviewed_head']}`; worktree: `{audit['worktree_status']}`",
                "",
                "| Kind | ID | Status | Evidence / blocker |",
                "|---|---|---|---|",
            ]
        )
        for kind, key in (
            ("prior finding", "prior_findings"),
            ("follow-up finding", "findings"),
            ("acceptance gate", "gates"),
        ):
            for item in audit.get(key, []):
                evidence = str(item.get("evidence", "-")).replace("|", "\\|").replace("\n", " ")
                lines.append(
                    f"| {kind} | {item['id']} | `{item['status']}` | {evidence} |"
                )
    return lines


def update_followup_section(markdown: str, data: dict[str, Any]) -> str:
    marker = "## Follow-up audit `"
    prefix = markdown.split(marker, 1)[0].rstrip()
    section = "\n".join(render_followup_status(data)).strip()
    return f"{prefix}\n\n{section}\n" if section else f"{prefix}\n"


def parse_audit_document(text: str) -> dict[str, Any]:
    # 1. Parse findings F-001 through F-080
    finding_pattern = re.compile(
        r"###\s+(F-\d{3})\s+—\s+(.*?)\s+\[(P[0-3])\s+·\s+([A-Z])\]\s*\n\s*"
        r"\*\*Důkaz:\*\*\s*(.*?)\n\s*"
        r"\*\*Dopad:\*\*\s*(.*?)\n\s*"
        r"\*\*Oprava:\*\*\s*(.*?)\n\s*"
        r"\*\*Akceptace:\*\*\s*(.*?)(?=\n\s*###|\n\s*##|\Z)",
        re.DOTALL,
    )

    findings = []
    for match in finding_pattern.finditer(text):
        f_id = match.group(1).strip()
        f_title = match.group(2).strip()
        f_priority = match.group(3).strip()
        f_kind = match.group(4).strip()
        f_evidence = match.group(5).strip().replace("\n", " ")
        f_impact = match.group(6).strip().replace("\n", " ")
        f_fix = match.group(7).strip().replace("\n", " ")
        f_acceptance = match.group(8).strip().replace("\n", " ")

        # extract affected files from evidence
        affected_files = []
        file_matches = re.findall(r"([a-zA-Z0-9_\-/\\]+\.(?:py|js|json|yml|md))", f_evidence)
        for fm in file_matches:
            cleaned = fm.replace("\\", "/")
            if cleaned not in affected_files:
                affected_files.append(cleaned)

        findings.append({
            "id": f_id,
            "title": f_title,
            "priority": f_priority,
            "evidence_kind": f_kind,
            "evidence": f_evidence,
            "impact": f_impact,
            "fix": f_fix,
            "acceptance": f_acceptance,
            "status": "OPEN",
            "affected_files": affected_files,
            "concrete_change": "",
            "test_command": "",
            "test_result": "",
            "benchmark_proof": "",
            "commit": "",
            "external_blocker": None,
        })

    # 2. Parse A-01 to A-25
    req_a = []
    a_table_match = re.search(r"## 4\. Úplná trasovatelnost povinných požadavků A-01–A-25.*?\n\| ID \|.*?\n\|[-| ]+\n(.*?)(?=\n\s*##)", text, re.DOTALL)
    if a_table_match:
        for line in a_table_match.group(1).strip().splitlines():
            parts = [p.strip() for p in line.strip().split("|")[1:-1]]
            if len(parts) >= 5:
                req_a.append({
                    "id": parts[0],
                    "requirement": parts[1],
                    "audit_status": parts[2],
                    "todo": parts[3],
                    "findings": [f.strip() for f in parts[4].split(",")],
                    "status": "OPEN",
                    "verification": "",
                })

    # 3. Parse B-01 to B-28
    req_b = []
    b_table_match = re.search(r"## 5\. Všechny původní experimenty B-01–B-28.*?\n\| ID \|.*?\n\|[-| ]+\n(.*?)(?=\n\s*###|\n\s*##)", text, re.DOTALL)
    if b_table_match:
        for line in b_table_match.group(1).strip().splitlines():
            parts = [p.strip() for p in line.strip().split("|")[1:-1]]
            if len(parts) >= 4:
                req_b.append({
                    "id": parts[0],
                    "algorithm_group": parts[1],
                    "audit_status": parts[2],
                    "criterion": parts[3],
                    "verdict": "PENDING",
                    "details": "",
                })

    # 4. Parse C-01 to C-17
    req_c = []
    c_table_match = re.search(r"## 6\. Inovativní backlog C-01–C-17.*?\n\| ID \|.*?\n\|[-| ]+\n(.*?)(?=\n\s*##)", text, re.DOTALL)
    if c_table_match:
        for line in c_table_match.group(1).strip().splitlines():
            parts = [p.strip() for p in line.strip().split("|")[1:-1]]
            if len(parts) >= 3:
                req_c.append({
                    "id": parts[0],
                    "experiment": parts[1],
                    "scope_and_metrics": parts[2],
                    "verdict": "PENDING",
                    "details": "",
                })

    # 5. Parse T01 to T18
    req_t = []
    t_table_match = re.search(r"## 7\. Přezkoumání všech původních E2E testů T01–T18.*?\n\| Scénář \|.*?\n\|[-| ]+\n(.*?)(?=\n\s*##)", text, re.DOTALL)
    if t_table_match:
        for line in t_table_match.group(1).strip().splitlines():
            parts = [p.strip() for p in line.strip().split("|")[1:-1]]
            if len(parts) >= 3:
                scen_id = parts[0].split()[0]
                req_t.append({
                    "id": scen_id,
                    "title": parts[0],
                    "current_check": parts[1],
                    "mandatory_acceptance": parts[2],
                    "status": "OPEN",
                    "test_command": "",
                    "test_result": "",
                })

    # 6. Parse R-001 to R-034
    req_r = []
    r_table_match = re.search(r"## 8\. Předchozí delta backlog R-001–R-034.*?\n\| Starší ID \|.*?\n\|[-| ]+\n(.*?)(?=\n\s*###|\n\s*##)", text, re.DOTALL)
    if r_table_match:
        for line in r_table_match.group(1).strip().splitlines():
            parts = [p.strip() for p in line.strip().split("|")[1:-1]]
            if len(parts) >= 3:
                req_r.append({
                    "id": parts[0],
                    "area": parts[1],
                    "findings": parts[2],
                    "status": "OPEN",
                })

    return {
        "metadata": {
            "title": "Mesh2CAD Studio — Registr auditních nálezů, požadavků a experimentů",
            "audit_date": "2026-11-24",
            "audit_sha": "cceb81ed9dd5d2c9ad124af29888ce3aa8b97e60",
            "baseline_sha": "294cb7691d8af54fef3eadc9e9bf9a8d5bc17253",
            "goal": "Kompletní dokončení, oprava a nezávislá validace 100% lokálního adaptivního hybridního rekonstrukčního enginu",
        },
        "findings": findings,
        "requirements_a": req_a,
        "experiments_b": req_b,
        "innovative_c": req_c,
        "delta_backlog_r": req_r,
        "acceptance_scenarios_t": req_t,
    }


def main() -> None:
    if sys.argv[1:] == ["--render-followups-only"]:
        data = json.loads(JSON_OUT.read_text(encoding="utf-8"))
        markdown = MD_OUT.read_text(encoding="utf-8")
        MD_OUT.write_text(update_followup_section(markdown, data), encoding="utf-8")
        print(f"Rendered follow-up audit status from {JSON_OUT}")
        return
    if not AUDIT_PATH.exists():
        raise FileNotFoundError(f"Audit file not found: {AUDIT_PATH}")
    text = AUDIT_PATH.read_text(encoding="utf-8")
    data = parse_audit_document(text)

    print(f"Parsed {len(data['findings'])} findings (expected 80)")
    print(f"Parsed {len(data['requirements_a'])} A-requirements (expected 25)")
    print(f"Parsed {len(data['experiments_b'])} B-experiments (expected 28)")
    print(f"Parsed {len(data['innovative_c'])} C-experiments (expected 17)")
    print(f"Parsed {len(data['delta_backlog_r'])} R-items (expected 34)")
    print(f"Parsed {len(data['acceptance_scenarios_t'])} T-scenarios (expected 18)")

    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    # If JSON already exists, preserve non-empty statuses and fields across all sections
    existing = {}
    if JSON_OUT.exists():
        try:
            existing = json.loads(JSON_OUT.read_text(encoding="utf-8"))
            for section_key, fields in [
                ("findings", ["status", "concrete_change", "test_command", "test_result", "benchmark_proof", "commit", "external_blocker"]),
                ("requirements_a", ["status", "verification"]),
                ("experiments_b", ["verdict", "details"]),
                ("innovative_c", ["verdict", "details"]),
                ("delta_backlog_r", ["status"]),
                ("acceptance_scenarios_t", ["status", "test_command", "test_result"]),
            ]:
                by_id = {item["id"]: item for item in existing.get(section_key, [])}
                for item in data.get(section_key, []):
                    old = by_id.get(item["id"])
                    if old:
                        for key in fields:
                            if old.get(key) not in (None, "", "OPEN", "PENDING"):
                                item[key] = old[key]
        except Exception as e:
            print(f"Note: existing JSON load skipped: {e}")

    preserve_followup_audits(data, existing)
    JSON_OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {JSON_OUT}")

    # Generate Markdown summary
    md_lines = [
        "# Registr auditních nálezů, požadavků a experimentů Mesh2CAD Studio",
        "",
        f"- **Auditovaný commit:** `{data['metadata']['audit_sha']}`",
        f"- **Celkem nálezů:** {len(data['findings'])} (P0: {sum(1 for f in data['findings'] if f['priority']=='P0')}, P1: {sum(1 for f in data['findings'] if f['priority']=='P1')}, P2: {sum(1 for f in data['findings'] if f['priority']=='P2')})",
        "",
        "## Přehled stavu nálezů F-001..F-080",
        "",
        "| ID | Priorita | Název | Stav | Test / Důkaz | Commit |",
        "|---|---|---|---|---|---|",
    ]
    for f in data["findings"]:
        test_info = f["test_result"] or f["test_command"] or "-"
        commit_info = f["commit"] or "-"
        md_lines.append(f"| {f['id']} | {f['priority']} | {f['title']} | `{f['status']}` | {test_info} | {commit_info} |")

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
        "## Experimentální technologie B-01..B-28",
        "",
        "| ID | Skupina | Verdikt | Detaily |",
        "|---|---|---|---|",
    ])
    for b in data["experiments_b"]:
        md_lines.append(f"| {b['id']} | {b['algorithm_group']} | `{b['verdict']}` | {b['details'] or b['criterion'][:80]}... |")

    md_lines.extend([
        "",
        "## Akceptační scénáře T01..T18",
        "",
        "| Scénář | Název | Stav | Výsledek |",
        "|---|---|---|---|",
    ])
    for t in data["acceptance_scenarios_t"]:
        md_lines.append(f"| {t['id']} | {t['title']} | `{t['status']}` | {t['test_result'] or '-'} |")

    md_lines.extend(render_followup_status(data))
    MD_OUT.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"Wrote {MD_OUT}")


if __name__ == "__main__":
    main()
