# Scan2CAD Studio Recovery 0.4.0 — přenos workspace a offline 3D náhled [D]

Datum: 6. listopadu 2026. **Autoritativní zadání:** `archive/specifikace.md` v10.0 a `docs/*_UNCHANGED.md`; historický `plán.md` nebyl v tomto checkoutu nalezen. **Stav:** `SOURCE_MODE_PROTOTYPE`, ne komplet v1.0.

## 1. Záloha a bezpečné obnovení projektů

Nástroj `scan2cad_recovery/workspace_backup.py` používá SQLite `Connection.backup()` pro snímek databáze `project.sqlite`, projde její tabulky `assets`, `proposals`, `design_proposals` a `artifacts` a porovná všechny referenční SHA-256 s fyzickými soubory. Nezahrnuje dočasný `staging`, tajné bearer tokeny ani nekontrolované osiřelé soubory. Před sestavením ZIPu i při obnově se kontrolují limity počtu a velikosti, správnost databáze a cizí klíče. Výstup má formát `S2C-WORKSPACE/1`.

Příkazy z kořene modulu:

```bash
# Doporučení: nejprve zastavte Uvicorn server i CAD workery.
python -m scan2cad_recovery.workspace_backup create --data-dir ./local-workspace --archive ./safe-local-backup.s2cbak
python -m scan2cad_recovery.workspace_backup verify --archive ./safe-local-backup.s2cbak
python -m scan2cad_recovery.workspace_backup restore --archive ./safe-local-backup.s2cbak --data-dir ./restored-fresh-workspace
python -m scan2cad_recovery.audit --data-dir ./restored-fresh-workspace
```

Stejné funkce jsou dostupné po instalaci jako `scan2cad-workspace-backup`. **Restorování vždy odmítá existující cílový adresář**; nepovoluje import do běžící databáze. `POST /api/v1/workspace/backup` umožňuje autorizované stažení z webového GUI, ale vyžaduje JSON `{"acknowledge_unencrypted": true}`, bearer token a kontrolovanou loopback origin/host politiku. Vrací `application/octet-stream` s `Cache-Control: no-store` a přechodné serverové soubory jsou odstraněny po doručení odpovědi.

**Bezpečnostní omezení:** ZIP není šifrovaný, autentizovaný ani digitálně podepsaný. Vlastní manifest může útočník přepsat; používat pouze pro lokálně důvěryhodné zálohy, chránit je jako citlivá data a nesdílet. Testy ověřují, že podvržený ZIP se samotným přepsaným manifestem, ale neupravenou SQLite hash evidencí je odmítnut; nejde o kryptografickou ochranu před útočníkem, který mění současně i databázi. Limit vstupního archivu je 25 000 členů, 32 MB/člen a celkem 800 MB **rozbalených** dat. Není určen pro GB/TB scany a cloudovou synchronizaci.

**Význam WAL snapshotu:** SQLite je konzistentní; soubory jsou v tomto prototypu neměnné a před publikací/obnovou se ověřují vůči DB. Pro bezrizikovou administrativní obnovu je nadále nutné server zastavit. Windows NTFS/reparse points a držení souborů jinými procesy nebyly testovány.

## 2. Offline WebGL2 náhled skenu

`GET /api/v1/projects/{pid}/assets/{asset_id}/preview?max_points=3000` je autentizovaný a jen pro čtení. Pro PLY zobrazuje omezenou podmnožinu skutečných bodů. Pro OBJ/STL se využívá deterministické plošné vzorkování a přesné extrémy **všech mesh vertexů** pro AABB. Parsování probíhá v samostatném subprocess `preview_worker` s 35s limitem; není prováděno v hlavním API workeru. Názorné barevné body se vykreslují ve WebGL2 nebo softwarovém Canvas fallbacku. Mění se pouze kamera prohlížeče, nikoli sken, kalibrace či stav projektu.

API nikdy nevydává `PART_LOCAL`, není-li skutečně stanovena frame registration; nyní podporuje `SCAN_RAW` a po explicitní kalibraci `SCAN_CALIBRATED`. Výslovně vrací `PREVIEW_ONLY`, `NOT_METROLOGY` a `NOT_SURFACE_OBSERVABILITY`; 3D náhled neověřuje pozorovatelnost, orientaci, fyzickou montáž ani rozměrovou přesnost.

### Interaktivita GUI

Po výběru nahraného skenu klikněte **Načíst bezpečný náhled vybraného skenu**. Tažením myši nebo šipkami rotujte, kolečkem/klávesami ± přibližujte. Rozhraní zobrazuje počet bodů, aktuální frame a jednotky a přesné rozměry referenčního obalu. Náhled používá pouze lokální JS a autenticitu session, nenačítá Three.js ani CDN. **Nejde o produkční Three.js viewer požadovaný specifikací.**

## 3. Ověřená syntetická demonstrace

`python demo_workspace_backup.py` vytváří dvě oddělené syntetické projektové větve: parametrickou čtyřotvorovou destičku a DA-001 ochranný rám. Potvrzovací kroky provádí **testovací skript**, nejde o skutečného operátora. Následují STEP exporty, záloha 17 referenčních souborů, její kontrola, obnovení, SQLite audit a znovuotevření obou projektů přes API.

Soubory: `evidence/workspace_backup_stage4/{synthetic_workspace.s2cbak,synthetic_plate.step,synthetic_guard.step,demo_report.json}` a `evidence/gui_backup_and_3d_preview_chromium.png`. Příslušné integrační testy používají skutečný Uvicorn a Chromium klikání přes explicitní testovací HTTP bridge (nejde o Windows browser bez bridge).

## 4. Co stále blokuje vydání

Původní větší 703souborový repozitář není v tomto kontextu dostupný. Tento samostatný modul proto nemá úplnou CAD IR/Feature Graph architekturu v10.0 ani kompletní W5–W7. Chybí plná rigidní frame registration, inteligentní workflow, AI/OpenCode/ConPTY/MCP, skutečný GPU model, Windows/Tauri instalátor, zkoušky na čistém Windows, nezávislá observability a přejímka na 15 fyzických skenech (0/15). Stav celé aplikace **NOT_RELEASED**.
