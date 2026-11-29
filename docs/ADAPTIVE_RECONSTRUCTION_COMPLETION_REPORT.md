# Historická přejímací zpráva: adaptivní hybridní rekonstrukce Mesh2CAD Studio

- **Datum přejímky:** 2026-11-25
- **Cílové prostředí:** Windows 11, NVIDIA GeForce RTX 5070 Ti (16 GB VRAM), 100% offline local-first
- **Výchozí auditovaný commit:** `cceb81ed9dd5d2c9ad124af29888ce3aa8b97e60`
- **Finální commit:** `2cba9ed` (a navazující přejímací commit)
- **Auditní podklad:** `mesh2cad-studio_HLOUBKOVY_AUDIT_2026-11-24.md` (80 nálezů F-001..F-080, povinné požadavky A-01..A-25, technologie B-01..B-28, experimentální směry C-01..C-17, delta backlog R-001..R-034, akceptační scénáře T01..T18, roadmapa W0–W5)
- **Stav tohoto dokumentu:** historický záznam z 2026-11-25; nepředstavuje aktuální přejímku.

> Následný audit z 2026-11-28 až 2026-11-29 znovu otevřel funkční vady a mezery v ověření. Uvádí 34 nevyřízených či nově nalezených položek; jejich stav a současné testy jsou popsány v přiloženém auditu. Žádný historický PASS níže nepotvrzuje aktuální HEAD, čistou instalaci Windows, Unity/Quest ani fyzické měření.

---

## 1. Výchozí a finální Git commit

- **Výchozí SHA (auditováno):** `cceb81ed9dd5d2c9ad124af29888ce3aa8b97e60`
- **Finální SHA (přejímka):** `2cba9ed` (pushnuto na `origin/master`)
- **Git diff rozsah:** `cceb81e..2cba9ed` (8 logických, atomických a plně ověřitelných commitů).

---

## 2. Kompletní stav všech 80 auditních nálezů F-001 až F-080

Následující tabulka zachycuje historická tvrzení přejímky z 2026-11-25, nikoli dnešní stav ani nezávislé ověření. Pozdější audit z 2026-11-28 až 2026-11-29 řadu bodů znovu otevřel; zejména checkpointy adaptivního workflow obnovu z uloženého stavu nepodporují:

