$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    uv run --locked --no-sync pytest -q --no-testmon -m browser @args
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
