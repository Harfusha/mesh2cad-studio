# Scan2CAD Studio — Implementační plán v1.0

> **Archivní plán W1–W8.** Tato kopie je historický původní plán; checkboxy a statusy nejsou aktuální backlog. Aktuální priority a otevřenou práci určuje `docs/SCAN2CAD_COMPLETION_PLAN.md`.

**Zdrojová specifikace:** `Scan2CAD_Studio_Master_Spec_v10.md`  
**Cílový produkt:** Scan2CAD Studio  
**Platforma:** Windows 11 x64  
**Vývojový režim:** Nejprve ChatGPT Project na webu, následně lokální implementace a ověřování  
**Hlavní pravidlo:** Každá dokončená položka musí mít konkrétní výstup a ověřitelné kritérium.

---

# Přehled implementačních vln

| Vlna | Prostředí | Hlavní cíl |
|---|---|---|
| 1 | ChatGPT Project na webu | Architektura, kontrakty, návrh kódu, testy, pracovní zadání |
| 2 | Lokální Windows | Ověření technologií a vytvoření funkčního základu |
| 3 | Lokální Windows | Import, kalibrace a geometrická analýza |
| 4 | Lokální Windows | Parametrický CAD, optimalizace a validace |
| 5 | Lokální Windows | Orchestrátor, databáze, recovery a GUI |
| 6 | Lokální Windows | Lokální AI, OpenCode, ConPTY a MCP |
| 7 | Lokální Windows | Design Around Scan |
| 8 | Lokální Windows | Testování, optimalizace, instalátor a V1.0 |

**Priorita:** Nejdříve dokončit deterministický převod jednoduchého skenu na parametrický CAD. AI a OpenCode se připojí až ke stabilním, otestovaným nástrojům.

---

# VLNA 1 — PŘÍPRAVA PROJEKTU V CHATGPT WEBU

## 1.1 Založení a organizace projektu

- [ ] **W1-001** — Vytvořit v ChatGPT nový projekt `Scan2CAD Studio`.
- [ ] **W1-002** — Vložit do projektu `Scan2CAD_Studio_Master_Spec_v10.md`.
- [ ] **W1-003** — Vložit tento implementační plán.
- [ ] **W1-004** — Nastavit projektové instrukce podle agentního promptu.
- [ ] **W1-005** — Určit hlavní zdroj pravdy: specifikace v10.0.
- [ ] **W1-006** — Vytvořit `docs/PROJECT_STATUS.md` s přehledem stavu projektu.
- [ ] **W1-007** — Vytvořit `docs/DECISIONS.md` pro otevřená rozhodnutí.
- [ ] **W1-008** — Vytvořit `docs/CHANGELOG_SPEC.md` pro změny zadání.
- [ ] **W1-009** — Vytvořit `docs/REQUIREMENTS_TRACEABILITY.md` pro propojení požadavků s implementací a testy.
- [ ] **W1-010** — Zavést pravidlo: agent pracuje vždy na jednom schváleném úkolu nebo úzce související skupině.

**Výstup:** Připravený projekt s jednoznačnou dokumentací a pracovním postupem.

## 1.2 Kontrola úplnosti specifikace

- [ ] **W1-011** — Projít všech 58 kapitol specifikace v10.0.
- [ ] **W1-012** — Vytvořit seznam funkčních požadavků `FR-xxx`.
- [ ] **W1-013** — Vytvořit seznam nefunkčních požadavků `NFR-xxx`.
- [ ] **W1-014** — Ke každému požadavku přiřadit implementační etapu.
- [ ] **W1-015** — Ke každému požadavku přiřadit minimálně jeden způsob ověření.
- [ ] **W1-016** — Označit požadavky jako `P0`, `MVP`, `V1` nebo `POST-V1`.
- [ ] **W1-017** — Oddělit potvrzená rozhodnutí od návrhů vyžadujících ověření.
- [ ] **W1-018** — Identifikovat nejasné nebo rozporné části specifikace.
- [ ] **W1-019** — Sepsat předpoklady, které zatím nebyly potvrzeny.
- [ ] **W1-020** — Navrhnout opravy specifikace bez automatického změnění původního zadání.

**Výstupy:**

```text
docs/REQUIREMENTS_TRACEABILITY.md
docs/SPEC_GAPS.md
docs/DECISIONS.md
```

**Kontrolní brána:** Každý požadavek má ID, prioritu, plánovanou komponentu a akceptační kritérium.

## 1.3 Architektura a technologická rozhodnutí

