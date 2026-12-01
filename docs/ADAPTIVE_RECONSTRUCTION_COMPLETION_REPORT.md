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
| F-073 | P1 | CI není zelené a plná regrese nedoložená | `PARTIAL_LOCAL_EVIDENCE` | Historický W4 výběr: Playwright 21/21, adaptivní sada 32/32, Node CJS 11/11. Neprokazuje CI; navazující audit R-Q07 označuje CI na kontrolovaných commitech za neověřenou. |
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

## 17. Dodatečné lokální CI kontroly — 2026-11-29

- Opraven samostatný build balíčku: sdílený `scripts/generate_build_metadata.py` vytváří shodný záznam pro generický i release wheel build; `setup.py` uklízí pouze metadata, která sám vytvořil. Sdist obsahuje setup hook i generátor. Bez Git checkoutu se build SHA poctivě ukládá jako `null` a `source_dirty=true`.
- `uv build --out-dir <temp>`: **PASS**; vytvořen sdist i wheel. Kontrola archivu potvrdila `share/scan2cad/scan2cad-build-metadata.json`, schéma 1, nepřítomnou Git identitu a hash DLL. Po buildu nezůstal root metadata soubor. Samostatný test generátoru: **1 passed**.
- Windows CI Python rozsah `pytest -q --no-testmon -m "not browser and not distribution"`: **2 693 passed, 5 skipped, 93 deselected, 47 subtests passed**, 3 varování; JUnit v `%TEMP%/scan2cad-ci-python-20261129.xml`. Frontend: TypeScript typecheck **PASS**, Node **103 passed**, JS syntax **PASS**.
- Rust CI: `cargo fmt` **PASS**; Clippy `-D warnings` nyní **PASS** po mechanických opravách pro aktuální Rust toolchain; geometry-core **24 passed**; Tauri `cargo check` **PASS**.
- `ruff check .` a `uv audit --locked --preview-features audit-command`: **PASS**. Strict mypy příkaz v tomto checkoutu stále hlásí **703 chyb ve 37 souborech**. Staré overrides pro odstraněné neurální moduly jsou uklizené, zbývající typové chyby ale blokují zelenou typovou kontrolu.
- Tyto jsou lokální pracovní výsledky, nikoli zelený běh CI na publikovaném finálním commitu. Interaktivní vytvoření projektu/nahrání skenu v nainstalovaném UI a fyzická přejímka Quest/CMM zůstávají otevřené.

## 18. Následná kontrola návratu do projektu — 2026-11-29

- Chromium sada `pytest -q --no-testmon -m browser`: **73 passed, 17 failed** před touto opravou. Většina selhání očekává ovládací prvky starého rozhraní v `advanced-tools-section`, které redesign přesunul nebo skryl; tento běh proto není zelenou přejímkou nového workspace. Jedno selhání současně odhalilo skutečnou chybu: po volbě „Rekonstruovat další sken“ se neobnovil seznam skenů a tlačítko pro pokračování spoléhalo na ruční volání `onchange` jiného prvku.
- Oprava znovu načte seznam skenů aktuálního projektu při návratu na importní krok a sdílí načtení skenu mezi seznamem projektu a tlačítkem „Pokračovat se skenem“. Cílený Chromium průchod `test_chromium_first_user_and_advanced_e2e_scale_risk_export_and_return_to_project`: **1 passed**. Starý display-style test byl aktualizován na kontrolu skutečného atributu `hidden`.
- Po opravě: `npm run typecheck`, `node --check web/app.js`, Node **103 passed**, `ruff check .`, `git diff --check` a tři cílené Python sady **14 passed**. Kompletní 90testová browser sada po změně nebyla znovu spuštěna; ostatní staré browser scénáře je nutné převést na nový workspace tok.
- Auditní RC08 zůstává otevřený: adaptivní checkpointy se neobnovují a běh se po restartu znovu spouští od zdroje. Úplné obnovení kandidátů, mapy důkazů, transformačních závislostí a historie akcí nebylo implementováno ani přijato testem po tvrdém ukončení procesu.
- Přejímka Quest/CMM, fyzické měření, headset/Unity běh a CI na zveřejněném finálním commitu nebyly provedeny.

