$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$VenvDir = Join-Path $ProjectRoot ".build-venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating isolated build environment..."
    python -m venv $VenvDir
}

& $VenvPython -m pip show pyinstaller *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing PyInstaller in build environment..."
    & $VenvPython -m pip install --upgrade pip pyinstaller
}

Write-Host "Building standalone bundle with PyInstaller..."
& $VenvPython -m PyInstaller --clean --noconfirm (Join-Path $ProjectRoot "hoi4lobby.spec")

$DistDir = Join-Path $ProjectRoot "dist\hoi4lobby"
Copy-Item (Join-Path $ProjectRoot "steam_appid.txt") $DistDir -Force
Copy-Item (Join-Path $ProjectRoot "game_name.txt") $DistDir -Force
Copy-Item (Join-Path $ProjectRoot "README.md") $DistDir -Force
Copy-Item (Join-Path $ProjectRoot "TODO.md") $DistDir -Force
Copy-Item (Join-Path $ProjectRoot "LICENSE") $DistDir -Force

$LocalDll = Join-Path $ProjectRoot "steam_api64.dll"
if (Test-Path $LocalDll) {
    Copy-Item $LocalDll $DistDir -Force
    Write-Host "Copied local steam_api64.dll into $DistDir (for local use; do not redistribute without Valve SDK permission)."
} else {
    Write-Warning "steam_api64.dll not found in project root; copy win64\steam_api64.dll into $DistDir before running either executable."
}

Write-Host "Building local Steam companion..."
& $VenvPython -m PyInstaller --clean --noconfirm --distpath $DistDir (Join-Path $ProjectRoot "companion.spec")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed while building hoi4lobby-companion.exe."
}

Write-Host "Standalone build complete: $DistDir\hoi4lobby.exe"
Write-Host "Companion build complete: $DistDir\hoi4lobby-companion.exe"