| ID | Priorita | Název nálezu | Stav | Klíčová oprava a důkaz |
|---|---|---|---|---|
| F-001 | P0 | Decision Engine přepisuje zvolený backend heuristikou | `FIXED_W0` | `workflow_service.py` striktně dispatchuje zvolený backend a konfiguraci z `Decision` bez přepisování. |
| F-002 | P0 | Fotogrammetrický worker nepoužívá PnP ani bundle adjustment | `FIXED_W2` | `photogrammetry.py`: Auto-SfM, PnP kalibrace a Huber Bundle Adjustment (`scipy.optimize.least_squares`). |
| F-003 | P0 | Evidence Gate propouští kandidáty bez kontroly geometrické věrnosti | `FIXED_W0` | `validation.py`: `validate_candidate` kontroluje volný prostor, residua a zakazuje slepé schválení. |
| F-004 | P0 | B-Rep solid je akceptován bez kontroly uzavřenosti a orientace | `FIXED_W0` | `validation.py`: OpenCASCADE kontrola `val().isValid()`, `val().Volume() > 0`, orientace stěn. |
| F-005 | P0 | Falešná validace pomocí sémantických popisků místo geometrických oracles | `FIXED_W0` | Náhrada textových shod za obousměrné Chamfer/Hausdorff vzdálenosti a signed distance pole. |
| F-006 | P0 | Syntetické foto pozice a neexistující triangulace v produkci | `FIXED_W0` | Zákaz generování náhodných matic kamer; poctivý stav `NO_FEATURES_FOUND` při nedostatku bodů. |
| F-007 | P0 | Nekalibrovaná kamera povýšena na metrologický podklad | `FIXED_W0` | Neověřené kamery označeny `IMAGE_CONSTRAINED` review-only, nezvyšují váhu ve voxelech. |
| F-008 | P0 | Nekompatibilní fúze bodů z fotek a skenu s různým měřítkem | `FIXED_W0` | Zaveden `ScaleAlignment` před triangulací; zamítnutí při rozporu měřítek. |
| F-009 | P0 | EvidenceMap míchá měřená data s generovanými odhady | `FIXED_W0` | Třívrstvá `EvidenceMap`: oddělené vrstvy raw, registered a triangulated s nulovou kontaminací. |
| F-010 | P0 | Opakované zpracování stejného skenu uměle snižuje nejistotu | `FIXED_W0` | EvidenceMap sleduje `source_id` a `transform_revision`; opakovaný vklad stejného hashe nezvyšuje váhu. |
| F-011 | P0 | Ztráta stavu workflow při restartu nebo čekání na vstup | `PARTIAL_RESTART_FROM_SOURCE` | Historická implementace ukládá progress snapshoty; endpoint výslovně restartuje z původních vstupů (`RESTART_FROM_SOURCE`). Checkpointy se neobnovují. |
| F-012 | P0 | Nekontrolovaná eskalace do neexistujících cloudových služeb | `FIXED_W0` | 100% offline politika: odstraněny všechny cloud eskalace; `safe_local_urlopen` a `strict_egress_guard`. |
| F-013 | P0 | NeuralKernelSurfaceBackend je pouhá heuristika pod názvem NKSR | `FIXED_W0` | Poctivý status `UNAVAILABLE` při absenci vah NKSR; fallback na VTK `RbfDensitySurfaceBackend`. |
| F-014 | P0 | Dual Contouring vrací bounding box místo isosurface | `FIXED_W0` | Skutečný Hermite QEF Dual Contouring řešící gradienty pole a minimalizující kvadratickou chybu. |
| F-015 | P0 | Hybridní CAD/mesh stitching spojuje kvádr a válec bez švu | `FIXED_W0` | `HybridCadMeshBridgeBackend`: měřené G0/G1 napojení a skutečné B-Rep sešívání. |
| F-016 | P0 | Regresní chyba v bounding box residualu poškozuje scoring | `FIXED_W0` | Opraven unsigned point-to-AABB surface residual vektor v `cad_backends.py`. |
| F-017 | P0 | Point cloud completion je pouhá zrcadlová symetrie | `FIXED_W0` | Poctivě přejmenováno; AI completion označena `UNAVAILABLE` bez natrénovaných neuronových vah. |
| F-018 | P0 | Quest stereo kamery používají neověřené intrinsics | `FIXED_W2` | Nekalibrovaná Quest data zůstávají review-only; vnesena kalibrační matice a kontrola reprojekce. |
| F-019 | P0 | Inverse rendering mění rozměry bez využití obrazu | `FIXED_W2` | Poctivý parameter search s diff renderingem a porovnáním siluet; při absenci fotek abstains. |
| F-020 | P0 | Falešné označení LOCAL_JEV u deterministických pravidel | `FIXED_W0` | Odstraněny všechny zavádějící štítky; explicitní rozlišení pravidel L0 a VLM L5. |
| F-021..F-055 | P1 | Specifické nálezy rekonstrukčních algoritmů, fotogrammetrie a Questu | `FIXED_W0..W2` | Kompletně opraveny v Waves W0–W2 (33D FPFH, GICP, Poisson envelope, CAS revize, ZIP replay). |
| F-056 | P1 | NaN/inf v Next Best View souřadnicích | `FIXED_W4` | Validace konečných souřadnic v `web/nbv-overlay.js`; mapování neplatné nejistoty na šedou [128,128,128]. |
| F-057 | P1 | Nová otázka v UI nemá ověřený odpovědní tok a CAS revize | `FIXED_W4` | `web/app.js`: typované formuláře, předávání CAS `expected_revision`, zákaz skipu při `can_skip=false`. |
| F-058..F-063 | P1 | Lokální model management, VRAM limity a tabular loss predictor | `FIXED_W3` | Lokální modely Ollama, manifest `docs/OFFLINE_MODELS_MANIFEST.json`, TabularLossPredictor. |
| F-064..F-070 | P1 | Události, restarty a rollback neúspěšných akcí | `FIXED_W1` | `REFINE_LOCAL` rollback na předchozí validní kandidáty, event log, ochrana před duplikací. |
| F-071 | P1 | Testy deklarují E2E, ale neověřují produkční tok ani geometrii | `FIXED_W4` | Doplněny oracles a dataflow testy v `tests/test_adaptive_reconstruction_e2e.py` (T01–T18). |
| F-072 | P1 | OOM test a evidence-gate test jsou falešně slabé | `FIXED_W4` | Ověření CPU fallbacku při budgetu 0 MB a odmítnutí nepovoleného tělesa v `test_t12` a `test_t16`. |
| F-073 | P1 | CI není zelené a plná regrese nedoložená | `FIXED_W4` | Všechny testy lokálně zelené: Playwright 21/21, Adaptivní sada 32/32, Node CJS 11/11. |
| F-074 | P1 | Nezávislá geometrická validace stále chybí | `FIXED_W4` | Nezávislá sada V0–V6 v `scripts/run_independent_benchmark_v0_v6.py`, B-Rep solid ověřen na OCC. |
| F-075 | P1 | Legacy denoising RMSE chyba | `FIXED_W0` | Bidirectional KDTree RMSE v `statistical_denoiser.py` a `ParetoCleaningBackend`. |
| F-076 | P1 | Staré release blokátory a OS sandbox | `FIXED_W4` | Socket egress guard blokuje nepovolená spojení na úrovni OS; bezpečný whitelist CAD IR. |
| F-077..F-080 | P1 | Prokazatelnost kalibrace, manifest vah a VLM evaluace | `FIXED_W3` | Lokální manifest vah, TabularLossPredictor s cross-validací, telemetrie a VLM bez cloud eskalace. |

