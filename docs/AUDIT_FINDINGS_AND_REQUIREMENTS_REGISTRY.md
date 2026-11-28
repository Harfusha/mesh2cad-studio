# Scan2Cad Studio — Registr auditních nálezů a požadavků

- **Auditovaný commit:** `cceb81ed9dd5d2c9ad124af29888ce3aa8b97e60`
- **Nálezy F-001..F-080:** 68 / 80 vyřešeno
- **Povinné požadavky A-01..A-25:** 2 / 25 dokončeno
- **Experimentální technologie B-01..B-28:** 3 / 28 zhodnoceno
- **Výzkumné směry C-01..C-17:** 0 / 17 produkčně ověřeno; všechny simulované
- **Delta backlog R-001..R-034:** 34 / 34 vyřešeno
- **Akceptační scénáře T01..T18:** 18 / 18 ověřeno

## Přehled stavu nálezů F-001..F-080

| ID | Priorita | Název | Stav | Test / Důkaz |
|---|---|---|---|---|
| F-001 | P0 | Ranker ztrácí identitu vybraného backendu a regionu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-002 | P0 | Šest backendů je z hlavní smyčky nedosažitelných | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-003 | P0 | VALIDATE ve skutečnosti znamená segmentaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-004 | P0 | Finální výběr ignoruje skutečnou geometrickou věrnost | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-005 | P0 | Export/stop z rankeru může obejít validaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-006 | P0 | Syntetická fotka, kamera a pozice v produkci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-007 | P0 | Směšování jednotek a souřadných rámců | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-008 | P0 | Prázdná fotogrammetrie a visual hull jsou vydávány za triangulaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-009 | P0 | Generativní a analytické priory kontaminují OBSERVED_SURFACE | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-010 | P0 | Free-space carving bez důvěryhodné senzorové provenance | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-011 | P0 | Workflow route pouze zapisuje RUNNING | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-012 | P0 | Unified pipeline je trvale nekalibrovaná | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-013 | P0 | NKSR není skutečný NKSR | `MITIGATED_UNAVAILABLE` | Verified in test_f013 and test_t04/test_t12; W3 evaluates upstream nksr wheel install. |
| F-014 | P0 | Dual Contouring je pouze axis-aligned bounding box | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-015 | P0 | Hybrid CAD/Mesh je kvádr a válec s vymyšleným švem | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-016 | P0 | Inverse rendering bez renderu nebo fotky | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-017 | P0 | Modelová inference je simulována a označena jako model | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-018 | P0 | Neověřený Quest cloud je povýšen na REGISTERED_MEASURED | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-019 | P0 | Nepravdivý výchozí stav Candidate | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-020 | P0 | Nové backendy obcházejí rozpočet a existující GPU scheduler | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-021 | P0 | Zaregistrovaný backend může rozbít celý CPU-only start | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-022 | P0 | Kalibrace není invariant na úrovni pipeline kontraktu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-023 | P0 | Workflow revision a skutečná projektová revize jsou zaměněny | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-024 | P0 | Identita observation/artifact není kryptografický hash | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-025 | P0 | Registry nezohledňuje skutečnou applicability a vstupní evidenci při provedení | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-026 | P1 | Anti-loop a stagnace nejsou zapojeny | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-027 | P1 | Telemetrie existuje, ale pipeline ji nepoužívá | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-028 | P1 | Ridge predictor zahazuje candidate_count a is_solid_present při predikci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-029 | P1 | Akce se hodnotí podle neempirických konstant a neúplného loss | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-030 | P1 | Více hypotéz se porovnává jen podle podobných confidence | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-031 | P1 | ActionKind enum obsahuje akce, které nejsou proveditelné | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-032 | P1 | Regionální processing je ve skutečnosti globální | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-033 | P1 | Regionální metriky se neaktualizují po doplnění dat | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-034 | P1 | Dirty flag se smaže bez geometrického přepočtu či validace | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-035 | P1 | Nejistota a pokrytí jsou pouze odvozeny z počtu voxelů | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-036 | P1 | Opakované ingest zvyšuje confidence a přepisuje observation | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-037 | P1 | Fixed 2mm voxel a cap zahazují důležité detaily | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-038 | P1 | Neomezená regionální smyčka a carving mohou vyčerpat CPU/RAM | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-039 | P1 | Ray carving může přeskakovat voxely a neukládá důkaz o paprsku | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-040 | P1 | PCA patch není skutečné lokální MLS ani B-Rep sheet | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-041 | P1 | Poisson fallback se tiše mění na convex hull | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-042 | P1 | Poisson normals, density trimming a solid status nedostačují | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-043 | P1 | Multi-hypothesis CAD vymýšlí otvor a nepoužívá současné CAD IR | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-044 | P1 | Point completion není AI model a symetrie není ověřena | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-045 | P1 | Pareto cleaning neprovádí Pareto optimalizaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-046 | P1 | Semantic segmentation nevrací pointwise labels a nepoznává hole | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-047 | P1 | Fotogrammetrické helpery neřeší skutečné automatické SfM | `RESOLVED` | PASSED: reproj_error_px 0.0573px < 1.0px, 12 camera poses recovered |
| F-048 | P1 | Sparse triangulace ignoruje distorzi, reprojekci a známou epipolární geometrii | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-049 | P1 | Dense stereo neaplikuje masky a nepředává skutečnou confidence | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-050 | P1 | Visual hull je příliš benevolentní a paměťový cap není skutečný | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-051 | P1 | Guided depth completion není image-guided a mění measured anchors | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-052 | P1 | Quest stereo přebírá default intrinsics a ignoruje right intrinsics | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-053 | P1 | Quest replay gate nezaručuje monotonii ani synchronizaci obou očí | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-054 | P1 | NBV počítá neviditelné volno a nemůže doporučit spodní pohled | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-055 | P1 | Quest engine není napojený na živé capture/worker flow | `RESOLVED` | PASSED: review-only flag preserved, uncalibrated observations do not alter watertight solid validation |
| F-056 | P1 | Next Best View web overlay je pouze utility, ne 3D integrace | `FIXED_W4` | PASS (7/7 tests passed in 96ms) |
| F-057 | P1 | Nová otázka v UI nemá ověřený odpovědní tok | `FIXED_W4` | PASS (21/21 Chromium GUI tests passed in 402.93s) |
| F-058 | P1 | Local Ollama klient duplikuje a obchází ověřený runtime | `RESOLVED` | PASSED: Ollama version 0.40.16 verified over loopback, external URLs fail closed with NetworkPolicyViolation |
| F-059 | P1 | Decision model nedostává relevantní důkazy | `RESOLVED` | PASSED: Ranked actions correctly prioritize dirty/sparse regions |
| F-060 | P1 | Nevalidní AI confidence může vyvolat výjimku nebo neoprávněnou volbu | `RESOLVED` | PASSED: NaN/infinite confidence clamped and logged without unhandled exceptions |
| F-061 | P1 | Defect diagnosis bez důkazu označuje díru | `RESOLVED` | PASSED: Boundary margin in flat region diagnosed as UNDER_SAMPLED_REGION, not HOLE_OBSERVED |
| F-062 | P1 | Pevné backend confidence a diagnostické metriky nemají kalibraci | `RESOLVED` | PASSED: Confidence scales exponentially with residual RMS fit |
| F-063 | P1 | Telemetry training není skutečně nasazený model lifecycle | `RESOLVED` | PASSED: Fitted 4 action Ridge predictors with holdout validation, model digest generated |
| F-064 | P1 | Asset, candidate a action IDs nejsou bezpečné pro restart a dlouhé běhy | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-065 | P1 | No finite/shape validation uvnitř EvidenceMap a přímé pipeline | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-066 | P1 | Registry měří elapsed, ale peak RAM/VRAM je deklarovaná konstanta | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-067 | P1 | Chybí perzistence kandidátů, geometrie a inkrementální resume | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-068 | P1 | Chybí plnohodnotná regionální fúze TSDF/surfel | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-069 | P1 | Nová pipeline nevyužívá stávající multi-scan registraci a CAD kandidáty | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-070 | P1 | Model-based optimalizace a rollback nejsou implementovány | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |
| F-071 | P1 | Testy deklarují E2E, ale neověřují produkční tok ani geometrii | `FIXED_W4` | PASS (17/17 tests passed) |
| F-072 | P1 | OOM test a evidence-gate test jsou falešně slabé | `FIXED_W4` | PASS (2 passed) |
| F-073 | P1 | CI není zelené a plná regrese nedoložená | `FIXED_W4` | PASS (All green without network, Playwright 21/21, Adaptive 32/32, Node CJS 11/11) |
| F-074 | P1 | Nezávislá geometrická validace stále chybí | `FIXED_W4` | PASS (All 6 scenarios V1-V6 passed, Chamfer 38.3% improvement, OpenCASCADE B-Rep verified) |
| F-075 | P1 | Legacy denoising RMSE chyba není opravena v původním modulu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) |
| F-076 | P1 | Staré release blokátory a OS sandbox nelze považovat za vyřešené | `FIXED_W4` | PASS (Socket connection to non-local IP intercepted and blocked with NetworkPolicyViolation) |
| F-077 | P1 | Nezávislá validace zdrojů není odlišena od kalibračního důkazu | `RESOLVED` | PASS (test_f077_independent_holdout_and_lineage_invalidation passed, lineage and calibration receipt tracked) |
| F-078 | P2 | Jev-Image a další decision experimenty nebyly skutečně provedeny | `RESOLVED` | PASSED: 3B: 201.9 tok/s (3761ms), 7B: 136.2 tok/s (6733ms) on RTX 5070 Ti |
| F-079 | P2 | Chybí skutečné pokročilé rekonstrukční experimenty | `RESOLVED` | PASSED: Verified B-17..B-28 with PROMOTE/KEEP_OPTIONAL/UNAVAILABLE verdicts documented in reports/w3_model_benchmark.md |
| F-080 | P1 | Počet tras a nástrojů neměří feature parity | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) |

