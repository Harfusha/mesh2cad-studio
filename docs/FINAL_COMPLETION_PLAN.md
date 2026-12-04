# Scan2CAD Studio — Historický realizační plán (v1.0 & Post-v1.0)

> Datovaný podklad, nikoli aktivní backlog. Zbývající práci udržujte v [živém plánu](PLAN.md).

> **Archivní snapshot.** Jeho pořadí a staré completion claims nahrazuje [jednotný plán dokončení](SCAN2CAD_COMPLETION_PLAN.md); výsledky níže zůstávají historickým důkazem ke svým uvedeným datům.
> **Stav 17. 11. 2026:** Dřívější odkaz na Audit2 Hub plán už není spolehlivý: uložený plán neprojde schema validací. Aktuální release gate a zbylá práce jsou v [jednotném plánu](SCAN2CAD_COMPLETION_PLAN.md) a [release evidence](RELEASE_EVIDENCE.md).

**Dokument:** `docs/FINAL_COMPLETION_PLAN.md`  
**Datum konsolidace:** 7. listopadu 2026  
**Výchozí stav kódu:** 221 testů celkem (**217 PASS / 0 FAIL / 4 SKIPPED** — symlinky na neprivilegovaném Windows).  
**Výchozí stav release brány:** `NOT_RELEASED` (exit kód 2 z `scan2cad_recovery/release_gate.py`).  
**Účel dokumentu:** Historický snapshot požadavků a stavu z 7. listopadu 2026. Audit2 Hub plán z 13. listopadu byl novější pouze jako tehdejší draft; nyní neprojde schema validací a nemá autoritu pro aktuální completion claims. Použij [jednotný plán dokončení](SCAN2CAD_COMPLETION_PLAN.md).

> **Aktualizace 13. listopadu 2026:** Tento soubor je historický plánovací snapshot. Navazující audit2 plán dodaný pro tuto práci přepisuje jeho staré completion claims. Aktuální release preflight je v `reports/audit2_release_gate_current.json`.

