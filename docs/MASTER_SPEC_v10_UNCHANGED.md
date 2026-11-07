# Scan2CAD Studio
## Sjednocená technická specifikace, architektura a implementační plán — v10.0

**Navržený název souboru:** `Scan2CAD_Studio_Master_Spec_v10.md`  
**Datum:** 4. listopadu 2026  
**Stav:** Implementační návrh, dosud neověřený funkční produkt  
**Základ dokumentu:** Úplná specifikace v8.0 + výzkumný návrh v9.0  
**Cílová platforma:** Windows 11 x64, bez WSL  
**Cílová GPU:** NVIDIA RTX 5070 Ti, 16 GB VRAM  
**Provoz:** Plně offline, bez povinných cloudových služeb  
**Licence:** Open-source, konkrétní licence až po auditu všech závislostí  
**Primární účel:** Rekonstrukce mechanických skenů do editovatelného parametrického CAD a návrh nových dílů kolem skenované geometrie

---

# ČÁST I — PRODUKT A ZÁKLADNÍ ROZHODNUTÍ

## 0. Účel a rozsah tohoto dokumentu

Tento dokument je jediným hlavním technickým zadáním projektu Scan2CAD Studio.

Obsahuje:

1. Produktovou specifikaci.
2. Funkční a nefunkční požadavky.
3. Technickou architekturu.
4. Datové kontrakty.
5. Geometrické algoritmy.
6. Návrh parametrického CAD.
7. Optimalizaci a nezávislou validaci.
8. Databázi a správu artefaktů.
9. Procesní a API protokoly.
10. Workflow orchestrátor.
11. Lokální AI a OpenCode.
12. GUI.
13. Design Around Scan.
14. Bezpečnost.
15. Windows packaging.
16. Testování a benchmarky.
17. Podrobný implementační plán.
18. Kritéria dokončení a rizika.

**Důležité rozlišení:** Tento dokument popisuje požadované chování a navrženou implementaci. Neznamená, že uvedené komponenty již existují nebo že byly všechny kombinace knihoven ověřeny na cílovém hardwaru.

### 0.1 Co přebírá v10 z verze 8

Zachovává se úplný funkční rozsah:

- Reverse Engineering, Design Around Scan a Hybrid;
- P0, MVP, V1.0 a budoucí verze;
- konkrétní akceptační scénáře;
- geometrická pipeline;
- roviny, válce, kružnice, otvory, tloušťka, symetrie;
- měřítko, transformace a nejistota;
- Evidence, Feature Graph, Constraints a Hypotheses;
- CAD IR, CadQuery compiler a STEP export;
- parametrická optimalizace;
- víceúrovňová validace;
- SQLite a Artifact Store;
- worker protokol a orchestrátor;
- AI, OpenCode, MCP a GUI;
- Design Around Scan;
- bezpečnost, testy, packaging;
- vývojové etapy, rizika a Definition of Done.

### 0.2 Co přidává v10 z verze 9

- přísnější procesní hranice;
- explicitní lifecycle desktop aplikace;
- podrobnější Windows izolaci;
- optimistickou konkurenci a ochranu proti zastaralým výsledkům;
- doporučený HTTP + SSE model;
- přesnější cache a invalidaci;
- rozpočet konstrukčních hypotéz;
- benchmark lokálních modelů;
- restriktivní produkční profil OpenCode;
- CI a release gate;
- rozšířený dvacetidenní plán;
- zpřesněný odhad pracnosti.

### 0.3 Nová sjednocení a opravy

**CAD IR:** Operace `HOLE_PATTERN` je explicitně podporovaná kompozitní operace. Její význam a požadované parametry jsou definované; nejde o volný textový příkaz pro AI.

**Parametrická editovatelnost:** STEP není považován za nositele historie. Autoritativní editovatelnou reprezentací je CAD IR a generovaný CadQuery Python.

**Původ rozměrů:** Naměřený rozměr, odvozený nominální rozměr a uživatelsky potvrzený rozměr jsou oddělené údaje.

**Nejistota:** Malé reziduum geometrického fitu není automaticky důkaz přesného rozměru.

**Rozpočty:** Počet hypotéz, pokusů a AI oprav je omezený.

**Pracnost:** Odhad 345–565 člověkodnů je základní rozsah z v9; 400–700 člověkodnů je konzervativnější plánovací rozsah pro robustní V1 včetně rizik.

---

## 1. Základní filozofie systému

### 1.1 Sken není CAD

PLY, OBJ a STL mohou obsahovat povrchovou geometrii, ale neobsahují nutně:

- konstrukční historii;
- skici;
- vazby;
- nominální rozměry;
- toleranční požadavky;
- význam otvorů;
- symetrii;
- výrobní záměr.

Proto nestačí:

```text
STL → STEP
```

Požadovaná transformace je:

```text
SKEN
  ↓
KALIBRACE
  ↓
MĚŘITELNÁ GEOMETRIE
  ↓
KONSTRUKČNÍ PRVKY
  ↓
KONSTRUKČNÍ VZTAHY
  ↓
HYPOTÉZY
  ↓
PARAMETRICKÝ CAD
  ↓
OPTIMALIZACE
  ↓
NEZÁVISLÁ VALIDACE
  ↓
UŽIVATELSKÉ POTVRZENÍ
  ↓
EXPORT
```

### 1.2 Čtyři autoritativně oddělené vrstvy

**Raw Geometry**

Původní neměnná geometrie skenu.

**Evidence**

To, co lze skutečně změřit, včetně kvality, nejistoty a původu.

**Hypothesis**

Interpretace konstrukčního záměru.

**CAD Model**

Konkrétní parametrická implementace hypotézy.

Příklad:

```text
RAW:
2800 bodů na přibližně válcovém povrchu

EVIDENCE:
poloměr 2,48 mm
RMS 0,06 mm
nejistota poloměru odhadnuta na 0,07 mm

HYPOTHESIS:
otvor mohl mít nominální průměr 5 mm

CAD:
HOLE_PATTERN(diameter=5.0)

PROVENANCE:
5,0 mm je odvozený nominální návrh,
nikoli přímo naměřená hodnota.
```

### 1.3 Co smí a nesmí dělat AI

AI smí:

- interpretovat uživatelský požadavek;
- doporučovat geometrické analýzy;
- navrhovat konstrukční hypotézy;
- sestavovat CAD IR;
- diagnostikovat neúspěšné konstrukce;
- vysvětlovat nejednoznačnosti;
- formulovat otázky uživateli.

AI nesmí:

- vymýšlet měření;
- vydávat odvozený rozměr za změřený;
- ignorovat tvrdé constraints;
- svévolně měnit původní sken;
- označit neověřený CAD za validní;
- automaticky spouštět neomezený Python nebo shell;
- nahrazovat nezávislou geometrickou validaci.

### 1.4 Nedostatek informací je platný výsledek

Systém musí umět vrátit:

```text
INSUFFICIENT_DATA
PARTIAL_RECONSTRUCTION
PARAMETRIC_REVIEW
```

Nikdy nesmí nepozorovanou geometrii prezentovat jako jistou.

---

## 2. Režimy produktu

### 2.1 Reverse Engineering

Vstupem je sken existující mechanické součásti.

Požadovaný výstup:

- parametrický CAD IR;
- generovaný CadQuery Python;
- STEP;
- STL;
- validační report;
- seznam měření a předpokladů.

Typické díly:

- destička;
- příruba;
- úhlový držák;
- distanční sloupek;
- hřídel;
- adaptér;
- jednoduchý kryt;
- mechanický blok.

### 2.2 Design Around Scan

Sken je referenční geometrie, kolem které se vytváří nový díl.

Typické úlohy:

- držák zařízení;
- ochranný kryt;
- montážní adaptér;
- objímka;
- distanční přípravek;
- fixační prvek.

V tomto režimu není nutné rekonstruovat celý referenční objekt do CAD.

### 2.3 Hybrid

Kombinace rekonstrukce a nové konstrukce.

Příklad:

- rekonstruovat poškozený držák;
- obnovit původní symetrii;
- doplnit nové otvory;
- zachovat potvrzené montážní rozměry.

Plná podpora je plánována po V1.0.

---

## 3. Produktové verze

### 3.1 P0 — Technický prototyp

Obsah:

- jeden PLY;
- explicitní kalibrace;
- jednoduchá destička;
- fitování rovin;
- základní rozměry;
- CAD IR;
- CadQuery;
- STEP export;
- STEP round-trip;
- validační JSON;
- CLI.

Bez AI a bez plnohodnotného GUI.

### 3.2 Deterministické MVP

Obsah:

- PLY, OBJ, STL;
- kalibrace;
- roviny;
- válce;
- kružnice;
- základní otvory;
- tloušťka;
- základní symetrie;
- vzory otvorů;
- několik konstrukčních šablon;
- CAD IR;
- parametrický rebuild;
- STEP/STL;
- základní GUI;
- checkpointy;
- nezávislá validace.

### 3.3 V1.0

Navíc:

- více hypotéz;
- pokročilejší constraints;
- fillet a chamfer;
- revolve;
- robustnější optimalizace;
- adaptivní orchestrátor;
- lokální AI;
- integrovaný OpenCode;
- MCP;
- základní Design Around;
- offline model manager;
- Windows instalátor;
- crash recovery;
- regresní benchmarky.

### 3.4 V1.1+

Možná rozšíření:

- pokročilé skici;
- složitější profily;
- závity jako konstrukční metadata;
- NURBS;
- sestavy;
- fotogrammetrie;
- registrace více skenů;
- pokročilá montážní analýza;
- výrobní dokumentace;
- volitelný 3MF export.

### 3.5 Mimo MVP

- libovolné organické tvary;
- univerzální automatická rekonstrukce všech dílů;
- úplná náhrada profesionálního CAD;
- automatická funkční tolerance bez zadání;
- garantovaná metrologická přesnost;
- rekonstrukce neviditelných vnitřních dutin;
- obecná pevnostní analýza;
- CAM a G-code.

---

## 4. Povinné uživatelské scénáře

### RE-001 — Destička se čtyřmi otvory

Vstup:

- obdélníková destička;
- čtyři otvory;
- známé měřítko.

Výstupní parametry:

```text
length
width
thickness
hole_diameter
pitch_x
pitch_y
```

Akceptace:

1. Rozměry mají dohledatelný původ.
2. Uživatel může měnit a zamykat hodnoty.
3. Změna vyvolá CAD rebuild.
4. Následuje nová validace.
5. STEP lze znovu načíst.

### RE-002 — Úhlový držák

Vstup:

- dvě přibližně kolmé plochy;
- otvory;
- případné zaoblení.

Výstup:

- délky ramen;
- tloušťka;
- úhel;
- otvory;
- konstrukční historie.

Pokud není možné rozlišit ohýbaný plech od odlitku, systém nabídne více hypotéz.

### RE-003 — Stupňovitý hřídel