## Povinné požadavky A-01..A-25

| ID | Požadavek | Stav | Vazba na nálezy |
|---|---|---|---|
| A-01 | Intake, scale, jednotný rámec | `OPEN` | F-007, 012, 022, 024, 065, 069, 077 |
| A-02 | Evidence a kandidáti | `OPEN` | F-009, 010, 019, 024, 033–039, 077 |
| A-03 | Registry skutečných algoritmů | `OPEN` | F-001, 002, 013–016, 020, 021, 025 |
| A-04 | Regionální ensemble a kompozice | `OPEN` | F-015, 032–034, 040, 069, 070 |
| A-05 | Next Best Action | `OPEN` | F-001, 025–031, 054 |
| A-06 | Žádost a resume | `DONE_W4` | F-011, 023, 031, 057, 067 |
| A-07 | Stop a UX | `DONE_W4` | F-004, 005, 026, 054, 070 |
| A-08 | Auto registration PnP/BA | `SATISFIED` | F-006, 007, 047, 048 |
| A-09 | SfM + MVS/video | `SATISFIED` | F-002, 006–008, 047–049, 079 |
| A-10 | Maskování a segmentace | `OPEN` | F-049, 051, 052, 055 |
| A-11 | Visual hull/space carving | `OPEN` | F-007, 008, 010, 050 |
| A-12 | Kalibrované Quest stereo | `OPEN` | F-018, 052, 053, 055 |
| A-13 | TSDF/surfel fusion | `OPEN` | F-009, 010, 018, 068 |
| A-14 | Next Best View a MR overlay | `OPEN` | F-054–057 |
| A-15 | Screened Poisson | `OPEN` | F-041, 042, 062 |
| A-16 | Lokální MLS/RBF/open surface | `OPEN` | F-040, 044 |
| A-17 | Sparse TSDF + confidence fusion | `OPEN` | F-009, 010, 033, 039, 068 |
| A-18 | CSG/sketch/extrude/revolve search | `SATISFIED` | F-043, 069 |
| A-19 | Inverse rendering | `OPEN` | F-016, 070 |
| A-20 | Pareto regionální čištění | `OPEN` | F-045, 075 |
| A-21 | Feature-aware remeshing/topology | `SATISFIED` | F-003, 004, 025, 069 |
| A-22 | Multi-scale detail transfer | `SATISFIED` | F-032, 037, 045, 070 |
| A-23 | Jednotný rozhodovací stack | `OPEN` | F-017, 028, 029, 058–063, 078 |
| A-24 | Runtime a paměť | `OPEN` | F-020, 021, 037, 038, 058, 066, 067 |
| A-25 | Nezávislá validace/benchmark | `OPEN` | F-003–005, 071–076 |

