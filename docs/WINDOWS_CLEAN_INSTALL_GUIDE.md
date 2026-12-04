# Scan2CAD Studio — instalace a ověření na Windows

Tento návod rozlišuje instalaci sestaveného desktopu a spuštění ze zdrojů.
Reprodukovatelná release cesta v repozitáři cílí na **Windows x64, Python 3.11 a
Tauri 1.x**. Samotná existence build skriptu ani číslo produktu `1.0.0` nedokládají
úspěšnou instalaci na čistém systému. Stav konkrétního buildu a jeho omezení
ověřte v [release evidence](RELEASE_EVIDENCE.md).

## 1. Instalace sestaveného desktopu

Použijte NSIS instalátor a `installer-release-manifest.json` ze stejného buildu.
Instalátor obsahuje Python sidecar; koncový uživatel kvůli němu nemusí instalovat
Python, Git, Node.js ani Rust. Desktop potřebuje funkční WebView2 a systémové
závislosti uvedené u konkrétního vydání. NVIDIA GPU je volitelná pro podporované
výpočetní cesty; CadQuery/OpenCASCADE pracuje na CPU.

Instalátor přibaluje Windows PCVR doplněk pouze pokud před desktop buildem existuje
kompletní `dist/pcvr/` z [PCVR buildu](../pcvr/README.md). V desktopu je pak dostupné
spuštění v Settings; bez něj desktop funguje dál a PCVR zůstane samostatnou volbou.

### Ověření souboru

V PowerShellu otevřeném ve složce s instalátorem a manifestem:

```powershell
$release = Get-Content .\installer-release-manifest.json -Raw | ConvertFrom-Json
$installer = Join-Path (Get-Location) $release.installer.file
$actualHash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $release.installer.sha256) { throw "Installer SHA-256 mismatch" }
if ((Get-Item -LiteralPath $installer).Length -ne $release.installer.size_bytes) {
    throw "Installer size mismatch"
}
```

Manifest dodává build skript pod tímto názvem; nezaměňujte jej za interní
`sidecar-manifest.json`. Hash prokazuje shodu souboru s manifestem, nikoli důvěru v
jeho původ. Oba soubory musí pocházet z důvěryhodného vydání.

### Instalace a první spuštění

1. Spusťte ověřený instalátor a dokončete jeho průvodce.
2. Spusťte nainstalovaný Scan2CAD Studio. Desktop spustí svůj sidecar a otevře
   Studio na lokálním portu.
3. V rozhraní zkontrolujte stav služby. Nové nastavení používá angličtinu;
   přepínačem jazyka lze zvolit češtinu.
4. Vytvořte zkušební projekt, importujte známý malý sken a ověřte zobrazení,
   uložení, opětovné otevření a export. Postup je v
   [příručce pro začátečníky](BEGINNER_GUIDE.md).
5. Zavřete aplikaci a ověřte ukončení jejích procesů. Při akceptaci vydání ověřte
   také další spuštění, odinstalaci a zachování dat na stejném čistém stroji.

Adresář dat je ve výchozím nastavení `%USERPROFILE%\.scan2cad-recovery`.
`SCAN2CAD_DATA_DIR` může zvolit jiné umístění; server a MCP ze zdrojů navíc přijímají
`--data-dir`. Před zálohou nebo odinstalací ověřte skutečně použitou cestu.

## 2. Spuštění Studio ze zdrojů v prohlížeči

Tato cesta vyžaduje Git, Python **3.11** a `uv` **0.11.30**. `uv.lock` je omezen na
Windows AMD64/Python 3.11, přestože metadata Python balíčku uvádějí `>=3.11`.
Z kořene checkoutu:

```powershell
uv sync --locked --python 3.11 --extra test
uv run --locked python -m scan2cad_recovery.server --data-dir ./.local-workspace --browser
```