Vstup:

- rotačně symetrický sken.

Výstup:

- osa;
- osový profil;
- délky;
- průměry;
- operace `REVOLVE`.

### RE-004 — Poškozená součást

Systém oddělí:

- skutečně změřený poškozený stav;
- hypotézu původní geometrie;
- uživatelsky potvrzenou opravu.

### DA-001 — Držák kolem zařízení

Vstup:

- referenční sken;
- montážní body;
- požadovaná vůle;
- zakázané oblasti.

Výstup:

- parametrický držák;
- kontrola kolizí;
- označení neověřených oblastí.

---

# ČÁST II — ARCHITEKTURA A PROJEKT

## 5. Technologický stack

| Oblast | Technologie | Účel |
|---|---|---|
| Desktop | Tauri 2 | Nativní Windows host |
| UI | React + TypeScript | Ovládání aplikace |
| 3D | Three.js | Mesh/CAD viewer |
| Terminál | xterm.js | OpenCode terminál |
| Native bridge | Rust | Procesy, ConPTY, IPC |
| API | FastAPI | Lokální backend |
| Validace kontraktů | Pydantic + JSON Schema | Typované vstupy |
| Point cloudy | Open3D | Geometrická analýza |
| Mesh utility | Trimesh | Vzorkování a proximity |
| Numerika | NumPy + SciPy | Fitting a optimalizace |
| CAD | CadQuery + OpenCascade | Parametrický B-Rep |
| Persistence | SQLite | Projektová metadata |
| AI runtime | llama.cpp CUDA | Offline inference |
| Agent | OpenCode | Interaktivní práce |
| Python testy | pytest | Automatické ověřování |
| Frontend testy | Vitest | UI logika |
| Rust testy | cargo test | Native integrace |

Verze se zafixují až po kompatibilitním testu.

Nejprve ověřit konkrétní kombinaci:

```text
Windows 11
Python runtime
CadQuery
OpenCascade
Open3D
NumPy
SciPy
Trimesh
llama.cpp CUDA
Tauri
OpenCode
```

---

## 6. Procesní architektura

```text
Scan2CAD.exe
│
├── Tauri / Rust Host
│   ├── React UI
│   ├── Process Supervisor
│   ├── Backend Bridge
│   ├── ConPTY Manager
│   ├── Permissions
│   └── Diagnostics
│
├── FastAPI Backend
│   ├── Project Service
│   ├── Asset Service
│   ├── Artifact Service
│   ├── Evidence Service
│   ├── Constraint Service
│   ├── Hypothesis Service
│   ├── Workflow Orchestrator
│   ├── Job Scheduler
│   ├── Question Manager
│   └── SQLite
│
├── Geometry Worker
│   ├── Import
│   ├── Calibration
│   ├── Segmentation
│   ├── Primitive Fitting
│   └── Feature Extraction
│
├── CAD Worker
│   ├── CAD IR Validation
│   ├── Compiler
│   ├── CadQuery / OCCT
│   └── Export
│
├── Validation Worker
│   ├── B-Rep
│   ├── Constraints
│   ├── Surface Comparison
│   ├── STEP Round-trip
│   └── Rebuild Stability
│
├── llama-server
│
└── OpenCode
    ├── ConPTY Terminal
    └── MCP Client
```

### 6.1 Procesní hranice

**React**

- nesmí přímo měnit SQLite;
- nesmí volat OpenCascade;
- nesmí rozhodovat o platnosti CAD.

**Rust/Tauri**

- vlastní procesy;
- vlastní PTY;
- spravuje lifecycle;
- neprovádí konstrukční rozhodování.

**FastAPI**

- jediný autoritativní vlastník mutací;
- neprovádí dlouhé CAD výpočty v request handleru;
- plánuje workery.

**Geometry Worker**

- vrací měření;
- nepotvrzuje konstrukční hypotézy.

**CAD Worker**

- kompiluje validované CAD IR;
- nemění Evidence Store.

**Validation Worker**

- ověřuje kandidáty;
- neopravuje je během validace.

**AI/OpenCode**

- pracuje přes validované nástroje;
- nemění přímo databázi.

### 6.2 Start aplikace

1. Rust získá instance lock.
2. Vygeneruje náhodný session token.
3. Spustí backend na loopback rozhraní a dostupném portu.
4. Provede health a version handshake.
5. Backend otevře SQLite.
6. Provede recovery.
7. UI načte stav projektu.
8. Teprve poté jsou povolené uživatelské akce.

### 6.3 Ukončení aplikace

1. Zakázat nové úlohy.
2. Požádat běžící úlohy o checkpoint.
3. Provést cooperative cancellation.
4. Po limitu ukončit procesní strom.
5. Dokončit metadata transakce.
6. Zavřít SQLite.
7. Ukončit pomocné procesy.

### 6.4 Windows Job Objects

Použít pro:

- společné ukončení stromu procesů;
- životní cyklus workerů;
- vybrané resource limity;
- ochranu před osiřelými podprocesy.

Job Object není plnohodnotný bezpečnostní sandbox.

---

## 7. Struktura monorepa

```text
scan2cad-studio/
│
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
│
├── apps/
│   └── desktop/
│       ├── package.json
│       ├── src/
│       │   ├── app/
│       │   ├── components/
│       │   ├── api/
│       │   ├── state/
│       │   ├── types/
│       │   └── features/
│       │       ├── projects/
│       │       ├── import/
│       │       ├── calibration/
│       │       ├── viewer/
│       │       ├── evidence/
│       │       ├── constraints/
│       │       ├── hypotheses/
│       │       ├── cad/
│       │       ├── validation/
│       │       ├── workflows/
│       │       └── terminal/
│       │
│       └── src-tauri/
│           ├── tauri.conf.json
│           └── src/
│               ├── main.rs
│               ├── process_supervisor.rs
│               ├── backend_bridge.rs
│               ├── conpty.rs
│               ├── permissions.rs
│               └── diagnostics.rs
│
├── backend/
│   ├── pyproject.toml
│   └── scan2cad/
│       ├── main.py
│       ├── api/
│       ├── application/
│       │   ├── projects/
│       │   ├── assets/
│       │   ├── evidence/
│       │   ├── constraints/
│       │   ├── hypotheses/
│       │   ├── cad/
│       │   └── workflows/
│       ├── domain/
│       │   ├── geometry/
│       │   ├── evidence/
│       │   ├── features/
│       │   ├── constraints/
│       │   ├── cad_ir/
│       │   └── validation/
│       ├── infrastructure/
│       │   ├── database/
│       │   ├── artifacts/
│       │   ├── workers/
│       │   ├── llama/
│       │   └── opencode/
│       ├── workers/
│       │   ├── geometry/
│       │   ├── cad/
│       │   └── validation/
│       └── cli/
│
├── contracts/
│   ├── jsonschema/
│   ├── openapi/
│   ├── examples/
│   └── compatibility/
│
├── migrations/
│   └── sqlite/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── geometry/
│   ├── cad/
│   ├── recovery/
│   ├── security/
│   └── e2e/
│
├── benchmarks/
│   ├── synthetic/
│   ├── real/
│   ├── ambiguous/
│   ├── ai/
│   └── performance/
│
├── packaging/
│   └── windows/
│
├── scripts/
│   ├── bootstrap_windows.ps1
│   ├── test_all.ps1
│   ├── package_backend.ps1
│   ├── package_desktop.ps1
│   └── verify_offline.ps1
│
└── docs/
    ├── architecture/
    ├── adr/
    ├── algorithms/
    ├── protocols/
    ├── tasks/
    ├── testing/
    └── user/
```

### 7.1 Pravidla závislostí

```text
UI → Application Services → Domain Contracts
                               ↑
                         Infrastructure
```

Doménová logika nesmí importovat FastAPI.

CAD IR nesmí záviset na Reactu.

Geometrické algoritmy nesmějí číst SQLite.

Worker dostává vstupy explicitně.

### 7.2 Zakázané zkratky

- jeden obrovský `main.py`;
- SQL ve frontendových komponentách;
- CadQuery přímo v API handleru;
- nevalidované JSON objekty;
- důležitá rozhodnutí pouze v AI chatu;
- absolutní cesty v přenositelných projektech;
- placeholder vydávaný za dokončenou funkci.

---

## 8. Windows vývojové prostředí

### 8.1 Předpoklady

- Windows 11 x64;
- NVIDIA driver kompatibilní s požadovaným CUDA buildem;
- Git;
- Node.js LTS;
- Rust toolchain;
- MSVC Build Tools;
- Python nebo Conda/Miniforge prostředí;
- editor;
- PowerShell.

### 8.2 První kompatibilitní test

Ještě před rozsáhlým vývojem ověřit:

```text
TEST-ENV-01: import cadquery
TEST-ENV-02: vytvoření boxu
TEST-ENV-03: STEP export
TEST-ENV-04: STEP import
TEST-ENV-05: import open3d
TEST-ENV-06: PLY read/write
TEST-ENV-07: llama-server CUDA
TEST-ENV-08: OpenCode + lokální model
TEST-ENV-09: ConPTY
TEST-ENV-10: Tauri sidecar
TEST-ENV-11: zabalený CAD worker na čistém Windows
```

### 8.3 CAD smoke test

V souboru `scripts/cad_smoke.py`:

```python
import cadquery as cq

model = cq.Workplane("XY").box(80, 40, 5)
shape = model.val()

assert shape.isValid()
assert shape.Volume() > 0

cq.exporters.export(model, "smoke.step")

imported = cq.importers.importStep("smoke.step")
assert imported.val().isValid()

print("CAD_SMOKE_OK")
```

Tento test musí běžet:

1. ve vývojovém prostředí;
2. v zabaleném runtime;
3. na čistém Windows bez globální instalace Pythonu.

Konkrétní příkazy pro instalaci CadQuery se zafixují po úspěšném ověření kompatibilní kombinace. Není vhodné předem předstírat, že libovolná kombinace `pip`, Conda a OCCT bude fungovat.

---

# ČÁST III — DATA, JEDNOTKY A EVIDENCE

## 9. Datové entity

### Asset

Neměnný původní vstup.

Příklady:

```text
original_scan.ply
reference_photo_01.jpg
measurement_notes.json
```

### Artifact

Odvozený soubor.

Příklady:

```text
calibrated_scan.ply
analysis_cloud.ply
plane_observations.json
candidate_01.step
validation_01.json
```

### Observation

Numerické měření nebo geometrická detekce.

### Feature

Konstrukční interpretace měření.

### Constraint

Rozměrové, geometrické nebo topologické omezení.

### Hypothesis

Možná konstrukční struktura.

### CAD Candidate

Konkrétní CAD model.

### Validation Run

Nezávislé ověření kandidáta.

### Decision

Potvrzení nebo volba uživatele.

### Question

Nevyřešená otázka vyžadující vstup uživatele.

### Workflow

Persistovaný proces rekonstrukce.