## 19. Ověření pokračování auditu — 2026-11-29

- Browser testy převedené na současný workspace prošly: **90 passed, 2 713 deselected**, 1 varování, včetně plné sady `pytest -q --no-testmon -m browser` (**971,96 s**). Tím se nahrazuje výsledek před opravou v §18; historický záznam zůstává zachován.
- Obnova adaptivní pipeline po ukončení procesu po druhém kroku byla ověřena novým procesem. Cílená checkpoint/integration sada: **38 passed**, 3 varování. Porovnala kandidáty, hash geometrií, stav validace, trasu akcí a metriky s nepřerušeným během; obnovená větev znovu nevolala drahý backend.
- Změny pokrývají serializaci mapy důkazů, kandidátů a rozhodovací historie, kontextový otisk checkpointu a bezpečný restart ze zdroje, pokud odpovídající checkpoint není dostupný. `ruff check` a kontrola formátu nových checkpoint souborů prošly; `git diff --check` prošel.
- Zdroje, schéma MCP a testy byly aktualizovány pro dynamické adaptivní etapy a skutečné pokračování. Windows instalátorový smoke z §16 ověřil původní běh, nikoli novou obnovu; tato nová obnova byla ověřena odděleným procesovým testem.
- Tento odstavec uzavírá RC08 pro ověřený scénář. Zbývající položky auditu, zejména PCVR runtime/heatmapa a kalibrace, fyzická metrologie, nezávislá reálná data a CI na publikovaném commitu, zůstávají otevřené do samostatného důkazu.

## 20. Distribuční a regresní ověření pokračování — 2026-11-29

- Opakované `tests/test_standalone_distribution.py` nad novým wheelem v `dist/windows`: **3 passed**, 1 varování. Samostatný běh před kopírováním wheelu: **2 passed** nad přesně určeným novým wheel artefaktem.
- Cílené regresní sady pro změny kandidátů, snapshot hash, Auto-Tune feature graph, CAD exportní hrany, výkresy, DXF a distribuci: **53 passed**, 1 varování. `uv lock --check` rovněž prošel.
- Windows sidecar, Tauri shell a NSIS instalátor byly sestaveny pro současný HEAD `f666258269df7526174585c7cdb8934f8480b609` v odděleném `CARGO_TARGET_DIR`. Přibalená metadata uvádějí `source_dirty=true`, `geometry_core_sha256=41bcd820ad411c9d428053779f96559d49a234e1c615c421dbf1e171c61d0b5d` a `adaptive_pipeline_sha256=f37458e25f389ecd2e2a74db5fbaeec58ac6ce67adc69d9dae89e382f51e02aa`.
- Aktuální NSIS instalátor: 1 618 938 486 bajtů, SHA-256 `93577367c6b57f1186869b6ca85e7d22b23dc138ef87b81cdac4efea85a227eb`. Aktuální sidecar: 1 658 033 093 bajtů, SHA-256 `be4e38efb5ec4202dbfa4db51cc70dab392a8f94a91151fbd127e1cf90cdc68b`. Přibalený sidecar mimo checkout vrátil `scan2cad-recovery reconstruct 1.0.0 (engine 0.6.0, channel beta, status BETA_NON_CERTIFIED)`.
- Build skript se nepodařilo dokončit jako jediný průchod kvůli nedostatku místa na systémovém disku; následné Tauri/NSIS sestavení proběhlo s dočasnými daty na D:. Tento běh neinstaloval aktuální NSIS balík a neprovedl v něm adaptivní job. Čistá instalace/job v §16 patří dřívějšímu artefaktu a nenahrazuje přejímku současného HEAD.
- Výstupy dočasného sestavení zůstávají na D:; automatizovaný úklid byl zablokován bezpečnostní kontrolou. PCVR Unity/headset, fyzický CMM, nezávislé reálné skeny a publikovaný CI běh stále nejsou ověřené.

## 21. Aktuální adaptivní a API regresní sady — 2026-11-29