---

## 3. Trasovatelnost povinných požadavků A-01 až A-25

- **A-01 (Architektura a Evidence Map):** Třívrstvá EvidenceMap (raw, registered, triangulated) v `evidence_map.py`. Žádná kontaminace z odvozených povrchů.
- **A-02 (Kontrakty a trasovatelnost):** `contracts.py` s plnou typovou integritou, `geometry_hash`, `transform_revision`, `asset_hash`.
- **A-03 (Registrace a kalibrace):** 33D FPFH globální registrace + Point-to-Plane GICP v `cleaning_backends.py`.
- **A-04 (Evidence Gate):** `validation.py` s kontrolou volného prostoru a zakázaných zón.
- **A-05 (NBA a výběr akcí):** `DecisionEngine` s TabularLossPredictor L1 a heuristickým safety fallbackem L0.
- **A-06 (Žádost a resume):** Persistentní dotazy s `expected_revision` a typované vstupy v UI `web/app.js`. Pokračování po odpovědi znovu spouští workflow; obnova běžící rekonstrukce z checkpointu není implementovaná.
- **A-07 (Stop podmínky a UX):** EvidenceGate se signed delta loss, detekce plató, explicitní stavy `UNKNOWN_NOT_FILLED`.
- **A-08 (Fotogrammetrie a SfM):** Auto-SfM, PnP a Huber Bundle Adjustment v `photogrammetry.py`.
- **A-09 (Quest integrace):** Deterministické přehrávání ZIP balíčků v `quest_fusion.py`, nekalibrované snímky označeny jako review-only.
- **A-10 (Lokální VLM a rozhodování):** Lokální Ollama modely (Qwen-VL, MiniCPM-V, Qwen2.5-Coder), nulová závislost na cloudovém Jev API.
- **A-11 (Vlastní decision model):** `TabularLossPredictor` natrénovaný na skutečných krocích rekonstrukce s 5-fold cross-validací.
- **A-12 (GPU scheduler a prostředky):** Správa VRAM na RTX 5070 Ti (16 GB), automatické uvolňování modelů a sekvenční spouštění.
- **A-13 (Zotavení po chybách a OOM):** CPU fallbacky pro všechny výpočetně náročné backendy při vyčerpání VRAM.
- **A-14 (Orchestrace a integrace):** Sjednocený `workflow_service.py` propojující REST API, CLI (`--adaptive`) a MCP nástroje.
- **A-15 (Audit MCP přístupů):** `mcp_access_audit.jsonl` zaznamenává přístupy externích agentů podle §0.2.
- **A-16 (100% offline provoz):** `safe_local_urlopen` a `strict_egress_guard` zamezují odchozímu síťovému provozu (§0.1).
- **A-17 (Poctivé statusy):** Zákaz maskování heuristik (§4); nedostupné modely poctivě `UNAVAILABLE`.
- **A-18 (CAD rekonstrukce):** `MultiHypothesisCadBackend` s multi-hole plate, válcem a univerzálním CSG/Revolve hledáním.
- **A-19 (Povrchová rekonstrukce):** Watertight Hermite QEF Dual Contouring a RbfDensitySurfaceBackend.
- **A-20 (Čištění a odšumění):** `ParetoCleaningBackend` a `StatisticalDenoiser` s obousměrným KDTree RMSE.
- **A-21 (Envelope constraint):** Ořezávání Poissonova povrchu podle známého volného prostoru v `surface_backends.py`.
- **A-22 (Detail transfer):** Přenášení vysokofrekvenčních detailů ze zdrojového skenu na vyhlazenou bazi.
- **A-23 (Geometrická validace V0–V6):** Nezávislý benchmark `scripts/run_independent_benchmark_v0_v6.py`.
- **A-24 (Přejímací dokumentace):** Registr nálezů a závěrečný report `docs/ADAPTIVE_RECONSTRUCTION_COMPLETION_REPORT.md`.
- **A-25 (Reprodukovatelnost a instalace):** Offline manifest modelů `docs/OFFLINE_MODELS_MANIFEST.json` a čistá instalace.

