# Scan2CAD Studio — řešení potíží a zálohy

Nejprve rozlište, zda používáte nainstalovaný desktop, zdrojový server v
prohlížeči, MCP nebo PCVR. Mohou běžet z jiného checkoutu a s jiným datovým
adresářem. Návody ke spuštění jsou v
[Windows instalaci](WINDOWS_CLEAN_INSTALL_GUIDE.md) a
[PCVR README](../pcvr/README.md).

## Studio se nespustí nebo se nepřipojí

**Zdrojový server:** zkontrolujte výpis procesu a otevřete jím vypsanou adresu
`http://127.0.0.1:<port>/studio/`. Výchozí port je dynamický; není vždy `8765`.
Při obsazeném pevném portu zvolte jiný nebo vynechte `--port`.
Otevření samotného `web/index.html` ze souborového systému službu nespouští.

**Desktop:** chyba startu může uvádět chybějící nebo neodpovídající sidecar,
manifest nebo timeout backendu. Zkontrolujte, že instalátor, sidecar a manifest
pocházejí ze stejného buildu. Při `SIDECAR_PAYLOAD_MISSING` nebo neshodě hashe
obnovte úplnou instalaci; neupravujte manifest, aby schválil neznámý soubor.
Uchovejte zobrazený diagnostický text a identitu buildu.

**Zdrojové závislosti:** uzamčená cesta vyžaduje Windows AMD64, Python 3.11 a
`uv` 0.11.30. Vyšší verze Pythonu uvedená v obecných package metadatech
nerozšiřuje prostředí `uv.lock`. Pokud chybí Studio assets, ověřte úplnost
checkoutu nebo instalovaného wheelu včetně `share/scan2cad/web`.

## API vrací 401 nebo 403

Po restartu serveru může být session token jiný. Znovu načtěte `/studio/` stejného
serveru; tím se nastaví jeho aktuální session cookie. Programový klient má
používat odpovídající Bearer token. `HOST_DENIED` a `ORIGIN_DENIED` řešte
správnou loopback adresou a stejným původem, nikoli vypnutím kontrol.
Nezveřejňujte session token v diagnostice.

## Nevidím projekt nebo se vrací konflikt revize

Ověřte datový adresář serveru a MCP. Pořadí výběru je explicitní `--data-dir`,
pak sdílené nastavení `SCAN2CAD_DATA_DIR` a výchozí resolver. Běžný výchozí
adresář je `%USERPROFILE%\.scan2cad-recovery`; ukázky s
`--data-dir ./.local-workspace` používají adresář checkoutu.

Otevřete **Projects**, obnovte seznam a načtěte projekt. Při konfliktu revize
načtěte nový stav a zkontrolujte změny před novým návrhem. Nepřepisujte ručně
`expected_revision` jen pro vynucení starého potvrzení.

## Import nebo kalibrace neprojdou

- Podporované skeny jsou PLY, OBJ a STL. Nestačí přejmenovat příponu jiného
  formátu; import kontroluje obsah souboru.
- Limit souboru je 128 MiB. Limity geometrie a podporovaných variant čtěte v
  [importers.py](../scan2cad_recovery/importers.py). Zjednodušený preview není
  úplná geometrie zdroje.
- Při chybě měřítka potvrďte jednotky exportu nebo doložený koeficient
  milimetrů na jednotku skenu. Přibližný odhad ani samotná fotografie nestačí.
- U multi-scan potvrďte stupnici každého zdroje a zkontrolujte návrh registrace.
  Nespojujte nesouvisející díly a nepotvrzujte nejasné zarovnání.

## Výsledkem je OPEN_SURFACE nebo model vypadá jinak

Otevřený povrch nemusí být chyba aplikace: může odpovídat neúplnému skenu.
V **Review & export** zkontrolujte typ reprezentace, neznámé oblasti a zprávu
kandidáta. Doplňte další pohled a potvrzenou registraci, pokud potřebujete zachytit
zakrytou část. Automatické uzavření otvoru by nedokázalo skutečný tvar dílu.

STEP může obsahovat tessellovanou geometrii, otevřenou skořepinu nebo B-Rep solid.
Přítomnost souboru není důkaz editovatelného parametrického tělesa. Porovnávejte
odpovídající sken a kandidáta se stejnou kalibrací a rámcem.

## GPU není dostupné nebo chybí VRAM