- [ ] **W1-021** — Zpracovat ADR pro Tauri 2 + React + TypeScript.
- [ ] **W1-022** — Zpracovat ADR pro Python + FastAPI.
- [ ] **W1-023** — Zpracovat ADR pro CadQuery + OpenCascade.
- [ ] **W1-024** — Zpracovat ADR pro Open3D + NumPy + SciPy + Trimesh.
- [ ] **W1-025** — Zpracovat ADR pro SQLite + Artifact Store.
- [ ] **W1-026** — Zpracovat ADR pro llama.cpp CUDA.
- [ ] **W1-027** — Zpracovat ADR pro OpenCode + ConPTY + xterm.js.
- [ ] **W1-028** — Zpracovat ADR pro oddělené geometry/CAD/validation workery.
- [ ] **W1-029** — Zpracovat ADR pro HTTP API + SSE.
- [ ] **W1-030** — Zpracovat ADR pro CAD IR jako autoritativní editovatelnou reprezentaci.
- [ ] **W1-031** — Navrhnout procesní diagram aplikace.
- [ ] **W1-032** — Navrhnout datový tok od skenu po STEP.
- [ ] **W1-033** — Definovat vlastníka každé databázové a souborové mutace.
- [ ] **W1-034** — Definovat hranice mezi deterministickým kódem a AI.
- [ ] **W1-035** — Sepsat seznam kompatibilitních testů, které musí proběhnout na Windows.

**Výstupy:**

```text
docs/adr/
docs/architecture/SYSTEM_ARCHITECTURE.md
docs/architecture/PROCESS_LIFECYCLE.md
docs/architecture/DATA_FLOW.md
docs/architecture/COMPATIBILITY_SPIKES.md
```

**Kontrolní brána:** Architektura má jasné odpovědnosti, procesní hranice a plán ověření rizikových technologií.

## 1.4 Struktura repozitáře

- [ ] **W1-036** — Připravit definitivní strom monorepa.
- [ ] **W1-037** — Rozdělit backend na `api`, `application`, `domain`, `infrastructure` a `workers`.
- [ ] **W1-038** — Definovat povolené směry závislostí mezi moduly.
- [ ] **W1-039** — Navrhnout `pyproject.toml`.
- [ ] **W1-040** — Navrhnout frontendový `package.json`.
- [ ] **W1-041** — Navrhnout základní konfiguraci Tauri.
- [ ] **W1-042** — Připravit `.gitignore`, `.editorconfig` a pravidla formátování.
- [ ] **W1-043** — Připravit konvence pro názvy souborů, typů a identifikátorů.
- [ ] **W1-044** — Připravit pravidla verzování schémat a migrací.
- [ ] **W1-045** — Připravit `CONTRIBUTING.md` a `docs/DEVELOPMENT_RULES.md`.

**Výstup:** Návrh repozitáře připravený k vytvoření na lokálním počítači.

## 1.5 Doménové modely

- [ ] **W1-046** — Navrhnout model `Project`.
- [ ] **W1-047** — Navrhnout `Asset` a `Artifact`.
- [ ] **W1-048** — Navrhnout `CoordinateFrame` a transformace.
- [ ] **W1-049** — Navrhnout `Observation` včetně nejistoty a provenance.
- [ ] **W1-050** — Navrhnout `Feature` a `FeatureRelation`.
- [ ] **W1-051** — Navrhnout `Constraint` a konflikty.
- [ ] **W1-052** — Navrhnout `Hypothesis` a její předpoklady.
- [ ] **W1-053** — Navrhnout `CADCandidate`.
- [ ] **W1-054** — Navrhnout `ValidationRun`.
- [ ] **W1-055** — Navrhnout `Workflow`, `Job` a `JobAttempt`.
- [ ] **W1-056** — Navrhnout `Question`, `Decision` a `Event`.
- [ ] **W1-057** — U každého modelu určit povinná pole, ID, jednotky a revize.
- [ ] **W1-058** — Určit, které objekty jsou neměnné a které lze aktualizovat.
- [ ] **W1-059** — Definovat pravidla serializace a kompatibility.
- [ ] **W1-060** — Připravit ukázkové validní a nevalidní objekty.

**Výstupy:**

```text
backend/scan2cad/domain/
contracts/examples/
docs/architecture/DOMAIN_MODEL.md
```

## 1.6 JSON Schema a Pydantic