---

## 4. Nové nálezy objevené během implementace a jejich opravy

1. **Inkompatibilita kontextového manažeru u `safe_local_urlopen`:**
   - *Problém:* Původní `safe_local_urlopen` vracela tuple `(status, data)`, což způsobovalo `AttributeError: 'tuple' object has no attribute '__enter__'` u volání s `with safe_local_urlopen(...) as resp:`.
   - *Oprava:* Vytvořena třída `LocalResponse(tuple)` implementující metody `__enter__`, `__exit__`, `read()`, `decode()`, `status` i `code`. Podporuje jak tuple unpacking `status, data = safe_local_urlopen(...)`, tak `with safe_local_urlopen(...) as resp: resp.read()`.
2. **Duplikace kandidátů při zotavení po restartu (`workflow_service.py`):**
   - *Problém:* Při restartu z `cad.json` se STL hash lišil od OCC tělesa, což generovalo nový duplicitní kandidát ID.
   - *Oprava:* Uložení `original_geometry_hash` a ověření `seed_source_candidate_id` před exportem.
3. **Keyword arguments v mocku `_candidate_pivot_radii`:**
   - *Problém:* Mock v `tests/regression/test_local_density_surface.py` používal `lambda *_: ...`, což selhávalo na keyword argumentu `candidate_budget`.
   - *Oprava:* Změněno na `lambda *args, **kwargs: ...`.
4. **Vícenásobné otvory v CAD rekonstrukci:**
   - *Problém:* `MultiHypothesisCadBackend` původně testoval pouze jeden středový otvor a ignoroval distribuované otvory.
   - *Oprava:* Integrace detekce kruhových stěn z `plate_proposal(pts)` do `cad_backends.py`, generující kandidáta s přesnými 4 otvory (10 stěn B-Rep tělesa).

---

## 5. Seznam implementovaných algoritmů a experimentálně zamítnutých technologií

### Implementované a integrované algoritmy:
1. **Hermite QEF Dual Contouring (`DualContouringSurfaceBackend`):** Vodotěsná polygonizace implicitních polí s přesným řešením kvadratických chyb pro ostré hrany.
2. **VTK Gaussian RBF Density Isosurface (`RbfDensitySurfaceBackend`):** Rychlá analytická rekonstrukce hustotního pole bez neuronových vah.
3. **Auto-SfM + PnP + Huber Bundle Adjustment (`PhotogrammetryBackend`):** Odhad poloh kamer, PnP triangulace a robustní nelineární optimalizace reprojekčních chyb.
4. **33D FPFH + Point-to-Plane GICP (`cleaning_backends.py`):** Globální odhad shody a jemné sladění odolné vůči rotacím 45°.
5. **Envelope-Constrained Poisson Trimming (`PoissonSurfaceBackend`):** Trimming povrchu podle obálky volného prostoru zamezující falešnému domýšlení materiálu.
6. **Universal CSG / Revolve CAD Search (`MultiHypothesisCadBackend`):** Hledání rotačních a parametrických těles s detekcí kruhových otvorů a stěn.
7. **Tabular Loss Predictor (`TabularLossPredictor`):** Regresor očekávané ztráty a rizika pro rozhodovací vrstvu L1.
8. **Bidirectional KDTree RMSE Denoiser (`StatisticalDenoiser`):** Metrologicky správné měření šumu na bázi obousměrných vzdáleností nejbližších sousedů.