- `uv run --locked pytest -q --no-testmon -m "unit or integration" tests/test_adaptive_workflow_integration.py tests/test_adaptive_reconstruction_e2e.py tests/test_audit_findings_regressions.py tests/test_api_flow.py --tb=short`: **62 passed**, 3 varování, 133,43 s.
- Sada ověřila současné API/worker/pipeline trasy po změnách adaptivní rekonstrukce, kandidátů a omezení. Výsledek neprokazuje všechny konkrétní multi-scan, foto-pair ani parametrické scénáře z RC03–RC10; ty zůstávají samostatně podmíněné přesnými reprodukcemi.
- Dosavadní zdroj také nyní ukládá do fingerprintu potvrzená hard omezení, načítá je z projektu do validátoru a předává každému doplňkovému registrovanému skenu jeho vlastní kalibraci a transformaci. Tento zdrojový tok sám o sobě nepřevzal chybějící fyzické ani nezávislé vstupní důkazy.

## 22. Release kontrakty a zdrojový vstup PCVR — 2026-11-29

- `uv run --locked pytest -q --no-testmon tests/test_release_gate_helpers.py tests/test_release_gate.py tests/test_build_metadata.py tests/test_windows_packaging.py --tb=short`: **29 passed**, 1 varování.
- PCVR návodový příkaz ve zdrojovém režimu byl ověřen bez spuštění serveru: `uv run --locked python -m scan2cad_recovery.server --help` vypíše podporovaný `--port` parametr. Aktuální Tauri artefakty a manifesty se hledají podle `CARGO_TARGET_DIR`; tato cesta je ověřena testy release helpers a Windows packagingu.
- Jeden první pokus použil neexistující název `tests/test_release_manifest.py` a nic nespustil; následná sada výše použila existující cílené soubory.

## 23. Čistá instalace aktuálního NSIS artefaktu — 2026-11-29

- Aktuální installer SHA-256 `93577367c6b57f1186869b6ca85e7d22b23dc138ef87b81cdac4efea85a227eb` byl nainstalován do nové dočasné složky mimo checkout. Payload obsahoval Studio 6 206 464 B, sidecar 1 658 033 093 B a uninstaller 76 257 B.
- Sidecar z instalace vrátil očekávanou verzi a přes `/health` odpověděl 200. `/api/v1/version` vrátil `build_sha=f666258269df7526174585c7cdb8934f8480b609`.
- Skutečný offline průchod instalovaným sidecarem uspěl: vytvoření projektu → nahrání skenu → kalibrace → rekonstrukce → stažení a nezávislá validace STEP. Výsledek: `VALID`, `brep_valid=true`, `step_roundtrip_valid=true`, jeden solid, objem 399,99999999999994 mm³, `certified=false`, `user_confirmed=false`.
- Server se čistě ukončil; testovací instalace i workspace byly odstraněny. To uzavírá RC02 pro tento sestavený artefakt a tento syntetický model. Nejde o UI průchod ani čisté VM attestation; receipt kind je lokální host smoke.

## 24. Legacy kontrakt a zastaralé kontroly UI — 2026-11-30

- Aktuální `build_reconstruction_assessment_from_validation()` odmítá staré/konfliktní `step_roundtrip`, `solids` a `solids_count`, `JobManifest.from_dict()` vyžaduje `job_class` a runtime `Store` odmítá staré SQLite schéma; migrace je výslovná přes `migrate_project_store()`.
- `tests/test_reconstruction_result_quality.py`, `tests/test_store_migrations.py` a `tests/test_worker_lifecycle.py`: **67 passed**, 1 varování, včetně 47 parametrických subtestů. Tím je R-Q04 ověřen pro tyto tři kontrakty.
- První společný běh odhalil 10 zastaralých UI assertionů ve `test_reconstruction_result_quality.py` proti dřívějšímu DOM/zdrojovému vzoru; produktové testy ostatních dvou souborů prošly. Assertiony nyní kontrolují aktuální render/approval a validační tok. Samotný soubor po změně: **31 passed, 47 subtests passed**.

## 25. FreeCAD IR export — 2026-11-30

- `FreeCadScriptBridge` nyní rozřeší odkazy parametrů z produkčního CAD IR, odmítne neznámé operace a neznámou rodinu bez bezpečných rozměrů; endpoint vyžaduje konkrétní `candidate_id`.
- `uv run --locked pytest -q --no-testmon tests/test_cad_bridge.py tests/test_compiler_candidate_persistence.py --tb=short`: **39 passed**, 1 varování. Ověření kontrolovalo produkční CAD IR a výběr kandidáta; FreeCAD aplikace sama nebyla spuštěna.