- [ ] **W1-061** — Vytvořit `observation.schema.json`.
- [ ] **W1-062** — Vytvořit `constraint.schema.json`.
- [ ] **W1-063** — Vytvořit `hypothesis.schema.json`.
- [ ] **W1-064** — Vytvořit `cad_ir.schema.json`.
- [ ] **W1-065** — Vytvořit `job_manifest.schema.json`.
- [ ] **W1-066** — Vytvořit `validation.schema.json`.
- [ ] **W1-067** — Vytvořit Pydantic modely odpovídající schématům.
- [ ] **W1-068** — Zajistit validaci enumů, rozsahů a povinných hodnot.
- [ ] **W1-069** — Zajistit validaci jednotek a souřadnicových rámců.
- [ ] **W1-070** — Zajistit validaci referencí a závislostí CAD IR.
- [ ] **W1-071** — Připravit pozitivní testovací příklady.
- [ ] **W1-072** — Připravit negativní testovací příklady.
- [ ] **W1-073** — Zkontrolovat konzistenci JSON Schema a Pydantic modelů.

**Kontrolní brána:** Kontrakty jsou úplné a připravené ke spuštění testů. Dokud se testy skutečně nespustí, mají stav `PŘIPRAVENO K OVĚŘENÍ`, nikoli `HOTOVO`.

## 1.7 Databáze a Artifact Store

- [ ] **W1-074** — Navrhnout úplnou SQLite migraci `0001_initial.sql`.
- [ ] **W1-075** — Doplnit všechny cizí klíče.
- [ ] **W1-076** — Doplnit indexy a unikátní omezení.
- [ ] **W1-077** — Definovat transakční pravidla.
- [ ] **W1-078** — Definovat optimistické revize projektu.
- [ ] **W1-079** — Definovat ukládání workflow a checkpointů.
- [ ] **W1-080** — Definovat event log s monotónní sekvencí.
- [ ] **W1-081** — Navrhnout strukturu Artifact Store.
- [ ] **W1-082** — Navrhnout SHA-256 kontrolu integrity.
- [ ] **W1-083** — Navrhnout atomické publikování artefaktů.
- [ ] **W1-084** — Navrhnout recovery po přerušení zápisu.
- [ ] **W1-085** — Definovat cache key a selektivní invalidaci.
- [ ] **W1-086** — Připravit databázové integrační testy.

**Výstupy:**

```text
migrations/sqlite/0001_initial.sql
docs/architecture/PERSISTENCE.md
docs/architecture/ARTIFACT_STORE.md
tests/integration/test_project_persistence.py
```

## 1.8 API, worker protokol a orchestrátor

- [ ] **W1-087** — Navrhnout kompletní OpenAPI kontrakt.
- [ ] **W1-088** — Definovat jednotný error envelope.
- [ ] **W1-089** — Definovat session token a autorizaci lokálního API.
- [ ] **W1-090** — Definovat health/version handshake.
- [ ] **W1-091** — Definovat SSE event schema a replay.
- [ ] **W1-092** — Definovat worker input manifest.
- [ ] **W1-093** — Definovat worker result manifest.
- [ ] **W1-094** — Definovat JSONL zprávy `STARTED`, `PROGRESS`, `HEARTBEAT`, `SUCCEEDED`, `FAILED`.
- [ ] **W1-095** — Definovat timeout, cancellation a retry.
- [ ] **W1-096** — Definovat workflow state machine.
- [ ] **W1-097** — Definovat job state machine.
- [ ] **W1-098** — Definovat ochranu proti zastaralým výsledkům.
- [ ] **W1-099** — Definovat resource scheduler pro CPU/GPU/RAM.
- [ ] **W1-100** — Připravit testy povolených a zakázaných stavových přechodů.

## 1.9 Geometrie, CAD a validace — implementační kontrakty

- [ ] **W1-101** — Sepsat přesný kontrakt importu PLY/OBJ/STL.
- [ ] **W1-102** — Sepsat kontrakt kalibrace a transformací.
- [ ] **W1-103** — Sepsat kontrakt fitování rovin.
- [ ] **W1-104** — Sepsat kontrakt fitování válců.
- [ ] **W1-105** — Sepsat kontrakt detekce kružnic a otvorů.
- [ ] **W1-106** — Sepsat kontrakt měření tloušťky a symetrie.
- [ ] **W1-107** — Definovat metriky RMS, P95, coverage a stability.
- [ ] **W1-108** — Definovat Observation masks.
- [ ] **W1-109** — Definovat přesnou sémantiku operací CAD IR.
- [ ] **W1-110** — Navrhnout CAD IR compiler.
- [ ] **W1-111** — Definovat pravidla stabilních geometrických referencí.
- [ ] **W1-112** — Definovat optimalizační parametry a constraints.
- [ ] **W1-113** — Definovat nezávislou validaci B-Rep.
- [ ] **W1-114** — Definovat surface distance validaci.
- [ ] **W1-115** — Definovat STEP round-trip validaci.
- [ ] **W1-116** — Definovat stavové výsledky `VERIFIED`, `REVIEW`, `PARTIAL`, `FAILED`.
- [ ] **W1-117** — Připravit syntetický scénář destičky se čtyřmi otvory.
- [ ] **W1-118** — Připravit ground-truth parametry a očekávané výsledky.