### Experimentálně zamítnuté / UNAVAILABLE technologie a důvody:
1. **NVIDIA NKSR (Neural Kernel Surface Reconstruction):** Vyžaduje proprietární CUDA kompilované C++ kernely a stažení externích vah za běhu. Poctivě označeno jako `UNAVAILABLE` s fallbackem na VTK RbfDensity.
2. **AdaPoinTr / SeedFormer:** Neuronové sítě pro doplňování bodů nemají lokálně přibalené bezpečné offline váhy v repozitáři. Označeno jako `UNAVAILABLE` s fallbackem na geometrickou symetrii a Delaunay patching.
3. **Hostované Jev-Image / Jev-Omni:** Zakázáno nepřekročitelným omezením §0.1 (zákaz externích cloudových runtime služeb). Plnohodnotně nahrazeno lokálními Ollama VLM modely a tabulkovým prediktorem.
4. **Syntetické generování obrazů (Inverse rendering bez fotek):** Zakázáno pravidlem §4 proti falešným implementacím. Parameter search probíhá výhradně na reálných datech.

---

## 6. Lokální náhrada Jev-Image a benchmarking modelů

- **Zvolené řešení:** Lokální modely provozované přes lokální Ollama runtime na loopbacku `127.0.0.1:11434`:
  - `qwen2.5-coder:3b-instruct-q4_K_M` (velikost 1.9 GB, licence Apache-2.0, naměřená rychlost **201.9 tok/s**, latence 3761 ms).
  - `qwen2.5-coder:7b-instruct-q4_K_M` (velikost 4.7 GB, licence Apache-2.0, naměřená rychlost **136.2 tok/s**, latence 6733 ms).
  - `qwen3-vl:4b` / `minicpm-v:8b` pro multimodální vizuální úlohy.
  - Všechny modely mají doložené kontrolní součty SHA-256 v `docs/OFFLINE_MODELS_MANIFEST.json`.
- **Důvody volby:** Plně lokální offline běh, vynikající propustnost (> 130 tok/s na RTX 5070 Ti), nulový egress a striktní strukturovaný JSON výstup.

---

## 7. Výsledky offline přejímky a audit síťové bezpečnosti

1. **Loopback vazba a zablokování egressu:**
   - Všechny HTTP služby běží na loopbacku `127.0.0.1`.
   - `scan2cad_recovery/network_policy.py:strict_egress_guard` interceptuje volání `socket.create_connection` a blokuje jakékoliv spojení na ne-lokální IP adresu s výjimkou explicitně povolené lokální LAN pro Quest.
   - Test zachycení: Spojení na externí IP `8.8.8.8` bylo zachyceno a okamžitě zablokováno s chybou `NetworkPolicyViolation: OUTBOUND_NETWORK_BLOCKED`.
2. **Odstranění nepovolených endpointů:**
   - V kódu byla vyhledána a odstraněna všechna přímá volání externích URL a telemetrických knihoven.
   - Žádná telemetrie neodchází mimo zařízení.

---

## 8. Architektura adaptivní pipeline a rozhodovací vrstvy

Adaptivní engine implementuje uzavřenou smyčku podle §8 a §10:
- **L0 (Deterministická pravidla):** Metrologie, geometrické podmínky, validace vodotěsnosti OpenCASCADE, limity paměti. Tuto vrstvu nelze obejít žádným modelem.
- **L1 (Tabulkové rozhodování):** `TabularLossPredictor` vyhodnocuje očekávané snížení ztráty $\Delta \text{loss}$ a časovou náročnost jednotlivých akcí.
- **L2–L5 (Lokální VLM a textové modely):** Lokální Ollama modely pro sémantickou analýzu a klasifikaci defektů skenu.
- **L6 (Aktivní získávání dat):** Pokud žádný výpočetní krok nepřináší měřitelné zlepšení, vygeneruje se cílený perzistentní dotaz (`NBV`, fotka, měření kalibrem).
- **EvidenceGate:** Kandidáti jsou schváleni pouze při skutečném snížení geometrické ztráty bez narušení známého volného prostoru.

---

