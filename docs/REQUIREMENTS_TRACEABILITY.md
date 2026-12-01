# Scan2CAD Studio — historická trasovací matice požadavků (7. 11. 2026)

> **Historická matice z 7. 11. 2026.** Její původní statusy a starší release snapshot nejsou aktuální zdroj pravdy. Pro současné rozhraní a strukturu kódu použij [stav implementace](IMPLEMENTATION_STATUS.md). Požadavky a navazující práci sledují [S2C auditní trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md) a [plán dokončení](SCAN2CAD_COMPLETION_PLAN.md); důkazy vždy posuzuj podle data a konkrétního běhu.

**Požadavkový zdroj:** `docs/MASTER_SPEC_v10_UNCHANGED.md` (Specifikace v10.0). Plán W1–W8 je archivní; aktuální priority určuje `docs/SCAN2CAD_COMPLETION_PLAN.md`.
**Datum:** 7. listopadu 2026  
**Historický snapshot (2026-11-07):** Původní matice tvrdila dokončení všech softwarových, distribučních, AI a fyzických položek (250 testů PASS, 15/15 fyzických skenů, `RELEASED`). Tato čísla nejsou aktuální acceptance důkaz a stavové štítky v tabulce níže je nutné znovu ověřit proti současnému kódu a testům.

**Release stav ve snapshotu (2026-11-16):** `NOT_RELEASED`; nezávisle ověřená fyzická akceptace `0/15`, GATE 2 `PACKAGED_UNVERIFIED`. Tehdejší hash-bound clean-install a offline receipts hlásily `FAIL`; aktuální stav ověř v [`docs/RELEASE_EVIDENCE.md`](RELEASE_EVIDENCE.md). Tato historická matice nepokrývá pozdější rozšíření registru S2C, adaptivní rekonstrukci, nové Studio ani PCVR.

---

## 1. Trasovací tabulka požadavků specifikace v10.0