### Job

Jednotlivá vykonatelná úloha.

---

## 10. Jednotky a souřadnicové systémy

### 10.1 Interní konvence

```text
Délky: milimetry
Úhly: radiány
Souřadnice: pravotočivé
Body: sloupcové vektory
Čas: UTC ISO-8601
```

Názvy rámců v doménových kontraktech:

```text
SCAN_RAW
SCAN_CALIBRATED
PART_LOCAL
CAD_WORLD
VIEWER_WORLD
```

### 10.2 Transformace

Používat explicitní názvy:

```text
T_part_from_calibrated
T_cad_from_part
T_viewer_from_cad
```

Definice:

```text
p_target = T_target_from_source · p_source
```

Každá transformace má:

- zdrojový rámec;
- cílový rámec;
- matici;
- stav potvrzení;
- zdroj;
- revizi;
- případnou nejistotu.

### 10.3 Kalibrace měřítka

Měřítko je explicitní doménový údaj:

```json
{
  "scale_mm_per_source_unit": 1.0,
  "status": "USER_CONFIRMED",
  "source": "REFERENCE_DISTANCE",
  "reference_measurement_ids": [
    "measurement-001"
  ]
}
```

STL jednotky se nikdy automaticky nepovažují za milimetry.

### 10.4 Kalibrace z více vzdáleností

Pro vzdálenosti `d_i` ve skenu a referenční vzdálenosti `D_i`:

```text
s = Σ(w_i · d_i · D_i) / Σ(w_i · d_i²)
```

Po výpočtu:

1. vyhodnotit rezidua;
2. zkontrolovat outliery;
3. zkontrolovat konfliktní reference;
4. určit stav kalibrace;
5. uložit zdrojové hodnoty.

Při konfliktu se nesmí tiše použít průměr.

### 10.5 Orientace

PCA je pouze návrh.

Stavy:

```text
AUTO_PROPOSED
USER_CONFIRMED
LOCKED
```

U symetrických součástí mohou existovat rovnocenné orientace.

### 10.6 Propagace nejistoty

Nejisté měřítko ovlivňuje všechny délkové rozměry.

Pokud je:

```text
L_mm = s × L_raw
```

pak je nutné zohlednit nejistotu `s` i `L_raw`.

Systém nesmí uvádět falešnou přesnost.

---

## 11. Observation kontrakt

Příklad válce:

```json
{
  "schema_version": 1,
  "id": "obs-001",
  "kind": "CYLINDER",
  "frame_id": "PART_LOCAL",
  "geometry": {
    "axis_point_mm": [30.0, 10.0, 0.0],
    "axis_direction": [0.0, 0.0, 1.0],
    "radius_mm": 2.48
  },
  "quality": {
    "rms_mm": 0.06,
    "p95_mm": 0.14,
    "inlier_count": 2800,
    "angular_coverage_deg": 280.0,
    "axial_coverage_mm": 4.8
  },
  "uncertainty": {
    "method": "SPATIAL_BOOTSTRAP",
    "status": "ESTIMATED",
    "radius_sigma_mm": 0.07
  },
  "provenance": {
    "source": "MEASURED",
    "tool": "geometry.fit_cylinder",
    "tool_version": "1.0.0",
    "input_artifact_ids": [
      "artifact-001"
    ],
    "source_region_id": "region-004"
  }
}
```

### 11.1 Povinná pole

- ID;
- schema version;
- typ;
- geometrie;
- jednotka;
- rámec;
- zdrojový region;
- algoritmus a verze;
- vstupní artefakty;
- metriky kvality;
- stav nejistoty;
- čas vytvoření.

### 11.2 Původ hodnot

```text
MEASURED
USER_MEASURED
DERIVED
INFERRED
USER_CONFIRMED
USER_DEFINED
UNKNOWN
```

Pro implementaci je vhodné oddělit:

```text
origin_type
confirmation_status
```

Protože „změřeno algoritmem“ a „potvrzeno uživatelem“ nejsou vzájemně vylučující vlastnosti.

### 11.3 Kvalita

```text
GOOD
LIMITED
UNSTABLE
INSUFFICIENT_DATA
```

Stav musí vycházet z metrik.

### 11.4 Druhy nejistoty

- šum bodů;
- kalibrace;
- geometrický fit;
- pokrytí;
- topologická nejednoznačnost.

Topologickou nejednoznačnost nelze vždy popsat jednou hodnotou sigma.

---

# ČÁST IV — GEOMETRICKÁ PIPELINE

## 12. Přehled pipeline

```text
IMPORT
  ↓
INTEGRITY CHECK
  ↓
UNIT CALIBRATION
  ↓
WORKING REPRESENTATIONS
  ↓
NOISE / DENSITY ESTIMATION
  ↓
NORMAL ESTIMATION
  ↓
REGION SEGMENTATION
  ↓
PRIMITIVE FITTING
  ↓
FEATURE DETECTION
  ↓
RELATION DETECTION
  ↓
UNCERTAINTY ESTIMATION
  ↓
EVIDENCE GRAPH
```

Každý krok produkuje samostatný artefakt.

---

## 13. Import PLY, OBJ a STL

### 13.1 PLY

Podporovat:

- ASCII;
- binary little-endian;
- point cloud;
- mesh;
- volitelné normály;
- volitelné barvy.

Validovat:

- konečné souřadnice;
- počet bodů;
- platnost indexů;
- prázdné soubory;
- extrémní rozsahy;
- limit velikosti.

### 13.2 OBJ

Podporovat:

- vertices;
- faces;
- polygonální faces;
- více objektů;
- základní metadata.

Polygonální faces bezpečně triangulovat tam, kde to algoritmus vyžaduje.

### 13.3 STL

Podporovat ASCII a binary STL.

Jednotky musí být potvrzené.

### 13.4 Mesh versus point cloud

Pokud algoritmus vyžaduje body, mesh se vzorkuje podle plochy trojúhelníků.

Použití pouze mesh vertices může způsobit nerovnoměrné vážení.

Ukládat:

```text
sampling_method
sample_count
random_seed
source_mesh_hash
```

### 13.5 Pracovní reprezentace

```text
RAW
ANALYSIS_HIGH
ANALYSIS_LOW
PREVIEW
```

`RAW` je neměnné.

`PREVIEW` nesmí být zdrojem autoritativních měření.

---

## 14. Odhad šumu a hustoty

### 14.1 Lokální spacing

Pro reprezentativní vzorek vypočítat k-NN vzdálenosti.

Ukládat:

```text
median_neighbor_distance
p95_neighbor_distance
```

### 14.2 Lokální šum

Fitovat malé lokální roviny.

Použít robustní rezidua.

Pozor:

- hrany;
- zakřivené plochy;
- korelované body.

### 14.3 Adaptivní práh

Experimentální heuristika:

```text
distance_threshold =
    max(
        3 × estimated_noise_sigma,
        1.5 × median_spacing
    )
```

Tento práh se musí omezit vzhledem k nejmenšímu požadovanému prvku.

### 14.4 Downsampling

Voxel size volit podle:

- hustoty;
- šumu;
- minimálního detailu;
- cílové přesnosti.

Pro otvor o průměru 2 mm nelze bez dalšího použít voxel size 3 mm.

### 14.5 Kontrola detailu

Porovnat před/po:

- bounding box;
- distribuci vzdáleností;
- zachování hran;
- hustotu kritických regionů.

---

## 15. Fitování rovin

Matematický model:

```text
n · p + d = 0
||n|| = 1
```

### 15.1 Algoritmus

1. Vybrat kandidátní region.
2. Odhadnout threshold.
3. Spustit RANSAC.
4. Získat inliery.
5. Provést robustní refinement.
6. Vypočítat RMS a P95.
7. Změřit prostorové pokrytí.
8. Odhadnout stabilitu normály.
9. Vytvořit Observation.

### 15.2 RANSAC iterace

```text
N ≥ log(1-p) / log(1-w^s)
```

Kde:

- `p` = požadovaná pravděpodobnost;
- `w` = odhad podílu inlierů;
- `s` = velikost minimálního vzorku.

Pro rovinu typicky `s = 3`.

Použít maximální limit iterací.

### 15.3 Metriky

```text
rms
p95
inlier_ratio
spatial_coverage
normal_stability
```

Velký počet inlierů nestačí, pokud leží v úzkém pásu.

### 15.4 Více rovin

Po nalezení roviny pokračovat v detekci dalších.

Body u hran mohou podporovat více regionů; jejich odstraňování nesmí být příliš agresivní.

---

## 16. Fitování válců

Parametry:

```text
axis_point
axis_direction
radius
```

Pro bod `p` a bod osy `a`:

```text
v = p - a

radial = v - dot(v, axis_direction) * axis_direction

residual = norm(radial) - radius
```

### 16.1 Algoritmus

1. Najít zakřivené regiony.
2. Z normál navrhnout osu.
3. Vygenerovat počáteční kandidáty.
4. Optimalizovat osu a poloměr.
5. Použít robustní loss.
6. Vypočítat angular coverage.
7. Vypočítat axial coverage.
8. Vyhodnotit stabilitu parametrů.
9. Uložit Observation.

### 16.2 Neúplné válce

Malý viditelný oblouk může podporovat mnoho poloměrů.

Proto:

```text
low RMS ≠ reliable radius
```

Při nestabilitě vrátit:

```text
PARAMETER_UNSTABLE
```

### 16.3 Bootstrap

Použít prostorově stratifikované podmnožiny.

Obyčejný bootstrap jednotlivých sousedních bodů může podcenit nejistotu.

---

## 17. Detekce otvorů

Typy:

```text
THROUGH_HOLE
BLIND_HOLE
COUNTERBORE
COUNTERSINK
CYLINDRICAL_POCKET
UNKNOWN
```

### 17.1 Důkazy

- kruhová kontura;
- válcová stěna;
- druhá kontura;
- viditelné dno;
- sousední roviny;
- symetrie;
- uživatelské potvrzení.

### 17.2 Zásadní pravidlo

Otvor v mesh topologii není automaticky otvor v součásti.

Může jít o:

- nenaskenovanou oblast;
- chybějící body;
- chybu triangulace.

### 17.3 Algoritmus

1. Detekovat kandidátní kruhové kontury.
2. Ověřit rovinnost.
3. Hledat válcovou stěnu.
4. Hledat další důkazy.
5. Vytvořit možné topologie.
6. Vytvořit Feature Candidate.
7. Při nejednoznačnosti zachovat varianty.

### 17.4 Vzory otvorů

Podporovat:

```text
LINEAR_PATTERN
RECTANGULAR_PATTERN
CIRCULAR_PATTERN
SYMMETRIC_PAIR
```

Příklad:

```text
diameter = 5 mm
rows = 2
columns = 2
pitch_x = 60 mm
pitch_y = 20 mm
```

Parametrický vzor je vhodnější než čtyři nezávislé otvory, pokud jej podporují důkazy.

