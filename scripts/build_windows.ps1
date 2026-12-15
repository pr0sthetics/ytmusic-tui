<#
Empacota o app desktop em um executável Windows (pasta dist\ytmusic\).

Uso (PowerShell, na raiz do repositório):
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1

Cria/reaproveita .venv-win, instala as dependências com o extra "desktop" e
roda o PyInstaller em modo --windowed (sem console).
#>
param(
    [string]$Python = "py -3.13",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv-win")) {
    Write-Host "criando .venv-win..."
    & py -3.13 -m venv .venv-win
}

$python = Join-Path $root ".venv-win\Scripts\python.exe"

if (-not $SkipInstall) {
    & $python -m pip install --upgrade pip
    & $python -m pip install -e ".[desktop]" pyinstaller
}

& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name ytmusic `
    --paths "src" `
    --collect-all ytmusicapi `
    --collect-all yt_dlp `
    --hidden-import "PySide6.QtMultimedia" `
    --hidden-import "PySide6.QtNetwork" `
    "scripts\launch_desktop.py"

Write-Host ""
Write-Host "pronto: $root\dist\ytmusic\ytmusic.exe"
Write-Host "o config/biblioteca ficam em %APPDATA% e %LOCALAPPDATA%\ytmusic-tui"
