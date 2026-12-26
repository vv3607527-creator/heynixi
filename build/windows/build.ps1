#requires -Version 5.1
<#
.SYNOPSIS
    Build the LocalVoice one-folder Windows application with PyInstaller.

.DESCRIPTION
    Creates (or reuses) a repository-local virtual environment, installs the
    project and build/test dependencies, runs the test suite, and produces:
        build\windows\dist\LocalVoice\LocalVoice.exe
        build\windows\dist\LocalVoice-windows-x64.zip

    The application still starts when the optional speech-to-text stack is not
    installed. Models are never bundled or downloaded by this script.

.PARAMETER PythonExe
    Python launcher used only when .venv does not exist. Default: python

.PARAMETER WithStt
    Install the optional faster-whisper/sounddevice/numpy stack and bundle it.

.PARAMETER SkipTests
    Skip pytest. Intended only for quick local packaging experiments.

.PARAMETER Clean
    Remove previous PyInstaller work and dist folders before building.

.EXAMPLE
    .\build\windows\build.ps1

.EXAMPLE
    .\build\windows\build.ps1 -WithStt -Clean
#>
[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [switch]$WithStt,
    [switch]$SkipTests,
    [switch]$Clean
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvDir = Join-Path $Root ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$SpecFile = Join-Path $PSScriptRoot "localvoice.spec"
$DistRoot = Join-Path $PSScriptRoot "dist"
$WorkRoot = Join-Path $PSScriptRoot "build"
$AppDir = Join-Path $DistRoot "LocalVoice"
$AppExe = Join-Path $AppDir "LocalVoice.exe"
$ZipFile = Join-Path $DistRoot "LocalVoice-windows-x64.zip"

if (-not (Test-Path $SpecFile)) {
    throw "PyInstaller spec not found: $SpecFile"
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment in $VenvDir"
    & $PythonExe -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the virtual environment. Pass -PythonExe with a Python 3.10+ executable."
    }
}

Write-Host "Using Python: $VenvPython"
& $VenvPython --version
if ($LASTEXITCODE -ne 0) {
    throw "The virtual environment Python could not be started."
}

if ($Clean) {
    foreach ($path in @($DistRoot, $WorkRoot)) {
        if (Test-Path $path) {
            Write-Host "Removing $path"
            Remove-Item -Recurse -Force $path
        }
    }
}

$extras = if ($WithStt) { "dev,build,stt" } else { "dev,build" }
$ProjectSpec = "${Root}[$extras]"

Write-Host "Installing LocalVoice with extras: $extras"
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
& $VenvPython -m pip install -e $ProjectSpec
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

Push-Location $Root
try {
    if (-not $SkipTests) {
        Write-Host "Running tests"
        & $VenvPython -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw "Tests failed; packaging stopped." }
    } else {
        Write-Warning "Tests were skipped."
    }

    Write-Host "Building LocalVoice with PyInstaller"
    & $VenvPython -m PyInstaller `
        --noconfirm `
        --clean `
        --distpath $DistRoot `
        --workpath $WorkRoot `
        $SpecFile
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
} finally {
    Pop-Location
}

if (-not (Test-Path $AppExe)) {
    throw "Build finished but the expected executable was not found: $AppExe"
}

# Keep the license and user-facing setup/privacy documents beside the
# executable in the distributable folder.
foreach ($document in @("LICENSE", "PRIVACY.md", "README.md")) {
    Copy-Item (Join-Path $Root $document) $AppDir -Force
}
Copy-Item -LiteralPath (Join-Path $Root "build\windows\Review-Claude.ps1") -Destination $AppDir -Force
$BundledDocs = Join-Path $AppDir "docs"
New-Item -ItemType Directory -Path $BundledDocs -Force | Out-Null
Copy-Item (Join-Path $Root "docs\MODEL_SETUP.md") $BundledDocs -Force
Copy-Item -LiteralPath (Join-Path $Root "docs\previews") -Destination $BundledDocs -Recurse -Force

if (Test-Path $ZipFile) {
    Remove-Item -Force $ZipFile
}
Write-Host "Creating $ZipFile"
Compress-Archive -Path $AppDir -DestinationPath $ZipFile -CompressionLevel Optimal

$sizeMb = [math]::Round(((Get-Item $ZipFile).Length / 1MB), 1)
Write-Host ""
Write-Host "Build complete."
Write-Host "  Executable: $AppExe"
Write-Host "  Archive:    $ZipFile ($sizeMb MB)"
Write-Host ""
Write-Host "The executable is unsigned. Sign it before distributing it, then recreate the ZIP manually."
Write-Host "See README.md for Windows validation checks that still need to be run."