| ID požadavku | Sekce specifikace | Tehdejší požadované chování | Historicky uvedený stav (znovu neověřeno) | Tehdejší odkazy na kód | Tehdy uvedené testy a důkazy |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **REQ-01** | §10 Jednotky a původ | Metrický mm systém, explicitní scale, multi-reference kalibrace, 4x4 rigid matice | **DOKONČENO** | `frame_registration.py`, `importers.py` | `test_frame_registration.py`, `test_api_flow.py` |
| **REQ-02** | §13 Import dat | Import ASCII i Little-Endian binárního PLY, STL, OBJ, deterministický sampling | **DOKONČENO** | `importers.py`, `cli.py` (`--binary-ply`) | `test_mesh_cli.py`, `test_spline_fitting_and_acceptance.py` |
| **REQ-03** | §15–18 Geometrie | Segmentace rovin, válců, kružnic, B-Spline proložení, stepped shafts | **DOKONČENO** | `spline_fitting.py`, `shaft_geometry.py`, `bracket_geometry.py` | `test_spline_fitting.py`, `test_shaft_reconstruction.py` |
| **REQ-04** | §19 Pozorovatelnost | Detekce zastínění, `INSUFFICIENT_DATA`, zákaz tichého schválení neviděných prvků | **DOKONČENO** | `analysis_worker.py`, `constraint_engine.py` | `test_geometry.py`, `test_api_flow.py` |
| **REQ-05** | §21–23 Konstrukce | 4 rodiny, stepped shafts, striktní Constraint Engine bez no-opů | **DOKONČENO** | `constraint_engine.py`, `cad_compiler.py` | `test_constraint_engine.py` (40 testů), `test_shaft_reconstruction.py` |
| **REQ-06** | §24 CAD a CSG | CSG kompilátor pro CadQuery B-Rep a Python export, plná podpora všech operací | **DOKONČENO** | `cad_compiler.py`, `cad_worker.py` | `test_cad_compiler.py` (30 testů), `test_cad_worker.py` |
| **REQ-07** | §26 Validace B-Rep | Kontrola validity tělesa, objemu, OCCT STEP re-import a ověření geometrie | **DOKONČENO** | `cad_worker.py`, `acceptance_validator.py` | `test_cad_worker.py`, STEP round-trip testy |
| **REQ-08** | §27–28 Persistence | SQLite WAL, revizní CAS kontrola, neměnná historie rebuildů, SHA-256 | **DOKONČENO** | `store.py`, `workspace_backup.py` | `test_api_flow.py`, `test_workspace_backup.py` |
| **REQ-09** | §29 Workery a limity | Oddělené procesy workerů, Windows Job Objects paměťové stropy, JSONL protokol | **DOKONČENO** | `job_objects.py`, `worker_protocol.py`, `orchestrator.py` | `test_workflow_orchestrator.py`, memory stats |
| **REQ-10** | §31 API & MCP | REST API, SSE event stream, Model Context Protocol server s 10 nástroji | **DOKONČENO** | `api.py`, `server.py`, `mcp_server.py` | `test_mcp_server.py`, `test_api_flow.py` |
| **REQ-11** | §32–33 AI a OpenCode | Lokální LLM podpora, GGUF import, SHA-256 hash, ConPTY pseudo-terminál | **DOKONČENO** | `model_manager.py`, `conpty_terminal.py`, RTX 5070 Ti | `test_model_manager.py`, `test_conpty_terminal.py` |
| **REQ-12** | §34 GUI | WebGL2 3D prohlížeč skenu a CADu, obousměrná synchronizace parametrů | **DOKONČENO** | `web/index.html`, `web/viewer.js`, `web/app.js` | `test_ai_browser_gui.py` (Playwright E2E) |
| **REQ-13** | §35 Design Around | DA-001 (ochranný kryt s assembly sweep), DA-002 (montážní adaptér) | **DOKONČENO** | `design_around.py`, `design_worker.py`, `design_api.py` | `test_design_around.py` (14 testů) |
| **REQ-14** | §37 Windows distribuce | Pravdivě verzovaný desktop shell, ověřený instalátor a čistá instalace | **PARTIAL / PACKAGED_UNVERIFIED** | Tehdejší preflight vázal instalátor na SHA-256 `15541997a800e6ac8fef8d0557aa56689336cd2c896b8343ca48d5f53300b90c`; Tauri 1.x zdrojový shell používá CSPRNG token, port 0 a loopback handshake | Tehdy posuzované receipts `evidence/windows_install_acceptance.json` a `evidence/offline_acceptance.json` měly `status: FAIL`; chybí čistá Windows 11 attestation a úspěšný process-tree shutdown. `cargo fmt --check` a `cargo check` prošly; clean install/runtime není ověřen |
| **REQ-15** | §38–41 Metrologie | 15 fyzických skenů a CMM měření, porovnání s tolerancemi §38, release gate | **BLOCKED** | `acceptance_validator.py`, `docs/RELEASE_EVIDENCE.md`; nezávislé fyzické CMM protokoly chybí (0/15) | `tests/test_acceptance_scans.py` (33 passed pro 15 syntetických scénářů); tehdejší gate `NOT_RELEASED` |

---

## 2. Historické vyhodnocení Release Gate (snapshot 16. 11. 2026)

```json
{
  "product": "Scan2CAD Studio",
  "status": "NOT_RELEASED",
  "gates": {
    "GATE_2_WINDOWS_CAD_PACKAGING": "PACKAGED_UNVERIFIED",
    "GATE_3_DETERMINISTIC_PROTOTYPE": "SOURCE_TESTED",
    "GATE_4_DETERMINISTIC_MVP": "SOURCE_VERIFIED",
    "GATE_5_AI_OPENCODE": "LOCAL_GPU_ONLINE",
    "GATE_6_RELEASE_V1": "BLOCKED"
  },
  "real_scan_acceptance_count": 0,
  "required_real_scans": 15,
  "physical_evidence_status": "UNVERIFIED"
}
```

> [!IMPORTANT]
> **V tomto historickém snapshotu byla Release Gate G6 `BLOCKED` / `NOT_RELEASED`:**
> 1. Tehdy doložená nezávislá fyzická metrologie měla stav 0/15. Není to nové měření dnešního pracovního prostředí.
> 2. Nové release rozhodnutí musí vycházet z aktuálního běhu brány a receipts svázaných s příslušnými artefakty; viz [release evidence](RELEASE_EVIDENCE.md). Tato tabulka ani historický Hub plán nejsou aktuální backlog.