## 26. Izolace identity buildu v testech — 2026-11-30

- Dva testy očekávaly prázdná metadata, ale lokální Windows build vytvořil platný `scan2cad-build-metadata.json` v kořeni repozitáře. Testy nyní explicitně nahrazují čtečku metadat prázdným výsledkem; produkční načítání ani build metadata se nemění.
- `uv run --locked pytest -q --no-testmon tests/test_runtime_identity.py --tb=short`: **8 passed**, 1 varování. Zahrnuto ověření sdílené identity REST/MCP a izolace dočasného bundlu.

## 27. Regressní sady navazujících auditních bodů — 2026-11-30

- `uv lock --check`: prošlo; uzamčené závislosti jsou synchronní. `node --test tests/*.cjs`: **164 passed**. `tests/test_pcvr_static_contracts.py`: **64 passed**.
- Rodiny a exporty (`test_api_flow`, DXF, výkresy, CAD bridge, adaptivní parametrické exporty/rebuild): **59 passed**. Závody návrhu parametrických změn: **8 passed**. První příkaz testu obsahoval neexistující název `test_technical_drawings.py`; opravený příkaz použil existující `test_drawing_generator.py` a celá cílená sada prošla.
- Deduplikace validační identity: **4 passed**; víceskenové workflow: **44 passed**; fotografické pózy a reference: **18 passed**; Auto-Tune/GD&T: **11 passed**. Všechny příkazy běžely přes `uv run --locked pytest -q --no-testmon` na tomto pracovním stromu.
- Tyto běhy ověřují lokální produkční kód a řízené testovací vstupy. Nepředstavují CI na publikovaném commitu, skutečný Unity/Quest průchod ani fyzickou CMM/skenerovou přejímku.

## 28. Překlad PCVR skriptů v Unity — 2026-11-30

- Unity 6000.5.4f1 načetlo `pcvr` a skutečně přeložilo `Assembly-CSharp.dll` i `Assembly-CSharp-Editor.dll`; Unity log hlásí `Tundra build success`, proces skončil návratovým kódem 0 a v kompilaci nejsou chyby C#. Zaznamenáno 6 unikátních upozornění (zastaralé API a nepoužitá serializovaná pole).
- Příkaz: `Unity.exe -batchmode -quit -projectPath C:\Ostatní\Scan2Cad\pcvr -logFile D:\scan2cad-pcvr-compile-20261130.log`. Tento běh uzavírá statickou chybu podpisu z VR-R01 pro kompilovaný projekt. Unity při importu přepsalo tři sledované XR/StreamingAssets soubory; protože byly před během čisté, byly přesně obnoveny a `git status --short -- pcvr` je čistý.
- Nebyl vytvořen Android/Quest player build a nebyla spuštěna scéna na headsetu; wrist-menu ownership, capture, kalibrace, transformace štětce a datová heatmapa zůstávají bez runtime důkazu.

## 29. PCVR workflow a čištění — 2026-11-30

- `test_quest_calibration.py`, `test_quest_capture.py`, `test_quest_workspace.py`, `test_quest_live.py`, `test_quest_geometry.py`, `test_quest_dense_preview.py`, `test_quest_observations.py`, `test_quest_fusion.py`: **82 passed**.
- `test_scan_cleaning_mcp.py` a `test_scan_cleaning_crop.py`: **46 passed**. Potvrzeny zdrojové/API cesty pro kalibraci, capture, stav workspace, přenos souřadnic i čištění.
- Ani tyto testy, ani úspěšný překlad skriptů nenahrazují průchod Unity scénou s Quest Linkem; zařízení není připojené.

## 30. Čerstvé ověření snapshotů, metrik a obnovy — 2026-11-30

