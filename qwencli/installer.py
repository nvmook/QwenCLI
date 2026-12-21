"""Automatic NVIDIA GPU detection and one-command dependency installer."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass

PYTORCH_CUDA_INDEX = "https://download.pytorch.org/whl/cu128"
HF_PACKAGES = ("transformers", "huggingface_hub", "accelerate")


@dataclass
class GpuInfo:
    has_nvidia: bool = False
    name: str = ""
    vram_mb: int | None = None
    driver_version: str = ""

    @property
    def summary(self) -> str:
        if not self.has_nvidia:
            return "No NVIDIA GPU detected (CPU mode)"
        parts = [self.name or "NVIDIA GPU"]
        if self.vram_mb:
            parts.append(f"{self.vram_mb / 1024:.1f} GB VRAM")
        if self.driver_version:
            parts.append(f"driver {self.driver_version}")
        return " · ".join(parts)


def parse_nvidia_smi_output(output: str) -> GpuInfo:
    """Parse `nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader`."""
    line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
    if not line:
        return GpuInfo(has_nvidia=False)
    parts = [p.strip() for p in line.split(",")]
    name = parts[0] if len(parts) >= 1 else "NVIDIA GPU"
    driver = parts[1] if len(parts) >= 2 else ""
    vram_mb: int | None = None
    if len(parts) >= 3:
        digits = "".join(ch for ch in parts[2] if ch.isdigit())
        if digits:
            vram_mb = int(digits)
    return GpuInfo(
        has_nvidia=True,
        name=name,
        vram_mb=vram_mb,
        driver_version=driver,
    )


def detect_nvidia_gpu(timeout: int = 5) -> GpuInfo:
    """Automatically detect an NVIDIA GPU using nvidia-smi without requiring torch."""
    if not shutil.which("nvidia-smi"):
        return GpuInfo(has_nvidia=False)
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            return GpuInfo(has_nvidia=False)
        return parse_nvidia_smi_output(proc.stdout)
    except (OSError, subprocess.TimeoutExpired):
        return GpuInfo(has_nvidia=False)


def build_install_commands(gpu: GpuInfo, include_editable: bool = False) -> list[list[str]]:
    """Build pip install commands tailored for CUDA (NVIDIA) or CPU."""
    py = sys.executable
    cmds: list[list[str]] = []
    if gpu.has_nvidia:
        cmds.append(
            [
                py,
                "-m",
                "pip",
                "install",
                "--upgrade",
                "torch",
                "--index-url",
                PYTORCH_CUDA_INDEX,
            ]
        )
    else:
        cmds.append([py, "-m", "pip", "install", "torch"])

    cmds.append([py, "-m", "pip", "install", *HF_PACKAGES])
    if include_editable:
        cmds.append([py, "-m", "pip", "install", "-e", "."])
    return cmds


def prompt_yes_no(question: str, default: bool = True) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    try:
        ans = input(f"{question} {hint}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if not ans:
        return default
    return ans in ("y", "yes", "д", "да")


def install_dependencies(
    auto_yes: bool = False,
    include_editable: bool = False,
) -> tuple[bool, str]:
    """Detect NVIDIA GPU, ask for consent, and install torch + Hugging Face deps."""
    gpu = detect_nvidia_gpu()
    print(f"GPU detection: {gpu.summary}")
    target = "PyTorch CUDA (cu128)" if gpu.has_nvidia else "PyTorch (CPU)"
    pkgs = ", ".join((target, *HF_PACKAGES))

    if not auto_yes:
        if not sys.stdin.isatty():
            return False, "Non-interactive terminal. Pass --yes or run: python -m qwencli --setup -y"
        if not prompt_yes_no(f"Install {pkgs}?", default=True):
            return False, "Installation cancelled by user."

    for cmd in build_install_commands(gpu, include_editable=include_editable):
        print(f"> {' '.join(cmd)}")
        proc = subprocess.run(cmd)
        if proc.returncode != 0:
            return False, f"Command failed (exit code {proc.returncode}): {' '.join(cmd)}"

    return True, f"Installed {pkgs} successfully."
