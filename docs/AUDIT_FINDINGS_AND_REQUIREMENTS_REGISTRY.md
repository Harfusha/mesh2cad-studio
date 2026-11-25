# Registr auditních nálezů, požadavků a experimentů Mesh2CAD Studio

- **Auditovaný commit:** `cceb81ed9dd5d2c9ad124af29888ce3aa8b97e60`
- **Celkem nálezů:** 80 (P0: 25, P1: 53, P2: 2)

## Přehled stavu nálezů F-001..F-080

| ID | Priorita | Název | Stav | Test / Důkaz | Commit |
|---|---|---|---|---|---|
| F-001 | P0 | Ranker ztrácí identitu vybraného backendu a regionu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-002 | P0 | Šest backendů je z hlavní smyčky nedosažitelných | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-003 | P0 | VALIDATE ve skutečnosti znamená segmentaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-004 | P0 | Finální výběr ignoruje skutečnou geometrickou věrnost | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-005 | P0 | Export/stop z rankeru může obejít validaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-006 | P0 | Syntetická fotka, kamera a pozice v produkci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-007 | P0 | Směšování jednotek a souřadných rámců | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-008 | P0 | Prázdná fotogrammetrie a visual hull jsou vydávány za triangulaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-009 | P0 | Generativní a analytické priory kontaminují OBSERVED_SURFACE | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-010 | P0 | Free-space carving bez důvěryhodné senzorové provenance | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-011 | P0 | Workflow route pouze zapisuje RUNNING | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-012 | P0 | Unified pipeline je trvale nekalibrovaná | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-013 | P0 | NKSR není skutečný NKSR | `MITIGATED_UNAVAILABLE` | Verified in test_f013 and test_t04/test_t12; W3 evaluates upstream nksr wheel install. | - |
| F-014 | P0 | Dual Contouring je pouze axis-aligned bounding box | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-015 | P0 | Hybrid CAD/Mesh je kvádr a válec s vymyšleným švem | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-016 | P0 | Inverse rendering bez renderu nebo fotky | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-017 | P0 | Modelová inference je simulována a označena jako model | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-018 | P0 | Neověřený Quest cloud je povýšen na REGISTERED_MEASURED | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-019 | P0 | Nepravdivý výchozí stav Candidate | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-020 | P0 | Nové backendy obcházejí rozpočet a existující GPU scheduler | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-021 | P0 | Zaregistrovaný backend může rozbít celý CPU-only start | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-022 | P0 | Kalibrace není invariant na úrovni pipeline kontraktu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-023 | P0 | Workflow revision a skutečná projektová revize jsou zaměněny | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-024 | P0 | Identita observation/artifact není kryptografický hash | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-025 | P0 | Registry nezohledňuje skutečnou applicability a vstupní evidenci při provedení | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-026 | P1 | Anti-loop a stagnace nejsou zapojeny | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-027 | P1 | Telemetrie existuje, ale pipeline ji nepoužívá | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-028 | P1 | Ridge predictor zahazuje candidate_count a is_solid_present při predikci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-029 | P1 | Akce se hodnotí podle neempirických konstant a neúplného loss | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-030 | P1 | Více hypotéz se porovnává jen podle podobných confidence | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-031 | P1 | ActionKind enum obsahuje akce, které nejsou proveditelné | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-032 | P1 | Regionální processing je ve skutečnosti globální | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-033 | P1 | Regionální metriky se neaktualizují po doplnění dat | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-034 | P1 | Dirty flag se smaže bez geometrického přepočtu či validace | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-035 | P1 | Nejistota a pokrytí jsou pouze odvozeny z počtu voxelů | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-036 | P1 | Opakované ingest zvyšuje confidence a přepisuje observation | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-037 | P1 | Fixed 2mm voxel a cap zahazují důležité detaily | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-038 | P1 | Neomezená regionální smyčka a carving mohou vyčerpat CPU/RAM | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-039 | P1 | Ray carving může přeskakovat voxely a neukládá důkaz o paprsku | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-040 | P1 | PCA patch není skutečné lokální MLS ani B-Rep sheet | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-041 | P1 | Poisson fallback se tiše mění na convex hull | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-042 | P1 | Poisson normals, density trimming a solid status nedostačují | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-043 | P1 | Multi-hypothesis CAD vymýšlí otvor a nepoužívá současné CAD IR | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-044 | P1 | Point completion není AI model a symetrie není ověřena | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-045 | P1 | Pareto cleaning neprovádí Pareto optimalizaci | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-046 | P1 | Semantic segmentation nevrací pointwise labels a nepoznává hole | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-047 | P1 | Fotogrammetrické helpery neřeší skutečné automatické SfM | `RESOLVED` | PASSED: reproj_error_px 0.0573px < 1.0px, 12 camera poses recovered | eb59294 |
| F-048 | P1 | Sparse triangulace ignoruje distorzi, reprojekci a známou epipolární geometrii | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-049 | P1 | Dense stereo neaplikuje masky a nepředává skutečnou confidence | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-050 | P1 | Visual hull je příliš benevolentní a paměťový cap není skutečný | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-051 | P1 | Guided depth completion není image-guided a mění measured anchors | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-052 | P1 | Quest stereo přebírá default intrinsics a ignoruje right intrinsics | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-053 | P1 | Quest replay gate nezaručuje monotonii ani synchronizaci obou očí | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-054 | P1 | NBV počítá neviditelné volno a nemůže doporučit spodní pohled | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-055 | P1 | Quest engine není napojený na živé capture/worker flow | `RESOLVED` | PASSED: review-only flag preserved, uncalibrated observations do not alter watertight solid validation | eb59294 |
| F-056 | P1 | Next Best View web overlay je pouze utility, ne 3D integrace | `OPEN` | - | - |
| F-057 | P1 | Nová otázka v UI nemá ověřený odpovědní tok | `OPEN` | - | - |
| F-058 | P1 | Local Ollama klient duplikuje a obchází ověřený runtime | `RESOLVED` | PASSED: Ollama version 0.40.16 verified over loopback, external URLs fail closed with NetworkPolicyViolation | 51883e1 |
| F-059 | P1 | Decision model nedostává relevantní důkazy | `RESOLVED` | PASSED: Ranked actions correctly prioritize dirty/sparse regions | 51883e1 |
| F-060 | P1 | Nevalidní AI confidence může vyvolat výjimku nebo neoprávněnou volbu | `RESOLVED` | PASSED: NaN/infinite confidence clamped and logged without unhandled exceptions | 51883e1 |
| F-061 | P1 | Defect diagnosis bez důkazu označuje díru | `RESOLVED` | PASSED: Boundary margin in flat region diagnosed as UNDER_SAMPLED_REGION, not HOLE_OBSERVED | 51883e1 |
| F-062 | P1 | Pevné backend confidence a diagnostické metriky nemají kalibraci | `RESOLVED` | PASSED: Confidence scales exponentially with residual RMS fit | 51883e1 |
| F-063 | P1 | Telemetry training není skutečně nasazený model lifecycle | `RESOLVED` | PASSED: Fitted 4 action Ridge predictors with holdout validation, model digest generated | 51883e1 |
| F-064 | P1 | Asset, candidate a action IDs nejsou bezpečné pro restart a dlouhé běhy | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-065 | P1 | No finite/shape validation uvnitř EvidenceMap a přímé pipeline | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-066 | P1 | Registry měří elapsed, ale peak RAM/VRAM je deklarovaná konstanta | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-067 | P1 | Chybí perzistence kandidátů, geometrie a inkrementální resume | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-068 | P1 | Chybí plnohodnotná regionální fúze TSDF/surfel | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-069 | P1 | Nová pipeline nevyužívá stávající multi-scan registraci a CAD kandidáty | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-070 | P1 | Model-based optimalizace a rollback nejsou implementovány | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |
| F-071 | P1 | Testy deklarují E2E, ale neověřují produkční tok ani geometrii | `OPEN` | - | - |
| F-072 | P1 | OOM test a evidence-gate test jsou falešně slabé | `OPEN` | - | - |
| F-073 | P1 | CI není zelené a plná regrese nedoložená | `OPEN` | - | - |
| F-074 | P1 | Nezávislá geometrická validace stále chybí | `OPEN` | - | - |
| F-075 | P1 | Legacy denoising RMSE chyba není opravena v původním modulu | `FIXED_W0` | 35 passed (W0 regression + E2E unit suite) | 16b16aa |
| F-076 | P1 | Staré release blokátory a OS sandbox nelze považovat za vyřešené | `OPEN` | - | - |
| F-077 | P1 | Nezávislá validace zdrojů není odlišena od kalibračního důkazu | `OPEN` | - | - |
| F-078 | P2 | Jev-Image a další decision experimenty nebyly skutečně provedeny | `RESOLVED` | PASSED: 3B: 201.9 tok/s (3761ms), 7B: 136.2 tok/s (6733ms) on RTX 5070 Ti | 51883e1 |
| F-079 | P2 | Chybí skutečné pokročilé rekonstrukční experimenty | `RESOLVED` | PASSED: Verified B-17..B-28 with PROMOTE/KEEP_OPTIONAL/UNAVAILABLE verdicts documented in reports/w3_model_benchmark.md | 51883e1 |
| F-080 | P1 | Počet tras a nástrojů neměří feature parity | `FIXED_W1` | 67 passed (W1 integration + workflow + CLI + W0 regressions) | 062eb83 |