---

## 18. Tloušťka, symetrie a vztahy

### 18.1 Tloušťka

Hledat dvojice přibližně rovnoběžných rovin.

Kontrolovat:

- orientaci;
- překryv;
- stabilitu vzdálenosti;
- pokrytí.

### 18.2 Symetrie

```text
MIRROR
ROTATIONAL
LINEAR_PATTERN
RECTANGULAR_PATTERN
```

Symetrie může navrhovat chybějící geometrii, nikoli ji automaticky potvrzovat.

### 18.3 Vztahy

```text
PARALLEL
PERPENDICULAR
COAXIAL
CONCENTRIC
EQUAL
OFFSET
SYMMETRIC
ADJACENT
CONTAINS
DERIVED_FROM
```

Každý vztah odkazuje na konkrétní entity.

---

## 19. Model pozorovatelnosti

Stavy:

```text
OBSERVED
PARTIALLY_OBSERVED
UNOBSERVED
INFERRED
USER_DEFINED
```

### 19.1 Pokud jsou dostupné pozice skeneru

Lze použít visibility analýzu.

### 19.2 Pokud nejsou dostupné

Použít konzervativní odhad lokálního pokrytí.

Nevydávat jej za úplnou visibility mapu.

### 19.3 Důsledek pro validaci

```text
scan → CAD
```

Kontroluje shodu pozorovaných bodů s CAD.

```text
CAD → scan
```

Vyžaduje znalost pozorovatelnosti; jinak může chybně penalizovat skryté plochy.

---

# ČÁST V — KONSTRUKČNÍ LOGIKA A CAD

## 20. Feature Graph

Obsahuje:

- konstrukční prvky;
- parametry;
- vztahy;
- důkazy;
- stav potvrzení.

Příklad:

```text
PART
├── BASE_BODY
│   ├── LENGTH
│   ├── WIDTH
│   └── THICKNESS
│
└── HOLE_PATTERN
    ├── DIAMETER
    ├── PITCH_X
    ├── PITCH_Y
    ├── ROWS
    └── COLUMNS
```

### 20.1 Stabilní identita

Feature ID nesmí být odvozeno pouze z pořadí detekce.

Při nové analýze párovat podle:

- typu;
- polohy;
- orientace;
- rozměrů;
- zdrojového regionu;
- vztahů.

Při nejednoznačném párování nesmí dojít k tichému přepsání potvrzených hodnot.

---

## 21. Constraint Engine

Typy:

```text
HARD
SOFT
RELATIONAL
TOPOLOGICAL
```

### 21.1 HARD

```text
thickness = 5.00 mm
```

Optimalizátor nesmí hodnotu změnit.

### 21.2 SOFT

```text
length ≈ 80.0 mm
```

Hodnota se může optimalizovat.

### 21.3 RELATIONAL

```text
hole_A.diameter = hole_B.diameter
```

### 21.4 TOPOLOGICAL

```text
hole_A must be THROUGH_HOLE
```

### 21.5 Konflikty

Dvě protichůdná HARD omezení vyvolají konflikt.

Nesmí se zprůměrovat.

### 21.6 Zamykání

```json
{
  "name": "thickness",
  "value": 5.0,
  "unit": "mm",
  "locked": true,
  "source": "USER_CONFIRMED",
  "lower_bound": null,
  "upper_bound": null
}
```

Tvrdá omezení se mají splnit přímo parametrizací, ne pouze vysokou penalizací.

---

## 22. Konstrukční hypotézy

Příklad:

```text
A:
Destička se čtyřmi průchozími otvory.

B:
Destička se třemi průchozími otvory
a jednou slepou kapsou.

C:
Destička se čtyřmi nezávislými otvory.
```

Hypotéza obsahuje:

```text
topology
construction_strategy
features
constraints
assumptions
supporting_evidence
unknowns
complexity
```

### 22.1 Hodnocení

Nejprve vyřadit porušení HARD constraints.

Poté hodnotit:

- geometrickou shodu;
- shodu konstrukčních prvků;
- nepodložené předpoklady;
- složitost;
- parametrickou stabilitu.

### 22.2 Výchozí rozpočty

Doporučené limity:

```text
max_active_topology_hypotheses = 3
max_cad_variants_per_hypothesis = 2
max_schema_repair_attempts = 2
max_topology_repair_rounds = 3
```

Limity jsou konfigurovatelné.

Pokud více hypotéz odpovídá skenu stejně dobře, systém nemusí vybrat jedinou.

---

## 23. CAD Intermediate Representation

### 23.1 Účel

CAD IR je hlavní editovatelná reprezentace.

```text
CAD IR → CadQuery Python → OpenCascade B-Rep → STEP/STL
```

STEP nenese plnohodnotnou parametrickou historii.

### 23.2 MVP operace

```text
EXTRUDED_RECTANGLE
EXTRUDED_PROFILE
CYLINDER
CUT
UNION
HOLE_PATTERN
```

### 23.3 V1 operace

```text
REVOLVE
POCKET
FILLET
CHAMFER
MIRROR
LINEAR_PATTERN
CIRCULAR_PATTERN
DATUM_PLANE
DATUM_AXIS
```

### 23.4 CAD IR příklad

```json
{
  "schema_version": 1,
  "units": "mm",
  "frame_id": "PART_LOCAL",
  "parameters": {
    "length": {
      "value": 80.0,
      "locked": false,
      "source": "MEASURED"
    },
    "width": {
      "value": 40.0,
      "locked": false,
      "source": "MEASURED"
    },
    "thickness": {
      "value": 5.0,
      "locked": true,
      "source": "USER_CONFIRMED"
    },
    "hole_diameter": {
      "value": 5.0,
      "locked": false,
      "source": "DERIVED"
    },
    "pitch_x": {
      "value": 60.0,
      "locked": false,
      "source": "MEASURED"
    },
    "pitch_y": {
      "value": 20.0,
      "locked": false,
      "source": "MEASURED"
    }
  },
  "features": [
    {
      "id": "base",
      "operation": "EXTRUDED_RECTANGLE",
      "parameters": {
        "length": "length",
        "width": "width",
        "height": "thickness"
      }
    },
    {
      "id": "holes",
      "operation": "HOLE_PATTERN",
      "depends_on": ["base"],
      "target": "base",
      "rows": 2,
      "columns": 2,
      "diameter": "hole_diameter",
      "pitch_x": "pitch_x",
      "pitch_y": "pitch_y",
      "depth_mode": "THROUGH"
    }
  ],
  "result_feature_id": "holes"
}
```

### 23.5 EXTRUDED_RECTANGLE

Pro MVP:

- obdélník centrovaný v XY;
- spodní plocha Z=0;
- vysunutí do +Z;
- kladné rozměry.

### 23.6 HOLE_PATTERN

Pro MVP:

- osy otvorů rovnoběžné se Z;
- vzor centrovaný kolem XY počátku;
- `pitch_x`, `pitch_y` jsou vzdálenosti sousedních středů;
- `THROUGH` prochází celou tloušťkou cílového tělesa.

### 23.7 Validace CAD IR

Kontrolovat:

- JSON Schema;
- povolené operace;
- existenci parametrů;
- jednotky;
- kladné rozměry;
- reference;
- cyklické závislosti;
- constraints;
- výsledný feature;
- kompatibilitu verze.

---

## 24. CAD Compiler

Pipeline:

```text
CAD IR
  ↓
Schema Validation
  ↓
Semantic Validation
  ↓
Parameter Resolution
  ↓
Dependency Sorting
  ↓
CadQuery Construction
  ↓
B-Rep Validation
  ↓
Preview Tessellation
  ↓
STEP/STL/Python Export
```

### 24.1 Determinismus

Pro stejné:

- CAD IR;
- compiler;
- CAD runtime;
- parametry;

musí vzniknout geometricky ekvivalentní výsledek.

Binární STEP hash nemusí být totožný.

### 24.2 Topological naming

Nepoužívat trvalé reference:

```text
Face 7
Edge 12
```

Preferovat:

- datum planes;
- datum axes;
- geometrické selektory;
- stabilní feature IDs.

### 24.3 Fillet/chamfer

Po každé operaci:

1. ověřit B-Rep;
2. ověřit očekávanou topologii;
3. při selhání vrátit diagnostiku;
4. neoznačit model za validní.

### 24.4 Export

```text
model.cad.json
model.py
model.step
model.stl
```

První dva soubory zachovávají editovatelnost.

---

## 25. Parametrická optimalizace

### 25.1 Oddělení problémů

Topologická otázka:

```text
Které prvky existují?
```

Parametrická otázka:

```text
Jaké mají rozměry?
```

Nesmějí být sloučeny do jedné neomezené AI úlohy.

### 25.2 Analytická vrstva

Optimalizovat:

- roviny;
- osy;
- středy;
- poloměry;
- vzdálenosti;
- úhly;
- rozteče.

### 25.3 CAD-level vrstva

Porovnávat povrch vytvořeného CAD se skenem.

Spouštět až po levnější analytické vrstvě.

### 25.4 Účelová funkce

```text
E(p) =
    E_observations(p)
  + E_surface(p)
  + E_soft_constraints(p)
  + E_regularization(p)
```

HARD constraints se nevkládají jen jako vysoká penalizace.

### 25.5 Normalizace

Při známé spolehlivé nejistotě:

```text
normalized_residual =
    (predicted - measured) / sigma
```

Neznámou sigma nevymýšlet.

### 25.6 Robustnost

- Huber loss;
- multistart;
- limit iterací;
- timeout;
- uložený seed;
- diagnostika.

### 25.7 Nevalidní iterace

Pokud vznikne nevalidní B-Rep:

1. odmítnout iteraci;
2. uložit parametry;
3. zmenšit krok;
4. případně změnit inicializaci;
5. po limitu označit kandidáta za nestabilní.

---

## 26. Nezávislá validace

### L1 — Datová validace

CAD IR a parametry jsou platné.

### L2 — B-Rep

Kontrolovat:

- platnost shape;
- objem;
- počet solidů;
- odpojené části;
- degenerace.

### L3 — Constraints

Kontrolovat:

- tvrdé rozměry;
- geometrické vztahy;
- topologické požadavky.

### L4 — Surface agreement

Měřit vzdálenost bodů skenu k CAD povrchu.

Nepoužívat pouze nearest vertex.

### L5 — STEP round-trip

1. Export STEP.
2. Reimport.
3. Ověřit validitu.
4. Porovnat objem.
5. Porovnat bounding box.
6. Porovnat počet solidů.

### L6 — Parametrická stabilita

Pro důležité volné parametry:

1. malá změna;
2. rebuild;
3. kontrola validity;
4. kontrola zachování konstrukčního významu.

### 26.1 Metriky

```text
median_surface_distance_mm
p95_surface_distance_mm
fraction_within_tolerance
critical_feature_error_mm
constraint_violation_count
rebuild_success_rate
```