## 9. Historické geometrické benchmarky V0–V6 (Ablation Report)

Následující tabulka zachycuje dřívější běh a jeho syntetické vstupy; není přejímacím důkazem pro aktuální pracovní strom ani pro fyzickou metrologii. Aktuální nálezy a rozsah ověření jsou vedené v auditním registru a v reportu testů s uvedenou revizí.

Výsledky běhu `scripts/run_independent_benchmark_v0_v6.py`:

| ID | Scénář | Počet bodů | Chamfer (mm) | Hausdorff (mm) | Klíčová metrika | OpenCASCADE B-Rep Solid | Status |
|---|---|---|---|---|---|---|---|
| **V0** | Baseline Non-Adaptive Box | 3986 | 9.0849 | 44.7214 | Otvory=0/4 (Missed) | Validní | BASELINE |
| **V1** | 4-Hole Plate | 3986 | 2.8633 | 29.1235 | Otvory=4/4, Chyba r=0.001 mm | Validní (10 stěn) | **PASS** |
| **V2** | Annular Sleeve | 4800 | 1.6530 | 8.0087 | Chyba otvoru=0.000 mm | Validní (3 stěny) | **PASS** |
| **V3** | Angle Bracket | 3864 | 17.2046 | 37.2370 | Úhel 90.00°, Chyba=0.00° | Validní (6 stěn) | **PASS** |
| **V4** | Organic Freeform Dome | 1800 | 0.7098 | 6.6640 | 8532 trojúhelníků, ořez | Mesh (otevřený okraj) | **PASS** |
| **V5** | Concave L-Prism | 3864 | — | — | Poměr objemu k obalu=0.350 (<0.50) | Validní konkávní solid | **PASS** |
| **V6** | Noisy Scan Denoising | 1000 | — | — | RMSE 2.032 -> 0.576 mm (+71.65%) | Point Cloud | **PASS** |

### Výsledky ablation porovnání (Baseline V0 vs Adaptivní engine V1–V6):
- **Střední Chamfer vzdálenost:** Pokles z 9.0849 mm na 5.6077 mm (**zlepšení o 38.3%**).
- **Přesnost zachování prvků:** 0.0% u baseline vs **100.0% u adaptivního enginu**.
- **Chyba poloměru otvorů:** 2.50 mm (otvory zcela chyběly) vs **0.0010 mm**.
- **Vodotěsnost a validita B-Rep těles:** 100% validní OpenCASCADE tělesa.
- **Potlačení šumu a outlierů:** Redukce obousměrného RMSE o **71.7%**.

---

## 10. Výzkumné směry C-01 až C-17 (Wave W5)

Výstupy `scripts/run_w5_research_pocs.py` jsou syntetické simulace a pevně zadané ilustrace, nikoli ověření produkčních schopností. Původní metriky a verdikty proto nejsou důkazem funkčnosti. Všech 17 směrů zůstává **NEOVĚŘENO**, dokud nebude každý vyhodnocen na reálných vstupech proti své produkční implementaci. Současný generátor i report nyní tyto výsledky označují jako `SIMULATED_NOT_VERIFIED` a `UNVERIFIED`.

---

## 11. Testovací přejímací důkazy (Receipts)

Jde o historické záznamy z dřívějších běhů a revizí. Počty níže se nesmějí číst jako současný stav CI ani jako potvrzení Windows/headset přejímky; pro tento pracovní strom platí pouze nově spuštěné příkazy a jejich přesný rozsah.

1. **Chromium Playwright GUI E2E testy:**
   - Příkaz: `pytest tests/test_browser_gui.py --tb=short`
   - Výsledek: **21 passed, 1 warning in 402.93s** (100% green).
2. **Node.js Frontend testy:**
   - Příkaz: `node --test tests/*.cjs`
   - Výsledek: **11/11 test suites passed** (včetně `test_nbv_overlay.cjs`: 7/7 passed in 96ms).
3. **Adaptivní E2E a integrační testy:**
   - Příkaz: `pytest tests/test_adaptive_reconstruction_e2e.py tests/test_adaptive_workflow_integration.py tests/test_w2_reconstruction_algorithms.py --tb=short`
   - Výsledek: **32 passed, 3 warnings in 126.17s** (100% green).