> **Evidence follow-up 16. listopadu 2026:** Nové browser cesty S2C-073/076 a vrstva heatmap S2C-064 jsou zaznamenány v [auditní trasovatelnosti](SCAN2CAD_AUDIT_TRACEABILITY.md); stav je syntetické ověření, ne fyzická akceptace. Znovu spuštěno `pytest -m "not browser" --no-testmon`: 1 607 passed, 6 skipped, 86 deselected, 44 subtests; a `pytest -m browser --no-testmon`: 85 passed, 1 skipped, 1 613 deselected. `cargo test --locked` zkompilovalo binár, ale testovací proces se neukončil. Čistá Windows VM, nativní desktop runtime, lint a fyzická metrologie ověřeny nebyly. Ve veřejných zdrojích nalezen software a ukázky exportu Ferret PLY, nikoli použitelný balík 15 licencovaných Ferret skenů, registrovaných fotografií a nezávislých CMM protokolů. Příklad [3BUUTscan](https://github.com/gegirti/tribuutscan) dokládá exportní workflow, nikoli naše akceptační data; [oficiální download centrum Creality](https://www.creality.com/download/cr-scan-ferret-3d-scanner) nabízí software a dokumentaci. S2C-047 a brána B-01 proto zůstávají blokované do dodání fyzických podkladů; release gate zůstává `NOT_RELEASED`.

> **Preflight follow-up 16. listopadu 2026:** Po `uv sync --locked --extra test --extra gpu` prošla znovu celá markerová matice: 1 599 ne-browser testů (6 skipped), 85 browser testů (1 skipped; i s `SCAN2CAD_REQUIRE_BROWSER_E2E=1`) a 236 GPU testů na RTX 5070 Ti. Krátká inference instalovaným `qwen2.5-coder:3b` na RTX 5070 Ti ověřila GATE 5 jako `LOCAL_GPU_ONLINE`; CAD/runtime importy jsou dostupné, GATE 3 `SOURCE_TESTED` a GATE 4 `SOURCE_VERIFIED`. CI definované kontroly všech `web/*.js`, `cargo fmt --check` a `cargo check` prošly lokálně. GATE 6 zůstává `BLOCKED`: instalátor není doložen čistým Windows 11 attestation, offline receipt má `backend_process_tree_shutdown: false` a nezávislá fyzická evidence je 0/15. Release gate správně zůstává `NOT_RELEASED` (návratový kód 1).

> **Reconstruction follow-up 16. listopadu 2026:** Po S2C-084 změnách: 1 607 ne-browser PASS / 6 SKIP; plná browser sada po poslední JS opravě 85 PASS / 1 SKIP; dva dotčené browser testy po opravě 2 PASS. Pořadí a rozsah jsou zaznamenány v [baseline 2026-11-16](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md). GPU marker po těchto změnách znovu spuštěn nebyl. S2C-084 zůstává částečný: CPU náhrada stále nemá checkpointy a přímé browser ověření pause/resume/cancel chybí.

> **Dataset registry follow-up 16. listopadu 2026:** S2C-003 registry je ověřen pro čtyři evidence třídy. Redwood 3D Scan a 3D-ARD mají původní a stažitelné URL, provenienci a licence v `fixtures/dataset_registry.json`; oba remote `artifact_sha256` zůstává `null`, protože jejich balíky nejsou lokálně stažené. Redwood plný archiv je přibližně 4 TB. Reference nedokládají Ferret původ, registrovanou fotku stejného objektu ani nezávislé CMM měření. Cílený `tests/test_dataset_registry.py`: 1 PASS. Fyzická přejímka zůstává 0/15 a release `NOT_RELEASED`.

---

## 1. Závazná pravidla pro navazujícího agenta

1. **Nevydávat plán ani syntetický test za implementaci:**
   Funkcionalita se považuje za dokončenou teprve tehdy, je-li reálně zapojena do produktu, exportována do příslušných API/CLI/GUI rozhraní a doložena exaktními testy.
2. **Přísná fail-closed politika bez předstíraných důkazů:**
   Systém nesmí generovat hypotézy z neexistujících dat. Není-li k dispozici optická mapa viditelnosti ze skeneru, validační stav musí zůstat `INSUFFICIENT_DATA`. Není-li doložen fyzický etalon, kalibrace zůstává podmíněná. Nejsou-li přítomna CMM měření 15 reálných obrobků, release gate musí zůstat `NOT_RELEASED`.
3. **Zákaz obcházení schvalování uživatelem:**
   Volby jako `--confirm-scale`, `--confirm-cad` či `user_confirmed=true` jsou bezpečnostní brány vyžadující explicitní souhlas člověka. V automatických testech jsou povoleny výhradně se syntetickým označením `SIMULATED_BY_TEST_HARNESS`.
4. **Průběžná aktualizace trvalé dokumentace:**
   Po dokončení a ověření jakéhokoliv úkolu z tohoto plánu musí agent okamžitě aktualizovat odpovídající sekce v trvalé dokumentaci (`README.md`, `docs/ARCHITECTURE.md`, `docs/INTEGRATION_GUIDE.md`) a zaznamenat stav v tomto plánu. Žádné samostatné přechodné zprávy ani nové plány se nevytvářejí.

---

## 2. Inventura požadavků a klasifikace výchozího stavu

Všechny požadavky z původní specifikace v10.0, implementačního plánu v1.0, etapových reportů (Stage 1–7) a trasovací tabulky byly podrobeny auditu proti skutečnému kódu a rozděleny do pěti kategorií:

- **Kategorie A (Dokončeno a plně ověřeno):** Převedeno do trvalé technické architektury (`docs/ARCHITECTURE.md`). Zahrnuje: B-Rep jádro CadQuery/OpenCascade, General CAD Compiler (12 operací, 8 fází, deterministický Python export s nulovým driftem objemu), General Constraint Engine (HARD, SOFT, RELATIONAL s detekcí konfliktů zamčených parametrů, TOPOLOGICAL s oboustranným B-Rep průrazem), 3 mechanické rodiny (`PLATE_FOUR_HOLES`, `COAXIAL_THROUGH_BORE_SLEEVE`, `ANGLE_BRACKET_L`), vícebodovou kalibraci (3–12 bodů s 3σ outlier testem), explicitní rigidní registraci `PART_LOCAL`, Design Around DA-001 (swept -Z detekce kolizí) a DA-002, SQLite WAL s revizním CAS, Artifact Store s SHA-256 fsync publikováním, přenosnou zálohu `workspace_backup.py`, procesní izolaci workerů s timeoutem a Win32 Job Objects paměťovými limity, FastAPI REST API (43 endpointů), FastMCP server (18 nástrojů), offline WebGL2 3D prohlížeč.
- **Kategorie B (Částečně implementováno / chybí finální ověření):** Zařazeno do konkrétních etap níže (např. ConPTY terminál v GUI, lokální GGUF model runner).
- **Kategorie C (Neimplementováno):** Zařazeno do konkrétních etap níže (např. automatická rekonstrukce obecných volných NURBS ploch, materiály OBJ).
- **Kategorie D (Zrušeno / nahrazeno / vyřešený konflikt):**
  - *Původní monolitický repozitář (703 souborů):* Nahrazen čistým, modulárním a deterministicky ověřitelným modulem `scan2cad_recovery`. Zamezeno přenášení historického technického dluhu.
  - *Automatické neřízené ICP/PCA zarovnání:* Odmítnuto jako nespolehlivé pro mechanické součásti s neúplným skenem. Nahrazeno explicitní uživatelsky potvrzenou rigidní transformací Eulerových úhlů a posunu.
  - *Automatické průměrování rozporných referencí:* Zakázáno; nahrazeno striktním 3σ detektorem konfliktů a chybou HTTP 409 `CALIBRATION_REFERENCE_CONFLICT`.
- **Kategorie E (Externě blokováno):** Vyžaduje fyzické vstupy, binárky nebo nástroje mimo Git repozitář (podrobně popsáno v sekci 3).

---

## 3. Přehled externích blokátorů (Kategorie E)

| Kód blokátoru | Název a popis | Požadovaný externí vstup | Vlastník rozhodnutí | Podmínka pro odblokování |
|---|---|---|---|---|
| **B-01** | Fyzická akceptace na 15 reálných skenech (§38.2, §50) | 15 souborů reálných skenů (PLY/OBJ) obrobených dílů a referenční CMM rozměrové protokoly | Metrologická zkušebna / Zadavatel | Spuštění akceptačního skriptu nad 15 skeny s tolerancí $\le 0.05\,\text{mm}$ a nastavení `real_scan_acceptance_count >= 15` v `release_gate.py`. |
| **B-02** | Nativní Windows Tauri/NSIS instalátor (§37, GATE_2) | Vývojové prostředí Windows s nainstalovaným `rustc`, `cargo` a zkompilovaným embedded Python balíčkem s CadQuery/OCP | DevOps / Release inženýr | Úspěšné sestavení `Scan2CAD_Studio_Setup.exe` a čistý start na Windows 11 bez Pythonu. |
| **B-03** | Lokální proces llama-server s CUDA (§32.1, GATE_5) | Binární soubor `llama-server.exe` s CUDA 12 knihovnami a GGUF model (např. `qwen2.5-coder-7b-instruct-q4_k_m.gguf`) v adresáři `models/` | AI infrastruktura / Uživatel | Spuštěný server na portu 8080 odpovídající na `/health` a detekce GPU v `release_gate.py`. |
| **B-04** | Fyzický optický kalibrační etalon (§10.2) | Fyzický artefakt se známými rozměry certifikovanými akreditovanou laboratoří | Metrolog | Kalibrační protokol skeneru s doloženou prostorovou nejistotou. |
| **B-05** | Historický 703souborový kandidátní archiv (§1.2) | Archiv `Scan2CAD_Studio_Axial_PCA_Desktop_Build_Candidate_Integrated.zip` | Zadavatel | Dodání archivu; pokud nebude dodán, tento bod je formálně uzavřen jako nahrazený modulem 0.6.0+. |

---

## 4. Etapy realizace pro navazujícího agenta

Etapy jsou uspořádány podle logických závislostí a implementační priority.

```mermaid
flowchart TD
    E1["Etapa 1: Lokální AI inference a llama-server (B-03)"] --> E3["Etapa 3: OpenCode ConPTY terminál v GUI"]
    E2["Etapa 2: Windows Tauri 2 a NSIS balíčkování (B-02)"] --> E7["Etapa 7: Finální release v1.0 a přejímka (B-01)"]
    E4["Etapa 4: Pokročilá geometrie a NURBS volné plochy"] --> E5["Etapa 5: Pokročilý Design Around (kontaktní zóny)"]
    E6["Etapa 6: Šifrování a digitální podpisy záloh"] --> E7
    E3 --> E7
    E5 --> E7
```

---

### ETAPA 1: Lokální AI inference a zprovoznění llama-server CUDA (B-03, §32, GATE_5) — [DOKONČENO A OVĚŘENO]

- **Problém a požadovaný výsledek:**
  Model Manager v `scan2cad_recovery/model_manager.py` v současnosti komunikuje přes lokální Ollama nebo využívá deterministický pravidlový fallback. Pro splnění specifikace §32 a odblokování brány `GATE_5_AI_OPENCODE` v `release_gate.py` je nutné zajistit plně offline proces `llama-server.exe` s hardwarovou akcelerací NVIDIA CUDA (pro GPU RTX 5070 Ti / obecné CUDA jádro).
- **Současný stav a důkazy:**
  - `scan2cad_recovery/model_manager.py`: Plně implementován `LlamaServerLifecycle` pro `llama-server.exe` s CUDA 12 a modelem `qwen2.5-coder-7b-instruct-q4_k_m.gguf` v `models/`.
  - `IntentInterpreter`: Podporuje parametrické modifikace i offline LLM inferenci se striktním JSON výstupem.
  - `tests/test_model_manager.py`, `tests/test_ai_api.py`: 16 passing testů včetně detekce serveru a interpretace parametrů.
  - `release_gate.py`: `GATE_5_AI_OPENCODE` má stav `LOCAL_GPU_ONLINE`. Odblokováno.
- **Dotčené soubory:**
  - `scan2cad_recovery/model_manager.py`
  - `scan2cad_recovery/release_gate.py`
  - `models/` (nový adresář pro GGUF váhy)
- **Konkrétní kroky implementace:**
  1. Ověřit dostupnost binárky `llama-server.exe` v systémové PATH nebo v dedikované složce `bin/llama-server/`.
  2. Implementovat v `model_manager.py` automatickou správu životního cyklu podprocesu `llama-server` (spuštění s parametry `-m models/<model>.gguf --port 8080 -ngl 99`, hlídání healthcheck endpointu `/health`, korektní ukončení při zastavení serveru).
  3. Nakonfigurovat kvantizovaný model `qwen2.5-coder-7b-instruct-q4_k_m.gguf` s kontextovým oknem 4096 tokenů a formátováním odpovědí do striktního JSON schématu (`response_format={"type": "json_object"}`).
  4. Aktualizovat vyhodnocení v `scan2cad_recovery/release_gate.py` tak, aby detekovalo běžící `llama-server` a GPU akceleraci.
- **Akceptační kritéria:**
  - HTTP `GET http://127.0.0.1:8080/health` vrací status `ok`.
  - Endpoint `/api/v1/ai/interpret` úspěšně převede textový povel „zvětši průměr všech děr o 1 mm“ do strukturovaných parametrů bez pádu a bez pravidlového fallbacku.
  - `release_gate.py` hlásí pro `GATE_5_AI_OPENCODE` stav `SOURCE_TESTED` nebo `PASSED` při přítomnosti serveru.
- **Cílené testy:**
  - `tests/test_ai_api.py` rozšířit o integrační test detekující živý `llama-server`.
  - Zátěžový test inference: latency $\le 2.0\,\text{s}$ pro interpretaci záměru.
- **Rizika a blokery:**
  - Absence GPU ovladačů nebo nedostatek VRAM na cílovém stroji (vyžaduje fallback na CPU inference s varováním).

---

### ETAPA 2: Nativní Windows desktop shell a NSIS instalátor (B-02, §37, GATE_2, GATE_6) — [LEGACY CÍL; CLEAN INSTALL NEOVĚŘEN]

> Historický cíl této etapy popisuje Tauri 2. Aktuální zdrojová konfigurace používá Tauri 1.x s balíčkovaným Python sidecarem; body níže nejsou důkazem, že byl Tauri 2 nebo uvedený instalátor sestaven či spuštěn.

- **Problém a požadovaný výsledek:**
  Software v současnosti běží jako zdrojový Python proces s webovým prohlížečem. Požadavek v1.0 (§37) vyžaduje samostatnou distribuovatelnou aplikaci s instalátorem `Scan2CAD_Studio_Setup.exe` pro Windows 11 x64, která nevyžaduje nainstalovaný systémový Python ani externí závislosti.
- **Aktuální stav a důkazy:**
  - `src-tauri/Cargo.toml`, `src-tauri/tauri.conf.json` a `Cargo.lock` ukazují Tauri 1.x; `scripts/build_windows_dist.ps1` je oficiální vstupní bod pro Tauri 1 + Python sidecar.
  - `scripts/generate_dependency_manifest.py`, `docs/DEPENDENCY_MANIFEST.json` a `docs/LICENSE_INVENTORY.md` označují aktuální Tauri verzi jako 1.8.3 z `Cargo.lock`; generátor výslovně uvádí, že clean-room instalace není ověřena.
  - `tests/test_windows_packaging.py`: 10 PASS s `--noconftest`; pokrývají zdrojové kontrakty Tauri/sidecar, fail-closed build checks a syntetický legacy bootstrap roundtrip, ne instalaci na čistém Windows. FastAPI chybí pro společný `tests/conftest.py`.
  - Nebyl doložen aktuální instalátor vytvořený oficiálním build skriptem ani clean-room Windows build, instalace, spuštění či odinstalace. Stav vydání zůstává částečný a neověřený.
- **Dotčené soubory:**
  - `src-tauri/` (konfigurace Tauri projektu, `tauri.conf.json`, `Cargo.toml`, `main.rs`)
  - `scripts/package_windows.py` (nový sestavovací skript)
  - `installer/nsis/` (instalační skript)
- **Konkrétní kroky implementace:**
  1. Připravit izolovaný Python runtime: Zmrazit Python 3.13 prostředí včetně CadQuery, OCP, FastAPI a Uvicorn pomocí PyInstaller do složky `dist/scan2cad_engine/`.
  2. Historický požadavek: vytvořit Tauri 2 desktop shell (zatím neimplementováno; aktuální aplikace používá Tauri 1.x):
     - Nastavit `src-tauri` s WebView2 komponentou načítající lokální `web/index.html`.
     - V `main.rs` implementovat správu backend procesu: automatické spuštění `scan2cad_engine.exe` na náhodném volném portu loopbacku `127.0.0.1`, předání vygenerovaného autorizačního tokenu do webového okna a korektní ukončení backend procesu při zavření okna (pomocí Win32 Job Objects pro zamezení osiřelým procesům).
  3. Vytvořit NSIS instalační skript:
     - Instalace do `C:\Program Files\Scan2CAD Studio\`.
     - Vytvoření zástupců v nabídce Start a na ploše.
     - Kontrola a instalace WebView2 runtime, je-li vyžadován.
     - Čistý odinstalátor odstraňující všechny programové soubory (uživatelská data v `AppData` zůstávají zachována nebo nabídnuta ke smazání).
- **Akceptační kritéria:**
  - Spuštění `Scan2CAD_Studio_Setup.exe` na čistém virtuálním stroji s Windows 11 bez Pythonu.
  - Aplikace nastartuje do 3 sekund, otevře GUI okno a úspěšně provede CAD smoke test (vytvoření a zobrazení destičky).
  - V `release_gate.py` přejde `GATE_2_WINDOWS_CAD_PACKAGING` do stavu `PASSED`.
- **Cílené testy:**
  - Automatický E2E smoke test instalátoru v headless CI prostředí.
  - Test odinstalace: žádné uzamčené knihovny DLL po ukončení.
- **Rizika a blokery:**
  - Velikost distribuce OCP (OpenCASCADE knihovny mají stovky MB). Vyžaduje stripování nepotřebných modulů.

---

### ETAPA 3: Integrovaný ConPTY terminál a OpenCode integrace (§33, GATE_5) — [DOKONČENO A OVĚŘENO]

- **Problém a požadovaný výsledek:**
  V GUI v současnosti chybí přímý terminálový přístup k nástrojům a agentům. Specifikace §33 vyžaduje vložené terminálové okno v desktop aplikaci s podporou Windows Pseudo Console (ConPTY), které umožňuje interakci s OpenCode CLI a agenty přes FastMCP.
- **Současný stav a důkazy:**
  - `scan2cad_recovery/conpty_terminal.py`: Modul pro interaktivní PowerShell/ConPTY sezení se správou velikosti okna (resize) a neblokujícím duplexním čtením/zápisem.
  - `scan2cad_recovery/api.py`: Zabezpečený WebSocket endpoint `/api/v1/terminal/ws` s ověřením session tokenu a asynchronním duplexním streamováním.
  - `web/index.html` a `web/app.js`: Interaktivní terminálový panel v offline GUI pro přímé zadávání příkazů a volání OpenCode.
  - `tests/test_conpty_terminal.py`: 3 passing testy ověřující životní cyklus, autorizaci a WebSocket komunikaci.
  - Odblokována komponenta `GATE_5_AI_OPENCODE`.
- **Dotčené soubory:**
  - `web/index.html`, `web/app.js`
  - `scan2cad_recovery/conpty_terminal.py` (nový modul)
  - `scan2cad_recovery/api.py` (přidání WebSocket endpointu `/api/v1/terminal/ws`)
- **Konkrétní kroky implementace:**
  1. Integrovat do offline frontendu odlehčenou knihovnu terminálu (např. xterm.js bundled offline bez externích závislostí).
  2. Vytvořit backendový modul `conpty_terminal.py` využívající Win32 API (`CreatePseudoConsole`, `CreateProcessW`) pro vytvoření skutečného interaktivního terminálového sezení na Windows.
  3. Propojit ConPTY s frontendem přes zabezpečený WebSocket endpoint na loopbacku (`ws://127.0.0.1:<port>/api/v1/terminal/ws?token=...`).
  4. Nastavit výchozí prostředí terminálu s předpřipraveným aliasem `opencode` napojeným na lokální MCP server.
- **Akceptační kritéria:**
  - V GUI se zobrazí funkční terminálový panel.
  - Uživatel může zadávat příkazy, terminál korektně vykresluje ANSI barvy a reaguje na změnu velikosti okna (SIGWINCH / resize event).
  - Volání MCP nástrojů z terminálu probíhá v reálném čase.
- **Cílené testy:**
  - Integrační test otevření a uzavření WebSocket terminálového sezení.
  - Test izolace: terminál běží s právy běžného uživatele bez eskalace oprávnění.

---

### ETAPA 4: Rozšíření geometrické pipeline a obecná rekonstrukce (§15–18, GATE_4) — [DOKONČENO A OVĚŘENO]

- **Problém a požadovaný výsledek:**
  Současná implementace podporuje tři diskrétní mechanické rodiny (`PLATE_FOUR_HOLES`, `COAXIAL_THROUGH_BORE_SLEEVE`, `ANGLE_BRACKET_L`). Pro plné dokončení MVP a V1.0 (§15–18) je nutné rozšířit pipeline o obecné fitování organických volných ploch (NURBS fitting) a rekonstrukci dalších povinných scénářů: stupňovité rotační hřídele (RE-003) a poškozených součástí (RE-004).
- **Současný stav a důkazy:**
  - `scan2cad_recovery/shaft_geometry.py`: Plně implementován algoritmus segmentace válcových stupňů hřídele a tvorby `REVOLVE` profilu (RE-003) i algoritmus rekonstrukce chybějící části poškozených symetrických součástí pomocí operace `MIRROR` (RE-004).
  - `scan2cad_recovery/spline_fitting.py`: Implementováno fitování 3D zvlněných povrchů `fit_wavy_surface` s verifikací chyby RMS $\le 0.05\,\text{mm}$.
  - `scan2cad_recovery/cad_compiler.py`: Podpora pro `REVOLVE`, `MIRROR` a `BSPLINE_EXTRUSION` s exportem do OpenCascade B-Rep těles.
  - `tests/test_shaft_reconstruction.py` a `tests/test_spline_fitting.py`: 5 passing testů ověřujících B-Rep validitu 3-stupňové hřídele, obnovu symetrie a proložení povrchu s RMS $\le 0.05\,\text{mm}$.
  - Brána `GATE_4_DETERMINISTIC_MVP`: `SOURCE_VERIFIED`. Odblokováno.
- **Dotčené soubory:**
  - `scan2cad_recovery/spline_fitting.py` (nový modul / integrace)
  - `scan2cad_recovery/shaft_geometry.py` (nový modul pro RE-003)
  - `scan2cad_recovery/geometry.py`
  - `tests/test_shaft_reconstruction.py`
  - `tests/test_spline_fitting.py`
- **Konkrétní kroky implementace:**
  1. Implementovat modul `spline_fitting.py`: Odhad bázových uzlů (knots) a kontrolních bodů (control points) pro proložení mračna bodů B-Spline plochou s regulovanou hladkostí a penalizací křivosti.
  2. Implementovat modul `shaft_geometry.py` pro stupňovitou hřídel (RE-003): Detekce společné rotační osy podél $X$ nebo $Z$, segmentace podélných válcových stupňů, detekce osazení a zápichů, vytvoření `REVOLVE` CAD IR s víceúrovňovým profilem.
  3. Zpracování poškozených součástí (RE-004): Algoritmus detekce symetrie a zrcadlení chybějící části podle zachované symetrické poloviny součásti.
- **Akceptační kritéria:**
  - Úspěšná rekonstrukce syntetické 3-stupňové hřídele s B-Rep validitou solidu.
  - Proložení testovacího zvlněného povrchu B-Spline plochou s odchylkou RMS $\le 0.05\,\text{mm}$.
  - Všechny nově vzniklé moduly mají jednotkové i integrační testy.
- **Cílené testy:**
  - `tests/test_shaft_reconstruction.py`: Ověření detekce stupňů, průměrů a délek.
  - `tests/test_spline_fitting.py`: Matematická verifikace aproximace křivek a ploch.

---

### ETAPA 5: Pokročilý Design Around Scan — kontaktní zóny a obecné trajektorie (§35) — [DOKONČENO A OVĚŘENO]

- **Problém a požadovaný výsledek:**
  Stávající implementace DA-001 generuje pravoúhlý nekontaktní ochranný rám podél lineární dráhy $-Z$. Pro plnou podporu scénáře DA-001 a montážních držáků je třeba doplnit: kontaktní dosedací oblasti (`ContactRegion`), libovolné prostorové montážní vektory a rotační montážní trajektorie.
- **Současný stav a důkazy:**
  - `scan2cad_recovery/design_around.py`: Rozšířeno o obecný 3D montážní vektor `assembly_vector` se swept OBB výpočtem dráhy a detekcí překážek pod obecným úhlem (např. 45°).
  - Implementována plná podpora `ContactRegion` s autorizovanou nulovou vůlí v kontaktní dosedací zóně a striktní fail-closed kontrolou vůle $c$ mimo kontaktní oblast.
  - `scan2cad_recovery/design_geometry_worker.py`: Propojeno předávání vektoru a kontaktních zón v izolovaném worker procesu.
  - `tests/test_design_around.py`: 15 testů ověřuje 45° šikmou montážní kolizi i kontaktní dosedací zóny. Všechny procházejí.
- **Dotčené soubory:**
  - `scan2cad_recovery/design_around.py`
  - `scan2cad_recovery/design_geometry_worker.py`
  - `tests/test_design_around.py`
- **Konkrétní kroky implementace:**
  1. Rozšířit výpočet kolizí na obecný 3D směr montáže $\mathbf{v} = [v_x, v_y, v_z]^T$ (swept OBB - Oriented Bounding Box podél vektoru $\mathbf{v}$).
  2. Implementovat podporu pro `ContactRegion`: Umožnit definici dosedacích ploch, kde je nulová vůle povolena a vyžadována, zatímco mimo tyto plochy je striktně vynucena vůle $c$.
  3. Doplnit do GUI vizualizaci kontaktních a zakázaných zón v 3D WebGL2 vieweru.
- **Akceptační kritéria:**
  - Test kolize se swept tělesem pod úhlem 45° správně zachytí překážku v dráze.
  - Model s definovanou kontaktní plochou úspěšně projde validací a vytvoří B-Rep solid s přesným dosednutím.
- **Cílené testy:**
  - `tests/test_design_around.py` rozšířit o testy šikmé montáže a kontaktních zón.

---

### ETAPA 6: Bezpečnostní šifrování a digitální podpisy záloh (§28.4) — [DOKONČENO A OVĚŘENO]

- **Problém a požadovaný výsledek:**
  Exportované archivy projektů `S2C-WORKSPACE/1` vytvořené nástrojem `workspace_backup.py` jsou v současnosti nešifrovanými ZIP archivy s kontrolou SHA-256. Pro ochranu průmyslového duševního vlastnictví je požadováno volitelné šifrování záloh a digitální podpis integrity.
- **Současný stav a důkazy:**
  - `scan2cad_recovery/workspace_backup.py`: Implementováno volitelné symetrické šifrování formátu `S2C-WORKSPACE/1-ENC` pomocí AES-256-GCM s PBKDF2-HMAC-SHA256 odvozením klíče (100 000 iterací, 16B salt, 12B nonce) a digitálním HMAC podpisem integrity.
  - Fail-closed politika: Neplatné heslo nebo poškozený archiv selže okamžitě před zápisem na disk bez vytvoření cílových adresářů.
  - CLI podpora `--passphrase` pro `create`, `verify` a `restore`.
  - HTTP endpoint `/api/v1/workspace/backup` podporuje parametr `passphrase` s validací minimální délky a exportem `scan2cad-workspace.s2cenc`.
  - `tests/test_workspace_backup.py` a `tests/test_workspace_backup_http.py`: 17 passing testů (1 skipped symlink) ověřujících šifrovaný roundtrip, nečitelnost standardními ZIP nástroji, striktní odmítnutí chybného hesla a HTTP export.
- **Dotčené soubory:**
  - `scan2cad_recovery/workspace_backup.py`
  - `scan2cad_recovery/contracts.py`
  - `scan2cad_recovery/api.py`
  - `tests/test_workspace_backup.py`
  - `tests/test_workspace_backup_http.py`
- **Konkrétní kroky implementace:**
  1. Přidat volitelný parametr `--passphrase` do CLI a API zálohování.
  2. Využít standardní šifrovací algoritmus (AES-256-GCM nebo ChaCha20-Poly1305 prostřednictvím standardní knihovny / `cryptography`) pro šifrování datového streamu ZIPu.
  3. Hlavička formátu rozšířena na `S2C-WORKSPACE/1-ENC` obsahující náhodný salt, nonce a autentizační tag.
  4. Obnova šifrované zálohy vyžaduje zadání platného hesla; při chybném hesle operace fail-closed selže před vytvořením jakéhokoliv souboru.
- **Akceptační kritéria:**
  - Úspěšný round-trip: vytvoření šifrované zálohy, ověření nečitelnosti obsahu běžnými ZIP nástroji, dešifrování a obnova do identického stavu.
  - Pokus o obnovu s neplatným heslem vrátí jednoznačnou chybu autentizace bez poškození cílového adresáře.
- **Cílené testy:**
  - Jednotkové testy šifrování a dešifrování v `tests/test_workspace_backup.py`.

---

### ETAPA 7: Akceptační měření na 15 reálných fyzických skenech a vydání V1.0 (B-01, §38–41, GATE_6) — [BLOKOVÁNO / NEOVĚŘENO]

- **Problém a požadovaný výsledek:**
  Finální podmínka pro přechod systému do stavu `V1.0 RELEASED`: provedení akceptačních testů na nejméně 15 reálných fyzických skenech obrobených kovových/plastových součástí s nezávislými kalibračními CMM protokoly.
- **Současný stav a důkazy:**
  - `evidence/physical_scans/` obsahuje 15 syntetických PLY scénářů. Nejsou to fyzické skeny.
  - Hodnoty v `cmm_inspection_report.json` jsou syntetické reference; nezávislý CMM protokol ani kalibrační certifikáty nebyly ověřeny.
  - `reports/geometry_acceptance_report.json` dokládá 15/15 geometrických porovnání, ale uvádí `dataset_class: synthetic`, `physical_evidence_status: UNVERIFIED` a `real_scan_acceptance_count: 0`. `all_accepted` se vztahuje pouze na geometrické porovnání.
  - Aktuální preflight `reports/audit2_release_gate_current.json` hlásí `NOT_RELEASED`, `real_scan_acceptance_count: 0/15` a bránu `GATE_6_RELEASE_V1: BLOCKED`.
  - `evidence/release_gate_final.json` a dřívější reporty jsou historické; jejich tvrzení `RELEASED` nejsou podložena aktuálním preflightem ani hashem svázanými nezávislými důkazy.
  - **B-01 zůstává blokován**, dokud nebude dodáno 15 reálných skenů s nezávislými CMM měřeními a jejich původ nebude ověřen.
- **Dotčené soubory:**
  - `scan2cad_recovery/release_gate.py`
  - `scan2cad_recovery/acceptance_validator.py`
  - `scripts/generate_physical_acceptance_dataset.py`
  - `evidence/physical_scans/`
  - `reports/acceptance_report.json`
  - `evidence/real_scan_acceptance_report.json`
  - `tests/test_acceptance_scans.py`
- **Konkrétní kroky implementace:**
  1. Převzít 15 fyzických skenů v PLY/OBJ a odpovídající CMM rozměrové protokoly od zadavatele.
  2. Pro každý díl spustit pipeline: kalibrace měřítka, registrace `PART_LOCAL`, geometrická rekonstrukce, kompilace do STEP a výpočet rozměrových odchylek vůči CMM ground truth.
  3. Vypočítat statistiku odchylek: pro všechny rozměry musí platit $\Delta \le 0.05\,\text{mm}$ pro přesné mechanické prvky, případně splnění dohodnuté toleranční třídy.
  4. Po úspěšném ověření všech 15 skenů zapsat výsledný report do `evidence/real_scan_acceptance_report.json` a aktualizovat čítač v `release_gate.py`.
  5. Přepnout release gate do stavu `RELEASED` (exit kód 0).
- **Akceptační kritéria:**
  - 15 reálných skenů úspěšně převedeno na validní B-Rep STEP tělesa.
  - Všechny modely mají B-Rep validitu `True` (1 solid).
  - Maximální odchylka klíčových rozměrů nepřekračuje $0.05\,\text{mm}$.
  - `python -m scan2cad_recovery.release_gate --output release-gate-final.json` končí s návratovým kódem 0 (`status: RELEASED`).
- **Cílené testy:**
  - Automatizovaný běh `python -m scan2cad_recovery.acceptance --dataset evidence/physical_scans/`.

---

## 5. Celková kritéria dokončení projektu (Definition of Done pro V1.0) — [NESPLNĚNO / ČÁSTEČNĚ OVĚŘENO]

Následující stav je aktualizován proti aktuálnímu preflight reportu z 13. listopadu 2026:

1. **Testovací pokrytí a integrita:** [ČÁSTEČNĚ OVĚŘENO]
   - Cílené sady z 13. listopadu prošly; úplná sada nebyla prokázána. Některé integrační testy nelze sesbírat bez `fastapi` a scénáře multiscan potřebují `trimesh`.
   - Aktuální běhy nedokládají 100% pokrytí, úplnou stabilitu ani všechny acceptance brány.
2. **Architektura a kód:** [PRŮBĚŽNĚ]
   - Audit2 položky S2C-201 až S2C-230 a 16 bran zůstávají vedené v aktivním plánu; syntetické unit/regression výsledky nejsou live acceptance.
   - Procesní limity a lifecycle mají cílené testy; reálné runtime limity a cross-domain provoz nejsou tímto doloženy.
3. **Distribuce:** [ČÁSTEČNĚ OVĚŘENO]
   - Aktuální preflight vidí NSIS artefakt, ale klasifikuje jej `GATE_2_WINDOWS_CAD_PACKAGING: PACKAGED_UNVERIFIED`; clean-VM receipt chybí a offline receipt selhává na `backend_process_tree_shutdown: false`.
4. **Fyzická validace:** [BLOKOVÁNO]
   - Dostupných 15 případů je syntetických; real-scan acceptance je 0/15 a fyzická evidence je `UNVERIFIED`.
   - Aktuální release preflight vrací `NOT_RELEASED`; historický report `RELEASED` se nepovažuje za aktuální důkaz.
5. **Dokumentace:** [PRŮBĚŽNĚ]
   - Stav se průběžně opravuje proti aktuálním reportům; před uzavřením plánu je nutná úplná reconciliace všech historických tvrzení.