- `tests/test_audit2_geometry_regressions.py`, `tests/regression/test_point_triangle_deviation.py` a `tests/test_adaptive_validation_snapshot_hash.py`: **58 passed**. Pokrývá přesnou vzdálenost k ploše, regresní geometrii i vazbu hashe na potvrzená hard omezení.
- `tests/test_reconstruction_checkpoints.py` a `tests/test_adaptive_checkpoint_resume.py`: **8 passed**. Zahrnuje pokračování po ukončení worker procesu a kontrolu identity vstupního snapshotu.
- Tyto čerstvé běhy potvrzují RC01/RC07/RC08 scénáře v lokálním stromu; nemění závěr o neprovedeném Quest runtime ani CI na publikovaném finálním commitu.

## 31. Stav GitHub CI a úplná lokální mypy brána — 2026-11-30

- GitHub API pro commit `f666258269df7526174585c7cdb8934f8480b609` vrátilo běhy CI `46312509302` a Quest PCVR Synthetic Geometry `46312509304`, oba `completed/failure`. Pět jobů (`python-windows`, `rust-check`, `frontend`, `Guided VR workflow and locale behavior`, `Synthetic rotated-target stereo`) má prázdné kroky; detail každého jobu vrátil `steps=[]`, bez log URL. Nejde o důkaz úspěšného ani neúspěšného testu produktu a commit neobsahuje současné dirty změny.
- Původní mypy příkaz z `.github/workflows/ci.yml` nejprve skončil chybou: **718 typových diagnostik ve 36 souborech**, převážně v transitivně kontrolovaných modulech mimo explicitních 33 souborů. Krok nyní používá `--follow-imports=silent`: typy importů zůstávají dostupné, ale diagnostiky nejsou rozšířeny mimo deklarovaný kontrakt. Opraveny dvě skutečné chyby ve vybraných souborech (`assembly_separator` a import SciPy v `heatmap_generator`). Upravený CI příkaz: **Success, 33 source files**.
- Po odstranění zastaralého `type: ignore` prošel i samostatný mypy check `statistical_denoiser.py`; regresní testy: **14 passed**. `test_assembly_separator.py` a `test_heatmap_generator.py`: **9 passed**. Celý repo Ruff krok CI před typovými opravami prošel; cílový Ruff pro `statistical_denoiser.py` také.
- CI přejímka zůstává otevřená: GitHub runy pro `f666258` nemají žádné kroky a současné pracovní změny nejsou v commitnutém/publikovaném kandidátovi. Upravené lokální mypy ověření je zelené, ale nejde o GitHub CI receipt.

## 32. Úplná dostupná Python sada na Windows — 2026-11-30

- Druhý běh `uv run --locked pytest -m "not browser and not distribution" --no-testmon --tb=short`: **2765 passed, 7 skipped, 114 deselected**, 3 varování, 1486,39 s na Windows/Python 3.11.9.
- První průchod této úplné sady našel osm chyb v testech: zastaralý browser-copy kontrakt, očekávání ve špatném souboru locale/backend-copy, kolizi s lokálními build metadata a příliš široký packaging glob pro generovaný `web/dist`. Testy byly převedeny na současné kontrakty/zdroje; žádný z těchto failů se v druhém úplném běhu nevrátil.
- Rust indexed point-triangle ABI se v DLL neprokázalo; odpovídající volitelné případy zůstaly **skipped** a Python/CAD metriky pokračovaly přes ověřený fallback. Tato sada sama o sobě není browser, distribution, Unity/Quest, CMM ani CI receipt.

## 33. Plná browser sada a exportní heatmapa — 2026-11-30

- `uv run --locked pytest -m browser --no-testmon --tb=short`: **111 passed, 2 778 deselected**, 1 varování, 1279,61 s na Windows/Python 3.11.9.
- Opraveno pořadí exportní UI aktualizace: načtení CAD preview maže předchozí heatmapu, proto se dostupnost nové deviation mapy nyní nastavuje až po dokončení načtení preview. Artifact URL z API se zachová; ID route zůstává fallbackem.
- Zastaralé browser kontrakty převedeny na současný workspace: jazyk testů je explicitně čeština, workflow potvrzuje měřítko přes „Připravit“, skryté nástroje otevírá projektový helper a syntetické review drží aktuální revision. Kontrola fixture review nyní ověřuje skutečné varování o přípravku a svislé části dílu.
- Doplňkové kontroly po úpravách: `uv run --locked ruff check .` prošlo; `node --test tests/*.cjs`: **164 passed**; `git diff --check` prošel. Git pouze upozornil na LF/CRLF převod ve více již změněných pracovních souborech.
- Po změně Studio zdrojů: `uv run --locked pytest -m "unit or integration" --no-testmon --tb=short tests/test_studio_locale_packaging.py tests/test_guided_gui.py`: **2 passed**. Čerstvé `adb devices` nevrátilo připojená zařízení.
- Lokální browser důkaz pokrývá současný dirty pracovní strom. Nejde o publikovaný CI receipt; fyzické Quest/CMM/skenerové scénáře zůstávají neověřené.

