# Scan2CAD Studio — Recovery Module 0.6.0 (zdrojový prototyp)

> **Historický handoff Stage 6.** Popisuje tehdejší prototyp, příkazy a předávaný ZIP. Není návodem ke spuštění současného checkoutu. Pro dnešní aplikaci použijte [README](README.md), [implementační mapu](docs/IMPLEMENTATION_STATUS.md) a [rozcestník dokumentace](docs/README.md). Původní obsah níže zůstává pro dohledatelnost.

Nová ověřovaná funkce: konzervativní rekonstrukce souosého průchozího pouzdra z kalibrovaného skenu ve výslovně potvrzeném rámci `PART_LOCAL`; editovatelný parametrický CadQuery `REVOLVE` s STEP/STL a neměnnými generacemi.

Kumulativní ZIP obsahuje **všechny zdrojové soubory předchozího Recovery Module 0.5.0** (včetně historie a předchozích důkazů), nové soubory rodiny pouzdra, OpenAPI 0.6.0, testy, skutečné STEP výstupy, ZIP zálohu syntetického projektu, snímek Chromium GUI a původní beze změny přiložená `docs/archive/specifikace.md`; `plán.md` nebyl v aktuálním checkoutu nalezen.

**Není to kompletní 703souborový původní projekt ani Windows instalátor.** Především chybí nativní Tauri sestavení, OpenCode/MCP/ConPTY, offline model manager/llama.cpp GPU, širší geometrie, nezávislá observability a nejméně 15 fyzických akceptačních skenů. Žádný syntetický test nedokazuje splnění metrologických nebo montážních tolerancí na reálné součásti.

## Spuštění

```bash
cd scan2cad_recovery_module
python -m pip install -e '.[test]'
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
# UI: http://127.0.0.1:8765/studio/
```

Token vytisknutý v konzole vložte do GUI. Pro pouzdro po importu potvrďte fyzické měřítko a referenční rám dílu. Poté zvolte v „Měřený návrh“ variantu „Souosé pouzdro“, analyzujte a samostatně potvrďte CAD. Výsledná validace je `INSUFFICIENT_DATA`, dokud nejsou doloženy skutečné metrologické důkazy.

Detailní technický popis `scan2cad_recovery_module/docs/SLEEVE_RECONSTRUCTION_STAGE6.md` a testy v `scan2cad_recovery_module/docs/TEST_REPORT_STAGE6.md`. Reálné syntetické STEP soubory jsou v `scan2cad_recovery_module/evidence/sleeve_stage6/`.