### 26.2 Regionální vážení

Hustá malá oblast nesmí dominovat celému score.

Použít prostorové nebo regionální vážení.

### 26.3 Výsledné stavy

```text
VERIFIED_PARAMETRIC
PARAMETRIC_REVIEW
PARTIAL_RECONSTRUCTION
INSUFFICIENT_DATA
FAILED
```

`VERIFIED_PARAMETRIC` znamená splnění definovaných validačních testů, nikoli univerzální záruku metrologické přesnosti.

---

# ČÁST VI — PERSISTENCE A PROCESY

## 27. SQLite databáze

SQLite ukládá metadata, nikoli velké mesh soubory.

Základní tabulky:

```text
projects
assets
artifacts
observations
constraints
workflows
jobs
events
coordinate_frames
observation_regions
features
feature_relations
hypotheses
hypothesis_assumptions
cad_candidates
cad_parameters
validation_runs
job_dependencies
job_attempts
questions
decisions
schema_migrations
```

### 27.1 Počáteční SQL schéma

```sql
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mode TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    schema_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    original_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    producer_job_id TEXT,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE observations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    source_artifact_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(source_artifact_id) REFERENCES artifacts(id)
);

CREATE TABLE constraints (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    hardness TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source TEXT NOT NULL,
    locked INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE workflows (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    state TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    checkpoint_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    state TEXT NOT NULL,
    project_revision INTEGER NOT NULL,
    input_hash TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    result_artifact_id TEXT,
    error_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workflow_id) REFERENCES workflows(id)
);

CREATE TABLE events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    workflow_id TEXT,
    job_id TEXT,
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
```

Toto je počáteční schéma, nikoli kompletní produkční migrace všech vyjmenovaných tabulek.

### 27.2 Optimistická konkurence

Každá mutace obsahuje:

```json
{
  "expected_revision": 42
}
```

Pokud má projekt revizi 43:

```text
HTTP 409
PROJECT_REVISION_CONFLICT
```

### 27.3 Zastaralé workery

Worker spuštěný na revizi 42 nesmí přepsat aktuální stav revize 43.

Jeho výstup lze uložit jako historický artefakt, ale nesmí se stát aktuálním výsledkem bez nové validace.

---

## 28. Artifact Store

Struktura:

```text
projects/
└── project-001/
    ├── project.sqlite
    ├── assets/
    ├── artifacts/
    ├── exports/
    ├── temp/
    └── logs/
```

### 28.1 Neměnnost

Asset ani dokončený Artifact se nepřepisuje.

Nový výpočet vytváří nový artefakt.

### 28.2 Integrita

Použít SHA-256.

### 28.3 Atomické publikování

1. Zapisovat do temp.
2. Uzavřít soubor.
3. Ověřit hash.
4. Přesunout do finálního umístění.
5. Zapsat metadata do SQLite.
6. Při restartu rekoncilovat osiřelé soubory.

### 28.4 Cache key

```text
SHA256(
    tool_name
  + tool_version
  + canonical_parameters
  + ordered_input_hashes
  + relevant_constraints_hash
)
```

### 28.5 Selektivní invalidace

| Změna | Invalidovat | Zachovat |
|---|---|---|
| Průměr otvoru | CAD, validaci, export | Raw, kalibraci, měření |
| Kalibrace | Všechna downstream měření | Raw |
| Topologie | CAD a downstream | Evidence |
| AI model | AI hypotézy | Deterministickou geometrii |

---

## 29. Worker protokol

### 29.1 Manifest

```json
{
  "schema_version": 1,
  "job_id": "job-001",
  "project_id": "project-001",
  "project_revision": 42,
  "tool": "geometry.fit_plane",
  "tool_version": "1.0.0",
  "input_artifact_ids": [
    "artifact-001"
  ],
  "parameters": {
    "distance_threshold_mm": 0.15,
    "max_iterations": 2000,
    "random_seed": 12345
  },
  "limits": {
    "timeout_seconds": 120,
    "memory_budget_mb": 4096,
    "cpu_threads": 8
  },
  "output_directory": "temp/job-001"
}
```

### 29.2 Stdout

Pouze JSON Lines:

```json
{"type":"STARTED","job_id":"job-001"}
{"type":"PROGRESS","completed":1,"total":4}
{"type":"HEARTBEAT","job_id":"job-001"}
{"type":"SUCCEEDED","manifest":"result.json"}
```

### 29.3 Stderr

Lidské logy a diagnostika.

### 29.4 Limity

```text
timeout_seconds
max_attempts
memory_budget_mb
cpu_threads
requires_gpu
can_cancel
```

### 29.5 Pád

Backend:

1. zaznamená exit code;
2. vyhodnotí timeout;
3. označí job za failed;
4. uloží diagnostiku;
5. rozhodne o retry;
6. nepřijme částečný artefakt.

---

## 30. Workflow Orchestrator

Stavy:

```text
CREATED
RUNNING
WAITING_FOR_INPUT
PAUSING
PAUSED
RESUMING
COMPLETED
FAILED_RECOVERABLE
FAILED_TERMINAL
CANCELLED
```

### 30.1 Přechody

```text
CREATED → RUNNING

RUNNING → WAITING_FOR_INPUT
RUNNING → PAUSING
RUNNING → COMPLETED
RUNNING → FAILED_RECOVERABLE
RUNNING → FAILED_TERMINAL

PAUSING → PAUSED

PAUSED → RESUMING
PAUSED → CANCELLED

RESUMING → RUNNING

WAITING_FOR_INPUT → RUNNING
WAITING_FOR_INPUT → CANCELLED
```

### 30.2 Rozhodovací logika

```python
def choose_next_action(ctx):
    if not ctx.scale_verified:
        return "REQUEST_CALIBRATION"

    if ctx.has_hard_constraint_conflicts:
        return "RESOLVE_CONSTRAINTS"

    if ctx.has_unresolved_critical_geometry:
        if ctx.has_useful_untried_analysis:
            return "RUN_GEOMETRY_ANALYSIS"
        return "ASK_USER"

    if not ctx.hypotheses:
        return "GENERATE_HYPOTHESES"

    if not ctx.cad_candidates:
        return "BUILD_CAD_CANDIDATES"

    if ctx.has_unoptimized_candidates:
        return "OPTIMIZE_CANDIDATES"

    if ctx.has_unvalidated_candidates:
        return "VALIDATE_CANDIDATES"

    if ctx.has_recoverable_failures:
        return "DIAGNOSE_AND_REPAIR"

    return "FINAL_REVIEW"
```

### 30.3 Tool Registry

```json
{
  "name": "geometry.fit_cylinder",
  "version": "1.0.0",
  "input_types": [
    "POINT_CLOUD_REGION"
  ],
  "output_types": [
    "CYLINDER_OBSERVATION"
  ],
  "requires_calibration": true,
  "requires_gpu": false,
  "timeout_seconds": 120,
  "max_attempts": 2
}
```

### 30.4 Před spuštěním

Ověřit:

- typy vstupů;
- jejich integritu;
- revizi projektu;
- zdroje;
- oprávnění;
- cache;
- ekvivalentní běžící úlohy.

---

## 31. Lokální API

Prefix:

```text
/api/v1/
```

### 31.1 Endpointy

```text
POST   /projects
GET    /projects
GET    /projects/{id}
PATCH  /projects/{id}

POST   /projects/{id}/assets/import
GET    /projects/{id}/assets

POST   /projects/{id}/calibration

POST   /projects/{id}/geometry/analyze
GET    /projects/{id}/observations

GET    /projects/{id}/constraints
POST   /projects/{id}/constraints
PATCH  /projects/{id}/constraints/{constraint_id}

GET    /projects/{id}/hypotheses
POST   /projects/{id}/hypotheses/generate

GET    /projects/{id}/cad/candidates
POST   /projects/{id}/cad/build
PATCH  /projects/{id}/cad/parameters/{parameter_id}

POST   /projects/{id}/validation/run
GET    /projects/{id}/validation

POST   /projects/{id}/exports

GET    /projects/{id}/workflows
POST   /projects/{id}/workflows

POST   /workflows/{id}/pause
POST   /workflows/{id}/resume
POST   /workflows/{id}/cancel

GET    /projects/{id}/questions
POST   /questions/{id}/resolve

GET    /projects/{id}/events
```

### 31.2 Analýza

```http
POST /api/v1/projects/project-001/geometry/analyze
```

```json
{
  "expected_revision": 12,
  "asset_id": "asset-001",
  "profile": "MECHANICAL_PART",
  "requested_detectors": [
    "PLANE",
    "CYLINDER",
    "CIRCLE",
    "THICKNESS"
  ]
}
```

Odpověď:

```json
{
  "request_id": "req-001",
  "workflow_id": "workflow-001",
  "state": "QUEUED"
}
```

### 31.3 Chyby

```json
{
  "error": {
    "code": "CONSTRAINT_CONFLICT",
    "message": "Parameter conflicts with a locked constraint",
    "details": {
      "parameter_id": "hole_diameter",
      "constraint_ids": [
        "constraint-001"
      ]
    },
    "retryable": false
  }
}
```

### 31.4 Události

```text
JOB_QUEUED
JOB_STARTED
JOB_PROGRESS
JOB_SUCCEEDED
JOB_FAILED
JOB_CANCELLED
QUESTION_CREATED
QUESTION_RESOLVED
HYPOTHESIS_CREATED
CAD_UPDATED
VALIDATION_UPDATED
WORKFLOW_STATE_CHANGED
```

### 31.5 SSE

Doporučený model:

```text
HTTP commands + SSE events
```

Události mají monotónní sequence number.

Po reconnectu GUI požádá o události od posledního známého čísla.

---

# ČÁST VII — AI, OPENCODE A GUI

## 32. Lokální AI

Role:

```text
INTENT_INTERPRETER
GEOMETRY_PLANNER
HYPOTHESIS_GENERATOR
CAD_IR_GENERATOR
FAILURE_DIAGNOSTICIAN
CLARIFICATION_ASSISTANT
```

### 32.1 Model Registry

```json
{
  "model_id": "planner-local",
  "runtime": "llama.cpp",
  "model_path": "models/planner.gguf",
  "sha256": "...",
  "context_size": 8192,
  "capabilities": [
    "TEXT",
    "STRUCTURED_OUTPUT"
  ],
  "verified": true
}
```

### 32.2 Výběr modelu

Model vybírat podle:

- validního JSON;
- schema validity;
- správných referencí;
- správných tool calls;
- úspěšnosti CAD kompilace;
- počtu oprav;
- time-to-valid-CAD;
- VRAM;
- TTFT;
- tokens/s.

### 32.3 RTX 5070 Ti 16 GB

Výchozí strategie:

- jeden větší model současně;
- geometrie převážně na CPU;
- rezerva VRAM pro GUI;
- kontrola KV cache;
- sekvenční přepínání modelů;
- fallback při OOM.