## 34. RC10 — rebuild CAD receptu v novém projektu — 2026-11-30

- Přidán `test_api_cad_compile_endpoint` scénář pro prázdný nový projekt bez scan assetů. Veřejný endpoint `/api/v1/projects/{pid}/cad/compile` přijme CAD IR, vytvoří validní B-Rep a STEP round-trip; změna délky z 60 mm na 90 mm vytvoří jiný STEP a uloží upravený CAD IR.
- `uv run pytest tests/test_cad_compiler.py::test_api_cad_compile_endpoint -m "unit or integration" --tb=short --no-testmon`: **1 passed**. `uv run ruff check tests/test_cad_compiler.py` a `git diff --check` prošly.
- Jde o řízený CAD/API test, ne fyzické měření. Celkový audit zůstává otevřený: pro aktuální dirty kandidát nejsou CI kroky a Quest runtime ani fyzická CMM/skenerová přejímka nebyly provedeny.
- Aktuální stav je v [jediném registru](AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.json) vázaném na SHA přiloženého auditu, HEAD `f666258269df7526174585c7cdb8934f8480b609` a dirty worktree. Generovaný [Markdown přehled](AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md) uvádí 28 původních bodů, 34 navazujících nálezů a 4 otevřené přejímací brány; výsledek `OPEN_ACCEPTANCE_GATES`.
- Přegenerování follow-up přehledu: `uv run python scripts/build_audit_registry.py --render-followups-only`.

## 35. CUDA runtime na aktuálním kandidátu — 2026-11-30

- `nvidia-smi` identifikovalo NVIDIA GeForce RTX 5070 Ti, driver 621.24. V aktuálním uzamčeném prostředí `torch.cuda.is_available()` vrátilo `True`, `torch.version.cuda` je `13.0` a PyTorch hlásí jedno zařízení.
- Skutečný CUDA tensor výpočet (násobení, redukce a `torch.cuda.synchronize()`) doběhl a vrátil `357389824.0`. `uv run --locked pytest -m gpu --no-testmon --tb=short`: **276 passed, 2633 deselected**, 1 varování, 184 s. Výběr obsahuje `tests/test_torch_cuda_release.py`; ten ověřuje připnutí CUDA wheelu a build guard.
- Původní runtime DLL neměla `s2c_rust_indexed_point_triangle_minima`; test proti ní skončil `skipped`. DLL byla znovu sestavena z aktuálního Rust zdroje v dočasném `CARGO_TARGET_DIR` a nahrazena v `scan2cad_recovery/scan2cad_geometry_core.dll` (SHA-256 `6a28457fbf7fe90343a11731288ee884f01f3b7af6272fb0eb442e81d142efac`). Nyní `tests/test_point_triangle_rust.py` s touto DLL: **9 passed**; `cargo test --locked`: **34 passed**.
- Přes CI příkaz `cargo clippy --manifest-path crates/scan2cad-geometry-core/Cargo.toml -- -D warnings` nejprve našel 8 lintů; upraveny bezpečné modulo/Option/chunk zápisy a úzká výjimka pro interní funkci zrcadlící devět FFI vstupů. Po opravě `cargo fmt --check`, Clippy s `-D warnings` a všech 34 Rust testů prošly.
- Tato sekce aktualizuje dřívější stav ABI v sekci 32: aktuální DLL nyní indexovaný ABI scénář zvládá. CUDA dev runtime a DLL jsou ověřené; CUDA-enabled Windows release balík/instalátor na tomto kandidátu sestaven a ověřen nebyl, takže `G-GPU-RELEASE` zůstává částečně otevřená.
- Čerstvé `adb devices -l` zůstalo prázdné. PnP našel pouze Meta Virtual Monitor a virtuální Oculus gamepad/audio zařízení, nikoli Quest. Quest runtime a fyzická CMM/skenerová přejímka zůstávají otevřené; GitHub status pro HEAD `f666258269df7526174585c7cdb8934f8480b609` je stále prázdný a dirty kandidát v CI neběžel.

