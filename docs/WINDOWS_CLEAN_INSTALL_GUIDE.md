# Scan2CAD — Průvodce čistou instalací Windows 11 (Clean Install Guide)

Tento dokument slouží jako autoritativní návod pro nasazení a ověření aplikace **Scan2CAD Studio** na čistém systému Windows 11 bez předinstalovaného Pythonu, Gitu, Node.js nebo Visual Studia (§S2C-132, §S2C-026, §S2C-516–521).

---

## 1. Systémové požadavky

- **Operační systém**: Windows 10 (21H2+) nebo Windows 11 (x64).
- **Procesor**: Intel Core i5/i7/i9 nebo AMD Ryzen (x86_64 s podporou AVX2).
- **Paměť RAM**: Minimálně 16 GB (doporučeno 32 GB pro mračna bodů nad 1M).
- **GPU (volitelné)**: NVIDIA RTX s podporou CUDA 12/13 a minimálně 8–16 GB VRAM. (Při absenci GPU běží plný pipeline automaticky na CPU).
- **Runtime**: WebView2 Runtime (ve Windows 11 je standardní součástí systému).

---

## 2. Postup instalace

### Krok 1: Kontrola integrity instalátoru
Před spuštěním ověřte kontrolní součet SHA-256 distribučního instalátoru:
```powershell
Get-FileHash -Algorithm SHA256 "Scan2CAD Studio_1.0.0_x64-setup.exe"
```
Hodnota musí přesně odpovídat záznamu v oficiálním `release_manifest.json`.

### Krok 2: Spuštění instalátoru
Spusťte instalační program:
- **Interaktivní režim**: Dvojklikem na `Scan2CAD Studio_1.0.0_x64-setup.exe` a postupujte dle pokynů průvodce NSIS.
- **Tichá instalace (Silent Mode)**:
  ```powershell
  Start-Process -FilePath "Scan2CAD Studio_1.0.0_x64-setup.exe" -ArgumentList "/S", "/D=C:\Program Files\Scan2CAD Studio" -Wait
  ```

### Krok 3: Spuštění a první kontrola
1. Spusťte aplikaci přes zástupce na ploše nebo v nabídce Start (`Scan2CAD Studio.exe`).
2. Aplikace automaticky:
   - Nastaví Win32 Job Object s příznakem `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` pro bezpečné ukončení všech procesů.
   - Přidělí dynamický lokální port na `127.0.0.1` (loopback only).
   - Provede kryptograficky bezpečný handshake a ověří veřejný endpoint `/health` a autorizovaný `/api/v1/version`.
   - Zobrazí hlavní uživatelské rozhraní.

---

## 3. Bezpečnostní audit a síťová izolace

Scan2CAD funguje striktně **offline**:
- Žádná telemetrie, žádné odchozí požadavky do cloudu.
- Všechna síťová spojení jsou navázána výhradně na loopback adaptér `127.0.0.1`.
- Kontrola aktivních spojení:
  ```powershell
  netstat -ano | Select-String "127.0.0.1"
  ```
  Ověřte, že proces `scan2cad-server.exe` ani `Scan2CAD Studio.exe` nevytvářejí žádná spojení s cizími IP adresami.

---

## 4. Odinstalace a zachování dat

1. Odinstalaci proveďte přes **Nastavení systému Windows -> Nainstalované aplikace** nebo spuštěním `uninstall.exe` v instalační složce.
2. Uživatelská data a projekty jsou bezpečně odděleny v adresáři:
   `%USERPROFILE%\.scan2cad-recovery`
   Odinstalátor tento adresář nemění ani nemaže. Pokud si přejete smazat i projekty, odstraňte tento adresář ručně.