## 1.10 Testy a předání do lokálního vývoje

- [ ] **W1-119** — Připravit pytest konfiguraci.
- [ ] **W1-120** — Připravit unit testy doménových modelů.
- [ ] **W1-121** — Připravit testy JSON Schema.
- [ ] **W1-122** — Připravit testy transformací.
- [ ] **W1-123** — Připravit testy SQLite migrací.
- [ ] **W1-124** — Připravit testy Artifact Store.
- [ ] **W1-125** — Připravit testy CAD IR validátoru.
- [ ] **W1-126** — Připravit testy workflow state machine.
- [ ] **W1-127** — Připravit integrační scénář PLY→CAD IR→STEP.
- [ ] **W1-128** — Připravit seznam lokálních kompatibilitních testů.
- [ ] **W1-129** — Vytvořit `docs/LOCAL_HANDOFF.md`.
- [ ] **W1-130** — Zapsat všechny neověřené předpoklady.
- [ ] **W1-131** — Provést kontrolu návaznosti vytvořených souborů.
- [ ] **W1-132** — Vytvořit seznam prvních lokálních příkazů a očekávaných výstupů.
- [ ] **W1-133** — Aktualizovat stav úkolů podle skutečně vytvořených výstupů.

### Dokončení vlny 1

- [ ] Všechny klíčové entity mají datový kontrakt.
- [ ] CAD IR má jednoznačně definované operace.
- [ ] API a workery mají popsané protokoly.
- [ ] Databáze má návrh migrace.
- [ ] Existují návrhy testů.
- [ ] Existuje přehled otevřených rozhodnutí.
- [ ] Žádná neprovedená zkouška není označena za úspěšnou.
- [ ] Je připravený přechod do lokálního vývoje.

**Výsledek vlny 1:** Implementační podklady a zdrojové soubory připravené k převzetí, nikoli tvrzení o funkční aplikaci.

---

# VLNA 2 — LOKÁLNÍ WINDOWS ZÁKLAD

## 2.1 Vývojové prostředí

- [ ] **W2-001** — Nainstalovat Git.
- [ ] **W2-002** — Nainstalovat Node.js LTS.
- [ ] **W2-003** — Nainstalovat Rust a MSVC Build Tools.
- [ ] **W2-004** — Vytvořit izolované Python prostředí.
- [ ] **W2-005** — Ověřit import CadQuery.
- [ ] **W2-006** — Ověřit import Open3D.
- [ ] **W2-007** — Ověřit NumPy/SciPy/Trimesh.
- [ ] **W2-008** — Ověřit CUDA driver a llama.cpp.
- [ ] **W2-009** — Ověřit OpenCode.
- [ ] **W2-010** — Ověřit ConPTY.
- [ ] **W2-011** — Ověřit Tauri sidecar.
- [ ] **W2-012** — Zafixovat skutečně kompatibilní verze.

## 2.2 Feasibility a packaging

- [ ] **W2-013** — Vytvořit CadQuery box.
- [ ] **W2-014** — Exportovat STEP.
- [ ] **W2-015** — STEP znovu načíst.
- [ ] **W2-016** — Ověřit B-Rep a objem.
- [ ] **W2-017** — Vytvořit samostatný CAD worker.
- [ ] **W2-018** — Spustit worker bez vývojového prostředí.
- [ ] **W2-019** — Ověřit přibalení OCCT závislostí.
- [ ] **W2-020** — Ověřit start/stop workeru z Tauri.
- [ ] **W2-021** — Ověřit chování při pádu workeru.
- [ ] **W2-022** — Zaznamenat ověřené verze a příkazy.

### Dokončení vlny 2

- [ ] CadQuery skutečně generuje STEP.
- [ ] STEP round-trip prošel.
- [ ] Geometrické knihovny fungují.
- [ ] Procesy lze spouštět a ukončovat.
- [ ] Kritická rizika Windows packaging mají ověřený výsledek.

---

# VLNA 3 — IMPORT A GEOMETRICKÁ ANALÝZA

## 3.1 Import

