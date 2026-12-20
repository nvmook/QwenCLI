#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/nvmook/QwenCLI.git"
INSTALL_DIR="$(pwd)/QwenCLI"

echo "=== QwenCLI Installer (by nvmook) ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) not found." >&2
  exit 1
fi

if ! command -v git >/dev/null 2>&1; then
  echo "Error: git not found." >&2
  exit 1
fi

if [ ! -d "$INSTALL_DIR" ]; then
  echo "Cloning $REPO_URL..."
  git clone "$REPO_URL" "$INSTALL_DIR"
else
  echo "Updating existing repository in $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull
fi

cd "$INSTALL_DIR"

echo "Installing QwenCLI package..."
python3 -m pip install -e .

echo ""
echo "Detecting NVIDIA GPU and installing PyTorch + Hugging Face dependencies..."
python3 -m qwencli --setup

echo ""
echo "Done! Run 'qwencli' or 'python3 -m qwencli' to start."
