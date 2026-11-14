# Scan2CAD Studio

Scan2CAD převádí 3D sken na upravitelný CAD návrh. Sken zkontroluje automaticky a zeptá se jen tehdy, když chybí údaj potřebný k bezpečnému pokračování.

Výstup je kandidát ke kontrole. Geometrická validace ani výpočtové porovnání se skenem nepotvrzují vyrobitelnost, úplnost skenu nebo fyzickou metrologickou certifikaci.

- [Směr produktu a kritéria přijetí](docs/SCAN2CAD_PRODUCT_SPEC.md)
- [MCP: nástroje a hranice podpory](docs/MCP_CAPABILITY_MATRIX.md)

## Studio

Vyžaduje Python 3.11 nebo novější a závislosti projektu.

```powershell
python -m pip install -e .
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
```

Otevřete `http://127.0.0.1:8765/studio/`.

MCP může číst místní vstupní soubory pouze z adresáře workspace nebo z kořenů výslovně povolených v `SCAN2CAD_ALLOWED_FILE_ROOTS` (absolutní cesty oddělené systémovým oddělovačem). Terminál ConPTY je ve výchozím stavu vypnutý; zapne se jen přepínačem `--enable-terminal`.

1. Nahrajte soubor PLY, OBJ nebo STL.
2. Pokud soubor neobsahuje jednotky, zadejte ověřené měřítko podle fyzické reference. Aplikace ho nebude hádat.
3. Prohlédněte kandidáta a dostupné kontroly.
4. Stáhněte STEP, pokud vám výsledek vyhovuje. ZIP a další formáty jsou doplňkové.

Studio ukládá projekty do zadaného místního adresáře. Relaci prohlížeče ověří samo; token se nekopíruje do formuláře.

PyTorch s CUDA je volitelný a pro CPU Studio není potřeba. Pro jeho zapnutí nainstalujte GPU extra:

```powershell
uv sync --locked --extra gpu
```

## Použití přes MCP v Codexu

MCP server běží jako lokální proces přes standardní vstup a výstup. Spusťte ho ve stejném Python prostředí a se stejnou cestou `--data-dir` jako Studio:

```powershell
python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

Přidejte příkaz jako stdio MCP server s pracovním adresářem tohoto repozitáře. Studio a MCP pak sdílejí projekty.

Pro běžný tok začněte nástrojem `scan_to_cad`. Pokud měřítko není doloženo metadaty, nástroj vrátí otázku; po odpovědi pokračujte ve stejném projektu. Projekty lze najít přes `project_list`, stav načíst přes `project_get_context` a čekající otázky obsloužit přes `question_get_pending` a `question_resolve`.

Před předáním souboru ověřte kandidáta přes `cad_validate`. STEP stáhněte přes `cad_get_artifact`; ZIP a DXF připraví `cad_export_bundle` a `cad_export_dxf`. `cad_export_metrology_report` je dostupný jen s uloženými daty odchylek a výslovně není certifikátem.

Pokročilé zarovnání nabízí `frame_propose_alignment`. Návrh os může být nejednoznačný; jeho uložení přes `frame_register` vyžaduje výslovné potvrzení uživatele.

MCP pokrývá hlavní projektový tok, ale není kopií všech REST endpointů. Viz [matice MCP](docs/MCP_CAPABILITY_MATRIX.md) pro funkce dostupné jen ve Studiu nebo přes API.

## Testy

```powershell
python -m pytest -q
node tests/test_studio_copy.cjs
node tests/test_error_copy.cjs
node tests/test_download_integrity.cjs
```

Výsledek testů se může lišit podle prostředí. Nepovažujte dřívější počet testů ani release gate z jiné revize za aktuální stav.

## Limity

- Měřítko musí pocházet z metadat souboru nebo z výslovného uživatelského zadání.
- Návrh geometrie a zarovnání může vyžadovat kontrolu člověkem.
- Výpočetní validace a porovnání se skenem nenahrazují fyzické měření, posouzení vyrobitelnosti ani schválení k výrobě.