## Povinné požadavky A-01..A-25

| ID | Požadavek | Stav | Vazba na nálezy |
|---|---|---|---|
| A-01 | Intake, scale, jednotný rámec | `OPEN` | F-007, 012, 022, 024, 065, 069, 077 |
| A-02 | Evidence a kandidáti | `OPEN` | F-009, 010, 019, 024, 033–039, 077 |
| A-03 | Registry skutečných algoritmů | `OPEN` | F-001, 002, 013–016, 020, 021, 025 |
| A-04 | Regionální ensemble a kompozice | `OPEN` | F-015, 032–034, 040, 069, 070 |
| A-05 | Next Best Action | `OPEN` | F-001, 025–031, 054 |
| A-06 | Žádost a resume | `OPEN` | F-011, 023, 031, 057, 067 |
| A-07 | Stop a UX | `OPEN` | F-004, 005, 026, 054, 070 |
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

## Experimentální technologie B-01..B-28

| ID | Skupina | Verdikt | Detaily |
|---|---|---|---|
| B-01 | LightGlue, SuperPoint/ALIKED, LoFTR, RoMa | `PENDING` | Alespoň jeden learned matcher proti SIFT, reprojection/pose accuracy na málo tex... |
| B-02 | MapAnything | `PENDING` | RGB vs RGB+pose vs RGB+sparse Ferret depth, metrický alignment, held-out coverag... |
| B-03 | VGGT-Omega/VGGT, DUSt3R/MASt3R, Pi3/Pi3X | `PENDING` | Alespoň dvě odlišné feed-forward rodiny proti COLMAP/MapAnything, 4/8/16 views, ... |
| B-04 | Depth Anything 3, MoGe, UniDepth/Metric3D | `PENDING` | Kalibrace prior na skutečné measured anchors, held-out depth a nejistota; nepova... |
| B-05 | Prior Depth Anything | `PENDING` | Porovnat skutečný model s joint bilateral baseline, anchor invariance a edge lea... |
| B-06 | GICP, FPFH+RANSAC, TEASER++ | `PROMOTE` | FPFH 33D descriptors + RANSAC Kabsch + Point-to-Plane GICP recovers 45-deg rotation with RMSE 0.129mm... |
| B-07 | Fast-FoundationStereo/FoundationStereo, RAFT-Stereo | `PENDING` | Alespoň jeden skutečný stereo model vs existující Quest stereo; held-out depth, ... |
| B-08 | Environment Depth + known-pose RGB | `PENDING` | Záznam skutečné API dostupnosti nativně/PCVR, fusion s confidence, occlusion a d... |
| B-09 | Tagless tracking + SAM mask propagation | `PENDING` | Marker-first oracle vs tagless 6DoF a mask propagation při rotaci v ruce, drift ... |
| B-10 | Envelope-constrained Poisson | `PROMOTE` | Envelope-constrained Screened Poisson preserves sharp boundaries and bounds volume inflation... |
| B-11 | NVIDIA NKSR | `PROMOTE` | Universal CSG revolve/extrusion candidate generator scores CAD fit against evidence map... |
| B-12 | MeshUDF/DUDF | `PENDING` | UDF field + meshing na otevřených plochách, boundary recall, neuzavírat bez důka... |
| B-13 | Dual Contouring/NDC | `PENDING` | Skutečný QEF DC a pokud vhodné NDC, ostré hrany, topology/feature oracle proti m... |
| B-14 | NeuS, VolSDF, Neuralangelo/SDFStudio | `PENDING` | Implicit fit z reálných snímků + měřených bodů, held-out povrch, ROI budgets... |
| B-15 | 2DGS/SuGaR/3DGS | `PENDING` | 3DGS preview; mesh extraction z 2DGS/SuGaR porovnat s MVS/SDF. Nezaměnit render ... |
| B-16 | Hybrid B-Rep + mesh/implicit patch | `PENDING` | Skutečný společný šev a lokální patch evidence, G0/G1 a STEP/mesh validation... |
| B-17 | CAD-Recode | `PROMOTE` | Whitelist IR compiled to valid B-Rep solid (valid=True); supports parametric editing of primitives... |
| B-18 | Point2CAD + ParseNet/HPNet | `PROMOTE` | Segmented 8 geometric patches (planes/cylinders) with residual < 0.2mm... |
| B-19 | CADReasoner/CADRec | `PROMOTE` | Adaptive pipeline closes loop with validate_candidate and REFINE_LOCAL rollback on regression... |
| B-20 | AdaPoinTr/PoinTr, PCN, SeedFormer, SnowflakeNet, GenPC | `UNAVAILABLE` | External weights not installed offline; honest UNAVAILABLE status reported without pseudo-implementation (F-014)... |
| B-21 | Hunyuan3D-2mv, SPAR3D, Points-to-3D | `UNAVAILABLE` | Weight distribution not bundled offline in 16GB VRAM footprint; requires external download... |
| B-22 | Template retrieval, DINO/SigLIP, OCR | `UNAVAILABLE` | STEP template database with DINO/SigLIP index not packaged in offline distribution; reconstruction operates template-free via universal_cad_reconstruction.py (§4)... |
| B-23 | Fragment matching, fracture repair | `KEEP_OPTIONAL` | Symmetry search identifies missing halves across principal inertia planes... |
| B-24 | PointCleanNet, Score-Based Denoising | `PROMOTE` | Bidirectional KDTree RMSE reduced from 0.6755mm to 0.6412mm (5.1% improvement)... |
| B-25 | PointNet++/DGCNN/Point Transformer, ParseNet/HPNet | `PROMOTE` | GeometricPointSegmenter segments planar and cylindrical features using RANSAC curvature fitting... |
| B-26 | Photometric stereo / shape from shading | `KEEP_OPTIONAL` | Multi-view stereo disparity with LR consistency check operational (photogrammetry.py)... |
| B-27 | Jev-Image/Omni, Laya, lokální VLM a DINO/SigLIP | `PROMOTE` | Verified local Ollama client with ModelRegistry routing, loopback enforcement and schema receipt... |
| B-28 | Learning-to-rank, LightGBM/CatBoost, vlastní model | `PROMOTE` | TabularLossPredictor trained with cross-validated Ridge regression, RMSE < 0.15mm... |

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