Ověřte `gpu` extra, NVIDIA ovladač, dostupnost CUDA a report dané operace.
Snižte souběžné zatížení GPU, případně nastavte před spuštěním serveru:

```powershell
$env:SCAN2CAD_FORCE_CPU = "1"
uv run --locked python -m scan2cad_recovery.server --browser
```

Pro návrat k automatické volbě proměnnou v daném prostředí odstraňte.
Podporované výpočty mohou přejít na CPU; neslibujte tím dokončení libovolné
úlohy po každém OOM. OpenCASCADE používá CPU i na systému s GPU.
Scheduler koordinuje spolupracující procesy, ne všechny aplikace na počítači.

## MCP nepoužívá aktuální kód

Zavolejte `scan2cad_server_status` a ověřte identitu zdroje a prostředí.
Po změně instalace nebo checkoutu restartujte MCP proces v klientovi.
Správné spuštění je například:

```powershell
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

`scan2cad-server.exe --mcp` není podporovaný příkaz. Při samostatném spuštění
ověřte pracovní adresář a použijte absolutní cestu k datům.

## Jak zálohovat a obnovit pracovní prostor

Nejdříve dokončete nebo zastavte úlohy. **Back up all projects** v GUI stahuje
nešifrovaný archiv všech projektů, zdrojů a exportů daného pracovního prostoru.
Jeho obsah ukládejte podle citlivosti projektu. Obnova se nespouští z běžícího
GUI; zastavte server, MCP i další zapisující procesy.

Příkazy níže spouštějte z připraveného zdrojového prostředí:

```powershell
uv run --locked python -m scan2cad_recovery.workspace_backup create --data-dir ./.local-workspace --archive ./workspace.s2cbak
uv run --locked python -m scan2cad_recovery.workspace_backup verify --archive ./workspace.s2cbak
uv run --locked python -m scan2cad_recovery.workspace_backup restore --archive ./workspace.s2cbak --data-dir ./restored-workspace
```

Cílový adresář obnovy **nesmí existovat**; jeho rodič musí existovat. Po obnově
ověřte obsah a teprve potom spusťte server s novým `--data-dir`. GUI archiv
nenahrazuje kontrolu úspěšného obnovení.

Aktuální formát je `S2C-WORKSPACE/2`, případně šifrovaný `S2C-WORKSPACE/2-ENC`.
Staré V1 archivy nejsou automaticky podporované. Pro šifrovanou zálohu CLI
podporuje `--passphrase-stdin`, `--passphrase-env` a `--passphrase-file`;
heslo neukládejte přímo do příkazové historie. Úplné volby ukáže `--help`.

Pro ruční kopii zastavte všechny zapisující procesy a zkopírujte **celý**
pracovní adresář. Samotný SQLite soubor bez assetů a případných WAL souborů
není úplná záloha.

## DATABASE_SCHEMA_MIGRATION_REQUIRED po aktualizaci

Běžný start nepřevádí automaticky staré neprázdné schéma. Zastavte všechny
procesy používající data a nejprve vytvořte zálohu. U starého schématu, které
současný zálohovací příkaz neumí otevřít, uchovejte kopii celého zastaveného
pracovního adresáře. Potom spusťte explicitní migraci:

```powershell
uv run --locked python scripts/migrate_project_store.py "C:/path/to/workspace"
```

Adresář musí obsahovat původní `project.sqlite`. Po migraci zkontrolujte
projekty a znovu vytvořte ověřenou zálohu. Podrobnosti a aktuální schéma jsou v
[store.py](../scan2cad_recovery/store.py).

## Lze obnovit libovolnou starší revizi?

Lze otevírat uložené zdroje, kandidáty a podporované rozpracované návrhy.
Neměnné originály a historie kandidátů neznamenají obecný návrat celé databáze
do libovolné minulé revize. Pro obnovu celého pracovního prostoru použijte
ověřenou zálohu do nového adresáře.

## Kam patří data a jak nahlásit chybu?

Pro pracovní SQLite databázi používejte lokální disk. Sdílení jednoho živého
pracovního prostoru přes síťový disk není ověřená víceuživatelská služba.
Data neumisťujte do instalačního adresáře aplikace.

K hlášení přiložte verzi/build, použité rozhraní, přesný chybový kód, poslední
kroky a informaci, zda se problém opakuje s malým necitlivým vstupem. Problém
s čistou Windows instalací, fyzickým měřením a syntetickým testem rozlišujte;
každý dokládá jinou část funkčnosti.

