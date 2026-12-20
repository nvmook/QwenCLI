# QwenCLI — one-command installer for Windows (PowerShell)
$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/nvmook/QwenCLI.git"
$InstallDir = Join-Path (Get-Location) "QwenCLI"

Write-Host "=== QwenCLI Installer (by nvmook) ===" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python 3.10+ not found. Please install Python from https://www.python.org/downloads/"
    exit 1
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Error "Git not found. Please install Git from https://git-scm.com/downloads"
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

Write-Host "Installing QwenCLI package..."
python -m pip install -e .

Write-Host ""
Write-Host "Detecting NVIDIA GPU and installing PyTorch + Hugging Face dependencies..."
python -m qwencli --setup

Write-Host ""
Write-Host "Done! Run 'qwencli' or 'python -m qwencli' to start." -ForegroundColor Green