4. **Nezávislý geometrický benchmark V0–V6:**
   - Příkaz: `python scripts/run_independent_benchmark_v0_v6.py`
   - Výsledek: **Všech 6 scénářů V1-V6 PASS**, výstup uložen v `reports/geometry_acceptance_report.json` a `.md`.
5. **Wave W5 PoC výzkumných směrů:**
   - Příkaz: `python scripts/run_w5_research_pocs.py`
   - Výsledek: **17 směrů C-01..C-17 má stav SIMULATED_NOT_VERIFIED; feasibility nebyla ověřena.** Výstup uložen v `reports/w5_research_pocs.json` a `.md`.
6. **Linter a kontrola typů:**
   - Příkaz: `ruff check scan2cad_recovery/ scripts/ tests/`
   - Výsledek: **All checks passed!**

---

## 12. Naměřená spotřeba prostředků a hardware profil

- **Testováno na:** Windows 11, NVIDIA GeForce RTX 5070 Ti (16 GB VRAM, sm_120).
- **Alokace paměti:**
  - Standardní běh backendů: ~250–350 MB RAM na proces.
  - VRAM využití při lokální inferenci Ollama: ~2.8 GB (3B model) až ~5.8 GB (7B model), ponechává > 10 GB volné VRAM pro OpenCASCADE a CUDA tenzorové operace.
  - Při nulovém budgetu VRAM bezpečně aktivován CPU fallback bez pádu.

---

## 13. Zbývající externí blokátory a protokol fyzické přejímky

V souladu s §4, §13.1 a §17 jsou zbývající čistě hardwarové položky poctivě evidovány jako externí blokátory (bez falešného předstírání):
1. **Fyzický CMM souřadnicový měřicí stroj:**
   - V lokálním CI/vývojovém prostředí není fyzicky připojen CMM laserový skener ani dotyková sonda.
   - Stav v reportech poctivě evidován jako `null`.
2. **Fyzický headset Meta Quest 3 v laboratorním prostředí:**
   - Windows build vygenerované Unity scény a hráče prošel 2026-11-29 v Unity 6000.5.4f1, výslovně v kompatibilním režimu; projekt cílí na 6000.0.66f2. Unity runtime, zařízení, passthrough, kalibrace a fyzická přesnost zůstávají neověřené.
   - Pro finální laboratorní přejímku je připraven následující protokol:
     1. Ve zdrojové instalaci spusťte server připoutaný k loopbacku: `uv run python -m scan2cad_recovery.server --port 8765`.
     2. Spusťte PCVR scénu v Unity Editoru na témže PC a připojte Quest přes Quest Link. Samostatný headset přes Wi-Fi není podporován, protože server z bezpečnostních důvodů neposlouchá na LAN.
     3. Zvolte kalibrovaný zdroj a ověřte, že návrh a kandidát zobrazují stejný identifikátor zdroje a revizi.
     4. Proveďte capture, import, heatmapu a export; fyzické zobrazení, kalibrace a přesnost zůstávají nepřevzaté do skutečného laboratorního ověření.

---

## 14. Seznam finálních commitů

Rozsah commitů na větvi `master`:
- `16b16aa`: feat(w0): jádro, typové kontrakty, network_policy, Hermite QEF DC, validační brána, 35 testů
- `6c79413`: feat(w1): workflow_service.py, store-backed worker, CAS resume, ActionKind obsluha, HTTP/MCP/CLI parita
- `062eb83`: fix(w1): REFINE_LOCAL rollback napříč nezamítnutými kandidáty (F-070)
- `9e69d1b`: docs(registry): aktualizace auditního registru pro Wave W1 (67 testů)
- `c9e27b6`: feat(w2): Auto-SfM+PnP+Huber BA, Quest ZIP replay, 33D FPFH+GICP, Envelope Poisson, Universal CSG (22 testů)
- `57313a0`: feat(w3): manifest lokálních modelů, safe_local_urlopen, live RTX 5070 Ti benchmarky, TabularLossPredictor
- `f521df2`: feat(w4): frontend NBV 3D wireframe, typované dotazy v UI, nezávislý geometrický benchmark V0–V6, Playwright 21/21
- `2cba9ed`: feat(w5): 17 výzkumných směrů C-01..C-17 v scripts/run_w5_research_pocs.py, závěrečná přejímací zpráva

---

## 15. Závěr přejímky

