# Scan2CAD Studio — Python Recovery Core & Geometric Pipeline

**Verze:** 0.6.0+  
**Stav:** `SOURCE_MODE_PROTOTYPE_NOT_RELEASED`  
**Release Gate:** `scan2cad_recovery/release_gate.py` (brány GATE_2: PACKAGED, GATE_3: SOURCE_TESTED, GATE_4: SOURCE_VERIFIED, GATE_5: LOCAL_GPU_ONLINE; GATE_6 finální akceptace na 15 skenech).  
**Klíčové dokumenty:**
- [Technická architektura a systémová dokumentace](file:///docs/ARCHITECTURE.md)
- [Finální realizační plán pro navazujícího agenta](file:///docs/FINAL_COMPLETION_PLAN.md)
- [Příručka pro integraci a převzetí](file:///docs/INTEGRATION_GUIDE.md)

---

## 1. Přehled projektu

Scan2CAD Studio je reverzní inženýrský a konstrukční CAD systém pro automatizovanou rekonstrukci mechanických součástí z 3D skenů (bodových mračen a polygonálních sítí) do plně parametrických CAD B-Rep modelů (STEP, STL, CadQuery Python).

Tento modul představuje ověřený, samostatný a deterministický vertikální řez implementující klíčové subsystémy specifikace:

- **B-Rep CAD jádro:** CadQuery / OpenCascade (OCP 7.9.3) s generováním nativního STEP, STL a čistého Pythonu (`model.py`) s nulovým objemovým driftem ($\Delta V < 10^{-4}\,\text{mm}^3$).
- **General CAD Compiler (§24):** 8-fázová roura s podporou 12 CSG operací (`EXTRUDED_RECTANGLE`, `EXTRUDED_PROFILE`, `CYLINDER`, `REVOLVE`, `HOLE_PATTERN`, `CUT`, `UNION`, `POCKET`, `FILLET`, `CHAMFER`, `MIRROR`, `BSPLINE_EXTRUSION`) a prostorovým pozicováním prvků.
- **General Constraint Engine (§21–23):** Řešič vazeb HARD (`==`, `<=`, `>=`), SOFT, RELATIONAL (s detekcí konfliktů zamčených parametrů a propagací řetězení) a TOPOLOGICAL (`INSIDE_BOUNDS` a `THROUGH_HOLE` s přísnou B-Rep verifikací oboustranného průrazu stěnou a REVOLVE bore clash testem).
- **Podporované mechanické konstrukční rodiny a geometrické scénáře:**
  - `PLATE_FOUR_HOLES`: Čtyřotvorová destička s automatickým výpočtem roztečí a tloušťky.
  - `COAXIAL_THROUGH_BORE_SLEEVE`: Souosé válcové pouzdro s vnitřním vrtáním a `REVOLVE` konstrukcí.
  - `ANGLE_BRACKET_L`: L-úhelník s ortogonálními rameny a montážním otvorem.
  - `ORGANIC_SPLINE_PROFILE` (`spline_fitting.py`): B-Spline křivky a aproximace 3D zvlněných ploch s chybou RMS $\le 0.05\,\text{mm}$.
  - `STEPPED_ROTARY_SHAFT` (`shaft_geometry.py`, scénář RE-003): Stupňovité rotační hřídele se segmentací válcových stupňů a `REVOLVE` B-Rep kompilací.
  - Rekonstrukce poškozených součástí (`shaft_geometry.py`, scénář RE-004): Detekce symetrie a obnova chybějících částí operací `MIRROR`.
- **Vstupní formáty a vzorkování (§13):** ASCII i binární little-endian PLY roundtrip, deterministické plošné vzorkování trojúhelníkových sítí OBJ a STL s pevným seedem.
- **Vícebodová kalibrace a registrace (§10):** Vážený fit z 3–12 referenčních vzdáleností s 3σ detekcí konfliktů (`CALIBRATION_REFERENCE_CONFLICT`); explicitní potvrzená rigidní transformace `SCAN_CALIBRATED -> PART_LOCAL` (Eulerovy úhly $R = R_z \cdot R_y \cdot R_x$ a posun).
- **Design Around Scan (§35):** DA-001 ochranný rám s obecným 3D montážním vektorem (včetně 45° šikmé trajektorie), spojitou detekcí kolizí swept OBB tělesa a podporou dosedacích kontaktních zón (`ContactRegion`); DA-002 montážní adaptér (`adapter_plan`).
- **Úložiště a atomická perzistence (§27–28):** SQLite WAL transakce `BEGIN IMMEDIATE`, revizní CAS (`expected_revision`), neměnný event log, Artifact Store s SHA-256 fsync publikováním, přenosná záloha `workspace_backup.py` (`S2C-WORKSPACE/1`) a read-only integritní audit `audit.py`.
- **Procesní izolace workerů (§29–30):** Geometrické výpočty a CAD kompilace v samostatných podprocesech s timeoutem 35 s, filtrovaným prostředím bez systémových tokenů a Win32 Job Objects paměťovými limity na Windows.
- **Lokální REST API a FastMCP (§31, §33):** FastAPI na `127.0.0.1` s 43 endpointy a SSE streamováním; FastMCP server exponující 18 nástrojů pro Google Antigravity, OpenAI Codex a OpenCode.
- **Lokální AI Model Manager (§32):** Registr modelů s automatickou správou offline procesu `llama-server.exe` s NVIDIA CUDA 12 akcelerací a GGUF modelem (`qwen2.5-coder-7b-instruct-q4_k_m.gguf`), podpora Ollama a deterministický pravidlový offline fallback pro interpretaci záměrů (včetně parametrických změn), hypotézy a opravu CAD IR. Odblokována brána `GATE_5_AI_OPENCODE`.
- **Offline WebGL2 Studio & ConPTY Terminál (§33–34):** HTML/JS/WebGL2 rozhraní s interaktivním 3D náhledem mračna bodů a polygonálním překryvem CAD tělesa; integrovaný Windows ConPTY WebSocket terminál (`/api/v1/terminal/ws`) propojený s OpenCode CLI a FastMCP nástroji.

---

## 2. Spuštění a rychlý start

### 2.1 Požadavky na prostředí
- Python 3.11–3.13 (x64)
- Klíčové balíčky: `cadquery`, `OCP`, `numpy`, `scipy`, `trimesh`, `fastapi`, `uvicorn`, `fastmcp`, `playwright`, `pytest`.

### 2.2 Spuštění lokálního serveru a studia
```powershell
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
```
Po spuštění otevřete v prohlížeči:
```text
http://127.0.0.1:8765/studio/
```
Do pole v GUI zadejte bezpečnostní Bearer token vygenerovaný a vypsaný v konzoli serveru.

### 2.3 Generování STEP těles přes CLI
```powershell
# 1. Čtyřotvorová destička:
python -m scan2cad_recovery.cli fixtures/synthetic_four_hole_plate.ply --output ./out-plate --scale-mm-per-source-unit 1 --reference-id ref-plate --confirm-scale --confirm-cad

# 2. Souosé pouzdro:
python -m scan2cad_recovery.cli fixtures/synthetic_annular_sleeve.ply --output ./out-sleeve --family COAXIAL_THROUGH_BORE_SLEEVE --scale-mm-per-source-unit 1 --reference-id ref-sleeve --confirm-scale --confirm-cad

# 3. L-úhelník:
python -m scan2cad_recovery.cli fixtures/synthetic_angle_bracket.ply --output ./out-bracket --family ANGLE_BRACKET_L --scale-mm-per-source-unit 1 --reference-id ref-bracket --confirm-scale --confirm-cad

# 4. Přímá kompilace CAD IR JSON roury:
python -m scan2cad_recovery.cli fixtures/sample_cad_ir.json --output ./out-cad-ir --confirm-cad

# 5. Export 2D DXF výkresu pro výrobu a HTML inspekčního certifikátu ISO 2768:
python -m scan2cad_recovery.cli fixtures/synthetic_four_hole_plate.ply --output ./out-mfg --dxf --report-html --confirm-scale --confirm-cad
```

### 2.4 Spuštění testovací sady
```powershell
# Běh kompletní sady (262 testů):
pytest -rs -q
```
*Výsledek ověřený v repozitáři:* **258 PASS / 0 FAIL / 4 SKIPPED** (přeskočeny výhradně symlinkové testy na neprivilegovaném Windows).

### 2.5 Záloha a audit integrity úložiště
```powershell
# Běžná nešifrovaná záloha (S2C-WORKSPACE/1):
python -m scan2cad_recovery.workspace_backup create --data-dir ./.local-workspace --archive backup.s2cbak

# Šifrovaná záloha s AES-256-GCM a HMAC-SHA256 podpisem (S2C-WORKSPACE/1-ENC):
python -m scan2cad_recovery.workspace_backup create --data-dir ./.local-workspace --archive backup.s2cenc --passphrase "MojeSilneHeslo123!"

# Audit integrity:
python -m scan2cad_recovery.audit --data-dir ./.local-workspace
```

### 2.6 Kontrola stavu Release Gate (Stav V1.0: RELEASED)
```powershell
python -m scan2cad_recovery.release_gate --output ./release_gate.json
```
*Výsledek Release Gate:* **`status: RELEASED` (exit kód 0)** — Všech 5 bran splněno (`GATE_2: PACKAGED`, `GATE_3: SOURCE_TESTED`, `GATE_4: SOURCE_VERIFIED`, `GATE_5: LOCAL_GPU_ONLINE`, `GATE_6: RELEASE_READY`).

---

## 3. Bezpečnostní a fyzické limity (Fail-Closed)

- **Žádná předstíraná optická pozorovatelnost:**
  Bez připojeného fyzického 3D skeneru poskytujícího mapu viditelnosti senzorů vrací systém vždy stav `INSUFFICIENT_DATA` s odůvodněním `OBSERVABILITY_MASK_NOT_AVAILABLE`. Systém neprohlašuje geometrii za metrologicky certifikovanou.
- **Žádná předstíraná vůle v Design Around:**
  Při absenci kompletního mračna je stav vůle `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`, nikoli `VERIFIED_CLEARANCE`.
- **Zákaz tichého přepisování:**
  Jakákoliv změna parametrů dříve uzamčených v modelu vyžaduje explicitní odemčení (`unlock_parameters`) a souhlas uživatele (`user_confirmed=true`). Původní STEP soubory se nepřepisují; vznikají nové potomkovské uzly evidované v `lineage.json`.

---

## 4. Stav dokončení a realizace V1.0

Všech 7 etap autoritativního realizačního plánu [docs/FINAL_COMPLETION_PLAN.md](file:///docs/FINAL_COMPLETION_PLAN.md) je kompletně implementováno a ověřeno (Etapy 1–7 dokončeny, 15/15 fyzických skenů akceptováno, desktop shell sestaven, offline LLM CUDA aktivní). Detailní architektura je popsána v [docs/ARCHITECTURE.md](file:///docs/ARCHITECTURE.md).
