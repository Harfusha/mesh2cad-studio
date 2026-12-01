# Scan2CAD Studio

Lokální aplikace pro převod 3D skenů na CAD modely, kontrolu geometrie a práci s parametrickými návrhy. Studio spojuje průvodce skenováním a rekonstrukcí, 3D prohlížeč, úpravy modelů, exporty a lokální MCP rozhraní pro agenty.

**Verze produktu:** 1.0.0 · **Jádro engine:** 0.6.0 · **Výchozí kanál:** Beta (`BETA_NON_CERTIFIED`)

Produkt se jmenuje **Scan2CAD Studio**; tento repozitář je **`Harfusha/mesh2cad-studio`** a Python balíček `scan2cad-recovery-module`. Názvy neoznačují tři samostatné aplikace.

Výstup je kandidát ke kontrole. Parametrická editovatelnost závisí na použité rekonstrukci; STEP může obsahovat těleso, otevřený povrch nebo tessellovanou geometrii. Verze produktu ani úspěšný syntetický test nejsou dokladem vydaného instalátoru, přejímky VR nebo fyzické rozměrové přesnosti. Rozsah implementace popisuje [aktuální stav](docs/IMPLEMENTATION_STATUS.md), výsledky konkrétních běhů [registr důkazů](docs/RELEASE_EVIDENCE.md).

