# Tests -> PyInstaller -> Inno Setup. Uso: powershell -File tools/build.ps1
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

function Invoke-Step([string]$Name, [scriptblock]$Action) {
    Write-Host "== $Name"
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "$Name ha fallado (codigo $LASTEXITCODE)" }
}

Invoke-Step "Dependencias" { uv sync --locked --quiet }
Invoke-Step "Lint" { uv run ruff check . }
Invoke-Step "Tipos" { uv run mypy }
Invoke-Step "Tests" { uv run pytest }
Invoke-Step "PyInstaller" { uv run pyinstaller packaging/keylume.spec --noconfirm --clean --log-level WARN }

if ($SkipInstaller) { return }
$iscc = @(
    (Get-Command iscc -ErrorAction SilentlyContinue).Source,
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw "Falta Inno Setup 6: winget install JRSoftware.InnoSetup" }

$version = uv version --short
Invoke-Step "Instalador" { & $iscc /Qp "/DAppVersion=$version" packaging/installer.iss }
Write-Host "Listo: dist\KeyLume-Setup-$version.exe"
