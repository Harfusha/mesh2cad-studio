# Návrh úklidu a refaktoru Scan2Cad — 2026-11-24

## Cíl

Zjednodušit a zpřehlednit celé Scan2Cad Studio bez změny chování. Zachovat všechny místní skeny, modely, licence, reporty, pracovní cache a dosavadní necommitnuté změny. Nic nestagovat ani necommitovat.

## Výchozí důkazy

- Výchozí Git HEAD: `a2c2b3e440b177e6cd64665b8c7c8e9873d2a876`; pracovní strom je již změněný ve 28 souborech a obsahuje nové benchmarkové sady. Tyto změny se berou jako uživatelský základ a nebudou resetovány.
- Hlavní soubory před refaktorem: `scan2cad_recovery/api.py` 3 365 řádků, `mcp_server.py` 6 104, `general_reconstruction.py` 4 369 a `web/app.js` 3 938. UI již má některé oddělené skripty.
- Podporovaný Windows build odkazuje na `scan2cad-server.spec`, ale tento soubor je ignorovaný Git a v repozitáři není verzovaný. Čistý checkout tak nemá deklarovaný PyInstaller recipe.
- Postavený Python wheel obsahuje 0 souborů `web/`; FastAPI přitom servíruje frontend z `ROOT/web`. Windows sidecar má vlastní `datas` bundling.
- Wheel také vynechává verzovaný `scan2cad_recovery/scan2cad_geometry_core.dll`; `rust_geometry.py` jej hledá vedle balíčku a při absenci přechází na NumPy fallback. To tiše zhoršuje výkon distribuce.
- `tests/test_standalone_distribution.py` kontroluje jen přítomnost wheelu/exe/instalátoru; wheel neinstaluje ani z něj nespouští server. Test tedy chybu frontendu a ztrátu nativní akcelerace nemůže zachytit.
- Tento soubor má jen markery `e2e, slow`, ale CI spouští `-m "not browser"` a předtím vytváří wheel pouze do `RUNNER_TEMP`; `dist/windows` je Git-ignored a PyInstaller/NSIS v této job neběží. `test_windows_distribution_artifacts_present` přesto bez podmínky vyžaduje wheel i exe v `dist/windows`, takže čistý CI checkout selže. Distribuční testy potřebují vlastní marker a samostatný packaged-artifact job/command.
- `README.md` obsahuje staré testovací počty z 16. listopadu, ačkoli pozdější běhy jsou doložené v auditní stopě.

## Navržený rozsah

1. **Reprodukovatelný packaging:** zapsat používaný PyInstaller recipe do verzované složky `packaging/`, aktualizovat release skript a přidat test, že čistý checkout obsahuje build vstupy; lokální ignorované `.spec` ponechat beze změny. Zahrnout Studio frontend a Rust geometry DLL do Python wheelu a přidat čistou instalaci/test `/studio/`, statických zdrojů a nativní akcelerace; Windows sidecar i wheel tak budou spouštět stejný frontend a geometrii. Oddělit release-artifact test marker od běžné CI matice a po skutečném build kroku ho spustit explicitně.
2. **Backend po doménách:** vyjmout vnořené FastAPI routy z `api.py` do router modulů po use-case hranicích. Zachovat auth, loopback/origin pravidla, transakce, error kontrakty a současný `create_app` facade. Závislosti předávat explicitně, bez globálního stavu.
3. **MCP po nástrojích:** rozdělit `mcp_server.py` do modulů podle capabilities; zachovat jeden server factory, přesné názvy a argumenty nástrojů, hranice oprávnění a registraci bez importních cyklů.
4. **Rekonstrukční pipeline:** rozdělit `general_reconstruction.py` podle ověřitelných fází (vstup, geometrická analýza, kandidát, export/verifikace); stabilní veřejný import ponechat dočasně jako facade. Každý přesun doprovodit testem stejného vstupu/výstupu.
5. **UI:** změnit `web/app.js` z monolitického skriptu na moduly podle projektů, průvodce a editoru; používat existující feature skripty místo duplikace. Zachovat přísné CSP, offline provoz, keyboard/accessibility chování a selektory browser testů.
6. **Desktop a doplňky:** ponechat Tauri jako desktop shell. Rust/Unity/Quest část auditovat; refaktorovat jen hranice s konkrétní vadou nebo těžkou údržbou. Unity/Quest runtime bez fyzického zařízení označit jako neověřený.
7. **Ověřený úklid:** odstranit jen zdrojové duplicity/mrtvý kód potvrzené hledáním všech dynamických referencí a testy. Místní ignorované soubory a adresáře se nemažou. Auditní baseline, release důkazy a benchmark data zůstávají.

## Pořadí a brány

- Zajistit verzovaný build input a instalační testy jako první.
- Refaktorovat po jedné hranici a pokaždé spustit dotčené unit/integration/browser testy.
- Na konci spustit CI Python, frontend typecheck/testy/syntax, Rust fmt/clippy/test/check a relevantní release smoke. GPU a Unity/Quest ověřit jen na dostupném podporovaném HW; jinak zapsat `NOT RUN` s důvodem.
- Přijmout jen shodné veřejné kontrakty, čistý lint, passing testy, reprodukovatelný build recipe a nezměněné uživatelské soubory.

## Mimo rozsah

- Geometrická přesnost na fyzických dílech bez nezávislých skenů/CMM.
- Smazání `.venv`, `node_modules`, `models`, benchmarkových scanů, reportů, `.local-ai-hub`, `.serena`, `pcvr/Assets`, `build`, `dist` ani dalších ignorovaných dat.
- Přidávání nových produktových schopností; refaktor má zachovat chování.

## Omezení nástrojů

V této relaci není dostupný Local AI Hub MCP, takže nelze získat indexed repository evidence ani Agent OS plan/receipt. Nativní PowerShell/Git/test evidence budou použity; Hub state se nebude simulovat.

## Průběžná změna hranice návrhu

Audit odhalil případy, kdy zachování starého chování udržovalo falešný PASS nebo zavádějící výrobní výstup. V rámci schváleného refaktoru proto mají fail-closed opravy přednost před nepravdivou kompatibilitou: metrologie bez dat vrací `INSUFFICIENT_DATA`, export 3MF vyžaduje potvrzený kandidát, heatmapa se váže na jeho hash a kalibrovaný zdroj, surový Python je vypnutý přes MCP a Studio neoznačuje DFM/G-kód za ověřené. Zbývající změny mají dál zachovat ověřené chování; tato výjimka se týká jen doložených falešných tvrzení a bezpečnostních děr.

Konkrétní následné opravy a jejich omezení jsou vedené v [úplném auditu](SCAN2CAD_FULL_AUDIT_2026-11-24.md#následné-změny-ve-sdílené-pracovní-kopii--24-11-2026). Cíl zůstává aktivní: širší modulový refaktor, celá regrese, Windows release build a fyzické/instalační přejímky ještě nejsou uzavřené.