[![Podpořte Scan2CAD na Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/harfusha)

## Rychlá instalace a spuštění

### Zdrojové Studio v prohlížeči

Zamčené prostředí v `uv.lock` cílí na **Windows x64 (AMD64), Python 3.11 a uv 0.11.30**. Deklarace balíčku `Python >=3.11` sama o sobě neznamená, že lock podporuje jiné verze Pythonu nebo Linux/macOS. Dílčí linuxové testy v CI nejsou podporou desktopové instalace.

Příkazy spusťte v PowerShellu z kořene repozitáře:

```powershell
git clone https://github.com/Harfusha/mesh2cad-studio.git
cd mesh2cad-studio
uv sync --locked --python 3.11
uv run --locked python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765 --browser
```

Studio je na `http://127.0.0.1:8765/studio/`. Parametr `--browser` otevře prohlížeč; pokud je port obsazený, použijte `--port 0` a adresu vypsanou serverem. Server přihlašovací token automaticky nevypisuje a běžné otevření Studia nevyžaduje jeho kopírování z konzole.

Pro výpočetní cesty využívající PyTorch nainstalujte volitelný extra balíček:

```powershell
uv sync --locked --extra gpu
```

Ten používá zamčený PyTorch s CUDA 13.0. Dostupnost GPU se kontroluje za běhu; konkrétní cesty mohou použít CPU nebo oznámit chybějící schopnost. CadQuery/OpenCASCADE provádí konstrukci B-Rep na CPU. Lokální AI modely a jejich runtime jsou samostatné volitelné vstupy, viz [manifest modelů](docs/OFFLINE_MODELS_MANIFEST.md).

### Nativní Windows desktop

Desktop tvoří **Tauri 1 + přibalený Python sidecar + stejné Studio UI**. Sestavení používá `scripts/build_windows_dist.ps1`, Rust/MSVC, Tauri CLI 1 a Python 3.11; instalační cíl je NSIS. Samotné `npm run build` vytvoří frontendové JavaScript soubory, nikoli desktopový instalátor.

Přesné předpoklady, výstupní cesty a rozlišení zdrojového běhu od přejímky instalátoru jsou v [průvodci Windows](docs/WINDOWS_CLEAN_INSTALL_GUIDE.md).

## První model ve čtyřech krocích

Studio se otevírá v **angličtině**. Přepínač jazyka umožňuje češtinu a ukládá volbu pro příští spuštění; názvy projektů, souborů a protokolové hodnoty se nepřekládají.

1. **Add scans — přidání skenů.** Založte nebo otevřete projekt a nahrajte PLY, STL nebo OBJ. Připojit můžete další pohledy a referenční fotografie.
2. **Prepare — příprava.** Ověřte fyzické měřítko, případně registraci pohledů, ořez nebo návrh čištění. Potvrzení přípravy a spuštění rekonstrukce jsou samostatné akce.
3. **Build — vytvoření modelu.** Spusťte rekonstrukci. Pokud chybí podklad, odpovězte na konkrétní otázku ve stejném projektu. Skrytá nebo nedostatečně pozorovaná geometrie zůstává označená jako neznámá.
4. **Review & export — kontrola a export.** Porovnejte model se skenem, prohlédněte odchylky a dostupné parametry. Exportujte artefakt odpovídající danému kandidátovi; schválení uložené verze není metrologická certifikace.

Podrobný postup: [příručka pro začátečníky](docs/BEGINNER_GUIDE.md). Registrace, fotografie, parametrické změny a omezení exportů: [příručka pro pokročilé](docs/EXPERT_GUIDE.md).

### Ukázka rozhraní

Snímky ze syntetického browser ověření 29. listopadu 2026; jejich původ a rozsah jsou v [doprovodném záznamu](docs/evidence/finished-workflows-2026-11-29/README.md).

| Projekty | Kontrola modelu |
|---|---|
| ![Přehled projektů v anglickém Studiu](docs/evidence/finished-workflows-2026-11-29/desktop-projects-en.png) | ![Kontrola a export modelu](docs/evidence/finished-workflows-2026-11-29/desktop-review-1366-en.png) |

## Quest / PCVR

Adresář `pcvr/` obsahuje samostatného Unity klienta pro **Windows PCVR**. Backend zůstává na PC; nejde o samostatnou Android aplikaci pro Quest. Klient má vedené workflow, náhled skenu a modelu, manipulaci s náhledem a předání dat do stejného projektu Studia.

Živá stereo rekonstrukce vyžaduje správně nastavený camera source, kalibraci, tracking a odpovídající Python OpenCV prostředí. Passthrough v headsetu sám o sobě neposkytuje backendu kalibrované stereo snímky. Kompilace C# ani syntetické geometrické testy nedokládají chování fyzických kamer a headsetu.

Začněte v [PCVR README](pcvr/README.md); protokol a limity jsou v [technické dokumentaci](docs/QUEST_PCVR_REALTIME.md), hardware ověření v [přejímací matici](docs/QUEST_PCVR_ACCEPTANCE.md).

## Podporované formáty a standardy

| Oblast | Formáty | Omezení |
|---|---|---|
| Vstupní skeny | `.ply`, `.stl`, `.obj` | Konkrétní parser a limity rozhodují o přijetí; bodový mrak a trojúhelníková síť mají různé možnosti rekonstrukce. |
| Referenční fotografie | `.png`, `.jpg`, `.jpeg` | Reference, anotace a kontrolovaný odhad kamery; fotografie automaticky nekalibruje fyzické měřítko. |
| Geometrie a CAD | STEP, STL, PLY, DXF, 3MF, CAD IR JSON podle operace | Nabídka výstupů závisí na typu kandidáta a exportéru. STEP není automaticky parametrické těleso. |
| Kontrola modelu | JSON, HTML a další artefakty daného reportu | Výpočtové odchylky a tolerance popisují dostupné podklady; nenahrazují nezávislé měření dílu. |
| Záloha pracovního prostoru | `.s2cbak`, `.s2cenc` | Aktuální formát `S2C-WORKSPACE/2`, respektive šifrovaný `S2C-WORKSPACE/2-ENC`. |

## Bezpečnost dat a offline politika

- Server naslouchá na `127.0.0.1`; UI a API jsou lokální. Instalace závislostí a příprava volitelných runtime/modelů mohou vyžadovat síť. Celosystémový zákaz odchozích spojení není vlastností samotného loopback serveru.
- Výchozí data jsou v uživatelském adresáři `.scan2cad-recovery`; výše uvedený příklad záměrně používá `./.local-workspace`. Umístění lze změnit přes `--data-dir` nebo `SCAN2CAD_DATA_DIR`. Studio a MCP musí používat stejný adresář, pokud mají sdílet projekty.
- Projektová data zahrnují `project.sqlite` i soubory skenů, fotografií a artefaktů. Pro přenos použijte zálohu pracovního prostoru, nikoli pouze kopii SQLite za běhu.
- Starší databáze vyžadující migraci se převádí výslovným jednorázovým krokem. Postup je v [řešení potíží](docs/TROUBLESHOOTING_AND_FAQ.md); aplikace nemá tiše pokračovat se starým schématem.
- Lokální terminál je ve výchozím stavu vypnutý. Zapíná se samostatně a není podmínkou pro import, rekonstrukci ani export.

## Použití přes MCP (Model Context Protocol)

Z kořene stejného checkoutu a nad stejným pracovním prostorem:

```powershell
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

Ekvivalentní instalovaný vstupní bod je `scan2cad-mcp`. Pro klienta používající stdio nastavte executable a argumenty; HTTP server nepřepínejte neexistujícím `--mcp` přepínačem. Příklady konfigurace, povolené vstupní adresáře a práci s revizemi popisuje [integrační návod](docs/INTEGRATION_GUIDE.md).

Začněte nástrojem `scan2cad_server_status` a porovnejte identitu běžícího procesu s checkoutem. Pro první návrh slouží `scan_to_cad`; `cad_validate` ověří uloženého kandidáta a `cad_get_artifact` dohledá konkrétní výstup. Úplný seznam a rozdíly mezi návrhem, potvrzením a obnovou výpočtu jsou v [matici MCP nástrojů](docs/MCP_CAPABILITY_MATRIX.md).

## Pro vývojáře a AI agenty

[AGENTS.md](AGENTS.md) popisuje pravidla práce a mapu zdrojů. [Vývojářský návod](docs/DEVELOPMENT.md) obsahuje reprodukovatelné příkazy pro Python, frontend, Rust, browser testy a distribuci. Skutečné CI kroky jsou v [workflow](.github/workflows/ci.yml).

Výsledky starších testů zůstávají u svého data a revize v evidenci. Aktuální README z nich nepřebírá počet úspěšných testů jako trvalou vlastnost projektu.

## Řešení potíží (Troubleshooting)

| Projev | Další krok |
|---|---|
| `uv sync --locked` odmítne prostředí | Zkontrolujte Windows x64, Python 3.11 a uv 0.11.30; neměňte lock jen kvůli nepodporovanému hostu. |
| `MISSING_SCALE` nebo neznámé jednotky | V Prepare potvrďte měřítko z ověřeného rozměru a jeho reference. |
| Model má otevřený povrch | Zkontrolujte chybějící pohledy a topologii; otevřený výstup neoznačujte jako uzavřený solid. |
| MCP nevidí projekt nebo nové nástroje | Zkontrolujte datový adresář, executable a `scan2cad_server_status`; po změně kódu restartujte příslušný MCP proces. |
| GPU cesta není dostupná | Zkontrolujte nainstalovaný extra balíček a hlášené schopnosti. `SCAN2CAD_FORCE_CPU=1` vynutí CPU u cest používajících společný GPU runtime/scheduler. |

Další případy, migrace a diagnostika: [FAQ](docs/TROUBLESHOOTING_AND_FAQ.md).

## Dokumentace a odkazy

[Rozcestník dokumentace](docs/README.md) rozlišuje aktuální návody, specifikace a historické plány či důkazy. Technické vztahy popisuje [architektura](docs/ARCHITECTURE.md), požadavky [produktová specifikace](docs/SCAN2CAD_PRODUCT_SPEC.md) a distribuční zdroje [přehled balíčkování](docs/MODULAR_INSTALLER_ARCHITECTURE.md).
