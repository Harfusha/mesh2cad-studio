# Scan2CAD — Řešení potíží a časté dotazy (Troubleshooting & FAQ)

Tento dokument obsahuje diagnostické postupy, řešení chybových stavů a odpovědi na technické otázky (§S2C-134).

---

## 1. Řešení známých potíží

### Pád desktopu `0xc0000005` (Access Violation)
- **Příčina**: Starší verze kompilátoru vázaly synchronizační primitiva (`WaitOnAddress`, `WakeByAddressAll`) na systémovou knihovnu VBS enklávy `vertdll.dll`, která mimo enklávu dereferencuje NULL pointer.
- **Oprava**: Vydání od verze 1.0.0 má `vertdll.dll` odstraněnou z knihoven a plně se váže na Win32 synchronizační runtime `api-ms-win-core-synch-l1-2-0.dll` (`Synchronization.lib`).
- **Ověření**: Spuštěním příkazu `dumpbin /imports "Scan2CAD Studio.exe"` ověřte, že `vertdll.dll` není mezi importy.

### Neukončené procesy na pozadí (Orphan Workers)
- **Příčina**: Při náhlém pádu okna nebo WebView2 mohl backend server zůstat viset na pozadí.
- **Oprava**: Tauri launcher nyní váže procesový strom do Win32 Job Object s příznakem `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. Při zavření okna (`CloseRequested` nebo `Destroyed`) je volán `TerminateJobObject`, který atomicky ukončí hlavní proces i všechny jeho potomky.

### Chyba `VRAM_HEADROOM_INSUFFICIENT`
- **Příčina**: Jiná aplikace (např. lokální LLM v Ollama nebo hra) obsadila většinu VRAM grafické karty.
- **Chování**: Scan2CAD automaticky přepne výpočet na vícejádrový CPU bez přerušení úlohy nebo pádu aplikace.
- **Řešení**: Pokud vyžadujete výpočet na GPU, ukončete ostatní graficky náročné procesy a spusťte krok znovu.

---

## 2. Časté dotazy (FAQ)

### Jak mohu zálohovat všechny své projekty?
Všechny projekty, verze, historie a vyexportované STEP/STL modely jsou uloženy v:
`%USERPROFILE%\.scan2cad-recovery`
Pro úplnou zálohu stačí tento adresář zkopírovat na externí disk nebo záložní úložiště.

### Jak obnovit projekt po nechtěném přepsání?
Scan2CAD používá striktní revizní model (CAS — Compare-And-Swap) a neměnné originální soubory (immutable blobs). Žádná úprava nepřepisuje původní sken ani předchozí kandidáty. V historii projektu lze kdykoliv vybrat libovolnou starší revizi a obnovit ji.

### Podporuje Scan2CAD síťové disky a sdílené složky?
Z bezpečnostních důvodů aplikace vyžaduje přístup k lokálním diskům chráněným proti symlink/junction útokům (Path Traversal Guard dle §S2C-015). Doporučujeme pracovat na lokálním disku SSD.
