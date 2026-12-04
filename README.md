# Scan2CAD Studio

Parametrický reverzní inženýring 3D skenů do editovatelných CAD modelů (STEP, DXF).

**Verze produktu:** 1.0.0 · **Jádro engine:** 0.6.0 · **Kanál:** Beta (`BETA_NON_CERTIFIED`)  
Scan2CAD automaticky zpracuje 3D sken a vytvoří parametrický CAD návrh. Ptá se pouze tehdy, když chybí klíčový údaj (např. fyzické měřítko nebo potvrzení os).

Výstup je inženýrský kandidát ke kontrole. Výpočetní odchylka nenahrazuje fyzické měření ani nezávislou metrologickou certifikaci.

[![Podpořte Scan2CAD na Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/harfusha)

---

## Rychlá instalace a spuštění

### 1. Požadavky na systém
- **Operační systém:** Windows 11 / Windows 10 (x64) pro desktop. Linux je pouze experimentální zdrojový/CPU režim bez ověřené instalační podpory.
- **Python:** 3.11 nebo novější
- **Správce balíčků:** `uv` přesně ve verzi 0.11.30 pro současný uzamčený build. Samostatný `pip` není reprodukovatelná release cesta.
- **Hardware:** CPU min. 4 jádra, 8 GB RAM. NVIDIA GPU s CUDA je volitelná pro zrychlení výpočtů.

### 2. Spuštění přes `uv`
```powershell
# Klonování repozitáře a instalace uzamčeného prostředí
uv sync --locked --extra test
# Spuštění lokálního serveru na striktním loopbacku
uv run python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
```
Otevřete v prohlížeči: `http://127.0.0.1:8765/studio/`

Pro běh s GPU akcelerací (PyTorch CUDA):
```powershell
uv sync --locked --extra gpu
```

---

### Aktualizace existující instalace

Ukončete běžící Studio a MCP server. První spuštění nové verze aktualizuje schéma existujícího pracovního prostoru v jedné transakci a uloží vedle databáze zálohu `project.sqlite.pre-schema-v2.bak`.

Studio i MCP standardně používají adresář `.scan2cad-recovery` ve vašem domovském adresáři. Pokud máte projekty jinde, nastavte `SCAN2CAD_DATA_DIR` na jejich stávající složku nebo ji předejte přes `--data-dir`.

Samostatný spustitelný soubor s argumenty přijímá příkazy `server`, `reconstruct` a `workflow`. Příkaz `workflow` řídí existující serverovou úlohu; port běžícího lokálního serveru a token jsou nutné. Pro informace o běžícím serveru použijte autentizované `/api/v1/version`, `/api/v1/manifest` a `/api/v1/about`.

## První model ve třech krocích

1. **Nahrajte sken a potvrďte měřítko.** Vyberte `.ply`, `.stl` nebo `.obj`. Zadejte fyzicky ověřený rozměr; měřítko se neodhaduje.
2. **Zkontrolujte pokrytí a nejistotu.** Prohlédněte model ve 3D. Volitelné čištění nejdřív zobrazí vratný návrh; skryté plochy zůstávají neznámé.
3. **Vytvořte a zkontrolujte kandidáta.** Před exportem ověřte jeho stav a omezení. STEP může být otevřený povrch nebo tessellovaný model, ne vždy editovatelný solid.

### Vizuální ukázka rozhraní (Studio UI)

| 3D Viewer a offline CAD workflow | Parametrická historie a správa kandidátů |
|---|---|
| ![Studio Offline CAD](evidence/gui_offline_chromium.png) | ![Parametric Rebuild History](evidence/gui_rebuild_history_chromium.png) |

| Rekonstrukce válcové součásti | Záloha a obnova pracovního prostoru |
|---|---|
| ![Sleeve Reconstruction](evidence/sleeve_stage6/gui_sleeve_chromium.png) | ![Workspace Backup & Recovery](evidence/gui_backup_stage4_chromium.png) |



---

## Kontrola fotografií a 3D skenu

V průvodci lze připojit referenční fotografii, označit shodné body na fotografii a v kalibrovaném 3D skenu a nechat aplikaci navrhnout polohu kamery. Tento krok je **pouze návrh k revizi**.

1. Uložte alespoň 6 platných dvojic bodů, ideálně rozmístěných také v hloubce dílu.
2. Klikněte na **Odhadnout polohu kamery** a zkontrolujte reprojekční chybu, jistotu a upozornění.
3. Klikněte na **Potvrdit odhad polohy kamery**. Backend uloží schválení konkrétního SHA-256 odhadu a revize projektu.
4. Teprve poté klikněte na **Promítnout označené oblasti na sken**. Bez potvrzení nebo při změně vstupů projekce odmítne pokračovat.
5. Výsledek označuje **pozorované a nejisté plochy**. Projekce nemění geometrii, nevytváří schválený CAD model a její viditelnost je stále přibližná (hloubková mřížka).

Při změně projektu, fotografií, anotací nebo jejich zdrojových vazeb je nutné znovu vytvořit a potvrdit nový odhad.

## Úprava parametrického CAD kandidáta

U podporovaného uloženého kandidáta lze ve vieweru vybrat jednoznačně navázanou válcovou plochu `HOLE_PATTERN`, odemknout její existující parametr a vytvořit nový potomský kandidát po výslovném potvrzení. Výběr ve stromu prvků, na B-Rep ploše a na registrovaném bodu skenu se synchronizuje jen při známém rámci, jednotkách mm a vzorkování. Nejednoznačné plochy, neznámé rámce a kandidáti pouze ze sítě tuto vazbu nedostanou. Syntetické browser testy tuto cestu ověřují; reálné Ferret skeny ani CMM přesnost tím ověřeny nejsou.

---

## Podporované formáty a standardy

| Oblast | Formáty | Podrobnosti |
|---|---|---|
| **Vstupní skeny** | `.ply`, `.stl`, `.obj` | ASCII i binární little-endian; podpora velkých souřadnic přes `PLY_COORDINATE_FRAME_V1` |
| **Referenční fotografie** | `.png`, `.jpg`, `.jpeg` | Vizuální reference, kalibrace zkreslení objektivu a polohy kamery (Brown-Conrady PnP) |
| **CAD výstupy** | `.step` (STP), `.dxf`, `.json` | ISO 10303-21 B-Rep solid nebo otevřený povrch (`OPEN_SURFACE`), CAD IR JSON |
| **Metrologie** | `.json`, `.html` | Protokoly tolerancí ISO 2768-m, odchylky bod-plocha (RMS, P95, maximum) |
| **Zálohování** | `.s2cbak`, `.s2cenc` | Přenositelný archív projektu s SHA-256 ověřením integrity a volitelným šifrováním |

---

## Bezpečnost dat a offline politika

- **Striktní loopback:** Scan2CAD váže své sokety výhradně na `127.0.0.1`. Síťová komunikace na `0.0.0.0` je blokována release bránou.
- **Offline návrh:** Hlavní aplikační server komunikuje přes loopback. U volitelných AI runtime a závislostí je třeba síťové chování nezávisle ověřit; úplný zákaz odchozí komunikace zaručí až vhodná konfigurace firewallu. Výstup z této kontroly zatím není ověřenou privacy certifikací.
- **Redakce tokenů:** Všechny relační klíče a tokeny jsou v protokolech a chybových zprávách automaticky maskovány (`[redacted]`).
- **Pracovní data:** Ukládají se do lokální SQLite databáze v adresáři `.scan2cad-recovery` nebo v uživatelem zvoleném `--data-dir`.

---

## Pro vývojáře a AI agenty

Pokyny pro přispěvatele a AI agenty (Antigravity, Claude Code, Codex, Cursor) jsou v souboru
[AGENTS.md](AGENTS.md). Zahrnují:

- jak spouštět testy cíleně pomocí pytest markerů (`unit`, `integration`, `gpu`, `browser`, `e2e`, `slow`, `distribution`)
- jak psát nové testy a správně je označovat
- přehled GPU akcelerace a CPU fallbacků
- konvence projektu (uv, ruff, Python 3.11+)

Lokální testy 16. listopadu 2026: poslední plná ne-browser sada dala 1 607 passed a 6 skipped; plná browser sada po konečné změně GUI dala 85 passed a 1 skipped. Pozdější cílené browser testy: 2 passed; `node --check web/app.js`, Python `py_compile` změněných modulů a `git diff --check` prošly. Dřívější samostatný GPU běh (236 passed) nebyl po změnách rekonstrukce zopakován. Jde o kontroly lokálního zdrojového prostředí; clean-VM instalaci ani fyzickou metrologii neprokazují. Aktuální baseline: [SCAN2CAD_AUDIT_BASELINE_2026-11-16.md](docs/SCAN2CAD_AUDIT_BASELINE_2026-11-16.md).

Vydané Python wheel balíky obsahují Studio soubory pod `share/scan2cad/web` a nativní geometrii vedle Python modulu. Distribuční testy (`pytest -m distribution --no-testmon`) spouštějte až po sestavení release artefaktů do `dist/windows`; běžné CI je záměrně nespouští bez těchto výstupů. Verzi PyInstaller recipe spravuje `packaging/scan2cad-server.spec`.

---

## Použití přes MCP (Model Context Protocol)

Scan2CAD poskytuje plnohodnotný lokální MCP server pro AI agenty (Codex, Antigravity, Claude):

```powershell
uv run python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

Dostupné nástroje:
- `scan_to_cad` – kompletní přechod ze skenu na CAD kandidát
- `cad_validate` – ověření platnosti B-Rep tělesa před předáním
- `cad_get_artifact` – stažení vygenerovaného souboru STEP
- `scan2cad_server_status` – zjištění manifestu verze a běžících schopností jádra

---

## Řešení potíží (Troubleshooting)

- **Chybějící měřítko (`MISSING_SCALE`):** Zadejte koeficient měřítka v mm a referenční ID kalibru. Aplikace odmítá pokračovat bez potvrzení.
- **Otevřený povrch (`OPEN_SURFACE`):** Pokud sken neobsahuje uzavřený plášť (např. chybí spodní strana), model je vygenerován jako otevřená plocha. Pro těleso doplňte sken zakrytých míst.
- **Omezená paměť GPU (`VRAM_HEADROOM_INSUFFICIENT`):** Pokud na grafické kartě běží lokální jazykový model (llama.cpp/Ollama), GPU scheduler automaticky přesměruje CAD výpočty na CPU bez pádu.
- **Běh bez GPU:** Nastavte proměnnou prostředí `SCAN2CAD_FORCE_CPU=1` pro vynucení čistě procesorového režimu.

---

## Dokumentace a odkazy

- [Příručka pro začátečníky (Beginner Guide)](docs/BEGINNER_GUIDE.md)
- [Příručka pro pokročilé a experty (Expert Guide)](docs/EXPERT_GUIDE.md)
- [Průvodce čistou instalací Windows 11](docs/WINDOWS_CLEAN_INSTALL_GUIDE.md)
- [Řešení potíží a FAQ](docs/TROUBLESHOOTING_AND_FAQ.md)
- [Dokumentace licenční shody](docs/LICENSE_INVENTORY.md)
- [Manifest závislostí projektu](docs/DEPENDENCY_MANIFEST.json)
- [Technická specifikace a release brána](docs/SCAN2CAD_PRODUCT_SPEC.md)
- [Matice MCP nástrojů](docs/MCP_CAPABILITY_MATRIX.md)