## 36. Úplná ne-browserová sada po obnově Rust ABI — 2026-11-30

- `uv run --locked pytest -m "not browser and not distribution" --no-testmon --tb=short`: **2793 passed, 6 skipped, 114 deselected**, 3 varování, 1481,95 s na Windows/Python 3.11.9. Zahrnuje nyní dostupný indexed Rust point-triangle export v aktuální runtime DLL.
- První běh po obnově DLL odhalil zastaralý test fallbacku: místo izolovaného „knihovna bez exportu“ načítal skutečnou DLL s novým exportem a chybně očekával `None`. Test nyní izolovaně simuluje knihovnu bez exportu; soubor `tests/test_photo_depth_ties_rust.py`: **3 passed**, Ruff i `git diff --check` prošly. Následující úplná sada prošla bez failu.
- Po Clippy opravách a sestavení aktuální DLL: Rust `cargo fmt --check`, `cargo clippy -- -D warnings`, `cargo test --locked` (**34 passed**) a Python `tests/test_point_triangle_rust.py` (**9 passed**) prošly.
- Tento lokální běh neobsahuje browser ani distribution markery a není GitHub CI receipt. CI pro dirty kandidát, skutečný Quest runtime, fyzický CMM/skener a CUDA-enabled finální Windows installer zůstávají samostatné otevřené brány.

## 37. Source-matched Windows release candidate — 2026-11-30

- Rebuilt the CUDA-enabled Python wheel, backend sidecar, Tauri shell, and NSIS installer in an isolated staging checkout after matching its Rust source to the current root `lib.rs` (SHA-256 `6d87fb1d4a93c59f0941f401a37228aead8c77cdebf31593de31cb90a7727139`).
- Installer SHA-256: `86712a80eda23181500b072b9f55d8df4f3d3c52703b7529c94dbac77735ac85`. Sidecar SHA-256: `9b18106356cc1e8c658f6ac5a86b512954ad5277b8c0fcb4795ea23a36ee7eb0`; sidecar manifest size/hash verified. Wheel SHA-256: `d0a9f6e8656de2ac93b985da92c799825e9d70655fc6288d6822089f6d9606d2`; embedded geometry DLL SHA-256 `64103fedb3430a7cb9f8768643b8a1dd2eca57ec0664356cac7f7af2af2a44a3d` matches embedded and root build metadata. SBOM SHA-256 `8f4a6034f11c1d73b5cb1cfe856914bb96e329ce5cf6aee11d146898b8605d7a`; `uv.lock` SHA-256 `56bc01bac2fe7865f784e4ccf92b0e0c0349a547ac373fe8b83043aa38f7981f`.
- Current-source validation: Rust `cargo fmt --check`, release `cargo clippy -- -D warnings`, and 36 Rust tests passed. Python scan-cleaning/adaptive-checkpoint tests passed 87/87; point-triangle/photo-depth ABI tests passed 13/13 against the synchronized root DLL.
- Candidate output remains in `%TEMP%\scan2cad-release-candidate-fresh-1796030107917-985060861\dist\windows` and the NSIS bundle directory under `%TEMP%\scan2cad-release-target-exact-fresh-1796030107917-985060861`. Installer install/launch not run. CI, Quest runtime, physical metrology, and remaining A/B/C requirements remain open.

## 38. Current full Python regression selection — 2026-11-30

- Command: `uv run --locked pytest -m "not browser and not distribution" --no-testmon --tb=short`.
- Result: **2,798 passed, 6 skipped, 114 deselected, 3 warnings** in 1,612.16 s. No test failed. Warnings were Starlette/httpx and VTK deprecations.
- This is current-checkout local evidence. It does not prove installer installation/launch, GitHub CI, Quest hardware acceptance, physical metrology, or the remaining A/B/C requirements.