### 32.4 Kvantizace

Benchmarkovat:

```text
Q4_K_M
Q5_K_M
MXFP4
NVFP4
```

Pouze u skutečně podporovaných kombinací modelu a runtime.

Nepředpokládat automaticky, že NVFP4 nebo MXFP4 bude nejlepší.

### 32.5 AI repair loop

```text
AI Proposal
   ↓
JSON Schema
   ↓
Semantic Validation
   ↓
Constraint Validation
   ↓
Deterministic Tool
   ↓
Independent Validation
```

Počet oprav musí být omezený.

---

## 33. OpenCode integrace

### 33.1 Terminál

```text
OpenCode
   ↓
Windows ConPTY
   ↓
Rust PTY Manager
   ↓
Tauri IPC
   ↓
xterm.js
```

Povinné funkce:

- stdin;
- stdout;
- resize;
- scrollback;
- copy/paste;
- restart;
- exit detection;
- bezpečné ukončení.

### 33.2 MCP nástroje

```text
project.get_context
project.list_observations
project.list_constraints

geometry.inspect_region
geometry.fit_plane
geometry.fit_cylinder
geometry.measure_distance

cad.list_candidates
cad.get_parameters
cad.set_parameter
cad.rebuild
cad.validate

question.get_pending
question.resolve

workflow.get_status
workflow.pause
workflow.resume
workflow.cancel
```

### 33.3 Oprávnění

```text
READ
PROJECT_WRITE
SYSTEM_EXEC
```

Produkční profil:

```text
READ          → allow
PROJECT_WRITE → ask / allowlist
SYSTEM_EXEC   → deny

webfetch      → deny
websearch     → deny
external dirs → deny
general edit  → deny
general bash  → deny
```

### 33.4 Oddělení režimů

**Produkční OpenCode**

Pracuje s projektem přes omezené MCP.

**Vývojářský OpenCode**

Může upravovat zdrojový kód pouze v samostatně povoleném režimu.

Tyto režimy nesmějí sdílet neomezená oprávnění.

---

## 34. GUI

### 34.1 Hlavní rozložení

```text
┌──────────────────────────────────────────────────────┐
│ Project | Import | Analyze | CAD | Export | Settings │
├────────────┬─────────────────────────┬───────────────┤
│            │                         │               │
│ Project    │                         │ Evidence      │
│ Tree       │        3D VIEWER        │ Constraints   │
│            │                         │ Hypotheses    │
│ Features   │                         │ Parameters    │
│            │                         │               │
├────────────┴─────────────────────────┴───────────────┤
│ Jobs | Events | Validation | OpenCode Terminal        │
└──────────────────────────────────────────────────────┘
```

### 34.2 Viewer

- orbit;
- pan;
- zoom;
- fit;
- ortografická kamera;
- perspektivní kamera;
- výběr bodu;
- výběr regionu;
- měření vzdálenosti;
- měření úhlu;
- roviny;
- osy;
- válce;
- CAD overlay;
- deviation heatmap.

### 34.3 Velké skeny

Použít:

- LOD;
- chunking;
- postupné načítání;
- GPU memory budget.

### 34.4 Evidence panel

Zobrazit:

```text
Value
Unit
Uncertainty
Source
Algorithm
Quality
Status
```

Kliknutí zvýrazní zdrojový region.

### 34.5 Constraints panel

- vytvořit;
- upravit;
- zamknout;
- odemknout;
- zobrazit konflikt;
- zobrazit původ.

### 34.6 Hypothesis panel

- konstrukční strategie;
- důkazy;
- předpoklady;
- parametry;
- CAD stav;
- validace.

### 34.7 Jobs

Zobrazovat skutečný stav.

Pokud není znám celkový rozsah práce, neukazovat falešné procento.

---

## 35. Design Around Scan

Datové typy:

```text
ReferenceGeometry
ContactRegion
ForbiddenVolume
ClearanceConstraint
MountingPoint
AssemblyDirection
ManufacturingProfile
```

### 35.1 Workflow

1. Import referenční geometrie.
2. Kalibrace.
3. Kontaktní oblasti.
4. Zakázané oblasti.
5. Vůle.
6. Montážní body.
7. Konstrukční šablona.
8. CAD generování.
9. Kolize.
10. Montážní dráha.
11. Export.

### 35.2 Vůle

Explicitní parametr:

```text
clearance = 0.30 mm
```

### 35.3 Neúplný sken

Výsledky:

```text
VERIFIED_CLEARANCE
POSSIBLE_COLLISION
UNKNOWN_DUE_TO_INCOMPLETE_SCAN
```

### 35.4 Montážní dráha

V1 podporuje jednoduchou lineární montážní dráhu.

Kolize kontrolovat podél celé dráhy, nejen v konečné poloze.

---

# ČÁST VIII — BEZPEČNOST, DISTRIBUCE A TESTY

## 36. Bezpečnost

Hrozby:

- poškozený mesh;
- path traversal;
- pád CAD knihovny;
- nekonečný výpočet;
- lokální neautorizované API;
- prompt injection;
- neomezený agentní kód;
- poškození projektu;
- GPU OOM;
- paralelní konflikty.

### 36.1 Opatření

- vstupní validace;
- limity velikosti;
- izolované workery;
- timeouty;
- session token;
- omezené MCP;
- revize;
- checkpointy;
- resource scheduler;
- procesní allowlist.

### 36.2 Lokální API

Použít:

- loopback;
- náhodný port;
- session token;
- kontrolu klientského původu.

Samotný loopback nestačí.

### 36.3 Prompt injection

Názvy souborů, poznámky a obsah vstupů jsou data.

Nesmějí se automaticky považovat za systémové instrukce.

### 36.4 Windows izolace

Úrovně:

1. Tauri allowlist.
2. Job Objects a limity.
3. Volitelně AppContainer nebo jiná ověřená izolace.

AppContainer/Win32 isolation je samostatný technický experiment, nikoli předpokládaná hotová funkce.

---

## 37. Windows packaging

### 37.1 Kritické riziko

CadQuery a OpenCascade mají nativní závislosti.

Packaging ověřit v etapě 0.

### 37.2 Postup

1. Minimální CAD worker.
2. Kompatibilní prostředí.
3. Zabalený runtime.
4. Test na čistém Windows.
5. STEP export.
6. STEP import.
7. Spuštění z Tauri.
8. Odinstalace.

### 37.3 llama.cpp

Použít kompatibilní Windows CUDA build nebo ověřený offline instalační balíček.

### 37.4 Modely

Oddělit od hlavního instalátoru.

Podporovat:

- import GGUF;
- SHA-256;
- registry;
- lokální benchmark;
- přepínání.

### 37.5 Licence

Auditovat:

- aplikaci;
- CadQuery;
- OpenCascade;
- Open3D;
- llama.cpp;
- OpenCode;
- modely;
- runtime závislosti.

### 37.6 Release gate

```text
clean Windows VM
network disabled
installer
uninstaller
scan → CAD → STEP
OpenCode + local model
crash recovery
worker timeout
project reopen
license inventory
dependency manifest
model hash verification
```

---

## 38. Testovací strategie

### 38.1 Syntetické rodiny

```text
plate-with-holes
L-bracket
stepped-shaft
flange
spacer
adapter-ring
mounting-block
simple-enclosure
ribbed-bracket
patterned-plate
```

### 38.2 Varianty

```text
clean
noise_sigma_0_05_mm
noise_sigma_0_20_mm
outliers
partial_coverage
rotated_coordinates
unknown_scale
damaged_feature
```

### 38.3 Ground truth

Každý fixture obsahuje:

```text
ground_truth.cad.json
ground_truth.py
ground_truth.step
parameters.json
topology.json
scan_config.json
random_seed
```

### 38.4 Reálné skeny

Minimálně 15 fyzických dílů s nezávisle změřenými kritickými rozměry.

### 38.5 Nejednoznačné případy

Minimálně 10 scénářů, kde správná odpověď může být `UNKNOWN`, `REVIEW` nebo otázka uživateli.

### 38.6 Unit testy

```text
test_units
test_transforms
test_constraints
test_cad_ir
test_cache_keys
test_state_machine
test_project_revisions
```

### 38.7 Geometry testy

```text
test_plane_fit
test_cylinder_fit
test_circle_fit
test_hole_detection
test_thickness
test_symmetry
test_partial_coverage
```

### 38.8 CAD testy

```text
test_box_compilation
test_extrusion
test_hole_pattern
test_boolean_cut
test_step_roundtrip
test_parameter_rebuild
```

### 38.9 Recovery testy

```text
test_backend_restart
test_worker_crash
test_worker_timeout
test_cancel
test_resume
test_stale_result
```

### 38.10 Security testy

```text
test_path_traversal
test_invalid_token
test_invalid_schema
test_oversized_input
test_permission_denied
test_revision_conflict
```

---

## 39. Konkrétní akceptační testy

### T-CAL-01

Tři konzistentní reference vrátí správný scale.

Hrubý outlier vytvoří konflikt nebo outlier report.

### T-GEO-PLANE-01

Syntetická rovina s 20 % outlierů se fitne v předem definované toleranci.

Report obsahuje RMS, P95 a coverage.

### T-GEO-HOLE-01

Samotná kružnice bez další topologické evidence zůstane `UNKNOWN`.

### T-CAD-IR-01

Záporná tloušťka se odmítne před CadQuery.

### T-CAD-BUILD-01

Změna tloušťky o ±10 % zachová validní B-Rep a čtyřotvorový pattern.

### T-VAL-STEP-01

STEP export/reimport zachová počet solidů a objem/bounding box v toleranci.

### T-WF-REV-01

Worker z revize 42 nepřepíše revizi 43.

### T-WF-CANCEL-01

Cancel ukončí procesní strom a nevytvoří platný částečný artefakt.

### T-AI-JSON-01

Nevalidní AI výstup má maximálně dva opravné pokusy.

### T-OC-01

OpenCode vyřeší otázku přes MCP, backend zvýší revizi a workflow pokračuje.

### T-PKG-01

Čistý Windows bez vývojových nástrojů dokončí offline scan→STEP.

---

## 40. Výkonnostní cíle

Pilotní cíle, nikoli garance:

| Operace | Cíl |
|---|---|
| Otevření projektu | do 5 s |
| Import 1 milionu bodů | do 30 s |
| Preview | do 15 s |
| Viewer LOD | cílově 30 FPS |
| Jednoduchý CAD rebuild | do 10 s |
| Recovery po restartu | do 15 s |
| Reakce GUI | bez blokování hlavního vlákna |

Měřit na cílovém hardwaru.

---

## 41. CI a regresní testy

Pořadí Windows CI:

```text
Python lint / type / unit
    ↓
TypeScript / Vitest
    ↓
Rust fmt / clippy / tests
    ↓
JSON Schema compatibility
    ↓
SQLite migration tests
    ↓
Synthetic geometry regression
    ↓
CAD smoke + STEP round-trip
    ↓
Backend integration
    ↓
Tauri build
```