- [ ] **W3-001** — Implementovat PLY import.
- [ ] **W3-002** — Implementovat OBJ import.
- [ ] **W3-003** — Implementovat STL import.
- [ ] **W3-004** — Validovat neplatné souřadnice a indexy.
- [ ] **W3-005** — Implementovat limity velikosti.
- [ ] **W3-006** — Vytvořit import report.
- [ ] **W3-007** — Ukládat neměnný raw asset.
- [ ] **W3-008** — Implementovat mesh surface sampling.
- [ ] **W3-009** — Vytvořit pracovní LOD reprezentace.

## 3.2 Kalibrace

- [ ] **W3-010** — Implementovat explicitní jednotky.
- [ ] **W3-011** — Implementovat kalibraci z jedné reference.
- [ ] **W3-012** — Implementovat kalibraci z více referencí.
- [ ] **W3-013** — Detekovat konfliktní reference.
- [ ] **W3-014** — Implementovat souřadnicové rámce.
- [ ] **W3-015** — Implementovat transformace a jejich inverze.
- [ ] **W3-016** — Ukládat původ a revize kalibrace.
- [ ] **W3-017** — Propagovat nejistotu měřítka.

## 3.3 Základní geometrie

- [ ] **W3-018** — Implementovat prostorový index.
- [ ] **W3-019** — Implementovat odhad hustoty bodů.
- [ ] **W3-020** — Implementovat odhad šumu.
- [ ] **W3-021** — Implementovat výpočet normál.
- [ ] **W3-022** — Implementovat adaptivní downsampling.
- [ ] **W3-023** — Implementovat segmentaci regionů.
- [ ] **W3-024** — Implementovat RANSAC fit rovin.
- [ ] **W3-025** — Implementovat robustní refinement rovin.
- [ ] **W3-026** — Implementovat fit válců.
- [ ] **W3-027** — Implementovat fit kružnic.
- [ ] **W3-028** — Implementovat detekci otvorů.
- [ ] **W3-029** — Implementovat detekci tloušťky.
- [ ] **W3-030** — Implementovat základní symetrii.
- [ ] **W3-031** — Implementovat detekci vzorů otvorů.
- [ ] **W3-032** — Implementovat coverage metriky.
- [ ] **W3-033** — Implementovat odhad stability parametrů.
- [ ] **W3-034** — Vytvářet Observation s provenance.
- [ ] **W3-035** — Implementovat `INSUFFICIENT_DATA`.

### Dokončení vlny 3

- [ ] Jednoduchý sken lze načíst a kalibrovat.
- [ ] Lze změřit roviny a základní válcové prvky.
- [ ] Lze odhadnout rozměry destičky a polohu otvorů.
- [ ] Každé měření obsahuje kvalitu a původ.
- [ ] Nejednoznačné otvory nejsou automaticky označovány za průchozí.

---

# VLNA 4 — PARAMETRICKÝ CAD A VALIDACE

## 4.1 Konstrukční logika

- [ ] **W4-001** — Implementovat Evidence Store.
- [ ] **W4-002** — Implementovat Feature Graph.
- [ ] **W4-003** — Implementovat stabilní Feature IDs.
- [ ] **W4-004** — Implementovat HARD constraints.
- [ ] **W4-005** — Implementovat SOFT constraints.
- [ ] **W4-006** — Implementovat geometrické vztahy.
- [ ] **W4-007** — Implementovat topologická omezení.
- [ ] **W4-008** — Implementovat detekci konfliktů.
- [ ] **W4-009** — Implementovat zamykání parametrů.
- [ ] **W4-010** — Implementovat více konstrukčních hypotéz.
- [ ] **W4-011** — Implementovat porovnávání hypotéz.

## 4.2 CAD IR

- [ ] **W4-012** — Implementovat parser a validátor CAD IR.
- [ ] **W4-013** — Implementovat resolver parametrů.
- [ ] **W4-014** — Implementovat dependency graph.
- [ ] **W4-015** — Implementovat `EXTRUDED_RECTANGLE`.
- [ ] **W4-016** — Implementovat `EXTRUDED_PROFILE`.
- [ ] **W4-017** — Implementovat `CYLINDER`.
- [ ] **W4-018** — Implementovat `CUT`.
- [ ] **W4-019** — Implementovat `UNION`.
- [ ] **W4-020** — Implementovat `HOLE_PATTERN`.
- [ ] **W4-021** — Implementovat generování CadQuery Python.
- [ ] **W4-022** — Implementovat parametrický rebuild.
- [ ] **W4-023** — Implementovat STEP export.
- [ ] **W4-024** — Implementovat STL export.

## 4.3 Validace