Server vypíše vybraný port a adresu `http://127.0.0.1:<port>/studio/`.
Pro stálý port přidejte `--port 8765`. Používejte číselný loopback `127.0.0.1`.
`--browser` otevře prohlížeč; nevytváří NSIS instalátor ani nativní desktop.
Pokud zvolíte ukázkový `--data-dir`, projekty jsou v `.local-workspace` daného
checkoutu, nikoli v uživatelském výchozím adresáři.

Volitelné testovací prostředí s CUDA:

```powershell
uv sync --locked --python 3.11 --extra test --extra gpu
uv run --locked --extra test --extra gpu python -m scan2cad_recovery.server --data-dir ./.local-workspace --browser
```

Při následném `uv sync` zachovejte extras, které chcete v prostředí používat.
Přítomnost balíčku PyTorch sama o sobě nezaručuje použitelnou CUDA; rozhoduje také
GPU, ovladač a runtime kontrola. Linuxové zdrojové/CPU kontroly nejsou součástí
této uzamčené Windows instalační cesty.

## 3. Sestavení Windows instalátoru

Na vývojovém stroji navíc připravte Rust/Cargo pro `x86_64-pc-windows-msvc`, MSVC
build tools a kompatibilní **Tauri 1.x CLI** dostupné jako `cargo tauri`.
Node.js 22/npm jsou potřeba pro kontroly, testy a build TypeScriptu. Release skript
tyto kontroly provede před balením, proto prostředí připravte přes `npm ci`.
Následující příklad používá PowerShell 7 (`pwsh`), který musí být také nainstalovaný.

```powershell
npm ci
pwsh -File scripts/build_windows_dist.ps1
```

Skript ve výchozím nastavení vyhledá Python přes `py -3.11`. Pokud launcher nemáte,
předejte `-PythonExe` s cestou k Pythonu 3.11. Sestaví nativní geometrii, wheel,
Python sidecar s extras `release` a `gpu` a následně NSIS instalátor. Aktuální
release tedy obsahuje PyTorch CUDA 13.0; nejde o malý CPU instalátor s odděleným
stahovaným GPU rozšířením.

| Výstup | Výchozí umístění |
|---|---|
| Wheel, sidecar, build metadata a dependency SBOM | `dist/windows/` |
| NSIS instalátor, `installer-release-manifest.json`, `scan2cad-release.cdx.json` | `src-tauri/target/release/bundle/nsis/` |

`CARGO_TARGET_DIR` mění kořen Cargo výstupů; `-OutputDir` mění adresář Python
artefaktů. Podrobnosti jsou v [architektuře balení](MODULAR_INSTALLER_ARCHITECTURE.md)
a [build skriptu](../scripts/build_windows_dist.ps1).

## 4. Lokální provoz a síťová kontrola

HTTP server naslouchá na `127.0.0.1`. Provoz ostatních procesů a závislostí je třeba
ověřit samostatně; loopback bind není zákaz odchozích spojení. Instalace
závislostí a získání volitelných modelů mohou vyžadovat přístup k síti. Požadujete-li
úplnou izolaci, připravte všechny součásti předem a ověřte běh se síťovým přístupem
omezeným na úrovni systému.

Při kontrole spojení sledujte PID procesů Studio, sidecaru a případných modelových
runtime v Resource Monitoru nebo přes `Get-NetTCPConnection`. Výpis pouze spojení
s `127.0.0.1` neprokazuje nepřítomnost jiných spojení.

## 5. Záloha a odinstalace

Před odinstalací vytvořte a ověřte zálohu v aplikaci. Pro ruční kopii celého
pracovního adresáře nejdříve ukončete Studio, MCP a ostatní procesy, které do něj
zapisují; kopie samotného otevřeného SQLite souboru není úplná záloha.
Odinstalaci spusťte přes nastavení Windows. Při testu konkrétního vydání ověřte,
že uživatelský adresář i projekty zůstaly zachované. Projektová data nikdy
neumisťujte dovnitř instalačního adresáře.