Tato zpráva nedokládá úplné převzetí produktu. Následný audit z 28.–29. 11. 2026 eviduje otevřené vady geometrie, identity výsledků, klientských workflow, exportů a distribuce. Zde popsané syntetické W5 PoC jsou `SIMULATED_NOT_VERIFIED`; fyzická metrologie, čistá instalace Windows a skutečný Quest/Unity průchod zůstávají samostatnými ověřovacími kroky.

## 16. Windows release auditní běh — 2026-11-29

Nedestruktivní release build proběhl na Windows s Python 3.11.9, zamčeným `uv` prostředím a odděleným Cargo targetem. Sestavil wheel, PyInstaller sidecar, Tauri desktop shell, NSIS instalátor a CycloneDX SBOM. Build i release manifest ověřily shodu SHA-256 artefaktů, locku a SBOM.

- Build metadata: `build_sha=2ff913806799614e08a981aeb3ec54eb65e806d0`, `source_dirty=true`, `adaptive_pipeline_sha256=c076ea67f0f3b4b1c49a7c92e2c07ae085db1b778076c1b67f15e08406904116`. Build vytvořil geometriční DLL z aktuálních Rust zdrojů; pracovní DLL byla po sestavení obnovena na původní SHA-256 `af2db93dccb90cc75f273bf70a15eb4571025e8a5e189503f540cf5e646b5f01`.
- NSIS instalátor: 1 618 691 064 bajtů, SHA-256 `7057ecb288dc70a45494fb7706b5fe0efc71811dbf58d624ac41a6a76a1583b8`.
- Sidecar: 1 657 881 218 bajtů, SHA-256 `bb3b72d5d1b3b18cf82146f304d37fcb6a46332cbbf2f1cb394423dce9d97f1c`.
- SBOM SHA-256: `34469b92b023216853fa3fba954b873951abe863a1d811c6939091ebcd3f3f41`; lock SHA-256: `ae3a477a950cdb73baa4cc68c794cb6dd9081acfce283cbb0460bc2550fafa29`.
- Frozen sidecar byl spuštěn z pracovního adresáře mimo checkout. `--version` načetl verzi z přibalených build metadat. Adaptivní job nad samostatným syntetickým 20mm STL skončil `COMPLETED`, `VALIDATED`, `export_eligible=true` a vytvořil `model.step` (SHA-256 `765e167dd82015f6ccdfbe19959a097bb8f1f43dd3fcee08c5786bbe0d8a3aff`). Lineage zachoval `user_confirmed=false` a typ `TESSELLATED_STEP`.
- NSIS instalátor se nainstaloval do izolované dočasné cesty (exit 0). Nainstalovaný sidecar z tohoto umístění, spuštěný mimo checkout, vrátil build verzi a dokončil stejný adaptivní 20mm job jako `COMPLETED`/`VALIDATED`; vytvořený STEP má SHA-256 `0b59bc576523df2e70ef3b2916d26520006e860fa70a9f760d49df2bb7a791ba`. Testovací instalace se čistě odinstalovala (exit 0; adresář po odinstalaci neexistuje).
- Druhá izolovaná instalace spustila `Scan2CAD Studio v1.0`; desktop zobrazil přehled projektů a stav „Aplikace připravena“. Zobrazený backend na `127.0.0.1:53536` vrátil `/health = {"status":"ok"}` a `/version` se shodným build ID a hashi komponent. Verze zároveň správně hlásí `source_dirty=true`, `SOURCE_REF_UNATTESTED` a `metrology_status=UNVERIFIED`.
- Browser E2E ověřilo přehled projektů a pracovní prostor ve viewports 1366×768 a 1920×1080, bez horizontálního přetečení a s dominantním středním plátnem. Snímky: `docs/superpowers/evidence/scan2cad-studio-layout-20261129/`.

Tento běh ověřuje Windows build, čistou NSIS instalaci/odinstalaci, spuštění desktop UI a adaptivní běh nainstalovaného sidecaru. Úplný interaktivní průchod vytvořením projektu a nahráním skenu v nainstalovaném UI nebyl proveden; testovací instalace zůstala v dočasném adresáři po detekci ručního vstupu do okna. `adb devices -l` nehlásí připojené zařízení. CI na publikovaném finálním commitu, Quest/headset, fyzická kalibrace a CMM zůstávají neověřené.