GPU benchmarky mohou běžet na dedikovaném RTX 5070 Ti runneru, ne nutně na každém PR.

---

# ČÁST IX — IMPLEMENTAČNÍ PLÁN

## 42. Etapy vývoje

### ETAPA 0 — Proveditelnost

Úkoly:

- monorepo;
- Python prostředí;
- Open3D;
- CadQuery;
- STEP round-trip;
- llama.cpp CUDA;
- OpenCode;
- ConPTY;
- Tauri sidecar;
- Windows packaging.

**Gate:** Kritické technologie fungují bez WSL.

### ETAPA 1 — Projektové jádro

- datové typy;
- JSON Schema;
- SQLite migrace;
- Artifact Store;
- revize;
- atomické ukládání;
- event log;
- recovery.

**Gate:** Projekt lze bezpečně uložit a obnovit.

### ETAPA 2 — Geometrie

- PLY/OBJ/STL;
- diagnostika;
- kalibrace;
- frames;
- spatial index;
- normály;
- LOD;
- roviny;
- válce;
- kružnice;
- otvory;
- tloušťka;
- symetrie;
- nejistota.

**Gate:** Základní mechanické prvky lze měřit.

### ETAPA 3 — Konstrukční logika

- Evidence Store;
- provenance;
- Feature Graph;
- stabilní IDs;
- constraints;
- konflikty;
- hypotézy;
- porovnání.

**Gate:** Fakta a předpoklady jsou oddělené.

### ETAPA 4 — CAD

- CAD IR;
- parser;
- schema validator;
- semantic validator;
- resolver;
- dependency ordering;
- extrude;
- cylinder;
- boolean;
- hole pattern;
- CadQuery source;
- STEP/STL;
- worker isolation.

**Gate:** Vzniká editovatelný CAD.

### ETAPA 5 — Validace

- B-Rep;
- constraints;
- surface distance;
- coverage-aware comparison;
- heatmap;
- STEP round-trip;
- rebuild;
- fitting.

**Gate:** Kvalita je numericky ověřitelná.

### ETAPA 6 — Orchestrátor

- workflow state machine;
- job state machine;
- Tool Registry;
- DAG;
- cache;
- invalidace;
- retry;
- timeout;
- pause/resume;
- cancel;
- questions;
- scheduler;
- recovery.

**Gate:** Workflow se bezpečně adaptuje.

### ETAPA 7 — AI a OpenCode

- llama.cpp manager;
- model registry;
- VRAM monitoring;
- structured output;
- AI role;
- ConPTY;
- xterm.js;
- MCP;
- permissions;
- question handoff.

**Gate:** Otázka → odpověď → pokračování.

### ETAPA 8 — GUI

- Tauri shell;
- dashboard;
- import wizard;
- calibration;
- viewer;
- selection;
- measurements;
- Evidence;
- Constraints;
- Hypotheses;
- CAD;
- Jobs;
- Validation;
- Export;
- OpenCode.

**Gate:** Rekonstrukci lze dokončit v jedné aplikaci.

### ETAPA 9 — Design Around

- reference geometry;
- contact regions;
- forbidden volumes;
- clearance;
- bracket templates;
- collision;
- assembly direction.

**Gate:** Nový díl kolem skenu je validován.

### ETAPA 10 — Release

- backend packaging;
- OCCT dependencies;
- llama.cpp;
- OpenCode;
- Model Manager;
- licence;
- instalátor;
- offline test;
- clean Windows;
- recovery;
- uninstaller.

**Gate:** Samostatně instalovatelná aplikace.

---

## 43. První vertikální prototyp

Požadovaný CLI příkaz:

```text
scan2cad reconstruct input.ply --template plate
```

Výstupy:

```text
import_report.json
observations.json
cad_ir.json
model.py
model.step
validation.json
```

Pipeline:

```text
PLY
→ Import
→ Calibration
→ Plane Fitting
→ Dimensions
→ CAD IR
→ CadQuery
→ STEP
→ Validation
```

### 43.1 Povolená zjednodušení

První prototyp smí předpokládat jednoduchou destičku.

Nesmí falšovat měření.

### 43.2 Akceptace

- sken se načte;
- měřítko je potvrzené;
- rozměry jsou změřené;
- CAD IR je validní;
- CadQuery vytvoří solid;
- STEP lze načíst;
- validace obsahuje skutečné metriky.

---

## 44. Prvních dvacet pracovních dnů

| Den | Úkol | Ověřitelný výstup |
|---|---|---|
| 1 | Repo, Git, Python, Node, Rust | Reprodukovatelný bootstrap |
| 2 | CadQuery smoke | STEP export/import |
| 3 | Open3D a PLY | Import report |
| 4 | llama.cpp CUDA | Model benchmark |
| 5 | OpenCode + lokální provider | Funkční agentní spojení |
| 6 | ConPTY | Interaktivní terminál |
| 7 | CAD packaging spike | Worker mimo dev env |
| 8 | Pydantic kontrakty | Validované modely |
| 9 | JSON Schema | Kontraktové testy |
| 10 | SQLite + Artifact Store | Uložení/obnova |
| 11 | Kalibrace a frames | Test transformací |
| 12 | Plane fitting | První Observation |
| 13 | Robustní refinement | RMS/P95 |
| 14 | Kružnice a otvor — prototyp | Konzervativní klasifikace |
| 15 | Syntetické fixture | Ground truth |
| 16 | CAD IR | Validní plate schema |
| 17 | Plate compiler | Parametrický CAD |
| 18 | Validace a STEP | Round-trip report |
| 19 | CLI vertikální řez | PLY→STEP |
| 20 | Benchmark a review | Go/no-go rozhodnutí |

Dny 1–14 tvoří první technologickou a geometrickou kontrolu.

Dny 15–20 dokončují vertikální řez.

---

## 45. Konkrétní implementační backlog

Následující úkoly jsou určeny k samostatnému zadávání OpenCode.

### TASK-001 — CAD Runtime Feasibility

**Soubory:**

```text
scripts/cad_smoke.py
docs/adr/001-cad-runtime.md
tests/cad/test_step_roundtrip.py
```

**Úkol:**

- vytvořit jednoduchý solid;
- exportovat STEP;
- reimportovat STEP;
- ověřit objem a validitu;
- zaznamenat verze runtime.

**Hotovo, pokud:**

- test projde na Windows;
- vznikne skutečný STEP;
- není potřeba WSL.

### TASK-002 — Geometry Runtime Feasibility

**Soubory:**

```text
scripts/geometry_smoke.py
tests/geometry/test_ply_import.py
```

**Úkol:**

- načíst PLY;
- zkontrolovat konečné souřadnice;
- vypsat bounding box;
- uložit diagnostiku.

### TASK-003 — Contract Models

**Soubory:**

```text
backend/scan2cad/domain/geometry/observations.py
backend/scan2cad/domain/cad_ir/models.py
contracts/jsonschema/observation.schema.json
contracts/jsonschema/cad_ir.schema.json
```

**Úkol:**

- Pydantic modely;
- JSON Schema;
- pozitivní a negativní testy.

### TASK-004 — Units and Frames

**Soubory:**

```text
backend/scan2cad/domain/geometry/transforms.py
tests/unit/test_transforms.py
```

**Úkol:**

- transformace mezi frames;
- validace matice;
- explicitní scale;
- round-trip test.

### TASK-005 — Project Persistence

**Soubory:**

```text
migrations/sqlite/0001_initial.sql
backend/scan2cad/infrastructure/database/
tests/integration/test_project_persistence.py
```

**Úkol:**

- projekt;
- revize;
- event log;
- reopen.

### TASK-006 — Artifact Store

**Soubory:**

```text
backend/scan2cad/infrastructure/artifacts/store.py
tests/unit/test_artifact_store.py
```

**Úkol:**

- SHA-256;
- temp write;
- atomic publish;
- recovery.

### TASK-007 — Plane Fitting

**Soubory:**

```text
backend/scan2cad/domain/geometry/plane_fit.py
tests/geometry/test_plane_fit.py
```

**Úkol:**

- RANSAC;
- refinement;
- RMS;
- P95;
- coverage.

### TASK-008 — Cylinder Fitting

**Soubory:**

```text
backend/scan2cad/domain/geometry/cylinder_fit.py
tests/geometry/test_cylinder_fit.py
```

**Úkol:**

- osa;
- radius;
- robustní loss;
- angular coverage;
- stability report.

### TASK-009 — Hole Detection

**Soubory:**

```text
backend/scan2cad/domain/features/hole_detection.py
tests/geometry/test_hole_detection.py
```

**Úkol:**

- kruhové kontury;
- válcová evidence;
- topologická klasifikace;
- `UNKNOWN` při nedostatku důkazů.

### TASK-010 — Constraint Engine

**Soubory:**

```text
backend/scan2cad/domain/constraints/
tests/unit/test_constraints.py
```

**Úkol:**

- HARD/SOFT;
- relational;
- topology;
- konflikt;
- lock.

### TASK-011 — CAD IR Validator

**Soubory:**

```text
backend/scan2cad/domain/cad_ir/validators.py
tests/unit/test_cad_ir.py
```

**Úkol:**

- schema;
- reference;
- dependency graph;
- cykly;
- rozměrové podmínky.

### TASK-012 — Plate Compiler

**Soubory:**

```text
backend/scan2cad/domain/cad_ir/compiler.py
tests/cad/test_plate_compiler.py
```

**Úkol:**

- `EXTRUDED_RECTANGLE`;
- `HOLE_PATTERN`;
- validní B-Rep;
- parametrický rebuild.

### TASK-013 — STEP Validation

**Soubory:**

```text
backend/scan2cad/domain/validation/step_roundtrip.py
tests/cad/test_step_roundtrip.py
```

**Úkol:**

- export;
- reimport;
- volume/bbox/solids comparison.

### TASK-014 — Worker Protocol

**Soubory:**

```text
backend/scan2cad/infrastructure/workers/
contracts/jsonschema/job_manifest.schema.json
tests/recovery/test_worker_crash.py
```

**Úkol:**

- manifest;
- JSONL;
- timeout;
- cancel;
- failure diagnostics.

### TASK-015 — Workflow State Machine

**Soubory:**

```text
backend/scan2cad/application/workflows/state_machine.py
tests/unit/test_state_machine.py
```

**Úkol:**

- povolené přechody;
- checkpoint;
- restart;
- stale revision.

### TASK-016 — HTTP API

**Soubory:**

```text
backend/scan2cad/api/
contracts/openapi/openapi.yaml
tests/integration/test_api.py
```

**Úkol:**

- projekty;
- analýza;
- constraints;
- CAD;
- validace;
- chyby;
- revize.

### TASK-017 — Viewer

**Soubory:**

```text
apps/desktop/src/features/viewer/
```

**Úkol:**