- [ ] **W4-025** — Implementovat kontrolu B-Rep.
- [ ] **W4-026** — Implementovat kontrolu počtu solidů.
- [ ] **W4-027** — Implementovat kontrolu constraints.
- [ ] **W4-028** — Implementovat scan→CAD vzdálenosti.
- [ ] **W4-029** — Implementovat coverage-aware CAD→scan porovnání.
- [ ] **W4-030** — Implementovat RMS/P95 a tolerance coverage.
- [ ] **W4-031** — Implementovat STEP round-trip.
- [ ] **W4-032** — Implementovat test parametrické stability.
- [ ] **W4-033** — Implementovat validační report.
- [ ] **W4-034** — Implementovat stav `PARAMETRIC_REVIEW`.

## 4.4 Optimalizace

- [ ] **W4-035** — Implementovat analytický fitting parametrů.
- [ ] **W4-036** — Implementovat robustní loss.
- [ ] **W4-037** — Respektovat HARD constraints.
- [ ] **W4-038** — Implementovat multistart.
- [ ] **W4-039** — Implementovat timeout a limity.
- [ ] **W4-040** — Implementovat CAD-level refinement.
- [ ] **W4-041** — Odmítnout nevalidní B-Rep iterace.

### Dokončení vlny 4

- [ ] Existuje funkční parametrická destička se čtyřmi otvory.
- [ ] Parametry lze měnit.
- [ ] CAD se po změně přestaví.
- [ ] STEP export a import funguje.
- [ ] Validace poskytuje numerické výsledky.
- [ ] Změřené a odvozené parametry jsou odlišené.

---

# VLNA 5 — ORCHESTRÁTOR, PERSISTENCE A GUI

## 5.1 Workflow

- [ ] **W5-001** — Implementovat workflow state machine.
- [ ] **W5-002** — Implementovat job state machine.
- [ ] **W5-003** — Implementovat Tool Registry.
- [ ] **W5-004** — Implementovat DAG závislosti.
- [ ] **W5-005** — Implementovat scheduler.
- [ ] **W5-006** — Implementovat retry a timeout.
- [ ] **W5-007** — Implementovat pause/resume.
- [ ] **W5-008** — Implementovat cancel.
- [ ] **W5-009** — Implementovat checkpointy.
- [ ] **W5-010** — Implementovat recovery.
- [ ] **W5-011** — Implementovat cache a invalidaci.
- [ ] **W5-012** — Implementovat ochranu před stale výsledky.
- [ ] **W5-013** — Implementovat Question Manager.
- [ ] **W5-014** — Implementovat CPU/GPU resource scheduler.

## 5.2 API

- [ ] **W5-015** — Implementovat projektové endpointy.
- [ ] **W5-016** — Implementovat asset import endpointy.
- [ ] **W5-017** — Implementovat geometry endpointy.
- [ ] **W5-018** — Implementovat constraints endpointy.
- [ ] **W5-019** — Implementovat hypothesis endpointy.
- [ ] **W5-020** — Implementovat CAD endpointy.
- [ ] **W5-021** — Implementovat validation endpointy.
- [ ] **W5-022** — Implementovat workflow endpointy.
- [ ] **W5-023** — Implementovat SSE.
- [ ] **W5-024** — Implementovat session-token autorizaci.

## 5.3 GUI

- [ ] **W5-025** — Vytvořit Tauri desktop shell.
- [ ] **W5-026** — Vytvořit projektový dashboard.
- [ ] **W5-027** — Vytvořit import wizard.
- [ ] **W5-028** — Vytvořit calibration wizard.
- [ ] **W5-029** — Vytvořit Three.js viewer.
- [ ] **W5-030** — Implementovat orbit/pan/zoom.
- [ ] **W5-031** — Implementovat LOD.
- [ ] **W5-032** — Implementovat výběr regionů.
- [ ] **W5-033** — Implementovat měření.
- [ ] **W5-034** — Implementovat Evidence panel.
- [ ] **W5-035** — Implementovat Constraints panel.
- [ ] **W5-036** — Implementovat Hypotheses panel.
- [ ] **W5-037** — Implementovat CAD Parameters panel.
- [ ] **W5-038** — Implementovat CAD overlay.
- [ ] **W5-039** — Implementovat Validation panel.
- [ ] **W5-040** — Implementovat Jobs/Events panel.
- [ ] **W5-041** — Implementovat export wizard.
- [ ] **W5-042** — Implementovat zobrazování skutečného progressu.

### Dokončení vlny 5

- [ ] Uživatel projde základní rekonstrukci v GUI.
- [ ] Workflow přežije restart.
- [ ] Neúspěšný worker nepoškodí projekt.
- [ ] Změny parametrů invalidují správné downstream výsledky.
- [ ] GUI zůstává responzivní během výpočtů.

---