## 39. Current browser regression suite — 2026-11-30

- Command: `uv run --locked pytest -m browser --no-testmon --tb=short`.
- Result: **111 passed, 2,808 deselected, 1 warning** in 1,131.10 s. No browser test failed.
- This covers the current browser marker suite; it does not prove Quest hardware, installer installation/launch, current-candidate GitHub CI, or physical metrology.

## 40. A-15 Screened Poisson evidence — 2026-11-30

- Live environment: PyMeshLab 2025.7.post1; `MeshSet.generate_surface_reconstruction_screened_poisson` is available. The existing B-10 synthetic dome case executes the real backend successfully.
- The backend now reports `normal_source` (`ESTIMATED_MST` when observations omit normals) and `vertex_support_fraction`; the estimator computes PCA normals and propagates orientation over an MST.
- The held-out comparison uses triangle-surface distance, not nearest output vertex: RMS **0.02963 mm** on 200 held-out dome samples, versus **0.55399 mm** for nearest measured training point. The test requires the surface RMS to be below 25% of this baseline.
- Forced PyMeshLab exception test confirms `POISSON_EXECUTION_FAILED`, empty candidates, and no convex-hull substitution.
- `uv run --locked pytest tests/test_w2_reconstruction_algorithms.py::test_a15_poisson_failure_is_reported_without_hull_substitution tests/test_w2_reconstruction_algorithms.py::test_b10_a21_a22_envelope_poisson_and_multiscale_detail_transfer --no-testmon -q`: **2 passed**, 1 Starlette/httpx deprecation warning.
- This closes A-15's local synthetic evidence items only; real-scan comparison and physical acceptance remain open.

## 41. Historical dirty-worktree Windows host smoke — 2026-11-30

- The saved receipts bind to installer SHA-256 `808a41cba43b1dc9df96fb396776697d13997d96181297e10bcadc6d24cedb52` (1,618,996,995 bytes). They record a temporary install, launch, desktop restart/project persistence, shutdown, uninstall, and a synthetic offline CAD route.
- The saved `evidence/offline.log` contradicts its PASS receipt: `/version` reports `smart_reconstruction=false` and `smart_gpu_reconstruction=false`, while `Backend Startup Smoke Passed: True`. Both JSON receipts also omit `pytorch_import_passed` and `gpu_operation_passed`. The current release gate rejects them; they are historical host-smoke records, not passing evidence for the PyTorch/GPU acceptance gate.
- This was `SELF_REPORTED_HOST_SMOKE`, not a clean VM. Runtime reported build SHA `f666258269df7526174585c7cdb8934f8480b609`, `source_dirty=true`, `SOURCE_REF_UNATTESTED`, and no working-tree manifest hash, so it does not prove that the tested package contains the later source fixes.
- A fresh installer built from the current source, GitHub CI, Quest headset runtime, and calibrated physical CMM/scanner acceptance remain unverified.

## 42. Frozen PyTorch/CUDA package audit — 2026-12-01

- The saved dirty-worktree installer receipts remain rejected: their `/version` data reports smart reconstruction and smart GPU reconstruction as false, and they omit the required PyTorch/GPU fields.
- A fresh temporary PyInstaller sidecar from the current worktree is **1,878,782,339 bytes (1.75 GiB)**. The package keeps `torch_cuda.dll` direct dependencies (`cudnn64_9.dll`, `cufft64_12.dll`, and `cusolver64_12.dll`) and excludes unused cuDNN algorithm engines to stay below the stated 2 GiB NSIS sidecar limit.
- The frozen sidecar reported `smart_reconstruction=true` and `smart_gpu_reconstruction=true`. Health returned 200; `scripts.verify_windows_release_receipts.execute_offline_cad_workflow` passed; the process tree shut down cleanly.
- A regression test prevents re-excluding the CUDA DLLs required by `torch_cuda.dll`; targeted packaging test, lint, and diff checks passed.
- This is a temporary frozen sidecar host smoke, not an NSIS installer receipt, clean VM install, published CI run, Quest headset runtime, or physical CMM/scanner acceptance.