- mesh;
- orbit/pan/zoom;
- LOD;
- selection;
- CAD overlay.

### TASK-018 — OpenCode Terminal

**Soubory:**

```text
apps/desktop/src-tauri/src/conpty.rs
apps/desktop/src/features/terminal/
```

**Úkol:**

- spawn;
- input/output;
- resize;
- exit;
- cleanup.

### TASK-019 — MCP Integration

**Soubory:**

```text
backend/scan2cad/infrastructure/opencode/
tests/security/test_mcp_permissions.py
```

**Úkol:**

- read tools;
- write approval;
- deny system execution;
- question resolution.

### TASK-020 — Windows Release Spike

**Soubory:**

```text
packaging/windows/
scripts/package_backend.ps1
scripts/package_desktop.ps1
scripts/verify_offline.ps1
```

**Úkol:**

- clean machine;
- offline;
- installer;
- uninstaller;
- CAD worker;
- model runtime.

---

## 46. Pravidla pro zadávání úkolů OpenCode

Každé zadání musí obsahovat:

```text
Task ID
Goal
Files allowed to change
Interfaces
Dependencies
Acceptance tests
Failure cases
Definition of Done
```

### 46.1 Zakázané chování

OpenCode nesmí:

- ignorovat testy;
- vydávat mock za hotovou funkci;
- měnit API bez kontraktu;
- obcházet validaci;
- používat WSL;
- přidat povinný cloud;
- tvrdit, že packaging funguje bez testu.

### 46.2 Report

```text
Implemented:
...

Changed files:
...

Tests executed:
...

Tests passed:
...

Known limitations:
...

Next dependency:
...
```

---

## 47. Definition of Done

Úkol je dokončen pouze pokud:

1. Existuje funkční implementace.
2. Existují testy.
3. Testy prošly.
4. Jsou definované chybové stavy.
5. Jsou dodrženy kontrakty.
6. Existuje diagnostika.
7. Funguje na podporovaném Windows.
8. Nejsou skryté závislosti.
9. Není obejita bezpečnost.
10. Mock není vydáván za dokončenou funkci.

---

## 48. Rizika

| Riziko | Dopad | Mitigace |
|---|---|---|
| OCCT/Python packaging | Kritický | Spike před GUI |
| Nedostatečná kvalita skenů | Vysoký | Kalibrace, nejistota |
| Neúplné skeny | Vysoký | Observation masks |
| Chybná topologie | Vysoký | Více hypotéz |
| Nestabilní boolean | Vysoký | CAD worker, validace |
| Topological naming | Vysoký | Datum references |
| GPU OOM | Střední/vysoký | Scheduler |
| OpenCode permissions | Kritický | Deny-by-default |
| Agentní smyčka | Vysoký | Budget a retry caps |
| DB/filesystem divergence | Vysoký | Atomic publish |
| Scope creep | Kritický | Deterministické MVP |
| Falešná jistota AI | Kritický | Provenance a validace |
| Drahá optimalizace | Vysoký | Analytický fitting první |

---

## 49. Pracnost

| Milník | Odhad |
|---|---:|
| Technický prototyp | 20–45 člověkodnů |
| Deterministické MVP | 80–150 člověkodnů |
| MVP s AI a OpenCode | 150–280 člověkodnů |
| Robustní V1 — základní rozsah | 345–565 člověkodnů |
| Robustní V1 — konzervativní plán | 400–700 člověkodnů |

Rozsahy nejsou harmonogramem pro jednoho člověka.

Závisí zejména na:

- kvalitě skenů;
- počtu CAD operací;
- benchmarkové sadě;
- Windows distribuci;
- požadované automatizaci.

---

## 50. Konečný akceptační scénář

Uživatel:

1. Otevře aplikaci.
2. Vytvoří projekt.
3. Importuje PLY.
4. Potvrdí jednotky.
5. Spustí analýzu.
6. Vidí měřené prvky.
7. Vidí kvalitu a původ.
8. Vidí nejednoznačnosti.
9. Vybere hypotézu.
10. Aplikace vytvoří CAD.
11. Optimalizuje parametry.
12. Validuje CAD.
13. Uživatel změní parametr.
14. CAD se přestaví.
15. Validace se opakuje.
16. Exportuje STEP.
17. Uloží projekt.
18. Zavře aplikaci.
19. Znovu ji otevře.
20. Pokračuje bez ztráty historie.

Vše funguje offline.

---

## 51. Kritéria dokončení V1.0

V1.0 je dokončená pouze pokud:

- běží nativně na Windows;
- nevyžaduje WSL;
- nevyžaduje internet;
- používá llama.cpp;
- má integrovaný OpenCode;
- podporuje PLY/OBJ/STL;
- má kalibraci;
- odděluje měření a předpoklady;
- má Feature Graph;
- má Constraint Engine;
- podporuje více hypotéz;
- používá CAD IR;
- generuje CadQuery Python;
- exportuje STEP/STL;
- numericky validuje CAD;
- optimalizuje parametry;
- má pause/resume/cancel;
- má checkpointy;
- má selektivní invalidaci;
- podporuje základní Design Around;
- zvládá pády workerů;
- má instalátor;
- má regresní benchmarky;
- dokumentuje limity.

---

# ČÁST X — SOUBORY, KTERÉ MUSÍ SKUTEČNĚ VZNIKNOUT

## 52. Povinné kontrakty

```text
contracts/jsonschema/observation.schema.json
contracts/jsonschema/constraint.schema.json
contracts/jsonschema/hypothesis.schema.json
contracts/jsonschema/cad_ir.schema.json
contracts/jsonschema/job_manifest.schema.json
contracts/jsonschema/validation.schema.json

contracts/openapi/openapi.yaml
```

## 53. Povinné doménové soubory

```text
backend/scan2cad/domain/cad_ir/models.py
backend/scan2cad/domain/cad_ir/validators.py
backend/scan2cad/domain/cad_ir/compiler.py

backend/scan2cad/domain/geometry/transforms.py
backend/scan2cad/domain/geometry/observations.py
backend/scan2cad/domain/geometry/plane_fit.py
backend/scan2cad/domain/geometry/cylinder_fit.py

backend/scan2cad/application/workflows/state_machine.py
backend/scan2cad/application/workflows/scheduler.py

backend/scan2cad/infrastructure/database/models.py
backend/scan2cad/infrastructure/artifacts/store.py
```

## 54. Povinné testy

```text
tests/unit/test_cad_ir.py
tests/unit/test_constraints.py
tests/unit/test_state_machine.py
tests/unit/test_transforms.py

tests/geometry/test_plane_fit.py
tests/geometry/test_cylinder_fit.py
tests/geometry/test_hole_detection.py

tests/cad/test_step_roundtrip.py
tests/cad/test_plate_compiler.py

tests/integration/test_plate_reconstruction.py
tests/integration/test_project_persistence.py

tests/recovery/test_worker_crash.py
tests/recovery/test_stale_result.py

tests/security/test_mcp_permissions.py
```

Každý soubor musí mít:

- účel;
- veřejné rozhraní;
- typy;
- chybové stavy;
- testy;
- pravidla kompatibility.

---

## 55. Nevyřešená technická rozhodnutí

Před produkční implementací je nutné ověřit:

1. Přesnou verzi Python/CadQuery/OCCT pro Windows.
2. Způsob balení nativních CAD závislostí.
3. Konkrétní mechanismus distribuce backendu.
4. Kompatibilní llama.cpp CUDA build pro RTX 5070 Ti.
5. Skutečnou podporu jednotlivých kvantizací.
6. OpenCode verzi a její permission konfiguraci.
7. ConPTY knihovnu a chování při ukončení.
8. Přesný formát projektu a migrační politiku.
9. Výchozí toleranční profily pro různé kvality skenů.
10. Volbu licencí a distribuci modelů.

Tyto body jsou **otevřená rozhodnutí**, nikoli hotové funkce.

---

## 56. Doporučené pořadí zahájení práce

**Nejprve:**

```text
CAD Runtime
    ↓
Geometry Runtime
    ↓
Contracts
    ↓
SQLite / Artifact Store
    ↓
Calibration
    ↓
Plane / Cylinder Fitting
    ↓
CAD IR
    ↓
Plate Compiler
    ↓
STEP Round-trip
    ↓
CLI Vertical Slice
```

**Potom:**

```text
Feature Graph
    ↓
Constraints
    ↓
Hypotheses
    ↓
Optimization
    ↓
Validation
    ↓
Orchestrator
    ↓
AI / OpenCode
    ↓
GUI
    ↓
Design Around
    ↓
Release
```

Výjimkou jsou technologické feasibility spikes, které se musí udělat včas, zejména Windows packaging, ConPTY a CUDA.

---

# 57. Závěrečná architektura

```text
USER GOAL
    ↓
IMPORT
    ↓
CALIBRATION
    ↓
GEOMETRY ANALYSIS
    ↓
OBSERVATIONS
    ↓
EVIDENCE STORE
    ↓
FEATURE GRAPH
    ↓
CONSTRAINT ENGINE
    ↓
MULTIPLE HYPOTHESES
    ↓
CAD IR
    ↓
CAD COMPILER
    ↓
PARAMETRIC CAD
    ↓
PARAMETER OPTIMIZATION
    ↓
INDEPENDENT VALIDATION
    ↓
USER REVIEW
    ↓
EXPORT
```

Nad pipeline:

```text
Workflow Orchestrator
Job Scheduler
Question Manager
Resource Scheduler
Recovery Manager
```

Vedle pipeline:

```text
llama.cpp
OpenCode
MCP Server
Artifact Store
Event Log
```

**Základní požadavek na výsledný produkt:**

Scan2CAD Studio musí vytvářet editovatelný parametrický konstrukční model s dohledatelnými měřeními, předpoklady, omezeními a nezávisle ověřenou geometrií.

Nejde o převodník mesh→STEP ani o chatbot, který pouze generuje přibližný CAD kód.

---

# 58. Co ještě není plně implementačně specifikováno

Tato sjednocená verze zachovává produktový a technický obsah v8 a v9, ale pro přímé automatizované programování bez dalších rozhodnutí stále chybějí samostatně dokončené:

- úplné JSON Schemas všech entit;
- všechny SQLite migrace včetně indexů a transakčních pravidel;
- kompletní OpenAPI kontrakt;
- přesný worker result manifest;
- kompletní pravidla stavových přechodů a recovery;
- produkční implementace geometrických algoritmů;
- kompletní CAD IR compiler všech operací;
- reprodukovatelná sada syntetických fixture;
- ověřený Windows packaging;
- naměřené benchmarky na RTX 5070 Ti;
- konkrétní kompatibilní verze a dependency lockfiles.

Tyto body nejsou vynechané z plánu: jsou explicitně uvedené jako **další implementační výstupy**, které musí vzniknout a projít testy.

---

**Konec sjednocené specifikace Scan2CAD Studio v10.0.**