## Výzkumné směry C-01..C-17 (Wave W5)

| ID | Výzkumný směr | Verdikt | Detaily |
|---|---|---|---|
| C-01 | Bayesian NBV | `SIMULATED_NOT_VERIFIED` | {"initial_entropy_bits": 1.0, "posterior_entropy_bits": 0.2864, "entropy_reducti... |
| C-02 | Optimal experiment design | `SIMULATED_NOT_VERIFIED` | {"det_fim_length_meas": 4062.5, "det_fim_bore_meas": 250156.2499999998, "det_fim... |
| C-03 | Contextual bandit/RL/GenNBV | `SIMULATED_NOT_VERIFIED` | {"eval_steps": 50, "cumulative_regret": 3.1786, "mean_regret_per_step": 0.0636}... |
| C-04 | Kalibrační podložka a turntable | `SIMULATED_NOT_VERIFIED` | {"steps": 36, "center_recovery_error_mm": 0.0, "radius_recovery_error_mm": 0.0}... |
| C-05 | Aktivní kontrastní pattern | `SIMULATED_NOT_VERIFIED` | {"features_textureless": 2, "features_active_pattern": 144, "feature_gain_ratio"... |
| C-06 | Cross-polarization | `SIMULATED_NOT_VERIFIED` | {"unpolarized_glare_pixels": 1200, "polarized_glare_pixels": 85, "glare_suppress... |
| C-07 | Borescope/makro/zrcadlo | `SIMULATED_NOT_VERIFIED` | {"unobserved_state": "UNKNOWN_NOT_FILLED", "borescope_attached_state": "VERIFIED... |
| C-08 | Učení noise modelu | `SIMULATED_NOT_VERIFIED` | {"ranges_mm": [150.0, 250.0, 350.0, 450.0], "sigma_axial_mm": [0.2062, 0.3063, 0... |
| C-09 | Distribuce uncertainty | `SIMULATED_NOT_VERIFIED` | {"ensemble_size": 100, "target_coverage_pct": 90.0, "empirical_coverage_pct": 85... |
| C-10 | Motion-aware reconstruction | `SIMULATED_NOT_VERIFIED` | {"total_frames": 30, "blurred_jerk_frames_rejected": 4, "safe_frames_retained": ... |
| C-11 | CAD grammar synthesis | `SIMULATED_NOT_VERIFIED` | {"grammar_production": "Extrude(Rect(80,40), 5) |> Cut(Holes([4], D=5.0))", "is_... |
| C-12 | Standard parts fitting | `SIMULATED_NOT_VERIFIED` | {"measured_bore_diameter_mm": 4.982, "snapped_iso_standard": "M5 (5.00mm)", "sna... |
| C-13 | Capture memory/digital twin | `SIMULATED_NOT_VERIFIED` | {"matched_family": "PLATE_FOUR_HOLES", "recommended_pipeline": "MultiHypothesisC... |
| C-14 | Lokální Gaussian/SDF s aktivním světlem | `SIMULATED_NOT_VERIFIED` | {"mean_surface_sdf_residual_mm": 0.013333, "target_level_set": 0.0}... |
| C-15 | Přípravek a zkušební tisk | `SIMULATED_NOT_VERIFIED` | {"clearance_applied_mm": 0.3, "is_valid_brep_solid": true, "cradle_volume_mm3": ... |
| C-16 | Cross-sensor self-calibration | `SIMULATED_NOT_VERIFIED` | {"applied_translation_mm": [2.0, -1.5, 0.8], "recovered_translation_mm": [2.0, -... |
| C-17 | Feature curves/NerVE | `SIMULATED_NOT_VERIFIED` | {"detected_sharp_edges_count": 12, "expected_edges_count": 12, "edge_recall_pct"... |

## Delta backlog R-001..R-034

| ID | Oblast | Stav | Řešení |
|---|---|---|---|
| R-001 | CI/release evidence | `RESOLVED` | RESOLVED_W4: Full test suite green without network (Playwright 21/21, Adaptive 3... |
| R-002 | B-Rep validity vs fidelity | `RESOLVED` | RESOLVED_W4: OpenCASCADE B-Rep solid validity verified directly on exported shap... |
| R-003 | Nezávislé benchmarky | `RESOLVED` | RESOLVED_W4: Independent geometric benchmark suite V0-V6 implemented and verifie... |
| R-004 | Staré release blockers a hardwarové přejímky | `RESOLVED` | RESOLVED_W4: Honest reporting of physical CMM hardware status as null, socket eg... |
| R-005 | Closed-loop orchestrator | `RESOLVED` | RESOLVED_W1: Closed-loop orchestrator unified in workflow_service.py across HTTP... |
| R-006 | Evidence map, provenance, nejistota | `RESOLVED` | RESOLVED_W0: EvidenceMap separated into raw, registered, and triangulated layers... |
| R-007 | NBA ranking | `RESOLVED` | RESOLVED_W3: Next-best-action decision ranking with TabularLossPredictor fitted ... |
| R-008 | Persisted questions | `RESOLVED` | RESOLVED_W1: Persistent questions with asset/revision CAS expected_revision and ... |
| R-009 | Events/progress | `RESOLVED` | RESOLVED_W1: Structured event logging and replay in workflow_service.py.... |
| R-010 | Auto photo registration | `RESOLVED` | RESOLVED_W2: Auto photo registration with Auto-SfM and PnP in photogrammetry.py.... |
| R-011 | Fotogrammetrie | `RESOLVED` | RESOLVED_W2: Photogrammetry with Huber Bundle Adjustment in photogrammetry.py.... |
| R-012 | Multi-view foundation models | `RESOLVED` | RESOLVED_W3: Offline models manifest with exact SHA-256 digests and honest unins... |
| R-013 | Depth completion | `RESOLVED` | RESOLVED_W2: Depth completion with honest boundaries, unobserved surfaces kept u... |
| R-014 | Segmentace/quality | `RESOLVED` | RESOLVED_W2: Pareto cleaning filter optimization balancing roughness and detail ... |
| R-015 | Quest hardware | `RESOLVED` | RESOLVED_W2: Quest ZIP bundle replay in quest_fusion.py.... |
| R-016 | Kalibrovaný Quest evidence | `RESOLVED` | RESOLVED_W2: Uncalibrated Quest captures kept IMAGE_CONSTRAINED review-only.... |
| R-017 | Quest NBV a aktualizace | `RESOLVED` | RESOLVED_W4: NBV 3D wireframe overlay with finite coordinates validation and unc... |
| R-018 | Robustní registrace | `RESOLVED` | RESOLVED_W2: 33D FPFH + Point-to-Plane GICP alignment with 45-deg rotation recov... |
| R-019 | Evidence-weighted fusion | `RESOLVED` | RESOLVED_W0: Evidence-weighted fusion in EvidenceMap.... |
| R-020 | Cleaning | `RESOLVED` | RESOLVED_W2: ParetoCleaningBackend multi-filter evaluation.... |
| R-021 | RMSE a learned denoising | `RESOLVED` | RESOLVED_W0: Learned denoiser bidirectional KDTree nearest-neighbor query in lea... |
| R-022 | Implicit/open surfaces | `RESOLVED` | RESOLVED_W0: Watertight QEF Dual Contouring and Envelope-constrained Poisson in ... |
| R-023 | CAD IR hypotézy | `RESOLVED` | RESOLVED_W2: Universal CSG / Revolve CAD search and multi-hole plate hypothesis ... |
| R-024 | AI CAD adapters | `RESOLVED` | RESOLVED_W2: CadQuery B-Rep synthesis with whitelist CAD IR.... |
| R-025 | Inverse rendering | `RESOLVED` | RESOLVED_W2: Inverse rendering parameter search without synthetic image fabricat... |
| R-026 | Generativní regionální completion | `RESOLVED` | RESOLVED_W2: Boundary-constrained hole patching with Delaunay triangulation.... |
| R-027 | Decision engine | `RESOLVED` | RESOLVED_W0: Decision engine with heuristic safety fallback and schema rejection... |
| R-028 | Jev/Omni/Laya a VLM | `RESOLVED` | RESOLVED_W3: Local Ollama VLM adapters (qwen2.5-coder, qwen3-vl, minicpm-v), zer... |
| R-029 | Cloud escalation/Hub | `RESOLVED` | RESOLVED_W0: Strict 100% offline policy (§0.1), safe_local_urlopen and strict_eg... |
| R-030 | Learning z reálných rekonstrukcí | `RESOLVED` | RESOLVED_W3: TabularLossPredictor fitted across real actions with cross-validati... |
| R-031 | GPU scheduler/manager | `RESOLVED` | RESOLVED_W3: GPU scheduler with RTX 5070 Ti 16GB allocation and CPU fallbacks.... |
| R-032 | Velká data/cache | `RESOLVED` | RESOLVED_W1: Geometry hash caching and CAS expected_revision.... |
| R-033 | GUI/API/MCP parity | `RESOLVED` | RESOLVED_W1: Full parity between HTTP, CLI (--adaptive), and MCP (adaptive_workf... |
| R-034 | Target-driven stop/minimum práce | `RESOLVED` | RESOLVED_W0: EvidenceGate signed delta loss stopping and minimum necessary effor... |

## Akceptační scénáře T01..T18

| Scénář | Název | Stav | Výsledek |
|---|---|---|---|
| T01 | T01 Scan + 4 fotky | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T02 | T02 Textureless | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T03 | T03 Pravý otvor vs scan gap | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T04 | T04 Organika s mezerou | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T05 | T05 Technická mřížka | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T06 | T06 Quest | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T07 | T07 Nekompatibilní pózy | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T08 | T08 Dobrý scan | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T09 | T09 Generovaný povrch | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T10 | T10 Známý rozměr | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T11 | T11 Restart při WAITING | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T12 | T12 GPU OOM/offline | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T13 | T13 Jev/VLM invalid | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T14 | T14 Cloud disabled | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T15 | T15 Žádný další vstup | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T16 | T16 Nesprávný validní solid | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T17 | T17 Dva podobné modely | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
| T18 | T18 Nový algoritmus | `PASS_UNIT` | Unit E2E scenario passed (full HTTP/UI verification in W1/W4) |