# VLNA 6 — LOKÁLNÍ AI A OPENCODE

## 6.1 llama.cpp

- [ ] **W6-001** — Implementovat llama-server manager.
- [ ] **W6-002** — Implementovat Model Registry.
- [ ] **W6-003** — Implementovat import GGUF.
- [ ] **W6-004** — Implementovat SHA-256 ověření.
- [ ] **W6-005** — Implementovat VRAM monitoring.
- [ ] **W6-006** — Implementovat GPU scheduling.
- [ ] **W6-007** — Benchmarkovat kompatibilní modely.
- [ ] **W6-008** — Benchmarkovat JSON Schema compliance.
- [ ] **W6-009** — Benchmarkovat CAD IR generation.
- [ ] **W6-010** — Implementovat fallback při OOM.

## 6.2 AI orchestrace

- [ ] **W6-011** — Implementovat Intent Interpreter.
- [ ] **W6-012** — Implementovat Geometry Planner.
- [ ] **W6-013** — Implementovat Hypothesis Generator.
- [ ] **W6-014** — Implementovat CAD IR Generator.
- [ ] **W6-015** — Implementovat Failure Diagnostician.
- [ ] **W6-016** — Implementovat Clarification Assistant.
- [ ] **W6-017** — Implementovat schema-first output.
- [ ] **W6-018** — Implementovat omezený repair loop.
- [ ] **W6-019** — Oddělit AI návrhy od potvrzených měření.
- [ ] **W6-020** — Zaznamenávat provenance AI výstupů.

## 6.3 OpenCode

- [ ] **W6-021** — Implementovat ConPTY manager.
- [ ] **W6-022** — Integrovat xterm.js.
- [ ] **W6-023** — Implementovat stdin/stdout.
- [ ] **W6-024** — Implementovat resize.
- [ ] **W6-025** — Implementovat cleanup procesů.
- [ ] **W6-026** — Připravit OpenCode konfiguraci.
- [ ] **W6-027** — Implementovat MCP server.
- [ ] **W6-028** — Implementovat read-only MCP nástroje.
- [ ] **W6-029** — Implementovat řízené write MCP nástroje.
- [ ] **W6-030** — Zakázat neomezené shell operace v produkčním režimu.
- [ ] **W6-031** — Implementovat schvalování citlivých akcí.
- [ ] **W6-032** — Otestovat Question→Answer→Resume.

### Dokončení vlny 6

- [ ] AI běží offline.
- [ ] OpenCode je integrován v GUI.
- [ ] AI může navrhnout CAD IR.
- [ ] Deterministický validátor odmítne neplatný návrh.
- [ ] OpenCode nemůže neomezeně měnit systém.
- [ ] GPU OOM nepoškodí projekt.

---

# VLNA 7 — DESIGN AROUND SCAN

- [ ] **W7-001** — Implementovat Reference Geometry.
- [ ] **W7-002** — Implementovat Contact Regions.
- [ ] **W7-003** — Implementovat Forbidden Volumes.
- [ ] **W7-004** — Implementovat Clearance Constraints.
- [ ] **W7-005** — Implementovat Mounting Points.
- [ ] **W7-006** — Implementovat Assembly Direction.
- [ ] **W7-007** — Připravit šablonu jednoduchého držáku.
- [ ] **W7-008** — Připravit šablonu montážního adaptéru.
- [ ] **W7-009** — Implementovat základní kolizní kontrolu.
- [ ] **W7-010** — Implementovat kontrolu lineární montážní dráhy.
- [ ] **W7-011** — Rozlišovat potvrzenou vůli a neznámou oblast.
- [ ] **W7-012** — Implementovat export nového dílu.

### Dokončení vlny 7

- [ ] Uživatel vytvoří nový držák kolem skenu.
- [ ] Může nastavit vůli.
- [ ] Systém detekuje známé kolize.
- [ ] Neúplný sken nevede k falešnému potvrzení bezkoliznosti.

---

# VLNA 8 — TESTOVÁNÍ A VYDÁNÍ V1.0

## 8.1 Benchmarky

- [ ] **W8-001** — Vytvořit syntetické destičky.
- [ ] **W8-002** — Vytvořit úhlové držáky.
- [ ] **W8-003** — Vytvořit hřídele.
- [ ] **W8-004** — Vytvořit příruby.
- [ ] **W8-005** — Vytvořit adaptéry.
- [ ] **W8-006** — Přidat šum a outliery.
- [ ] **W8-007** — Přidat neúplné skeny.
- [ ] **W8-008** — Přidat neznámé měřítko.
- [ ] **W8-009** — Přidat poškozené součásti.
- [ ] **W8-010** — Připravit nejméně 15 reálných skenů.
- [ ] **W8-011** — Připravit nejméně 10 nejednoznačných případů.

