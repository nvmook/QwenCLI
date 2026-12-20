# QwenCLI - one-command installer for Windows (PowerShell)
$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/nvmook/QwenCLI.git"
$InstallDir = Join-Path (Get-Location) "QwenCLI"

Write-Host "=== QwenCLI Installer (by nvmook) ===" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python 3.10+ not found. Install from https://www.python.org/downloads/"
    exit 1
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Error "Git not found. Install from https://git-scm.com/downloads"
    exit 1
}

if (-not (Test-Path $InstallDir)) {
    Write-Host "Cloning $RepoUrl..."
    git clone $RepoUrl $InstallDir
} else {
    Write-Host "Updating existing repository in $InstallDir..."
    git -C $InstallDir pull
}

Set-Location $InstallDir

$Py = "python"
$VenvPy = Join-Path $InstallDir ".venv\Scripts\python.exe"
if (Test-Path $VenvPy) {
    $Py = $VenvPy
    Write-Host "Using existing virtual environment: $VenvPy"
}

Write-Host "Installing QwenCLI package..."
& $Py -u -m pip install -e .

Write-Host ""
Write-Host "Detecting NVIDIA GPU and installing PyTorch + Hugging Face dependencies..."
& $Py -u -m qwencli --setup

Write-Host ""
Write-Host "Done! Run 'qwencli' or 'python -m qwencli' to start." -ForegroundColor Green