## 8.2 Regrese a bezpečnost

- [ ] **W8-012** — Spustit unit testy.
- [ ] **W8-013** — Spustit geometry testy.
- [ ] **W8-014** — Spustit CAD testy.
- [ ] **W8-015** — Spustit integration testy.
- [ ] **W8-016** — Spustit recovery testy.
- [ ] **W8-017** — Spustit security testy.
- [ ] **W8-018** — Otestovat neplatné vstupy.
- [ ] **W8-019** — Otestovat path traversal.
- [ ] **W8-020** — Otestovat worker timeout.
- [ ] **W8-021** — Otestovat stale revision.
- [ ] **W8-022** — Otestovat prompt injection.
- [ ] **W8-023** — Otestovat neautorizovaný přístup k API.

## 8.3 Windows distribuce

- [ ] **W8-024** — Zabalit Python backend.
- [ ] **W8-025** — Zabalit CAD runtime.
- [ ] **W8-026** — Zabalit geometry runtime.
- [ ] **W8-027** — Integrovat llama.cpp.
- [ ] **W8-028** — Integrovat OpenCode.
- [ ] **W8-029** — Připravit instalátor.
- [ ] **W8-030** — Připravit odinstalátor.
- [ ] **W8-031** — Ověřit instalaci na čistém Windows.
- [ ] **W8-032** — Ověřit plně offline provoz.
- [ ] **W8-033** — Ověřit úplný scan→STEP workflow.
- [ ] **W8-034** — Ověřit zavření a opětovné otevření projektu.
- [ ] **W8-035** — Ověřit licence a distribuci závislostí.
- [ ] **W8-036** — Vytvořit uživatelskou dokumentaci.
- [ ] **W8-037** — Vytvořit release notes.

---

# ZÁVĚREČNÉ KONTROLNÍ BRÁNY

## GATE 1 — ChatGPT příprava

- [ ] Specifikace je převedena na konkrétní kontrakty a úkoly.
- [ ] Existují připravené zdrojové soubory.
- [ ] Existují testovací scénáře.
- [ ] Je připravené lokální předání.

## GATE 2 — Technická proveditelnost

- [ ] CadQuery/OCCT funguje na Windows.
- [ ] STEP round-trip funguje.
- [ ] Tauri spouští backend.
- [ ] Existuje plán distribuce nativních závislostí.

## GATE 3 — Deterministický prototyp

- [ ] PLY lze kalibrovat.
- [ ] Lze detekovat základní rozměry.
- [ ] Lze sestavit CAD IR.
- [ ] Vzniká STEP.
- [ ] Validace je numerická.

## GATE 4 — Deterministické MVP

- [ ] Funguje PLY/OBJ/STL.
- [ ] Fungují základní mechanické prvky.
- [ ] Fungují constraints.
- [ ] Funguje parametrický rebuild.
- [ ] Funguje GUI.

## GATE 5 — AI a OpenCode

- [ ] llama.cpp funguje offline.
- [ ] OpenCode je integrován.
- [ ] MCP je omezený oprávněními.
- [ ] AI nemůže obejít validaci.

## GATE 6 — V1.0

- [ ] Funguje základní Design Around.
- [ ] Funguje recovery.
- [ ] Funguje Windows instalátor.
- [ ] Prošly benchmarky a regresní testy.
- [ ] Aplikace je samostatně použitelná offline.

---

# PRAVIDLA VEDENÍ CHECKLISTU

Položka se označí jako `[x]` pouze tehdy, když:

1. Existuje požadovaný výstup.
2. Je zkontrolována jeho návaznost na specifikaci.
3. Jsou splněna akceptační kritéria.
4. U implementačního úkolu byly skutečně spuštěny odpovídající testy.

Pokud agent pouze vygeneroval kód v ChatGPT, ale nikdo jej nespustil, položka zůstává neověřená.

Doporučené stavy v `PROJECT_STATUS.md`:

```text
TODO
IN_PROGRESS
DRAFT_READY
BLOCKED
READY_FOR_LOCAL_TEST
VERIFIED
```

## První úkol k okamžitému zahájení

**W1-011 až W1-020 — Kontrola úplnosti specifikace a vytvoření Requirements Traceability Matrix.**

Teprve po tomto kroku začít generovat kontrakty a kód. Tím se sníží riziko, že agent vytvoří vzájemně nekompatibilní soubory nebo přehlédne důležitý požadavek.

---

**Konec implementačního plánu.**
